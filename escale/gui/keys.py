"""Keyboard — where the keyboard is (the focus ring) and what it can do
(the shortcut sheet).

**The focus ring.** Qt only showed keyboard focus on text fields; a button,
a tab or a switch reached with Tab showed nothing. One ring, drawn here for
the whole app, follows whatever has the keyboard — but only while the
keyboard is being used: a click hides it, Tab brings it back (the way
macOS and the web do it). Text fields keep their own red border; a list
page shows its selected line instead (set the ``ring`` property to
``"off"`` on such a widget).

**Enter presses the button that has the keyboard** (Qt only does that
inside dialogs, where `Modal` already decides).

**The shortcuts** live in `MainWindow` (`_bind_keys`); `SHORTCUTS` below is
the list shown by F1 — keep the two in step.
"""

from __future__ import annotations

from qtpy.QtCore import QEvent, QObject, QRect, Qt, QTimer
from qtpy.QtGui import QColor, QGuiApplication, QPainter, QPen
from qtpy.QtWidgets import (QAbstractScrollArea, QApplication, QDialog, QHBoxLayout, QLabel,
                            QLineEdit, QPlainTextEdit, QPushButton, QTextEdit, QWidget)

from escale.gui import motion, theme

# (keys, what they do) — the sheet behind F1, in the order people look for them
SHORTCUTS = [
    ("/  or  Ctrl+K", "Search the page"),
    ("Ctrl+S", "Save a version"),
    ("Ctrl+1 … 9", "Go to a tab"),
    ("Alt+Up  /  Alt+Down", "Previous / next asset or shot"),
    ("Up  /  Down", "Move in the list"),
    ("Right  /  Left", "Unfold / fold the line"),
    ("Enter", "Open what is selected"),
    ("Backspace", "Up one level"),
    ("Menu key  or  Shift+F10", "The menu of the selected line"),
    ("Tab  /  Shift+Tab", "From one control to the next"),
    ("F5", "Refresh — read the project from disk again"),
    ("Ctrl+,", "Settings"),
    ("Esc", "Close a dialog or a panel, leave Settings"),
    ("F1", "This list"),
]

GAP = 3          # px between a control and its ring
_TEXT = (QLineEdit, QTextEdit, QPlainTextEdit)


class _Ring(QWidget):
    """The ring itself: a child of the window, over everything, never in the
    way of the mouse."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.radius = theme.RADIUS + GAP
        self.spread = 0.0             # extra px while it snaps in

    def set_spread(self, value: float) -> None:
        self.spread = value
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.FOCUS)
        color.setAlphaF(max(0.25, 1.0 - self.spread / 6.0))
        painter.setPen(QPen(color, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        inset = 1 + max(0.0, 4.0 - self.spread)       # starts wide, lands on the control
        rect = self.rect().adjusted(int(inset), int(inset), -int(inset), -int(inset))
        painter.drawRoundedRect(rect, self.radius, self.radius)
        painter.end()


class FocusRing(QObject):
    """Follows the keyboard focus of the whole application.

    It listens to the **windows**, not to every widget: a window receives
    the keys and the clicks first, and only those — a filter on the whole
    application would run this Python code for every paint and every timer
    of every widget."""

    def __init__(self, app):
        super().__init__(app)
        self.keyboard = False             # the last thing the user touched was the keyboard
        self._ring: _Ring | None = None
        self._target: QWidget | None = None
        self._watched: set[int] = set()
        self._timer = QTimer(self)
        self._timer.setInterval(60)       # the control may scroll or move: keep up
        self._timer.timeout.connect(self._follow)
        app.focusChanged.connect(self._moved)
        gui = QGuiApplication.instance()
        gui.focusWindowChanged.connect(self._watch)
        self._watch(gui.focusWindow())

    def _watch(self, window) -> None:
        """Listen to *window* (each one once: a dialog, the main window…)."""
        if window is None or id(window) in self._watched:
            return
        key = id(window)
        self._watched.add(key)
        window.installEventFilter(self)
        window.destroyed.connect(lambda *_: self._watched.discard(key))

    # -- what the user is using ------------------------------------------

    def eventFilter(self, obj, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self.keyboard = True
            elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                # Enter presses the button that has the keyboard (outside
                # dialogs: there, Enter is the dialog's to decide)
                button = QApplication.focusWidget()
                if isinstance(button, QPushButton) and button.isEnabled() \
                        and not isinstance(button.window(), QDialog):
                    button.click()
                    return True
        elif kind == QEvent.Type.MouseButtonPress:
            if self.keyboard:
                self.keyboard = False
                self.hide()
        return False

    # -- the ring ---------------------------------------------------------

    @staticmethod
    def wanted(widget) -> bool:
        """Does *widget* get a ring? Not a text field (its border says it),
        not a scrolling area, not a widget that opted out."""
        if widget is None or isinstance(widget, _TEXT):
            return False
        if isinstance(widget, QAbstractScrollArea):
            return False
        return widget.property("ring") != "off"

    def target(self) -> QWidget | None:
        return self._target if self._ring is not None and self._ring.isVisible() else None

    def hide(self) -> None:
        self._timer.stop()
        self._target = None
        if self._ring is not None:
            try:
                self._ring.hide()
            except RuntimeError:
                self._ring = None

    def _moved(self, old, new) -> None:
        if not self.keyboard or not self.wanted(new):
            self.hide()
            return
        self.show_on(new)

    def show_on(self, widget: QWidget) -> None:
        window = widget.window()
        ring = self._ring
        try:
            stale = ring is None or ring.parentWidget() is not window
        except RuntimeError:
            stale = True
        if stale:
            if ring is not None:
                try:
                    ring.hide()
                    ring.deleteLater()
                except RuntimeError:
                    pass
            ring = self._ring = _Ring(window)
        self._target = widget
        ring.radius = min(theme.RADIUS + GAP, widget.height() / 2 + GAP)
        self._fit()
        ring.show()
        ring.raise_()
        if motion.enabled():
            ring.set_spread(6.0)
            motion.animate(ring, 6.0, 0.0, motion.FAST, ring.set_spread)
        else:
            ring.set_spread(0.0)
        self._timer.start()

    def _fit(self) -> bool:
        widget, ring = self._target, self._ring
        try:
            if widget is None or ring is None or not widget.isVisible():
                return False
            top_left = widget.mapTo(widget.window(), widget.rect().topLeft())
            grow = GAP + 2
            ring.setGeometry(QRect(top_left, widget.size()).adjusted(-grow, -grow, grow, grow))
            return True
        except RuntimeError:              # rebuilt meanwhile
            return False

    def _follow(self) -> None:
        if not self._fit():
            self.hide()


def install(app=None) -> FocusRing | None:
    """Give the application its focus ring (once; safe to call again)."""
    app = app or QApplication.instance()
    if app is None:
        return None
    ring = getattr(app, "_escale_focus_ring", None)
    if ring is None:
        ring = FocusRing(app)
        app._escale_focus_ring = ring
    return ring


def typing(widget=None) -> bool:
    """Is the keyboard in a text field right now? (a one-key shortcut such
    as ``/`` must not fire while a name is being typed)"""
    widget = widget or QApplication.focusWidget()
    return isinstance(widget, _TEXT)


def shortcuts_dialog(parent):
    """The sheet behind F1: every shortcut, one line each."""
    from escale.gui.dialogs import Modal
    from escale.gui.widgets import btn

    dlg = Modal(parent, "Keyboard shortcuts", "Help")
    dlg.body.setSpacing(6)
    for keys, what in SHORTCUTS:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(12)
        key = QLabel(keys)
        key.setFixedWidth(190)
        key.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.INK};')
        lay.addWidget(key)
        text = QLabel(what)
        text.setStyleSheet(f"color: {theme.MUTE};")
        lay.addWidget(text, 1)
        dlg.body.addWidget(row)
    close = btn("Close", ghost=True)
    close.clicked.connect(dlg.accept)
    dlg.foot.addWidget(close)
    return dlg
