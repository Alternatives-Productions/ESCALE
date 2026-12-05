"""Motion — how ESCALE moves, in one place.

The rule: **lines move, text does not.** Nothing that is read is ever
slid, scaled or blurred; what moves is a thin accent line or a wash of
colour behind the text. Four gestures, each with one meaning:

- **fade**   the content changed (another page, another folder level): what
             was there fades out over what is there now. Short.
- **trace**  this is selected: the accent line of a row or a tab draws itself.
- **pulse**  this is new: the row that was just made glows red, then cools.
- **sweep**  the project was read from disk again: one red line scans the page.

Everything is skipped when motion is off (Settings → User → Preferences →
Animations, or ``ESCALE_MOTION=0``). It is off by default in the code: only
the application switches it on, so tests and the screenshot tool stay still.

Durations and the curve are the constants below: tune them here.
"""

from __future__ import annotations

import os
import time

from qtpy.QtCore import QEasingCurve, QPoint, QRect, Qt, QVariantAnimation
from qtpy.QtGui import QColor, QLinearGradient, QPainter
from qtpy.QtWidgets import QGraphicsOpacityEffect, QWidget

from escale.gui import theme

FAST = 90        # ms — a selection line, a focus ring, a switch
BASE = 140       # ms — a fade between two contents, a toast coming in
SLOW = 360       # ms — the sweep of a refresh
DECAY = 720      # ms — how long a "new" row takes to cool down
CURVE = QEasingCurve.Type.OutCubic

_enabled = False
_armed: tuple[str, float] | None = None       # (gesture, when) for the next selected row


def set_enabled(on: bool) -> None:
    """Switch every animation on or off (the user's preference)."""
    global _enabled
    _enabled = bool(on)


def enabled() -> bool:
    return _enabled and os.environ.get("ESCALE_MOTION", "1") not in ("0", "off", "false")


def animate(owner, start: float, end: float, ms: int, step, done=None,
            curve=CURVE) -> QVariantAnimation:
    """Run ``step(value)`` from *start* to *end* over *ms*; the animation is
    a child of *owner*, so it dies with it (pages are rebuilt all the time).
    A step that meets a deleted widget ends the animation quietly."""
    anim = QVariantAnimation(owner)
    anim.setStartValue(float(start))
    anim.setEndValue(float(end))
    anim.setDuration(int(ms))
    anim.setEasingCurve(QEasingCurve(curve))

    def safe(value):
        try:
            step(float(value))
        except RuntimeError:            # the widget was rebuilt meanwhile
            anim.stop()

    def end_():
        if done is not None:
            try:
                done()
            except RuntimeError:
                pass

    anim.valueChanged.connect(safe)
    anim.finished.connect(end_)
    anim.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


class _Overlay(QWidget):
    """A see-through layer over a widget: it never takes the mouse and never
    touches what is underneath."""

    def __init__(self, target: QWidget):
        super().__init__(target)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setGeometry(target.rect())
        self.value = 0.0

    def set_value(self, value: float) -> None:
        self.value = value
        self.update()

    def finish(self) -> None:
        self.hide()
        self.setParent(None)
        self.deleteLater()


class _Ghost(_Overlay):
    """What the widget showed a moment ago, fading out."""

    def __init__(self, target: QWidget):
        super().__init__(target)
        self._pixmap = target.grab()
        self.value = 1.0

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setOpacity(max(0.0, min(1.0, self.value)))
        painter.drawPixmap(0, 0, self._pixmap)
        painter.end()


class _Sweep(_Overlay):
    """One accent line going down the widget, a faint wake behind it."""

    WAKE = 56

    def paintEvent(self, event) -> None:
        w, h = self.width(), self.height()
        y = int(self.value * (h + self.WAKE)) - 1
        painter = QPainter(self)
        fade = 1.0 - max(0.0, (self.value - 0.75) / 0.25)        # leaves quietly
        wake = QLinearGradient(0, y - self.WAKE, 0, y)
        tint = QColor(theme.ACCENT)
        tint.setAlphaF(0.0)
        wake.setColorAt(0.0, tint)
        tint.setAlphaF(0.10 * fade)
        wake.setColorAt(1.0, tint)
        painter.fillRect(QRect(0, y - self.WAKE, w, self.WAKE), wake)
        line = QColor(theme.ACCENT)
        line.setAlphaF(0.85 * fade)
        painter.fillRect(QRect(0, y, w, 1), line)
        painter.end()


class _Wash(_Overlay):
    """A wash of the accent behind a row's text, cooling down."""

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        tint = QColor(theme.ACCENT)
        tint.setAlphaF(max(0.0, min(1.0, self.value)))
        painter.fillRect(self.rect(), tint)
        painter.end()


def crossfade(target: QWidget | None, ms: int = BASE) -> None:
    """Call this **before** changing what *target* shows: the old picture
    stays on top and fades away over the new content. Nothing to wait for —
    the new content is live at once, under the ghost."""
    if not enabled() or target is None:
        return
    try:
        if not target.isVisible() or target.width() < 2 or target.height() < 2:
            return
        for old in target.findChildren(_Ghost, options=Qt.FindChildOption.FindDirectChildrenOnly):
            old.finish()                          # one ghost at a time
        ghost = _Ghost(target)
    except RuntimeError:
        return
    ghost.show()
    ghost.raise_()
    animate(ghost, 1.0, 0.0, ms, ghost.set_value, ghost.finish,
            curve=QEasingCurve.Type.OutQuad)


def sweep(target: QWidget | None, ms: int = SLOW) -> None:
    """The red scan line of a refresh, once, top to bottom."""
    if not enabled() or target is None:
        return
    try:
        if not target.isVisible():
            return
        line = _Sweep(target)
    except RuntimeError:
        return
    line.show()
    line.raise_()
    animate(line, 0.0, 1.0, ms, line.set_value, line.finish,
            curve=QEasingCurve.Type.InOutSine)


def pulse(row: QWidget | None, ms: int = DECAY) -> None:
    """*row* is new: a red wash behind its text, gone in under a second."""
    if not enabled() or row is None:
        return
    try:
        wash = _Wash(row)
    except RuntimeError:
        return
    wash.show()
    wash.lower()                                  # behind the row's labels
    animate(wash, 0.26, 0.0, ms, wash.set_value, wash.finish,
            curve=QEasingCurve.Type.OutQuad)


def fade_in(widget: QWidget, ms: int = BASE, rise: int = 0) -> None:
    """A small floating thing (a toast) arrives: it fades in, coming up
    *rise* pixels. Only for small widgets — a page is never faded this way."""
    if not enabled():
        return
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    home = QPoint(widget.pos())

    def step(value: float) -> None:
        effect.setOpacity(value)
        if rise:
            widget.move(home.x(), home.y() + round((1.0 - value) * rise))

    def done() -> None:
        widget.setGraphicsEffect(None)            # back to plain painting
        widget.move(home)

    animate(widget, 0.0, 1.0, ms, step, done)


# -- the next selected row -------------------------------------------------

def arm(gesture: str = "trace") -> None:
    """The user just selected something (``trace``) or something was just
    made (``pulse``): the next row drawn as selected plays that gesture.
    Rows are rebuilt on every change, so the page cannot keep the widget —
    it leaves a word here and the new row picks it up."""
    global _armed
    if enabled():
        _armed = (gesture, time.monotonic())


def take() -> str:
    """The gesture left by `arm`, once — and only if it is fresh."""
    global _armed
    armed, _armed = _armed, None
    if armed is None or time.monotonic() - armed[1] > 0.5:
        return ""
    return armed[0]
