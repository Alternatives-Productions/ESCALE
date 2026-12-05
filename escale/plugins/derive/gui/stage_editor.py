"""The Stage manager's field in the parameter panel, like Houdini's Stage
Manager: the scene the node builds as a tree you edit by hand.

- **Right-click a prim**: Rename…, Move to…, New prim inside…, Remove.
  Right-click empty space: New prim at the top.
- **Drag a prim onto another** to put it inside; onto empty space to move
  it to the top. (Dragged onto a prim field of another node, it gives its
  path, like the scene graph.)
- Under the tree, the **edits** in the order they apply, each with a
  cross to drop it. Switched-off prims (removed, or the old place of a
  moved one) are not listed; the scene graph still shows them greyed.

The widget never cooks: it emits the new edit list (``changed``) and the
page cooks; the panel then hands it the new tree (:meth:`set_rows`).
"""

from __future__ import annotations

from qtpy.QtCore import Qt, QTimer, Signal
from qtpy.QtGui import QColor
from qtpy.QtWidgets import (QFrame, QHBoxLayout, QMenu, QPushButton, QTreeWidget,
                            QTreeWidgetItem, QVBoxLayout, QWidget)

from escale.gui import icons, theme
from escale.gui.dialogs import Modal, PillRow, field, line_edit, mark_state
from escale.gui.widgets import btn, clear_layout, label

from .panels import ROLE, PrimTree, _prim_icon, _tree

PRIM_TYPES = ("Xform", "Scope")


class TextPrompt(Modal):
    """Ask for one name or path (and, for a new prim, its type)."""

    def __init__(self, parent, title: str, what: str, text: str = "", hint: str = "",
                 types: bool = False, check=None):
        super().__init__(parent, title, "STAGE MANAGER")
        self.value, self.kind = "", PRIM_TYPES[0]
        self._check = check
        self.edit = line_edit(mono=True, text=text)
        self.edit.returnPressed.connect(self._ok)
        self.body.addWidget(field(what, self.edit, hint))
        self.types = None
        if types:
            self.types = PillRow([(t, t, None) for t in PRIM_TYPES], PRIM_TYPES[0], mono=True)
            self.body.addWidget(field("Type", self.types, "Xform can move · Scope is a folder"))
        self.error = label("", "small")
        self.error.setStyleSheet(f"color: {theme.DANGER};")
        self.body.addWidget(self.error)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        go = btn("OK", accent=True)
        go.clicked.connect(self._ok)
        self.foot.addWidget(go)
        self.edit.setFocus()
        self.edit.selectAll()

    def _ok(self) -> None:
        text = self.edit.text().strip()
        why = self._check(text) if self._check else ("" if text else "empty")
        if why:
            mark_state(self.edit, "invalid")
            self.error.setText(why)
            return
        self.value = text
        self.kind = self.types.value() if self.types is not None else ""
        self.accept()


def _valid_name(text: str) -> str:
    from pxr import Tf
    return "" if Tf.IsValidIdentifier(text) else "letters, digits and _ only, not starting with a digit"


def _valid_path(text: str) -> str:
    from pxr import Sdf
    if text == "/":
        return ""
    if not text.startswith("/") or not Sdf.Path.IsValidPathString(text) \
            or not Sdf.Path(text).IsPrimPath():
        return "a prim path, like /assets/crate"
    return ""


def describe(edit: dict) -> str:
    """One edit as a line: ``rename /a/b -> c``."""
    op, path, to = edit.get("op", "?"), edit.get("path", ""), edit.get("to", "")
    if op == "create":
        return f"create {path} ({edit.get('type') or 'Xform'})"
    if op == "remove":
        return f"remove {path}"
    return f"{op} {path} -> {to}"


class _EditTree(PrimTree):
    """The tree: prims drag onto each other (reparent) or onto prim fields."""

    moved = Signal(str, str)          # prim path, new parent path ("/" = the top)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragDropMode(QTreeWidget.DragDropMode.DragDrop)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(True)

    @staticmethod
    def _path_of(event) -> str:
        mime = event.mimeData()
        text = mime.text().strip() if mime is not None and mime.hasText() else ""
        return text if text.startswith("/") else ""

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._path_of(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._path_of(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        # never super(): the tree is redrawn from the cooked stage, not moved here
        src = self._path_of(event)
        if not src:
            event.ignore()
            return
        item = self.itemAt(event.position().toPoint())
        target = item.data(0, ROLE) if item is not None else "/"
        event.acceptProposedAction()
        if target and target != src and not target.startswith(src + "/") \
                and src.rsplit("/", 1)[0] != (target if target != "/" else ""):
            QTimer.singleShot(0, lambda: self.moved.emit(src, target))


class StageEditor(QFrame):
    """The field: the tree, then the edit list. ``changed(list)`` carries
    the whole new edit list."""

    changed = Signal(object)

    def __init__(self, edits, parent=None):
        super().__init__(parent)
        self._edits = [dict(e) for e in (edits or [])]
        self._expanded: set[str] = set()
        self._seen: set[str] = set()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.note = label("", "faint small")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.tree = _tree("dvStageTree", ["PRIM", "TYPE"], cls=_EditTree)
        self.tree.setColumnWidth(0, 190)
        self.tree.setMinimumHeight(240)
        self.tree.setStyleSheet(self.tree.styleSheet() +
                                f"#dvStageTree {{ border: 1px solid {theme.LINE};"
                                f"border-radius: {theme.RADIUS}px; background: {theme.BG}; }}")
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.moved.connect(lambda src, dst: self._add({"op": "move", "path": src, "to": dst}))
        self.tree.itemExpanded.connect(lambda it: self._expanded.add(it.data(0, ROLE)))
        self.tree.itemCollapsed.connect(lambda it: self._expanded.discard(it.data(0, ROLE)))
        lay.addWidget(self.tree)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(4)
        lay.addLayout(self.list_box)
        self._fill_list()

    # -- the tree --------------------------------------------------------------

    def set_rows(self, rows, note: str = "") -> None:
        """Show *rows* (``scene.PrimRow``; None = nothing to show)."""
        self.note.setText(note or ("" if rows else
                                   "Empty: right-click to create a prim, or wire a stage in."))
        self.note.setVisible(bool(self.note.text()))
        self.tree.clear()
        items: dict[str, QTreeWidgetItem] = {}
        for r in rows or []:
            if not r.active:              # removed or moved away: gone, as in Houdini
                continue
            parent = items.get(r.path.rsplit("/", 1)[0] or "/")
            item = QTreeWidgetItem([r.name, r.type])
            item.setData(0, ROLE, r.path)
            item.setToolTip(0, r.path)
            color = theme.INK if r.active else theme.FAINT
            item.setForeground(0, QColor(color))
            item.setForeground(1, QColor(theme.MUTE if r.active else theme.FAINT))
            item.setIcon(0, icons.icon(_prim_icon(r), theme.MUTE if r.active else theme.FAINT, 14))
            (parent.addChild(item) if parent is not None else self.tree.addTopLevelItem(item))
            items[r.path] = item
        for path, item in items.items():
            if path not in self._seen:
                self._seen.add(path)
                if path.count("/") <= 2:
                    self._expanded.add(path)
            item.setExpanded(path in self._expanded)

    def _menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        path = item.data(0, ROLE) if item is not None else ""
        menu = QMenu(self)
        if path:
            menu.addAction("Rename…", lambda: self._rename(path))
            menu.addAction("Move to…", lambda: self._move_to(path))
            menu.addAction("New prim inside…", lambda: self._create(path))
            menu.addSeparator()
            menu.addAction("Remove (switch off)", lambda: self._add({"op": "remove",
                                                                     "path": path}))
        else:
            menu.addAction("New prim at the top…", lambda: self._create(""))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _rename(self, path: str) -> None:
        dlg = TextPrompt(self, "Rename prim", "New name", path.rsplit("/", 1)[-1],
                         hint=path, check=_valid_name)
        if dlg.exec() and dlg.value != path.rsplit("/", 1)[-1]:
            self._add({"op": "rename", "path": path, "to": dlg.value})

    def _move_to(self, path: str) -> None:
        dlg = TextPrompt(self, "Move prim", "Into (an existing prim, or / for the top)",
                         path.rsplit("/", 1)[0] or "/", hint=path, check=_valid_path)
        if dlg.exec():
            self._add({"op": "move", "path": path, "to": dlg.value})

    def _create(self, parent: str) -> None:
        dlg = TextPrompt(self, "New prim", "Name", "", hint=f"inside {parent or '/'}",
                         types=True, check=_valid_name)
        if dlg.exec():
            self._add({"op": "create", "path": f"{parent}/{dlg.value}", "type": dlg.kind})

    # -- the edit list -----------------------------------------------------------

    def edits(self) -> list:
        return [dict(e) for e in self._edits]

    def _fill_list(self) -> None:
        clear_layout(self.list_box)
        head = label(f"EDITS  {len(self._edits)}" if self._edits else "No edit yet", "faint small")
        self.list_box.addWidget(head)
        for i, edit in enumerate(self._edits):
            row = QWidget()
            row.setObjectName("dvEditRow")
            row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            row.setStyleSheet(f"#dvEditRow {{ background: {theme.PANEL2}; border-radius: {theme.RADIUS_SM}px; }}")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(8, 3, 4, 3)
            rl.setSpacing(6)
            rl.addWidget(label(str(i + 1), "faint small"))
            text = label(describe(edit), "small")
            text.setStyleSheet(f'font-family: "{theme.MONO}";')
            text.setWordWrap(True)
            rl.addWidget(text, 1)
            x = QPushButton()
            x.setIcon(icons.icon("x", theme.MUTE, 13))
            x.setFixedSize(24, 24)
            x.setToolTip("Drop this edit")
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            x.setStyleSheet(f"QPushButton {{ background: transparent; border: none;"
                            f"border-radius: {theme.RADIUS_SM}px; }} QPushButton:hover {{ background:"
                            f" {theme.HOVER}; }}")
            x.clicked.connect(lambda _=False, k=i: self._drop(k))
            rl.addWidget(x)
            self.list_box.addWidget(row)

    def _add(self, edit: dict) -> None:
        self._edits.append(edit)
        self._commit()

    def _drop(self, i: int) -> None:
        del self._edits[i]
        self._commit()

    def _commit(self) -> None:
        QTimer.singleShot(0, self._fill_list)     # never rebuild under the click
        self.changed.emit(self.edits())
