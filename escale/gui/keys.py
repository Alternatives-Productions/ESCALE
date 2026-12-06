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

**The hotkeys** live in `MainWindow` (`_bind_keys`) and in the pages
(`widgets.ListKeys`); `HOTKEYS` below is the written list of every one of
them, by where it works — shown in *Settings → User → Hotkeys* and by F1.
Keep it in step with the code: it is not generated from the bindings. A
plugin adds its own with a ``HOTKEYS`` list in its ``plugin.py``.
"""

from __future__ import annotations

from qtpy.QtCore import QEvent, QObject, QRect, Qt, QTimer
from qtpy.QtGui import QColor, QGuiApplication, QPainter, QPen
from qtpy.QtWidgets import (QAbstractScrollArea, QApplication, QDialog, QHBoxLayout, QLabel,
                            QLineEdit, QPlainTextEdit, QPushButton, QTextEdit, QWidget)

from escale.gui import motion, theme

# Every hotkey of ESCALE, by where it works: (where, [(keys, what)]). *keys*
# in round brackets are ways to do the same thing ("/" or "Ctrl+K"); in
# square brackets they are keys that each do their part (Up, Down).
HOTKEYS = [
    ("Everywhere", [
        (("/", "Ctrl+K"), "Search the page"),
        (("Ctrl+1 … 9",), "Go to a tab (Production, Export, Media, then the plugins' tabs)"),
        (["Alt+Down", "Alt+Up"], "Next / previous asset or shot"),
        (("F5",), "Refresh — read the project from disk again"),
        (("Ctrl+,",), "Settings"),
        (("Esc",), "Leave the search field · leave Settings or Plugins · up one level"),
        (("F1",), "The list of hotkeys"),
        (["Tab", "Shift+Tab"], "From one control to the next (a ring shows where)"),
        (("Enter", "Space"), "Press the button that has the ring"),
    ]),
    ("Production", [
        (("Ctrl+S",), "Save a version of the task in hand"),
        (("Backspace",), "Up one level (files → tasks → departments)"),
    ]),
    ("In a list — departments, tasks, files, products, media", [
        (["Up", "Down"], "Move the selection"),
        (("Right",), "Unfold the line (on the newest version: its older versions)"),
        (("Left",), "Fold it — or, with nothing to fold, go to the line it belongs to"),
        (("Enter",), "Open: go into the folder, open the file, play the media"),
        (("Menu key", "Shift+F10"), "The menu of the selected line (its \u201c…\u201d)"),
        (["Page Up", "Page Down"], "Scroll a page (Production)"),
    ]),
    ("In a grid of cards — files as cards, Library, Plugins", [
        (["Up", "Down", "Left", "Right"], "Move from card to card"),
        (("Enter",), "Open the card"),
    ]),
    ("In the left panel", [
        (["Up", "Down"], "Move along the tree"),
        (["Right", "Left"], "Unfold / fold a folder or a sequence"),
        (("Enter", "Space"), "Pick the asset or shot — or fold the folder"),
        (("Menu key",), "The menu of a folder"),
    ]),
    ("In a dialog", [
        (("Enter",), "Approve — press the red button, when it can be pressed"),
        (("Esc",), "Cancel"),
    ]),
]


def hotkeys(window=None) -> list:
    """Every hotkey, by where it works: ESCALE's own (`HOTKEYS`), then one
    block per plugin that is on and lists its own (``HOTKEYS = [(keys, what),
    …]`` in its ``plugin.py``; *keys* a text or a tuple of texts)."""
    out = [(where, list(rows)) for where, rows in HOTKEYS]
    if window is None:
        return out
    names = {info.id: info.name for info in getattr(window, "plugins", [])}
    for plugin_id, module in getattr(window, "plugin_modules", {}).items():
        rows = []
        try:
            for entry in getattr(module, "HOTKEYS", None) or []:
                key, what = entry
                rows.append(((key,) if isinstance(key, str) else key, str(what)))
        except (TypeError, ValueError):      # a plugin's list written wrong: skip it
            continue
        if rows:
            out.append((names.get(plugin_id, plugin_id), rows))
    return out


# the same list, flat (older name; one text per line)
SHORTCUTS = [(("  /  " if isinstance(k, list) else "  or  ").join(k), what)
             for _where, rows in HOTKEYS for k, what in rows]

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

def key_chips(alternatives) -> QWidget:
    """The keys of one hotkey as small key caps: ``/`` or ``Ctrl+K`` for two
    ways to do one thing (a tuple), ``Up`` ``Down`` side by side for keys
    that each do their part (a list)."""
    from escale.gui.widgets import Tag

    host = QWidget()
    lay = QHBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    for i, text in enumerate(alternatives):
        if i and not isinstance(alternatives, list):
            sep = QLabel("or")
            sep.setStyleSheet(f"color: {theme.FAINT}; font-size: {theme.FS_SM}px;")
            lay.addWidget(sep)
        lay.addWidget(Tag(str(text), theme.INK, mono=True))
    lay.addStretch(1)
    return host


def hotkey_rows(layout, window=None, key_width: int = 250) -> None:
    """Fill *layout* with the whole list (`hotkeys`): a small title per
    place, then one line per hotkey — its keys, what it does."""
    for where, rows in hotkeys(window):
        title = QLabel(where.upper())
        title.setProperty("cls", "sec-title")
        title.setContentsMargins(0, 10, 0, 2)
        layout.addWidget(title)
        for alternatives, what in rows:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 3, 0, 3)
            lay.setSpacing(14)
            chips = key_chips(alternatives)
            chips.setFixedWidth(key_width)
            lay.addWidget(chips)
            text = QLabel(what)
            text.setWordWrap(True)
            text.setStyleSheet(f"color: {theme.MUTE};")
            lay.addWidget(text, 1)
            layout.addWidget(row)


def shortcuts_dialog(parent):
    """The sheet behind F1: every hotkey, by where it works."""
    from escale.gui.dialogs import Modal
    from escale.gui.widgets import btn

    dlg = Modal(parent, "Hotkeys", "Help", wide=True)
    dlg.setFixedWidth(640)
    dlg.body.setSpacing(2)
    hotkey_rows(dlg.body, parent if hasattr(parent, "plugin_modules") else None)
    close = btn("Close", ghost=True)
    close.clicked.connect(dlg.accept)
    dlg.foot.addWidget(close)
    return dlg
