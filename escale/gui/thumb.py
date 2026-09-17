"""Generative placeholder thumbnail (category-tinted) drawn with QPainter.

Used as the no-thumbnail fallback in the detail preview + media cards.
"""

from __future__ import annotations

from qtpy.QtCore import QPointF, QRectF, Qt
from qtpy.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QRadialGradient
from qtpy.QtWidgets import QWidget

from escale.gui.theme import Palette


class Thumb(QWidget):
    def __init__(self, hue: str = Palette.RED, name: str = "", frame: str = "", parent=None):
        super().__init__(parent)
        self._hue = hue
        self._name = name
        self._frame = frame
        self.setMinimumHeight(120)

    def set_content(self, hue: str, name: str = "", frame: str = ""):
        self._hue, self._name, self._frame = hue, name, frame
        self.update()

    def paintEvent(self, _e):
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        hue = QColor(self._hue)

        # base
        p.fillRect(0, 0, w, h, QColor("#060710"))

        # two radial glows in the entity hue
        for (cx, cy, rad, a) in ((0.34, 0.40, 0.7, 70), (0.72, 0.66, 0.6, 46)):
            g = QRadialGradient(QPointF(w * cx, h * cy), max(w, h) * rad)
            c1 = QColor(hue); c1.setAlpha(a); g.setColorAt(0, c1)
            c0 = QColor(hue); c0.setAlpha(0); g.setColorAt(1, c0)
            p.fillRect(0, 0, w, h, g)

        # perspective grid (faint)
        p.setPen(QPen(QColor(255, 255, 255, 14), 1))
        horizon = int(h * 0.62)
        for i in range(1, 7):
            x = int(w * i / 7)
            p.drawLine(x, horizon, int(w / 2 + (x - w / 2) * 2.4), h)
        for j in range(1, 4):
            y = horizon + int((h - horizon) * (j / 3) ** 1.7)
            p.drawLine(0, y, w, y)

        # horizon line in hue
        hp = QColor(hue); hp.setAlpha(120)
        p.setPen(QPen(hp, 1))
        p.drawLine(0, horizon, w, horizon)

        # floating mass (rotated rounded rect outline)
        p.save()
        p.translate(w * 0.5, h * 0.48)
        p.rotate(-7)
        mp = QColor(hue); mp.setAlpha(150)
        p.setPen(QPen(mp, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        mw, mh = w * 0.30, h * 0.34
        p.drawRoundedRect(QRectF(-mw / 2, -mh / 2, mw, mh), 7, 7)
        p.restore()

        # scanlines
        p.setPen(QPen(QColor(0, 0, 0, 40), 1))
        for y in range(0, h, 4):
            p.drawLine(0, y, w, y)

        # vignette
        vg = QRadialGradient(QPointF(w / 2, h / 2), max(w, h) * 0.75)
        vg.setColorAt(0, QColor(0, 0, 0, 0))
        vg.setColorAt(1, QColor(0, 0, 0, 150))
        p.fillRect(0, 0, w, h, vg)

        # corner ticks (top)
        p.setPen(QPen(QColor(255, 255, 255, 56), 1))
        t = 7
        for (cx, cy, dx, dy) in ((7, 7, 1, 1), (w - 7, 7, -1, 1)):
            p.drawLine(cx, cy, cx + dx * t, cy)
            p.drawLine(cx, cy, cx, cy + dy * t)

        # caption bar
        if self._name:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(Palette.RED))
            p.drawEllipse(QRectF(8, h - 14, 6, 6))
            f = QFont(); f.setFamilies(["Geist Mono", "Consolas", "DejaVu Sans Mono"]); f.setPixelSize(9)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 210))
            p.drawText(QRectF(20, h - 18, w - 70, 14), Qt.AlignmentFlag.AlignVCenter, self._name)
            if self._frame:
                p.setPen(QColor(255, 255, 255, 130))
                p.drawText(QRectF(w - 60, h - 18, 52, 14),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self._frame)
        p.end()
