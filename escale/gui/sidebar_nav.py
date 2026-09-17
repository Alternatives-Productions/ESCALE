"""Left sidebar: segmented Assets/Shots tabs + expandable category/sequence trees."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.gui import lucide
from escale.gui.theme import Palette, category_color
from escale.gui.ui_helpers import eyebrow


class _Row(QFrame):
    clicked = Signal()
    toggled = Signal()

    def __init__(self, label, *, depth=0, hue=None, count=None,
                 expandable=False, expanded=False, mono=False):
        super().__init__()
        self._active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8 + depth * 14, 5, 8, 5)
        lay.setSpacing(8)

        if expandable:
            self._chev = QLabel()
            self._chev.setPixmap(lucide.pixmap("chevron", Palette.FAINT, 12))
            self._chev.setFixedWidth(14)
            self._chev.setCursor(Qt.CursorShape.PointingHandCursor)
            lay.addWidget(self._chev)
        else:
            sp = QLabel()
            sp.setFixedWidth = sp.setFixedWidth
            sp.setFixedWidth(14)
            lay.addWidget(sp)

        if hue:
            dot = QLabel()
            dot.setFixedSize(7, 7)
            dot.setStyleSheet(f"background: {hue}; border-radius: 2px;")
            lay.addWidget(dot)

        self._label = QLabel(label)
        fam = Palette.MONO if mono else Palette.BODY
        sz = "11.5px" if mono else "12.5px"
        self._label.setStyleSheet(f"font-family: {fam}; font-size: {sz}; background: transparent; color: {Palette.MUTE};")
        lay.addWidget(self._label, 1)

        if count is not None:
            c = QLabel(str(count))
            c.setStyleSheet(
                f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.FAINT};"
                f" background: rgba(255,255,255,0.04); border-radius: 5px; padding: 1px 6px;"
            )
            lay.addWidget(c)
        self._apply()

    def set_active(self, on):
        self._active = on
        self._apply()

    def _apply(self):
        if self._active:
            self.setStyleSheet(
                f"_Row {{ background: {Palette.RED_DIM}; border-radius: 7px; border-left: 2px solid {Palette.RED}; }}"
            )
            self._label.setStyleSheet(self._label.styleSheet().replace(Palette.MUTE, Palette.INK))
        else:
            self.setStyleSheet(
                "_Row { background: transparent; border-radius: 7px; border-left: 2px solid transparent; }"
                "_Row:hover { background: rgba(255,255,255,0.035); }"
            )

    def mousePressEvent(self, e):
        # clicking the chevron area toggles; elsewhere selects
        if getattr(self, "_chev", None) and e.position().x() < 26:
            self.toggled.emit()
        else:
            self.clicked.emit()
        super().mousePressEvent(e)


class Sidebar(QWidget):
    entitySelected = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(236)
        self.setStyleSheet(f"#Sidebar {{ background: {Palette.PANEL}; border-right: 1px solid {Palette.HAIR}; }}")
        self._project = None
        self._tab = "assets"
        self._cats = {}
        self._seqs = {}
        self._selected = None
        self._rows = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        navwrap = QWidget()
        nav = QHBoxLayout(navwrap)
        nav.setContentsMargins(11, 11, 11, 9)
        nav.setSpacing(5)
        self._tab_assets = self._nav_tab("asset", "Assets")
        self._tab_shots = self._nav_tab("shot", "Shots")
        self._tab_assets.clicked.connect(lambda: self._switch("assets"))
        self._tab_shots.clicked.connect(lambda: self._switch("shots"))
        nav.addWidget(self._tab_assets)
        nav.addWidget(self._tab_shots)
        navwrap.setStyleSheet(f"border-bottom: 1px solid {Palette.HAIR};")
        root.addWidget(navwrap)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._host = QWidget()
        self._vbox = QVBoxLayout(self._host)
        self._vbox.setContentsMargins(10, 14, 10, 24)
        self._vbox.setSpacing(2)
        self._vbox.addStretch(1)
        self._scroll.setWidget(self._host)
        root.addWidget(self._scroll, 1)

    def _nav_tab(self, icon, label):
        b = QPushButton(f"  {label}")
        b.setIcon(lucide.icon(icon, Palette.FAINT, 14))
        b.setCheckable(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setProperty("nav", "true")
        return b

    def _restyle_tabs(self):
        for b, on in ((self._tab_assets, self._tab == "assets"), (self._tab_shots, self._tab == "shots")):
            if on:
                b.setStyleSheet(
                    f"QPushButton {{ background: {Palette.RED_DIM}; border: 1px solid {Palette.RED}; border-radius: 9px;"
                    f" color: {Palette.INK}; font-family: {Palette.MONO}; font-size: 12px; padding: 9px 8px; }}"
                )
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background: {Palette.PANEL2}; border: 1px solid {Palette.HAIR}; border-radius: 9px;"
                    f" color: {Palette.MUTE}; font-family: {Palette.MONO}; font-size: 12px; padding: 9px 8px; }}"
                    f"QPushButton:hover {{ color: {Palette.INK}; border-color: {Palette.HAIR2}; }}"
                )
            b.setChecked(on)

    # ---- public ----
    def set_project(self, project):
        self._project = project
        if project:
            assets = project.list_assets()
            self._tab = "shots" if (self._selected and not _is_asset(self._selected)) else "assets"
            if assets:
                self._cats = {assets[0].category: True}
            seqs = project.list_sequences()
            if seqs:
                self._seqs = {seqs[0]: True}
        self.rebuild()

    def set_selected(self, entity):
        self._selected = entity
        if entity is not None:
            self._tab = "assets" if _is_asset(entity) else "shots"
        self.rebuild()

    def _switch(self, tab):
        self._tab = tab
        self.rebuild()

    def rebuild(self):
        # clear
        for r in self._rows:
            r.hide()
            r.deleteLater()
        self._rows = []
        while self._vbox.count():
            it = self._vbox.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
        self._restyle_tabs()
        if not self._project:
            self._vbox.addStretch(1)
            return

        if self._tab == "assets":
            self._vbox.addWidget(_subhead("Asset types"))
            cfg = self._project.config
            folders = cfg.get("asset_category_folders", {})
            for code in cfg.get("asset_categories", ["char", "prop", "env", "clus", "lib"]):
                items = self._project.list_assets(code)
                if not items:
                    continue
                hue = category_color(code)
                expanded = self._cats.get(code, False)
                row = _Row(folders.get(code, code), hue=hue, count=len(items),
                           expandable=True, expanded=expanded)
                row.toggled.connect(lambda c=code: self._toggle_cat(c))
                row.clicked.connect(lambda c=code: self._toggle_cat(c))
                self._vbox.addWidget(row)
                self._rows.append(row)
                if expanded:
                    for a in items:
                        leaf = _Row(a.name, depth=1, mono=True)
                        leaf.set_active(self._is_sel(a))
                        leaf.clicked.connect(lambda e=a: self.entitySelected.emit(e))
                        self._vbox.addWidget(leaf)
                        self._rows.append(leaf)
        else:
            self._vbox.addWidget(_subhead("Sequences"))
            labels = self._project.config.get("sequence_labels", {})
            for seq in self._project.list_sequences():
                shots = self._project.list_shots(seq)
                expanded = self._seqs.get(seq, False)
                row = _Row(seq, hue=category_color("shot"), count=len(shots),
                           expandable=True, expanded=expanded, mono=True)
                row.toggled.connect(lambda s=seq: self._toggle_seq(s))
                row.clicked.connect(lambda s=seq: self._toggle_seq(s))
                self._vbox.addWidget(row)
                self._rows.append(row)
                if expanded:
                    if labels.get(seq):
                        lab = QLabel(labels[seq])
                        lab.setStyleSheet(f"color: {Palette.FAINT}; font-family: {Palette.MONO}; font-size: 10.5px; padding: 2px 8px 4px 36px;")
                        self._vbox.addWidget(lab)
                    for sh in shots:
                        leaf = _Row(sh.name, depth=1, mono=True)
                        leaf.set_active(self._is_sel(sh))
                        leaf.clicked.connect(lambda e=sh: self.entitySelected.emit(e))
                        self._vbox.addWidget(leaf)
                        self._rows.append(leaf)
        self._vbox.addStretch(1)

    def _toggle_cat(self, code):
        self._cats[code] = not self._cats.get(code, False)
        self.rebuild()

    def _toggle_seq(self, seq):
        self._seqs[seq] = not self._seqs.get(seq, False)
        self.rebuild()

    def _is_sel(self, entity):
        return self._selected is not None and str(getattr(self._selected, "path", "")) == str(entity.path)


def _subhead(text):
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(12, 7, 12, 7)
    l.addWidget(eyebrow(text))
    l.addStretch(1)
    return w


def _is_asset(entity):
    from escale.core import is_asset
    return is_asset(entity)


def _is_asset(entity):  # noqa: F811  (single definition kept simple)
    from escale.core import is_asset
    return is_asset(entity)
