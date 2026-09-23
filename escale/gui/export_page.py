"""Export page — published products grouped per format, with a versions inspector."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.gui import icons, theme
from escale.gui.browser import cap
from escale.gui.widgets import (
    Avatar,
    btn,
    ChipRow,
    clear_layout,
    ElidedLabel,
    EmptyState,
    fmt_bytes,
    FmtTag,
    GroupHeader,
    label,
    LatestTag,
    PathBar,
    rel_time,
    swap_widget,
    Tag,
    vstr,
)

_FMT_NAMES = {"usd": "USD", "abc": "ABC", "exr": "EXR", "tex": "TEX",
              "mov": "MOV", "ma": "MA", "fbx": "FBX", "bgeo": "BGEO"}


class ProductRow(QFrame):
    clicked = Signal()
    opened = Signal()

    def __init__(self, product, hue: str, selected: bool, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)
        self.setStyleSheet(
            f"ProductRow {{ background: {theme.RED_SOFT if selected else 'transparent'};"
            f"border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if selected else
               f"ProductRow:hover {{ background: {theme.HOVER}; }}"))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(38, 0, 16, 0)
        lay.setSpacing(12)
        ico = QLabel()
        ico.setPixmap(icons.icon_pixmap(
            "box", theme.FMT_COLORS.get(product.fmt, theme.FAINT), 16))
        lay.addWidget(ico)
        name = ElidedLabel(product.name)
        name.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12.5px; font-weight: 600;')
        lay.addWidget(name, 20)
        fmt_host = QWidget()
        fl = QHBoxLayout(fmt_host)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(FmtTag(product.fmt), 0, Qt.AlignmentFlag.AlignVCenter)
        fl.addStretch(1)
        fmt_host.setFixedWidth(64)
        lay.addWidget(fmt_host)
        dept = label(cap(product.dept), "dim")
        dept.setFixedWidth(92)
        lay.addWidget(dept)
        latest = label(
            f"{vstr(product.latest.version)}  of {len(product.versions)}", "mono")
        latest.setFixedWidth(124)
        lay.addWidget(latest)
        userw = QWidget()
        ul = QHBoxLayout(userw)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(8)
        ul.addWidget(Avatar(product.latest.user or "?", 18))
        ul.addWidget(ElidedLabel(rel_time(product.latest.date), "dim"), 1)
        lay.addWidget(userw, 10)
        total = label(fmt_bytes(sum(f.stat().st_size for f in product.latest.files
                                    if f.exists())), "dim")
        total.setFixedWidth(70)
        total.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(total)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        self.clicked.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        # no super(): QWidget's default re-sends the event as a press, which
        # would fire clicked (and a rebuild) a second time. Emit last.
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit()


class ExportPage(QWidget):
    open_requested = Signal(str)
    import_requested = Signal(object, object)   # product, publish info

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.filter = "all"
        self.query = ""
        self.sel_name = None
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
        line = QFrame()
        line.setFixedWidth(1)
        line.setStyleSheet(f"background: {theme.LINE};")
        wl.addWidget(line)
        self.insp = QWidget()
        self.insp.setFixedWidth(340)
        self.insp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.insp.setObjectName("insp")
        self.insp.setStyleSheet(f"#insp {{ background: {theme.PANEL}; }}")
        self._insp_lay = QVBoxLayout(self.insp)
        self._insp_lay.setContentsMargins(0, 0, 0, 0)
        self._insp_lay.setSpacing(0)
        wl.addWidget(self.insp)
        lay.addWidget(insp_wrap)

    def reset(self) -> None:
        self.filter = "all"
        self.query = ""
        self.sel_name = None
        self._open_groups = {}

    def _search(self, text: str) -> None:
        self.query = text
        self.render_content()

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

        if not shown:
            swap_widget(self.scroll, EmptyState(
                "box", f"Nothing published for this {vm.kind} yet. Use Publish "
                       f"to export USD / ABC / EXR products."))
            self._render_insp(vm, None)
            return

        host = QWidget()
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
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(12)
        hl.addWidget(label("PRODUCT", "sec-title"), 20)
        for text, width in (("FORMAT", 64), ("FROM", 92), ("LATEST", 124)):
            col = label(text, "sec-title")
            col.setFixedWidth(width)
            hl.addWidget(col)
        hl.addWidget(label("PUBLISHED", "sec-title"), 10)
        size_h = label("SIZE", "sec-title")
        size_h.setFixedWidth(70)
        size_h.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hl.addWidget(size_h)
        tl.addWidget(head)

        for fmt in fmts:
            group = [p for p in shown if p.fmt == fmt]
            if not group:
                continue
            open_ = self._open_groups.get(fmt, True)
            gh = GroupHeader(_FMT_NAMES.get(fmt, fmt.upper()),
                             f"{len(group)} product{'s' if len(group) > 1 else ''}",
                             theme.FMT_COLORS.get(fmt, theme.FAINT), open_)
            gh.toggled.connect(lambda o, f=fmt: self._toggle(f, o))
            tl.addWidget(gh)
            if open_:
                for p in group:
                    row = ProductRow(p, vm.hue, selected=cur is p)
                    row.clicked.connect(lambda pr=p: self._select(pr))
                    row.opened.connect(
                        lambda pr=p: self.open_requested.emit(str(pr.latest.path)))
                    tl.addWidget(row)
        lay.addWidget(table)
        lay.addStretch(1)
        swap_widget(self.scroll, host)
        self._render_insp(vm, cur)

    def _toggle(self, fmt: str, open_: bool) -> None:
        self._open_groups[fmt] = open_
        self.render_content()

    def _filter(self, value: str) -> None:
        self.filter = value
        self.render_content()

    def _select(self, product) -> None:
        self.sel_name = product.name
        self.render_content()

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
        tags.addWidget(Tag(product.dept, vm.hue))
        tags.addStretch(1)
        head.addLayout(tags)
        lay.addLayout(head)

        sec = QVBoxLayout()
        sec.setContentsMargins(18, 14, 18, 20)
        sec.setSpacing(10)
        count_head = QHBoxLayout()
        count_head.addWidget(label("Versions", "strong"))
        count_head.addWidget(label(str(len(product.versions)), "dim"))
        count_head.addStretch(1)
        sec.addLayout(count_head)

        for i, info in enumerate(reversed(product.versions)):
            card = QFrame()
            latest = i == 0
            card.setObjectName("pv2")
            card.setStyleSheet(
                f"#pv2 {{ background: {theme.PANEL2};"
                f"border: 1px solid "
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
            top.addStretch(1)
            size = sum(f.stat().st_size for f in info.files if f.exists())
            top.addWidget(label(fmt_bytes(size), "dim small"))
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
            foot.addWidget(label(info.date.strftime("%Y-%m-%d"), "dim small"))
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
        lay.addLayout(sec)
        lay.addStretch(1)
        scroll.setWidget(host)
        self._insp_lay.addWidget(scroll, 1)
