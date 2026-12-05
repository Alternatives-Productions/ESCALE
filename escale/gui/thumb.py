"""Generative "viewport capture" thumbnail (port of the handoff's Thumb).

Layered hue-tinted gradients + a faint 3D grid + a wireframe mass, so it
reads as a render thumbnail while staying honestly a placeholder. When the
entity has a real thumbnail image on disk (newest file in ``Playblasts/``),
that image is drawn instead, cover-fitted.
"""

from __future__ import annotations

import time
from pathlib import Path

from qtpy.QtCore import QPointF, QRectF, Qt
from qtpy.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from qtpy.QtWidgets import QSizePolicy, QWidget

from escale.gui import theme


_SCROLLBAR_SLACK = 24      # px: wider than any scroll bar, narrower than a real resize


def _qcolor(hex_color: str, alpha: float = 1.0) -> QColor:
    c = QColor(hex_color)
    c.setAlphaF(alpha)
    return c


def readable(image) -> bool:
    """Is *image* a picture Qt can show? (a path that exists is not enough:
    a broken or foreign file would draw the placeholder instead)"""
    from qtpy.QtGui import QImageReader
    try:
        return image is not None and Path(image).exists() and QImageReader(str(image)).canRead()
    except OSError:
        return False


class ThumbWidget(QWidget):
    """Aspect-ratio thumbnail; generative unless a real image is provided."""

    def __init__(self, hue: str, ratio: float = 16 / 10,
                 image: Path | None = None, big: bool = False, parent=None):
        super().__init__(parent)
        self._hue = hue
        self._ratio = ratio
        self._big = big
        self._radius = 0
        self._pixmap = None
        self._seen: list = []          # recent widths (see resizeEvent)
        if image is not None and Path(image).exists():
            pm = QPixmap(str(image))
            if not pm.isNull():
                self._pixmap = pm
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_radius(self, radius: int) -> None:
        self._radius = radius

    def set_image(self, image) -> bool:
        """Swap the placeholder for a real image (a preview that arrived
        later, from a background job). False if it could not be read."""
        if image is None or not Path(image).exists():
            return False
        pm = QPixmap(str(image))
        if pm.isNull():
            return False
        self._pixmap = pm
        self.update()
        return True

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return round(width / self._ratio)

    def resizeEvent(self, event) -> None:
        """Keep the picture's shape: the height follows the width.

        Inside a scrolling panel this can chase its own tail: taller →
        the panel needs a scroll bar → the bar takes width → shorter → the
        bar goes → wider → taller… At the window heights where the content
        just fits, that loop never ended and took the application down. So
        a width that flips straight back to the one before, within a
        moment, is the scroll bar talking, not the user: the height is left
        where it is and everything settles."""
        width = self.width()
        seen = self._seen                       # [(width, when), …] the last two widths
        if seen and seen[-1][0] == width:
            super().resizeEvent(event)          # only the height moved (our own doing)
            return
        now = time.monotonic()
        # … and only by a scroll bar's worth: a real change of width (a panel
        # taking its place while the page is built) must still be followed
        flipping = (len(seen) == 2 and seen[0][0] == width
                    and abs(seen[1][0] - width) <= _SCROLLBAR_SLACK
                    and now - seen[0][1] < 0.25)
        seen.append((width, now))
        del seen[:-2]
        if not flipping:
            height = self.heightForWidth(width)
            if height != self.height():
                self.setFixedHeight(height)
        super().resizeEvent(event)

    def paintEvent(self, event) -> None:
        w, h = self.width(), self.height()
        if w <= 2 or h <= 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, w, h)
        if self._radius:
            path = QPainterPath()
            path.addRoundedRect(rect, self._radius, self._radius)
            p.setClipPath(path)

        if self._pixmap is not None:
            scaled = self._pixmap.scaled(
                w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap((w - scaled.width()) // 2, (h - scaled.height()) // 2, scaled)
            p.end()
            return

        hue = self._hue
        # base vertical gradient
        base = QLinearGradient(0, 0, 0, h)
        base.setColorAt(0, QColor("#0a0c13"))
        base.setColorAt(1, QColor("#070810"))
        p.fillRect(rect, base)
        # corner glows
        glow1 = QRadialGradient(QPointF(w * 0.30, 0), w * 0.9)
        glow1.setColorAt(0, _qcolor(hue, 0.30))
        glow1.setColorAt(0.55, _qcolor(hue, 0.0))
        p.fillRect(rect, glow1)
        glow2 = QRadialGradient(QPointF(w * 0.85, h * 1.1), w * 0.7)
        glow2.setColorAt(0, _qcolor(hue, 0.18))
        glow2.setColorAt(0.6, _qcolor(hue, 0.0))
        p.fillRect(rect, glow2)
        # 3D grid
        step = 34 if self._big else 22
        p.setPen(QPen(QColor(255, 255, 255, 11), 1))
        for x in range(0, w, step):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, step):
            p.drawLine(0, y, w, y)
        # horizon
        p.setPen(QPen(_qcolor(hue, 0.5), 1))
        p.drawLine(0, round(h * 0.62), w, round(h * 0.62))
        # center glow
        center = QRadialGradient(QPointF(w * 0.5, h * 0.48), w * 0.35)
        center.setColorAt(0, _qcolor(hue, 0.28))
        center.setColorAt(0.7, _qcolor(hue, 0.0))
        p.fillRect(rect, center)
        # wireframe mass
        p.save()
        p.translate(w * 0.5, h * 0.51)
        p.rotate(-7)
        mass = QRectF(-w * 0.16, -h * 0.19, w * 0.32, h * 0.38)
        p.setPen(QPen(_qcolor(hue, 0.55), 1.5))
        p.setBrush(_qcolor(hue, 0.06))
        p.drawRoundedRect(mass, 7, 7)
        p.restore()
        # scanlines
        p.setPen(QPen(QColor(0, 0, 0, 28), 1))
        for y in range(0, h, 4):
            p.drawLine(0, y, w, y)
        # vignette
        vig = QRadialGradient(QPointF(w * 0.5, h * 0.5), max(w, h) * 0.72)
        vig.setColorAt(0.55, QColor(0, 0, 0, 0))
        vig.setColorAt(1, QColor(0, 0, 0, 130))
        p.fillRect(rect, vig)
        p.end()
