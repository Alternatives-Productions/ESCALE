"""Production page: 3-column browser [Departments+Tasks | Scene Files | Detail]."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtGui import QColor
from qtpy.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from escale.gui import lucide, viewmodel
from escale.gui.detail_v2 import DetailPanel
from escale.gui.format_utils import human_size, tint
from escale.gui.theme import Palette
from escale.gui.ui_helpers import ElidedLabel, eyebrow

_STATUS_COLOR = {"done": None, "wip": Palette.WARN, "empty": Palette.FAINT}


class _DeptRow(QFrame):
    clicked = Signal(str)

    def __init__(self, name, status, count, hue):
        super().__init__()
        self._name, self._hue, self._status = name, hue, status
        self._active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        h = QHBoxLayout(self); h.setContentsMargins(10, 9, 10, 9); h.setSpacing(9)
        dot = QLabel(); dot.setFixedSize(8, 8)
        dcol = hue if status == "done" else (Palette.WARN if status == "wip" else Palette.FAINT)
        dot.setStyleSheet(f"background: {dcol}; border-radius: 4px;")
        h.addWidget(dot)
        nm = QLabel(name.capitalize())
        nm.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {Palette.MUTE}; background: transparent;")
        self._nm = nm
        h.addWidget(nm, 1)
        meta = QLabel(str(count) if count else "—")
        meta.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 11px; color: {Palette.FAINT}; background: transparent;")
        h.addWidget(meta)
        if status == "empty":
            self.setStyleSheet("_DeptRow { background: transparent; }")
            self.setProperty("dim", True)
        self._apply()

    def set_active(self, on):
        self._active = on
        self._apply()

    def _apply(self):
        op = "0.55" if self._status == "empty" else "1"
        if self._active:
            self.setStyleSheet(
                f"_DeptRow {{ background: {tint(self._hue, 13, Palette.PANEL)}; border: 1px solid {tint(self._hue, 42, Palette.PANEL)};"
                f" border-radius: 8px; }} _DeptRow QLabel {{ }}")
            self._nm.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {Palette.INK}; background: transparent;")
        else:
            self.setStyleSheet(
                "_DeptRow { background: transparent; border: 1px solid transparent; border-radius: 8px; }"
                "_DeptRow:hover { background: rgba(255,255,255,0.03); }")
            self._nm.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {Palette.MUTE}; background: transparent;")

    def mousePressEvent(self, e):
        self.clicked.emit(self._name)
        super().mousePressEvent(e)


class _TaskRow(QFrame):
    clicked = Signal(str)

    def __init__(self, name, count, hue):
        super().__init__()
        self._name, self._hue = name, hue
        self._active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        h = QHBoxLayout(self); h.setContentsMargins(10, 8, 10, 8); h.setSpacing(8)
        nm = QLabel(name); nm.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 12.5px; color: {Palette.MUTE}; background: transparent;")
        self._nm = nm
        h.addWidget(nm, 1)
        meta = QLabel(f"{count} ver"); meta.setStyleSheet(f"font-size: 10.5px; color: {Palette.FAINT}; background: transparent;")
        h.addWidget(meta)
        self._apply()

    def set_active(self, on):
        self._active = on
        self._apply()

    def _apply(self):
        if self._active:
            self.setStyleSheet(
                f"_TaskRow {{ background: {tint(self._hue, 13, Palette.PANEL)}; border: 1px solid {tint(self._hue, 42, Palette.PANEL)}; border-radius: 8px; }}")
            self._nm.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 12.5px; color: {Palette.INK}; background: transparent;")
        else:
            self.setStyleSheet(
                "_TaskRow { background: transparent; border: 1px solid transparent; border-radius: 8px; }"
                "_TaskRow:hover { background: rgba(255,255,255,0.03); }")
            self._nm.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 12.5px; color: {Palette.MUTE}; background: transparent;")


class DeptTaskColumn(QWidget):
    deptSelected = Signal(str)
    taskSelected = Signal(str)

    def __init__(self):
        super().__init__()
        self.setFixedWidth(190)
        self.setStyleSheet(f"background: {Palette.PANEL}; border-right: 1px solid {Palette.HAIR};")
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)

        dh = QHBoxLayout(); dh.setContentsMargins(13, 15, 13, 10)
        dh.addWidget(eyebrow("Departments")); dh.addStretch(1)
        self._dcount = QLabel(""); self._dcount.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.FAINT};")
        dh.addWidget(self._dcount)
        v.addLayout(dh)
        _dhost = QWidget()
        self._dbox = QVBoxLayout(_dhost)
        self._dbox.setContentsMargins(8, 0, 8, 8)
        self._dbox.setSpacing(2)
        v.addWidget(_dhost)

        tsep = QFrame(); tsep.setFixedHeight(1); tsep.setStyleSheet(f"background: {Palette.HAIR};")
        v.addWidget(tsep)
        th = QHBoxLayout(); th.setContentsMargins(13, 13, 13, 10)
        th.addWidget(eyebrow("Tasks")); th.addStretch(1)
        self._tcount = QLabel(""); self._tcount.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 10.5px; color: {Palette.FAINT};")
        th.addWidget(self._tcount)
        v.addLayout(th)
        self._tscroll, self._tbox = _scroll()
        v.addWidget(self._tscroll, 1)

        self._drows = []
        self._trows = []

    def set_departments(self, entity, current):
        _clear(self._dbox); self._drows = []
        hue = viewmodel.entity_hue(entity)
        rows = viewmodel.departments(entity)
        done = sum(1 for r in rows if r.status == "done")
        self._dcount.setText(f"{done}/{len(rows)}")
        for r in rows:
            w = _DeptRow(r.name, r.status, r.versions, hue)
            w.set_active(r.name == current)
            w.clicked.connect(self.deptSelected.emit)
            self._dbox.addWidget(w)
            self._drows.append(w)
        self._dbox.addStretch(1)

    def set_tasks(self, entity, dept, current):
        _clear(self._tbox); self._trows = []
        hue = viewmodel.entity_hue(entity)
        tk = viewmodel.tasks(entity, dept) if dept else []
        self._tcount.setText(str(len(tk)))
        for name, cnt in tk:
            w = _TaskRow(name, cnt, hue)
            w.set_active(name == current)
            w.clicked.connect(self.taskSelected.emit)
            self._tbox.addWidget(w)
            self._trows.append(w)
        self._tbox.addStretch(1)


class _SceneRow(QFrame):
    activated = Signal(object)
    clicked = Signal(object)

    _COLS = (72, 0, 88, 78, 58)

    def __init__(self, row, hue, path):
        super().__init__()
        self._path = path
        self._active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        g = QGridLayout(self); g.setContentsMargins(22, 9, 22, 9); g.setHorizontalSpacing(10)
        for i, w in enumerate(self._COLS):
            if w:
                g.setColumnMinimumWidth(i, w)
        g.setColumnStretch(1, 1)
        # ver
        verwrap = QHBoxLayout(); verwrap.setSpacing(6); verwrap.setContentsMargins(0, 0, 0, 0)
        ver = QLabel(f"v{row.version:04d}"); ver.setStyleSheet(f"font-weight: 600; color: {Palette.INK}; background: transparent;")
        verwrap.addWidget(ver)
        if row.latest:
            lt = QLabel("LATEST"); lt.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 7.5px; color: {Palette.RED_HI}; background: {Palette.RED_DIM}; border: 1px solid rgba(224,37,44,0.4); border-radius: 4px; padding: 1px 4px;")
            verwrap.addWidget(lt)
        verwrap.addStretch(1)
        vw = QWidget(); vw.setLayout(verwrap); vw.setStyleSheet("background: transparent;")
        g.addWidget(vw, 0, 0)
        # file
        fwrap = QHBoxLayout(); fwrap.setSpacing(9); fwrap.setContentsMargins(0, 0, 0, 0)
        dot = QLabel(); dot.setFixedSize(7, 7)
        dot.setStyleSheet(f"background: {Palette.OK if row.status == 'ok' else Palette.WARN}; border-radius: 3px;")
        fwrap.addWidget(dot)
        fn = ElidedLabel(row.filename, color=Palette.MUTE, mono=True, size=12)
        fn.setStyleSheet("background: transparent;")
        self._fn = fn
        fwrap.addWidget(fn, 1)
        fw = QWidget(); fw.setLayout(fwrap); fw.setStyleSheet("background: transparent;")
        g.addWidget(fw, 0, 1)
        for col, text, al in (
            (2, row.user or "", Qt.AlignmentFlag.AlignLeft),
            (3, row.date.strftime("%Y-%m-%d") if row.date else "", Qt.AlignmentFlag.AlignLeft),
            (4, human_size(row.size), Qt.AlignmentFlag.AlignRight)):
            lab = QLabel(text)
            col_c = Palette.MUTE if col == 2 else Palette.FAINT
            lab.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 11px; color: {col_c}; background: transparent;")
            lab.setAlignment(al | Qt.AlignmentFlag.AlignVCenter)
            g.addWidget(lab, 0, col)
        self._apply()

    def set_active(self, on):
        self._active = on
        self._apply()

    def _apply(self):
        if self._active:
            self.setStyleSheet(
                f"_SceneRow {{ background: {Palette.RED_DIM}; border-left: 2px solid {Palette.RED};"
                f" border-bottom: 1px solid {Palette.HAIR}; }}")
            self._fn.set_color(Palette.INK)
        else:
            self.setStyleSheet(
                f"_SceneRow {{ background: transparent; border-left: 2px solid transparent; border-bottom: 1px solid {Palette.HAIR}; }}"
                "_SceneRow:hover { background: rgba(255,255,255,0.025); }")
            self._fn.set_color(Palette.MUTE)

    def mousePressEvent(self, e):
        self.clicked.emit(self._path)
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.activated.emit(self._path)
        super().mouseDoubleClickEvent(e)


class SceneFilesColumn(QWidget):
    saveVersionRequested = Signal()
    versionActivated = Signal(object)

    def __init__(self):
        super().__init__()
        self.setStyleSheet(f"background: {Palette.BG};")
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        head = QWidget(); head.setStyleSheet(f"border-bottom: 1px solid {Palette.HAIR};")
        hl = QHBoxLayout(head); hl.setContentsMargins(22, 15, 22, 12); hl.setSpacing(12)
        left = QVBoxLayout(); left.setSpacing(4)
        left.addWidget(eyebrow("Scene files"))
        self._bread = ElidedLabel("—", color=Palette.MUTE, mono=True, size=11)
        self._bread.setFixedHeight(16)
        left.addWidget(self._bread)
        hl.addLayout(left, 1)
        self._save = QPushButton("Save Version")
        self._save.setIcon(lucide.icon("save", "#FFFFFF", 14))
        self._save.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save.setStyleSheet(
            f"QPushButton {{ background: {Palette.RED}; border: 1px solid {Palette.RED}; border-radius: 9px; color: white; font-weight: 600; font-size: 12px; padding: 7px 12px; }}"
            f"QPushButton:hover {{ background: {Palette.RED_HI}; }}"
            f"QPushButton:disabled {{ background: {Palette.ELEV}; border-color: {Palette.HAIR}; color: {Palette.FAINT}; }}")
        self._save.clicked.connect(self.saveVersionRequested.emit)
        hl.addWidget(self._save)
        v.addWidget(head)

        # header row
        hdr = QWidget()
        hg = QGridLayout(hdr); hg.setContentsMargins(22, 8, 22, 8); hg.setHorizontalSpacing(10)
        for i, (w, t, al) in enumerate(((72, "VER", Qt.AlignmentFlag.AlignLeft), (0, "FILE", Qt.AlignmentFlag.AlignLeft),
                                        (88, "USER", Qt.AlignmentFlag.AlignLeft), (78, "DATE", Qt.AlignmentFlag.AlignLeft),
                                        (58, "SIZE", Qt.AlignmentFlag.AlignRight))):
            if w:
                hg.setColumnMinimumWidth(i, w)
            lab = QLabel(t); lab.setStyleSheet(f"font-family: {Palette.MONO}; font-size: 9.5px; color: {Palette.FAINT};")
            lab.setAlignment(al)
            hg.addWidget(lab, 0, i)
        hg.setColumnStretch(1, 1)
        hdr.setStyleSheet(f"border-bottom: 1px solid {Palette.HAIR};")
        v.addWidget(hdr)

        self._scroll, self._box = _scroll()
        v.addWidget(self._scroll, 1)
        self._rows = []

    def set_files(self, entity, dept, task):
        _clear(self._box); self._rows = []
        if entity and dept and task:
            self._bread.setText(f"{entity.full_name} · {dept}/{task}")
            self._save.setEnabled(True)
            hue = viewmodel.entity_hue(entity)
            files = viewmodel.scenefiles(entity, dept, task)
            for r in files:
                path = entity.scenefiles_path(dept, task) / r.filename
                w = _SceneRow(r, hue, path)
                w.activated.connect(self.versionActivated.emit)
                self._box.addWidget(w)
                self._rows.append(w)
            if not files:
                self._box.addWidget(_empty_label("No scene files in this task yet."))
        else:
            self._bread.setText("—")
            self._save.setEnabled(False)
            self._box.addWidget(_empty_label("Select a department and task."))
        self._box.addStretch(1)


class ProductionPage(QWidget):
    saveVersionRequested = Signal(object, str, str)
    openPath = Signal(object)
    publishRequested = Signal(object, str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entity = None
        self._dept = None
        self._task = None
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        self.cols = DeptTaskColumn()
        self.scene = SceneFilesColumn()
        self.detail = DetailPanel()
        h.addWidget(self.cols)
        h.addWidget(self.scene, 1)
        h.addWidget(self.detail)

        self.cols.deptSelected.connect(self._on_dept)
        self.cols.taskSelected.connect(self._on_task)
        self.scene.saveVersionRequested.connect(lambda: self.saveVersionRequested.emit(self._entity, self._dept, self._task))
        self.scene.versionActivated.connect(self.openPath.emit)
        self.detail.openPath.connect(self.openPath.emit)
        self.detail.saveVersion.connect(lambda: self.saveVersionRequested.emit(self._entity, self._dept, self._task))
        self.detail.publish.connect(lambda: self.publishRequested.emit(self._entity, self._dept, self._task))

    def show_entity(self, entity):
        self._entity = entity
        if entity is None:
            self.cols.set_departments_empty() if hasattr(self.cols, "set_departments_empty") else None
            self.detail.show_entity(None, None, None)
            return
        self._dept = viewmodel.first_nonempty_department(entity)
        self._task = self._first_task(entity, self._dept)
        self.cols.set_departments(entity, self._dept)
        self.cols.set_tasks(entity, self._dept, self._task)
        self.scene.set_files(entity, self._dept, self._task)
        self.detail.show_entity(entity, self._dept, self._task)

    def refresh(self):
        if self._entity:
            self.show_entity(self._entity)

    def _first_task(self, entity, dept):
        tk = viewmodel.tasks(entity, dept) if dept else []
        # prefer a task with versions
        with_v = [n for n, c in tk if c]
        if with_v:
            return with_v[0]
        return tk[0][0] if tk else None

    def _on_dept(self, dept):
        self._dept = dept
        self._task = self._first_task(self._entity, dept)
        self.cols.set_departments(self._entity, dept)
        self.cols.set_tasks(self._entity, dept, self._task)
        self.scene.set_files(self._entity, dept, self._task)
        self.detail.show_entity(self._entity, dept, self._task)

    def _on_task(self, task):
        self._task = task
        self.cols.set_tasks(self._entity, self._dept, task)
        self.scene.set_files(self._entity, self._dept, task)
        self.detail.show_entity(self._entity, self._dept, task)


# ---- helpers ----
def _scroll():
    s = QScrollArea(); s.setWidgetResizable(True)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    host = QWidget(); host.setStyleSheet("background: transparent;")
    box = QVBoxLayout(host); box.setContentsMargins(8, 0, 8, 10); box.setSpacing(2)
    s.setWidget(host)
    s.setStyleSheet("QScrollArea { border: 0; background: transparent; }")
    return s, box


def _clear(box):
    while box.count():
        it = box.takeAt(0)
        w = it.widget()
        if w:
            w.hide()
            w.deleteLater()


def _empty_label(text):
    e = QLabel(text)
    e.setStyleSheet(f"color: {Palette.FAINT}; font-family: {Palette.MONO}; font-size: 11px; padding: 14px;")
    e.setWordWrap(True)
    return e
