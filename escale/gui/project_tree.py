"""Left sidebar: a tree of Assets (by category) and Shots (by sequence)."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import QTreeWidget, QTreeWidgetItem

from escale.gui import icons
from escale.gui.theme import Palette, category_color

_ROLE = Qt.ItemDataRole.UserRole


class ProjectTree(QTreeWidget):
    """Emits high-level navigation requests for the content grid / detail panel."""

    assetsRequested = Signal(object)   # category code or None (= all)
    shotsRequested = Signal(object)    # sequence string or None (= all)
    entitySelected = Signal(object)    # Asset or Shot

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setColumnCount(1)
        self._project = None
        self.itemClicked.connect(self._on_clicked)

    def populate(self, project) -> None:
        self._project = project
        self.clear()
        if project is None:
            return

        cat_color = {k: category_color(k) for k in ("char", "prop", "env", "clus", "lib")}

        # ----- ASSETS -----
        assets_root = QTreeWidgetItem(self, ["ASSETS"])
        assets_root.setData(0, _ROLE, {"type": "assets_root"})
        assets_root.setIcon(0, icons.icon("asset", Palette.TEXT_DIM))
        _style_group(assets_root)

        assets = project.list_assets()
        by_cat: dict[str, list] = {}
        for a in assets:
            by_cat.setdefault(a.category, []).append(a)

        folders = project.config.get("asset_category_folders", {})
        for code in project.config.get("asset_categories", ["char", "prop", "env", "clus", "lib"]):
            items = by_cat.get(code, [])
            label = f"{folders.get(code, code)}  ({len(items)})"
            cat_item = QTreeWidgetItem(assets_root, [label])
            cat_item.setData(0, _ROLE, {"type": "category", "value": code})
            cat_item.setForeground(0, _qcolor(cat_color.get(code, Palette.TEXT_DIM)))
            for a in items:
                leaf = QTreeWidgetItem(cat_item, [a.name])
                leaf.setData(0, _ROLE, {"type": "entity", "entity": a})
        assets_root.setExpanded(True)

        # ----- SHOTS -----
        shots_root = QTreeWidgetItem(self, ["SHOTS"])
        shots_root.setData(0, _ROLE, {"type": "shots_root"})
        shots_root.setIcon(0, icons.icon("shot", Palette.TEXT_DIM))
        _style_group(shots_root)

        for seq in project.list_sequences():
            shots = project.list_shots(seq)
            seq_item = QTreeWidgetItem(shots_root, [f"{seq}  ({len(shots)})"])
            seq_item.setData(0, _ROLE, {"type": "sequence", "value": seq})
            seq_item.setForeground(0, _qcolor(category_color("shot")))
            for sh in shots:
                leaf = QTreeWidgetItem(seq_item, [sh.name])
                leaf.setData(0, _ROLE, {"type": "entity", "entity": sh})
        shots_root.setExpanded(True)

    def _on_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, _ROLE) or {}
        t = data.get("type")
        if t == "assets_root":
            self.assetsRequested.emit(None)
        elif t == "category":
            self.assetsRequested.emit(data["value"])
        elif t == "shots_root":
            self.shotsRequested.emit(None)
        elif t == "sequence":
            self.shotsRequested.emit(data["value"])
        elif t == "entity":
            self.entitySelected.emit(data["entity"])


def _style_group(item: QTreeWidgetItem) -> None:
    f = item.font(0)
    f.setBold(True)
    f.setPointSizeF(f.pointSizeF() + 0.5)
    item.setFont(0, f)
    item.setForeground(0, _qcolor(Palette.TEXT_FAINT))


def _qcolor(hex_str: str):
    from qtpy.QtGui import QColor
    return QColor(hex_str)
