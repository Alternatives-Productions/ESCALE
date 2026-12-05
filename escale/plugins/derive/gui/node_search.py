"""The Tab search: a small popup to add a node by typing, like Houdini's.

Tab (or right-click on empty canvas, or *Add node*) opens it under the
mouse with the cursor in the search field. Every node is listed, grouped by
category; type to filter (``ip`` = Import publish, ``imp pub``, ``write``…,
see :func:`..session.search_types`), the best match is already highlighted:

- **Enter** adds the highlighted node; **Up / Down** move the highlight;
- a **click** on a line adds that node; **Esc** or a click outside closes.
"""

from __future__ import annotations

from qtpy.QtCore import QPoint, QRect, QSize, Qt
from qtpy.QtGui import QColor, QFont, QGuiApplication
from qtpy.QtWidgets import (QFrame, QLineEdit, QListWidget, QListWidgetItem,
                            QStyledItemDelegate, QStyle, QVBoxLayout)

from escale.gui import icons, theme

from .. import session
from .canvas import hue

ROLE_ID = Qt.ItemDataRole.UserRole
ROLE_CAT = Qt.ItemDataRole.UserRole + 1
ROW_H = 30
WIDTH = 320
MAX_ROWS = 12


class _Rows(QStyledItemDelegate):
    """One line: the node's name on the left, its category (coloured) on
    the right."""

    def sizeHint(self, option, index) -> QSize:
        return QSize(WIDTH - 20, ROW_H)

    def paint(self, painter, option, index) -> None:
        painter.save()
        r = option.rect
        if option.state & QStyle.StateFlag.State_Selected:
            painter.setPen(Qt.PenStyle.NoPen)
            sel = QColor(255, 255, 255)           # selected: a neutral lift
            sel.setAlphaF(0.12)
            painter.setBrush(sel)
            painter.drawRoundedRect(r.adjusted(2, 1, -2, -1), 7, 7)
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 12))
            painter.drawRoundedRect(r.adjusted(2, 1, -2, -1), 7, 7)
        cat = index.data(ROLE_CAT) or ""
        color = QColor(hue(cat))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRect(r.left() + 10, r.top() + 9, 3, r.height() - 18), 1, 1)
        f = QFont(theme.SANS)
        f.setPixelSize(theme.FS_MD)
        f.setWeight(QFont.Weight.DemiBold)
        painter.setFont(f)
        painter.setPen(QColor(theme.INK))
        painter.drawText(r.adjusted(22, 0, -90, 0),
                         int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                         index.data(Qt.ItemDataRole.DisplayRole))
        f = QFont(theme.SANS)
        f.setPixelSize(theme.FS_XS)
        f.setWeight(QFont.Weight.Bold)
        painter.setFont(f)
        painter.setPen(color)
        painter.drawText(r.adjusted(0, 0, -12, 0),
                         int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                         cat.upper())
        painter.restore()


class NodeSearch(QFrame):
    """The popup. ``pick(type_id)`` is called with the chosen node type."""

    def __init__(self, parent, pick):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self._pick = pick
        self.setObjectName("nodeSearch")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setStyleSheet(
            f"#nodeSearch {{ background: {theme.PANEL}; border: 1px solid {theme.LINE2};"
            f"border-radius: {theme.RADIUS}px; }}")
        self.setFixedWidth(WIDTH)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.field = QLineEdit()
        self.field.setPlaceholderText("Add a node: type to search")
        self.field.addAction(icons.icon("search", theme.FAINT, 15),
                             QLineEdit.ActionPosition.LeadingPosition)
        self.field.textChanged.connect(self._filter)
        self.field.installEventFilter(self)
        lay.addWidget(self.field)
        self.list = QListWidget()
        self.list.setObjectName("nodeSearchList")
        self.list.setItemDelegate(_Rows(self.list))
        self.list.setMouseTracking(True)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setStyleSheet(f"#nodeSearchList {{ background: transparent; border: none; }}")
        self.list.itemClicked.connect(lambda item: self._choose(item))
        lay.addWidget(self.list)
        self._filter("")

    # -- content ---------------------------------------------------------------

    def _filter(self, text: str) -> None:
        self.list.clear()
        found = session.search_types(text)
        for t in found:
            item = QListWidgetItem(t.label)
            item.setData(ROLE_ID, t.id)
            item.setData(ROLE_CAT, t.category)
            first = " ".join(t.doc.split("\n\n")[0].split()) if t.doc else ""
            item.setToolTip(first)
            self.list.addItem(item)
        if not found:
            item = QListWidgetItem(f"No node matches “{text}”")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)
        else:
            self.list.setCurrentRow(0)
        rows = min(MAX_ROWS, max(1, self.list.count()))
        self.list.setFixedHeight(rows * ROW_H + 4)
        self.adjustSize()

    def current_type(self) -> str | None:
        item = self.list.currentItem()
        return item.data(ROLE_ID) if item is not None else None

    # -- keys and choice ----------------------------------------------------------

    def eventFilter(self, obj, event) -> bool:
        if obj is self.field and event.type() == event.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                n = self.list.count()
                if n:
                    step = 1 if key == Qt.Key.Key_Down else -1
                    self.list.setCurrentRow((self.list.currentRow() + step) % n)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._choose(self.list.currentItem())
                return True
            if key == Qt.Key.Key_Escape:
                self.close()
                return True
            if key == Qt.Key.Key_Tab:
                return True                # Tab inside the popup: stay in the field
        return super().eventFilter(obj, event)

    def _choose(self, item) -> None:
        type_id = item.data(ROLE_ID) if item is not None else None
        if not type_id:
            return
        self.close()
        self._pick(type_id)

    # -- showing -------------------------------------------------------------------

    def popup(self, global_pos: QPoint) -> None:
        """Show at *global_pos* (kept on screen), the field focused."""
        self.adjustSize()
        x, y = global_pos.x() - 20, global_pos.y() - 18
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            # room for the full list even after typing shrinks it
            full_h = MAX_ROWS * ROW_H + 60
            x = max(area.left() + 8, min(x, area.right() - self.width() - 8))
            y = max(area.top() + 8, min(y, area.bottom() - full_h - 8))
        self.move(x, y)
        self.show()
        self.field.setFocus()
