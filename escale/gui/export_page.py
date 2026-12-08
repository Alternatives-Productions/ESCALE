"""Export page — one collapsible group per PRODUCT (the folders of the
entity's export folder: ``usdModeling``, ``abcAnimation``…), its publishes
as rows (``v02.003`` — the major folder and the file's minor, see
core/publish.py), and a versions inspector.

A product is **closed until it is opened**: an asset with twenty products
starts as twenty lines, each saying when it last moved (the date of its
latest version, at the right of the closed line). *New product* (THE
PROTOCOL's catalog or a custom one, see core/publish.py), *Publish* and
*Open folder* are buttons of the footer bar; every line has a "…" for its
own menu. Files dropped from the desktop are published: the page collects
the paths (and the product line they landed on, if any) and emits
``files_dropped`` — the shell asks which product and does the copy. The
list takes the keyboard (`widgets.ListKeys`)."""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import QPoint, Qt, Signal
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.gui import icons, theme
from escale.core.publish import products_for
from escale.gui.browser import _global_pos, crumb_name, cap
from escale.gui.viewmodel import file_formats
from escale.gui.widgets import (
    OlderRow,
    fold,
    right_panels,
    Avatar,
    btn,
    ChipRow,
    clear_layout,
    DragOut,
    ElidedLabel,
    EmptyState,
    fmt_bytes,
    FmtTag,
    GroupHeader,
    HoverMore,
    ListKeys,
    label,
    mark_selected,
    more_spacer,
    share_cell,
    edge,
    LatestTag,
    PathBar,
    PathLine,
    PublishedTag,
    swap_widget,
    Tag,
    UserCell,
    vstr,
    when_label,
)

_FMT_NAMES = {"usd": "USD", "abc": "ABC", "exr": "EXR", "tex": "TEX",
              "mov": "MOV", "ma": "MA", "fbx": "FBX", "bgeo": "BGEO"}

# Table columns after VERSION (a stretch): fixed widths shared by the header
# and every VersionRow — keep the two in sync through this one table.
_COLUMNS = (("TYPE", 96), ("NOTE", 0), ("DATE", 108), ("BY", 132))
# the room, right of a closed product's date, that lines it up under DATE
_DATE_TRAIL = dict(_COLUMNS)["BY"] + 16
VERSION_MIN = 224          # the VERSION cell: a version, LATEST and PUBLISH side by side
_ROW_MARGINS = (38, 0, 16, 0)
_ROW_SPACING = 12


def vtext(info) -> str:
    """How a line's version is written: ``v02.003`` for a publish, the
    folder's own name (``v0003``) for a texture set."""
    return str(getattr(info, "name", "") or "") or vstr(info.version)


class VersionRow(DragOut, HoverMore, QFrame):
    """One publish of a product: version (major.minor), the real type of its
    files, the note, when (the exact date as tooltip) and who published it —
    then the "…" of its menu. Draggable out:
    the publish's main file (else its files) as URLs (file manager copies
    them, Houdini's network editor makes the node)."""

    clicked = Signal()
    opened = Signal()
    menu_requested = Signal(object)   # global QPoint

    def __init__(self, info, fmt: str, latest: bool, selected: bool, parent=None):
        super().__init__(parent)
        # the main file only: a package's supporting files must not ride along
        # (Houdini glues several dropped paths into one unreadable path)
        self.drag_paths = [str(f) for f in info.main_files]
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)
        self.setStyleSheet(
            f"VersionRow {{ background: {theme.SELECT if selected else 'transparent'};"
            f"border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if selected else
               f"VersionRow:hover {{ background: {theme.HOVER}; }}"))
        mark_selected(self, selected)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(*_ROW_MARGINS)
        lay.setSpacing(_ROW_SPACING)
        widths = dict(_COLUMNS)

        # VERSION — major.minor, as the scene files
        ico = QLabel()
        ico.setPixmap(icons.icon_pixmap(
            "box", theme.INK if selected else theme.FAINT, 16))
        lay.addWidget(ico)
        name_wrap = QHBoxLayout()
        name_wrap.setContentsMargins(0, 0, 0, 0)
        name_wrap.setSpacing(14)
        # a plain label, not ElidedLabel: its Ignored size policy collapses
        # to zero width beside a stretch and the version never showed
        name = label(vtext(info) or "\u2014")
        name.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; font-weight: 600;')
        name_wrap.addWidget(name, 0, Qt.AlignmentFlag.AlignVCenter)
        if latest:
            name_wrap.addWidget(LatestTag(), 0, Qt.AlignmentFlag.AlignVCenter)
        if info.published:
            name_wrap.addWidget(PublishedTag(), 0, Qt.AlignmentFlag.AlignVCenter)
        name_wrap.addStretch(1)
        name_host = QWidget()
        name_host.setLayout(name_wrap)
        n = len(info.files)
        name_host.setToolTip(f"{n} file{'s' if n != 1 else ''} in {info.path}")
        # the same share and floor as the VERSION title: TYPE and NOTE then
        # start under theirs
        lay.addWidget(share_cell(name_host, VERSION_MIN), 14)

        # TYPE — read from the published files themselves, not the product
        fmt_host = QWidget()
        fl = QHBoxLayout(fmt_host)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(4)
        kinds = file_formats(info.files)
        for text, bucket in kinds[:2]:
            fl.addWidget(Tag(text, theme.FMT_COLORS.get(bucket, theme.MUTE), mono=True),
                         0, Qt.AlignmentFlag.AlignVCenter)
        if len(kinds) > 2:
            fl.addWidget(label(f"+{len(kinds) - 2}", "dim small"))
        if not kinds:
            fl.addWidget(label("\u2014", "dim"))
        fl.addStretch(1)
        fmt_host.setFixedWidth(widths["TYPE"])
        fmt_host.setToolTip(" \u00b7 ".join(t for t, _b in kinds))
        lay.addWidget(fmt_host)

        # NOTE — elided here, whole in the inspector card
        note = ElidedLabel(info.comment or "\u2014", "dim")
        if info.comment:
            note.setToolTip(info.comment)
        lay.addWidget(note, 30)

        # DATE — "3 days ago"; the exact date and hour one hover away
        when = when_label(info.date, "dim")
        when.setFixedWidth(widths["DATE"])
        lay.addWidget(when)

        # BY — the face and the name, as on the Production tab
        who = UserCell(info.user or "")
        who.setFixedWidth(widths["BY"])
        lay.addWidget(who)
        self.add_more(lay, "Open folder, import, set as publish, publish again")
        self.pin_more(selected)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if self._drag_press(event):          # left press: decided on release
            return
        # emit last: the handler may rebuild the view and delete us
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(_global_pos(event))
        else:
            self.clicked.emit()

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        self._drag_move(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if self._drag_release(event):
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        # no super(): QWidget's default re-sends the event as a press, which
        # would fire clicked (and a rebuild) a second time. Emit last.
        event.accept()
        self._drag_cancel()
        if event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit()


class ExportPage(ListKeys, QWidget):
    open_requested = Signal(str)
    import_requested = Signal(object, object)   # product, publish info
    product_create_requested = Signal(str)      # a catalog product type -> its folder
    product_custom_requested = Signal()         # the New product type dialog
    publish_requested = Signal(str)             # Publish… preset to this product
    published_requested = Signal(object, object, bool)   # product, info, on/off
    files_dropped = Signal(list, object)        # local file paths, product name | None

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.setAcceptDrops(True)
        self.filter = "all"
        self.query = ""
        self.sel_name = None                 # selected product
        self.sel_version = None              # selected publish Version or None
        self.sel_header = None               # the product whose LINE has the keyboard
        self._open_groups: dict[str, bool] = {}   # products unfolded (closed by default)
        self._older_open: set[str] = set()      # products whose history is unfolded
        self._insp_scroll = None                # the panel's scroll area, and whose it is
        self._insp_key = None
        self.keys_reset()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("ring", "off")         # the selected line shows the keyboard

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
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # the page takes the keys
        main.addWidget(self.scroll, 1)
        # the page's own actions, in view: nothing lives only in a right-click
        self._footer = QWidget()
        self._footer.setFixedHeight(theme.FOOTER_H)
        edge(self._footer, "top")
        self._footer_lay = QHBoxLayout(self._footer)
        self._footer_lay.setContentsMargins(theme.GUTTER, 0, theme.GUTTER, 0)
        self._footer_lay.setSpacing(theme.SPACE)
        main.addWidget(self._footer)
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
        self._drop_hint = QLabel("Drop files to publish", self.scroll)
        self._drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop_hint.setStyleSheet(
            f"background: {theme.RED_SOFT}; color: {theme.INK};"
            f"border: 2px dashed {theme.RED}; border-radius: {theme.RADIUS_LG}px;"
            f"font-size: {theme.FS_BASE}px; font-weight: 700;")
        self._drop_hint.hide()

    def reset(self) -> None:
        self.filter = "all"
        self.query = ""
        self.sel_name = None
        self.sel_version = None
        self.sel_header = None
        self._open_groups = {}

    def open_group(self, name: str) -> None:
        """Unfold a product (something was just published or made in it)."""
        self._open_groups[name] = True
        self.sel_header = None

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

    def _product_at(self, event):
        """The product whose group line or version row is under the drop,
        or None (the background)."""
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        w = self.childAt(pos)
        while w is not None and w is not self:
            name = w.property("product")
            if name:
                return str(name)
            w = w.parentWidget()
        return None

    def dragEnterEvent(self, event) -> None:
        # event.source() is set for drags born in this app — our own rows
        # being dragged out to a DCC; those must not come back as a publish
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
        paths = [p for p in self._dropped_paths(event) if Path(p).is_file()]
        product = self._product_at(event)
        event.acceptProposedAction()
        if paths:
            # emit last: the handler rebuilds the page
            self.files_dropped.emit(paths, product)

    # ------------------------------------------------------------------

    def render(self) -> None:
        vm = self.win.entity
        # from the asset or shot on: the tab bar already says "Export"
        if vm is None:
            self.pathbar.set_crumbs([{"label": "No asset or shot selected", "quiet": True}])
        else:
            self.pathbar.set_crumbs([{"label": crumb_name(vm),
                                      "icon": "cube" if vm.kind == "asset" else "clap"}])
        self.render_content()

    # -- the footer bar --------------------------------------------------

    def _menu_button(self, text: str, icon_name: str, fill, tip: str = ""):
        """A button that opens a menu just above (or under) itself:
        ``fill(menu)`` puts the entries in."""
        button = btn(text, icon_name)
        if tip:
            button.setToolTip(tip)

        def show(*_):
            menu = self._menu()
            fill(menu)
            up = button.mapToGlobal(QPoint(0, 0))
            below = up.y() < menu.sizeHint().height() + 40
            menu.exec(QPoint(up.x(), up.y() + button.height() + 4) if below
                      else QPoint(up.x(), up.y() - menu.sizeHint().height() - 4))

        button.clicked.connect(show)
        return button

    def _new_product_button(self, vm):
        return self._menu_button(
            "New product", "plus", lambda menu: self._new_product_entries(menu, vm),
            "Add a product: one of THE PROTOCOL's, or a custom one")

    def _render_footer(self, vm, cur) -> None:
        clear_layout(self._footer_lay)
        self._footer.setVisible(vm is not None)
        if vm is None:
            return
        self._footer_lay.addStretch(1)
        folder = vm.entity.export_path()
        show = btn("Open folder", "open")
        show.setToolTip("The export folder of this " + vm.kind)
        show.setEnabled(folder.exists())
        show.clicked.connect(lambda *_: self.open_requested.emit(str(folder)))
        self._footer_lay.addWidget(show)
        self._footer_lay.addWidget(self._new_product_button(vm))
        # the texture sets are not published into: they come through the Library
        name = cur.name if cur is not None and not cur.textures else ""
        pub = btn(f"Publish to {name}" if name else "Publish", "box")
        pub.setToolTip("Publish the latest scene of the task in hand"
                       + (f" as a new version of {name}" if name else "")
                       + " — or drop files on the page")
        pub.clicked.connect(lambda *_: self.publish_requested.emit(name))
        self._footer_lay.addWidget(pub)

    def render_content(self) -> None:
        vm = self.win.entity
        self.keys_reset()
        clear_layout(self._chips_host.layout())
        if vm is None:
            swap_widget(self.scroll, EmptyState(
                "box", "Choose an asset or shot to see its published products "
                       "(USD, ABC, EXR…)."), key=None)
            self._render_footer(None, None)
            self._render_insp(None, None)
            return

        prods = vm.products
        fmts = sorted({p.fmt for p in prods})
        options = [("all", "All", len(prods))] + [
            (f, _FMT_NAMES.get(f, f.upper()), sum(1 for p in prods if p.fmt == f))
            for f in fmts]
        chips = ChipRow(options, self.filter)
        chips.changed.connect(self._filter)
        self._chips_host.layout().addWidget(chips)

        shown = [p for p in prods
                 if (self.filter == "all" or p.fmt == self.filter)
                 and (not self.query or self.query.lower() in p.name.lower())]
        cur = next((p for p in shown if p.name == self.sel_name), None)
        if cur is None and shown:
            cur = shown[0]
            self.sel_version = None

        if not shown:
            empty = EmptyState(
                "box", f"Nothing published for this {vm.kind} yet. Add a product, "
                       f"then publish into it — or drop files here.",
                action=self._new_product_button(vm))
            self._background_menu(empty, vm)
            swap_widget(self.scroll, empty, key=vm.id)
            self._render_footer(vm, None)
            self._render_insp(vm, None)
            return

        host = QWidget()
        self._background_menu(host, vm)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(20, 20, 20, 20)
        table = QFrame()
        table.setObjectName("card")
        table.setStyleSheet(
            f"#card {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f"border-radius: {theme.RADIUS_LG}px; }}")
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)

        head = QWidget()
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setFixedHeight(38)
        head.setStyleSheet(
            f"background: {theme.PANEL2}; border-bottom: 1px solid {theme.LINE};"
            f"border-top-left-radius: {theme.RADIUS_LG}px; border-top-right-radius: {theme.RADIUS_LG}px;")
        hl = QHBoxLayout(head)
        # same margins as the rows, plus the 16px icon + spacing before VERSION
        hl.setContentsMargins(_ROW_MARGINS[0] + 16 + _ROW_SPACING, 0, _ROW_MARGINS[2], 0)
        hl.setSpacing(_ROW_SPACING)
        hl.addWidget(share_cell(label("VERSION", "sec-title"), VERSION_MIN), 14)
        for text, width in _COLUMNS:
            col = label(text, "sec-title")
            if width:
                col.setFixedWidth(width)
                hl.addWidget(col)
            else:
                hl.addWidget(share_cell(col), 30)       # NOTE: as the rows' note cell
        hl.addWidget(more_spacer())              # above the rows' "…" buttons
        tl.addWidget(head)

        # one group per product folder — the export/<product>/ on disk. A
        # product is closed until it is opened; closed, its line says when it
        # last moved (the date of its latest version, under DATE)
        widths = dict(_COLUMNS)
        for p in shown:
            open_ = self._open_groups.get(p.name, False)
            n = len(p.versions)
            if p.textures:
                count = f"{n} set{'s' if n != 1 else ''} · in the textures folder"
            else:
                count = (f"{n} version{'s' if n != 1 else ''}" if n else "empty") + (
                    f" · {cap(p.dept)}" if p.dept else "") + ("" if p.known else " · custom")
            gh = GroupHeader(p.name, count, theme.FMT_COLORS.get(p.fmt, theme.FAINT), open_,
                             when=p.latest.date if p.latest else None,
                             when_width=widths["DATE"], trail=_DATE_TRAIL, menu=True)
            if not p.textures:                      # nothing is published into the sets
                gh.setProperty("product", p.name)   # a drop on the line targets it
            gh.toggled.connect(lambda o, name=p.name: self._toggle(name, o))
            gh.menu_requested.connect(lambda pos, pr=p: self._product_menu(pos, vm, pr))
            on_line = self.sel_header == p.name
            gh.set_selected(on_line)
            self.key_row(gh, lambda name=p.name: self._select_header(name), on_line,
                         toggle=lambda name=p.name, o=open_: self._toggle(name, not o),
                         is_open=open_)
            tl.addWidget(gh)
            if not open_:
                continue
            # in view: the latest, the PUBLISH-tagged ones (what is in use)
            # and the selected one; the rest of the history folds
            picked = self.sel_version if cur is p else None
            shown_v, older = fold(list(reversed(p.versions)),
                                  lambda i: i.published or i.version == picked)
            opened = p.name in self._older_open

            def add_row(info, p=p, older=older, opened=opened):
                selected = (cur is p and self.sel_header != p.name
                            and (self.sel_version == info.version or
                                 (self.sel_version is None and info is p.latest)))
                row = VersionRow(info, p.fmt, latest=info is p.latest, selected=selected)
                if not p.textures:
                    row.setProperty("product", p.name)
                row.clicked.connect(lambda pr=p, inf=info: self._select(pr, inf))
                row.opened.connect(
                    lambda inf=info: self.open_requested.emit(str(inf.path)))
                row.menu_requested.connect(
                    lambda pos, pr=p, inf=info: self._version_menu(pos, vm, pr, inf))
                # the keyboard: Right on the newest version unfolds the older
                # ones (Left folds them); Left elsewhere goes to the product's line
                newest = bool(older) and info is p.latest
                self.key_row(row, lambda pr=p, inf=info: self._select(pr, inf), selected,
                             open_=lambda inf=info: self.open_requested.emit(str(inf.path)),
                             toggle=(lambda name=p.name, o=opened: self._toggle_older(name, not o))
                             if newest else None,
                             is_open=opened if newest else None,
                             parent=lambda name=p.name: self._select_header(name))
                tl.addWidget(row)

            for info in shown_v:
                add_row(info)
            if older:
                fold_row = OlderRow(len(older), opened, indent=_ROW_MARGINS[0])
                fold_row.toggled.connect(lambda o, name=p.name: self._toggle_older(name, o))
                tl.addWidget(fold_row)
                if opened:
                    for info in older:
                        add_row(info)
        lay.addWidget(table)
        lay.addStretch(1)
        swap_widget(self.scroll, host, key=vm.id)     # the same asset keeps its scroll
        self.keys_show_selected(self.scroll)
        self._render_footer(vm, cur)
        self._render_insp(vm, cur)

    def keyPressEvent(self, event) -> None:
        if self.keys_press(event):
            event.accept()
        else:
            super().keyPressEvent(event)

    def _toggle_older(self, name: str, open_: bool) -> None:
        (self._older_open.add if open_ else self._older_open.discard)(name)
        self.render_content()

    def _toggle(self, name: str, open_: bool) -> None:
        """One click on a product's line unfolds it **and selects it**: its
        panel shows at once, without having to pick one of its versions."""
        self._open_groups[name] = open_
        if open_:
            self.sel_name, self.sel_version, self.sel_header = name, None, None
        self.render_content()

    def _filter(self, value: str) -> None:
        self.filter = value
        self.render_content()

    def _select(self, product, info=None) -> None:
        self.sel_name = product.name
        self.sel_version = info.version if info is not None else None
        self.sel_header = None
        self.render_content()

    def _select_header(self, name: str) -> None:
        """The keyboard is on a product's own line (its panel shows too)."""
        self.sel_name = name
        self.sel_version = None
        self.sel_header = name
        self.render_content()

    # -- menus ------------------------------------------------------------

    def _menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setCursor(Qt.CursorShape.PointingHandCursor)
        return menu

    def _new_product_menu(self, menu: QMenu, vm) -> None:
        """*New product ▸* as a submenu (see `_new_product_entries`)."""
        sub = menu.addMenu("New product")
        sub.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_product_entries(sub, vm)

    def _new_product_entries(self, sub: QMenu, vm) -> None:
        """The catalog types this entity does not have yet, then *Custom…*."""
        have = {p.name for p in vm.products}
        missing = [t for t in products_for(vm.entity) if t not in have]
        for ptype in missing:
            sub.addAction(ptype).triggered.connect(
                lambda *_, t=ptype: self.product_create_requested.emit(t))
        if missing:
            sub.addSeparator()
        sub.addAction("Custom…").triggered.connect(
            lambda *_: self.product_custom_requested.emit())

    def _background_menu(self, host: QWidget, vm) -> None:
        host.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        def show(local):
            menu = self._menu()
            self._new_product_menu(menu, vm)
            menu.addSeparator()
            folder = vm.entity.export_path()
            act = menu.addAction("Open export folder")
            act.setEnabled(folder.exists())
            act.triggered.connect(lambda *_: self.open_requested.emit(str(folder)))
            menu.exec(host.mapToGlobal(local))

        host.customContextMenuRequested.connect(show)

    def _product_menu(self, pos, vm, product) -> None:
        menu = self._menu()
        if not product.textures:
            menu.addAction(f"Publish to {product.name}…").triggered.connect(
                lambda *_: self.publish_requested.emit(product.name))
        folder = product.folder or vm.entity.export_path() / product.name
        menu.addAction("Open textures folder" if product.textures else "Open folder"
                       ).triggered.connect(
            lambda *_: self.open_requested.emit(str(folder)))
        menu.addSeparator()
        self._new_product_menu(menu, vm)
        menu.exec(pos)

    def _version_menu(self, pos, vm, product, info) -> None:
        menu = self._menu()
        menu.addAction("Open folder").triggered.connect(
            lambda *_: self.open_requested.emit(str(info.path)))
        menu.addAction("Import").triggered.connect(
            lambda *_: self.import_requested.emit(product, info))
        menu.addSeparator()
        menu.addAction("Unset publish" if info.published else "Set as publish"
                       ).triggered.connect(
            lambda *_: self.published_requested.emit(product, info, not info.published))
        if not product.textures:
            menu.addSeparator()
            menu.addAction(f"Publish to {product.name}…").triggered.connect(
                lambda *_: self.publish_requested.emit(product.name))
        menu.exec(pos)

    # ------------------------------------------------------------------

    def _render_insp(self, vm, product) -> None:
        # the panel of the same product keeps its scroll when it is redrawn
        key = (vm.id, product.name) if vm is not None and product is not None else None
        keep = 0
        try:
            if key is not None and key == self._insp_key and self._insp_scroll is not None:
                keep = self._insp_scroll.verticalScrollBar().value()
        except RuntimeError:
            keep = 0
        self._insp_key, self._insp_scroll = key, None
        clear_layout(self._insp_lay)
        if vm is None or product is None:
            self._insp_lay.addWidget(EmptyState(
                "box", "Product details appear here." if vm is None
                else "No products published yet."))
            return

        scroll = self._insp_scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        head = QVBoxLayout()
        head.setContentsMargins(18, 22, 18, 6)
        head.setSpacing(4)
        head.addWidget(label("TEXTURE SETS" if product.textures else "PUBLISHED PRODUCT",
                             "insp-kind"))
        t = label(product.name, "insp-title-mono")
        t.setWordWrap(True)
        head.addWidget(t)
        tags = QHBoxLayout()
        tags.setSpacing(8)
        tags.addWidget(FmtTag(product.fmt, lg=True))
        if product.dept:
            tags.addWidget(Tag(product.dept, vm.hue))
        if not product.known:
            tags.addWidget(Tag("custom", theme.FAINT))
        tags.addStretch(1)
        head.addLayout(tags)
        if product.textures:
            why = label("The asset's texture sets. They stay in its textures folder "
                        "(the Library shows them too): nothing is copied here. Set as "
                        "publish marks the set lookdev reads.", "dim small")
            why.setWordWrap(True)
            head.addSpacing(6)
            head.addWidget(why)
        lay.addLayout(head)
        if not product.versions:
            sec = QVBoxLayout()
            sec.setContentsMargins(18, 14, 18, 20)
            note = label("No publish yet.", "dim small")
            sec.addWidget(note)
            sec.addSpacing(8)
            first = btn(f"Publish to {product.name}…", "box")
            first.clicked.connect(
                lambda *_, name=product.name: self.publish_requested.emit(name))
            sec.addWidget(first, 0, Qt.AlignmentFlag.AlignLeft)
            lay.addLayout(sec)
            lay.addStretch(1)
            scroll.setWidget(host)
            self._insp_lay.addWidget(scroll, 1)
            return

        sec = QVBoxLayout()
        sec.setContentsMargins(18, 14, 18, 20)
        sec.setSpacing(10)
        count_head = QHBoxLayout()
        count_head.addWidget(label("Versions", "strong"))
        count_head.addWidget(label(str(len(product.versions)), "dim"))
        count_head.addStretch(1)
        sec.addLayout(count_head)

        picked = self.sel_version if self.sel_version is not None else product.latest.version
        shown_v, older = fold(list(reversed(product.versions)),
                              lambda i: i.published or i.version == picked)
        opened = product.name in self._older_open
        for info in shown_v + (older if opened else []):
            card = QFrame()
            latest = info is product.latest
            card.setObjectName("pv2")
            card.setStyleSheet(
                f"#pv2 {{ background: {theme.PANEL2};"
                f"border: {2 if info.version == picked else 1}px solid "
                f"{theme.SELECT_LINE if info.version == picked else theme.LINE};"
                f"border-radius: {theme.RADIUS}px; }}")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 12, 12, 12)
            cl.setSpacing(6)
            top = QHBoxLayout()
            top.setSpacing(8)
            top.addWidget(label(vtext(info), "mono strong"))
            if latest:
                top.addWidget(LatestTag())
            if info.published:
                top.addWidget(PublishedTag())
            top.addStretch(1)
            size = sum(f.stat().st_size for f in info.files if f.exists())
            n = len(info.files)
            top.addWidget(label(f"{n} file{'s' if n != 1 else ''} \u00b7 {fmt_bytes(size)}",
                                "dim small"))
            cl.addLayout(top)
            if info.comment:
                msg = label(info.comment, "dim small")
                msg.setWordWrap(True)
                cl.addWidget(msg)
            cl.addWidget(PathLine(info.path, boxed=True))    # one line, Copy, Reveal
            foot = QHBoxLayout()
            foot.setSpacing(8)
            foot.addWidget(Avatar(info.user or "?", 18))
            foot.addWidget(label(info.user or "—", "small"))
            foot.addStretch(1)
            foot.addWidget(when_label(info.date, "dim small"))
            cl.addLayout(foot)
            act = QHBoxLayout()
            act.setSpacing(6)
            imp = btn("Import", "download", sm=True)
            imp.clicked.connect(
                lambda _=False, pr=product, inf=info:
                self.import_requested.emit(pr, inf))
            act.addWidget(imp)
            openb = btn("Open", "open", sm=True)
            openb.clicked.connect(
                lambda _=False, inf=info: self.open_requested.emit(str(inf.path)))
            act.addWidget(openb)
            act.addStretch(1)
            cl.addLayout(act)
            sec.addWidget(card)
        if older:
            fold_row = OlderRow(len(older), opened, indent=10, card=True)
            fold_row.toggled.connect(
                lambda o, name=product.name: self._toggle_older(name, o))
            sec.addWidget(fold_row)
        lay.addLayout(sec)
        lay.addStretch(1)
        scroll.setWidget(host)
        self._insp_lay.addWidget(scroll, 1)
        if keep:
            bar = scroll.verticalScrollBar()
            bar.setMaximum(max(bar.maximum(), keep))
            bar.setValue(keep)

        # bottom right: the PUBLISH tag toggle for the selected version — the
        # one in a shot package / the final USD package (vault note *Publishes*)
        cur = next((v for v in product.versions if v.version == picked), product.latest)
        foot = QWidget()
        foot.setObjectName("insp-foot")
        foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        foot.setStyleSheet(
            f"#insp-foot {{ border-top: 1px solid {theme.LINE}; background: {theme.PANEL}; }}")
        foot.setFixedHeight(theme.FOOTER_H)          # level with the page's footer bar
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(theme.GUTTER - 2, 0, theme.GUTTER - 2, 0)
        fl.setSpacing(10)
        fl.addWidget(label(vtext(cur), "mono dim small"))
        fl.addStretch(1)
        pub = btn("Unset publish" if cur.published else "Set as publish",
                  "check", good=not cur.published)
        pub.setToolTip("The set lookdev reads — DERIVE's Import textures takes it "
                       "before the latest" if product.textures else
                       "The version in use downstream — in a shot package "
                       "or the final USD package")
        pub.clicked.connect(
            lambda _=False, pr=product, inf=cur:
            self.published_requested.emit(pr, inf, not inf.published))
        fl.addWidget(pub)
        self._insp_lay.addWidget(foot)
