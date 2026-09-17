"""Shared Qt widget helpers: eyebrows, chips, dots, separators, elided label."""

from __future__ import annotations

from qtpy.QtCore import Qt
from qtpy.QtGui import QColor, QFont, QPainter
from qtpy.QtWidgets import QFrame, QLabel, QSizePolicy

from escale.gui.format_utils import blend, human_size, relative_time, tint  # noqa: F401
from escale.gui.theme import Palette


def eyebrow_font() -> QFont:
    f = QFont()
    f.setFamilies(["Geist Mono", "JetBrains Mono", "Consolas", "DejaVu Sans Mono"])
    f.setPixelSize(10)
    f.setWeight(QFont.Weight.DemiBold)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.6)
    return f


def eyebrow(text: str, parent=None) -> QLabel:
    lbl = QLabel(text.upper(), parent)
    lbl.setFont(eyebrow_font())
    lbl.setStyleSheet(f"color: {Palette.FAINT}; background: transparent;")
    return lbl


def chip(text: str, color: str, large: bool = False) -> QLabel:
    lbl = QLabel(text)
    pad = "4px 10px" if large else "2px 7px"
    size = 11 if large else 10
    lbl.setStyleSheet(
        f"font-family: {Palette.MONO}; font-size: {size}px; color: {color};"
        f" background: {tint(color, 12, Palette.PANEL2)};"
        f" border: 1px solid {tint(color, 38, Palette.PANEL2)};"
        f" border-radius: 6px; padding: {pad};"
    )
    return lbl


def status_dot(color: str, size: int = 8) -> QLabel:
    d = QLabel()
    d.setFixedSize(size, size)
    d.setStyleSheet(f"background: {color}; border-radius: {size // 2}px;")
    return d


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {Palette.HAIR}; border: 0;")
    return f


def vsep(height: int = 22) -> QFrame:
    f = QFrame()
    f.setFixedSize(1, height)
    f.setStyleSheet(f"background: {Palette.HAIR}; border: 0;")
    return f


class ElidedLabel(QLabel):
    """A single-line label that elides (…) to its width and never forces overflow."""

    def __init__(self, text="", color=Palette.MUTE, mono=True, size=12, bold=False, parent=None):
        super().__init__(parent)
        self._full = text or ""
        self._color = color
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        f = QFont()
        if mono:
            f.setFamilies(["Geist Mono", "JetBrains Mono", "Consolas", "DejaVu Sans Mono"])
        f.setPixelSize(size)
        if bold:
            f.setWeight(QFont.Weight.DemiBold)
        self.setFont(f)

    def setText(self, text):  # noqa: N802 (Qt override)
        self._full = text or ""
        self.update()

    def set_color(self, color):
        self._color = color
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        el = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, self.width())
        p.setPen(QColor(self._color))
        p.setFont(self.font())
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), el)
        p.end()
