"""Shared v02 components: pills, tags, tiles, chips, path bar, flow grid…

Every component mirrors a class of the handoff stylesheet and keeps its
name (`Pill` ~ .pill, `Tile` ~ .tile, `PathBar` ~ .pathbar, …).
"""

from __future__ import annotations

from datetime import datetime

from qtpy.QtCore import (QEvent, QMimeData, QObject, QPoint, QRect, QSize, Qt, QTimer, QUrl,
                         Signal)
from qtpy.QtGui import (QColor, QDesktopServices, QDrag, QFont, QFontMetrics, QIcon, QPainter,
                        QPixmap, QTransform)
from qtpy.QtWidgets import (
    QApplication,
    QMenu,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from escale.core.naming import Version
from escale.core.status import STATUS_LABELS, STATUS_MEANING, STATUSES
from escale.gui import icons, motion, theme

# ---------------------------------------------------------------------------
# Windows that fit the screen
# ---------------------------------------------------------------------------

def screen_area(widget: QWidget | None = None) -> QRect:
    """The usable area (task bar aside) of the screen a window should open
    on: the one its parent is on, else the one under the mouse, else the
    main one."""
    from qtpy.QtGui import QCursor, QGuiApplication
    screen = None
    anchor = widget.parentWidget() if widget is not None else None
    if anchor is not None:
        try:
            if anchor.window().isVisible():
                screen = anchor.window().screen()
        except RuntimeError:
            screen = None
    if screen is None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    return screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)


def fit_to_screen(window: QWidget, width: int, height: int) -> None:
    """Give *window* its wished size — or less, when the screen is smaller
    (a laptop, Windows' display scaling) — and centre it. A window that
    opens larger than the screen cannot be moved or closed comfortably."""
    area = screen_area(window)
    w = min(width, int(area.width() * theme.SCREEN_SHARE))
    h = min(height, int(area.height() * theme.SCREEN_SHARE))
    window.resize(w, h)
    window.move(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2)


def restore_geometry(window: QWidget, saved) -> bool:
    """Put *window* back where it was closed (*saved* = ``[x, y, w, h,
    maximized]`` from the user settings). False — and nothing done — when
    that place is no longer on a screen (another monitor setup)."""
    from qtpy.QtGui import QGuiApplication
    try:
        x, y, w, h = (int(v) for v in saved[:4])
        maximized = bool(saved[4]) if len(saved) > 4 else False
    except (TypeError, ValueError, IndexError):
        return False
    rect = QRect(x, y, w, h)
    for screen in QGuiApplication.screens():
        area = screen.availableGeometry()
        seen = area.intersected(rect)
        if seen.width() >= min(w, 400) and seen.height() >= min(h, 300) \
                and w <= area.width() and h <= area.height():
            window.setGeometry(rect)
            if maximized:
                window.setWindowState(window.windowState() | Qt.WindowState.WindowMaximized)
            return True
    return False


def saved_geometry(window: QWidget) -> list:
    """``[x, y, w, h, maximized]`` to remember where *window* is."""
    geo = window.normalGeometry() if window.isMaximized() else window.geometry()
    return [geo.x(), geo.y(), geo.width(), geo.height(), bool(window.isMaximized())]


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def fmt_bytes(b: int) -> str:
    if b >= 1e9:
        return f"{b / 1e9:.1f} GB"
    if b >= 1e6:
        return f"{round(b / 1e6)} MB"
    if b >= 1e3:
        return f"{round(b / 1e3)} KB"
    return f"{b} B"


def vstr(n, pad: int = 4) -> str:
    """``v01.001`` for a naming.Version (scene versions and publishes alike);
    ``v0003`` for a legacy int;
    an empty string for anything that is not a version (never raises — a
    file with an unreadable number shows no version rather than crashing)."""
    try:
        if isinstance(n, tuple):
            return Version(n).text
        if isinstance(n, bool) or n is None:
            return ""
        if isinstance(n, int):
            return f"v{n:0{pad}d}"
        return Version.parse(n).text
    except Exception:
        return ""


class ColumnGrip(QWidget):
    """A thin vertical handle in a table header: drag it to resize the
    column on its left. Emits the new width in pixels."""

    resized = Signal(int)

    def __init__(self, start_width, minimum: int = 140, parent=None):
        super().__init__(parent)
        self._start = start_width
        self._min = minimum
        self._press_x = None
        self._press_w = None
        self.setFixedWidth(9)
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setToolTip("Drag to resize the name column")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"ColumnGrip {{ border-left: 1px solid {theme.LINE}; margin: 8px 4px; }}"
            f"ColumnGrip:hover {{ border-left: 2px solid {theme.LINE2}; }}")

    def set_current(self, width: int) -> None:
        self._start = width

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_x = event.globalPosition().x() if hasattr(event, "globalPosition") \
                else event.globalX()
            self._press_w = self._start
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._press_x is None:
            return
        x = event.globalPosition().x() if hasattr(event, "globalPosition") else event.globalX()
        width = max(self._min, int(self._press_w + (x - self._press_x)))
        self._start = width
        self.resized.emit(width)

    def mouseReleaseEvent(self, event) -> None:
        self._press_x = None


EXACT_FMT = "%Y-%m-%d %H:%M"      # the exact date, kept for tooltips and detail panels


def rel_time(date: datetime | None) -> str:
    """A date the way people say it: *12 min ago*, *yesterday*, *3 weeks
    ago*. A date in the future (a clock that is off) is shown as it is."""
    if not date:
        return "—"
    now = datetime.now()
    secs = (now - date).total_seconds()
    if secs < -90:
        return date.strftime("%Y-%m-%d")
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    days = (now.date() - date.date()).days
    if days <= 0:
        return f"{int(secs // 3600)} h ago"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    if days < 35:
        weeks = days // 7
        return f"{weeks} week{'s' if weeks != 1 else ''} ago"
    if days < 365:
        months = max(1, round(days / 30.4))
        return f"{months} month{'s' if months != 1 else ''} ago"
    years = days // 365
    return f"{years} year{'s' if years != 1 else ''} ago"


def exact_time(date: datetime | None) -> str:
    return date.strftime(EXACT_FMT) if date else ""


def when_label(date: datetime | None, cls: str = "dim") -> QLabel:
    """A date in a table or on a card: said the way people say it, the exact
    date and hour one hover away."""
    lab = QLabel(rel_time(date) if date else "—")
    if cls:
        lab.setProperty("cls", cls)
    if date:
        lab.setToolTip(exact_time(date))
    return lab


# ---------------------------------------------------------------------------
# Dragging files OUT of ESCALE (to a file manager, to Houdini's network
# editor, to any DCC that accepts files from a file browser)
# ---------------------------------------------------------------------------

def local_pos(event) -> QPoint:
    """Widget-local position of a mouse event (Qt6 API, Qt5 fallback)."""
    try:
        return event.position().toPoint()
    except AttributeError:  # pragma: no cover - Qt5 bindings
        return event.pos()


def drag_pixmap(text: str) -> QPixmap:
    """The little mono pill that follows the cursor during a file drag."""
    font = QFont(theme.MONO)
    font.setPixelSize(theme.FS_SM)
    font.setWeight(QFont.Weight.DemiBold)
    fm = QFontMetrics(font)
    w, h = fm.horizontalAdvance(text) + 24, fm.height() + 12
    dpr = 2.0
    pix = QPixmap(int(w * dpr), int(h * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor(theme.RED))
    painter.setBrush(QColor(theme.PANEL2))
    painter.drawRoundedRect(QRect(1, 1, w - 2, h - 2), 8, 8)
    painter.setFont(font)
    painter.setPen(QColor(theme.INK))
    painter.drawText(QRect(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return pix


def start_file_drag(source: QWidget, paths, text: str = "") -> bool:
    """Drag *paths* out of the app as local-file URLs (``text/uri-list``,
    exactly what a file manager hands over), copy only — the files never
    move. Houdini turns such a drop in its network editor into the matching
    node (File / Alembic SOP, Reference LOP…) or fills a path parameter; a
    file manager copies. Blocks until the drop; True when something took it."""
    paths = [str(p) for p in paths]
    if not paths:
        return False
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    drag = QDrag(source)
    drag.setMimeData(mime)
    if not text:
        text = (paths[0].rsplit("/", 1)[-1] if len(paths) == 1
                else f"{len(paths)} files")
    pix = drag_pixmap(text)
    drag.setPixmap(pix)
    drag.setHotSpot(QPoint(int(pix.width() / pix.devicePixelRatio()) // 2, -6))
    return drag.exec(Qt.DropAction.CopyAction) != Qt.DropAction.IgnoreAction


class DragOut:
    """Mixin for rows and cards that can be dragged out as files.

    The page sets ``drag_paths`` (the files the row stands for). When set,
    the row confirms a left click on RELEASE instead of press: a click
    selects, selecting rebuilds the view and deletes the row — which must
    not happen under a press that is about to become a drag. Hosts call the
    three hooks from their mouse handlers; each returns whether it consumed
    the event. A double-click clears the pending click (``_drag_cancel``),
    so the release that follows it selects nothing again."""

    drag_paths: list = []
    _drag_press_pos = None

    def _drag_press(self, event) -> bool:
        if event.button() == Qt.MouseButton.LeftButton and self.drag_paths:
            self._drag_press_pos = local_pos(event)
            return True
        return False

    def _drag_move(self, event) -> bool:
        if self._drag_press_pos is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            return False
        if ((local_pos(event) - self._drag_press_pos).manhattanLength()
                < QApplication.startDragDistance()):
            return False
        self._drag_press_pos = None
        start_file_drag(self, self.drag_paths)
        return True

    def _drag_release(self, event) -> bool:
        """True when the deferred click should fire now."""
        if self._drag_press_pos is None:
            return False
        self._drag_press_pos = None
        return (event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(local_pos(event)))

    def _drag_cancel(self) -> None:
        self._drag_press_pos = None


class PanelGrip(QWidget):
    """The right edge of a side panel: drag it to make the panel wider or
    narrower, double-click to put it back. It *is* the panel's border line
    (1 px, brighter under the mouse), so nothing new appears on screen.
    Emits ``resized(width)`` while dragging and ``released(width)`` at the
    end (the moment to remember it)."""

    resized = Signal(int)
    released = Signal(int)

    def __init__(self, width: int, minimum: int, maximum: int, default: int,
                 background: str, left_of_panel: bool = False, parent=None):
        """*left_of_panel*: the grip is the LEFT edge of a right-hand panel
        (dragging it to the left makes the panel wider)."""
        super().__init__(parent)
        self._width, self._min, self._max, self._default = width, minimum, maximum, default
        self._sign = -1 if left_of_panel else 1
        self._press_x = self._press_w = None
        self.setFixedWidth(5)
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setToolTip("Drag to resize · double-click to reset")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side = "left" if left_of_panel else "right"
        self.setStyleSheet(
            f"PanelGrip {{ background: {background}; border-{side}: 1px solid {theme.LINE}; }}"
            f"PanelGrip:hover {{ border-{side}: 2px solid {theme.LINE2}; }}")

    def set_width(self, width: int) -> None:
        """The panel was resized from elsewhere (another page's grip)."""
        self._width = width

    @staticmethod
    def _x(event) -> float:
        return event.globalPosition().x() if hasattr(event, "globalPosition") \
            else event.globalX()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_x, self._press_w = self._x(event), self._width
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._press_x is None:
            return
        width = int(self._press_w + self._sign * (self._x(event) - self._press_x))
        self._width = max(self._min, min(self._max, width))
        self.resized.emit(self._width)

    def mouseReleaseEvent(self, event) -> None:
        if self._press_x is not None:
            self._press_x = None
            self.released.emit(self._width)

    def mouseDoubleClickEvent(self, event) -> None:
        self._press_x = None
        self._width = self._default
        self.resized.emit(self._width)
        self.released.emit(self._width)


class _RightPanels(QObject):
    """The width every right-hand panel shares (Production's inspector, the
    Export / Media / Variables panels, a plugin's): resize one, the others
    follow. ``saved`` fires when a drag ends — the moment to remember it."""

    changed = Signal(int)
    saved = Signal(int)

    def __init__(self):
        super().__init__()
        self.width = theme.INSPECTOR_W
        self._panels: list = []          # (panel, grip)

    def set_width(self, width: int, final: bool = False) -> None:
        self.width = max(theme.INSPECTOR_MIN, min(theme.INSPECTOR_MAX, int(width)))
        alive = []
        for panel, grip in self._panels:
            try:
                panel.setFixedWidth(self.width)
                grip.set_width(self.width)
                alive.append((panel, grip))
            except RuntimeError:         # a page that was rebuilt: forget it
                continue
        self._panels = alive
        self.changed.emit(self.width)
        if final:
            self.saved.emit(self.width)

    def grip_for(self, panel: QWidget, background: str | None = None) -> "PanelGrip":
        """The grip to put just left of *panel*; the panel takes the shared
        width now and whenever it changes."""
        panel.setFixedWidth(self.width)
        grip = PanelGrip(self.width, theme.INSPECTOR_MIN, theme.INSPECTOR_MAX,
                         theme.INSPECTOR_W, background or theme.PANEL, left_of_panel=True)
        grip.resized.connect(lambda w: self.set_width(w))
        grip.released.connect(lambda w: self.set_width(w, final=True))
        self._panels.append((panel, grip))
        return grip


_right_panels: _RightPanels | None = None


def new_right_panels() -> _RightPanels:
    """Start afresh (a new main window builds new pages) and return it."""
    global _right_panels
    _right_panels = _RightPanels()
    return _right_panels


def right_panels() -> _RightPanels:
    """The one shared width of the right-hand panels (see `_RightPanels`)."""
    global _right_panels
    if _right_panels is None:
        _right_panels = _RightPanels()
    return _right_panels


def set_cls(widget: QWidget, cls: str) -> None:
    widget.setProperty("cls", cls)


def label(text: str = "", cls: str = "", parent=None) -> QLabel:
    lab = QLabel(text, parent)
    if cls:
        set_cls(lab, cls)
    return lab


_edges = 0


def edge(widget: QWidget, side: str = "top", color: str | None = None) -> QWidget:
    """A hairline on one side of a container — and only on the container.
    (A bare ``border-top: …`` stylesheet is inherited by every child: each
    label inside drew its own line.)"""
    global _edges
    if not widget.objectName():
        _edges += 1
        widget.setObjectName(f"edge{_edges}")
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    widget.setStyleSheet(
        f"#{widget.objectName()} {{ border-{side}: 1px solid {color or theme.LINE}; }}")
    return widget


def breakable(text: str) -> str:
    """*text* with invisible break points after ``_ / \\ . -``, so a long
    file name or path wraps inside a narrow panel instead of pushing it
    wider than the window (Qt only wraps at spaces)."""
    out = []
    for ch in str(text):
        out.append(ch)
        if ch in "_/\\.-":
            out.append("\u200b")
    return "".join(out)


def path_label(path, style: str = "") -> QLabel:
    """A path shown in a panel: it wraps at every ``/`` and ``\\`` (Windows
    paths have no space to break at, and an unbroken one pushed the panel's
    cards out of the window), never asks for more width than it is given,
    and keeps the real path as its tooltip."""
    text = str(path)
    lab = QLabel(breakable(text))
    lab.setWordWrap(True)
    lab.setToolTip(text)
    lab.setMinimumWidth(0)
    lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    if style:
        lab.setStyleSheet(style)
    return lab


def hline() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {theme.LINE};")
    return line


_UNSET = object()


def swap_widget(scroll, widget: QWidget, key=None) -> None:
    """Replace a scroll area's content without deleting the old one on the
    spot: ``setWidget`` would ``delete`` it immediately, and the click that
    triggered the rebuild may still be running inside that very widget.

    The scroll position is **kept** when the same view is redrawn (a row was
    selected, a status changed): pages are rebuilt on every change, and
    jumping back to the top each time lost the user's place. *key* names the
    view; a different key (another folder level, another asset) starts at
    the top."""
    same = getattr(scroll, "_swap_key", _UNSET) == key
    bars = (scroll.verticalScrollBar(), scroll.horizontalScrollBar())
    keeps = [bar.value() if same else 0 for bar in bars]
    scroll._swap_key = key
    old = scroll.takeWidget()
    if old is not None:
        old.setParent(None)
        old.deleteLater()
    scroll.setWidget(widget)
    for bar, keep in zip(bars, keeps):
        if keep:
            # the new content is not laid out yet: hold the range open so the
            # value sticks; Qt clamps it when the real size is known
            bar.setMaximum(max(bar.maximum(), keep))
            bar.setValue(keep)


def page_scroll() -> QScrollArea:
    """The scroll area of a page's main column. Its content takes the width
    there is; what cannot be made that narrow — a table down to the columns
    it never folds, a row of fields — is reached with a bar at the bottom
    instead of being cut at the panel beside it (a small window, a display
    scaled to 200 %). The side panels do not use it: what they hold wraps."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    return scroll


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            # unparent first: deleteLater is deferred, and an orphaned widget
            # would keep painting at its old geometry until then
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())
            item.layout().deleteLater()


def elide_path(text: str, metrics: QFontMetrics, width: int) -> str:
    """A path shortened to *width* the way a path is read: its **end** is
    what it is, its start is where it lives — so the start stays, the end
    keeps as many folders as fit, and the middle becomes "…"
    (``/mnt/prod/…/export/usdModeling/v02``)."""
    if metrics.horizontalAdvance(text) <= width:
        return text
    sep = "\\" if "\\" in text and "/" not in text else "/"
    parts = text.split(sep)
    if len(parts) > 3:
        head = sep.join(parts[:2])                     # "" + first folder, or a drive + folder
        best = ""
        for keep in range(1, len(parts) - 2):
            candidate = f"{head}{sep}…{sep}{sep.join(parts[-keep:])}"
            if metrics.horizontalAdvance(candidate) > width:
                break
            best = candidate
        if best:
            return best
    return metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, width)


class ElidedLabel(QLabel):
    """Single-line label that elides with …; keeps the full text as tooltip."""

    def __init__(self, text: str = "", cls: str = "", parent=None, middle: bool = False):
        """*middle*: shorten in the middle, the way a path is (`elide_path`)."""
        super().__init__(text, parent)
        self._full = text
        self._middle = bool(middle)
        if cls:
            set_cls(self, cls)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt casing)
        self._full = text
        super().setText(text)

    def paintEvent(self, event) -> None:
        metrics = QFontMetrics(self.font())
        elided = (elide_path(self._full, metrics, self.width()) if self._middle else
                  metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, self.width()))
        if elided != self._full:
            self.setToolTip(self._full)
        painter = QPainter(self)
        painter.setPen(QColor(self.palette().color(self.foregroundRole())))
        painter.setFont(self.font())
        side = Qt.AlignmentFlag.AlignRight if (
            self.alignment() & Qt.AlignmentFlag.AlignRight) else Qt.AlignmentFlag.AlignLeft
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignVCenter | side), elided)


# ---------------------------------------------------------------------------
# Pills / tags / avatars
# ---------------------------------------------------------------------------

_PILL_COLORS = {"ok": theme.OK, "warn": theme.WARN, "faint": theme.MUTE,
                **theme.STATUS_COLORS}
_PILL_QUIET = ("faint",) + theme.STATUS_QUIET   # no tint behind the text


class SelectionMark(QFrame):
    """The thin accent bar on the left edge of a selected row — with the
    neutral lift behind the row (`theme.SELECT`), the whole of "selected".
    It follows the row's height by itself. When the selection is new it
    *traces* itself from the middle of the row (see `motion`)."""

    WIDTH = 3

    def __init__(self, row: QWidget):
        super().__init__(row)
        self._grow = 1.0
        self.setStyleSheet(f"background: {theme.ACCENT}; border: none; border-radius: 0;")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.installEventFilter(self)
        self._fit()
        self.show()

    def _fit(self) -> None:
        row = self.parentWidget()
        if row is not None:
            full = max(row.height(), 1)
            h = max(1, round(full * self._grow))
            self.setGeometry(0, (full - h) // 2, self.WIDTH, h)
            self.raise_()

    def _set_grow(self, value: float) -> None:
        self._grow = value
        self._fit()

    def play(self, gesture: str) -> None:
        """``trace``: draw the bar from the middle; ``pulse``: and glow."""
        self._set_grow(0.0)
        motion.animate(self, 0.0, 1.0, motion.FAST + 40, self._set_grow)
        if gesture == "pulse":
            motion.pulse(self.parentWidget())

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._fit()
        return False


def mark_selected(row: QWidget, on: bool) -> None:
    """Show (or drop) the accent bar of a selected row."""
    mark = getattr(row, "_selection_mark", None)
    if on and mark is None:
        row._selection_mark = SelectionMark(row)
        gesture = motion.take()
        if gesture:
            row._selection_mark.play(gesture)
    elif mark is not None:
        try:
            mark.setVisible(on)
        except RuntimeError:
            row._selection_mark = SelectionMark(row) if on else None


def _chip(widget: QLabel, height: int) -> None:
    """A chip keeps its own small height and width: left alone, a label in a
    table row stretches to the row's height and the tint becomes a slab."""
    widget.setFixedHeight(height)
    widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
    widget.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class Pill(QLabel):
    """Status pill with a leading dot: Approved / In progress / Not started."""

    def __init__(self, text: str, kind: str = "faint", parent=None):
        super().__init__(parent)
        color = _PILL_COLORS.get(kind, theme.MUTE)
        quiet = kind in _PILL_QUIET
        # the colour is in the dot; the word stays in the ink, on a neutral
        # ground - a column of statuses reads without shouting
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setText(f'<span style="color:{theme.FAINT if quiet else color};">●</span>'
                     f"&thinsp;{text}")
        self.setStyleSheet(
            f"color: {theme.MUTE if quiet else theme.SOFT}; background: {theme.CHIP};"
            f"border-radius: {theme.PILL_H // 2}px;"
            f"padding: 0 9px; font-weight: 700; font-size: {theme.FS_XS}px;"
        )
        _chip(self, theme.PILL_H)


class StatusPill(Pill):
    """A department's status pill that can be changed: one click (or a
    right-click) asks for the status menu."""

    menu_requested = Signal(object)   # global QPoint

    def __init__(self, status: str, parent=None):
        text, kind = STATUS_LABELS.get(status, (status, "faint"))
        super().__init__(text, kind, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{STATUS_MEANING.get(status, '')}\nClick to change the status")
        # room for the small arrow that says "this opens a list"
        self.setStyleSheet(self.styleSheet() + "padding-right: 21px;")

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        arrow = icons.icon_pixmap("down", theme.MUTE, 10)
        painter.drawPixmap(self.width() - 17, (self.height() - 10) // 2, arrow)
        painter.end()

    def _global(self, event):
        try:
            return event.globalPosition().toPoint()
        except AttributeError:  # pragma: no cover - Qt5 bindings
            return event.globalPos()

    def mousePressEvent(self, event) -> None:
        event.accept()   # the row underneath does not get this click
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.menu_requested.emit(self._global(event))

    def mouseDoubleClickEvent(self, event) -> None:
        event.accept()   # a fast second click is not a second menu


def status_menu(parent: QWidget, current: str, forced: bool, pick,
                auto_label: str = "Automatic (from versions and publishes)") -> QMenu:
    """THE PROTOCOL statuses in workflow order (current one checked, meaning
    as tooltip) + an *auto_label* entry to drop a hand-set one.
    ``pick(status_or_None)`` is called with the choice."""
    menu = QMenu(parent)
    menu.setCursor(Qt.CursorShape.PointingHandCursor)
    menu.setToolTipsVisible(True)
    for status in STATUSES:
        text, _kind = STATUS_LABELS[status]
        action = menu.addAction(f"\u25cf {text}")
        action.setToolTip(STATUS_MEANING[status])
        action.setCheckable(True)
        action.setChecked(status == current)
        action.triggered.connect(lambda *_, s=status: pick(s))
    menu.addSeparator()
    auto = menu.addAction(auto_label)
    auto.setToolTip("Drop the hand-set status and follow the rules again")
    auto.setCheckable(True)
    auto.setChecked(not forced)
    auto.setEnabled(forced)
    auto.triggered.connect(lambda *_: pick(None))
    return menu


class Tag(QLabel):
    """THE tag of the app — a category, a format, a kind, LATEST, PUBLISH:
    one height, one radius, one text size. The colour is the word's; the
    ground is neutral unless *ground* is given (PUBLISH is the one tag with
    a ground of its own)."""

    def __init__(self, text: str, color: str, parent=None, mono: bool = False,
                 ground: str | None = None, caps: bool = False):
        super().__init__(text, parent)
        font = f'font-family: "{theme.MONO}";' if mono else ""
        spacing = "letter-spacing: 0.5px;" if caps else ""
        self.setStyleSheet(
            f"color: {color}; background: {ground or theme.CHIP};"
            f"border-radius: {theme.RADIUS_SM}px; padding: 0 8px; font-weight: 700;"
            f"font-size: {theme.FS_XS}px; {font}{spacing}"
        )
        _chip(self, theme.TAG_H)


class FmtTag(Tag):
    """A file format (USD, ABC, EXR…) in its colour. (*lg* is accepted for
    older callers; every tag is one size now.)"""

    def __init__(self, fmt: str, lg: bool = False, parent=None):
        super().__init__(fmt.upper(), theme.FMT_COLORS.get(fmt, theme.MUTE), parent, mono=True)


class LatestTag(Tag):
    """LATEST — neutral: "the newest" is a fact, not an alarm."""

    def __init__(self, parent=None):
        super().__init__("LATEST", theme.INK, parent, ground="rgba(255,255,255,0.13)",
                         caps=True)


class PublishedTag(Tag):
    """PUBLISH — the export version in use downstream (a shot package, the
    final USD package). Green: the Done colour, a state not a signal."""

    def __init__(self, parent=None):
        super().__init__("PUBLISH", theme.ON_GREEN, parent, ground=theme.OK, caps=True)


class Avatar(QLabel):
    """Round initials with a stable pastel per user name."""

    def __init__(self, name: str, size: int = 24, parent=None):
        super().__init__(parent)
        name = name or "?"
        parts = [p for p in name.replace(".", " ").replace("_", " ").split() if p]
        initials = "".join(p[0] for p in parts[:2]).upper() or "?"
        hue = 0
        for ch in name:
            hue = (hue * 31 + ord(ch)) % 360
        bg = QColor.fromHslF(hue / 360, 0.22, 0.34)
        fg = QColor.fromHslF(hue / 360, 0.25, 0.88)
        self.setText(initials)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            f"background: {bg.name()}; color: {fg.name()};"
            f"border-radius: {size // 2}px; font-weight: 700;"
            f"font-size: {max(8, round(size * 0.42))}px;"     # follows the disc, not the scale
        )


class UserCell(QWidget):
    """Who did it, the same in every table: the face **and** the name (a
    face alone needs a hover to be read)."""

    def __init__(self, user: str, size: int = 18, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        if user:
            lay.addWidget(Avatar(user, size))
            self.setToolTip(user)
        lay.addWidget(ElidedLabel(user or "—"), 1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)


# ---------------------------------------------------------------------------
# Buttons & inputs
# ---------------------------------------------------------------------------

def btn(text: str = "", icon_name: str = "", primary: bool = False,
        sm: bool = False, ghost: bool = False, accent: bool = False,
        good: bool = False) -> QPushButton:
    """A button. Four looks, one size and its small version (``sm``):
    plain · ``primary`` (red — ``accent`` is the same, with a dialog's wider
    sides) · ``ghost`` (outline) · ``good`` (green — a positive state such
    as the PUBLISH tag). Every one is `theme.CONTROL_H` tall."""
    b = QPushButton(text)
    b.setAutoDefault(False)      # in a dialog, Enter goes to the dialog (Modal.keyPressEvent)
    cls = ["btn2"]
    if primary:
        cls.append("primary")
    if sm:
        cls.append("sm")
    if ghost:
        cls = ["ghost"] + (["sm"] if sm else [])
    if accent:
        cls = ["accent"]
    if good:
        cls = ["good"] + (["sm"] if sm else [])
    set_cls(b, " ".join(cls))
    if icon_name:
        color = theme.ON_GREEN if good else ("white" if (primary or accent) else theme.MUTE)
        b.setIcon(icons.icon(icon_name, color, 15))
        b.setIconSize(QSize(15, 15))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class FoldButton(QPushButton):
    """A plain button with an icon and its name, for a bar that can run
    short of room: it is then the first thing to give way — the name goes,
    the icon and the frame stay (the tooltip still says what it is). The
    name comes back as soon as there is room for it."""

    def __init__(self, text: str, icon_name: str, parent=None):
        super().__init__(text, parent)
        self._label = text
        self.setAutoDefault(False)
        set_cls(self, "btn2")
        self.setIcon(icons.icon(icon_name, theme.INK, 15))
        self.setIconSize(QSize(15, 15))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # never wider than its name needs, narrower when the bar asks
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def _name_width(self) -> int:
        # measured the way QPushButton measures its own text
        return self.fontMetrics().size(Qt.TextFlag.TextShowMnemonic, self._label).width()

    def sizeHint(self) -> QSize:                    # noqa: N802 - Qt's name
        """With the name, whether it is shown now or not."""
        hint = super().sizeHint()
        if not self.text():
            hint.setWidth(hint.width() + self._name_width())
        return hint

    def minimumSizeHint(self) -> QSize:             # noqa: N802 - Qt's name
        """The icon alone."""
        hint = super().sizeHint()
        if self.text():
            hint.setWidth(hint.width() - self._name_width())
        return hint

    def folded(self) -> bool:
        return not self.text()

    def resizeEvent(self, event) -> None:           # noqa: N802 - Qt's name
        super().resizeEvent(event)
        want = self._label if self.width() >= self.sizeHint().width() else ""
        if want != self.text():
            self.setText(want)                      # the two hints do not move: no loop


class IconButton(QPushButton):
    """30x30 icon-only button (.ico-btn), with an 'on' accent state."""

    def __init__(self, icon_name: str, size: int = 16, parent=None):
        super().__init__(parent)
        self._name = icon_name
        self._size = size
        self._on = False
        self.setFixedSize(30, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sync()

    def set_on(self, on: bool) -> None:
        self._on = on
        self._sync()

    def _sync(self) -> None:
        color = theme.INK if self._on else theme.MUTE
        bg = theme.SELECT if self._on else "transparent"
        self.setIcon(icons.icon(self._name, color, self._size))
        self.setIconSize(QSize(self._size, self._size))
        self.setStyleSheet(
            f"QPushButton {{ background: {bg}; border: none; border-radius: {theme.RADIUS_SM}px; }}"
            f"QPushButton:hover {{ background: {theme.HOVER if not self._on else bg}; }}"
        )


MORE_W = 26          # the "…" button of a row (a table header leaves the same room)


class MoreButton(QPushButton):
    """The "…" at the end of a row: it opens the row's menu — the same one
    as a right-click, for everyone who does not think of right-clicking.
    Drawn only while the mouse is over the row (`HoverMore`) or the row is
    selected, so a table stays calm."""

    requested = Signal(object)        # where to open the menu (a global QPoint)

    def __init__(self, tip: str = "More actions", parent=None):
        super().__init__(parent)
        self.setFixedSize(MORE_W, MORE_W)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # the keyboard has the Menu key
        self.setToolTip(tip)
        self.setIconSize(QSize(16, 16))
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none;"
            f"border-radius: {theme.RADIUS_SM}px; }}"
            f"QPushButton:hover {{ background: {theme.SELECT}; }}")
        self._shown = None
        self.set_shown(False)
        self.clicked.connect(self._ask)

    def set_shown(self, on: bool) -> None:
        if on != self._shown:
            self._shown = bool(on)
            self.setIcon(icons.icon("dots", theme.MUTE, 16) if on else QIcon())

    def _ask(self, *_) -> None:
        self.requested.emit(self.mapToGlobal(QPoint(0, self.height() + 2)))


class HoverMore:
    """Mixin for a row that has a menu: `add_more(layout)` puts a `MoreButton`
    at the end of the row, wired to the row's ``menu_requested`` signal and
    shown while the mouse is over the row (always, once `pin_more(True)` —
    a selected row)."""

    _more = None
    _more_pinned = False

    def add_more(self, layout, tip: str = "More actions") -> MoreButton:
        self._more = MoreButton(tip)
        self._more.requested.connect(self.menu_requested.emit)
        self._more.set_shown(self._more_pinned)
        layout.addWidget(self._more, 0, Qt.AlignmentFlag.AlignVCenter)
        return self._more

    def pin_more(self, on: bool) -> None:
        self._more_pinned = bool(on)
        if self._more is not None:
            self._more.set_shown(self._more_pinned or self.underMouse())

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        if self._more is not None:
            self._more.set_shown(True)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        if self._more is not None and not self._more_pinned:
            self._more.set_shown(False)


def share_cell(widget: QWidget, minimum: int = 0) -> QWidget:
    """Make *widget* a cell that takes its share of a row's spare width
    **only by its stretch**, never by what it holds. A table's title and the
    cell under it must be told the same (same stretch, same *minimum*): left
    to themselves, each asks for the room of its own content and the two
    split the width differently — the cell then sits beside its title."""
    widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    widget.setMinimumWidth(minimum)
    return widget


def more_spacer() -> QWidget:
    """The room a table header leaves above its rows' "…" buttons."""
    gap = QWidget()
    gap.setFixedWidth(MORE_W)
    return gap


class PathLine(QWidget):
    """A path on ONE line, shortened in the middle — both ends matter: where
    it is and what it is — with the whole path as tooltip and two small
    buttons beside it: *Copy* and *Reveal* (open its folder in the file
    manager). A path that wrapped over five lines told nothing more."""

    def __init__(self, path, boxed: bool = False, parent=None):
        super().__init__(parent)
        self._path = str(path)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8 if boxed else 0, 2, 2 if boxed else 0, 2)
        lay.setSpacing(2)
        text = ElidedLabel(self._path, middle=True)
        text.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.MUTE};')
        text.setToolTip(self._path)
        lay.addWidget(text, 1)
        self._copy = self._mini("copy", "Copy the path", self.copy)
        lay.addWidget(self._copy)
        lay.addWidget(self._mini("open", "Show in the file manager", self.reveal))
        if boxed:
            self.setObjectName("pathLine")
            self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            self.setStyleSheet(
                f"#pathLine {{ background: {theme.BG}; border-radius: {theme.RADIUS_SM}px; }}")

    @staticmethod
    def _mini(icon_name: str, tip: str, handler) -> QPushButton:
        b = QPushButton()
        b.setFixedSize(24, 24)
        b.setIcon(icons.icon(icon_name, theme.MUTE, 14))
        b.setIconSize(QSize(14, 14))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(tip)
        b.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none;"
            f"border-radius: {theme.RADIUS_SM}px; }}"
            f"QPushButton:hover {{ background: {theme.SELECT}; }}")
        b.clicked.connect(lambda *_: handler())
        return b

    def path(self) -> str:
        return self._path

    def copy(self) -> None:
        QApplication.clipboard().setText(self._path)
        self._copy.setIcon(icons.icon("check", theme.OK, 14))      # said, without a message

        def back():
            try:
                self._copy.setIcon(icons.icon("copy", theme.MUTE, 14))
            except RuntimeError:                                   # the panel was rebuilt
                pass

        QTimer.singleShot(1200, back)

    def reveal(self) -> None:
        import os
        target = self._path if os.path.isdir(self._path) else os.path.dirname(self._path)
        if target:
            QDesktopServices.openUrl(QUrl.fromLocalFile(target))


SEARCH_MIN, SEARCH_MAX = 120, 220


class SearchBox(QLineEdit):
    def __init__(self, placeholder: str = "Search", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        # wide when there is room, the first to give way when there is not
        self.setMinimumWidth(SEARCH_MIN)
        self.setMaximumWidth(SEARCH_MAX)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(theme.CONTROL_H)
        self.addAction(icons.icon("search", theme.FAINT, 15),
                       QLineEdit.ActionPosition.LeadingPosition)
        self.setStyleSheet(
            f"QLineEdit {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f"border-radius: {theme.RADIUS}px; padding: 0 10px; color: {theme.INK}; }}"
            f"QLineEdit:focus {{ border-color: {theme.LINE2}; background: {theme.PANEL2}; }}"
        )


class ChipRow(QWidget):
    """Filter chips (.chips): [(id, label, count)], one active."""

    changed = Signal(str)

    def __init__(self, options: list[tuple], value: str = "", parent=None):
        super().__init__(parent)
        self._value = value or (options[0][0] if options else "")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"ChipRow {{ background: {theme.PANEL}; border-radius: {theme.RADIUS}px; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(4)
        self._buttons: dict[str, QPushButton] = {}
        for opt in options:
            oid, olabel = opt[0], opt[1]
            count = opt[2] if len(opt) > 2 else None
            text = olabel if count is None else f"{olabel}  {count}"
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda _=False, i=oid: self.set_value(i, emit=True))
            self._buttons[oid] = b
            lay.addWidget(b)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._sync()

    def set_value(self, value: str, emit: bool = False) -> None:
        self._value = value
        self._sync()
        if emit:
            self.changed.emit(value)

    def value(self) -> str:
        return self._value

    def _sync(self) -> None:
        for oid, b in self._buttons.items():
            on = oid == self._value
            b.setStyleSheet(
                f"QPushButton {{ background: {theme.PANEL2 if on else 'transparent'};"
                f"color: {theme.INK if on else theme.MUTE}; border: none;"
                f"border-radius: {theme.RADIUS_SM}px; padding: 4px 11px; font-weight: 600;"
                f"font-size: {theme.FS_SM}px; }}"
                f"QPushButton:hover {{ color: {theme.INK}; }}"
            )


class TopTabs(QWidget):
    """The main pages as tabs in the top bar (Production · Export · Media,
    then the pages of plugins that ask for one): icon + name, a red line
    under the one that is open — the line *slides* to the tab you pick.

    A page that has no tab of its own (Settings, the Plugins page, a
    plugin's page from the left panel) is shown as one more tab, after a
    hairline, for as long as it is open (`set_extra`): one tab is always
    lit, so the bar always says where you are."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str, str]], value: str = "", parent=None):
        super().__init__(parent)
        self._value = value
        self._options: list[tuple[str, str, str]] = []
        self._extra: tuple | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self._buttons: dict[str, tuple] = {}
        self._line = QFrame(self)
        self._line.setStyleSheet(f"background: {theme.ACCENT}; border: none;")
        self._line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._line.hide()
        self._line_anim = None
        self.set_options(options)

    def set_options(self, options: list[tuple[str, str, str]]) -> None:
        """(Re)build the tabs — a plugin switched on or off adds or removes
        its own."""
        self._options = [tuple(o) for o in options]
        self._rebuild()

    def set_extra(self, option: tuple | None) -> None:
        """The (id, icon, name) of the open page when it is not one of the
        tabs, or None."""
        option = tuple(option) if option else None
        if option != self._extra:
            self._extra = option
            self._rebuild()

    def _rebuild(self) -> None:
        lay = self.layout()
        clear_layout(lay)
        self._buttons = {}
        for oid, icon_name, text in self._options:
            self._add(oid, icon_name, text)
        if self._extra is not None:
            sep = QFrame()
            sep.setFixedSize(1, 20)
            sep.setStyleSheet(f"background: {theme.LINE2};")
            lay.addSpacing(8)
            lay.addWidget(sep, 0, Qt.AlignmentFlag.AlignVCenter)
            lay.addSpacing(8)
            self._add(*self._extra)
        if self._value not in self._buttons:
            self._value = ""
        self._sync(slide=False)

    def _add(self, oid: str, icon_name: str, text: str) -> None:
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        b.clicked.connect(lambda _=False, i=oid: self._pick(i))
        b.installEventFilter(self)          # it moves or grows: the line follows
        self._buttons[oid] = (b, icon_name)
        self.layout().addWidget(b)

    def options(self) -> list[str]:
        """The ids of the real tabs (not the passing one of `set_extra`)."""
        return [o[0] for o in self._options]

    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        if value != self._value:
            self._value = value
            self._sync()

    def _pick(self, value: str) -> None:
        self._value = value
        self._sync()
        self.changed.emit(value)        # also when it is the open one: back to it

    def _sync(self, slide: bool = True) -> None:
        for oid, (b, icon_name) in self._buttons.items():
            on = oid == self._value
            b.setIcon(icons.icon(icon_name if icon_name in icons.names() else "cube",
                                 theme.INK if on else theme.FAINT, 16))
            b.setIconSize(QSize(16, 16))
            b.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none;"
                f"border-bottom: 2px solid transparent; border-top: 2px solid transparent;"
                f"color: {theme.INK if on else theme.MUTE}; font-weight: 700;"
                f"font-size: {theme.FS_BASE}px; padding: 0 14px; }}"
                + ("" if on else f"QPushButton:hover {{ color: {theme.INK}; }}"))
        self._place_line(slide)

    # -- the line under the open tab ------------------------------------

    def _target(self) -> QRect | None:
        entry = self._buttons.get(self._value)
        if entry is None:
            return None
        b = entry[0]
        return QRect(b.x(), self.height() - 2, b.width(), 2)

    def _place_line(self, slide: bool = False) -> None:
        target = self._target()
        if target is None:
            self._line.hide()
            return
        start = self._line.geometry()
        was_shown = self._line.isVisible() and start.width() > 0
        self._line.show()
        self._line.raise_()
        if self._line_anim is not None:
            try:
                self._line_anim.stop()
            except RuntimeError:
                pass
            self._line_anim = None
        if not (slide and was_shown and motion.enabled()) or start == target:
            self._line.setGeometry(target)
            return

        def step(t: float) -> None:
            end = self._target() or target       # the tabs may have moved meanwhile
            self._line.setGeometry(
                round(start.x() + (end.x() - start.x()) * t), end.y(),
                max(1, round(start.width() + (end.width() - start.width()) * t)), 2)

        self._line_anim = motion.animate(self._line, 0.0, 1.0, motion.BASE + 40, step)

    def eventFilter(self, obj, event) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move) and self._line_anim is None:
            self._place_line(False)
        return False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_line(False)


class Seg2(QWidget):
    """Two-icon segmented toggle (list / grid)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str, parent=None):
        super().__init__(parent)
        self._value = value
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"Seg2 {{ background: {theme.PANEL}; border-radius: {theme.RADIUS}px; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self._buttons = {}
        for oid, icon_name in options:
            b = QPushButton()
            b.setFixedSize(30, 28)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=oid: self._pick(i))
            self._buttons[oid] = (b, icon_name)
            lay.addWidget(b)
        self._sync()

    def _pick(self, value: str) -> None:
        if value != self._value:
            self._value = value
            self._sync()
            self.changed.emit(value)

    def _sync(self) -> None:
        for oid, (b, icon_name) in self._buttons.items():
            on = oid == self._value
            b.setIcon(icons.icon(icon_name, theme.INK if on else theme.FAINT, 15))
            b.setIconSize(QSize(15, 15))
            b.setStyleSheet(
                f"background: {theme.PANEL2 if on else 'transparent'};"
                f"border: none; border-radius: {theme.RADIUS_SM}px;"
            )


# ---------------------------------------------------------------------------
# Key/value rows, sections, empty states
# ---------------------------------------------------------------------------

class KVRow(QWidget):
    """Inspector key/value row: 104px key column, hairline underneath."""

    def __init__(self, key: str, value, mono: bool = False,
                 last: bool = False, parent=None, stacked: bool = False):
        """*stacked*: the value under the key, on the full width (a path
        needs the room)."""
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        if stacked and isinstance(value, QWidget):
            col = QVBoxLayout()
            col.setContentsMargins(0, 8, 0, 6)
            col.setSpacing(2)
            col.addWidget(label(key, "dim"))
            col.addWidget(value)
            outer.addLayout(col)
            if not last:
                outer.addWidget(hline())
            return
        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 8)
        row.setSpacing(12)
        k = label(key, "dim")
        k.setFixedWidth(104)
        k.setAlignment(Qt.AlignmentFlag.AlignTop)
        row.addWidget(k)
        if isinstance(value, QWidget):
            row.addWidget(value, 1)
        else:
            v = QLabel(breakable(value) if mono else str(value))
            v.setWordWrap(True)
            if mono:
                set_cls(v, "mono")
                v.setToolTip(str(value))
            row.addWidget(v, 1)
        outer.addLayout(row)
        if not last:
            outer.addWidget(hline())


class EmptyState(QWidget):
    """Centered icon + message (.empty2)."""

    def __init__(self, icon_name: str, text: str, title: str = "",
                 bullets: list[str] | None = None, pill_text: str = "", parent=None,
                 action: QWidget | None = None):
        """*action*: the button for the one thing to do here — an empty
        place says what it is for and offers the way in, it does not explain
        a right-click."""
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 60, 30, 60)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QLabel()
        box.setPixmap(icons.icon_pixmap(icon_name, theme.FAINT, 26))
        box.setFixedSize(56, 56)
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.setStyleSheet(f"background: {theme.PANEL}; border-radius: {theme.RADIUS_LG}px;")
        lay.addWidget(box, 0, Qt.AlignmentFlag.AlignHCenter)
        if title:
            t = label(title)
            t.setStyleSheet(f"font-size: {theme.FS_LG}px; font-weight: 700;")
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(t)
        msg = label(text, "dim")
        msg.setWordWrap(True)
        msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        msg.setMaximumWidth(340)
        lay.addWidget(msg, 0, Qt.AlignmentFlag.AlignHCenter)
        for b in bullets or []:
            row = label(f"–  {b}", "dim")
            row.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(row)
        if pill_text:
            lay.addSpacing(2)
            pill = Pill(pill_text, "faint")
            lay.addWidget(pill, 0, Qt.AlignmentFlag.AlignHCenter)
        if action is not None:
            lay.addSpacing(4)
            lay.addWidget(action, 0, Qt.AlignmentFlag.AlignHCenter)


class ProgressSegments(QWidget):
    """Segmented per-department completion bar + percentage."""

    def __init__(self, statuses: dict[str, str], pct: int, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        track = QHBoxLayout()
        track.setSpacing(3)
        for dept, st in statuses.items():
            seg = QFrame()
            seg.setFixedHeight(8)
            seg.setToolTip(f"{dept}: {STATUS_LABELS.get(st, (st,))[0]}")
            color = theme.PANEL2 if st in theme.STATUS_QUIET else \
                theme.STATUS_COLORS.get(st, theme.PANEL2)
            seg.setStyleSheet(f"background: {color}; border-radius: 4px;")   # round: half of 8
            seg.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            track.addWidget(seg)
        lay.addLayout(track, 1)
        pl = label(f"{pct}%", "strong")
        pl.setFixedWidth(38)
        pl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(pl)


# ---------------------------------------------------------------------------
# Flow grid layout (CSS: repeat(auto-fill, minmax(minw, 1fr)))
# ---------------------------------------------------------------------------

class FlowGridLayout(QLayout):
    """Uniform responsive grid: as many columns as fit at min width,
    stretched to fill; every row as tall as its tallest item."""

    def __init__(self, min_width: int = 260, gap: int = 12, parent=None):
        super().__init__(parent)
        self._items = []
        self._minw = min_width
        self._gap = gap

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, width):  # noqa: N802
        return self._layout(width, apply=False)

    def setGeometry(self, rect):  # noqa: N802
        super().setGeometry(rect)
        self._layout(rect.width(), apply=True, origin=rect.topLeft())

    def sizeHint(self):  # noqa: N802
        return QSize(self._minw, self.heightForWidth(self._minw))

    def minimumSize(self):  # noqa: N802
        return QSize(self._minw, 40)

    def columns(self, width: int | None = None) -> int:
        """How many columns the grid has at *width* (its own, by default) —
        the keyboard moves a whole line of cards with Up / Down."""
        if width is None:
            width = self.geometry().width()
        return max(1, (width + self._gap) // (self._minw + self._gap))

    def _layout(self, width: int, apply: bool, origin: QPoint | None = None) -> int:
        if not self._items:
            return 0
        gap = self._gap
        # CSS auto-fill semantics: track count comes from the width alone,
        # so a lone item stays one-track wide instead of stretching.
        cols = self.columns(width)
        cell_w = (width - (cols - 1) * gap) // cols
        x0, y0 = (origin.x(), origin.y()) if origin else (0, 0)
        y = y0
        i = 0
        while i < len(self._items):
            row = self._items[i:i + cols]
            heights = []
            for item in row:
                hint = item.sizeHint()
                if item.hasHeightForWidth():
                    heights.append(item.heightForWidth(cell_w))
                else:
                    heights.append(hint.height())
            row_h = max(heights) if heights else 0
            if apply:
                for c, item in enumerate(row):
                    item.setGeometry(QRect(x0 + c * (cell_w + gap), y, cell_w, row_h))
            y += row_h + gap
            i += cols
        return y - y0 - gap


# ---------------------------------------------------------------------------
# Tile
# ---------------------------------------------------------------------------

class Tile(QFrame):
    """Rounded card: 40px tinted icon, title, sub, right widget, extra row."""

    clicked = Signal()
    opened = Signal()

    def __init__(self, icon_name: str, title: str, sub: str = "",
                 hue: str | None = None, right: QWidget | None = None,
                 parent=None):
        super().__init__(parent)
        self._selected = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(12)
        ico = QLabel()
        ico.setFixedSize(40, 40)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        color = hue or theme.FAINT
        bg = theme.hexa(hue, 0.14) if hue else theme.PANEL2
        ico.setPixmap(icons.icon_pixmap(icon_name, color, 20))
        ico.setStyleSheet(f"background: {bg}; border-radius: {theme.RADIUS}px;")
        top.addWidget(ico)
        txt = QVBoxLayout()
        txt.setSpacing(1)
        t = ElidedLabel(title)
        t.setStyleSheet("font-weight: 700;")
        txt.addWidget(t)
        if sub:
            s = ElidedLabel(sub, "dim small")
            s.setStyleSheet(f"color: {theme.MUTE}; font-size: {theme.FS_SM}px;")
            txt.addWidget(s)
        top.addLayout(txt, 1)
        if right is not None:
            top.addWidget(right, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        self.body = lay
        self._sync()

    def add_chip_row(self, chips: list[str]) -> None:
        row = QHBoxLayout()
        row.setSpacing(6)
        for text in chips:
            row.addWidget(Tag(text, theme.MUTE, mono=True))
        row.addStretch(1)
        self.body.addLayout(row)

    def add_foot(self, user: str, right_text: str) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(Avatar(user, 18))
        row.addWidget(label(user, "dim small"))
        row.addStretch(1)
        row.addWidget(label(right_text, "dim small"))
        self.body.addLayout(row)

    def set_selected(self, on: bool) -> None:
        if on != self._selected:
            self._selected = on
            self._sync()

    def _sync(self) -> None:
        border = theme.SELECT_LINE if self._selected else theme.LINE
        width = 2 if self._selected else 1
        pad = 13 if self._selected else 14
        self.layout().setContentsMargins(pad, pad, pad, pad)
        self.setStyleSheet(
            f"Tile {{ background: {theme.PANEL2 if self._selected else theme.PANEL};"
            f"border: {width}px solid {border};"
            f"border-radius: {theme.RADIUS_LG}px; }}"
            f"Tile:hover {{ background: {theme.PANEL2}; }}"
        )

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


# ---------------------------------------------------------------------------
# Path bar
# ---------------------------------------------------------------------------

class PathBar(QWidget):
    """Breadcrumbs + search + page controls (.pathbar)."""

    jumped = Signal(int)
    searched = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        row = self._row = QHBoxLayout()
        row.setContentsMargins(theme.GUTTER - 8, 10, theme.GUTTER, 10)   # crumbs pad 8 themselves
        row.setSpacing(14)
        self._crumbs = QHBoxLayout()
        self._crumbs.setSpacing(2)
        row.addLayout(self._crumbs)
        row.addStretch(1)
        self._right = QHBoxLayout()
        self._right.setSpacing(8)
        self.search = SearchBox()
        self.search.setToolTip("Search this page ( / or Ctrl+K )")
        self.search.textChanged.connect(self.searched.emit)
        self._right.addWidget(self.search)
        row.addLayout(self._right)
        outer.addLayout(row)
        outer.addWidget(hline())

    def add_right(self, widget: QWidget) -> None:
        self._right.addWidget(widget)
        self._fit_crumbs()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_crumbs()

    def _fit_crumbs(self) -> None:
        """When the bar is too narrow for the whole path, fold the middle of
        it into "…" — the first crumb and the last two always stay whole. A
        squeezed crumb showing half a word reads as a bug."""
        parts = getattr(self, "_parts", [])
        if not parts:
            return
        for sep, button in parts:
            button.setVisible(True)
            if sep is not None:
                sep.setVisible(True)
        self._more.setVisible(False)
        margins = self._row.contentsMargins()
        # the search box gives way first: count the right side at its narrowest
        right = self._right.sizeHint().width() - max(
            0, self.search.sizeHint().width() - SEARCH_MIN)
        room = (self.width() - margins.left() - margins.right()
                - right - self._row.spacing() - 8)

        def needed() -> int:
            total = 0 if self._more.isHidden() else self._more.sizeHint().width() + 2
            for sep, button in parts:
                if sep is not None and not sep.isHidden():
                    total += sep.sizeHint().width() + 2
                if not button.isHidden():
                    total += button.sizeHint().width() + 2
            return total

        # fold from the left of the middle; the folded crumbs' separators go
        # with them, except the first one, which now leads to the "…"
        middle = list(range(1, max(1, len(parts) - 2)))
        folded = 0
        while needed() > room and middle:
            sep, button = parts[middle.pop(0)]
            button.setVisible(False)
            if sep is not None and folded:
                sep.setVisible(False)
            folded += 1
            self._more.setVisible(True)

    def set_crumbs(self, items: list[dict]) -> None:
        clear_layout(self._crumbs)
        self._parts = []
        self._more = QLabel("…")
        self._more.setStyleSheet(f"color: {theme.FAINT}; font-weight: 700; padding: 0 6px;")
        self._more.setToolTip(" / ".join(str(i.get("label", "")) for i in items))
        last = len(items) - 1
        for i, item in enumerate(items):
            sep = None
            if i > 0:
                sep = QLabel()
                sep.setPixmap(icons.icon_pixmap("chev", theme.FAINT, 12))
                self._crumbs.addWidget(sep)
            if i == 1:                      # the fold sits right after the first separator
                self._crumbs.addWidget(self._more)
            b = QPushButton(item.get("label", ""))
            b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            is_last = i == last
            quiet = bool(item.get("quiet"))          # "nothing chosen yet": not a place
            color = theme.FAINT if quiet else (theme.INK if is_last else theme.MUTE)
            if item.get("icon"):
                b.setIcon(icons.icon(item["icon"], theme.MUTE if is_last else theme.FAINT, 14))
                b.setIconSize(QSize(14, 14))
            # the sans face throughout: a crumb is a place, not a file name
            b.setStyleSheet(
                f"QPushButton {{ color: {color}; background: transparent; border: none;"
                f"border-radius: {theme.RADIUS_SM}px; padding: 5px 8px; font-weight: 600; }}"
                + ("" if is_last else
                   f"QPushButton:hover {{ background: {theme.HOVER}; color: {theme.INK}; }}")
            )
            if is_last:
                b.setCursor(Qt.CursorShape.ArrowCursor)
            else:
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, idx=i: self.jumped.emit(idx))
            self._crumbs.addWidget(b)
            self._parts.append((sep, b))
        if len(items) < 2:                  # nowhere to put the fold: keep it out
            self._more.setParent(self)
        self._more.setVisible(False)
        self._fit_crumbs()


# ---------------------------------------------------------------------------
# Collapsible group header (.fgroup / .mgroup-head)
# ---------------------------------------------------------------------------

class GroupHeader(HoverMore, QWidget):
    """A collapsible group line (chevron, folder icon, title, count). Left
    click toggles; a right click — or the "…" at its end, with *menu* —
    asks the page for a menu (``menu_requested`` with the global point).

    *when*: the date of the newest thing inside, shown at the right **only
    while the group is closed** — so a list of closed groups still says
    which one moved last. *when_width* / *trail* line it up under a table's
    DATE column (its width, and the room of the columns after it)."""

    toggled = Signal(bool)
    menu_requested = Signal(object)

    def __init__(self, title: str, count_text: str, hue: str,
                 open_: bool = True, flat: bool = False, parent=None,
                 when=None, when_width: int = 0, trail: int = 0, menu: bool = False):
        super().__init__(parent)
        self._open = open_
        self._hue = hue
        self._flat = flat
        self._selected = False
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12 if not flat else 4, 0, 16 if menu else 12, 0)
        lay.setSpacing(8)
        self._chev = QLabel()
        lay.addWidget(self._chev)
        self._ico = QLabel()
        lay.addWidget(self._ico)
        t = label(title, "strong")
        lay.addWidget(t)
        lay.addWidget(label(count_text, "faint small"))
        lay.addStretch(1)
        self._when = None
        if when is not None:
            self._when = when_label(when, "dim")
            if when_width:
                self._when.setFixedWidth(when_width)
            lay.addWidget(self._when)
            if trail:
                lay.addSpacing(trail)
        if menu:
            self.add_more(lay)
        self._sync()

    def is_open(self) -> bool:
        return self._open

    def set_selected(self, on: bool) -> None:
        """The keyboard is on this line (see `ListKeys`)."""
        self._selected = bool(on)
        self.pin_more(self._selected)
        self._sync()

    def _sync(self) -> None:
        chev = icons.icon_pixmap("chev", theme.FAINT, 12)
        if self._open:
            chev = chev.transformed(QTransform().rotate(90))
        self._chev.setPixmap(chev)
        self._ico.setPixmap(icons.icon_pixmap(
            "folderOpen" if self._open else "folder", self._hue, 16))
        mark_selected(self, self._selected)
        ground = theme.SELECT if self._selected and self._flat else (
            theme.PANEL2 if not self._flat else "transparent")
        self.setStyleSheet(
            f"GroupHeader {{ background: {ground}; border-radius: "
            f"{theme.RADIUS_SM if self._flat else 0}px; }}"
            f"GroupHeader:hover {{ background: {'#2F3036' if not self._flat else theme.HOVER}; }}")
        if self._when is not None:
            # keep its room when hidden: the "…" must not jump sideways
            policy = self._when.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            self._when.setSizePolicy(policy)
            self._when.setVisible(not self._open)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        if event.button() == Qt.MouseButton.RightButton:
            try:
                pos = event.globalPosition().toPoint()
            except AttributeError:  # pragma: no cover - Qt5 bindings
                pos = event.globalPos()
            self.menu_requested.emit(pos)
            return
        self._open = not self._open
        self._sync()
        self.toggled.emit(self._open)


class ListKeys:
    """Mixin for a page whose list is rebuilt on every change: the page —
    not its rows, which do not live long enough — takes the keyboard.

    While drawing, the page registers each row with `key_row`; then
    Up / Down move the selection, Right / Left unfold and fold (Left on a
    line with nothing to fold goes to the line it belongs to), Enter opens
    (or folds, for a group), the Menu key (or Shift+F10) opens the row's
    "…" menu. Rows of a **grid** (cards) say so with *grid* and *cols*:
    there the four arrows move as on a board. `keys_press` returns False
    for any other key. The selected row itself (its lift and red mark) is
    what shows where the keyboard is.
    """

    _key_rows: list = []

    def keys_reset(self) -> None:
        self._key_rows = []

    def key_row(self, row, select, selected: bool, open_=None, toggle=None,
                is_open=None, parent=None, grid=None, cols=1) -> None:
        """*select*: what the arrows call to select this row; *open_*: what
        Enter does; *toggle*: what Right / Left do (*is_open*: its state);
        *parent*: selects the line this one belongs to (Left, when there is
        nothing to fold). A card of a grid gives *grid* (anything that names
        its grid) and *cols* (its number of columns, or a function that
        returns it — the layout knows it only once it is on screen)."""
        self._key_rows.append({"row": row, "select": select, "selected": bool(selected),
                               "open": open_, "toggle": toggle, "is_open": is_open,
                               "parent": parent, "grid": grid, "cols": cols})

    def keys_show_selected(self, scroll) -> None:
        """After a redraw, keep the selected row in view."""
        row = next((r["row"] for r in self._key_rows if r["selected"]), None)
        if row is None:
            return

        def bring() -> None:
            try:
                # up and down only: Qt would also centre a row wider than
                # the view, and a page scrolled sideways jumped at each key
                side = scroll.horizontalScrollBar()
                x = side.value()
                scroll.ensureWidgetVisible(row, 0, 24)
                side.setValue(x)
            except RuntimeError:           # rebuilt meanwhile
                pass

        QTimer.singleShot(0, bring)

    @staticmethod
    def _cols_of(entry) -> int:
        cols = entry["cols"]
        try:
            return max(1, int(cols() if callable(cols) else cols))
        except (RuntimeError, TypeError, ValueError):
            return 1

    def _key_target(self, at: int, key) -> int:
        """Where an arrow leads from row *at* (the same index: nowhere)."""
        rows = self._key_rows
        last = len(rows) - 1
        if at < 0:
            return 0
        cur = rows[at]
        step = 1 if key in (Qt.Key.Key_Down, Qt.Key.Key_Right) else -1
        if cur["grid"] is None:                      # a line of a list
            return max(0, min(last, at + step))
        same = [i for i, r in enumerate(rows) if r["grid"] == cur["grid"]]
        first, end = same[0], same[-1]
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):   # along the row of cards
            return max(first, min(end, at + step))
        cols = self._cols_of(cur)
        target = at + step * cols
        if first <= target <= end:
            return target
        if step > 0:
            # the last line of cards may be shorter: land on its last card,
            # else leave the grid for what follows it
            if (at - first) // cols < (end - first) // cols:
                return end
            return min(last, end + 1)
        return max(0, first - 1) if first > 0 else at    # up: the line above the grid

    def keys_press(self, event) -> bool:
        key = event.key()
        rows = self._key_rows
        at = next((i for i, r in enumerate(rows) if r["selected"]), -1)
        cur = rows[at] if at >= 0 else None
        anchor = cur if cur is not None else (rows[0] if rows else None)
        in_grid = anchor is not None and anchor["grid"] is not None   # nothing selected yet:
        # the first row decides (a wall of cards takes Left / Right from the start)
        arrows = (Qt.Key.Key_Down, Qt.Key.Key_Up)
        if in_grid:
            arrows += (Qt.Key.Key_Left, Qt.Key.Key_Right)
        if key in arrows:
            if not rows:
                return False
            target = self._key_target(at, key)
            if target != at or at < 0:
                motion.arm("trace")
                rows[target]["select"]()
            return True
        if cur is None:
            return False
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            action = cur["open"] or cur["toggle"]
            if action is not None:
                action()
            return True
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Left):
            unfold = key == Qt.Key.Key_Right
            if cur["toggle"] is not None and bool(cur["is_open"]) != unfold:
                cur["toggle"]()
            elif not unfold and cur["parent"] is not None:
                motion.arm("trace")
                cur["parent"]()              # nothing to fold: up to its line
            return True
        if key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and event.modifiers()
                                      & Qt.KeyboardModifier.ShiftModifier):
            more = getattr(cur["row"], "_more", None)
            if more is not None:
                more.click()
            return True
        return False


class OlderRow(QWidget):
    """The line that stands for the older versions of a group: *4 older
    versions*. One click shows or hides them. Every page folds its versions
    the same way — the latest (and what is in use: a PUBLISH tag, the
    selected one) stays in view, the history is one click away."""

    toggled = Signal(bool)

    def __init__(self, count: int, open_: bool, indent: int = 38,
                 noun: str = "version", card: bool = False, parent=None):
        super().__init__(parent)
        self._open = open_
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(30)
        self.setObjectName("olderRow")
        frame = (f"border: 1px dashed {theme.LINE2}; border-radius: {theme.RADIUS}px;"
                 if card else f"border-bottom: 1px solid {theme.LINE};")
        self.setStyleSheet(
            f"#olderRow {{ background: transparent; {frame} }}"
            f"#olderRow:hover {{ background: {theme.HOVER}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(indent, 0, 16, 0)
        lay.setSpacing(8)
        chev = icons.icon_pixmap("chev", theme.FAINT, 12)
        if open_:
            chev = chev.transformed(QTransform().rotate(90))
        arrow = QLabel()
        arrow.setPixmap(chev)
        lay.addWidget(arrow)
        plural = "" if count == 1 else "s"
        text = label(f"{count} older {noun}{plural}" if not open_
                     else f"Hide {count} older {noun}{plural}", "faint small")
        lay.addWidget(text)
        lay.addStretch(1)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggled.emit(not self._open)      # last: the page rebuilds


def fold(versions: list, keep) -> tuple[list, list]:
    """Split *versions* (newest first) into what stays in view and the older
    ones that fold away. The newest always stays; ``keep(version)`` says
    which others do (a PUBLISH tag, the selected one)."""
    shown, older = [], []
    for i, version in enumerate(versions):
        (shown if i == 0 or keep(version) else older).append(version)
    return shown, older


def small_pixmap(path, width: int, height: int) -> QPixmap | None:
    """A small picture of an image file, decoded small (a 4K frame is not
    loaded whole just to draw a thumbnail in a row). None if unreadable."""
    from qtpy.QtGui import QImageReader
    try:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and size.width() > 0 and size.height() > 0:
            reader.setScaledSize(size.scaled(width * 2, height * 2,
                                             Qt.AspectRatioMode.KeepAspectRatioByExpanding))
        image = reader.read()
    except Exception:
        return None
    if image.isNull():
        return None
    pix = QPixmap.fromImage(image).scaled(
        width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation)
    x, y = max(0, (pix.width() - width) // 2), max(0, (pix.height() - height) // 2)
    return pix.copy(x, y, width, height)


# ---------------------------------------------------------------------------
# Switch, clamped text
# ---------------------------------------------------------------------------

class Switch(QWidget):
    """An on/off switch (a pill with a round thumb): green when on. A click,
    or Space / Enter with the keyboard on it, flips it and emits
    ``changed(on)``."""

    changed = Signal(bool)
    W, H = 34, 20

    def __init__(self, on: bool = False, parent=None):
        super().__init__(parent)
        self._on = bool(on)
        self._pos = 1.0 if self._on else 0.0          # where the thumb is, 0 (off) to 1 (on)
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def is_on(self) -> bool:
        return self._on

    def set_on(self, on: bool) -> None:
        """Set the state without emitting."""
        self._on = bool(on)
        self._pos = 1.0 if self._on else 0.0
        self.update()

    def _slide(self, value: float) -> None:
        self._pos = value
        self.update()

    def flip(self) -> None:
        self._on = not self._on
        end = 1.0 if self._on else 0.0
        if motion.enabled():
            motion.animate(self, self._pos, end, motion.FAST + 20, self._slide)
        else:
            self._pos = end
            self.update()
        self.changed.emit(self._on)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(local_pos(event)):
            self.flip()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.flip()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.OK if self._on else theme.LINE2))
        p.drawRoundedRect(0, 0, self.W, self.H, self.H / 2, self.H / 2)
        d = self.H - 6
        x = 3 + round((self.W - d - 6) * self._pos)
        p.setBrush(QColor("#FFFFFF" if self._on else theme.MUTE))
        p.drawEllipse(x, 3, d, d)
        p.end()                       # keyboard focus: the app's focus ring (gui/keys.py)


class ClampLabel(QWidget):
    """Wrapped text held to a number of lines: what does not fit ends with
    "…" (the full text is the tooltip). Always the height of its lines, so
    cards that carry one line up whatever their text."""

    def __init__(self, text: str, lines: int = 2, color: str | None = None,
                 size: float = theme.FS_MD, parent=None):
        super().__init__(parent)
        self._text = " ".join(str(text or "").split())
        self._lines = max(1, int(lines))
        self._color = color or theme.MUTE
        self._size = size
        self.setToolTip(self._text)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self._metrics().lineSpacing() * self._lines + 2)

    def _font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(max(9, round(self._size)))
        return font

    def _metrics(self) -> QFontMetrics:
        return QFontMetrics(self._font())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(160, self.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(60, self.height())

    def shown_lines(self, width: int | None = None) -> list[str]:
        """The text as it is drawn at *width*: at most the lines allowed,
        the last one cut with "…" when there is more."""
        from qtpy.QtGui import QTextLayout

        width = self.width() if width is None else width
        font, metrics = self._font(), self._metrics()
        layout = QTextLayout(self._text, font)
        layout.beginLayout()
        out: list[str] = []
        while len(out) < self._lines:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(max(10, width))
            start, length = line.textStart(), line.textLength()
            last = len(out) == self._lines - 1
            if last and start + length < len(self._text):
                out.append(metrics.elidedText(self._text[start:], Qt.TextElideMode.ElideRight,
                                              max(10, width)))
            else:
                out.append(self._text[start:start + length].rstrip())
        layout.endLayout()
        return out

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setFont(self._font())
        p.setPen(QColor(self._color))
        metrics = self._metrics()
        y = metrics.ascent() + 1
        for text in self.shown_lines():
            p.drawText(0, y, text)
            y += metrics.lineSpacing()
        p.end()


# ---------------------------------------------------------------------------
# Toast
# ---------------------------------------------------------------------------

class Toast(QFrame):
    """The message at the bottom of the window. Three kinds, told apart at a
    glance — a failure must never look like a success:

    - ``ok``     done (green check), gone after a moment;
    - ``info``   a plain remark — "pick an asset first" (grey mark), gone
                 after a moment;
    - ``error``  it did not work (red mark, red edge): it **stays** until
                 it is closed, so it can be read.

    A message may carry one *action* — ``("Undo", callable)``: it then
    stays a little longer and shows a button."""

    SHORT, LONG = 2600, 7000
    _ICONS = {"ok": ("check", "OK"), "info": ("info", "MUTE"), "error": ("alert", "DANGER")}

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.hide()
        self.kind = "ok"
        self._action = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.setObjectName("toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 9, 10, 9)
        lay.setSpacing(9)
        self._mark = QLabel()
        lay.addWidget(self._mark, 0, Qt.AlignmentFlag.AlignVCenter)
        self._text = label("", "strong")
        self._text.setWordWrap(True)
        lay.addWidget(self._text, 1)
        self._act = btn("", sm=True)
        self._act.clicked.connect(self._run_action)
        lay.addWidget(self._act)
        self._close = QPushButton()
        self._close.setFixedSize(24, 24)
        self._close.setIcon(icons.icon("x", theme.MUTE, 12))
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.setToolTip("Close")
        self._close.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none;"
            f"border-radius: {theme.RADIUS_SM}px; }}"
            f"QPushButton:hover {{ background: {theme.SELECT}; }}")
        self._close.clicked.connect(self.hide)
        lay.addWidget(self._close)

    def text(self) -> str:
        return self._text.text()

    def action_label(self) -> str:
        return self._act.text() if self._action is not None else ""

    def _run_action(self, *_) -> None:
        action, self._action = self._action, None
        self.hide()
        if action is not None:
            action[1]()

    def _fit_text(self) -> None:
        """One line when the message fits, folded when it is long — and the
        text always as tall as the lines it takes. The width is asked to
        the label itself (its real font, its own margins): measured apart,
        it came out a pixel short, the message folded in two inside a box
        one line high and both lines were cut."""
        lay = self.layout()
        margins = lay.contentsMargins()
        others = margins.left() + margins.right() + 2 * self.frameWidth() + 2
        for widget in (self._mark, self._act, self._close):
            if not widget.isHidden():
                others += widget.sizeHint().width() + lay.spacing()
        self._text.setMinimumSize(0, 0)
        self._text.setMaximumSize(16777215, 16777215)
        self._text.setWordWrap(False)
        natural = self._text.sizeHint().width() + 2          # on one line
        self._text.setWordWrap(True)
        width = max(80, min(natural, self.maximumWidth() - others))
        for _ in range(2):
            self._text.setFixedWidth(width)
            self._text.setFixedHeight(max(self._text.heightForWidth(width),
                                          self._text.fontMetrics().height()))
            lay.invalidate()
            over = self.sizeHint().width() - self.maximumWidth()
            if over <= 0 or width - over < 80:
                break
            width -= over                    # the box's own measure has the last word

    def place(self) -> None:
        """Bottom centre of the window, just above the footer bars so it
        never covers their buttons (call again when the window is resized)."""
        parent = self.parentWidget()
        if parent is not None:
            self.move((parent.width() - self.width()) // 2,
                      parent.height() - self.height() - theme.FOOTER_H - 14)

    def show_message(self, text: str, ms: int | None = None, kind: str = "ok",
                     action: tuple | None = None) -> None:
        kind = kind if kind in self._ICONS else "ok"
        self.kind = kind
        self._action = action if action and callable(action[1]) else None
        icon_name, color = self._ICONS[kind]
        self._mark.setPixmap(icons.icon_pixmap(icon_name, getattr(theme, color), 15))
        self._text.setText(text)
        self._act.setVisible(self._action is not None)
        if self._action is not None:
            self._act.setText(str(self._action[0]))
        sticky = kind == "error"
        self._close.setVisible(sticky or self._action is not None)
        edge_color = theme.hexa(theme.DANGER, 0.65) if sticky else theme.LINE2
        self.setStyleSheet(
            f"#toast {{ background: #2C2D33; border: 1px solid {edge_color};"
            f"border-radius: {theme.RADIUS}px; }}")
        parent = self.parentWidget()
        room = max(240, (parent.width() if parent is not None else 900) - 120)
        self.setMaximumWidth(min(620, room))
        self._fit_text()
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        self._timer.stop()
        if not sticky:
            self._timer.start(ms if ms is not None else (
                self.LONG if self._action is not None else self.SHORT))
        motion.fade_in(self, rise=10)
