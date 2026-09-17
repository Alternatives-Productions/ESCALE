"""Protocol-styled widget factories."""
from __future__ import annotations
from ._qt import QtWidgets, QtCore, QtGui, QtSvg
from .tokens import COLORS, FONTS, SIZES


def eyebrow(text: str):
    lbl = QtWidgets.QLabel(text.upper())
    lbl.setStyleSheet(
        f"font-family:'{FONTS['display']}','{FONTS['fallback']}'; color:{COLORS['mute']}; "
        f"font-size:{SIZES['eyebrow']}px; letter-spacing:{SIZES['eyebrow_spacing']}px;"
    )
    return lbl


def hr():
    line = QtWidgets.QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background:{COLORS['hair']};")
    return line


def logo_label(path: str, height: int = 38):
    lbl = QtWidgets.QLabel()
    renderer = QtSvg.QSvgRenderer(path)
    size = renderer.defaultSize()
    w = int(size.width() / size.height() * height) if size.height() else height
    pm = QtGui.QPixmap(w, height)
    pm.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pm)
    renderer.render(painter)
    painter.end()
    lbl.setPixmap(pm)
    return lbl


def primary_button(text: str):
    b = QtWidgets.QPushButton(text)
    b.setObjectName("go")
    return b


def secondary_button(text: str):
    b = QtWidgets.QPushButton(text)
    b.setObjectName("browse")
    return b
