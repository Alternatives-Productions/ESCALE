"""The bottom pane: what the selected node builds.

Three tabs, like the panes under a Solaris network:

- **Scene graph** — the prims of the composed stage at the node (type,
  kind, purpose, switched off, instanced, arcs), drawn from
  :func:`..scene.prim_rows`. Right-click or double-click a prim to copy its
  path into the clipboard (for the Path fields of the Prim nodes).
- **Layer stack** — the layers composing it, strongest first, each named
  after the publish or the node it comes from (:func:`..session.layer_stack`).
- **Messages** — errors, warnings and notes of the last cook; click one to
  select its node.
"""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtGui import QColor, QFont
from qtpy.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMenu, QStackedWidget, QTreeWidget,
                            QTreeWidgetItem, QVBoxLayout, QWidget)

from escale.gui import icons, theme
from escale.gui.widgets import ChipRow, clear_layout, label

from .canvas import CATEGORY_HUES

_GEOMETRY = {"Mesh", "Cube", "Sphere", "Cylinder", "Cone", "Capsule", "Plane",
             "BasisCurves", "NurbsCurves", "Points", "NurbsPatch", "HermiteCurves"}
KIND_COLORS = {"component": CATEGORY_HUES["Package"], "assembly": CATEGORY_HUES["Layer"],
               "group": CATEGORY_HUES["Layer"], "subcomponent": theme.MUTE}
ROLE = Qt.ItemDataRole.UserRole
LEVEL_COLORS = {"error": theme.RED, "warning": theme.WARN, "info": theme.MUTE}
ARC_COLORS = {"root": theme.INK, "sublayer": CATEGORY_HUES["Layer"],
              "reference": CATEGORY_HUES["Import"]}


def notice(icon_name: str, text: str, title: str = "", width: int = 380) -> QWidget:
    """A centered icon + title + wrapped message. (EmptyState centers its
    message with an alignment flag, which makes Qt squeeze a wrapped label
    to one line's height; here the label gets its real wrapped height.)"""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(24, 18, 24, 18)
    lay.setSpacing(10)
    lay.addStretch(1)
    ico = QLabel()
    ico.setPixmap(icons.icon_pixmap(icon_name, theme.FAINT, 24))
    ico.setFixedSize(52, 52)
    ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
    ico.setStyleSheet(f"background: {theme.PANEL2}; border-radius: 13px;")
    lay.addWidget(ico, 0, Qt.AlignmentFlag.AlignHCenter)
    if title:
        t = label(title)
        t.setStyleSheet("font-size: 18px; font-weight: 800;")
        lay.addWidget(t, 0, Qt.AlignmentFlag.AlignHCenter)
    msg = label(text, "dim")
    msg.setWordWrap(True)
    msg.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    msg.setFixedWidth(width)
    msg.setMinimumHeight(msg.heightForWidth(width))
    lay.addWidget(msg, 0, Qt.AlignmentFlag.AlignHCenter)
    box.extra = lay                       # callers add buttons under the message
    return box


def _tree(name: str, headers: list[str], decorated: bool = True) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setObjectName(name)
    tree.setHeaderLabels(headers)
    tree.setRootIsDecorated(decorated)
    tree.setUniformRowHeights(True)
    tree.setIndentation(16)
    tree.setAllColumnsShowFocus(True)
    tree.setFrameShape(QTreeWidget.Shape.NoFrame)
    tree.header().setStretchLastSection(True)
    tree.header().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    tree.setStyleSheet(
        f"#{name} {{ background: {theme.PANEL}; border: none; font-size: 12.5px;"
        f"alternate-background-color: {theme.PANEL}; }}"
        f"#{name}::item {{ height: 24px; color: {theme.INK}; border: none; padding-right: 8px; }}"
        f"#{name}::item:hover {{ background: {theme.HOVER}; }}"
        f"#{name}::item:selected {{ background: {theme.RED_SOFT}; color: {theme.INK}; }}"
        f"#{name} QHeaderView::section {{ background: {theme.PANEL2}; color: {theme.FAINT};"
        f"border: none; border-bottom: 1px solid {theme.LINE}; padding: 5px 8px;"
        f"font-size: 10.5px; font-weight: 700; }}")
    return tree


def _mono() -> QFont:
    f = QFont(theme.MONO)
    f.setPixelSize(12)
    return f


def _prim_icon(row) -> str:
    if row.type in _GEOMETRY:
        return "cube"
    if row.type == "Material" or row.type == "Shader":
        return "image"
    if row.type == "Camera":
        return "film"
    if row.type.endswith("Light"):
        return "sun"
    return "folder"


class BottomPane(QWidget):
    """Tabs + the three views. The page calls :meth:`show_node` after every
    cook and selection change."""

    node_clicked = Signal(str)
    copied = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("dvBottom")
        self.setStyleSheet(f"#dvBottom {{ background: {theme.PANEL};"
                           f"border-top: 1px solid {theme.LINE}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QWidget()
        head.setFixedHeight(44)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(14, 6, 14, 6)
        hl.setSpacing(12)
        self._tabs_host = QHBoxLayout()
        hl.addLayout(self._tabs_host)
        self.at = label("", "faint small")
        hl.addWidget(self.at)
        hl.addStretch(1)
        self.headline = label("", "dim small")
        self.headline.setMaximumWidth(560)
        self.headline.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hl.addWidget(self.headline)
        lay.addWidget(head)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        self.prims = _tree("dvPrims", ["PRIM", "TYPE", "KIND", "PURPOSE", "FLAGS"])
        for col, w in enumerate((300, 110, 110, 90)):
            self.prims.setColumnWidth(col, w)
        self.prims.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.prims.customContextMenuRequested.connect(self._prim_menu)
        self.prims.itemDoubleClicked.connect(lambda item, _c: self._copy(item))
        self.prims.itemExpanded.connect(lambda item: self._expanded.add(item.data(0, ROLE)))
        self.prims.itemCollapsed.connect(lambda item: self._expanded.discard(item.data(0, ROLE)))
        self._prim_host = QStackedWidget()
        self._prim_empty = QWidget()
        QVBoxLayout(self._prim_empty).setContentsMargins(0, 0, 0, 0)
        self._prim_host.addWidget(self.prims)
        self._prim_host.addWidget(self._prim_empty)
        self.stack.addWidget(self._prim_host)

        self.layers = _tree("dvLayers", ["LAYER", "ARC", "FILE"])
        self.layers.setColumnWidth(0, 340)
        self.layers.setColumnWidth(1, 90)
        self.stack.addWidget(self.layers)

        self.msgs = _tree("dvMsgs", ["LEVEL", "NODE", "MESSAGE"], decorated=False)
        self.msgs.setColumnWidth(0, 80)
        self.msgs.setColumnWidth(1, 140)
        self.msgs.itemClicked.connect(self._msg_clicked)
        self.stack.addWidget(self.msgs)

        self.tab = "prims"
        self._expanded: set[str] = set()
        self._seen: set[str] = set()
        self._counts = {"prims": 0, "layers": 0, "msgs": 0}
        self._render_tabs()

    # tabs

    def _render_tabs(self) -> None:
        clear_layout(self._tabs_host)
        c = self._counts
        msgs = "Messages" + (f"  {c['msgs']}" if c["msgs"] else "")
        chips = ChipRow([("prims", "Scene graph", c["prims"]),
                         ("layers", "Layer stack", c["layers"]),
                         ("msgs", msgs, None)], self.tab)
        chips.changed.connect(self.set_tab)
        self._tabs_host.addWidget(chips)
        self.stack.setCurrentIndex({"prims": 0, "layers": 1, "msgs": 2}[self.tab])

    def set_tab(self, tab: str) -> None:
        self.tab = tab
        self._render_tabs()

    # content

    def show_node(self, name: str | None, report, rows, opaque: bool, stack_rows,
                  messages: list) -> None:
        """Fill the three views. *rows* = prim rows at the node (None when it
        did not cook), *messages* = ``(level, node, text)``."""
        self.at.setText(f"at  {name}" if name else "")
        text = report.headline() if report else ""
        self.headline.setText(text if len(text) < 90 else text[:88] + "…")
        self.headline.setToolTip(text)
        color = theme.RED_HOVER if report is not None and report.errors else theme.MUTE
        self.headline.setStyleSheet(f"color: {color};")
        self._fill_prims(name, rows, opaque, report)
        self._fill_layers(stack_rows)
        self._fill_msgs(messages)
        self._counts = {"prims": len(rows or []), "layers": len(stack_rows),
                        "msgs": sum(1 for m in messages if m[0] in ("error", "warning"))}
        self._render_tabs()

    def _empty(self, icon: str, text: str) -> None:
        lay = self._prim_empty.layout()
        clear_layout(lay)
        lay.addWidget(notice(icon, text), 1)
        self._prim_host.setCurrentIndex(1)

    def _fill_prims(self, name, rows, opaque: bool, report) -> None:
        self.prims.clear()
        if name is None:
            self._empty("node", "Select a node to see the scene it builds.")
            return
        if rows is None:
            status = report.status(name) if report else ""
            if status == "blocked":
                self._empty("info", f"Waiting on {report.blocked.get(name)}, which failed.")
            elif status == "error":
                self._empty("info", report.errors.get(name, "This node failed."))
            else:
                self._empty("info", "Nothing to show.")
            return
        if opaque:
            self._empty("info", "An Alembic file: Houdini and Maya open it, but this USD "
                                "cannot show what is inside.")
            return
        if not rows:
            self._empty("layers", "This layer holds no prims yet.")
            return
        self._prim_host.setCurrentIndex(0)
        items: dict[str, QTreeWidgetItem] = {}
        mono = _mono()
        for r in rows:
            parent_path = r.path.rsplit("/", 1)[0] or "/"
            parent = items.get(parent_path)
            item = QTreeWidgetItem([r.name, r.type, r.kind, r.purpose, r.flags])
            item.setData(0, ROLE, r.path)
            item.setToolTip(0, r.path)
            color = QColor(theme.FAINT if not r.active else theme.INK)
            item.setForeground(0, color)
            item.setIcon(0, icons.icon(_prim_icon(r), theme.FAINT if not r.active
                                       else theme.MUTE, 14))
            for col in (1, 3, 4):
                item.setForeground(col, QColor(theme.MUTE if r.active else theme.FAINT))
            item.setFont(1, mono)
            if r.kind:
                item.setForeground(2, QColor(KIND_COLORS.get(r.kind, theme.MUTE)))
            (parent.addChild(item) if parent is not None else self.prims.addTopLevelItem(item))
            items[r.path] = item
        for path, item in items.items():
            if path not in self._seen:
                self._seen.add(path)
                if path.count("/") <= 3:
                    self._expanded.add(path)
            item.setExpanded(path in self._expanded)

    def _fill_layers(self, stack_rows) -> None:
        self.layers.clear()
        parents: list[QTreeWidgetItem] = []
        mono = _mono()
        for row in stack_rows:
            item = QTreeWidgetItem([row.label, row.arc, row.detail])
            item.setForeground(1, QColor(ARC_COLORS.get(row.arc, theme.MUTE)))
            item.setForeground(2, QColor(theme.MUTE))
            item.setFont(2, mono)
            item.setToolTip(2, row.detail)
            item.setIcon(0, icons.icon("layers" if row.arc != "reference" else "open",
                                       theme.MUTE, 14))
            depth = row.depth if row.arc != "reference" else 0
            del parents[depth:]
            if parents:
                parents[-1].addChild(item)
            else:
                self.layers.addTopLevelItem(item)
            parents.append(item)
        self.layers.expandAll()

    def _fill_msgs(self, messages) -> None:
        self.msgs.clear()
        for level, node, text in messages:
            item = QTreeWidgetItem([level, node, text])
            item.setForeground(0, QColor(LEVEL_COLORS.get(level, theme.MUTE)))
            item.setFont(1, _mono())
            item.setToolTip(2, text)
            item.setData(0, ROLE, node)
            self.msgs.addTopLevelItem(item)

    # actions

    def _copy(self, item) -> None:
        path = item.data(0, ROLE) if item is not None else None
        if path:
            QApplication.clipboard().setText(path)
            self.copied.emit(path)

    def _prim_menu(self, pos) -> None:
        item = self.prims.itemAt(pos)
        if item is None:
            return
        menu = QMenu(self)
        act = menu.addAction("Copy prim path")
        act.triggered.connect(lambda _=False, it=item: self._copy(it))
        menu.exec(self.prims.viewport().mapToGlobal(pos))

    def _msg_clicked(self, item, _col) -> None:
        node = item.data(0, ROLE)
        if node:
            self.node_clicked.emit(node)
