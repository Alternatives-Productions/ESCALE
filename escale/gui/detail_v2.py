"""Production detail panel (column C): header, stats, completion, preview, history."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtGui import QColor, QPainter
from qtpy.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from escale.gui import lucide, viewmodel
from escale.gui.format_utils import human_size, relative_time, tint
from escale.gui.theme import Palette
from escale.gui.thumb import Thumb
from escale.gui.ui_helpers import chip, eyebrow, hline


class CompletionBar(QWidget):
    def __init__(self):
        super().__init__()
        self._segs = []
        self._hue = Palette.RED
        self.setFixedHeight(7)

    def set_data(self, segments, hue):
        self._segs, self._hue = segments, hue
        self.update()

    def paintEvent(self, _e):
        if not self._segs:
            return
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        n = len(self._segs); gap = 3
        sw = (self.width() - gap * (n - 1)) / n
        for i, st in enumerate(self._segs):
            x = i * (sw + gap)
            if st == "done":
                c = QColor(self._hue)
            elif st == "wip":
                c = QColor(self._hue); c.setAlpha(107)
            else:
                c = QColor(255, 255, 255, 18)
            p.setBrush(c); p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(int(x), 0, int(sw), 7, 2, 2)
        p.end()


class Sparkline(QWidget):
    def __init__(self):
        super().__init__()
        self._bars = []
        self._hue = Palette.RED
        self.setFixedHeight(30)

    def set_data(self, bars, hue):
        self._bars, self._hue = bars, hue
        self.update()

    def paintEvent(self, _e):
        if not self._bars:
            return
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        n = len(self._bars); gap = 3
        bw = (self.width() - gap * (n - 1)) / n
        for i, hgt in enumerate(self._bars):
            x = i * (bw + gap); bh = max(2, hgt * self.height())
            c = QColor(self._hue); c.setAlpha(90 + int(120 * hgt))
            p.setBrush(c); p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(int(x), int(self.height() - bh), int(bw), int(bh), 2, 2)
        p.end()


class DetailPanel(QWidget):
    openPath = Signal(object)
    saveVersion = Signal()
    publish = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DetailPanel")
        self.setFixedWidth(338)
        self.setStyleSheet(f"#DetailPanel {{ background: {Palette.PANEL}; border-left: 1px solid {Palette.HAIR}; }}")
        self._entity = None
        self._dept = None
        self._task = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._body = QWidget()
        self._bl = QVBoxLayout(self._body)
        self._bl.setContentsMargins(18, 18, 18, 16)
        self._bl.setSpacing(0)
        self._scroll.setWidget(self._body)
        root.addWidget(self._scroll, 1)

        # action bar
        bar = QWidget()
        bar.setStyleSheet(f"background: {Palette.PANEL2}; border-top: 1px solid {Palette.HAIR};")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(18, 12, 18, 12)
        bl.setSpacing(8)
        self._open_btn = self._act("open-ext", "Open")
        self._open_btn.clicked.connect(lambda: self.openPath.emit(self._entity.path if self._entity else None))
        self._pub_btn = self._act("publish", "Publish")
        self._pub_btn.clicked.connect(self.publish.emit)
        self._save_btn = self._act("save", "Save Version", accent=True)
        self._save_btn.clicked.connect(self.saveVersion.emit)
        bl.addWidget(self._open_btn, 1)
        bl.addWidget(self._pub_btn, 1)
        bl.addWidget(self._save_btn, 2)
        root.addWidget(bar)

        self._empty()

    def _act(self, icon, label, accent=False):
        b = QPushButton(label)
        b.setIcon(lucide.icon(icon, "#FFFFFF" if accent else Palette.MUTE, 15))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFixedHeight(38)
        if accent:
            b.setStyleSheet(
                f"QPushButton {{ background: {Palette.RED}; border: 1px solid {Palette.RED}; border-radius: 9px;"
                f" color: white; font-weight: 600; font-size: 11.5px; padding: 0 4px; }}"
                f"QPushButton:hover {{ background: {Palette.RED_HI}; }}"
                f"QPushButton:disabled {{ background: {Palette.ELEV}; border-color: {Palette.HAIR}; color: {Palette.FAINT}; }}")
        else:
            b.setStyleSheet(
                f"QPushButton {{ background: {Palette.ELEV}; border: 1px solid {Palette.HAIR}; border-radius: 9px;"
                f" color: {Palette.INK}; font-weight: 600; font-size: 11.5px; padding: 0 4px; }}"
                f"QPushButton:hover {{ background: #1b2030; border-color: {Palette.HAIR2}; }}"
                f"QPushButton:disabled {{ color: {Palette.FAINT}; }}")
        return b

    def _clear_body(self):
        _clear_layout(self._bl)

    def _empty(self):
        self._clear_body()
        self._bl.addStretch(1)
        lab = QLabel("Select an asset or shot\nto see its production detail.")
        lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lab.setStyleSheet(f"color: {Palette.FAINT}; font-size: 12.5px;")
        self._bl.addWidget(lab)
        self._bl.addStretch(1)
        for b in (self._open_btn, self._pub_btn, self._save_btn):
            b.setEnabled(False)

    # ---- public ----
    def show_entity(self, entity, dept, task):
        self._entity, self._dept, self._task = entity, dept, task
        for b in (self._open_btn, self._pub_btn, self._save_btn):
            b.setEnabled(entity is not None)
        if entity is None:
            self._empty()
            return
        self._save_btn.setEnabled(bool(dept and task))
        hue = viewmodel.entity_hue(entity)
        from escale.core import is_asset
        self._clear_body()

        # header row
        hdr = QHBoxLayout(); hdr.setContentsMargins(0, 0, 0, 0)
        sub = (entity.display_category if is_asset(entity) else entity.sequence)
        hdr.addWidget(chip(sub.upper(), hue, large=True))
        hdr.addStretch(1)
        pct, segs = viewmodel.completion(entity)
        approved = pct == 100
        pill = QLabel(("● approved" if approved else "● in progress"))
        pill.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.OK if approved else Palette.WARN};")
        hdr.addWidget(pill)
        self._bl.addLayout(hdr)

        name = QLabel(entity.full_name)
        name.setWordWrap(True)
        name.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 18px; font-weight: 500; color: {Palette.INK}; margin: 12px 0 9px;")
        self._bl.addWidget(name)

        _disp = str(entity.path)
        if len(_disp) > 42:
            _disp = "…" + _disp[-41:]
        path = QPushButton("  " + _disp)
        path.setIcon(lucide.icon("folder", Palette.FAINT, 14))
        path.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        path.setCursor(Qt.CursorShape.PointingHandCursor)
        path.clicked.connect(lambda: self.openPath.emit(entity.path))
        path.setStyleSheet(
            f"QPushButton {{ text-align: left; background: {Palette.PANEL2}; border: 1px solid {Palette.HAIR};"
            f" border-radius: 8px; padding: 7px 9px; color: {Palette.FAINT}; font-family: {Palette.MONO}; font-size: 10px; }}"
            f"QPushButton:hover {{ color: {Palette.MUTE}; border-color: {Palette.HAIR2}; }}")
        self._bl.addWidget(path)

        # stat grid
        st = viewmodel.stats(entity)
        cells = [("versions", st["versions"], Palette.INK),
                 ("departments", st["departments"], Palette.INK),
                 ("updated", st["updated"], Palette.INK),
                 (("frames" if not is_asset(entity) else "latest"),
                  st.get("frames", st["latest"]) if not is_asset(entity) else st["latest"], hue)]
        self._bl.addSpacing(14)
        self._bl.addWidget(self._stat_grid(cells))

        # completion
        self._bl.addSpacing(20)
        ch = QHBoxLayout(); ch.addWidget(eyebrow("Completion"))
        ch.addStretch(1)
        pl = QLabel(f"{pct}%")
        pl.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 11px; color: {hue if approved else Palette.MUTE};")
        ch.addWidget(pl)
        self._bl.addLayout(ch)
        self._bl.addSpacing(8)
        cb = CompletionBar(); cb.set_data(segs, hue)
        self._bl.addWidget(cb)

        # preview
        self._bl.addSpacing(18)
        thumb = Thumb(hue, entity.full_name, "1001-1144")
        thumb.setFixedHeight(168)
        thumb.setStyleSheet(f"border: 1px solid {Palette.HAIR}; border-radius: 11px;")
        self._bl.addWidget(thumb)

        # history
        self._bl.addSpacing(20)
        tl = viewmodel.timeline(entity, dept, task) if (dept and task) else []
        hh = QHBoxLayout(); hh.addWidget(eyebrow(f"History · {dept or '—'}/{task or '—'}"))
        hh.addStretch(1)
        cnt = QLabel(str(len(tl)))
        cnt.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.FAINT};")
        hh.addWidget(cnt)
        self._bl.addLayout(hh)
        self._bl.addSpacing(8)
        spark = Sparkline()
        spark.set_data(viewmodel.sparkline(entity, dept, task) if (dept and task) else [], hue)
        self._bl.addWidget(spark)
        self._bl.addSpacing(6)
        if tl:
            self._bl.addWidget(self._timeline(tl, hue))
        else:
            e = QLabel("No versions in this task yet.")
            e.setStyleSheet(f"color: {Palette.FAINT}; font-family: {Palette.MONO}; font-size: 11px; padding: 10px 0;")
            self._bl.addWidget(e)
        self._bl.addStretch(1)

    # ---- builders ----
    def _stat_grid(self, cells):
        frame = QFrame()
        frame.setStyleSheet(f"background: {Palette.HAIR}; border: 1px solid {Palette.HAIR}; border-radius: 10px;")
        g = QGridLayout(frame)
        g.setContentsMargins(1, 1, 1, 1)
        g.setSpacing(1)
        for i, (lab, val, col) in enumerate(cells):
            cell = QWidget()
            cell.setStyleSheet(f"background: {Palette.PANEL2};")
            cl = QVBoxLayout(cell); cl.setContentsMargins(8, 10, 8, 10); cl.setSpacing(3)
            v = QLabel(str(val)); v.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 14px; color: {col};")
            k = QLabel(lab.upper()); k.setAlignment(Qt.AlignmentFlag.AlignCenter)
            k.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 9px; color: {Palette.FAINT};")
            cl.addWidget(v); cl.addWidget(k)
            g.addWidget(cell, 0, i)
        return frame

    def _timeline(self, items, hue):
        wrap = QWidget()
        v = QVBoxLayout(wrap); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        for it in items:
            row = QWidget()
            h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            # rail
            rail = QFrame(); rail.setFixedWidth(20)
            rl = QVBoxLayout(rail); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(0); rl.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            line = QFrame(); line.setFixedWidth(2); line.setStyleSheet(f"background: {Palette.HAIR};")
            node = QFrame(); node.setFixedSize(9, 9)
            ncol = hue if it.status == "ok" else Palette.WARN
            node.setStyleSheet(f"background: {ncol}; border-radius: 4px;")
            top = QFrame(); top.setFixedWidth(2); top.setFixedHeight(11); top.setStyleSheet(f"background: {Palette.HAIR};")
            rl.addWidget(top, 0, Qt.AlignmentFlag.AlignHCenter)
            rl.addWidget(node, 0, Qt.AlignmentFlag.AlignHCenter)
            rl.addWidget(line, 1)
            h.addWidget(rail)
            # card
            card = QWidget()
            cv = QVBoxLayout(card); cv.setContentsMargins(4, 7, 0, 12); cv.setSpacing(4)
            r1 = QHBoxLayout(); r1.setSpacing(8)
            ver = QLabel(f"v{it.version:04d}"); ver.setStyleSheet(f"font-size: 12.5px; font-weight: 600; color: {Palette.INK};")
            r1.addWidget(ver)
            if it.latest:
                lt = QLabel("LATEST")
                lt.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 8px; color: {Palette.RED_HI}; background: {Palette.RED_DIM}; border: 1px solid rgba(224,37,44,0.4); border-radius: 4px; padding: 1px 5px;")
                r1.addWidget(lt)
            r1.addStretch(1)
            dt = QLabel(it.date.strftime("%Y-%m-%d") if it.date else "")
            dt.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10px; color: {Palette.FAINT};")
            r1.addWidget(dt)
            cv.addLayout(r1)
            if it.comment:
                cm = QLabel(it.comment); cm.setWordWrap(True)
                cm.setStyleSheet(f"font-size: 12px; color: {Palette.MUTE};")
                cv.addWidget(cm)
            r2 = QHBoxLayout(); r2.setSpacing(8)
            who = QLabel(it.user or "—"); who.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.MUTE};")
            sz = QLabel(human_size(it.size)); sz.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10px; color: {Palette.FAINT};")
            r2.addWidget(who); r2.addStretch(1); r2.addWidget(sz)
            cv.addLayout(r2)
            h.addWidget(card, 1)
            v.addWidget(row)
        return wrap


def _clear_layout(layout):
    """Recursively remove every widget + sub-layout from *layout*."""
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.deleteLater()
        else:
            child = it.layout()
            if child is not None:
                _clear_layout(child)
