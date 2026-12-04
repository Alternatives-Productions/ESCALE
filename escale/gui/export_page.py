"""Export page — one collapsible group per PRODUCT (the folders of the
entity's export folder: ``usdModeling``, ``abcAnimation``…), its publishes
as rows (``v02.003`` — the major folder and the file's minor, see
core/publish.py), and a versions inspector. Right-click adds a product from THE
PROTOCOL's catalog or a custom one (see core/publish.py). Files dropped from
the desktop are published: the page collects the paths (and the product
line they landed on, if any) and emits ``files_dropped`` — the shell asks
which product and does the copy."""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import Qt, Signal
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
from escale.gui.browser import DATE_FMT, _global_pos, cap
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
    label,
    LatestTag,
    PathBar,
    PublishedTag,
    swap_widget,
    Tag,
    vstr,
)

_FMT_NAMES = {"usd": "USD", "abc": "ABC", "exr": "EXR", "tex": "TEX",
              "mov": "MOV", "ma": "MA", "fbx": "FBX", "bgeo": "BGEO"}

# Table columns after VERSION (a stretch): fixed widths shared by the header
# and every VersionRow — keep the two in sync through this one table.
_COLUMNS = (("TYPE", 96), ("NOTE", 0), ("DATE", 122), ("BY", 36))
_ROW_MARGINS = (38, 0, 16, 0)
_ROW_SPACING = 12


class VersionRow(DragOut, QFrame):
    """One publish of a product: version (major.minor), the real type of its
    files, the note, date and hour, and who published it. Draggable out:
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
            f"VersionRow {{ background: {theme.RED_SOFT if selected else 'transparent'};"
            f"border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if selected else
               f"VersionRow:hover {{ background: {theme.HOVER}; }}"))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(*_ROW_MARGINS)
        lay.setSpacing(_ROW_SPACING)
        widths = dict(_COLUMNS)

        # VERSION — major.minor, as the scene files
        ico = QLabel()
        ico.setPixmap(icons.icon_pixmap(
            "box", theme.RED if selected else theme.FMT_COLORS.get(fmt, theme.FAINT), 16))
        lay.addWidget(ico)
        name_wrap = QHBoxLayout()
        name_wrap.setContentsMargins(0, 0, 0, 0)
        name_wrap.setSpacing(14)
        # a plain label, not ElidedLabel: its Ignored size policy collapses
        # to zero width beside a stretch and the version never showed
        name = label(vstr(info.version) or "\u2014")
        name.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12.5px; font-weight: 600;')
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
        lay.addWidget(name_host, 14)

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

        # DATE — date and hour of the export
        when = label(info.date.strftime(DATE_FMT), "dim")
        when.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: 11.5px;'
                           f"color: {theme.MUTE};")
        when.setFixedWidth(widths["DATE"])
        lay.addWidget(when)

        # BY — the publisher's avatar
        who = QWidget()
        wl = QHBoxLayout(who)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.addStretch(1)
        av = Avatar(info.user or "?", 22)
        av.setToolTip(info.user or "Unknown user")
        wl.addWidget(av, 0, Qt.AlignmentFlag.AlignVCenter)
        who.setFixedWidth(widths["BY"])
        lay.addWidget(who)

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


class ExportPage(QWidget):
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
        self._open_groups: dict[str, bool] = {}
        self._older_open: set[str] = set()      # products whose history is unfolded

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
        self._drop_hint = QLabel("Drop files to publish", self.scroll)
        self._drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop_hint.setStyleSheet(
            f"background: {theme.RED_SOFT}; color: {theme.INK};"
            f"border: 2px dashed {theme.RED}; border-radius: 12px;"
            f"font-size: 15px; font-weight: 700;")
        self._drop_hint.hide()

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
        crumbs = [{"label": self.win.pvm.name, "icon": "home"},
                  {"label": "Export", "icon": "box"}]
        if vm is not None:
            crumbs.append({"label": vm.full_name, "mono": True,
                           "icon": "cube" if vm.kind == "asset" else "clap"})
        self.pathbar.set_crumbs(crumbs)
        self.render_content()

    def render_content(self) -> None:
        vm = self.win.entity
        clear_layout(self._chips_host.layout())
        if vm is None:
            swap_widget(self.scroll, EmptyState(
                "box", "Choose an asset or shot to see its published products "
                       "(USD, ABC, EXR…)."))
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
                "box", f"Nothing published for this {vm.kind} yet. Right-click to "
                       f"create a product, then Publish into it — or drop files "
                       f"here to publish them.")
            self._background_menu(empty, vm)
            swap_widget(self.scroll, empty)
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
            f"border-radius: 12px; }}")
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)

        head = QWidget()
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setFixedHeight(38)
        head.setStyleSheet(
            f"background: {theme.PANEL2}; border-bottom: 1px solid {theme.LINE};"
            f"border-top-left-radius: 12px; border-top-right-radius: 12px;")
        hl = QHBoxLayout(head)
        # same margins as the rows, plus the 16px icon + spacing before VERSION
        hl.setContentsMargins(_ROW_MARGINS[0] + 16 + _ROW_SPACING, 0, _ROW_MARGINS[2], 0)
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
        tl.addWidget(head)

        # one group per product folder — the export/<product>/ on disk
        for p in shown:
            open_ = self._open_groups.get(p.name, True)
            n = len(p.versions)
            count = (f"{n} version{'s' if n != 1 else ''}" if n else "empty") + (
                f" · {cap(p.dept)}" if p.dept else "") + ("" if p.known else " · custom")
            gh = GroupHeader(p.name, count, theme.FMT_COLORS.get(p.fmt, theme.FAINT), open_)
            gh.setProperty("product", p.name)       # a drop on the line targets it
            gh.toggled.connect(lambda o, name=p.name: self._toggle(name, o))
            gh.menu_requested.connect(lambda pos, pr=p: self._product_menu(pos, vm, pr))
            tl.addWidget(gh)
            if not open_:
                continue
            def add_row(info, p=p):
                selected = (cur is p and (self.sel_version == info.version or
                                          (self.sel_version is None and info is p.latest)))
                row = VersionRow(info, p.fmt, latest=info is p.latest, selected=selected)
                row.setProperty("product", p.name)
                row.clicked.connect(lambda pr=p, inf=info: self._select(pr, inf))
                row.opened.connect(
                    lambda inf=info: self.open_requested.emit(str(inf.path)))
                row.menu_requested.connect(
                    lambda pos, pr=p, inf=info: self._version_menu(pos, vm, pr, inf))
                tl.addWidget(row)

            # in view: the latest, the PUBLISH-tagged ones (what is in use)
            # and the selected one; the rest of the history folds
            picked = self.sel_version if cur is p else None
            shown_v, older = fold(list(reversed(p.versions)),
                                  lambda i: i.published or i.version == picked)
            for info in shown_v:
                add_row(info)
            if older:
                opened = p.name in self._older_open
                fold_row = OlderRow(len(older), opened, indent=_ROW_MARGINS[0])
                fold_row.toggled.connect(lambda o, name=p.name: self._toggle_older(name, o))
                tl.addWidget(fold_row)
                if opened:
                    for info in older:
                        add_row(info)
        lay.addWidget(table)
        lay.addStretch(1)
        swap_widget(self.scroll, host)
        self._render_insp(vm, cur)

    def _toggle_older(self, name: str, open_: bool) -> None:
        (self._older_open.add if open_ else self._older_open.discard)(name)
        self.render_content()

    def _toggle(self, name: str, open_: bool) -> None:
        self._open_groups[name] = open_
        self.render_content()

    def _filter(self, value: str) -> None:
        self.filter = value
        self.render_content()

    def _select(self, product, info=None) -> None:
        self.sel_name = product.name
        self.sel_version = info.version if info is not None else None
        self.render_content()

    # -- menus ------------------------------------------------------------

    def _menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setCursor(Qt.CursorShape.PointingHandCursor)
        return menu

    def _new_product_menu(self, menu: QMenu, vm) -> None:
        """*New product ▸* the catalog types this entity does not have yet,
        then *Custom…*."""
        have = {p.name for p in vm.products}
        sub = menu.addMenu("New product")
        sub.setCursor(Qt.CursorShape.PointingHandCursor)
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
        menu.addAction(f"Publish to {product.name}…").triggered.connect(
            lambda *_: self.publish_requested.emit(product.name))
        folder = vm.entity.export_path() / product.name
        menu.addAction("Open folder").triggered.connect(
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
        menu.addSeparator()
        menu.addAction(f"Publish to {product.name}…").triggered.connect(
            lambda *_: self.publish_requested.emit(product.name))
        menu.exec(pos)

    # ------------------------------------------------------------------

    def _render_insp(self, vm, product) -> None:
        clear_layout(self._insp_lay)
        if vm is None or product is None:
            self._insp_lay.addWidget(EmptyState(
                "box", "Product details appear here." if vm is None
                else "No products published yet."))
            return

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        head = QVBoxLayout()
        head.setContentsMargins(18, 22, 18, 6)
        head.setSpacing(4)
        head.addWidget(label("PUBLISHED PRODUCT", "insp-kind"))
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
        lay.addLayout(head)
        if not product.versions:
            sec = QVBoxLayout()
            sec.setContentsMargins(18, 14, 18, 20)
            note = label(f"No publish yet. Right-click the {product.name} line and "
                         f"choose Publish to {product.name}…", "dim small")
            note.setWordWrap(True)
            sec.addWidget(note)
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
                f"{'rgba(224,37,44,0.4)' if latest else theme.LINE};"
                f"border-radius: 10px; }}")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 12, 12, 12)
            cl.setSpacing(6)
            top = QHBoxLayout()
            top.setSpacing(8)
            top.addWidget(label(vstr(info.version), "mono strong"))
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
            path_box = QLabel(str(info.path))
            path_box.setWordWrap(True)
            path_box.setStyleSheet(
                f'font-family: "{theme.MONO}"; font-size: 10.5px;'
                f"color: {theme.FAINT}; background: {theme.BG};"
                f"border-radius: 6px; padding: 6px 8px;")
            cl.addWidget(path_box)
            foot = QHBoxLayout()
            foot.setSpacing(8)
            foot.addWidget(Avatar(info.user or "?", 18))
            foot.addWidget(label(info.user or "—", "small"))
            foot.addStretch(1)
            foot.addWidget(label(info.date.strftime(DATE_FMT), "dim small"))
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

        # bottom right: the PUBLISH tag toggle for the selected version — the
        # one in a shot package / the final USD package (vault note *Publishes*)
        cur = next((v for v in product.versions if v.version == picked), product.latest)
        foot = QWidget()
        foot.setObjectName("insp-foot")
        foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        foot.setStyleSheet(
            f"#insp-foot {{ border-top: 1px solid {theme.LINE}; background: {theme.PANEL}; }}")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(18, 10, 18, 12)
        fl.setSpacing(10)
        fl.addWidget(label(vstr(cur.version), "mono dim small"))
        fl.addStretch(1)
        pub = btn("Unset publish" if cur.published else "Set as publish",
                  "check", sm=True, good=not cur.published)
        pub.setToolTip("The version in use downstream — in a shot package "
                       "or the final USD package")
        pub.clicked.connect(
            lambda _=False, pr=product, inf=cur:
            self.published_requested.emit(pr, inf, not inf.published))
        fl.addWidget(pub)
        self._insp_lay.addWidget(foot)
