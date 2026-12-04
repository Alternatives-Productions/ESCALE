"""The node canvas: node cards, wires, and the mouse work on them.

The canvas never edits the graph itself. It draws what :meth:`NodeScene.sync`
is given and *asks* for changes through signals (link, unlink, move, add,
delete); the page applies them to the graph, saves, cooks, and calls
``sync`` again — the house rule of rebuilding from state. ``sync`` is always
reached through a zero-delay timer, so no item is deleted under the mouse
event that triggered the change.

Mouse and keys (shown in the empty canvas too):

- drag a node to move it; drag on empty space to select several;
- drag from a node's **output** (right dot) to an **input** (left dots) to
  link them; drag a linked input away to move or drop its wire;
- wheel to zoom, middle button (or Alt + drag) to pan, F to frame;
- Tab or right-click on empty space to add a node (type to search: ``ip``
  = Import publish, Enter adds it), Delete to remove;
- rest the mouse on a node to read what it does (and its error, if any);
- drop USD or Alembic files from the file explorer to import them (on a
  Sublayer node: they join its Files; on a Reference or Import file node:
  it becomes its File).
"""

from __future__ import annotations

import html
import math

from qtpy.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from qtpy.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPainterPath,
                        QPainterPathStroker, QPen)
from qtpy.QtWidgets import (QGraphicsItem, QGraphicsObject, QGraphicsPathItem,
                            QGraphicsScene, QGraphicsView, QMenu)

from escale.gui import theme

from .. import registry

NODE_W = 220
HEAD_H = 60
ROW_H = 22
PORT_R = 5.0
HIT_R = 11.0
GRID = 24
SNAP = 10

CATEGORY_HUES = {
    "Import": "#5B8DEF",
    "Package": "#A98BF5",
    "Layer": "#4CC2C9",
    "Prim": "#5CBF6E",
    "Output": "#F08A4B",
}
STATUS_COLORS = {"error": theme.DANGER, "warning": theme.WARN}
WIRE = "#5D6068"


def hue(category: str) -> str:
    return CATEGORY_HUES.get(category, theme.FAINT)


def tooltip_html(type_label: str, doc: str, note: str = "", status: str = "") -> str:
    """The text shown when the mouse rests on a node: what the node does
    (its type's help), then its error or warnings. Rich text, so Qt wraps it."""
    parts = []
    if type_label:
        parts.append(f"<b>{html.escape(type_label)}</b>")
    for para in (doc or "").split("\n\n"):
        para = " ".join(para.split())
        if para:
            parts.append(html.escape(para))
    if note:
        color = STATUS_COLORS.get(status, theme.WARN)
        text = html.escape(note).replace("\n", "<br>")
        parts.append(f'<span style="color:{color};">{text}</span>')
    return "<qt>" + "<br><br>".join(parts) + "</qt>" if parts else ""


def _font(px: float, weight: int = 400, mono: bool = False) -> QFont:
    f = QFont(theme.MONO if mono else theme.SANS)
    f.setPixelSize(int(round(px)))
    f.setWeight(QFont.Weight(weight))
    return f


# -- items -----------------------------------------------------------------------

class NodeItem(QGraphicsObject):
    """One node card: header (type, name, summary), an input row per port,
    one output dot on the right of the header."""

    def __init__(self, name: str, type_id: str, node_type, summary: str,
                 status: str, extra_ports=(), link_counts=None, note: str = ""):
        super().__init__()
        self.name = name
        self.type_id = type_id
        self.node_type = node_type
        self.summary = summary
        self.status = status
        self.note = note
        self.link_counts = dict(link_counts or {})
        if node_type is not None:
            self.ports = [(p.name, p.label or p.name, p.multi, p.required) for p in node_type.inputs]
            self.category = node_type.category
            self.type_label = node_type.label
        else:
            self.ports, self.category, self.type_label = [], "", f"{type_id} (unknown)"
        known = {p[0] for p in self.ports}
        for port in extra_ports:              # links into ports this type lacks
            if port not in known:
                self.ports.append((port, f"{port} (unknown)", False, False))
        self.edges: list[EdgeItem] = []
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setZValue(2)
        if status == "blocked":
            self.setOpacity(0.55)
        # the node's description lives here, not in the parameter panel:
        # Qt shows it once the mouse rests on the card
        self.setToolTip(tooltip_html(self.type_label, node_type.doc if node_type else "",
                                     note, status))

    # geometry

    @property
    def height(self) -> float:
        return HEAD_H + (len(self.ports) * ROW_H + 8 if self.ports else 0)

    def boundingRect(self) -> QRectF:
        return QRectF(-PORT_R - 3, -3, NODE_W + 2 * PORT_R + 6, self.height + 6)

    def output_pos(self) -> QPointF:
        return self.mapToScene(QPointF(NODE_W, HEAD_H / 2))

    def input_pos(self, port: str) -> QPointF:
        for i, p in enumerate(self.ports):
            if p[0] == port:
                return self.mapToScene(QPointF(0, HEAD_H + i * ROW_H + ROW_H / 2 + 4))
        return self.mapToScene(QPointF(0, HEAD_H / 2))

    # painting

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = hue(self.category)
        rect = QRectF(0, 0, NODE_W, self.height)
        selected = self.isSelected()
        # selected: a bright neutral outline - red is kept for what went wrong
        pen = QPen(QColor(theme.INK) if selected else QColor(255, 255, 255, 36),
                   2.0 if selected else 1.0)
        if not selected and self.status == "error":
            red = QColor(theme.DANGER)
            red.setAlphaF(0.7)
            pen = QPen(red, 1.4, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QColor(theme.PANEL))
        painter.drawRoundedRect(rect, 10, 10)

        # header band + category stripe
        head = QPainterPath()
        head.addRoundedRect(QRectF(0.5, 0.5, NODE_W - 1, HEAD_H), 9.5, 9.5)
        clip = QPainterPath()
        clip.addRect(QRectF(0, 0, NODE_W, HEAD_H))
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.PANEL2))
        painter.drawPath(head.intersected(clip))
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(10, 12, 3, HEAD_H - 24), 1.5, 1.5)
        painter.restore()
        if self.ports:
            painter.setPen(QPen(QColor(255, 255, 255, 20), 1))
            painter.drawLine(QPointF(1, HEAD_H), QPointF(NODE_W - 1, HEAD_H))

        # texts
        x = 22
        right = NODE_W - 14
        badge = {"error": "ERROR", "warning": "WARN", "blocked": "WAITING"}.get(self.status, "")
        badge_w = 0
        if badge:
            f = _font(9.5, 700)
            badge_w = QFontMetrics(f).horizontalAdvance(badge) + 12
            bcol = QColor(STATUS_COLORS.get(self.status, theme.MUTE))
            br = QRectF(right - badge_w, 9, badge_w, 16)
            painter.setPen(Qt.PenStyle.NoPen)
            fill = QColor(bcol)
            fill.setAlphaF(0.18)
            painter.setBrush(fill)
            painter.drawRoundedRect(br, 5, 5)
            painter.setFont(f)
            painter.setPen(bcol)
            painter.drawText(br, int(Qt.AlignmentFlag.AlignCenter), badge)
        painter.setFont(_font(9.5, 700))
        painter.setPen(QColor(color))
        kind_w = right - x - (badge_w + 6 if badge else 0)
        painter.drawText(QRectF(x, 9, kind_w, 16), int(Qt.AlignmentFlag.AlignVCenter),
                         QFontMetrics(_font(9.5, 700)).elidedText(
                             self.type_label.upper(), Qt.TextElideMode.ElideRight, int(kind_w)))
        f = _font(14, 700)
        painter.setFont(f)
        painter.setPen(QColor(theme.INK))
        painter.drawText(QRectF(x, 24, right - x, 18), int(Qt.AlignmentFlag.AlignVCenter),
                         QFontMetrics(f).elidedText(self.name, Qt.TextElideMode.ElideRight,
                                                    int(right - x)))
        f = _font(11, 400, mono=True)
        painter.setFont(f)
        painter.setPen(QColor(theme.MUTE))
        painter.drawText(QRectF(x, 41, right - x, 15), int(Qt.AlignmentFlag.AlignVCenter),
                         QFontMetrics(f).elidedText(self.summary, Qt.TextElideMode.ElideRight,
                                                    int(right - x)))

        # input rows
        f = _font(12, 500)
        painter.setFont(f)
        for i, (port, text, multi, required) in enumerate(self.ports):
            cy = HEAD_H + i * ROW_H + ROW_H / 2 + 4
            n = self.link_counts.get(port, 0)
            if required and not n:
                painter.setPen(QColor(theme.DANGER))
                text = f"{text}  *"
            else:
                painter.setPen(QColor(theme.INK if n else theme.MUTE))
            if multi and n > 1:
                text = f"{text}  ({n})"
            painter.drawText(QRectF(16, cy - ROW_H / 2, NODE_W - 30, ROW_H),
                             int(Qt.AlignmentFlag.AlignVCenter), text)
            self._port(painter, QPointF(0, cy), color, filled=bool(n), multi=multi)
        self._port(painter, QPointF(NODE_W, HEAD_H / 2), color, filled=True)

    def _port(self, painter: QPainter, c: QPointF, color: str, filled: bool,
              multi: bool = False) -> None:
        painter.setPen(QPen(QColor(color), 1.6))
        painter.setBrush(QColor(color) if filled else QColor(theme.PANEL))
        if multi:
            painter.drawRoundedRect(QRectF(c.x() - PORT_R, c.y() - PORT_R - 2.5,
                                           2 * PORT_R, 2 * PORT_R + 5), PORT_R, PORT_R)
        else:
            painter.drawEllipse(c, PORT_R, PORT_R)

    # behaviour

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            p = QPointF(value)
            return QPointF(round(p.x() / SNAP) * SNAP, round(p.y() / SNAP) * SNAP)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for e in self.edges:
                e.update_path()
        return super().itemChange(change, value)


class EdgeItem(QGraphicsPathItem):
    """A wire from *src*'s output into *dst*'s *port*; *order* is its rank
    (1 = strongest) when the port holds several."""

    def __init__(self, src: NodeItem, dst: NodeItem, port: str, order: int = 0):
        super().__init__()
        self.src, self.dst, self.port, self.order = src, dst, port, order
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(1)
        self._hover = False
        src.edges.append(self)
        dst.edges.append(self)
        self.update_path()

    @property
    def key(self) -> tuple:
        return (self.src.name, self.dst.name, self.port)

    def update_path(self) -> None:
        self.prepareGeometryChange()
        self.setPath(wire_path(self.src.output_pos(), self.dst.input_pos(self.port)))

    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(12)
        return stroker.createStroke(self.path())

    def hoverEnterEvent(self, event) -> None:
        self._hover = True
        self.update()

    def hoverLeaveEvent(self, event) -> None:
        self._hover = False
        self.update()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isSelected():
            color, width = QColor(theme.INK), 2.6
        elif self._hover:
            color, width = QColor(theme.SOFT), 2.0
        else:
            color, width = QColor(WIRE), 1.8
        painter.setPen(QPen(color, width))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path())
        if self.order:
            end = self.dst.input_pos(self.port)
            r = QRectF(end.x() - 30, end.y() - 17, 16, 13)
            painter.setFont(_font(9.5, 700, mono=True))
            painter.setPen(QColor(theme.MUTE))
            painter.drawText(r, int(Qt.AlignmentFlag.AlignCenter), str(self.order))


def wire_path(a: QPointF, b: QPointF) -> QPainterPath:
    dx = max(50.0, abs(b.x() - a.x()) * 0.5)
    path = QPainterPath(a)
    path.cubicTo(QPointF(a.x() + dx, a.y()), QPointF(b.x() - dx, b.y()), b)
    return path


# -- scene -------------------------------------------------------------------------

class NodeScene(QGraphicsScene):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSceneRect(QRectF(-20000, -20000, 40000, 40000))
        self.nodes: dict[str, NodeItem] = {}
        self.edges: list[EdgeItem] = []

    def sync(self, graph, report, summaries: dict, notes: dict, selected=()) -> None:
        """Rebuild every item from *graph* (and the cook *report*)."""
        self.blockSignals(True)
        self.clear()
        self.nodes, self.edges = {}, []
        counts: dict[tuple, int] = {}
        for ln in graph.links:
            counts[(ln.dst, ln.port)] = counts.get((ln.dst, ln.port), 0) + 1
        for name, node in graph.nodes.items():
            try:
                ntype = registry.get(node.type)
            except Exception:
                ntype = None
            ports = [ln.port for ln in graph.links if ln.dst == name]
            item = NodeItem(name, node.type, ntype, summaries.get(name, ""),
                            report.status(name) if report else "ok", ports,
                            {p: c for (d, p), c in counts.items() if d == name},
                            notes.get(name, ""))
            item.setPos(QPointF(float(node.pos[0]), float(node.pos[1])))
            self.addItem(item)
            self.nodes[name] = item
        rank: dict[tuple, int] = {}
        for ln in graph.links:
            src, dst = self.nodes.get(ln.src), self.nodes.get(ln.dst)
            if src is None or dst is None:
                continue
            rank[(ln.dst, ln.port)] = rank.get((ln.dst, ln.port), 0) + 1
            multi = counts[(ln.dst, ln.port)] > 1
            edge = EdgeItem(src, dst, ln.port, rank[(ln.dst, ln.port)] if multi else 0)
            self.addItem(edge)
            self.edges.append(edge)
        for name in selected:
            if name in self.nodes:
                self.nodes[name].setSelected(True)
        self.blockSignals(False)

    def selected_nodes(self) -> list[str]:
        return [i.name for i in self.selectedItems() if isinstance(i, NodeItem)]

    def selected_edges(self) -> list[tuple]:
        return [i.key for i in self.selectedItems() if isinstance(i, EdgeItem)]

    def port_at(self, pos: QPointF):
        """``("out", node)`` or ``("in", node, port)`` under *pos*, or None."""
        best, best_d = None, HIT_R
        for item in self.nodes.values():
            d = _dist(item.output_pos(), pos)
            if d < best_d:
                best, best_d = ("out", item.name), d
            for port, *_ in item.ports:
                d = _dist(item.input_pos(port), pos)
                if d < best_d:
                    best, best_d = ("in", item.name, port), d
        return best

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, QColor(theme.BG))
        scale = painter.worldTransform().m11()
        if scale < 0.45:
            return
        painter.setPen(QPen(QColor(255, 255, 255, 22), 1.6 / max(scale, 0.01)))
        left = math.floor(rect.left() / GRID) * GRID
        top = math.floor(rect.top() / GRID) * GRID
        y = top
        points = []
        while y < rect.bottom():
            x = left
            while x < rect.right():
                points.append(QPointF(x, y))
                x += GRID
            y += GRID
        if len(points) < 40000:
            painter.drawPoints(points)


def _dist(a: QPointF, b: QPointF) -> float:
    return math.hypot(a.x() - b.x(), a.y() - b.y())


# -- view ----------------------------------------------------------------------------

class NodeView(QGraphicsView):
    """Zoom, pan, wire dragging, keys. Every change is a signal."""

    selection = Signal(object)            # node name or None
    link_requested = Signal(str, str, str)       # src, dst, port
    relink_requested = Signal(object, str, str, str)  # old link key, src, dst, port
    unlink_requested = Signal(object)            # [link keys]
    move_requested = Signal(object)              # {name: (x, y)}
    add_requested = Signal(str, float, float)    # type id, x, y
    delete_requested = Signal(object, object)    # [node names], [link keys]
    context_requested = Signal(str, object)      # node name, global pos
    files_dropped = Signal(object, float, float, str)  # [paths], x, y (scene), node under it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.node_scene = NodeScene(self)
        self.setScene(self.node_scene)
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(f"background: {theme.BG}; border: none;")
        self._pan = None
        self._wire = None            # (kind, node, port, temp item, lifted link)
        self._press_pos: dict = {}
        self.setAcceptDrops(True)
        self.node_scene.selectionChanged.connect(self._selection_changed)

    # helpers

    def _selection_changed(self) -> None:
        try:
            names = self.node_scene.selected_nodes()
        except RuntimeError:              # the scene is going away (app exit)
            return
        self.selection.emit(names[-1] if len(names) == 1 else None)

    def frame(self, only_selected: bool = False) -> None:
        items = [i for i in self.node_scene.nodes.values()
                 if not only_selected or i.isSelected()] or list(self.node_scene.nodes.values())
        if not items:
            self.resetTransform()
            self.centerOn(0, 0)
            return
        rect = items[0].sceneBoundingRect()
        for i in items[1:]:
            rect = rect.united(i.sceneBoundingRect())
        rect.adjust(-60, -60, 60, 60)
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        s = self.transform().m11()
        if s > 1.1:
            self.resetTransform()
            self.scale(1.1, 1.1)
            self.centerOn(rect.center())

    def zoom(self) -> float:
        return self.transform().m11()

    # mouse

    def wheelEvent(self, event) -> None:
        steps = event.angleDelta().y() / 120.0
        factor = 1.15 ** steps
        new = self.zoom() * factor
        if 0.25 <= new <= 2.5:
            self.scale(factor, factor)
        event.accept()

    def mousePressEvent(self, event) -> None:
        pos = self.mapToScene(event.position().toPoint())
        alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        if event.button() == Qt.MouseButton.MiddleButton or (
                event.button() == Qt.MouseButton.LeftButton and alt):
            self._pan = event.position()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self.node_scene.port_at(pos)
            if hit is not None:
                self._start_wire(hit, pos)
                event.accept()
                return
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return
        self._press_pos = {n: QPointF(i.pos()) for n, i in self.node_scene.nodes.items()}
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._pan is not None:
            delta = event.position() - self._pan
            self._pan = event.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - delta.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - delta.y()))
            event.accept()
            return
        if self._wire is not None:
            self._drag_wire(self.mapToScene(event.position().toPoint()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._pan is not None:
            self._pan = None
            self.viewport().unsetCursor()
            event.accept()
            return
        if self._wire is not None:
            self._end_wire(self.mapToScene(event.position().toPoint()))
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self._context(event)
            event.accept()
            return
        super().mouseReleaseEvent(event)
        moved = {}
        for name, item in self.node_scene.nodes.items():
            before = self._press_pos.get(name)
            if before is not None and item.pos() != before:
                moved[name] = (item.pos().x(), item.pos().y())
        self._press_pos = {}
        if moved:
            self.move_requested.emit(moved)

    def mouseDoubleClickEvent(self, event) -> None:
        # never super(): it re-sends a press (see the Qt pitfalls note)
        event.accept()

    def _context(self, event) -> None:
        pos = self.mapToScene(event.position().toPoint())
        gpos = event.globalPosition().toPoint()
        item = self.node_scene.itemAt(pos, self.transform())
        while item is not None and not isinstance(item, (NodeItem, EdgeItem)):
            item = item.parentItem()
        if isinstance(item, NodeItem):
            if not item.isSelected():
                self.node_scene.clearSelection()
                item.setSelected(True)
            self.context_requested.emit(item.name, gpos)
            return
        if isinstance(item, EdgeItem):
            menu = QMenu(self)
            act = menu.addAction("Delete link")
            key = item.key
            act.triggered.connect(lambda _=False: self.unlink_requested.emit([key]))
            menu.exec(gpos)
            return
        self.open_add_menu(pos, gpos)

    def open_add_menu(self, scene_pos: QPointF, global_pos) -> None:
        """The Tab search, adding the chosen node at *scene_pos*."""
        from .node_search import NodeSearch
        x, y = scene_pos.x(), scene_pos.y()
        self._search = NodeSearch(self, lambda tid: QTimer.singleShot(
            0, lambda: self.add_requested.emit(tid, x, y)))
        self._search.popup(global_pos)

    # files from the file explorer

    @staticmethod
    def _local_files(event) -> list[str]:
        mime = event.mimeData()
        if mime is None or not mime.hasUrls():
            return []
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]

    def dragEnterEvent(self, event) -> None:
        # never super(): the scene would refuse the drag (no item takes it)
        if self._local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        files = self._local_files(event)
        if not files:
            event.ignore()
            return
        event.acceptProposedAction()
        pos = self.mapToScene(event.position().toPoint())
        x, y = pos.x(), pos.y()
        item = self.node_scene.itemAt(pos, self.transform())
        while item is not None and not isinstance(item, NodeItem):
            item = item.parentItem()
        target = item.name if isinstance(item, NodeItem) else ""
        QTimer.singleShot(0, lambda: self.files_dropped.emit(files, x, y, target))

    # wires

    def _start_wire(self, hit, pos: QPointF) -> None:
        lifted = None
        if hit[0] == "in":
            _, dst, port = hit
            into = [e for e in self.node_scene.edges if e.dst.name == dst and e.port == port]
            if into:                      # pick up the weakest wire into that input
                lifted = into[-1]
                hit = ("out", lifted.src.name)
        temp = QGraphicsPathItem()
        temp.setPen(QPen(QColor(theme.INK), 1.8, Qt.PenStyle.DashLine))
        temp.setZValue(5)
        self.node_scene.addItem(temp)
        if lifted is not None:
            lifted.setVisible(False)
        self._wire = (hit, temp, lifted)
        self._drag_wire(pos)

    def _drag_wire(self, pos: QPointF) -> None:
        hit, temp, _ = self._wire
        target = self.node_scene.port_at(pos)
        if hit[0] == "out":
            a = self.node_scene.nodes[hit[1]].output_pos()
            b = (self.node_scene.nodes[target[1]].input_pos(target[2])
                 if target and target[0] == "in" else pos)
        else:
            b = self.node_scene.nodes[hit[1]].input_pos(hit[2])
            a = (self.node_scene.nodes[target[1]].output_pos()
                 if target and target[0] == "out" else pos)
        temp.setPath(wire_path(a, b))

    def _end_wire(self, pos: QPointF) -> None:
        hit, temp, lifted = self._wire
        self._wire = None
        self.node_scene.removeItem(temp)
        target = self.node_scene.port_at(pos)
        src = dst = port = None
        if hit[0] == "out" and target and target[0] == "in":
            src, dst, port = hit[1], target[1], target[2]
        elif hit[0] == "in" and target and target[0] == "out":
            src, dst, port = target[1], hit[1], hit[2]
        if lifted is not None:
            lifted.setVisible(True)
            if (src, dst, port) == lifted.key:
                return
            key = lifted.key
            if src is None:
                QTimer.singleShot(0, lambda: self.unlink_requested.emit([key]))
            else:
                QTimer.singleShot(0, lambda: self.relink_requested.emit(key, src, dst, port))
            return
        if src is not None:
            QTimer.singleShot(0, lambda: self.link_requested.emit(src, dst, port))

    # keys

    def focusNextPrevChild(self, nxt: bool) -> bool:
        return False                      # Tab opens the add-node menu here

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Tab:
            from qtpy.QtGui import QCursor
            gpos = QCursor.pos()
            local = self.mapFromGlobal(gpos)
            if not self.viewport().rect().contains(local):
                local = self.viewport().rect().center()
                gpos = self.mapToGlobal(local)
            self.open_add_menu(self.mapToScene(local), gpos)
            event.accept()
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            nodes, edges = self.node_scene.selected_nodes(), self.node_scene.selected_edges()
            if nodes or edges:
                QTimer.singleShot(0, lambda: self.delete_requested.emit(nodes, edges))
            event.accept()
            return
        if key == Qt.Key.Key_F:
            self.frame(only_selected=bool(self.node_scene.selected_nodes()))
            event.accept()
            return
        if key == Qt.Key.Key_A and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            for item in self.node_scene.nodes.values():
                item.setSelected(True)
            event.accept()
            return
        super().keyPressEvent(event)
