"""Media page — one collapsible group per IDENTIFIER (``beauty``, ``QC``,
``slapComp``… — the folders of the entity's renders folder), its versions
(``v0003``) as rows, and a versions inspector. Right-click adds an
identifier from THE PROTOCOL's catalog or a custom one (see core/media.py);
files or folders dropped on the page are published as the next version of
an identifier: the page collects the paths (and the identifier line they
landed on, if any) and emits ``files_dropped`` — the shell asks which
identifier and does the copy. Whatever lies outside an identifier's
version folders (the playblasts folder, stray renders) is listed under
*Other media* so nothing is hidden."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from qtpy.QtCore import QObject, Qt, Signal
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.core import thumbs as core_thumbs
from escale.core.media import identifier_catalog
from escale.gui import icons, theme
from escale.gui.browser import DATE_FMT, _global_pos
from escale.gui.thumb import ThumbWidget
from escale.gui.widgets import (
    OlderRow,
    fold,
    small_pixmap,
    right_panels,
    edge,
    Avatar,
    btn,
    ChipRow,
    clear_layout,
    ElidedLabel,
    EmptyState,
    fmt_bytes,
    GroupHeader,
    KVRow,
    label,
    mark_selected,
    path_label,
    LatestTag,
    PathBar,
    swap_widget,
    Tag,
)

# family colours: the same ones the Publish media dialog uses
FAMILY_COLORS = {
    "3D": theme.TYPE_COLORS["render"],
    "2D": theme.TYPE_COLORS["mov"],
    "Review": theme.TYPE_COLORS["playblast"],
    "Custom": theme.TYPE_COLORS["still"],
    "Playblast": theme.TYPE_COLORS["playblast"],     # a Prism project's Playblasts/<identifier>
    "External": theme.SHOT_HUE,                      # … and its Renders/external
    "folder": theme.FAINT,
}
OTHER = "__other__"                      # the Other media group's key
_PREVIEW_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}

# Table columns after VERSION (a stretch): fixed widths shared by the
# header and every row — keep the two in sync through this one table.
_COLUMNS = (("TYPE", 196), ("NOTE", 0), ("DATE", 122), ("BY", 36))
_ROW_MARGINS = (38, 0, 16, 0)
_ROW_SPACING = 12
_ICON_W, _ICON_H = 46, 26                # the small picture at the start of a row


def _frame_text(frames) -> str:
    if not frames:
        return ""
    a, b = frames
    return f"f{a}" if a == b else f"{a}–{b}"


def _type_text(item) -> str:
    """``Render 1001–1050 · exr``, ``Movie · mp4`` — what it is, its frames,
    and its file format."""
    kind = theme.TYPE_LABELS.get(item.type, item.type)
    text = f"{kind} {_frame_text(item.frames)}".strip()
    ext = str(getattr(item, "codec", "") or "").lower()
    return f"{text} · {ext}" if ext else text


def _preview_source(items) -> Path | None:
    """The file the inspector previews: a plain image first (no conversion
    needed), else the first movie or frame — `core.thumbs` turns those into
    a JPEG with ffmpeg / oiiotool."""
    files = [it.first or it.path for it in items]
    files = [f for f in files if f is not None and f.exists()]
    for f in files:
        if f.suffix.lower() in _PREVIEW_EXT:
            return f
    return files[0] if files else None


class _ThumbJobs(QObject):
    """Runs `core.thumbs.media_thumbnail` on worker threads (ffmpeg can take
    a second) and reports back on the GUI thread through ``ready(source,
    preview)`` — ``preview`` empty when no preview could be made."""

    ready = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="escale-thumb")
        self._pending: set[str] = set()

    def request(self, source: Path) -> None:
        key = str(source)
        if key in self._pending:
            return
        self._pending.add(key)

        def work():
            try:
                out = core_thumbs.media_thumbnail(source)
            except Exception:                 # a preview must never crash the page
                out = None
            self._pending.discard(key)
            self.ready.emit(key, str(out) if out else "")   # queued to the GUI thread

        self._pool.submit(work)


def _play_target(items) -> Path | None:
    """What *Play* opens: the first movie, else the first file."""
    movies = [i for i in items if i.type in ("mov", "playblast")]
    for it in movies + list(items):
        f = it.first or it.path
        if f is not None and f.exists():
            return f
    return None


class MediaRow(QFrame):
    """One version of an identifier (or one loose item): version + LATEST,
    what is inside, the note, date and hour, who. Click selects,
    double-click plays, right-click asks for the menu."""

    clicked = Signal()
    played = Signal()
    menu_requested = Signal(object)   # global QPoint

    def __init__(self, title: str, items: list, note: str, date, user: str,
                 latest: bool, selected: bool, hue: str, parent=None):
        self.icon_label = None           # where the page puts the row's small picture
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)
        self.setStyleSheet(
            f"MediaRow {{ background: {theme.SELECT if selected else 'transparent'};"
            f"border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if selected else f"MediaRow:hover {{ background: {theme.HOVER}; }}"))
        mark_selected(self, selected)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(*_ROW_MARGINS)
        lay.setSpacing(_ROW_SPACING)
        widths = dict(_COLUMNS)

        ico = QLabel()
        ico.setFixedSize(_ICON_W, _ICON_H)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setPixmap(icons.icon_pixmap("film", theme.INK if selected else hue, 16))
        lay.addWidget(ico)
        self.icon_label = ico
        name_wrap = QHBoxLayout()
        name_wrap.setContentsMargins(0, 0, 0, 0)
        name_wrap.setSpacing(14)
        name = label(title or "—")
        name.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12.5px; font-weight: 600;')
        name_wrap.addWidget(name, 0, Qt.AlignmentFlag.AlignVCenter)
        if latest:
            name_wrap.addWidget(LatestTag(), 0, Qt.AlignmentFlag.AlignVCenter)
        name_wrap.addStretch(1)
        name_host = QWidget()
        name_host.setLayout(name_wrap)
        lay.addWidget(name_host, 14)

        # TYPE — what the version holds: Render 1001–1050, Movie, Still…
        type_host = QWidget()
        tl = QHBoxLayout(type_host)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(4)
        for it in items[:1]:
            tl.addWidget(Tag(_type_text(it), theme.TYPE_COLORS.get(it.type, theme.MUTE),
                             mono=True), 0, Qt.AlignmentFlag.AlignVCenter)
        if len(items) > 1:
            tl.addWidget(label(f"+{len(items) - 1}", "dim small"))
        if not items:
            tl.addWidget(label("empty", "dim small"))
        tl.addStretch(1)
        type_host.setFixedWidth(widths["TYPE"])
        lay.addWidget(type_host)

        note_l = ElidedLabel(note or "—", "dim")
        note_l.setToolTip(note or "")
        lay.addWidget(note_l, 30)

        when = label(date.strftime(DATE_FMT) if date else "", "dim")
        when.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: 11.5px;')
        when.setFixedWidth(widths["DATE"])
        lay.addWidget(when)

        who = QWidget()
        wl = QHBoxLayout(who)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.addStretch(1)
        if user:
            av = Avatar(user, 18)
            av.setToolTip(user)
            wl.addWidget(av)
        who.setFixedWidth(widths["BY"])
        lay.addWidget(who)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(_global_pos(event))
        else:
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        # no super(): QWidget's default re-sends the event as a press, which
        # would fire clicked (and a rebuild) a second time. Emit last.
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton:
            self.played.emit()


class MediaPage(QWidget):
    """Main column (identifier groups) + versions inspector."""

    open_requested = Signal(str)
    play_requested = Signal(object)              # a Path
    identifier_create_requested = Signal(str)    # a catalog identifier -> its folder
    identifier_custom_requested = Signal()       # the New identifier dialog
    publish_requested = Signal(str)              # pick files, publish to this identifier
    files_dropped = Signal(list, object)         # local paths, identifier | None

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.setAcceptDrops(True)
        self.filter = "all"
        self.query = ""
        self.sel_name = None                 # selected identifier (or OTHER)
        self.sel_version = None              # selected version int / loose item id
        self._open_groups: dict[str, bool] = {}

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        main = QVBoxLayout()
        main.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.searched.connect(self._search)
        self._chips_host = QWidget()
        ch = QHBoxLayout(self._chips_host)
        ch.setContentsMargins(0, 0, 0, 0)
        self.pathbar.add_right(self._chips_host)
        main.addWidget(self.pathbar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        main.addWidget(self.scroll, 1)
        main_host = QWidget()
        main_host.setLayout(main)
        lay.addWidget(main_host, 1)

        insp_wrap = QWidget()
        wl = QHBoxLayout(insp_wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        self.insp = QWidget()
        wl.addWidget(right_panels().grip_for(self.insp))    # its left edge: drag to resize
        self.insp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.insp.setObjectName("insp")
        self.insp.setStyleSheet(f"#insp {{ background: {theme.PANEL}; }}")
        self._insp_lay = QVBoxLayout(self.insp)
        self._insp_lay.setContentsMargins(0, 0, 0, 0)
        self._insp_lay.setSpacing(0)
        wl.addWidget(self.insp)
        lay.addWidget(insp_wrap)

        # shown over the table while files are dragged across the page
        self._drop_hint = QLabel("Drop media to publish a new version", self.scroll)
        self._drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop_hint.setStyleSheet(
            f"background: {theme.RED_SOFT}; color: {theme.INK};"
            f"border: 2px dashed {theme.RED}; border-radius: 12px;"
            f"font-size: 15px; font-weight: 700;")
        self._drop_hint.hide()

        # the inspector's preview: filled now from the cache, or later by a job
        self._older_open: set[str] = set()      # identifiers whose history is unfolded
        self._row_labels: dict[str, list] = {}  # preview source -> row pictures waiting
        self._thumb_jobs = _ThumbJobs(self)
        self._thumb_jobs.ready.connect(self._thumb_ready)
        self._thumb_widget = None
        self._thumb_src = None

    def reset(self) -> None:
        self.filter = "all"
        self.query = ""
        self.sel_name = None
        self.sel_version = None
        self._open_groups = {}

    def _search(self, text: str) -> None:
        self.query = text
        self.render_content()

    # -- drag and drop --------------------------------------------------

    @staticmethod
    def _dropped_paths(event) -> list[str]:
        mime = event.mimeData()
        if not mime.hasUrls():
            return []
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]

    def _set_drop_hint(self, on: bool) -> None:
        if on:
            self._drop_hint.setGeometry(self.scroll.rect().adjusted(20, 20, -20, -20))
            self._drop_hint.raise_()
        self._drop_hint.setVisible(on)

    def _identifier_at(self, event):
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        w = self.childAt(pos)
        while w is not None and w is not self:
            name = w.property("identifier")
            if name:
                return str(name)
            w = w.parentWidget()
        return None

    def dragEnterEvent(self, event) -> None:
        # a drag born in this app (event.source() set) is not a publish
        if (self.win.entity is not None and event.source() is None
                and self._dropped_paths(event)):
            event.acceptProposedAction()
            self._set_drop_hint(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self._set_drop_hint(False)

    def dropEvent(self, event) -> None:
        self._set_drop_hint(False)          # first: the hint sits under the cursor
        # files AND folders: a folder (a sequence, AOV subfolders) is copied whole
        paths = [p for p in self._dropped_paths(event) if Path(p).exists()]
        ident = self._identifier_at(event)
        event.acceptProposedAction()
        if paths:
            self.files_dropped.emit(paths, ident)   # last: the shell rebuilds

    # ------------------------------------------------------------------

    def render(self) -> None:
        vm = self.win.entity
        crumbs = [{"label": self.win.pvm.name, "icon": "home"},
                  {"label": "Media", "icon": "film"}]
        if vm is not None:
            crumbs.append({"label": vm.full_name, "mono": True,
                           "icon": "cube" if vm.kind == "asset" else "clap"})
        self.pathbar.set_crumbs(crumbs)
        self.render_content()

    def render_content(self) -> None:
        vm = self.win.entity
        self._row_labels = {}            # the rows are rebuilt: nobody waits any more
        clear_layout(self._chips_host.layout())
        if vm is None:
            swap_widget(self.scroll, EmptyState(
                "film", "Choose an asset or shot to see its media: renders, "
                        "comps, QC movies…"))
            self._render_insp(None, None)
            return

        idents = vm.identifiers
        loose = vm.loose_media
        fams = [f for f in ("3D", "2D", "Review", "Playblast", "External", "Custom", "folder")
                if any(i.family == f for i in idents)]
        options = [("all", "All", len(idents))] + [
            (f, "On disk" if f == "folder" else f,
             sum(1 for i in idents if i.family == f)) for f in fams]
        chips = ChipRow(options, self.filter)
        chips.changed.connect(self._filter)
        self._chips_host.layout().addWidget(chips)

        q = self.query.lower()
        shown = [i for i in idents
                 if (self.filter == "all" or i.family == self.filter)
                 and (not q or q in i.name.lower())]
        loose_shown = [m for m in loose if not q or q in m.name.lower()] \
            if self.filter == "all" else []

        if not shown and not loose_shown:
            empty = EmptyState(
                "film", f"No media for this {vm.kind} yet. Right-click to add an "
                        f"identifier (QC, comp, beauty…), or drop movies, frames "
                        f"or folders here to publish them.")
            self._background_menu(empty, vm)
            swap_widget(self.scroll, empty)
            self._render_insp(vm, None)
            return

        cur = next((i for i in shown if i.name == self.sel_name), None)
        if cur is None and self.sel_name == OTHER and loose_shown:
            cur = OTHER
        if cur is None:
            cur = shown[0] if shown else OTHER
            self.sel_version = None

        host = QWidget()
        self._background_menu(host, vm)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(20, 20, 20, 20)
        table = QFrame()
        table.setObjectName("card")
        table.setStyleSheet(
            f"#card {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f"border-radius: 12px; }}")
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        tl.addWidget(self._header())

        for ident in shown:
            hue = FAMILY_COLORS.get(ident.family, theme.FAINT)
            open_ = self._open_groups.get(ident.name, True)
            n = len(ident.versions)
            fam = "on disk" if ident.family == "folder" else ident.family
            count = (f"{n} version{'s' if n != 1 else ''}" if n else "empty") + f" · {fam}"
            gh = GroupHeader(ident.name, count, hue, open_)
            gh.setProperty("identifier", ident.name)   # a drop on the line targets it
            gh.toggled.connect(lambda o, name=ident.name: self._toggle(name, o))
            gh.menu_requested.connect(lambda pos, i=ident: self._ident_menu(pos, vm, i))
            tl.addWidget(gh)
            if not open_:
                continue
            def add_row(v, ident=ident, hue=hue):
                selected = cur is ident and (
                    self.sel_version == v.version
                    or (self.sel_version is None and v is ident.latest))
                row = MediaRow(v.text, v.items, v.comment, v.date, v.user,
                               latest=v is ident.latest, selected=selected, hue=hue)
                row.setProperty("identifier", ident.name)
                row.clicked.connect(lambda i=ident, ver=v: self._select(i.name, ver.version))
                row.played.connect(lambda ver=v: self._play(ver.items))
                row.menu_requested.connect(
                    lambda pos, i=ident, ver=v: self._version_menu(pos, i, ver))
                self._row_picture(row, v.items)
                tl.addWidget(row)

            # the latest stays in view (and the selected one); the history folds
            picked = self.sel_version if cur is ident else None
            shown_v, older = fold(list(reversed(ident.versions)),
                                  lambda v: v.version == picked)
            for v in shown_v:
                add_row(v)
            if older:
                opened = ident.name in self._older_open
                fold_row = OlderRow(len(older), opened, indent=_ROW_MARGINS[0])
                fold_row.toggled.connect(
                    lambda o, name=ident.name: self._toggle_older(name, o))
                tl.addWidget(fold_row)
                if opened:
                    for v in older:
                        add_row(v)

        if loose_shown:
            open_ = self._open_groups.get(OTHER, True)
            gh = GroupHeader("Other media", f"{len(loose_shown)} · playblasts and "
                             f"files outside an identifier", theme.FAINT, open_)
            gh.toggled.connect(lambda o: self._toggle(OTHER, o))
            tl.addWidget(gh)
            if open_:
                for item in loose_shown:
                    selected = cur == OTHER and (
                        self.sel_version == id(item)
                        or (self.sel_version is None and item is loose_shown[0]))
                    row = MediaRow(item.name, [item], "", item.date, "",
                                   latest=False, selected=selected,
                                   hue=theme.TYPE_COLORS.get(item.type, theme.FAINT))
                    self._row_picture(row, [item])
                    row.clicked.connect(lambda m=item: self._select(OTHER, id(m)))
                    row.played.connect(lambda m=item: self._play([m]))
                    row.menu_requested.connect(lambda pos, m=item: self._loose_menu(pos, m))
                    tl.addWidget(row)

        lay.addWidget(table)
        lay.addStretch(1)
        swap_widget(self.scroll, host)
        if cur == OTHER:
            item = next((m for m in loose_shown if id(m) == self.sel_version),
                        loose_shown[0] if loose_shown else None)
            self._render_loose_insp(vm, item)
        else:
            self._render_insp(vm, cur)

    def _header(self) -> QWidget:
        head = QWidget()
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setFixedHeight(38)
        head.setStyleSheet(
            f"background: {theme.PANEL2}; border-bottom: 1px solid {theme.LINE};"
            f"border-top-left-radius: 12px; border-top-right-radius: 12px;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(_ROW_MARGINS[0] + _ICON_W + _ROW_SPACING, 0, _ROW_MARGINS[2], 0)
        hl.setSpacing(_ROW_SPACING)
        hl.addWidget(label("VERSION", "sec-title"), 14)
        for text, width in _COLUMNS:
            col = label(text, "sec-title")
            if text == "BY":
                col.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if width:
                col.setFixedWidth(width)
                hl.addWidget(col)
            else:
                hl.addWidget(col, 30)
        return head

    def _toggle_older(self, name: str, open_: bool) -> None:
        (self._older_open.add if open_ else self._older_open.discard)(name)
        self.render_content()

    def _row_picture(self, row, items) -> None:
        """Give a row its small picture: at once when one is ready (an
        image, or a preview made earlier), else when the background job has
        made it — from a movie's frame, an EXR…"""
        src = _preview_source(items)
        if src is None or row.icon_label is None:
            return
        ready = core_thumbs.cached_thumbnail(src)
        if ready is not None:
            pix = small_pixmap(ready, _ICON_W, _ICON_H)
            if pix is not None:
                row.icon_label.setPixmap(pix)
            return
        self._row_labels.setdefault(str(src), []).append(row.icon_label)
        if core_thumbs.available_tool():
            self._thumb_jobs.request(src)

    def _toggle(self, name: str, open_: bool) -> None:
        self._open_groups[name] = open_
        self.render_content()

    def _filter(self, value: str) -> None:
        self.filter = value
        self.render_content()

    def _select(self, name: str, version) -> None:
        self.sel_name = name
        self.sel_version = version
        self.render_content()

    def _play(self, items) -> None:
        target = _play_target(items)
        if target is not None:
            self.play_requested.emit(target)

    # -- menus ------------------------------------------------------------

    def _menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setCursor(Qt.CursorShape.PointingHandCursor)
        return menu

    def _new_identifier_menu(self, menu: QMenu, vm) -> None:
        """*New identifier ▸* THE PROTOCOL's identifiers this entity does not
        have yet, by family, then *Custom…*."""
        have = {i.name for i in vm.identifiers}
        sub = menu.addMenu("New identifier")
        catalog = identifier_catalog(vm.entity.project)
        fam_prev = None
        for name, fam in catalog.items():
            if name in have:
                continue
            if fam != fam_prev:
                if fam_prev is not None:
                    sub.addSeparator()
                sec = sub.addAction(fam)
                sec.setEnabled(False)
                fam_prev = fam
            sub.addAction(name).triggered.connect(
                lambda *_, n=name: self.identifier_create_requested.emit(n))
        sub.addSeparator()
        sub.addAction("Custom…").triggered.connect(
            lambda *_: self.identifier_custom_requested.emit())

    def _background_menu(self, host: QWidget, vm) -> None:
        host.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        def show(local):
            menu = self._menu()
            self._new_identifier_menu(menu, vm)
            menu.addSeparator()
            folder = vm.entity.renders_path()
            act = menu.addAction("Open renders folder")
            act.setEnabled(folder.exists())
            act.triggered.connect(lambda *_: self.open_requested.emit(str(folder)))
            menu.exec(host.mapToGlobal(local))

        host.customContextMenuRequested.connect(show)

    def _ident_menu(self, pos, vm, ident) -> None:
        menu = self._menu()
        menu.addAction(f"Publish to {ident.name}…").triggered.connect(
            lambda *_: self.publish_requested.emit(ident.name))
        folder = vm.entity.renders_path() / ident.name
        menu.addAction("Open folder").triggered.connect(
            lambda *_: self.open_requested.emit(str(folder)))
        menu.addSeparator()
        self._new_identifier_menu(menu, vm)
        menu.exec(pos)

    def _version_menu(self, pos, ident, version) -> None:
        menu = self._menu()
        menu.addAction("Play").triggered.connect(lambda *_: self._play(version.items))
        menu.addAction("Open folder").triggered.connect(
            lambda *_: self.open_requested.emit(str(version.path)))
        menu.addSeparator()
        menu.addAction(f"Publish to {ident.name}…").triggered.connect(
            lambda *_: self.publish_requested.emit(ident.name))
        menu.exec(pos)

    def _loose_menu(self, pos, item) -> None:
        menu = self._menu()
        menu.addAction("Play").triggered.connect(lambda *_: self._play([item]))
        folder = (item.first or item.path).parent if (item.first or item.path) else None
        act = menu.addAction("Open folder")
        act.setEnabled(folder is not None)
        act.triggered.connect(lambda *_: self.open_requested.emit(str(folder)))
        menu.exec(pos)

    # -- inspector ----------------------------------------------------------

    def _insp_scroll(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        return scroll, host, lay

    def _thumb(self, lay, vm, items) -> None:
        """The preview at the top of the inspector: the cached image at once
        when there is one, else the placeholder — replaced as soon as the
        background job has made the preview (`_thumb_ready`)."""
        src = _preview_source(items)
        ready = core_thumbs.cached_thumbnail(src) if src else None
        wrap = QWidget()
        tl = QVBoxLayout(wrap)
        tl.setContentsMargins(16, 16, 16, 0)
        thumb = ThumbWidget(vm.hue, 16 / 9, image=ready, big=True)
        thumb.set_radius(10)
        tl.addWidget(thumb)
        lay.addWidget(wrap)
        self._thumb_widget = thumb
        self._thumb_src = str(src) if src else None
        if src is not None and ready is None:
            self._thumb_jobs.request(src)

    def _thumb_ready(self, source: str, preview: str) -> None:
        for lab in self._row_labels.pop(source, []):     # the rows waiting for it
            try:
                pix = small_pixmap(preview, _ICON_W, _ICON_H) if preview else None
                if pix is not None:
                    lab.setPixmap(pix)
            except RuntimeError:                         # the row was rebuilt meanwhile
                continue
        if not preview or source != self._thumb_src or self._thumb_widget is None:
            return            # failed, or the inspector moved on (cached for later)
        try:
            self._thumb_widget.set_image(preview)
        except RuntimeError:  # the widget was rebuilt and deleted meanwhile
            self._thumb_widget = None

    def _render_insp(self, vm, ident) -> None:
        clear_layout(self._insp_lay)
        if vm is None or ident is None:
            self._insp_lay.addWidget(EmptyState(
                "film", "Media details appear here." if vm is None
                else "No media yet."))
            self._thumb_widget = None
            return
        scroll, host, lay = self._insp_scroll()
        picked = self.sel_version if self.sel_version is not None else (
            ident.latest.version if ident.latest else None)
        cur = next((v for v in ident.versions if v.version == picked), ident.latest)
        self._thumb(lay, vm, cur.items if cur else [])

        head = QVBoxLayout()
        head.setContentsMargins(18, 16, 18, 6)
        head.setSpacing(4)
        head.addWidget(label("MEDIA IDENTIFIER", "insp-kind"))
        t = label(ident.name, "insp-title-mono")
        t.setWordWrap(True)
        head.addWidget(t)
        tags = QHBoxLayout()
        tags.setSpacing(8)
        tags.addWidget(Tag("on disk" if ident.family == "folder" else ident.family,
                           FAMILY_COLORS.get(ident.family, theme.FAINT)))
        tags.addStretch(1)
        head.addLayout(tags)
        lay.addLayout(head)

        sec = QVBoxLayout()
        sec.setContentsMargins(18, 14, 18, 20)
        sec.setSpacing(10)
        if not ident.versions:
            note = label(f"No version yet. Drop movies, frames or folders on the "
                         f"{ident.name} line, or right-click it → Publish to "
                         f"{ident.name}…", "dim small")
            note.setWordWrap(True)
            sec.addWidget(note)
        else:
            count_head = QHBoxLayout()
            count_head.addWidget(label("Versions", "strong"))
            count_head.addWidget(label(str(len(ident.versions)), "dim"))
            count_head.addStretch(1)
            sec.addLayout(count_head)
        shown_v, older = fold(list(reversed(ident.versions)), lambda v: v is cur)
        opened = ident.name in self._older_open
        for v in shown_v + (older if opened else []):
            sec.addWidget(self._version_card(v, latest=v is ident.latest, picked=v is cur))
        if older:
            fold_row = OlderRow(len(older), opened, indent=10, card=True)
            fold_row.toggled.connect(lambda o, name=ident.name: self._toggle_older(name, o))
            sec.addWidget(fold_row)
        lay.addLayout(sec)
        lay.addStretch(1)
        scroll.setWidget(host)
        self._insp_lay.addWidget(scroll, 1)

    def _version_card(self, v, latest: bool, picked: bool) -> QFrame:
        card = QFrame()
        card.setObjectName("mv2")
        card.setStyleSheet(
            f"#mv2 {{ background: {theme.PANEL2};"
            f"border: {2 if picked else 1}px solid "
            f"{theme.SELECT_LINE if picked else theme.LINE};"
            f"border-radius: 10px; }}")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 12, 12, 12)
        cl.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(v.text, "mono strong"))
        if latest:
            top.addWidget(LatestTag())
        top.addStretch(1)
        n = v.file_count
        top.addWidget(label(f"{n} file{'s' if n != 1 else ''} · {fmt_bytes(v.size)}",
                            "dim small"))
        cl.addLayout(top)
        for it in v.items[:4]:
            line = label(f"{_type_text(it)}  ·  {it.name}", "dim small")
            line.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: 11px;'
                               f"color: {theme.MUTE};")
            cl.addWidget(line)
        if len(v.items) > 4:
            cl.addWidget(label(f"+ {len(v.items) - 4} more", "dim small"))
        if v.comment:
            msg = label(v.comment, "dim small")
            msg.setWordWrap(True)
            cl.addWidget(msg)
        path_box = path_label(
            v.path,
            f'font-family: "{theme.MONO}"; font-size: 10.5px;'
            f"color: {theme.FAINT}; background: {theme.BG};"
            f"border-radius: 6px; padding: 6px 8px;")
        cl.addWidget(path_box)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        foot.addWidget(Avatar(v.user or "?", 18))
        foot.addWidget(label(v.user or "—", "small"))
        foot.addStretch(1)
        foot.addWidget(label(v.date.strftime(DATE_FMT), "dim small"))
        cl.addLayout(foot)
        act = QHBoxLayout()
        act.setSpacing(6)
        play = btn("Play", "play", sm=True)
        play.clicked.connect(lambda _=False, items=v.items: self._play(items))
        act.addWidget(play)
        openb = btn("Open", "open", sm=True)
        openb.clicked.connect(lambda _=False, p=v.path: self.open_requested.emit(str(p)))
        act.addWidget(openb)
        act.addStretch(1)
        cl.addLayout(act)
        return card

    def _render_loose_insp(self, vm, item) -> None:
        clear_layout(self._insp_lay)
        if item is None:
            self._insp_lay.addWidget(EmptyState("film", "No media yet."))
            return
        scroll, host, lay = self._insp_scroll()
        self._thumb(lay, vm, [item])
        head = QVBoxLayout()
        head.setContentsMargins(18, 16, 18, 6)
        head.setSpacing(4)
        head.addWidget(label("OTHER MEDIA", "insp-kind"))
        t = label(item.name, "insp-title-mono")
        t.setWordWrap(True)
        head.addWidget(t)
        hint = label("Not under an identifier, so it has no version of its own. "
                     "Drop it on an identifier to publish it as a version.",
                     "dim small")
        hint.setWordWrap(True)
        head.addWidget(hint)
        lay.addLayout(head)
        sec = QVBoxLayout()
        sec.setContentsMargins(18, 8, 18, 20)
        sec.setSpacing(2)
        sec.addWidget(KVRow("Type", theme.TYPE_LABELS.get(item.type, item.type)))
        if item.frames:
            sec.addWidget(KVRow("Frames", f"{item.frames[0]} – {item.frames[1]}", mono=True))
        sec.addWidget(KVRow("Format", item.codec or "—", mono=True))
        if item.file_count > 1:
            sec.addWidget(KVRow("Files", item.file_count))
        sec.addWidget(KVRow("Size", fmt_bytes(item.size)))
        where = item.first or item.path
        sec.addWidget(KVRow("Location", str(where.parent) if where else "", mono=True,
                            last=True))
        lay.addLayout(sec)
        lay.addStretch(1)
        scroll.setWidget(host)
        self._insp_lay.addWidget(scroll, 1)

        actions = QWidget()
        actions.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        edge(actions, "top")
        al = QHBoxLayout(actions)
        al.setContentsMargins(16, 12, 16, 12)
        al.setSpacing(8)
        folder = btn("Folder", "open")
        folder.clicked.connect(
            lambda: self.open_requested.emit(str(where.parent) if where else ""))
        al.addWidget(folder, 10)
        play = btn("Play", "play", primary=True)
        play.clicked.connect(lambda: self._play([item]))
        al.addWidget(play, 13)
        self._insp_lay.addWidget(actions)
