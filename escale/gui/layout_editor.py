"""The folder layout editor — a tree you can rename, add to and prune.

Used twice: in the New Project dialog (what will be scaffolded) and in
Settings → Project → Folder structure (the existing project — the main
window then applies the changes on disk through
:func:`escale.core.layout.apply`).

The tree is the layout dict of :mod:`escale.core.layout`: the folders
ESCALE relies on carry a role tag (renamable, not removable); everything
else is a free folder with a remove cross, and each group ends with an
*Add folder* row. Names are edited inline; :meth:`layout` returns the
current dict and :meth:`problems` what is wrong with it.
"""

from __future__ import annotations

import copy
import logging

from qtpy.QtCore import Qt, QTimer, Signal
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from escale.core import layout as core_layout
from escale.core.config import ROLE_HINT, ROLE_PLACE
from escale.gui import icons, theme
from escale.gui.widgets import ElidedLabel, IconButton, Tag, clear_layout, label, set_cls

log = logging.getLogger(__name__)

_ROLE_COLOR = "#5B8DEF"
_ROW_H = 30


class _Row(QWidget):
    """One folder line: indent, icon, name field, role tag, remove cross."""

    renamed = Signal(str)
    removed = Signal()

    def __init__(self, depth: int, name: str, role: str | None = None,
                 removable: bool = True, editable: bool = True,
                 hint: str = "", tag_text: str | None = None, parent=None):
        super().__init__(parent)
        self.setFixedHeight(_ROW_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6 + depth * 18, 0, 6, 0)
        lay.setSpacing(8)
        ico = QLabel()
        ico.setFixedSize(16, 16)
        ico.setPixmap(icons.icon_pixmap("folder", theme.BLUE if role else theme.FAINT, 14))
        lay.addWidget(ico)
        if editable:
            self.edit = QLineEdit(name)
            set_cls(self.edit, "mono sm")
            self.edit.setFixedHeight(26)
            self.edit.setPlaceholderText("folder name")
            self.edit.textChanged.connect(self._changed)
            lay.addWidget(self.edit, 1)
        else:
            self.edit = None
            text = label(name)
            text.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; color: {theme.INK};')
            lay.addWidget(text, 1)
        if tag_text is not None:
            lay.addWidget(Tag(tag_text, _ROLE_COLOR if role else theme.FAINT, mono=True))
        if hint:
            h = label(hint, "faint small")
            h.setStyleSheet(f"color: {theme.FAINT}; font-size: {theme.FS_XS}px;")
            lay.addWidget(h)
        if removable:
            x = IconButton("x", 13)
            x.setFixedSize(24, 24)
            x.setToolTip("Remove this folder from the layout")
            x.clicked.connect(self.removed.emit)
            lay.addWidget(x)
        else:
            spacer = QWidget()
            spacer.setFixedSize(24, 24)
            lay.addWidget(spacer)

    def _changed(self, text: str) -> None:
        bad = not core_layout.valid_name(text.strip())
        self.edit.setProperty("state", "invalid" if bad else "")
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)
        self.renamed.emit(text.strip())


class _AddRow(QPushButton):
    """The dotted '+ Add folder' line closing a group."""

    def __init__(self, depth: int, text: str = "Add folder", parent=None):
        super().__init__(f"  {text}", parent)
        self.setIcon(icons.icon("plus", theme.MUTE, 13))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(26)
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px dashed {theme.LINE2};"
            f"border-radius: {theme.RADIUS_SM}px; color: {theme.MUTE}; font-size: {theme.FS_SM}px; text-align: left;"
            f"padding: 0 10px; margin-left: {6 + depth * 18}px; }}"
            f"QPushButton:hover {{ color: {theme.INK}; border-color: {theme.MUTE}; }}")


class LayoutEditor(QFrame):
    """Edit a folder layout in place. ``changed`` fires on every edit."""

    changed = Signal()

    def __init__(self, layout: dict | None = None, project_name: str = "project",
                 parent=None):
        super().__init__(parent)
        self.setObjectName("scaffold")
        self.setStyleSheet(
            f"#scaffold {{ background: {theme.BG}; border: 1px solid {theme.LINE};"
            f"border-radius: {theme.RADIUS}px; }}")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(10, 10, 10, 10)
        self._lay.setSpacing(2)
        self._project_name = project_name
        self._data: dict = {}
        self.set_layout(layout or core_layout.default_layout())

    # -- data ----------------------------------------------------------------

    def current(self) -> dict:
        """The layout as currently edited (a copy, normalized). Not named
        ``layout()``: that is Qt's own method on every widget."""
        return core_layout.renamed_roles(self._base, self._data)

    def problems(self) -> list[str]:
        return core_layout.validate(self.current())

    def set_layout(self, layout: dict) -> None:
        self._base = core_layout.layout_of(layout)     # role names as loaded
        self._data = copy.deepcopy(self._base)
        self._rebuild()

    def set_project_name(self, name: str) -> None:
        self._project_name = name or "project"
        if self._root_label is not None:
            self._root_label.setText(f"{self._project_name}/")

    # -- building ------------------------------------------------------------

    def _rebuild(self, focus: str | None = None) -> None:
        clear_layout(self._lay)
        self._root_label = None
        d = self._data
        folders = d["folders"]
        self._root_label = label(f"{self._project_name}/")
        self._root_label.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; font-weight: 700; color: {theme.INK};')
        head = QHBoxLayout()
        head.setContentsMargins(6, 0, 6, 4)
        head.addWidget(self._root_label)
        head.addSpacing(12)
        legend = ElidedLabel("blue tag = a folder ESCALE relies on (rename it, keep it)",
                             "faint small")
        legend.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(legend, 1)
        self._lay.addLayout(head)

        role_of = {v: k for k, v in folders.items()}
        # top-level folders, in order
        for i, name in enumerate(d["folder_hierarchy"]):
            role = role_of.get(name) if ROLE_PLACE.get(role_of.get(name, ""), "") == "root" else None
            self._folder_row(1, name, role, ("folder_hierarchy", i))
            if role == "pipeline":
                for j, sub in enumerate(d["pipeline_subfolders"]):
                    self._folder_row(2, sub, None, ("pipeline_subfolders", j))
                self._add_row(2, "pipeline_subfolders")
            elif role == "production":
                for j, sub in enumerate(d["production_subfolders"]):
                    sub_role = role_of.get(sub) if ROLE_PLACE.get(role_of.get(sub, ""), "") == "production" else None
                    self._folder_row(2, sub, sub_role, ("production_subfolders", j))
                    if sub_role == "assets":
                        for code, cat in d["asset_category_folders"].items():
                            self._category_row(3, code, cat)
                    elif sub_role == "shots":
                        self._info_row(3, "sq0010/sq0010_sh0010/  (one folder per sequence)")
                self._add_row(2, "production_subfolders")
        self._add_row(1, "folder_hierarchy")

        # what every asset / shot gets
        gap = QWidget()
        gap.setFixedHeight(8)
        self._lay.addWidget(gap)
        ent = label("each asset / shot/")
        ent.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; font-weight: 700; color: {theme.INK};')
        ent.setContentsMargins(6, 0, 0, 2)
        self._lay.addWidget(ent)
        for i, name in enumerate(d["entity_subfolders"]):
            role = role_of.get(name) if ROLE_PLACE.get(role_of.get(name, ""), "") in ("entity", "asset") else None
            self._folder_row(1, name, role, ("entity_subfolders", i))
        self._add_row(1, "entity_subfolders")
        if focus:
            # the new folder's field, so its placeholder name can be typed over
            for i in range(self._lay.count() - 1, -1, -1):
                w = self._lay.itemAt(i).widget()
                if isinstance(w, _Row) and w.edit is not None and w.edit.text() == focus:
                    w.edit.setFocus()
                    w.edit.selectAll()
                    break

    def _folder_row(self, depth: int, name: str, role: str | None, at: tuple) -> None:
        hint = ROLE_HINT.get(role, "") if role else ""
        row = _Row(depth, name, role=role, removable=role is None,
                   tag_text=role, hint=hint)
        row.renamed.connect(lambda text, r=role, a=at: self._rename(r, a, text))
        row.removed.connect(lambda a=at: self._remove(a))
        self._lay.addWidget(row)

    def _category_row(self, depth: int, code: str, name: str) -> None:
        row = _Row(depth, name, role=None, removable=False, tag_text=code,
                   hint="category")
        row.renamed.connect(lambda text, c=code: self._rename_category(c, text))
        self._lay.addWidget(row)

    def _info_row(self, depth: int, text: str) -> None:
        row = label(text, "faint small")
        row.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px; color: {theme.FAINT};')
        row.setContentsMargins(6 + depth * 18 + 24, 0, 0, 0)
        row.setFixedHeight(22)
        self._lay.addWidget(row)

    def _add_row(self, depth: int, key: str) -> None:
        add = _AddRow(depth)
        add.clicked.connect(lambda *_, k=key: self._add(k))
        self._lay.addWidget(add)

    # -- edits -------------------------------------------------------------------

    def _rename(self, role: str | None, at: tuple, text: str) -> None:
        key, index = at
        if role:
            self._data["folders"][role] = text
        self._data[key][index] = text     # the list entry follows the role's name
        self.changed.emit()

    def _rename_category(self, code: str, text: str) -> None:
        self._data["asset_category_folders"][code] = text
        self.changed.emit()

    def _remove(self, at: tuple) -> None:
        key, index = at
        log.debug("layout: remove %s[%d] = %s", key, index, self._data[key][index])
        del self._data[key][index]
        # the cross that fired this is still in its own handler: rebuild later
        QTimer.singleShot(0, self._rebuild)
        self.changed.emit()

    def _add(self, key: str) -> None:
        names = self._data[key]
        base = "newFolder"
        name, n = base, 1
        while name in names:
            n += 1
            name = f"{base}{n}"
        names.append(name)
        log.debug("layout: add %s to %s", name, key)
        QTimer.singleShot(0, lambda: self._rebuild(focus=name))
        self.changed.emit()
