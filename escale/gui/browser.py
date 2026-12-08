"""Production page — breadcrumb path bar + folder-style drill-down:

entity → departments (list, expandable) → tasks (list) → scene files
(list / grid). Two ways to go down, both always there: **double-click** a
folder to dive into it (the path bar follows), or **unfold it in place**
with its arrow — a department shows its tasks, a task its softwares, a
software its versions — so a whole asset can be read on one screen.

Nothing lives only in a right-click: every row has a "…" at its end (the
same menu), an unfolded department ends with an *Add task* line, the page's
own actions are buttons in the footer bar. The lists take the keyboard:
Up / Down, Right / Left to unfold and fold, Enter to open, Backspace to go
up a level.
"""

from __future__ import annotations

import logging
from datetime import datetime

from qtpy.QtCore import QPoint, Qt, Signal
from qtpy.QtGui import QTransform
from qtpy.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from escale.core import filetypes
from escale.core.entity import DEFAULT_TASK
from escale.core.status import INACTIVE
from escale.gui import icons, theme
from escale.gui.thumb import ThumbWidget
from escale.gui.widgets import (
    OlderRow,
    fold,
    edge,
    Avatar,
    ColumnGrip,
    DragOut,
    ElidedLabel,
    EmptyState,
    FlowGridLayout,
    HoverMore,
    LatestTag,
    ListKeys,
    UserCell,
    more_spacer,
    when_label,
    PathBar,
    Seg2,
    StatusPill,
    Tag,
    btn,
    clear_layout,
    fmt_bytes,
    label,
    mark_selected,
    rel_time,
    status_menu,
    swap_widget,
    vstr,
)

log = logging.getLogger(__name__)


def cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def crumb_name(vm) -> str:
    """An asset or shot as the first crumb of a page: an asset by its own
    name, a shot with its sequence (shot numbers repeat across sequences)."""
    return vm.full_name if vm.kind == "shot" else vm.name


def _global_pos(event):
    """Screen position of a mouse event (Qt6 API, Qt5 fallback)."""
    try:
        return event.globalPosition().toPoint()
    except AttributeError:  # pragma: no cover - Qt5 bindings
        return event.globalPos()


# ---------------------------------------------------------------------------
# Tables (list views): (title, fixed width or -1 = stretch, min table width)
# ---------------------------------------------------------------------------

# scene files — Date/Size fold first, then Modified by (the handoff's
# container queries). Files carry no status: their task does.
# dates carry the hour: several versions land on the same day
DATE_FMT = "%Y-%m-%d %H:%M"   # the exact date: tooltips and the details panel
DATE_W = 108            # the Date column ("3 months ago"), header and rows alike


def _when(date) -> QLabel:
    """The Date cell of a row: said the way people say it (*yesterday*,
    *3 weeks ago*), the exact date and hour as tooltip. A plain text is
    shown as it is."""
    if isinstance(date, datetime) or date is None:
        return when_label(date, "dim")
    return label(str(date), "dim")
_COLS = [("Version", 72, 0), ("Modified by", -1, 520),
         ("Date", DATE_W, 760), ("Size", 70, 760)]
NAME_MIN = 160          # the name column can be dragged wider, never narrower
# departments and tasks
VERSIONS_W = 150        # "12 · latest v01.012"
STATUS_W = 158          # the longest status ("Waiting For Approval") and its arrow
_FOLDER_COLS = [("Status", STATUS_W, 520), ("Versions", VERSIONS_W, 0), ("Modified by", -1, 520),
                ("Date", DATE_W, 760)]


class FileRow(DragOut, HoverMore, QFrame):
    """One file of the task folder. Draggable out (``drag_paths`` set by the
    page): drop it on a file manager to copy, on Houdini to open/merge.
    *date_text*: a datetime (shown as "3 days ago") or a ready text.
    *tree*: the row sits in the departments / tasks table (a task unfolded
    in place): its cells then line up under that table's columns — nothing
    under Status (a file has none), version and size under Versions."""

    clicked = Signal()
    opened = Signal()
    menu_requested = Signal(object)   # global QPoint

    def __init__(self, filename: str, version_text: str, user: str, date_text: str,
                 size_text: str, latest: bool, kind_label: str = "",
                 conforms: bool = True, depth: int = 0, parent=None, tree: bool = False):
        super().__init__(parent)
        self._selected = False
        self.setFixedHeight(44 if tree else 48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16 + depth * 26, 0, 16, 0)
        lay.setSpacing(12)

        name_wrap = QHBoxLayout()
        name_wrap.setSpacing(10)
        self._ico = QLabel()
        self._ico.setPixmap(icons.icon_pixmap("file", theme.FAINT, 16))
        name_wrap.addWidget(self._ico)
        name = ElidedLabel(filename, "mono")
        name.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; font-weight: 600;'
            + ("" if conforms else f" color: {theme.MUTE};"))
        if not conforms:
            name.setToolTip("This name does not follow PROTOCOL — ESCALE lists it "
                            "but cannot version it")
        name_wrap.addWidget(name, 1)
        if kind_label:
            name_wrap.addWidget(Tag(kind_label, theme.SHOT_HUE if conforms else theme.FAINT))
        if latest and not tree:
            name_wrap.addWidget(LatestTag())
        host = QWidget()
        host.setLayout(name_wrap)
        host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._name_host = host
        lay.addWidget(host, 22)

        self._cols: list[QWidget] = []
        if tree:
            # under Status a file has no status of its own: the place holds
            # its LATEST tag, which leaves the name its whole column
            under_status = QWidget()
            sl = QHBoxLayout(under_status)
            sl.setContentsMargins(0, 0, 0, 0)
            if latest:
                sl.addWidget(LatestTag())
            sl.addStretch(1)
            under_status.setFixedWidth(STATUS_W)
            lay.addWidget(under_status)
            self._cols.append(under_status)
            ver = label(f"{version_text}  ·  {size_text}" if size_text else version_text, "mono")
            ver.setFixedWidth(VERSIONS_W)
        else:
            ver = label(version_text, "mono")
            ver.setFixedWidth(72)
        lay.addWidget(ver)
        self._cols.append(ver)

        userw = UserCell(user)
        lay.addWidget(userw, 11)
        self._cols.append(userw)

        date = _when(date_text)
        date.setFixedWidth(DATE_W)
        lay.addWidget(date)
        self._cols.append(date)

        if not tree:
            size = label(size_text, "dim")
            size.setFixedWidth(70)
            size.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lay.addWidget(size)
            self._cols.append(size)
        self.add_more(lay, "Open, save a version, the plugins' actions, open the folder")
        self._sync()

    def set_columns_visible(self, flags: list[bool]) -> None:
        for widget, on in zip(self._cols, flags):
            widget.setVisible(on)

    def set_name_width(self, px: int) -> None:
        self._name_host.setMinimumWidth(px)

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self.pin_more(on)
        self._sync()

    def _sync(self) -> None:
        bg = theme.SELECT if self._selected else "transparent"
        self.setStyleSheet(
            f"FileRow {{ background: {bg}; border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if self._selected else
               f"FileRow:hover {{ background: {theme.HOVER}; }}"))
        mark_selected(self, self._selected)
        self._ico.setPixmap(icons.icon_pixmap(
            "file", theme.INK if self._selected else theme.FAINT, 16))

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if self._drag_press(event):          # left press: decided on release
            return
        # emit last: the handler may rebuild the view and delete us
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(_global_pos(event))
        elif event.button() == Qt.MouseButton.LeftButton:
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


class FileCard(DragOut, QFrame):
    """A file of the grid view; same click / double-click / drag-out
    protocol as `FileRow`."""

    clicked = Signal()
    opened = Signal()

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if self._drag_press(event):
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        self._drag_move(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if self._drag_release(event):
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        event.accept()
        self._drag_cancel()
        if event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit()


class GroupRow(HoverMore, QFrame):
    """A software group at the files level — Houdini, Maya… — shown as a
    foldable folder, **closed until it is opened**: a task with many files
    starts as a short list of softwares. Display only: nothing of the kind
    exists on disk. Its columns carry the group's newest version, who, when
    and the total size; click anywhere to fold or unfold, the "…" (or a
    right-click) for the files menu."""

    toggled = Signal()
    menu_requested = Signal(object)   # global QPoint

    def __init__(self, title: str, count: int, version_text: str, user: str,
                 date_text, size_text: str, open_: bool, hue: str, parent=None,
                 depth: int = 0, tree: bool = False):
        """*depth* / *tree*: the group sits under a task unfolded in place,
        in the departments / tasks table (see `FileRow`)."""
        super().__init__(parent)
        self._open = open_
        self._hue = hue
        self._selected = False
        self._tree = tree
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
        name = ElidedLabel(title)
        name.setStyleSheet("font-weight: 600;")
        name_wrap.addWidget(name, 1)
        name_wrap.addWidget(label(f"{count} file{'s' if count != 1 else ''}", "dim small"))
        host = QWidget()
        host.setLayout(name_wrap)
        host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._name_host = host
        lay.addWidget(host, 22)

        self._cols: list[QWidget] = []
        if tree:
            blank = QWidget()
            blank.setFixedWidth(STATUS_W)
            lay.addWidget(blank)
            self._cols.append(blank)
            ver = label(f"{version_text}  ·  {size_text}" if size_text else version_text, "mono")
            ver.setFixedWidth(VERSIONS_W)
        else:
            ver = label(version_text, "mono")
            ver.setFixedWidth(72)
        lay.addWidget(ver)
        self._cols.append(ver)

        userw = UserCell(user)
        lay.addWidget(userw, 11)
        self._cols.append(userw)

        date = _when(date_text)
        date.setFixedWidth(DATE_W)
        lay.addWidget(date)
        self._cols.append(date)

        if not tree:
            size = label(size_text, "dim")
            size.setFixedWidth(70)
            size.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lay.addWidget(size)
            self._cols.append(size)
        self.add_more(lay, "Save a version, the plugins' actions, open the folder")
        self._sync()

    def set_columns_visible(self, flags: list[bool]) -> None:
        for widget, on in zip(self._cols, flags):
            widget.setVisible(on)

    def set_name_width(self, px: int) -> None:
        self._name_host.setMinimumWidth(px)

    def set_selected(self, on: bool) -> None:
        """The keyboard is on this group (it cannot be clicked into a
        selection: a click folds or unfolds it)."""
        self._selected = on
        self.pin_more(on)
        self._sync()

    def _sync(self) -> None:
        chev = icons.icon_pixmap("chev", theme.FAINT, 12)
        if self._open:
            chev = chev.transformed(QTransform().rotate(90))
        self._chev.setPixmap(chev)
        self._ico.setPixmap(icons.icon_pixmap(
            "folderOpen" if self._open else "folder", self._hue, 16))
        mark_selected(self, self._selected)
        # at the files level a group is a band; under a task unfolded in place
        # it is one more line of the tree
        ground = theme.SELECT if self._selected else (
            "transparent" if self._tree else theme.PANEL2)
        self.setStyleSheet(
            f"GroupRow {{ background: {ground}; border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if self._selected else f"GroupRow:hover {{ background: {theme.HOVER}; }}"))

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler rebuilds the view and deletes us
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(_global_pos(event))
        elif event.button() == Qt.MouseButton.LeftButton:
            self.toggled.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        # no super(): it would re-send a press and fold the group right back
        event.accept()


class FileTable(QFrame):
    """Rounded table with a header, responsive column hiding and a draggable
    name column (the grip after NAME; ``name_resized`` reports the width)."""

    name_resized = Signal(int)

    def __init__(self, cols=_COLS, name_width: int | None = None, parent=None):
        super().__init__(parent)
        self._cols = cols
        self._name_width = name_width
        self.setStyleSheet(
            f"FileTable {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f"border-radius: {theme.RADIUS_LG}px; }}")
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
            f"border-top-left-radius: {theme.RADIUS_LG}px; border-top-right-radius: {theme.RADIUS_LG}px;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(12)
        name_h = label("NAME", "sec-title")
        self._name_head = name_h
        hl.addWidget(name_h, 22)
        self._grip = ColumnGrip(name_width or NAME_MIN, NAME_MIN)
        self._grip.resized.connect(self._on_name_resized)
        hl.addWidget(self._grip)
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
        hl.addWidget(more_spacer())          # above the rows' "…" buttons
        self._lay.addWidget(head)

    def add_row(self, row) -> None:
        if hasattr(row, "set_name_width"):      # a fold line has no columns
            self.rows.append(row)
            if self._name_width:
                row.set_name_width(self._name_width)
        self._lay.addWidget(row)

    def _on_name_resized(self, px: int) -> None:
        self._name_width = px
        self._name_head.setMinimumWidth(px)
        for row in self.rows:
            row.set_name_width(px)
        self.name_resized.emit(px)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._name_width:
            self._name_head.setMinimumWidth(self._name_width)
        else:
            self._grip.set_current(self._name_head.width())

    def resizeEvent(self, event) -> None:
        w = self.width()
        flags = [w >= min_w for _t, _w, min_w in self._cols]
        for row in self.rows:
            row.set_columns_visible(flags)
        for col, on in zip(self._header_cols, flags):
            col.setVisible(on)
        super().resizeEvent(event)


class FolderLine(HoverMore, QFrame):
    """One department or task in a list: chevron (expandable rows), tinted
    folder icon, name, then the _FOLDER_COLS. Left click selects — and the
    page unfolds the line with it (`BrowserPage._click_line`) —, double
    click opens, the chevron expands in place; the "…" at its end (or a
    right click) asks for the menu."""

    clicked = Signal()
    opened = Signal()
    toggled = Signal()
    menu_requested = Signal(object)   # global QPoint

    def __init__(self, name: str, hue: str | None, pill: QWidget, versions_text: str,
                 user: str, date_text, depth: int = 0, expandable: bool = False,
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
            (f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; ' if mono else "")
            + "font-weight: 600;")
        name_wrap.addWidget(title, 1)
        host = QWidget()
        host.setLayout(name_wrap)
        host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._name_host = host
        lay.addWidget(host, 22)

        self._cols: list[QWidget] = []
        stat = QWidget()
        sl = QHBoxLayout(stat)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(pill)
        sl.addStretch(1)
        stat.setFixedWidth(STATUS_W)
        lay.addWidget(stat)
        self._cols.append(stat)

        ver = label(versions_text, "mono")
        ver.setFixedWidth(VERSIONS_W)
        lay.addWidget(ver)
        self._cols.append(ver)

        userw = UserCell(user)
        lay.addWidget(userw, 11)
        self._cols.append(userw)

        date = _when(date_text)
        date.setFixedWidth(DATE_W)
        lay.addWidget(date)
        self._cols.append(date)
        self.add_more(lay, "Open, add a task, change the status, open the folder")
        self._sync()

    def set_columns_visible(self, flags: list[bool]) -> None:
        for widget, on in zip(self._cols, flags):
            widget.setVisible(on)

    def set_name_width(self, px: int) -> None:
        self._name_host.setMinimumWidth(px)

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self.pin_more(on)
        self._sync()

    def _sync(self) -> None:
        if self._expandable:
            chev = icons.icon_pixmap("chev", theme.FAINT, 12)
            if self._open:
                chev = chev.transformed(QTransform().rotate(90))
            self._chev.setPixmap(chev)
        else:
            self._chev.clear()
        color = self._hue or (theme.INK if self._selected else theme.FAINT)
        self._ico.setPixmap(icons.icon_pixmap(
            "folderOpen" if self._open else "folder", color, 16))
        mark_selected(self, self._selected)
        bg = theme.SELECT if self._selected else "transparent"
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


class AddLine(QFrame):
    """The last line of an unfolded group: *+ Add task*. What used to be
    found only by right-clicking the department is now the line where the
    new thing will appear."""

    clicked = Signal()

    def __init__(self, text: str, depth: int = 0, parent=None):
        super().__init__(parent)
        self.setFixedHeight(38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("addLine")
        self.setStyleSheet(
            f"#addLine {{ background: transparent; border-bottom: 1px solid {theme.LINE}; }}"
            f"#addLine:hover {{ background: {theme.HOVER}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16 + depth * 26 + 24, 0, 16, 0)     # under the folder icons
        lay.setSpacing(8)
        plus = QLabel()
        plus.setFixedSize(18, 18)
        plus.setAlignment(Qt.AlignmentFlag.AlignCenter)
        plus.setPixmap(icons.icon_pixmap("plus", theme.MUTE, 14))
        lay.addWidget(plus)
        text_l = label(text, "dim")
        text_l.setStyleSheet(f"font-weight: 600; color: {theme.MUTE};")
        lay.addWidget(text_l)
        lay.addStretch(1)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
                event.position().toPoint() if hasattr(event, "position") else event.pos()):
            self.clicked.emit()          # last: a dialog opens, then the page rebuilds


class _NoteLine(QFrame):
    """A quiet line inside a table: says why nothing is listed here."""

    def __init__(self, text: str, depth: int = 0, parent=None):
        super().__init__(parent)
        self.setFixedHeight(36)
        self.setObjectName("noteLine")
        self.setStyleSheet(f"#noteLine {{ border-bottom: 1px solid {theme.LINE}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16 + depth * 26 + 24, 0, 16, 0)
        lay.addWidget(label(text, "faint small"))
        lay.addStretch(1)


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


class BrowserPage(ListKeys, QWidget):
    """The Production main column (path bar + current level)."""

    selection_changed = Signal(object)   # sel dict or None
    nav_changed = Signal(dict)
    save_requested = Signal()
    open_requested = Signal(str)
    view_changed = Signal(str)
    task_add_requested = Signal(str)     # department
    dept_add_requested = Signal()
    status_change_requested = Signal(str, object, object)   # dept, task | None, status | None
    file_action_requested = Signal(object, str, str)   # plugin handler, dept, task

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self._open_depts: set[str] = set()   # "<entity id>/<dept>" expanded in place
        self._open_tasks: set[str] = set()     # "<entity id>/<dept>/<task>" unfolded in place
        self._open_groups: set[str] = set()    # "<entity>/<dept>/<task>/<dcc>" unfolded
        self._older_open: set[str] = set()     # groups whose older versions are shown
        self._revealed = None                  # the selected file its group was last opened for
        self.keys_reset()                      # the rows of the level, for the keyboard
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("ring", "off")        # the selected line shows where the keyboard is
        self._grid_older = False               # the grid shows every version, not only latest
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.jumped.connect(self._jump)
        self.pathbar.searched.connect(self._search)
        lay.addWidget(self.pathbar)
        self.query = ""         # what the search field keeps of the level in view
        self._query_level = None   # (entity, department, task) it was typed at
        self.show_all = False   # every file of the folder, not only software files
        self._all_key = None    # (entity, dept, task) the switch was last used in
        self._name_width: int | None = None   # dragged width of the NAME column
        self._seg = Seg2([("list", "list"), ("grid", "grid")], "list")
        self._seg.changed.connect(self.view_changed.emit)
        self.pathbar.add_right(self._seg)
        # plain here: the red one is in the panel's footer (one main action a screen)
        save = btn("Save version", "save")
        save.setToolTip("Save the next version of this task (Ctrl+S)")
        save.clicked.connect(self.save_requested.emit)
        self.pathbar.add_right(save)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)     # the page takes the keys
        lay.addWidget(self.scroll, 1)

        # the page's actions (Add department, Add task, All files) live in a
        # bar pinned at the bottom: the same height as the inspector's, so
        # the buttons of both sit on one line and the hairline runs across
        self._footer = QWidget()
        self._footer.setFixedHeight(theme.FOOTER_H)
        edge(self._footer, "top")
        self._footer_lay = QHBoxLayout(self._footer)
        self._footer_lay.setContentsMargins(theme.GUTTER, 0, theme.GUTTER, 0)
        self._footer_lay.setSpacing(theme.SPACE)
        self._footer_lay.addStretch(1)
        lay.addWidget(self._footer)

    # -- rendering -----------------------------------------------------

    def _footer_clear(self) -> None:
        clear_layout(self._footer_lay)
        self._footer_lay.addStretch(1)

    def _footer_add(self, widget: QWidget) -> None:
        """Put an action at the right of the page's footer bar."""
        self._footer_lay.addWidget(widget)

    def _toggle_all(self, on: bool) -> None:
        self.show_all = bool(on)
        log.debug("all files: %s", self.show_all)
        self.render()

    def _table(self, cols=_COLS) -> FileTable:
        table = FileTable(cols, name_width=self._name_width)
        table.name_resized.connect(self._set_name_width)
        return table

    def _set_name_width(self, px: int) -> None:
        self._name_width = px

    def _all_files_switch(self) -> None:
        """The 'All files' checker of the files level, in the footer bar."""
        box = QCheckBox("All files")
        box.setCursor(Qt.CursorShape.PointingHandCursor)
        box.setToolTip("Show every file in the task folder, whatever its type — "
                       "by default only the studio's software files are listed")
        box.setChecked(self.show_all)
        box.toggled.connect(self._toggle_all)
        self._footer_add(box)

    def _search(self, text: str) -> None:
        """The search field of the path bar: keep the lines of the level in
        view that hold *text* — a department by its name or one of its
        tasks', a task by its name, a file by its name, its note or who
        saved it."""
        self.query = (text or "").strip().lower()
        self.render()

    def _matches(self, *texts) -> bool:
        return not self.query or any(self.query in str(t or "").lower() for t in texts)

    def _no_match(self, host) -> None:
        host.lay.addWidget(EmptyState(
            "search", f"Nothing here matches \u201c{self.pathbar.search.text().strip()}\u201d."))

    def render(self) -> None:
        win = self.win
        vm = win.entity
        level = (vm.id if vm is not None else None, win.nav.get("dept"), win.nav.get("task"))
        if level != self._query_level:
            # another asset, another folder: what was typed was for the last one
            self._query_level = level
            if self.query or self.pathbar.search.text():
                self.query = ""
                self.pathbar.search.blockSignals(True)
                self.pathbar.search.clear()
                self.pathbar.search.blockSignals(False)
        self._footer_clear()
        self.keys_reset()
        at_files = bool(vm and win.nav.get("task"))
        if at_files:
            key = (vm.id, win.nav.get("dept"), win.nav.get("task"))
            if key != self._all_key:
                self._all_key = key
                self.show_all = False      # a new folder starts with software files
        self._seg.setVisible(at_files)
        self._render_crumbs()
        if vm is None:
            swap_widget(self.scroll, EmptyState(
                "folderOpen",
                "Choose an asset or shot in the left panel to browse its "
                "departments, tasks and scene files."), key=None)
            return
        nav = win.nav
        log.debug("browser level: %s nav=%s sel=%s view=%s", vm.full_name, nav,
                  win.sel, win.view)
        # the same level redrawn keeps its scroll; another level starts at the top
        level = (vm.id, nav.get("dept"), nav.get("task"), win.view if at_files else "")
        if not nav.get("dept"):
            swap_widget(self.scroll, self._entity_level(vm), key=level)
        elif not nav.get("task"):
            swap_widget(self.scroll, self._dept_level(vm, nav["dept"]), key=level)
        else:
            swap_widget(self.scroll, self._file_level(vm, nav["dept"], nav["task"]), key=level)
        self._show_selected()

    def _render_crumbs(self) -> None:
        """Where we are, starting at the asset or shot — the project and the
        tab are already said by the left panel and the tab bar."""
        win = self.win
        vm = win.entity
        if vm is None:
            self.pathbar.set_crumbs([{"label": "No asset or shot selected", "quiet": True}])
            return
        crumbs = [{"label": crumb_name(vm), "icon": "cube" if vm.kind == "asset" else "clap"}]
        if win.nav.get("dept"):
            crumbs.append({"label": cap(win.nav["dept"]), "icon": "folder"})
        if win.nav.get("task"):
            crumbs.append({"label": win.nav["task"], "icon": "folder"})
        self.pathbar.set_crumbs(crumbs)

    def _jump(self, index: int) -> None:
        if index <= 0:
            self.nav_changed.emit({})
        elif index == 1:
            self.nav_changed.emit({"dept": self.win.nav.get("dept")})

    def go_up(self) -> None:
        """One level up (Backspace, Esc): files → tasks → departments."""
        nav = self.win.nav
        if nav.get("task"):
            self.nav_changed.emit({"dept": nav.get("dept")})
        elif nav.get("dept"):
            self.nav_changed.emit({})

    # -- keyboard ---------------------------------------------------------

    def _key_row(self, row, sel: dict, selected: bool, open_=None, toggle=None,
                 is_open=None, parent: dict | None = None) -> None:
        """Register a row of the level for the keyboard (`ListKeys`): the
        arrows select *sel*; *parent* is the selection of the line it sits
        under (Left goes there when there is nothing to fold)."""
        self.key_row(row, lambda s=sel: self.selection_changed.emit(s), selected,
                     open_=open_, toggle=toggle, is_open=is_open,
                     parent=(lambda s=parent: self.selection_changed.emit(s))
                     if parent else None)

    def _show_selected(self) -> None:
        self.keys_show_selected(self.scroll)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if self.keys_press(event):
            pass
        elif key == Qt.Key.Key_Backspace:
            self.go_up()
        elif key in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() + (bar.pageStep() if key == Qt.Key.Key_PageDown
                                        else -bar.pageStep()))
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def shows_task(self, dept: str, task: str) -> bool:
        """Are the files of *dept/task* in view — at the files level, or
        because the task is unfolded in place?"""
        vm, nav = self.win.entity, self.win.nav
        if vm is None:
            return False
        if nav.get("task"):
            return nav.get("dept") == dept and nav.get("task") == task
        if f"{vm.id}/{dept}/{task}" not in self._open_tasks:
            return False
        return nav.get("dept") == dept or (
            not nav.get("dept") and f"{vm.id}/{dept}" in self._open_depts)

    def reveal_dept(self, dept: str) -> None:
        """Unfold *dept* in the departments list (a task was just added)."""
        vm = self.win.entity
        if vm is not None and not self.win.nav.get("dept"):
            self._open_depts.add(f"{vm.id}/{dept}")

    def reveal_file(self, dept: str, task: str, path) -> None:
        """Unfold the software group *path* belongs to (a version was just
        saved: it must be seen)."""
        vm = self.win.entity
        if vm is not None:
            self._open_groups.add(f"{vm.id}/{dept}/{task}/{filetypes.detect(path).id}")

    # -- level: departments ---------------------------------------------

    def _entity_level(self, vm) -> QWidget:
        host = LevelHost()
        started = sum(1 for s in vm.dept_status.values() if s not in INACTIVE)
        if not vm.dept_order:
            # nothing created yet: say so, and offer the one thing to do
            planned = " · ".join(cap(d) for d in vm.dept_planned)
            host.header("Departments", "none yet")
            add = btn("Add department", "plus")
            add.clicked.connect(lambda *_: self._request_dept())
            host.lay.addWidget(EmptyState(
                "folder", "A department appears here once it is created.",
                title="No department yet",
                pill_text=f"Planned: {planned}" if planned else "", action=add))
            host.lay.addStretch(1)
            self._add_row("Add department", self._request_dept)
            self._level_menu(host, [("Add department…", self._request_dept)])
            return host
        host.header("Departments", f"{started} of {len(vm.dept_order)} started")
        table = self._table(_FOLDER_COLS)
        sel = self.win.sel
        pad = self.win.pvm.version_padding
        shown = [d for d in vm.dept_order if self._matches(d, *vm.depts.get(d, {}))]
        if not shown:
            self._no_match(host)
        for dept in shown:
            st = vm.dept_status.get(dept, "todo")
            tasks = vm.depts.get(dept, {})
            versions = [v for vs in tasks.values() for v in vs]
            last = max(versions, key=lambda v: v.date) if versions else None
            key = f"{vm.id}/{dept}"
            open_ = key in self._open_depts
            pill = StatusPill(st)
            pill.menu_requested.connect(
                lambda pos, d=dept: self._status_menu(pos, vm, d, None))
            row = FolderLine(
                cap(dept), theme.STATUS_COLORS.get(st, theme.FAINT), pill,
                f"{len(versions)} · {len(tasks)} task{'s' if len(tasks) != 1 else ''}"
                if versions else ("—" if not tasks else f"0 · {len(tasks)} task"),
                last.user if last else "",
                last.date if last else None,
                expandable=True, open_=open_)
            picked = bool(sel and sel.get("type") == "dept" and sel.get("dept") == dept)
            row.set_selected(picked)
            row.clicked.connect(
                lambda d=dept, k=key, o=open_, p=picked: self._click_line(
                    self._open_depts, k, o, p, {"type": "dept", "dept": d}))
            row.opened.connect(lambda d=dept: self.nav_changed.emit({"dept": d}))
            row.toggled.connect(lambda k=key: self._toggle_dept(k))
            row.menu_requested.connect(
                lambda pos, d=dept: self._dept_menu(pos, vm, d))
            table.add_row(row)
            self._key_row(row, {"type": "dept", "dept": dept}, picked,
                          open_=lambda d=dept: self.nav_changed.emit({"dept": d}),
                          toggle=lambda k=key: self._toggle_dept(k), is_open=open_)
            if open_:
                for task, tversions in tasks.items():
                    self._add_task(table, vm, dept, task, tversions, pad, depth=1)
                # the visible way to add a task: where the new one will appear
                add = AddLine("Add task", depth=1)
                add.clicked.connect(lambda d=dept: self._request_task(d))
                table.add_row(add)
        host.lay.addWidget(table)
        host.lay.addStretch(1)
        self._add_row("Add department", self._request_dept)
        self._level_menu(host, [("Add department…", self._request_dept)])
        return host

    def _add_row(self, text: str, handler) -> None:
        """An 'Add …' button of a level, in the footer bar."""
        add = btn(text, "plus")
        add.clicked.connect(lambda *_: handler())
        self._footer_add(add)

    def _request_dept(self) -> None:
        log.debug("menu: add department")
        self.dept_add_requested.emit()

    def _click_line(self, opened: set, key: str, is_open: bool, picked: bool,
                    sel: dict) -> None:
        """One click on a department or a task **selects it and unfolds
        it** — no arrow to aim at, no double click. A line that is already
        open is only selected; clicked again while selected, it folds. (The
        arrow still folds and unfolds without selecting.) The open state is
        set first and the selection said last: the selection redraws the
        list, and this row with it."""
        if not is_open:
            opened.add(key)
        elif picked:
            opened.discard(key)
        self.selection_changed.emit(sel)

    def _toggle_dept(self, key: str) -> None:
        if key in self._open_depts:
            self._open_depts.discard(key)
        else:
            self._open_depts.add(key)
        self.render()

    def _toggle_task(self, key: str) -> None:
        if key in self._open_tasks:
            self._open_tasks.discard(key)
        else:
            self._open_tasks.add(key)
        self.render()

    def _toggle_grid_older(self, on: bool) -> None:
        self._grid_older = bool(on)
        self.render()

    def _toggle_older(self, key: str, open_: bool) -> None:
        (self._older_open.add if open_ else self._older_open.discard)(key)
        self.render()

    def _toggle_group(self, key: str) -> None:
        if key in self._open_groups:
            self._open_groups.discard(key)
        else:
            self._open_groups.add(key)
        self.render()

    def _files_more(self, vm, dept: str, task: str) -> None:
        """The files level's *More* button, in the footer: what the
        right-click on the background offers (a plugin's *Create scene*,
        *Open folder*…), where it can be seen."""
        more = btn("More", "dots")
        more.setToolTip("Create a scene with a plugin, open the folder…")
        more.clicked.connect(lambda *_: self._files_menu_at(
            more.mapToGlobal(QPoint(0, 0)), vm, dept, task, above=True))
        self._footer_add(more)

    @staticmethod
    def _group_by_software(files) -> list[tuple[str, list]]:
        """``[(dcc id, [files…])]`` in the studio's software order
        (``filetypes.DCC_TYPES``), *other* last; each group keeps the incoming
        order (newest first)."""
        order = {k: i for i, k in enumerate(filetypes.DCC_TYPES)}
        groups: dict[str, list] = {}
        for f in files:
            groups.setdefault(f.dcc, []).append(f)
        return sorted(groups.items(), key=lambda kv: order.get(kv[0], len(order)))

    def _files_menu_at(self, pos, vm, dept: str, task: str, above: bool = False) -> None:
        """The files-level menu (Save version, plugins, Open folder) at *pos*
        — for a group row, which is no file. *above*: open it over *pos*
        (the footer's More button)."""
        menu = self._menu()
        self._fill_menu(menu, self._files_items(vm, dept, task))
        if above:
            pos = QPoint(pos.x(), pos.y() - menu.sizeHint().height() - 4)
        menu.exec(pos)

    def _add_task(self, table, vm, dept: str, task: str, versions, pad: int,
                  depth: int = 0) -> None:
        """A task's line in *table* — and, when it is unfolded in place, its
        softwares and their versions under it (the files level, without
        leaving the list). Double-click still dives into the task."""
        last = versions[-1] if versions else None
        # a task inherits its department's status unless it has its own
        st = vm.status_of(dept, task)
        pill = StatusPill(st)
        pill.menu_requested.connect(
            lambda pos, t=task: self._status_menu(pos, vm, dept, t))
        sel = self.win.sel
        n_files = len(vm.files_for(dept, task))
        count = (f"{len(versions)} · latest {vstr(last.version, pad)}" if last else "0")
        if n_files > len(versions):
            count = f"{len(versions)} · {n_files} files"
        key = f"{vm.id}/{dept}/{task}"
        open_ = key in self._open_tasks
        row = FolderLine(
            task, theme.STATUS_COLORS.get(st, theme.FAINT), pill, count,
            last.user if last else "",
            last.date if last else None,
            depth=depth, mono=True, expandable=True, open_=open_)
        picked = bool(sel and sel.get("type") == "task"
                      and sel.get("dept") == dept and sel.get("task") == task)
        row.set_selected(picked)
        self._key_row(row, {"type": "task", "dept": dept, "task": task}, picked,
                      open_=lambda t=task: self.nav_changed.emit({"dept": dept, "task": t}),
                      toggle=lambda k=key: self._toggle_task(k), is_open=open_,
                      parent={"type": "dept", "dept": dept} if depth else None)
        row.clicked.connect(
            lambda t=task, k=key, o=open_, p=picked: self._click_line(
                self._open_tasks, k, o, p, {"type": "task", "dept": dept, "task": t}))
        row.opened.connect(
            lambda t=task: self.nav_changed.emit({"dept": dept, "task": t}))
        row.toggled.connect(lambda k=key: self._toggle_task(k))
        row.menu_requested.connect(
            lambda pos, t=task: self._task_menu(pos, vm, dept, t))
        table.add_row(row)
        if not open_:
            return
        files = list(reversed(vm.files_for(dept, task)))      # software files, newest first
        if files:
            self._add_files(table, vm, dept, task, files, depth=depth + 1, tree=True)
        else:
            table.add_row(_NoteLine("No software file yet — save a version to start",
                                    depth + 1))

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

    def _fill_menu(self, menu: QMenu, actions: list) -> None:
        """Add ``(label, handler)`` entries; a ``(label, [entries])`` pair
        becomes a submenu, ``(label, None)`` a greyed-out line and ``None``
        a separator."""
        for item in actions:
            if item is None:
                menu.addSeparator()
                continue
            text, handler = item
            if isinstance(handler, list):
                sub = menu.addMenu(text)
                sub.setCursor(Qt.CursorShape.PointingHandCursor)
                self._fill_menu(sub, handler)
            elif handler is None:
                menu.addAction(text).setEnabled(False)
            else:
                menu.addAction(text).triggered.connect(lambda *_, h=handler: h())

    def _level_menu(self, host: QWidget, actions: list) -> None:
        """Right-click on the empty part of a level: the given entries
        (see :meth:`_fill_menu`)."""
        host.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        def show(local):
            log.debug("menu: level background")
            menu = self._menu()
            self._fill_menu(menu, actions)
            menu.exec(host.mapToGlobal(local))

        host.customContextMenuRequested.connect(show)

    # -- level: files — menus --------------------------------------------

    def _plugin_items(self, dept: str, task: str) -> list:
        """The plugins' entries for the files level, grouped into submenus:
        the fixed ones (``window.register_file_action``, e.g. Houdini ▸
        Create empty scene) then the computed submenus
        (``window.register_file_menu``, e.g. Houdini ▸ Preset scenes ▸ OSM ▸ …).
        Every leaf runs through ``file_action_requested`` as ``handler(dept, task)``."""

        def wrap(entries: list) -> list:
            out = []
            for item in entries:
                if item is None:
                    out.append(None)
                    continue
                text, handler = item
                if isinstance(handler, list):
                    out.append((text, wrap(handler)))
                elif handler is None:
                    out.append((text, None))
                else:
                    out.append((text, lambda h=handler:
                                self.file_action_requested.emit(h, dept, task)))
            return out

        groups: dict[str, list] = {}
        for group, text, handler in self.win.file_actions:
            groups.setdefault(group, []).append(
                (text, lambda h=handler: self.file_action_requested.emit(h, dept, task)))
        for group, text, provider in getattr(self.win, "file_menus", []):
            entries = wrap(self.win.file_menu_entries(provider, dept, task))
            bucket = groups.setdefault(group, [])
            if bucket and bucket[-1] is not None:
                bucket.append(None)
            bucket.append((text, entries))
        items = []
        for group, entries in groups.items():
            if group:
                items.append((group, entries))
            else:
                items.extend(entries)
        return items

    def _files_items(self, vm, dept: str, task: str) -> list:
        """The files level's own entries + the plugins'."""
        folder = vm.entity.scenefiles_path(dept, task)
        items = [("Save version…", self.save_requested.emit)]
        plugin_items = self._plugin_items(dept, task)
        if plugin_items:
            items.append(None)
            items.extend(plugin_items)
        items.append(None)
        items.append(("Open folder", lambda: self.open_requested.emit(str(folder))))
        return items

    def _file_menu(self, pos, vm, dept: str, task: str, f) -> None:
        log.debug("menu: file %s", f.filename)
        menu = self._menu()
        open_ = menu.addAction("Open")
        open_.triggered.connect(lambda *_: self.open_requested.emit(str(f.path)))
        self._fill_menu(menu, self._files_items(vm, dept, task))
        menu.exec(pos)

    # -- level: tasks -----------------------------------------------------

    def _dept_level(self, vm, dept: str) -> QWidget:
        host = LevelHost()
        self._level_menu(host, [("Add task…", lambda: self._request_task(dept))])
        tasks = vm.depts.get(dept, {})
        n = len(tasks)
        host.header(f"Tasks in {cap(dept)}",
                    f"{n} task{'s' if n != 1 else ''}" if tasks else "No tasks yet")
        if not tasks:
            add = btn("Add task", "plus")
            add.clicked.connect(lambda *_: self._request_task(dept))
            host.lay.addWidget(EmptyState(
                "folderOpen",
                f'Nothing in {dept} yet. Add a task (the first one is usually '
                f'"{DEFAULT_TASK}") or save a version to create it.', action=add))
            host.lay.addStretch(1)
            self._add_row("Add task", lambda: self._request_task(dept))
            return host
        table = self._table(_FOLDER_COLS)
        pad = self.win.pvm.version_padding
        if not any(self._matches(task) for task in tasks):
            self._no_match(host)
        for task, versions in tasks.items():
            if self._matches(task):
                self._add_task(table, vm, dept, task, versions, pad)
        host.lay.addWidget(table)
        host.lay.addStretch(1)
        self._add_row("Add task", lambda: self._request_task(dept))
        return host

    # -- level: files ------------------------------------------------------

    def _file_level(self, vm, dept: str, task: str) -> QWidget:
        """The files of a task: the studio's software files by default, every
        file with *All files* — versioned ones first, newest on top; names
        outside PROTOCOL dimmed. Files carry no status: the task does."""
        files = list(reversed(vm.files_for(dept, task, everything=self.show_all)))
        everything = len(files)
        if self.query:
            files = [f for f in files
                     if self._matches(getattr(f, "filename", ""), getattr(f, "comment", ""),
                                      getattr(f, "user", ""))]
        versions = [f for f in files if f.conforms]
        if self.query and everything and not files:
            host = LevelHost()
            self._level_menu(host, self._files_items(vm, dept, task))
            self._no_match(host)
            host.lay.addStretch(1)
            self._all_files_switch()
            self._files_more(vm, dept, task)
            return host
        if self.win.view == "grid":
            # the grid folds the same way: one card per software (its latest
            # version) unless "Older versions" is ticked in the footer
            chosen = (self.win.sel or {}).get("filename")
            shown_files, hidden, seen = [], 0, set()
            for f in files:                               # newest first
                if (f.conforms and f.dcc in seen and f.filename != chosen
                        and not self._grid_older):
                    hidden += 1
                    continue
                if f.conforms:
                    seen.add(f.dcc)
                shown_files.append(f)
            host = self._file_grid(vm, dept, task, shown_files)
            if hidden or self._grid_older:
                box = QCheckBox("Older versions" + (f"  {hidden}" if hidden else ""))
                box.setCursor(Qt.CursorShape.PointingHandCursor)
                box.setToolTip("Show every version, not only the latest of each software")
                box.setChecked(self._grid_older)
                box.toggled.connect(self._toggle_grid_older)
                self._footer_add(box)
            self._all_files_switch()
            self._files_more(vm, dept, task)
            self._level_menu(host, self._files_items(vm, dept, task))
            return host
        host = LevelHost()
        self._level_menu(host, self._files_items(vm, dept, task))
        if not files:
            hidden = len(vm.files_for(dept, task, everything=True))
            text = (f"No software files in {task}." +
                    (f" {hidden} other file{'s' if hidden != 1 else ''} in the folder — "
                     f"tick All files to see them." if hidden else
                     " Save a version to start."))
            if self.show_all:
                text = f"The {task} folder is empty."
            save = btn("Save version", "save")
            save.clicked.connect(self.save_requested.emit)
            host.lay.addWidget(EmptyState("file", text, action=None if hidden else save))
            host.lay.addStretch(1)
            self._all_files_switch()
            self._files_more(vm, dept, task)
            return host
        odd = len(files) - len(versions)
        host.header(f"{len(files)} file{'s' if len(files) != 1 else ''}",
                    f"{len(versions)} PROTOCOL version{'s' if len(versions) != 1 else ''}"
                    + (f" · {odd} other file{'s' if odd != 1 else ''} (dimmed — outside "
                       f"the naming convention)" if odd else "")
                    + (" · every file type" if self.show_all else " · software files"))
        table = self._table()
        self._add_files(table, vm, dept, task, files)
        host.lay.addWidget(table)
        host.lay.addStretch(1)
        self._all_files_switch()
        self._files_more(vm, dept, task)
        return host

    def _add_files(self, table, vm, dept: str, task: str, files, depth: int = 0,
                   tree: bool = False) -> None:
        """The files of a task as rows of *table*: one foldable group per
        software, its latest version in view, the older ones behind a line.
        Used by the files level (*depth* 0) and by a task unfolded in place
        in the departments / tasks list (*tree*: the cells follow that
        table's columns)."""
        pad = self.win.pvm.version_padding
        sel = self.win.sel
        here = bool(sel and sel.get("dept") == dept and sel.get("task") == task)
        versions = [f for f in files if f.conforms]
        latest = versions[0].filename if versions else None
        task_sel = {"type": "task", "dept": dept, "task": task} if tree else None
        # one foldable group per software (display only — no folder on disk),
        # closed until it is opened — or until it holds the selected file
        chosen_any = None
        if here and sel.get("type") == "file":      # by name, or by version alone
            chosen_any = sel.get("filename") or next(
                (f.filename for f in versions if f.version == sel.get("version")), None)
        for dcc, group in self._group_by_software(files):
            key = f"{vm.id}/{dept}/{task}/{dcc}"
            if chosen_any and any(f.filename == chosen_any for f in group) \
                    and self._revealed != (key, chosen_any):
                # a file was just selected (saved, picked in Activity): show it —
                # once: the group can still be folded afterwards
                self._revealed = (key, chosen_any)
                self._open_groups.add(key)
            open_ = key in self._open_groups
            newest = next((f for f in group if f.conforms), None)   # newest first
            head = GroupRow(
                title=group[0].dcc_label if dcc != "other" else "Other files",
                count=len(group),
                version_text=(vstr(newest.version, pad)
                              if newest and newest.version is not None else "—"),
                user=(newest or group[0]).user or "",
                date_text=max(f.date for f in group),
                size_text=fmt_bytes(sum(f.size for f in group)),
                open_=open_, hue=theme.SHOT_HUE if dcc != "other" else theme.FAINT,
                depth=depth, tree=tree)
            head.toggled.connect(lambda k=key: self._toggle_group(k))
            head.menu_requested.connect(
                lambda pos: self._files_menu_at(pos, vm, dept, task))
            group_sel = {"type": "group", "dept": dept, "task": task, "group": dcc}
            on_group = bool(here and sel.get("type") == "group" and sel.get("group") == dcc)
            head.set_selected(on_group)
            self._key_row(head, group_sel, on_group,
                          toggle=lambda k=key: self._toggle_group(k), is_open=open_,
                          parent=task_sel)
            table.add_row(head)
            if not open_:
                continue
            # the latest version stays in view (and the selected file); the
            # older ones fold — files outside the naming rule are never hidden
            chosen = chosen_any
            versioned = [f for f in group if f.conforms]
            keep, older = fold(versioned, lambda f: f.filename == chosen)
            keep = keep + [f for f in group if not f.conforms]
            opened = key in self._older_open
            fold_mark = object()
            for f in keep + ([fold_mark] if older else []) + (older if opened else []):
                if f is fold_mark:
                    fold_row = OlderRow(len(older), opened, indent=16 + (depth + 1) * 26)
                    fold_row.toggled.connect(lambda o, k=key: self._toggle_older(k, o))
                    table.add_row(fold_row)
                    continue
                row = FileRow(
                    filename=f.filename,
                    version_text=vstr(f.version, pad) if f.version is not None else "—",
                    user=f.user, date_text=f.date,
                    size_text=fmt_bytes(f.size), latest=f.filename == latest,
                    kind_label=f.dcc_label if f.dcc != "other" and not tree else "",
                    conforms=f.conforms, depth=depth + 1, tree=tree,
                )
                picked = f.filename == chosen_any
                row.set_selected(picked)
                # Right / Left on the newest file unfold / fold its older versions
                newest_here = bool(older) and versioned and f is versioned[0]
                self._key_row(
                    row, {"type": "file", "dept": dept, "task": task, "version": f.version,
                          "filename": f.filename}, picked,
                    open_=lambda p=str(f.path): self.open_requested.emit(p),
                    toggle=(lambda k=key, o=opened: self._toggle_older(k, not o))
                    if newest_here else None,
                    is_open=opened if newest_here else None,
                    parent=group_sel)
                row.drag_paths = [str(f.path)]
                row.clicked.connect(
                    lambda name=f.filename, ver=f.version: self.selection_changed.emit(
                        {"type": "file", "dept": dept, "task": task, "version": ver,
                         "filename": name}))
                row.opened.connect(lambda p=str(f.path): self.open_requested.emit(p))
                row.menu_requested.connect(
                    lambda pos, fi=f: self._file_menu(pos, vm, dept, task, fi))
                table.add_row(row)

    def _file_grid(self, vm, dept: str, task: str, files) -> QWidget:
        host = LevelHost()
        if not files:
            host.lay.addWidget(EmptyState("file", f"Nothing to show in {task}."))
            host.lay.addStretch(1)
            return host
        grid_host = QWidget()
        grid = FlowGridLayout(230, 14)
        grid_host.setLayout(grid)
        sel = self.win.sel
        latest = next((f.filename for f in files if getattr(f, "conforms", True)), None)
        for v in files:
            card = FileCard()
            card.drag_paths = [str(v.path)]
            card.setObjectName("fcard")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            selected = bool(sel and sel.get("type") == "file"
                            and sel.get("filename") == v.filename)
            card.setStyleSheet(
                f"#fcard {{ background: {theme.PANEL2 if selected else theme.PANEL};"
                f"border: {2 if selected else 1}px solid "
                f"{theme.SELECT_LINE if selected else theme.LINE}; border-radius: {theme.RADIUS_LG}px; }}"
                + ("" if selected else
                   f"#fcard:hover {{ background: {theme.PANEL2}; }}"))
            cl = QVBoxLayout(card)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(0)
            thumb_wrap = QWidget()
            tl = QVBoxLayout(thumb_wrap)
            tl.setContentsMargins(1, 1, 1, 0)
            # the scene's own preview when it has one (Prism saves one beside
            # each scene file), else the asset's or shot's picture
            thumb = ThumbWidget(vm.hue, 16 / 10,
                                image=vm.file_preview(v.path) or vm.thumbnail_image())
            thumb.set_radius(theme.RADIUS_LG - 1)
            tl.addWidget(thumb)
            cl.addWidget(thumb_wrap)
            body = QVBoxLayout()
            body.setContentsMargins(12, 11, 12, 12)
            body.setSpacing(8)
            name = ElidedLabel(v.filename)
            name.setStyleSheet(
                f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; font-weight: 600;')
            top = QHBoxLayout()
            top.addWidget(name, 1)
            if v.filename == latest:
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
            card.clicked.connect(
                lambda ver=v.version, name=v.filename:
                self.selection_changed.emit(
                    {"type": "file", "dept": dept, "task": task, "version": ver,
                     "filename": name}))
            card.opened.connect(lambda p=str(v.path): self.open_requested.emit(p))
            # the keyboard: the four arrows move as on a board, Enter opens
            self.key_row(card, lambda ver=v.version, name=v.filename:
                         self.selection_changed.emit(
                             {"type": "file", "dept": dept, "task": task, "version": ver,
                              "filename": name}),
                         selected, open_=lambda p=str(v.path): self.open_requested.emit(p),
                         grid="files", cols=grid.columns)
            grid.addWidget(card)
        host.lay.addWidget(grid_host)
        host.lay.addStretch(1)
        return host
