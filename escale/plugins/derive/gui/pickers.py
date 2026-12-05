"""The pickers of the parameter panel: browse the project's products, and
choose which version an Import publish uses.

- :class:`ProductPicker` — a modal with the project's assets and shots on
  the left (the graph's own first, a filter on top) and, on the right, the
  products of the one selected with their versions. For an Import it lists
  what was published; for a Write, what the entity can publish and the
  version a Write would make. Double-click or *Use* picks.
- :class:`VersionButton` — the Import publish's Version field: shows the
  choice and what it resolved to (``publish · v01.003``); its menu offers
  publish, latest, and every version of the product with its date, author,
  comment and PUBLISH tag.

Both read disk through :mod:`..session` only, so what they list is what
cooking uses.
"""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import QPoint, QSize, Qt, Signal
from qtpy.QtGui import QColor, QFont, QGuiApplication
from qtpy.QtWidgets import (QFrame, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
                            QMenu, QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout)

from escale.gui import icons, theme
from escale.gui.dialogs import Modal, line_edit
from escale.gui.widgets import btn, label

from .. import paths, session

ROLE_DETAIL = Qt.ItemDataRole.UserRole
ROLE_TAG = Qt.ItemDataRole.UserRole + 1      # "PUBLISH" -> the green tag
ROLE_KEY = Qt.ItemDataRole.UserRole + 2
ROW_H = 32


class _Rows(QStyledItemDelegate):
    """One line: the name on the left (mono), a detail on the right,
    optionally ending in a green PUBLISH tag."""

    def sizeHint(self, option, index) -> QSize:
        return QSize(100, ROW_H)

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
        right = r.right() - 10
        tag = index.data(ROLE_TAG) or ""
        if tag:
            f = QFont(theme.SANS)
            f.setPixelSize(theme.FS_XS)
            f.setWeight(QFont.Weight.ExtraBold)
            painter.setFont(f)
            w = painter.fontMetrics().horizontalAdvance(tag) + 12
            box = r.adjusted(0, 8, 0, -8)
            box.setLeft(right - w)
            box.setRight(right)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.OK))
            painter.drawRoundedRect(box, 5, 5)
            painter.setPen(QColor("white"))
            painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), tag)
            right -= w + 8
        detail = index.data(ROLE_DETAIL) or ""
        f = QFont(theme.MONO)
        f.setPixelSize(theme.FS_XS)
        painter.setFont(f)
        dw = painter.fontMetrics().horizontalAdvance(detail) if detail else 0
        if detail:
            painter.setPen(QColor(theme.MUTE))
            dr = r.adjusted(0, 0, 0, 0)
            dr.setRight(right)
            painter.drawText(dr, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                             detail)
            right -= dw + 12
        f = QFont(theme.MONO)
        f.setPixelSize(theme.FS_SM)
        f.setWeight(QFont.Weight.DemiBold)
        painter.setFont(f)
        enabled = bool(index.flags() & Qt.ItemFlag.ItemIsEnabled)
        painter.setPen(QColor(theme.INK if enabled else theme.FAINT))
        nr = r.adjusted(12, 0, 0, 0)
        nr.setRight(max(nr.left() + 20, right))
        text = painter.fontMetrics().elidedText(index.data(Qt.ItemDataRole.DisplayRole) or "",
                                                Qt.TextElideMode.ElideRight, nr.width())
        painter.drawText(nr, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                         text)
        painter.restore()


def keep_on_screen(widget, pos: QPoint) -> QPoint:
    """*pos* moved so *widget* (at its current size) stays inside the
    available area of the screen *pos* is on."""
    screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
    if screen is None:
        return pos
    area = screen.availableGeometry()
    x = max(area.left() + 8, min(pos.x(), area.right() - widget.width() - 8))
    y = max(area.top() + 8, min(pos.y(), area.bottom() - widget.height() - 8))
    return QPoint(x, y)


def _list(name: str) -> QListWidget:
    w = QListWidget()
    w.setObjectName(name)
    w.setItemDelegate(_Rows(w))
    w.setMouseTracking(True)
    w.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    w.setStyleSheet(f"#{name} {{ background: {theme.BG}; border: 1px solid {theme.LINE};"
                    f"border-radius: {theme.RADIUS}px; padding: 3px; }}")
    return w


def entity_param(entity, own, project) -> str:
    """The ``entity`` parameter that names *entity*: empty for the graph's
    own, else its folder as ``$ESCALE_PROJECT/…``."""
    if entity is None or (own is not None and Path(entity.path).absolute()
                          == Path(own.path).absolute()):
        return ""
    return paths.contract(entity.path, project.root) if project is not None else str(entity.path)


class ProductPicker(Modal):
    """Choose an entity and one of its products. After ``exec()``:
    :attr:`entity` (the chosen asset / shot) and :attr:`product`."""

    def __init__(self, parent, project, own, current=None, product: str = "",
                 for_write: bool = False):
        title = "Product to publish" if for_write else "Product to import"
        super().__init__(parent, title, "DERIVE", wide=True)
        self.setFixedWidth(680)
        self.project, self.own, self.for_write = project, own, for_write
        self.entity, self.product = None, ""
        self._entities = session.browse_entities(project, own)
        self._wanted = product

        self.filter = line_edit("Filter assets and shots")
        self.filter.addAction(icons.icon("search", theme.FAINT, 15),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.filter.textChanged.connect(self._fill_entities)
        self.body.addWidget(self.filter)

        row = QHBoxLayout()
        row.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(label("ASSET / SHOT", "sec-title"))
        self.ents = _list("dvPickEnt")
        self.ents.setFixedWidth(270)
        self.ents.currentItemChanged.connect(lambda *_: self._fill_products())
        left.addWidget(self.ents, 1)
        row.addLayout(left)
        right = QVBoxLayout()
        right.setSpacing(6)
        right.addWidget(label("PRODUCT" + ("  ·  NEXT VERSION" if for_write else
                                           "  ·  VERSIONS"), "sec-title"))
        self.prods = _list("dvPickProd")
        self.prods.currentItemChanged.connect(lambda *_: self._sync())
        self.prods.itemDoubleClicked.connect(lambda *_: self._use())
        right.addWidget(self.prods, 1)
        row.addLayout(right, 1)
        box = QFrame()
        box.setLayout(row)
        box.setFixedHeight(360)
        self.body.addWidget(box)
        self.hint = label("", "faint small")
        self.hint.setWordWrap(True)
        self.body.addWidget(self.hint)

        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.use_btn = btn("Use", accent=True)
        self.use_btn.clicked.connect(self._use)
        self.foot.addWidget(self.use_btn)

        self._fill_entities("")
        if current is not None:
            for i in range(self.ents.count()):
                ent = self._entities[self.ents.item(i).data(ROLE_KEY)]
                if Path(ent.path).absolute() == Path(current.path).absolute():
                    self.ents.setCurrentRow(i)
                    break
        self.filter.setFocus()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)            # centred on the window…
        self.move(keep_on_screen(self, self.pos()))   # …but never off the screen

    # -- content ----------------------------------------------------------------

    def _fill_entities(self, text: str) -> None:
        keep = self._current_entity()
        self.ents.blockSignals(True)
        self.ents.clear()
        text = (text or "").strip().lower()
        for i, ent in enumerate(self._entities):
            if text and text not in ent.full_name.lower():
                continue
            item = QListWidgetItem(ent.full_name)
            item.setData(ROLE_KEY, i)
            is_own = ent is self.own
            item.setData(ROLE_DETAIL, "this graph" if is_own else
                         ("asset" if session.entity_kind(ent) == "asset" else "shot"))
            self.ents.addItem(item)
        self.ents.blockSignals(False)
        row = 0
        if keep is not None:
            for i in range(self.ents.count()):
                if self._entities[self.ents.item(i).data(ROLE_KEY)] is keep:
                    row = i
                    break
        if self.ents.count():
            self.ents.setCurrentRow(row)
        self._fill_products()

    def _current_entity(self):
        item = self.ents.currentItem() if self.ents.count() else None
        return self._entities[item.data(ROLE_KEY)] if item is not None else None

    def _fill_products(self) -> None:
        self.prods.clear()
        ent = self._current_entity()
        if ent is None:
            self._sync()
            return
        rows = session.product_rows(ent, for_write=self.for_write)
        pick = 0
        for i, row in enumerate(rows):
            item = QListWidgetItem(row.name)
            item.setData(ROLE_KEY, row.name)
            if self.for_write:
                nv = row.next_version.text if row.next_version is not None else "?"
                item.setData(ROLE_DETAIL, f"{nv}" if row.versions else f"new · {nv}")
            else:
                latest, tagged = row.latest, row.tagged
                item.setData(ROLE_DETAIL, f"latest {latest.version.text}")
                if tagged is not None:
                    item.setData(ROLE_TAG, "PUBLISH" if tagged is latest
                                 else f"PUBLISH {tagged.version.text}")
                n = len(row.versions)
                item.setToolTip(f"{n} version{'s' if n != 1 else ''}: "
                                + ", ".join(v.version.text for v in reversed(row.versions)))
            self.prods.addItem(item)
            if row.name == self._wanted:
                pick = i
        if not rows:
            item = QListWidgetItem("Nothing published yet" if not self.for_write
                                   else "No USD product for this entity")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.prods.addItem(item)
        else:
            self.prods.setCurrentRow(pick)
        self._sync()

    def _sync(self) -> None:
        item = self.prods.currentItem()
        ok = item is not None and bool(item.data(ROLE_KEY))
        self.use_btn.setEnabled(ok)
        ent = self._current_entity()
        if not ok or ent is None:
            self.hint.setText("")
            return
        if self.for_write:
            self.hint.setText(f"Write publishes {item.data(ROLE_KEY)} on {ent.full_name}: "
                              f"a new version every time, nothing is replaced.")
        else:
            self.hint.setText(f"Import uses the PUBLISH-tagged version of "
                              f"{item.data(ROLE_KEY)} (else the latest) — pick another in "
                              f"the Version field.")

    def _use(self) -> None:
        item = self.prods.currentItem()
        if item is None or not item.data(ROLE_KEY):
            return
        self.entity = self._current_entity()
        self.product = item.data(ROLE_KEY)
        self.accept()


def _menu_line(info) -> str:
    bits = [info.version.text, f"{info.date:%Y-%m-%d}" if info.date else ""]
    if info.user:
        bits.append(info.user)
    if info.published:
        bits.append("PUBLISH")
    text = "   ".join(b for b in bits if b)
    if info.comment:
        comment = " ".join(info.comment.split())
        text += "   " + (comment[:40] + "…" if len(comment) > 40 else comment)
    return text


class VersionButton(QPushButton):
    """The Import publish's Version field. ``versions()`` is asked when the
    menu opens (newest first), so it always lists what is on disk."""

    changed = Signal(str)

    def __init__(self, value: str, versions, parent=None):
        super().__init__(parent)
        self._value = value or "publish"
        self._versions = versions
        self._resolved = ""
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"QPushButton {{ background: {theme.BG}; border: 1px solid {theme.LINE2};"
            f"border-radius: {theme.RADIUS}px; padding: 6px 12px; text-align: left;"
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; color: {theme.INK}; }}'
            f"QPushButton:hover {{ border-color: {theme.MUTE}; }}")
        self._show()
        self.clicked.connect(self._open)

    def set_resolved(self, text: str) -> None:
        """What the choice resolved to at the last cook (``v01.003``)."""
        self._resolved = text or ""
        self._show()

    def _show(self) -> None:
        text = self._value
        if self._resolved and self._resolved != self._value:
            text += f"  ·  {self._resolved}"
        self.setText(text + "   ▾")

    def _open(self) -> None:
        infos = list(self._versions())
        menu = QMenu(self)
        tagged = session.resolve_version([i for i in infos if i.published], "publish")
        latest = infos[0] if infos else None
        if tagged is not None:
            pub = f"publish   the PUBLISH tag · {tagged.version.text}"
        elif latest is not None:
            pub = f"publish   no tag yet: the latest · {latest.version.text}"
        else:
            pub = "publish   the PUBLISH-tagged version"
        choices = [("publish", pub),
                   ("latest", "latest   " + (latest.version.text if latest else "the newest"))]
        for value, text in choices:
            act = menu.addAction(text)
            act.setCheckable(True)
            act.setChecked(value == self._value)
            act.triggered.connect(lambda _=False, v=value: self._pick(v))
        menu.addSeparator()
        if not infos:
            menu.addAction("No publish of this product yet").setEnabled(False)
        for info in infos:
            act = menu.addAction(_menu_line(info))
            act.setCheckable(True)
            act.setChecked(info.version.text == self._value)
            act.triggered.connect(lambda _=False, v=info.version.text: self._pick(v))
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _pick(self, value: str) -> None:
        if value != self._value:
            self._value = value
            self._show()
            self.changed.emit(value)


class PrimPicker(QFrame):
    """A popup listing the prims of a node's input, as a tree (or as full
    paths once you type a filter). Enter or a click picks one; Esc closes.
    ``pick(path)`` receives the prim path."""

    def __init__(self, parent, rows, pick, why: str = ""):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self._rows, self._pick = list(rows or []), pick
        self.setObjectName("dvPrimPick")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setStyleSheet(f"#dvPrimPick {{ background: {theme.PANEL}; border: 1px solid "
                           f"{theme.LINE2}; border-radius: {theme.RADIUS}px; }}")
        self.setFixedWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.field = QLineEdit()
        self.field.setPlaceholderText("Filter prims")
        self.field.addAction(icons.icon("search", theme.FAINT, 15),
                             QLineEdit.ActionPosition.LeadingPosition)
        self.field.textChanged.connect(self._filter)
        self.field.installEventFilter(self)
        lay.addWidget(self.field)
        self.list = _list("dvPrimPickList")
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(self._choose)
        lay.addWidget(self.list)
        self._why = why
        self._filter("")

    def _filter(self, text: str) -> None:
        self.list.clear()
        text = (text or "").strip().lower()
        for r in self._rows:
            if text and text not in r.path.lower():
                continue
            item = QListWidgetItem(r.path if text else "    " * r.depth + r.name)
            item.setData(ROLE_KEY, r.path)
            item.setData(ROLE_DETAIL, r.type)
            item.setToolTip(r.path)
            self.list.addItem(item)
        if not self.list.count():
            item = QListWidgetItem(self._why or (f"No prim matches “{text}”" if text
                                                 else "No prim in the input"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)
        else:
            self.list.setCurrentRow(0)
        self.list.setFixedHeight(min(12, max(1, self.list.count())) * ROW_H + 10)
        self.adjustSize()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.field and event.type() == event.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.list.count():
                step = 1 if key == Qt.Key.Key_Down else -1
                self.list.setCurrentRow((self.list.currentRow() + step) % self.list.count())
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._choose(self.list.currentItem())
                return True
            if key == Qt.Key.Key_Escape:
                self.close()
                return True
        return super().eventFilter(obj, event)

    def _choose(self, item) -> None:
        path = item.data(ROLE_KEY) if item is not None else None
        if not path:
            return
        self.close()
        self._pick(path)

    def popup_at(self, anchor) -> None:
        """Show under *anchor* (a button), its right edge on the button's —
        the panel sits at the window's right — kept on screen, above the
        button when there is no room below."""
        self.adjustSize()
        rect = anchor.rect()
        below = anchor.mapToGlobal(rect.bottomRight())
        pos = QPoint(below.x() - self.width(), below.y() + 4)
        screen = QGuiApplication.screenAt(below) or QGuiApplication.primaryScreen()
        if screen is not None and pos.y() + self.height() > screen.availableGeometry().bottom():
            pos.setY(anchor.mapToGlobal(rect.topLeft()).y() - self.height() - 4)
        self.move(keep_on_screen(self, pos))
        self.show()
        self.field.setFocus()


class PathList(QFrame):
    """The Files field of a Sublayer: one row per file, strongest first,
    each with up / down / remove, and *Add files*. ``changed(list)`` fires
    with the whole list after every change."""

    changed = Signal(object)

    def __init__(self, values, browse, parent=None):
        super().__init__(parent)
        self._values = [str(v) for v in (values or [])]
        self._browse = browse            # () -> [stored path strings]
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(4)
        self._build()

    def values(self) -> list:
        return list(self._values)

    def _build(self) -> None:
        from escale.gui.widgets import clear_layout
        clear_layout(self._lay)
        n = len(self._values)
        if not n:
            self._lay.addWidget(label("No file: wired layers only", "faint small"))
        for i, text in enumerate(self._values):
            row = QFrame()
            row.setObjectName("dvPathRow")
            row.setStyleSheet(f"#dvPathRow {{ background: {theme.PANEL2}; border-radius: {theme.RADIUS_SM}px; }}")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(8, 3, 4, 3)
            rl.setSpacing(4)
            rl.addWidget(label(str(i + 1), "faint small"))
            name = label(Path(text).name, "small")
            name.setStyleSheet(f'font-family: "{theme.MONO}";')
            name.setToolTip(text)
            rl.addWidget(name, 1)
            for icon_name, tip, fn, ok in (
                    ("up", "Stronger (up)", lambda _=False, k=i: self._move(k, -1), i > 0),
                    ("down", "Weaker (down)", lambda _=False, k=i: self._move(k, 1), i < n - 1),
                    ("x", "Remove", lambda _=False, k=i: self._remove(k), True)):
                b = QPushButton()
                b.setIcon(icons.icon(icon_name, theme.MUTE, 13))
                b.setFixedSize(24, 24)
                b.setToolTip(tip)
                b.setEnabled(ok)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setStyleSheet(f"QPushButton {{ background: transparent; border: none;"
                                f"border-radius: {theme.RADIUS_SM}px; }} QPushButton:hover {{ background:"
                                f" {theme.HOVER}; }} QPushButton:disabled {{ background:"
                                f" transparent; }}")
                b.clicked.connect(fn)
                rl.addWidget(b)
            self._lay.addWidget(row)
        add = btn("Add files", "plus", sm=True)
        add.clicked.connect(self._add)
        self._lay.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)

    def _commit(self) -> None:
        # rebuilt after the click that asked for it has finished (house rule)
        from qtpy.QtCore import QTimer
        QTimer.singleShot(0, self._build)
        self.changed.emit(list(self._values))

    def _move(self, i: int, step: int) -> None:
        j = i + step
        if 0 <= j < len(self._values):
            self._values[i], self._values[j] = self._values[j], self._values[i]
            self._commit()

    def _remove(self, i: int) -> None:
        del self._values[i]
        self._commit()

    def _add(self) -> None:
        new = [p for p in self._browse() if p not in self._values]
        if new:
            self._values += new
            self._commit()
