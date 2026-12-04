"""Shared v02 components: pills, tags, tiles, chips, path bar, flow grid…

Every component mirrors a class of the handoff stylesheet and keeps its
name (`Pill` ~ .pill, `Tile` ~ .tile, `PathBar` ~ .pathbar, …).
"""

from __future__ import annotations

from datetime import datetime

from qtpy.QtCore import (QEvent, QMimeData, QObject, QPoint, QRect, QSize, Qt, QTimer, QUrl,
                         Signal)
from qtpy.QtGui import QColor, QDrag, QFont, QFontMetrics, QPainter, QPixmap, QTransform
from qtpy.QtWidgets import (
    QApplication,
    QMenu,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from escale.core.naming import Version
from escale.core.status import STATUS_LABELS, STATUS_MEANING, STATUSES
from escale.gui import icons, theme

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


def rel_time(date: datetime | None) -> str:
    if not date:
        return "—"
    days = round((datetime.now() - date).total_seconds() / 86400)
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days}d ago"
    if days < 30:
        return f"{round(days / 7)}w ago"
    if days < 365:
        return f"{round(days / 30)}mo ago"
    return f"{round(days / 365)}y ago"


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
    font.setPixelSize(12)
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


def swap_widget(scroll, widget: QWidget) -> None:
    """Replace a scroll area's content without deleting the old one on the
    spot: ``setWidget`` would ``delete`` it immediately, and the click that
    triggered the rebuild may still be running inside that very widget."""
    old = scroll.takeWidget()
    if old is not None:
        old.setParent(None)
        old.deleteLater()
    scroll.setWidget(widget)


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


class ElidedLabel(QLabel):
    """Single-line label that elides with …; keeps the full text as tooltip."""

    def __init__(self, text: str = "", cls: str = "", parent=None):
        super().__init__(text, parent)
        self._full = text
        if cls:
            set_cls(self, cls)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt casing)
        self._full = text
        super().setText(text)

    def paintEvent(self, event) -> None:
        metrics = QFontMetrics(self.font())
        elided = metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, self.width())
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
    It follows the row's height by itself."""

    WIDTH = 3

    def __init__(self, row: QWidget):
        super().__init__(row)
        self.setStyleSheet(f"background: {theme.ACCENT}; border: none; border-radius: 0;")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.installEventFilter(self)
        self._fit()
        self.show()

    def _fit(self) -> None:
        row = self.parentWidget()
        if row is not None:
            self.setGeometry(0, 0, self.WIDTH, max(row.height(), 1))
            self.raise_()

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._fit()
        return False


def mark_selected(row: QWidget, on: bool) -> None:
    """Show (or drop) the accent bar of a selected row."""
    mark = getattr(row, "_selection_mark", None)
    if on and mark is None:
        row._selection_mark = SelectionMark(row)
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
            f"padding: 0 9px; font-weight: 700; font-size: 11px;"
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
    """Tinted tag (category, sequence, dept…): 6px radius, 700 weight."""

    def __init__(self, text: str, color: str, parent=None, mono: bool = False):
        super().__init__(text, parent)
        font = f'font-family: "{theme.MONO}";' if mono else ""
        self.setStyleSheet(
            f"color: {color}; background: {theme.CHIP};"
            f"border-radius: {theme.RADIUS_SM}px; padding: 0 8px; font-weight: 700;"
            f"font-size: 11px; {font}"
        )
        _chip(self, theme.TAG_H)


class FmtTag(Tag):
    def __init__(self, fmt: str, lg: bool = False, parent=None):
        color = theme.FMT_COLORS.get(fmt, theme.MUTE)
        super().__init__(fmt.upper(), color, parent, mono=True)
        if lg:
            self.setStyleSheet(self.styleSheet() + "font-size: 12.5px; padding: 0 10px;")
            _chip(self, theme.TAG_H + 6)


class LatestTag(QLabel):
    def __init__(self, parent=None):
        super().__init__("LATEST", parent)
        self.setStyleSheet(
            f"color: {theme.INK}; background: rgba(255,255,255,0.13); border-radius: 5px;"
            f"padding: 0 7px; font-weight: 800; font-size: 10px; letter-spacing: 0.5px;"
        )   # neutral: "the newest" is a fact, not an alarm - PUBLISH is the one in colour
        _chip(self, theme.TAG_H - 2)


class PublishedTag(QLabel):
    """PUBLISH — the export version in use downstream (a shot package, the
    final USD package). Green: the Done colour, a state not a signal."""

    def __init__(self, parent=None):
        super().__init__("PUBLISH", parent)
        self.setStyleSheet(
            f"color: {theme.ON_GREEN}; background: {theme.OK}; border-radius: 5px;"
            f"padding: 0 7px; font-weight: 800; font-size: 10px; letter-spacing: 0.5px;"
        )
        _chip(self, theme.TAG_H - 2)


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
            f"font-size: {max(8, round(size * 0.42))}px;"
        )


# ---------------------------------------------------------------------------
# Buttons & inputs
# ---------------------------------------------------------------------------

def btn(text: str = "", icon_name: str = "", primary: bool = False,
        sm: bool = False, ghost: bool = False, accent: bool = False,
        good: bool = False) -> QPushButton:
    """A button: plain, ``primary`` / ``accent`` (red), ``ghost`` (outline),
    ``good`` (green — a positive state such as the PUBLISH tag), ``sm``."""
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
        color = "white" if (primary or accent or good) else theme.MUTE
        b.setIcon(icons.icon(icon_name, color, 15))
        b.setIconSize(QSize(15, 15))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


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
            f"QPushButton {{ background: {bg}; border: none; border-radius: 7px; }}"
            f"QPushButton:hover {{ background: {theme.HOVER if not self._on else bg}; }}"
        )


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
            f"border-radius: 8px; padding: 0 10px; color: {theme.INK}; }}"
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
            f"ChipRow {{ background: {theme.PANEL}; border-radius: 8px; }}")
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
                f"border-radius: 6px; padding: 4px 11px; font-weight: 600;"
                f"font-size: 12px; }}"
                f"QPushButton:hover {{ color: {theme.INK}; }}"
            )


class TopTabs(QWidget):
    """The main pages as tabs in the top bar (Production · Export · Media):
    icon + name, a red line under the one that is open. ``value`` may be
    ``""`` — none of them, when a plugin page or Settings is showing."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str, str]], value: str = "", parent=None):
        super().__init__(parent)
        self._value = value
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self._buttons: dict[str, tuple] = {}
        self.set_options(options)

    def set_options(self, options: list[tuple[str, str, str]]) -> None:
        """(Re)build the tabs — a plugin switched on or off adds or removes
        its own."""
        lay = self.layout()
        clear_layout(lay)
        self._buttons = {}
        for oid, icon_name, text in options:
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            b.clicked.connect(lambda _=False, i=oid: self._pick(i))
            self._buttons[oid] = (b, icon_name)
            lay.addWidget(b)
        if self._value not in self._buttons:
            self._value = ""
        self._sync()

    def options(self) -> list[str]:
        return list(self._buttons)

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

    def _sync(self) -> None:
        for oid, (b, icon_name) in self._buttons.items():
            on = oid == self._value
            b.setIcon(icons.icon(icon_name, theme.INK if on else theme.FAINT, 16))
            b.setIconSize(QSize(16, 16))
            b.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none;"
                f"border-bottom: 2px solid {theme.ACCENT if on else 'transparent'};"
                f"border-top: 2px solid transparent;"
                f"color: {theme.INK if on else theme.MUTE}; font-weight: 700;"
                f"font-size: 15px; padding: 0 14px; }}"
                + ("" if on else f"QPushButton:hover {{ color: {theme.INK}; }}"))


class Seg2(QWidget):
    """Two-icon segmented toggle (list / grid)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str, parent=None):
        super().__init__(parent)
        self._value = value
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"Seg2 {{ background: {theme.PANEL}; border-radius: 8px; }}")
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
                f"border: none; border-radius: 6px;"
            )


# ---------------------------------------------------------------------------
# Key/value rows, sections, empty states
# ---------------------------------------------------------------------------

class KVRow(QWidget):
    """Inspector key/value row: 104px key column, hairline underneath."""

    def __init__(self, key: str, value, mono: bool = False,
                 last: bool = False, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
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
                 bullets: list[str] | None = None, pill_text: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 60, 30, 60)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QLabel()
        box.setPixmap(icons.icon_pixmap(icon_name, theme.FAINT, 26))
        box.setFixedSize(56, 56)
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.setStyleSheet(f"background: {theme.PANEL}; border-radius: 14px;")
        lay.addWidget(box, 0, Qt.AlignmentFlag.AlignHCenter)
        if title:
            t = label(title)
            t.setStyleSheet("font-size: 18px; font-weight: 800;")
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
            seg.setStyleSheet(f"background: {color}; border-radius: 3px;")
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

    def _layout(self, width: int, apply: bool, origin: QPoint | None = None) -> int:
        if not self._items:
            return 0
        gap = self._gap
        # CSS auto-fill semantics: track count comes from the width alone,
        # so a lone item stays one-track wide instead of stretching.
        cols = max(1, (width + gap) // (self._minw + gap))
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
        ico.setStyleSheet(f"background: {bg}; border-radius: 10px;")
        top.addWidget(ico)
        txt = QVBoxLayout()
        txt.setSpacing(1)
        t = ElidedLabel(title)
        t.setStyleSheet("font-weight: 700;")
        txt.addWidget(t)
        if sub:
            s = ElidedLabel(sub, "dim small")
            s.setStyleSheet(f"color: {theme.MUTE}; font-size: 12px;")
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
            c = QLabel(text)
            c.setStyleSheet(
                f'font-family: "{theme.MONO}"; font-size: 11px; color: {theme.MUTE};'
                f"background: {theme.PANEL2}; border: 1px solid {theme.LINE};"
                f"border-radius: 5px; padding: 1px 7px;"
            )
            row.addWidget(c)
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
            f"border-radius: 12px; }}"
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
            is_last = i == last
            color = theme.INK if is_last else theme.MUTE
            if item.get("icon"):
                b.setIcon(icons.icon(item["icon"], theme.MUTE if is_last else theme.FAINT, 14))
                b.setIconSize(QSize(14, 14))
            font = f'font-family: "{theme.MONO}"; font-size: 12.5px;' if item.get("mono") else ""
            b.setStyleSheet(
                f"QPushButton {{ color: {color}; background: transparent; border: none;"
                f"border-radius: 7px; padding: 5px 8px; font-weight: 600; {font} }}"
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

class GroupHeader(QWidget):
    """A collapsible group line (chevron, folder icon, title, count). Left
    click toggles, right click asks the page for a menu (``menu_requested``
    with the global point)."""

    toggled = Signal(bool)
    menu_requested = Signal(object)

    def __init__(self, title: str, count_text: str, hue: str,
                 open_: bool = True, flat: bool = False, parent=None):
        super().__init__(parent)
        self._open = open_
        self._hue = hue
        self._flat = flat
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12 if not flat else 4, 0, 12, 0)
        lay.setSpacing(8)
        self._chev = QLabel()
        lay.addWidget(self._chev)
        self._ico = QLabel()
        lay.addWidget(self._ico)
        t = label(title, "strong")
        lay.addWidget(t)
        lay.addWidget(label(count_text, "faint small"))
        lay.addStretch(1)
        if not flat:
            self.setStyleSheet(f"GroupHeader {{ background: {theme.PANEL2}; }}")
        self._sync()

    def is_open(self) -> bool:
        return self._open

    def _sync(self) -> None:
        chev = icons.icon_pixmap("chev", theme.FAINT, 12)
        if self._open:
            chev = chev.transformed(QTransform().rotate(90))
        self._chev.setPixmap(chev)
        self._ico.setPixmap(icons.icon_pixmap(
            "folderOpen" if self._open else "folder", self._hue, 16))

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
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def is_on(self) -> bool:
        return self._on

    def set_on(self, on: bool) -> None:
        """Set the state without emitting."""
        self._on = bool(on)
        self.update()

    def flip(self) -> None:
        self._on = not self._on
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
        x = self.W - d - 3 if self._on else 3
        p.setBrush(QColor("#FFFFFF" if self._on else theme.MUTE))
        p.drawEllipse(x, 3, d, d)
        if self.hasFocus():
            pen = p.pen()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor(theme.INK))
            p.drawRoundedRect(0.5, 0.5, self.W - 1, self.H - 1, self.H / 2, self.H / 2)
            p.setPen(pen)
        p.end()


class ClampLabel(QWidget):
    """Wrapped text held to a number of lines: what does not fit ends with
    "…" (the full text is the tooltip). Always the height of its lines, so
    cards that carry one line up whatever their text."""

    def __init__(self, text: str, lines: int = 2, color: str | None = None,
                 size: float = 12.5, parent=None):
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
    """Bottom-center notification with a green check, auto-hides."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.setStyleSheet(
            f"Toast {{ background: #2C2D33; border: 1px solid {theme.LINE2};"
            f"border-radius: 10px; }}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(9)
        check = QLabel()
        check.setPixmap(icons.icon_pixmap("check", theme.OK, 14))
        lay.addWidget(check)
        self._text = label("", "strong")
        lay.addWidget(self._text)

    def show_message(self, text: str, ms: int = 2600) -> None:
        self._text.setText(text)
        self.adjustSize()
        parent = self.parentWidget()
        if parent:
            self.move((parent.width() - self.width()) // 2,
                      parent.height() - self.height() - 22)
        self.show()
        self.raise_()
        self._timer.start(ms)
