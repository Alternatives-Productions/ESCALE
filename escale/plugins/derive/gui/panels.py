"""The bottom pane: what the selected node builds.

Three tabs, like the panes under a Solaris network:

- **Scene graph** — the prims of the composed stage at the node (type,
  kind, purpose, switched off, instanced, arcs), drawn from
  :func:`..scene.prim_rows`. Right-click or double-click a prim to copy its
  path into the clipboard, or **drag** it onto a prim field of the parameter
  panel (Prim path, From, To…), which takes its path. Beside
  it, the **details** of the selected prim, like Solaris's Scene Graph
  Details (:func:`..scene.prim_details`): its metadata, then its
  attributes, primvars (with interpolation) and relationships, each with
  type and value; animated ones say so, schema fallbacks are greyed.
  When the node failed, both show its input instead (said in the header).
- **Layer stack** — the layers composing it, strongest first, each named
  after the publish or the node it comes from (:func:`..session.layer_stack`).
- **Messages** — errors, warnings and notes of the last cook; click one to
  select its node.
"""

from __future__ import annotations

from qtpy.QtCore import QMimeData, Qt, Signal
from qtpy.QtGui import QColor, QFont
from qtpy.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMenu, QSplitter,
                            QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from escale.gui import icons, theme
from escale.gui.widgets import ChipRow, clear_layout, label

from ..scene import prim_details
from .canvas import CATEGORY_HUES

_GEOMETRY = {"Mesh", "Cube", "Sphere", "Cylinder", "Cone", "Capsule", "Plane",
             "BasisCurves", "NurbsCurves", "Points", "NurbsPatch", "HermiteCurves"}
KIND_COLORS = {"component": CATEGORY_HUES["Package"], "assembly": CATEGORY_HUES["Layer"],
               "group": CATEGORY_HUES["Layer"], "subcomponent": theme.MUTE}
ROLE = Qt.ItemDataRole.UserRole
LEVEL_COLORS = {"error": theme.DANGER, "warning": theme.WARN, "info": theme.MUTE}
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
    ico.setStyleSheet(f"background: {theme.PANEL2}; border-radius: {theme.RADIUS_LG}px;")
    lay.addWidget(ico, 0, Qt.AlignmentFlag.AlignHCenter)
    if title:
        t = label(title)
        t.setStyleSheet(f"font-size: {theme.FS_LG}px; font-weight: 700;")
        lay.addWidget(t, 0, Qt.AlignmentFlag.AlignHCenter)
    msg = label(text, "dim")
    msg.setWordWrap(True)
    msg.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    msg.setFixedWidth(width)
    msg.setMinimumHeight(msg.heightForWidth(width))
    lay.addWidget(msg, 0, Qt.AlignmentFlag.AlignHCenter)
    box.extra = lay                       # callers add buttons under the message
    return box


PRIM_MIME = "text/plain"            # a dragged prim travels as its path


class PrimTree(QTreeWidget):
    """A tree of prims whose rows drag out as their path (plain text), so
    a prim dropped on a prim field fills it. Column 0 holds the path in
    ``UserRole``."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QTreeWidget.DragDropMode.DragOnly)

    def mimeData(self, items):  # noqa: N802 (Qt casing)
        mime = QMimeData()
        paths = [it.data(0, ROLE) for it in items if it.data(0, ROLE)]
        mime.setText(paths[0] if paths else "")
        return mime

    def mimeTypes(self):  # noqa: N802
        return [PRIM_MIME]


def _tree(name: str, headers: list[str], decorated: bool = True, cls=QTreeWidget) -> QTreeWidget:
    tree = cls()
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
        f"#{name} {{ background: {theme.PANEL}; border: none; font-size: {theme.FS_MD}px;"
        f"alternate-background-color: {theme.PANEL}; }}"
        f"#{name}::item {{ height: 24px; color: {theme.INK}; border: none; padding-right: 8px; }}"
        f"#{name}::item:hover {{ background: {theme.HOVER}; }}"
        f"#{name}::item:selected {{ background: {theme.SELECT}; color: {theme.INK}; }}"
        f"#{name} QHeaderView::section {{ background: {theme.PANEL2}; color: {theme.FAINT};"
        f"border: none; border-bottom: 1px solid {theme.LINE}; padding: 5px 8px;"
        f"font-size: {theme.FS_XS}px; font-weight: 700; }}")
    return tree


def _mono() -> QFont:
    f = QFont(theme.MONO)
    f.setPixelSize(theme.FS_SM)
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

        self.prims = _tree("dvPrims", ["PRIM", "TYPE", "KIND", "PURPOSE", "FLAGS"], cls=PrimTree)
        for col, w in enumerate((300, 110, 110, 90)):
            self.prims.setColumnWidth(col, w)
        self.prims.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.prims.customContextMenuRequested.connect(self._prim_menu)
        self.prims.itemDoubleClicked.connect(lambda item, _c: self._copy(item))
        self.prims.itemExpanded.connect(lambda item: self._expanded.add(item.data(0, ROLE)))
        self.prims.itemCollapsed.connect(lambda item: self._expanded.discard(item.data(0, ROLE)))
        self.prims.currentItemChanged.connect(lambda cur, _old: self._prim_selected(cur))
        # columns: property, value, type, info (as in Solaris, the value next to the name)
        self.details = _tree("dvDetails", ["PROPERTY", "VALUE", "TYPE", "INFO"])
        for col, w in enumerate((180, 260, 90)):
            self.details.setColumnWidth(col, w)
        self.details.setStyleSheet(self.details.styleSheet() +
                                   f"#dvDetails {{ border-left: 1px solid {theme.LINE}; }}")
        self.details.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.details.customContextMenuRequested.connect(self._detail_menu)
        self.scene_split = QSplitter(Qt.Orientation.Horizontal)
        self.scene_split.setHandleWidth(1)
        self.scene_split.setStyleSheet(f"QSplitter::handle {{ background: {theme.LINE}; }}")
        self.scene_split.addWidget(self.prims)
        self.scene_split.addWidget(self.details)
        self.scene_split.setStretchFactor(0, 5)
        self.scene_split.setStretchFactor(1, 6)
        self.scene_split.setCollapsible(0, False)
        self._stage = None
        self._sel_path = ""
        self._prim_host = QStackedWidget()
        self._prim_empty = QWidget()
        QVBoxLayout(self._prim_empty).setContentsMargins(0, 0, 0, 0)
        self._prim_host.addWidget(self.scene_split)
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
                  messages: list, stage=None, via: str = "") -> None:
        """Fill the three views. *rows* = prim rows at the node (None when it
        did not cook), *stage* = the stage they come from (for the details),
        *via* = the input shown instead when the node failed, *messages* =
        ``(level, node, text)``."""
        self._stage = stage
        if via:
            self.at.setText(f"at  {name}  ·  it failed, showing its input  {via}")
        else:
            self.at.setText(f"at  {name}" if name else "")
        text = report.headline() if report else ""
        self.headline.setText(text if len(text) < 90 else text[:88] + "…")
        self.headline.setToolTip(text)
        color = theme.DANGER if report is not None and report.errors else theme.MUTE
        self.headline.setStyleSheet(f"color: {color};")
        if via and rows is not None:             # the input's scene, drawn as a healthy one
            self._fill_prims(via, rows, opaque, None)
        else:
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
        # keep the selected prim across cooks; else the first one
        keep = items.get(self._sel_path) or (self.prims.topLevelItem(0)
                                             if self.prims.topLevelItemCount() else None)
        if keep is not None:
            self.prims.setCurrentItem(keep)
        self._prim_selected(keep)

    # the details panel

    def _prim_selected(self, item) -> None:
        path = item.data(0, ROLE) if item is not None else ""
        if path:
            self._sel_path = path
        self._fill_details(path)

    def _fill_details(self, path: str) -> None:
        self.details.clear()
        if not path or self._stage is None:
            return
        try:
            info = prim_details(self._stage, path)
        except Exception as exc:              # a USD error must not take the pane down
            item = QTreeWidgetItem([f"{type(exc).__name__}: {exc}"])
            item.setForeground(0, QColor(theme.DANGER))
            self.details.addTopLevelItem(item)
            return
        if info is None:
            return
        mono = _mono()
        bold = QFont(theme.SANS)
        bold.setPixelSize(theme.FS_XS)
        bold.setWeight(QFont.Weight.Bold)

        def group(title: str, count: int | None = None) -> QTreeWidgetItem:
            g = QTreeWidgetItem([title + (f"  {count}" if count else "")])
            g.setFont(0, bold)
            g.setForeground(0, QColor(theme.FAINT))
            g.setFirstColumnSpanned(False)
            self.details.addTopLevelItem(g)
            g.setExpanded(True)
            return g

        meta = group("PRIM")
        for key, value in info.meta:
            item = QTreeWidgetItem([key, value, "", ""])
            item.setForeground(0, QColor(theme.MUTE))
            item.setFont(1, mono)
            item.setToolTip(1, value)
            meta.addChild(item)
        titles = {"attribute": "ATTRIBUTES", "primvar": "PRIMVARS",
                  "relationship": "RELATIONSHIPS"}
        for key, title in titles.items():
            rows = [r for r in info.props if r.group == key]
            if not rows:
                continue
            g = group(title, len(rows))
            for r in rows:
                item = QTreeWidgetItem([r.name, r.value, r.type, r.info])
                item.setData(0, ROLE, r.name)
                ink = theme.INK if r.authored else theme.FAINT
                item.setForeground(0, QColor(ink))
                item.setForeground(1, QColor(ink))
                item.setForeground(2, QColor(theme.MUTE if r.authored else theme.FAINT))
                item.setForeground(3, QColor(CATEGORY_HUES["Import"] if "animated" in r.info
                                             else theme.MUTE))
                for col in (0, 1, 2):
                    item.setFont(col, mono)
                item.setToolTip(1, r.value)
                item.setToolTip(3, r.info)
                item.setToolTip(0, r.name + ("" if r.authored else "  (the schema's fallback, "
                                                                    "not authored)"))
                g.addChild(item)

    def _detail_menu(self, pos) -> None:
        item = self.details.itemAt(pos)
        if item is None or not item.data(0, ROLE):
            return
        menu = QMenu(self)
        name = item.data(0, ROLE)
        menu.addAction("Copy property name",
                       lambda: (QApplication.clipboard().setText(name), self.copied.emit(name)))
        value = item.text(1)
        menu.addAction("Copy value", lambda: QApplication.clipboard().setText(value))
        menu.exec(self.details.viewport().mapToGlobal(pos))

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
