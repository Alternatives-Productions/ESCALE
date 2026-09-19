"""Production page — breadcrumb path bar + folder-style drill-down:

entity → departments (tiles) → tasks (tiles) → scene files (list / grid).
"""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from escale.core.status import STATUS_LABELS
from escale.gui import icons, theme
from escale.gui.thumb import ThumbWidget
from escale.gui.widgets import (
    Avatar,
    ElidedLabel,
    EmptyState,
    FlowGridLayout,
    LatestTag,
    PathBar,
    Pill,
    Seg2,
    Tile,
    btn,
    clear_layout,
    fmt_bytes,
    label,
    rel_time,
    set_cls,
    vstr,
)


def cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


# ---------------------------------------------------------------------------
# File table (list view)
# ---------------------------------------------------------------------------

_COLS = [("Version", 72), ("Status", 122), ("Modified by", -1), ("Date", 92), ("Size", 70)]


class FileRow(QFrame):
    clicked = Signal()
    opened = Signal()

    def __init__(self, filename: str, version_text: str, status_kind: str,
                 status_label: str, user: str, date_text: str, size_text: str,
                 latest: bool, parent=None):
        super().__init__(parent)
        self._selected = False
        self.setFixedHeight(48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(12)

        name_wrap = QHBoxLayout()
        name_wrap.setSpacing(10)
        self._ico = QLabel()
        self._ico.setPixmap(icons.icon_pixmap("file", theme.FAINT, 16))
        name_wrap.addWidget(self._ico)
        name = ElidedLabel(filename, "mono")
        name.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: 12.5px; font-weight: 600;')
        name_wrap.addWidget(name, 1)
        if latest:
            name_wrap.addWidget(LatestTag())
        host = QWidget()
        host.setLayout(name_wrap)
        host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(host, 22)

        self._cols: list[QWidget] = []
        ver = label(version_text, "mono")
        ver.setFixedWidth(72)
        lay.addWidget(ver)
        self._cols.append(ver)

        stat = QWidget()
        sl = QHBoxLayout(stat)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(Pill(status_label, status_kind))
        sl.addStretch(1)
        stat.setFixedWidth(122)
        lay.addWidget(stat)
        self._cols.append(stat)

        userw = QWidget()
        ulay = QHBoxLayout(userw)
        ulay.setContentsMargins(0, 0, 0, 0)
        ulay.setSpacing(8)
        ulay.addWidget(Avatar(user or "?", 18))
        ulay.addWidget(ElidedLabel(user or "—"), 1)
        userw.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(userw, 11)
        self._cols.append(userw)

        date = label(date_text, "dim")
        date.setFixedWidth(92)
        lay.addWidget(date)
        self._cols.append(date)

        size = label(size_text, "dim")
        size.setFixedWidth(70)
        size.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(size)
        self._cols.append(size)
        self._sync()

    def set_columns_visible(self, flags: list[bool]) -> None:
        for widget, on in zip(self._cols, flags):
            widget.setVisible(on)

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self._sync()

    def _sync(self) -> None:
        bg = theme.RED_SOFT if self._selected else "transparent"
        self.setStyleSheet(
            f"FileRow {{ background: {bg}; border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if self._selected else
               f"FileRow:hover {{ background: {theme.HOVER}; }}"))
        self._ico.setPixmap(icons.icon_pixmap(
            "file", theme.RED if self._selected else theme.FAINT, 16))

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        super().mouseDoubleClickEvent(event)
        # emit last: the handler may rebuild the view and delete us
        self.opened.emit()


class FileTable(QFrame):
    """Rounded table with a header and responsive column hiding."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(
            f"FileTable {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f"border-radius: 12px; }}")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)
        self.rows: list[FileRow] = []
        self._header_cols: list[QWidget] = []

        head = QWidget()
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setFixedHeight(38)
        head.setStyleSheet(
            f"background: {theme.PANEL2}; border-bottom: 1px solid {theme.LINE};"
            f"border-top-left-radius: 12px; border-top-right-radius: 12px;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(12)
        name_h = label("NAME", "sec-title")
        hl.addWidget(name_h, 22)
        for text, width in _COLS:
            col = label(text.upper(), "sec-title")
            if width > 0:
                col.setFixedWidth(width)
            else:
                col.setSizePolicy(QSizePolicy.Policy.Expanding,
                                  QSizePolicy.Policy.Preferred)
                hl.addWidget(col, 11)
                self._header_cols.append(col)
                continue
            if text == "Size":
                col.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            hl.addWidget(col)
            self._header_cols.append(col)
        self._lay.addWidget(head)

    def add_row(self, row: FileRow) -> None:
        self.rows.append(row)
        self._lay.addWidget(row)

    def resizeEvent(self, event) -> None:
        w = self.width()
        # order: version, status, user, date, size — mirrors the handoff's
        # container queries (Date/Size fold first, then Status/Modified by).
        flags = [True, w >= 520, w >= 520, w >= 760, w >= 760]
        for row in self.rows:
            row.set_columns_visible(flags)
        for col, on in zip(self._header_cols, flags):
            col.setVisible(on)
        super().resizeEvent(event)


# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------

class LevelHost(QWidget):
    """Padded scrollable level container with a title/sub header."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(20, 20, 20, 20)
        self.lay.setSpacing(14)

    def header(self, title: str, sub: str) -> None:
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(label(title, "lvl-title"))
        if sub:
            head.addWidget(label(sub, "lvl-sub"))
        self.lay.addLayout(head)


class BrowserPage(QWidget):
    """The Production main column (path bar + current level)."""

    selection_changed = Signal(object)   # sel dict or None
    nav_changed = Signal(dict)
    save_requested = Signal()
    open_requested = Signal(str)
    view_changed = Signal(str)

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.jumped.connect(self._jump)
        lay.addWidget(self.pathbar)
        self._seg = Seg2([("list", "list"), ("grid", "grid")], "list")
        self._seg.changed.connect(self.view_changed.emit)
        self.pathbar.add_right(self._seg)
        save = btn("Save version", "save", primary=True)
        save.clicked.connect(self.save_requested.emit)
        self.pathbar.add_right(save)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)

    # -- rendering -----------------------------------------------------

    def render(self) -> None:
        win = self.win
        vm = win.entity
        self._seg.setVisible(bool(vm and win.nav.get("task")))
        self._render_crumbs()
        if vm is None:
            self.scroll.setWidget(EmptyState(
                "folderOpen",
                "Choose an asset or shot in the sidebar to browse its "
                "departments, tasks and scene files."))
            return
        nav = win.nav
        if not nav.get("dept"):
            self.scroll.setWidget(self._entity_level(vm))
        elif not nav.get("task"):
            self.scroll.setWidget(self._dept_level(vm, nav["dept"]))
        else:
            self.scroll.setWidget(self._file_level(vm, nav["dept"], nav["task"]))

    def _render_crumbs(self) -> None:
        win = self.win
        vm = win.entity
        crumbs = [{"label": win.pvm.name, "icon": "home"}]
        if vm is not None:
            crumbs.append({"label": "Assets" if vm.kind == "asset" else "Shots"})
            crumbs.append({"label": vm.sub, "mono": vm.kind == "shot"})
            crumbs.append({"label": vm.name, "mono": True,
                           "icon": "cube" if vm.kind == "asset" else "clap"})
            if win.nav.get("dept"):
                crumbs.append({"label": cap(win.nav["dept"]), "icon": "folder"})
            if win.nav.get("task"):
                crumbs.append({"label": win.nav["task"], "icon": "folder", "mono": True})
        self.pathbar.set_crumbs(crumbs)

    def _jump(self, index: int) -> None:
        if index <= 3:
            self.nav_changed.emit({})
        elif index == 4:
            self.nav_changed.emit({"dept": self.win.nav.get("dept")})

    # -- level: departments ---------------------------------------------

    def _entity_level(self, vm) -> QWidget:
        host = LevelHost()
        started = sum(1 for s in vm.dept_status.values() if s != "empty")
        host.header("Departments",
                    f"{started} of {len(vm.dept_order)} started · click to open")
        grid_host = QWidget()
        grid = FlowGridLayout(260, 12)
        grid_host.setLayout(grid)
        sel = self.win.sel
        for dept in vm.dept_order:
            st = vm.dept_status.get(dept, "empty")
            tasks = vm.depts.get(dept, {})
            count = sum(len(v) for v in tasks.values())
            slabel, skind = STATUS_LABELS[st]
            sub = (f"{len(tasks)} task{'s' if len(tasks) > 1 else ''} · "
                   f"{count} version{'s' if count > 1 else ''}") if count else "Empty"
            tile = Tile("folder", cap(dept), sub,
                        hue=None if st == "empty" else vm.hue,
                        right=Pill(slabel, skind))
            if tasks:
                tile.add_chip_row(list(tasks))
            tile.set_selected(bool(sel and sel.get("type") == "dept"
                                   and sel.get("dept") == dept))
            tile.clicked.connect(
                lambda d=dept: self.selection_changed.emit({"type": "dept", "dept": d}))
            tile.opened.connect(lambda d=dept: self.nav_changed.emit({"dept": d}))
            grid.addWidget(tile)
        host.lay.addWidget(grid_host)
        host.lay.addStretch(1)
        return host

    # -- level: tasks -----------------------------------------------------

    def _dept_level(self, vm, dept: str) -> QWidget:
        host = LevelHost()
        tasks = vm.depts.get(dept, {})
        host.header(f"Tasks in {cap(dept)}",
                    "Open a task to see its scene files" if tasks else "No tasks yet")
        if not tasks:
            host.lay.addWidget(EmptyState(
                "folderOpen",
                f'Nothing in {dept} yet. Save a version to create the "main" task.'))
            host.lay.addStretch(1)
            return host
        grid_host = QWidget()
        grid = FlowGridLayout(260, 12)
        grid_host.setLayout(grid)
        sel = self.win.sel
        for task, versions in tasks.items():
            last = versions[-1] if versions else None
            pad = self.win.pvm.version_padding
            sub = (f"{len(versions)} version{'s' if len(versions) > 1 else ''}"
                   + (f" · latest {vstr(last.version, pad)}" if last else ""))
            wip = self.win.version_is_wip(vm, dept, task, last)
            pill = Pill("In progress" if wip else "Approved", "warn" if wip else "ok")
            tile = Tile("folder", task, sub, hue=vm.hue, right=pill)
            if last:
                tile.add_foot(last.user or "—", rel_time(last.date))
            tile.set_selected(bool(sel and sel.get("type") == "task"
                                   and sel.get("task") == task))
            tile.clicked.connect(
                lambda t=task: self.selection_changed.emit(
                    {"type": "task", "dept": dept, "task": t}))
            tile.opened.connect(
                lambda t=task: self.nav_changed.emit({"dept": dept, "task": t}))
            grid.addWidget(tile)
        host.lay.addWidget(grid_host)
        host.lay.addStretch(1)
        return host

    # -- level: files ------------------------------------------------------

    def _file_level(self, vm, dept: str, task: str) -> QWidget:
        versions = list(reversed(vm.versions_for(dept, task)))
        if self.win.view == "grid":
            return self._file_grid(vm, dept, task, versions)
        host = LevelHost()
        table = FileTable()
        pad = self.win.pvm.version_padding
        sel = self.win.sel
        for i, v in enumerate(versions):
            wip = self.win.version_is_wip(vm, dept, task, v)
            row = FileRow(
                filename=v.filename,
                version_text=vstr(v.version, pad),
                status_kind="warn" if wip else "ok",
                status_label="In progress" if wip else "Approved",
                user=v.user,
                date_text=v.date.strftime("%Y-%m-%d"),
                size_text=fmt_bytes(v.size),
                latest=i == 0,
            )
            row.set_selected(bool(sel and sel.get("type") == "file"
                                  and sel.get("version") == v.version))
            row.clicked.connect(
                lambda ver=v.version: self.selection_changed.emit(
                    {"type": "file", "dept": dept, "task": task, "version": ver}))
            row.opened.connect(lambda p=str(v.path): self.open_requested.emit(p))
            table.add_row(row)
        host.lay.addWidget(table)
        host.lay.addStretch(1)
        return host

    def _file_grid(self, vm, dept: str, task: str, versions) -> QWidget:
        host = LevelHost()
        grid_host = QWidget()
        grid = FlowGridLayout(230, 14)
        grid_host.setLayout(grid)
        pad = self.win.pvm.version_padding
        sel = self.win.sel
        for i, v in enumerate(versions):
            card = QFrame()
            card.setObjectName("fcard")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            selected = bool(sel and sel.get("type") == "file"
                            and sel.get("version") == v.version)
            card.setStyleSheet(
                f"#fcard {{ background: {theme.PANEL};"
                f"border: {2 if selected else 1}px solid "
                f"{theme.RED if selected else theme.LINE}; border-radius: 12px; }}"
                + ("" if selected else
                   f"#fcard:hover {{ background: {theme.PANEL2}; }}"))
            cl = QVBoxLayout(card)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(0)
            thumb_wrap = QWidget()
            tl = QVBoxLayout(thumb_wrap)
            tl.setContentsMargins(1, 1, 1, 0)
            thumb = ThumbWidget(vm.hue, 16 / 10, image=vm.thumbnail_image())
            thumb.set_radius(11)
            tl.addWidget(thumb)
            cl.addWidget(thumb_wrap)
            body = QVBoxLayout()
            body.setContentsMargins(12, 11, 12, 12)
            body.setSpacing(8)
            name = ElidedLabel(v.filename)
            name.setStyleSheet(
                f'font-family: "{theme.MONO}"; font-size: 12px; font-weight: 600;')
            top = QHBoxLayout()
            top.addWidget(name, 1)
            if i == 0:
                top.addWidget(LatestTag())
            body.addLayout(top)
            meta = QHBoxLayout()
            meta.setSpacing(7)
            meta.addWidget(Avatar(v.user or "?", 16))
            meta.addWidget(label(v.user or "—", "small"))
            meta.addStretch(1)
            meta.addWidget(label(rel_time(v.date), "dim small"))
            body.addLayout(meta)
            cl.addLayout(body)
            card.mousePressEvent = (
                lambda e, ver=v.version:
                self.selection_changed.emit(
                    {"type": "file", "dept": dept, "task": task, "version": ver}))
            card.mouseDoubleClickEvent = (
                lambda e, p=str(v.path): self.open_requested.emit(p))
            grid.addWidget(card)
        host.lay.addWidget(grid_host)
        host.lay.addStretch(1)
        return host
