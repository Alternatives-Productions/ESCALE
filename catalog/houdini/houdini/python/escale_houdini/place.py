"""The *Save As in ESCALE* window — pick where a scene goes.

Three columns, left to right: the asset or shot (searchable, grouped by
category or sequence), its department (the ones it has, then the ones of
the project's plan), the task (the ones the department has, or a new name).
Under them: the step, a comment, and the name the scene will get.

Qt only, like the Browser it borrows its look and its sizing from — so it
opens, and is tested, outside Houdini.
"""

from __future__ import annotations

from pathlib import Path

from . import browser, library
from .browser import QtGui, QtWidgets, Qt, _ROLE, _label

_last_size = None              # what the artist resized it to, for the session


class PlacePicker(QtWidgets.QDialog):
    """``on_pick({"entity", "department", "task", "step", "comment"})`` is
    called when the artist presses Save. *current* (``{"entity": id,
    "department", "task"}``) is selected to start with — the place the scene
    is already in, when it is in one."""

    def __init__(self, project, extension: str = ".hip", on_pick=None, current=None,
                 title="Save As in ESCALE", parent=None):
        super().__init__(parent)
        self.setObjectName("escaleBrowser")          # the Browser's style
        self.setWindowTitle(title)
        self.setWindowFlags(self.windowFlags() | Qt.Tool)
        self.scale = browser.ui_scale()
        self.setStyleSheet(browser.stylesheet(self.scale))
        self.setSizeGripEnabled(True)
        self.project = project
        self.extension = extension
        self.on_pick = on_pick
        self.kind = "asset"
        self._entity = None
        self.plan = None
        self._build()
        self._restore(current or {})
        self._place()

    # -- size (as the Browser) ----------------------------------------------

    def _px(self, n: int) -> int:
        return max(1, int(round(n * self.scale)))

    def _place(self) -> None:
        try:
            parent = self.parentWidget()
            screen = parent.screen() if parent is not None else None
            rect = (screen or QtWidgets.QApplication.primaryScreen()).availableGeometry()
        except Exception:
            rect = None
        available = (rect.width(), rect.height()) if rect is not None else None
        w, h = _last_size or browser.window_size(self.scale * 0.9, available)
        if available is not None:
            w, h = min(w, available[0]), min(h, available[1])
        self.setMinimumSize(min(self._px(720), w), min(self._px(440), h))
        self.resize(w, h)
        if rect is not None:
            self.move(rect.x() + (rect.width() - w) // 2, rect.y() + (rect.height() - h) // 2)

    def done(self, result) -> None:
        global _last_size
        _last_size = (self.width(), self.height())
        super().done(result)

    # -- layout -------------------------------------------------------------

    def _build(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(self._px(16), self._px(14), self._px(16), self._px(14))
        root.setSpacing(self._px(10))

        top = QtWidgets.QHBoxLayout()
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(_label("SAVE AS IN ESCALE", "eyebrow"))
        titles.addWidget(_label(self.project.name or Path(str(self.project.root)).name,
                                "title"))
        top.addLayout(titles)
        top.addStretch(1)
        self.kind_buttons = {}
        for kind, text in (("asset", "Assets"), ("shot", "Shots")):
            button = QtWidgets.QPushButton(text)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setChecked(kind == self.kind)
            button.clicked.connect(lambda _=False, k=kind: self.set_kind(k))
            self.kind_buttons[kind] = button
            top.addWidget(button)
        root.addLayout(top)

        columns = QtWidgets.QHBoxLayout()
        columns.setSpacing(self._px(10))
        left = QtWidgets.QVBoxLayout()
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search...")
        self.search.textChanged.connect(lambda *_: self._fill_entities())
        left.addWidget(self.search)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.currentItemChanged.connect(lambda *_: self._entity_changed())
        left.addWidget(self.tree, 1)
        columns.addLayout(left, 5)

        middle = QtWidgets.QVBoxLayout()
        middle.addWidget(_label("DEPARTMENT", "head"))
        self.dept_list = QtWidgets.QListWidget()
        self.dept_list.currentRowChanged.connect(lambda *_: self._dept_changed())
        middle.addWidget(self.dept_list, 1)
        columns.addLayout(middle, 3)

        right = QtWidgets.QVBoxLayout()
        right.addWidget(_label("TASK", "head"))
        self.task_list = QtWidgets.QListWidget()
        self.task_list.currentRowChanged.connect(lambda *_: self._task_picked())
        right.addWidget(self.task_list, 1)
        self.task_edit = QtWidgets.QLineEdit()
        self.task_edit.setPlaceholderText("or a new task (camelCase)")
        self.task_edit.textChanged.connect(lambda *_: self._sync())
        right.addWidget(self.task_edit)
        columns.addLayout(right, 3)
        root.addLayout(columns, 1)

        options = QtWidgets.QHBoxLayout()
        options.setSpacing(self._px(10))
        self.step = QtWidgets.QComboBox()
        self.step.addItem("Minor - the next file of the take", "minor")
        self.step.addItem("Major - a new take", "major")
        self.step.currentIndexChanged.connect(lambda *_: self._sync())
        options.addWidget(self.step)
        self.comment = QtWidgets.QLineEdit()
        self.comment.setPlaceholderText("Comment - what this version is (optional)")
        options.addWidget(self.comment, 1)
        root.addLayout(options)

        bottom = QtWidgets.QHBoxLayout()
        self.summary = _label("Pick an asset or a shot, a department and a task", "summary")
        self.summary.setWordWrap(True)
        bottom.addWidget(self.summary, 1)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        self.ok = QtWidgets.QPushButton("Save here")
        self.ok.setObjectName("primary")
        self.ok.setDefault(True)
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept_pick)
        bottom.addWidget(self.ok)
        root.addLayout(bottom)

    # -- column 1: the asset or shot -----------------------------------------

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        for name, button in self.kind_buttons.items():
            button.setChecked(name == kind)
        self._fill_entities()

    def _fill_entities(self, select: str = "") -> None:
        needle = self.search.text().strip().lower()
        keep = select or (library.entity_id(self._entity) if self._entity else "")
        self.tree.blockSignals(True)
        self.tree.clear()
        chosen = None
        for group, members in library.entities(self.project, self.kind):
            shown = [e for e in members
                     if not needle or needle in e.full_name.lower()
                     or needle in str(group).lower()]
            if not shown:
                continue
            parent = QtWidgets.QTreeWidgetItem([f"{group}  ({len(shown)})"])
            parent.setFlags(Qt.ItemIsEnabled)
            parent.setForeground(0, QtGui.QBrush(QtGui.QColor(browser.MUTE)))
            self.tree.addTopLevelItem(parent)
            parent.setExpanded(True)
            for entity in shown:
                item = QtWidgets.QTreeWidgetItem([entity.full_name])
                item.setData(0, _ROLE, entity)
                parent.addChild(item)
                if library.entity_id(entity) == keep:
                    chosen = item
        self.tree.blockSignals(False)
        if self.tree.topLevelItemCount() == 0:
            empty = QtWidgets.QTreeWidgetItem(
                ["Nothing matches" if needle else f"No {self.kind} in this project"])
            empty.setFlags(Qt.NoItemFlags)
            self.tree.addTopLevelItem(empty)
        if chosen is not None:
            self.tree.setCurrentItem(chosen)
        self._entity_changed()

    def _entity_changed(self, department: str = "", task: str = "") -> None:
        item = self.tree.currentItem()
        self._entity = item.data(0, _ROLE) if item is not None else None
        self.dept_list.blockSignals(True)
        self.dept_list.clear()
        row = -1
        if self._entity is not None:
            for i, (name, exists) in enumerate(library.departments_for(self._entity)):
                entry = QtWidgets.QListWidgetItem(name if exists else f"{name}   (new)")
                entry.setData(_ROLE, name)
                if not exists:
                    entry.setForeground(QtGui.QBrush(QtGui.QColor(browser.MUTE)))
                self.dept_list.addItem(entry)
                if name == department:
                    row = i
        self.dept_list.blockSignals(False)
        if row >= 0:
            self.dept_list.setCurrentRow(row)
        self._dept_changed(task)

    # -- columns 2 and 3 -------------------------------------------------------

    def department(self) -> str:
        item = self.dept_list.currentItem()
        return str(item.data(_ROLE)) if item is not None else ""

    def task(self) -> str:
        typed = self.task_edit.text().strip()
        if typed:
            return typed
        item = self.task_list.currentItem()
        return str(item.data(_ROLE)) if item is not None else ""

    def _dept_changed(self, task: str = "") -> None:
        self.task_list.blockSignals(True)
        self.task_list.clear()
        department = self.department()
        if self._entity is not None and department:
            for name in library.tasks_for(self._entity, department):
                entry = QtWidgets.QListWidgetItem(name)
                entry.setData(_ROLE, name)
                self.task_list.addItem(entry)
        self.task_list.blockSignals(False)
        if self.task_list.count():
            rows = [self.task_list.item(i).data(_ROLE) for i in range(self.task_list.count())]
            self.task_list.setCurrentRow(rows.index(task) if task in rows else 0)
        self._sync()

    def _task_picked(self) -> None:
        if self.task_edit.text():
            self.task_edit.blockSignals(True)
            self.task_edit.clear()                    # a pick replaces what was typed
            self.task_edit.blockSignals(False)
        self._sync()

    # -- the result -------------------------------------------------------------

    def _sync(self) -> None:
        self.plan = None
        if self._entity is None:
            self.summary.setText("Pick an asset or a shot, a department and a task")
        else:
            try:
                self.plan = library.plan_scene(self._entity, self.department(), self.task(),
                                               self.extension, self.step.currentData())
                self.summary.setText(f"Saves as  {self.plan['name']}")
            except library.LibraryError as exc:
                self.summary.setText(str(exc))
        self.ok.setEnabled(self.plan is not None)

    def _restore(self, current: dict) -> None:
        ident = str(current.get("entity", "") or "")
        if ident:
            try:
                entity = library.entity_from_id(self.project, ident)
                self.kind = library.kind_of(entity)
                for name, button in self.kind_buttons.items():
                    button.setChecked(name == self.kind)
            except library.LibraryError:
                ident = ""
        self._fill_entities(select=ident)
        if ident and self._entity is not None:
            self._entity_changed(str(current.get("department", "") or ""),
                                 str(current.get("task", "") or ""))

    def pick(self) -> dict | None:
        if self.plan is None or self._entity is None:
            return None
        return {"entity": self._entity, "department": self.department(), "task": self.task(),
                "step": self.step.currentData(), "comment": self.comment.text().strip()}

    def accept_pick(self) -> None:
        picked = self.pick()
        if picked is None:
            return
        self.accept()
        if self.on_pick is not None:
            self.on_pick(picked)
