"""Production page — breadcrumb path bar + folder-style drill-down:

entity → departments (list, expandable) → tasks (list) → scene files
(list / grid). Double-click a folder to dive in, the arrow expands a
department in place, right-click a department to add a task.
"""

from __future__ import annotations

import logging

from qtpy.QtCore import Qt, Signal
from qtpy.QtGui import QTransform
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from escale.core.entity import DEFAULT_TASK
from escale.core.status import INACTIVE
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
    StatusPill,
    btn,
    clear_layout,
    fmt_bytes,
    label,
    rel_time,
    set_cls,
    status_menu,
    swap_widget,
    vstr,
)

log = logging.getLogger(__name__)


def cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _global_pos(event):
    """Screen position of a mouse event (Qt6 API, Qt5 fallback)."""
    try:
        return event.globalPosition().toPoint()
    except AttributeError:  # pragma: no cover - Qt5 bindings
        return event.globalPos()


# ---------------------------------------------------------------------------
# Tables (list views): (title, fixed width or -1 = stretch, min table width)
# ---------------------------------------------------------------------------

# scene files — Date/Size fold first, then Status/Modified by (the handoff's
# container queries)
_COLS = [("Version", 72, 0), ("Status", 122, 520), ("Modified by", -1, 520),
         ("Date", 92, 760), ("Size", 70, 760)]
# departments and tasks
_FOLDER_COLS = [("Status", 122, 520), ("Versions", 80, 0), ("Modified by", -1, 520),
                ("Date", 92, 760)]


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
        # no super(): QWidget's default re-sends the event as a press, which
        # would fire clicked (and a rebuild) a second time. Emit last.
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit()


class FileTable(QFrame):
    """Rounded table with a header and responsive column hiding."""

    def __init__(self, cols=_COLS, parent=None):
        super().__init__(parent)
        self._cols = cols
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
        for text, width, _min in cols:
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

    def add_row(self, row) -> None:
        self.rows.append(row)
        self._lay.addWidget(row)

    def resizeEvent(self, event) -> None:
        w = self.width()
        flags = [w >= min_w for _t, _w, min_w in self._cols]
        for row in self.rows:
            row.set_columns_visible(flags)
        for col, on in zip(self._header_cols, flags):
            col.setVisible(on)
        super().resizeEvent(event)


class FolderLine(QFrame):
    """One department or task in a list: chevron (expandable rows), tinted
    folder icon, name, then the _FOLDER_COLS. Left click selects, double
    click opens, the chevron expands in place, right click asks for a menu."""

    clicked = Signal()
    opened = Signal()
    toggled = Signal()
    menu_requested = Signal(object)   # global QPoint

    def __init__(self, name: str, hue: str | None, pill: QWidget, versions_text: str,
                 user: str, date_text: str, depth: int = 0, expandable: bool = False,
                 open_: bool = False, mono: bool = False, parent=None):
        super().__init__(parent)
        self._selected = False
        self._expandable = expandable
        self._open = open_
        self._hue = hue
        self.setFixedHeight(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16 + depth * 26, 0, 16, 0)
        lay.setSpacing(12)

        name_wrap = QHBoxLayout()
        name_wrap.setSpacing(8)
        self._chev = QLabel()
        self._chev.setFixedSize(16, 16)
        self._chev.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_wrap.addWidget(self._chev)
        self._ico = QLabel()
        self._ico.setFixedSize(18, 18)
        self._ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_wrap.addWidget(self._ico)
        title = ElidedLabel(name, "mono" if mono else "")
        title.setStyleSheet(
            (f'font-family: "{theme.MONO}"; font-size: 12.5px; ' if mono else "")
            + "font-weight: 600;")
        name_wrap.addWidget(title, 1)
        host = QWidget()
        host.setLayout(name_wrap)
        host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(host, 22)

        self._cols: list[QWidget] = []
        stat = QWidget()
        sl = QHBoxLayout(stat)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(pill)
        sl.addStretch(1)
        stat.setFixedWidth(122)
        lay.addWidget(stat)
        self._cols.append(stat)

        ver = label(versions_text, "mono")
        ver.setFixedWidth(80)
        lay.addWidget(ver)
        self._cols.append(ver)

        userw = QWidget()
        ulay = QHBoxLayout(userw)
        ulay.setContentsMargins(0, 0, 0, 0)
        ulay.setSpacing(8)
        if user:
            ulay.addWidget(Avatar(user, 18))
        ulay.addWidget(ElidedLabel(user or "—"), 1)
        userw.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(userw, 11)
        self._cols.append(userw)

        date = label(date_text, "dim")
        date.setFixedWidth(92)
        lay.addWidget(date)
        self._cols.append(date)
        self._sync()

    def set_columns_visible(self, flags: list[bool]) -> None:
        for widget, on in zip(self._cols, flags):
            widget.setVisible(on)

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self._sync()

    def _sync(self) -> None:
        if self._expandable:
            chev = icons.icon_pixmap("chev", theme.FAINT, 12)
            if self._open:
                chev = chev.transformed(QTransform().rotate(90))
            self._chev.setPixmap(chev)
        else:
            self._chev.clear()
        color = theme.RED if self._selected else (self._hue or theme.FAINT)
        self._ico.setPixmap(icons.icon_pixmap(
            "folderOpen" if self._open else "folder", color, 16))
        bg = theme.RED_SOFT if self._selected else "transparent"
        self.setStyleSheet(
            f"FolderLine {{ background: {bg}; border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if self._selected else
               f"FolderLine:hover {{ background: {theme.HOVER}; }}"))

    def _on_chevron(self, event) -> bool:
        if not self._expandable:
            return False
        try:
            local = event.position().toPoint()
        except AttributeError:  # pragma: no cover - Qt5 bindings
            local = event.pos()
        return self._chev.geometry().contains(
            self._chev.parentWidget().mapFrom(self, local))

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(_global_pos(event))
        elif event.button() == Qt.MouseButton.LeftButton:
            if self._on_chevron(event):
                self.toggled.emit()
            else:
                self.clicked.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        # no super(): QWidget's default re-sends the event as a press, which
        # would fire clicked (and a rebuild) a second time. Decide first,
        # emit last.
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton and not self._on_chevron(event):
            self.opened.emit()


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
    task_add_requested = Signal(str)     # department
    dept_add_requested = Signal()
    status_change_requested = Signal(str, object, object)   # dept, task | None, status | None

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self._open_depts: set[str] = set()   # "<entity id>/<dept>" expanded in place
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
            swap_widget(self.scroll, EmptyState(
                "folderOpen",
                "Choose an asset or shot in the sidebar to browse its "
                "departments, tasks and scene files."))
            return
        nav = win.nav
        log.debug("browser level: %s nav=%s sel=%s view=%s", vm.full_name, nav,
                  win.sel, win.view)
        if not nav.get("dept"):
            swap_widget(self.scroll, self._entity_level(vm))
        elif not nav.get("task"):
            swap_widget(self.scroll, self._dept_level(vm, nav["dept"]))
        else:
            swap_widget(self.scroll, self._file_level(vm, nav["dept"], nav["task"]))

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
        started = sum(1 for s in vm.dept_status.values() if s not in INACTIVE)
        host.header("Departments",
                    f"{started} of {len(vm.dept_order)} started · double-click to "
                    f"open · arrow to expand · click a status to change it · "
                    f"right-click to add a task")
        table = FileTable(_FOLDER_COLS)
        sel = self.win.sel
        pad = self.win.pvm.version_padding
        for dept in vm.dept_order:
            st = vm.dept_status.get(dept, "todo")
            tasks = vm.depts.get(dept, {})
            versions = [v for vs in tasks.values() for v in vs]
            last = max(versions, key=lambda v: v.date) if versions else None
            key = f"{vm.id}/{dept}"
            open_ = bool(tasks) and key in self._open_depts
            pill = StatusPill(st)
            pill.menu_requested.connect(
                lambda pos, d=dept: self._status_menu(pos, vm, d, None))
            row = FolderLine(
                cap(dept), None if st in INACTIVE else vm.hue, pill,
                f"{len(versions)} · {len(tasks)} task{'s' if len(tasks) != 1 else ''}"
                if versions else ("—" if not tasks else f"0 · {len(tasks)} task"),
                last.user if last else "",
                last.date.strftime("%Y-%m-%d") if last else "—",
                expandable=bool(tasks), open_=open_)
            row.set_selected(bool(sel and sel.get("type") == "dept"
                                  and sel.get("dept") == dept))
            row.clicked.connect(
                lambda d=dept: self.selection_changed.emit({"type": "dept", "dept": d}))
            row.opened.connect(lambda d=dept: self.nav_changed.emit({"dept": d}))
            row.toggled.connect(lambda k=key: self._toggle_dept(k))
            row.menu_requested.connect(
                lambda pos, d=dept: self._dept_menu(pos, vm, d))
            table.add_row(row)
            if open_:
                for task, tversions in tasks.items():
                    table.add_row(self._task_row(vm, dept, task, tversions, pad,
                                                 depth=1))
        host.lay.addWidget(table)
        host.lay.addStretch(1)
        host.lay.addLayout(self._add_row("Add department", self._request_dept))
        self._level_menu(host, [("Add department…", self._request_dept)])
        return host

    def _add_row(self, text: str, handler) -> QHBoxLayout:
        """A bottom-right 'Add …' button under a level."""
        row = QHBoxLayout()
        row.addStretch(1)
        add = btn(text, "plus")
        add.clicked.connect(lambda *_: handler())
        row.addWidget(add)
        return row

    def _request_dept(self) -> None:
        log.debug("menu: add department")
        self.dept_add_requested.emit()

    def _toggle_dept(self, key: str) -> None:
        if key in self._open_depts:
            self._open_depts.discard(key)
        else:
            self._open_depts.add(key)
        self.render()

    def _task_row(self, vm, dept: str, task: str, versions, pad: int,
                  depth: int = 0) -> FolderLine:
        last = versions[-1] if versions else None
        # a task inherits its department's status unless it has its own
        pill = StatusPill(vm.status_of(dept, task))
        pill.menu_requested.connect(
            lambda pos, t=task: self._status_menu(pos, vm, dept, t))
        sel = self.win.sel
        row = FolderLine(
            task, vm.hue, pill,
            (f"{len(versions)} · latest {vstr(last.version, pad)}" if last else "0"),
            last.user if last else "",
            last.date.strftime("%Y-%m-%d") if last else "—",
            depth=depth, mono=True)
        row.set_selected(bool(sel and sel.get("type") == "task"
                              and sel.get("dept") == dept and sel.get("task") == task))
        row.clicked.connect(
            lambda t=task: self.selection_changed.emit(
                {"type": "task", "dept": dept, "task": t}))
        row.opened.connect(
            lambda t=task: self.nav_changed.emit({"dept": dept, "task": t}))
        row.menu_requested.connect(
            lambda pos, t=task: self._task_menu(pos, vm, dept, t))
        return row

    # -- context menus --------------------------------------------------------

    def _menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setCursor(Qt.CursorShape.PointingHandCursor)
        return menu

    def _request_task(self, dept: str) -> None:
        log.debug("menu: add task in %s", dept)
        self.task_add_requested.emit(dept)

    def _build_status_menu(self, vm, dept: str, task: str | None) -> QMenu:
        if task:
            forced = task in vm.task_overrides.get(dept, {})
            auto = "Same as the department"
        else:
            forced = dept in vm.dept_overrides
            auto = "Automatic (from versions and publishes)"
        return status_menu(
            self, vm.status_of(dept, task), forced,
            lambda s: self.status_change_requested.emit(dept, task, s),
            auto_label=auto)

    def _status_submenu(self, menu: QMenu, vm, dept: str, task: str | None = None) -> None:
        sub = self._build_status_menu(vm, dept, task)
        sub.setTitle("Status" if not task else "Task status")
        menu.addMenu(sub)

    def status_menu_at(self, pos, vm, dept: str, task: str | None = None) -> None:
        """Entry point for other pages (the inspector's pills)."""
        self._status_menu(pos, vm, dept, task)

    def _status_menu(self, pos, vm, dept: str, task: str | None) -> None:
        log.debug("menu: status of %s%s", dept, f"/{task}" if task else "")
        self._build_status_menu(vm, dept, task).exec(pos)

    def _dept_menu(self, pos, vm, dept: str) -> None:
        log.debug("menu: department %s", dept)
        menu = self._menu()
        open_ = menu.addAction("Open")
        open_.triggered.connect(lambda *_: self.nav_changed.emit({"dept": dept}))
        add = menu.addAction("Add task…")
        add.triggered.connect(lambda *_: self._request_task(dept))
        self._status_submenu(menu, vm, dept)
        menu.addSeparator()
        folder = vm.entity.department_path(dept)
        show = menu.addAction("Open folder")
        show.setEnabled(folder.exists())
        show.triggered.connect(lambda *_: self.open_requested.emit(str(folder)))
        menu.exec(pos)

    def _task_menu(self, pos, vm, dept: str, task: str) -> None:
        log.debug("menu: task %s/%s", dept, task)
        menu = self._menu()
        open_ = menu.addAction("Open")
        open_.triggered.connect(
            lambda *_: self.nav_changed.emit({"dept": dept, "task": task}))
        add = menu.addAction("Add task…")   # a sibling in the same department
        add.triggered.connect(lambda *_: self._request_task(dept))
        self._status_submenu(menu, vm, dept, task)   # this task only
        menu.addSeparator()
        folder = vm.entity.scenefiles_path(dept, task)
        show = menu.addAction("Open folder")
        show.setEnabled(folder.exists())
        show.triggered.connect(lambda *_: self.open_requested.emit(str(folder)))
        menu.exec(pos)

    def _level_menu(self, host: QWidget, actions: list) -> None:
        """Right-click on the empty part of a level: the given
        ``(label, handler)`` entries."""
        host.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        def show(local):
            log.debug("menu: level background")
            menu = self._menu()
            for text, handler in actions:
                menu.addAction(text).triggered.connect(lambda *_, h=handler: h())
            menu.exec(host.mapToGlobal(local))

        host.customContextMenuRequested.connect(show)

    # -- level: tasks -----------------------------------------------------

    def _dept_level(self, vm, dept: str) -> QWidget:
        host = LevelHost()
        self._level_menu(host, [("Add task…", lambda: self._request_task(dept))])
        tasks = vm.depts.get(dept, {})
        host.header(f"Tasks in {cap(dept)}",
                    "Double-click a task to see its scene files · right-click to add one"
                    if tasks else "No tasks yet")
        if not tasks:
            empty = EmptyState(
                "folderOpen",
                f'Nothing in {dept} yet. Add a task (the first one is usually '
                f'"{DEFAULT_TASK}") or save a version to create it.')
            add = btn("Add task", "plus")
            add.clicked.connect(lambda *_: self._request_task(dept))
            empty.layout().addWidget(add, 0, Qt.AlignmentFlag.AlignHCenter)
            host.lay.addWidget(empty)
            host.lay.addStretch(1)
            return host
        table = FileTable(_FOLDER_COLS)
        pad = self.win.pvm.version_padding
        for task, versions in tasks.items():
            table.add_row(self._task_row(vm, dept, task, versions, pad))
        host.lay.addWidget(table)
        host.lay.addStretch(1)
        host.lay.addLayout(self._add_row("Add task", lambda: self._request_task(dept)))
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
