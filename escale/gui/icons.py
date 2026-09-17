"""Lightweight vector icons drawn with QPainter — no external icon files needed."""

from __future__ import annotations

from qtpy.QtCore import QRectF, Qt
from qtpy.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from escale.gui.theme import Palette


def _canvas(size: int = 32) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    pt = QPainter(pm)
    pt.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    return pm, pt


def _pen(pt: QPainter, color: str, width: float = 2.2) -> None:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pt.setPen(pen)
    pt.setBrush(Qt.BrushStyle.NoBrush)


def icon(kind: str, color: str = Palette.TEXT, size: int = 32) -> QIcon:
    pm, pt = _canvas(size)
    s = size
    _pen(pt, color)

    if kind == "plus":
        pt.drawLine(int(s * 0.5), int(s * 0.25), int(s * 0.5), int(s * 0.75))
        pt.drawLine(int(s * 0.25), int(s * 0.5), int(s * 0.75), int(s * 0.5))
    elif kind == "folder":
        path = QPainterPath()
        path.moveTo(s * 0.16, s * 0.30)
        path.lineTo(s * 0.42, s * 0.30)
        path.lineTo(s * 0.50, s * 0.40)
        path.lineTo(s * 0.84, s * 0.40)
        path.lineTo(s * 0.84, s * 0.74)
        path.lineTo(s * 0.16, s * 0.74)
        path.closeSubpath()
        pt.drawPath(path)
    elif kind == "refresh":
        rect = QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52)
        pt.drawArc(rect, 40 * 16, 280 * 16)
        # arrow head
        pt.drawLine(int(s * 0.74), int(s * 0.24), int(s * 0.74), int(s * 0.40))
        pt.drawLine(int(s * 0.74), int(s * 0.40), int(s * 0.60), int(s * 0.38))
    elif kind == "asset":  # cube
        path = QPainterPath()
        path.moveTo(s * 0.5, s * 0.18)
        path.lineTo(s * 0.82, s * 0.34)
        path.lineTo(s * 0.82, s * 0.66)
        path.lineTo(s * 0.5, s * 0.82)
        path.lineTo(s * 0.18, s * 0.66)
        path.lineTo(s * 0.18, s * 0.34)
        path.closeSubpath()
        pt.drawPath(path)
        pt.drawLine(int(s * 0.18), int(s * 0.34), int(s * 0.5), int(s * 0.5))
        pt.drawLine(int(s * 0.82), int(s * 0.34), int(s * 0.5), int(s * 0.5))
        pt.drawLine(int(s * 0.5), int(s * 0.5), int(s * 0.5), int(s * 0.82))
    elif kind == "shot":  # film clapper / frames
        pt.drawRect(QRectF(s * 0.18, s * 0.30, s * 0.64, s * 0.42))
        pt.drawLine(int(s * 0.38), int(s * 0.30), int(s * 0.38), int(s * 0.72))
        pt.drawLine(int(s * 0.62), int(s * 0.30), int(s * 0.62), int(s * 0.72))
        pt.drawLine(int(s * 0.18), int(s * 0.51), int(s * 0.82), int(s * 0.51))
    elif kind == "open":  # external / play
        path = QPainterPath()
        path.moveTo(s * 0.36, s * 0.26)
        path.lineTo(s * 0.74, s * 0.5)
        path.lineTo(s * 0.36, s * 0.74)
        path.closeSubpath()
        pt.setBrush(QColor(color))
        pt.drawPath(path)
    elif kind == "save":
        pt.drawRect(QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52))
        pt.drawRect(QRectF(s * 0.36, s * 0.24, s * 0.28, s * 0.16))
        pt.drawRect(QRectF(s * 0.34, s * 0.52, s * 0.32, s * 0.22))
    elif kind == "settings":
        pt.drawEllipse(QRectF(s * 0.38, s * 0.38, s * 0.24, s * 0.24))
        for ang in range(0, 360, 60):
            import math
            a = math.radians(ang)
            x0 = s * 0.5 + math.cos(a) * s * 0.18
            y0 = s * 0.5 + math.sin(a) * s * 0.18
            x1 = s * 0.5 + math.cos(a) * s * 0.30
            y1 = s * 0.5 + math.sin(a) * s * 0.30
            pt.drawLine(int(x0), int(y0), int(x1), int(y1))

    pt.end()
    return QIcon(pm)


def category_glyph(letter: str, color: str, size: int = 88) -> QPixmap:
    """A rounded square 'placeholder thumbnail' with a category letter."""
    pm, pt = _canvas(size)
    rect = QRectF(2, 2, size - 4, size - 4)
    c = QColor(color)
    fill = QColor(color)
    fill.setAlpha(40)
    pt.setBrush(fill)
    pen = QPen(c)
    pen.setWidthF(1.5)
    pt.setPen(pen)
    pt.drawRoundedRect(rect, 12, 12)
    f = pt.font()
    f.setPixelSize(int(size * 0.42))
    f.setBold(True)
    pt.setFont(f)
    pt.setPen(QPen(c))
    pt.drawText(rect, Qt.AlignmentFlag.AlignCenter, letter.upper())
    pt.end()
    return pm
