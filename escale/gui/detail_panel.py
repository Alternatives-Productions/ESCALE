"""Right detail panel: entity header, dept/task selectors, version history, actions."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from escale.core import is_asset, list_versions
from escale.gui.theme import Palette, category_color


class DetailPanel(QWidget):
    saveVersionRequested = Signal(object, str, str)   # entity, dept, task
    openPathRequested = Signal(object)                # Path (file or folder)
    publishRequested = Signal(object, str, str)       # entity, dept, task

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DetailPanel")
        self.setMinimumWidth(330)
        self._entity = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        # header
        self._chip = QLabel("")
        self._chip.setStyleSheet("font-size: 11px; font-weight: 700;")
        self._name = QLabel("No selection")
        self._name.setProperty("role", "h2")
        self._name.setWordWrap(True)
        self._path = QLabel("")
        self._path.setProperty("role", "path")
        self._path.setWordWrap(True)
        self._path.setCursor(Qt.CursorShape.PointingHandCursor)
        self._path.mousePressEvent = self._open_folder_event
        root.addWidget(self._chip)
        root.addWidget(self._name)
        root.addWidget(self._path)

        root.addWidget(_separator())

        # dept / task selectors
        selrow = QHBoxLayout()
        selrow.setSpacing(8)
        dept_box = QVBoxLayout()
        dept_box.setSpacing(3)
        dl = QLabel("DEPARTMENT")
        dl.setProperty("role", "section")
        self._dept = QComboBox()
        self._dept.currentTextChanged.connect(self._on_dept_changed)
        dept_box.addWidget(dl)
        dept_box.addWidget(self._dept)
        task_box = QVBoxLayout()
        task_box.setSpacing(3)
        tl = QLabel("TASK")
        tl.setProperty("role", "section")
        self._task = QComboBox()
        self._task.currentTextChanged.connect(lambda _t: self._reload_versions())
        task_box.addWidget(tl)
        task_box.addWidget(self._task)
        selrow.addLayout(dept_box, 1)
        selrow.addLayout(task_box, 1)
        root.addLayout(selrow)

        # version history
        vh = QLabel("VERSIONS")
        vh.setProperty("role", "section")
        root.addWidget(vh)
        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Ver", "Date", "User", "Comment"])
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self._table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._table.itemSelectionChanged.connect(self._update_buttons)
        self._table.itemDoubleClicked.connect(self._open_selected_version)
        root.addWidget(self._table, 1)

        # actions
        btnrow = QHBoxLayout()
        btnrow.setSpacing(8)
        self._open_btn = QPushButton("Open")
        self._open_btn.clicked.connect(self._open_selected_version)
        self._save_btn = QPushButton("＋ Save Version")
        self._save_btn.setProperty("accent", "true")
        self._save_btn.clicked.connect(self._emit_save)
        btnrow.addWidget(self._open_btn)
        btnrow.addWidget(self._save_btn)
        root.addLayout(btnrow)

        btnrow2 = QHBoxLayout()
        btnrow2.setSpacing(8)
        self._folder_btn = QPushButton("Open Folder")
        self._folder_btn.clicked.connect(self._open_folder)
        self._publish_btn = QPushButton("Publish…")
        self._publish_btn.clicked.connect(self._emit_publish)
        btnrow2.addWidget(self._folder_btn)
        btnrow2.addWidget(self._publish_btn)
        root.addLayout(btnrow2)

        self._set_enabled(False)

    # ----- public -----
    def show_entity(self, entity) -> None:
        self._entity = entity
        if entity is None:
            self.clear()
            return
        if is_asset(entity):
            code = entity.category
            self._chip.setText(entity.display_category.upper())
            depts = list(entity.project.asset_departments)
        else:
            code = "shot"
            self._chip.setText(entity.sequence.upper())
            depts = list(entity.project.shot_departments)
        color = category_color(code)
        self._chip.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 700;")
        self._name.setText(entity.full_name)
        self._path.setText(str(entity.path))

        # merge configured depts with those already on disk
        existing = entity.list_departments()
        for d in existing:
            if d not in depts:
                depts.append(d)
        self._dept.blockSignals(True)
        self._dept.clear()
        self._dept.addItems(depts)
        self._dept.blockSignals(False)
        self._set_enabled(True)
        self._on_dept_changed(self._dept.currentText())

    def clear(self) -> None:
        self._entity = None
        self._chip.setText("")
        self._name.setText("No selection")
        self._path.setText("")
        self._dept.clear()
        self._task.clear()
        self._table.setRowCount(0)
        self._set_enabled(False)

    def current_dept_task(self) -> tuple[str, str]:
        return self._dept.currentText(), self._task.currentText()

    # ----- internals -----
    def _on_dept_changed(self, dept: str) -> None:
        if not self._entity or not dept:
            return
        tasks = list(self._entity.project.default_tasks)
        for t in self._entity.list_tasks(dept):
            if t not in tasks:
                tasks.append(t)
        self._task.blockSignals(True)
        self._task.clear()
        self._task.addItems(tasks)
        self._task.blockSignals(False)
        self._reload_versions()

    def _reload_versions(self) -> None:
        self._table.setRowCount(0)
        if not self._entity:
            return
        dept, task = self.current_dept_task()
        if not dept or not task:
            self._update_buttons()
            return
        try:
            versions = list_versions(self._entity, dept, task)
        except Exception:
            versions = []
        self._versions = versions
        self._table.setRowCount(len(versions))
        for row, v in enumerate(reversed(versions)):  # newest first
            date_str = v.date.strftime("%Y-%m-%d %H:%M") if v.date else ""
            cells = [f"v{v.version:04d}", date_str, v.user or "", v.comment or ""]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 0:
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                item.setData(Qt.ItemDataRole.UserRole, v)
                self._table.setItem(row, col, item)
        self._update_buttons()

    def _selected_version(self):
        rows = self._table.selectionModel().selectedRows() if self._table.selectionModel() else []
        if not rows:
            return None
        item = self._table.item(rows[0].row(), 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _update_buttons(self) -> None:
        self._open_btn.setEnabled(self._selected_version() is not None)

    def _open_selected_version(self, *_) -> None:
        v = self._selected_version()
        if v:
            self.openPathRequested.emit(v.path)

    def _emit_save(self) -> None:
        if self._entity:
            dept, task = self.current_dept_task()
            if dept and task:
                self.saveVersionRequested.emit(self._entity, dept, task)

    def _emit_publish(self) -> None:
        if self._entity:
            dept, task = self.current_dept_task()
            self.publishRequested.emit(self._entity, dept, task)

    def _open_folder(self) -> None:
        if self._entity:
            self.openPathRequested.emit(self._entity.path)

    def _open_folder_event(self, _event) -> None:
        self._open_folder()

    def _set_enabled(self, on: bool) -> None:
        for w in (self._dept, self._task, self._table, self._open_btn,
                  self._save_btn, self._folder_btn, self._publish_btn):
            w.setEnabled(on)
        if on:
            self._update_buttons()


def _separator() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setStyleSheet(f"background: {Palette.BORDER}; max-height: 1px; border: 0;")
    return line
