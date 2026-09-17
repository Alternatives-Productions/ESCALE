"""Apply the Protocol theme to an app or widget."""
from __future__ import annotations
from .tokens import qss
from .fonts import register_fonts


def apply(target) -> None:
    """Register bundled fonts and set the Protocol stylesheet on *target*
    (a QApplication for global styling, or any QWidget)."""
    register_fonts()
    target.setStyleSheet(qss())
