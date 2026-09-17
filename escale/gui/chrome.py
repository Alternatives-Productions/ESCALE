"""App chrome: Toolbar (brand, project pill, page tabs, search, actions) + StatusBar."""

from __future__ import annotations

import os

from qtpy.QtCore import Qt, Signal
from qtpy.QtGui import QPixmap
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from escale.gui import lucide
from escale.gui.theme import Palette
from escale.gui.ui_helpers import vsep

_LOGO = os.path.join(os.path.dirname(__file__), "assets", "logo.png")


class _Clickable(QFrame):
    clicked = Signal()

    def mousePressEvent(self, e):
        self.clicked.emit()
        super().mousePressEvent(e)


class Avatar(QLabel):
    def __init__(self, name: str, size: int = 26):
        super().__init__()
        initials = "".join(s[0] for s in name.replace(".", " ").replace("_", " ").split()[:2]).upper()
        self.setText(initials or "?")
        self.setFixedSize = self.setFixedSize  # noqa
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            f"background: {Palette.ELEV}; border: 1px solid {Palette.HAIR2}; border-radius: {size//2}px;"
            f"font-family: {Palette.MONO}; font-weight: 600; font-size: {int(size*0.38)}px; color: {Palette.INK};"
        )


class PageTab(QPushButton):
    def __init__(self, label: str, page_id: str):
        super().__init__(label)
        self.page_id = page_id
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 0; border-bottom: 2px solid transparent;"
            f" color: {Palette.MUTE}; font-family: {Palette.MONO}; font-size: 12px; font-weight: 600;"
            f" padding: 7px 11px 6px; }}"
            f"QPushButton:hover {{ color: {Palette.INK}; }}"
            f"QPushButton:checked {{ color: {Palette.INK}; border-bottom: 2px solid {Palette.RED}; }}"
        )


def _icon_button(name: str, tip: str) -> QToolButton:
    b = QToolButton()
    b.setIcon(lucide.icon(name, Palette.MUTE, 17))
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFixedSize(34, 34)
    b.setStyleSheet(
        f"QToolButton {{ background: {Palette.PANEL2}; border: 1px solid {Palette.HAIR}; border-radius: 9px; }}"
        f"QToolButton:hover {{ background: {Palette.ELEV}; border-color: {Palette.HAIR2}; }}"
    )
    return b


def _accent_button(name: str, label: str) -> QPushButton:
    b = QPushButton(label)
    b.setIcon(lucide.icon(name, "#FFFFFF", 15))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFixedHeight(34)
    b.setStyleSheet(
        f"QPushButton {{ background: {Palette.RED}; border: 1px solid {Palette.RED}; border-radius: 9px;"
        f" color: white; font-weight: 600; font-size: 12.5px; padding: 0 13px; }}"
        f"QPushButton:hover {{ background: {Palette.RED_HI}; border-color: {Palette.RED_HI}; }}"
    )
    return b


class Toolbar(QWidget):
    pageChanged = Signal(str)
    newAsset = Signal()
    newShot = Signal()
    openProject = Signal()
    refresh = Signal()
    searchChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(56)
        self.setStyleSheet(f"background: {Palette.PANEL}; border-bottom: 1px solid {Palette.HAIR};")
        self._tabs: dict[str, PageTab] = {}

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(12)

        # window dots
        dots = QHBoxLayout()
        dots.setSpacing(7)
        for i in range(3):
            d = QLabel()
            d.setFixedSize(11, 11)
            col = "#46332F" if i == 0 else "#222632"
            d.setStyleSheet(f"background: {col}; border-radius: 5px;")
            dots.addWidget(d)
        dwrap = QWidget()
        dwrap.setLayout(dots)
        lay.addWidget(dwrap)

        # brand
        logo = QLabel()
        if os.path.exists(_LOGO):
            pm = QPixmap(_LOGO)
            if not pm.isNull():
                logo.setPixmap(pm.scaledToHeight(30, Qt.TransformationMode.SmoothTransformation))
        brand = QLabel("OPENPIPELINE")
        brand.setStyleSheet(
            f"font-family: {Palette.DISPLAY}; font-weight: 700; font-size: 13.5px;"
            f" color: {Palette.INK}; letter-spacing: 1px;"
        )
        lay.addWidget(logo)
        lay.addWidget(brand)
        lay.addWidget(vsep(22))

        # project pill
        self._pill = _Clickable()
        self._pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pill.setStyleSheet(
            f"_Clickable {{ background: {Palette.PANEL2}; border: 1px solid {Palette.HAIR}; border-radius: 9px; }}"
            f"_Clickable:hover {{ background: {Palette.ELEV}; border-color: {Palette.HAIR2}; }}"
        )
        pl = QHBoxLayout(self._pill)
        pl.setContentsMargins(7, 5, 9, 5)
        pl.setSpacing(8)
        self._abbr = QLabel("—")
        self._abbr.setStyleSheet(
            f"font-family: {Palette.MONO}; font-size: 10px; font-weight: 600; color: {Palette.RED_HI};"
            f" background: {Palette.RED_DIM}; border: 1px solid rgba(224,37,44,0.3); border-radius: 5px; padding: 2px 6px;"
        )
        self._pname = QLabel("No project")
        self._pname.setStyleSheet(f"font-weight: 600; font-size: 13px; color: {Palette.INK};")
        chev = QLabel()
        chev.setPixmap(lucide.pixmap("chevron", Palette.FAINT, 13))
        pl.addWidget(self._abbr)
        pl.addWidget(self._pname)
        pl.addWidget(chev)
        self._pill.clicked.connect(self.openProject.emit)
        lay.addWidget(self._pill)
        lay.addWidget(vsep(22))

        # page tabs
        tabrow = QHBoxLayout()
        tabrow.setSpacing(2)
        for pid, label in (("production", "Production"), ("media", "Media"), ("export", "Export")):
            t = PageTab(label, pid)
            t.clicked.connect(lambda _c=False, p=pid: self._on_tab(p))
            self._tabs[pid] = t
            tabrow.addWidget(t)
        twrap = QWidget()
        twrap.setLayout(tabrow)
        lay.addWidget(twrap)
        self._tabs["production"].setChecked(True)

        lay.addStretch(1)

        # search
        search = QFrame()
        search.setFixedHeight(36)
        search.setMaximumWidth(440)
        search.setMinimumWidth(240)
        search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        search.setStyleSheet(
            f"QFrame {{ background: {Palette.PANEL2}; border: 1px solid {Palette.HAIR}; border-radius: 10px; }}"
        )
        sl = QHBoxLayout(search)
        sl.setContentsMargins(11, 0, 11, 0)
        sl.setSpacing(9)
        sicon = QLabel()
        sicon.setPixmap(lucide.pixmap("search", Palette.FAINT, 15))
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search assets, shots, versions…")
        self._search.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: 0; color: {Palette.INK}; font-size: 13px; padding: 0; }}"
        )
        self._search.textChanged.connect(self.searchChanged.emit)
        kbd = QLabel("⌘K")
        kbd.setStyleSheet(
            f"font-family: {Palette.MONO}; font-size: 10px; color: {Palette.FAINT};"
            f" border: 1px solid {Palette.HAIR2}; border-radius: 5px; padding: 1px 5px;"
        )
        sl.addWidget(sicon)
        sl.addWidget(self._search, 1)
        sl.addWidget(kbd)
        lay.addWidget(search, 1)
        lay.addStretch(1)

        # right actions
        shot_btn = _accent_button("shot", "Shot")
        shot_btn.clicked.connect(self.newShot.emit)
        asset_btn = _accent_button("plus", "Asset")
        asset_btn.clicked.connect(self.newAsset.emit)
        lay.addWidget(shot_btn)
        lay.addWidget(asset_btn)
        lay.addWidget(vsep(22))
        rfb = _icon_button("refresh", "Refresh")
        rfb.clicked.connect(self.refresh.emit)
        opb = _icon_button("open", "Open project")
        opb.clicked.connect(self.openProject.emit)
        lay.addWidget(rfb)
        lay.addWidget(opb)
        lay.addWidget(Avatar("a.rourke"))

    def _on_tab(self, pid: str) -> None:
        self.set_active_page(pid)
        self.pageChanged.emit(pid)

    def set_active_page(self, pid: str) -> None:
        for k, t in self._tabs.items():
            t.setChecked(k == pid)

    def set_project(self, project) -> None:
        if project is None:
            self._abbr.setText("—")
            self._pname.setText("No project")
        else:
            self._abbr.setText(project.abbreviation)
            self._pname.setText(project.name)


class StatusBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setStyleSheet(f"background: {Palette.PANEL}; border-top: 1px solid {Palette.HAIR};")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(10)

        dot = QLabel()
        dot.setFixedSize(6, 6)
        dot.setStyleSheet(f"background: {Palette.OK}; border-radius: 3px;")
        synced = QLabel("synced")
        synced.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.OK};")
        lay.addWidget(dot)
        lay.addWidget(synced)
        lay.addWidget(vsep(12))
        self._path = QLabel("—")
        self._path.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.FAINT};")
        lay.addWidget(self._path)
        lay.addStretch(1)

        self._right = QLabel("")
        self._right.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.MUTE};")
        lay.addWidget(self._right)

    def set_project(self, project, n_assets=0, n_shots=0, user="artist") -> None:
        if project is None:
            self._path.setText("No project loaded")
            self._right.setText(f"user: {user}")
            return
        cfg = project.config
        fps = cfg.get("fps", 24)
        res = cfg.get("resolution", "3840 × 2160")
        cs = cfg.get("colorspace", "ACEScg")
        self._path.setText(str(project.root))
        self._right.setText(
            f"{n_assets} assets   ·   {n_shots} shots   ·   {fps} fps · {res}   ·   {cs}   ·   user: {user}"
        )
