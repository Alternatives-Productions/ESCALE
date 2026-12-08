"""The Library tab — a picture wall of resources, in the spirit of Eagle.

What the artist sees:

- the **level** chips (this asset or shot · its sequence · the project);
- a strip of **category** chips and **tag** chips to narrow what is shown;
- the resources as a wall of **cards** with their picture (three sizes), or
  as a list;
- a right panel with a large preview, the **tags** (add, remove), a note,
  and where the resource came from.

Files and folders **dropped on the page** from a file manager are imported
(on a category's section: into that category); a card can be dragged out
onto a DCC. A frame range shows its frames when the mouse moves across its
picture.

All the rules (which folder is which level, what a frame range is, where a
tag is stored) are in ``library.py``; this file only shows and asks.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from qtpy.QtCore import QObject, QPointF, QRectF, QSize, Qt, Signal
from qtpy.QtGui import (QColor, QGuiApplication, QImage, QImageReader, QPainter,
                        QPainterPath, QPen, QPixmap)
from qtpy.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from escale.core import naming as core_naming
from escale.core import textures as core_textures
from escale.core import thumbs as core_thumbs
from escale.core.exceptions import EscaleError
from escale.gui import icons, theme
from escale.gui.dialogs import Modal, PillRow, field, line_edit, mark_state
from escale.gui import widgets as _widgets
from escale.gui.widgets import (
    Avatar,
    ChipRow,
    DragOut,
    ElidedLabel,
    EmptyState,
    FlowGridLayout,
    GroupHeader,
    KVRow,
    OlderRow,
    PathBar,
    Seg2,
    Tag,
    breakable,
    btn,
    clear_layout,
    edge,
    fmt_bytes,
    fold,
    label,
    right_panels,
    swap_widget,
)

from . import library as core_library

# the keyboard in the list (ESCALE 0.2.1 and later; an older one has no such
# helper: the page then works with the mouse only)
ListKeys = getattr(_widgets, "ListKeys", None)
if ListKeys is None:
    class ListKeys:                                  # noqa: D101 - a stand-in that does nothing
        def keys_reset(self):
            pass

        def key_row(self, *args, **kwargs):
            pass

        def keys_show_selected(self, scroll):
            pass

        def keys_press(self, event):
            return False

log = logging.getLogger(__name__)

DATE_FMT = "%Y-%m-%d %H:%M"
ALL = "__all__"
SIZES = {"s": (150, 96), "m": (204, 132), "l": (276, 180)}     # card min width, picture height
_COLUMNS = (("TYPE", 150), ("CONTENT", 200), ("DATE", 122), ("BY", 36))
_ROW_MARGINS = (38, 0, 16, 0)
_ROW_SPACING = 12
_ICON_W, _ICON_H = 46, 26
_PICTURE_KINDS = ("image", "hdri", "movie")
_KIND_ICONS = {"image": "image", "hdri": "sun", "movie": "film", "sequence": "layers",
               "geometry": "cube", "scene": "file", "document": "file", "audio": "file",
               "texture_set": "stack", "link": "open", "other": "file"}
# The colour roles of the application (theme.py, 2026-12-04). A downloaded
# plugin may be put in an older ESCALE: each role falls back to what that
# one has, so the page still opens there.
ACCENT = getattr(theme, "ACCENT", theme.RED)                 # the one main action, marks
SELECT = getattr(theme, "SELECT", theme.RED_SOFT)            # a selected row or card
SELECT_LINE = getattr(theme, "SELECT_LINE", theme.RED)       # the border of a selected card
DANGER = getattr(theme, "DANGER", theme.RED_HOVER)           # something is wrong
# the size scale (an older ESCALE has no such names: the values it drew then)
FS_XS, FS_SM, FS_MD, FS_BASE = (getattr(theme, n, v) for n, v in (
    ("FS_XS", 11), ("FS_SM", 12), ("FS_MD", 13), ("FS_BASE", 14)))
RADIUS_SM, RADIUS, RADIUS_LG = (getattr(theme, n, v) for n, v in (
    ("RADIUS_SM", 6), ("RADIUS", 10), ("RADIUS_LG", 14)))
_VIOLET = getattr(theme, "VIOLET", "#A98BF5")
_BLUE = getattr(theme, "BLUE", "#7FA8F5")
_TEAL = getattr(theme, "TEAL", "#4CC2C9")
_FLAG_DANGER = "#A8323A"   # the ground of a flag saying something is wrong (white text)

KIND_COLORS = {"image": theme.TYPE_COLORS["still"], "hdri": theme.WARN,
               "movie": theme.TYPE_COLORS["mov"], "sequence": theme.TYPE_COLORS["render"],
               "geometry": theme.SHOT_HUE, "scene": _VIOLET, "texture_set": _VIOLET,
               "link": theme.TYPE_COLORS["playblast"]}
LEVEL_COLORS = {"project": _TEAL, "sequence": theme.SHOT_HUE, "entity": theme.WARN}
TAG_HUE = _BLUE


def _mark_selected(row, on: bool) -> None:
    """The accent bar of a selected row, when the application has it."""
    mark = getattr(_widgets, "mark_selected", None)
    if mark is not None:
        mark(row, on)



def _global_pos(event):
    try:
        return event.globalPosition().toPoint()
    except AttributeError:  # pragma: no cover - Qt5 bindings
        return event.globalPos()


def _local_x(event) -> float:
    try:
        return event.position().x()
    except AttributeError:  # pragma: no cover - Qt5 bindings
        return float(event.x())


def _is_off_rule(level, category: str) -> bool:
    """The section of a texture set's files that are not named by the rule."""
    return bool(getattr(level, "textures", False)) and core_library.is_set_name(category)


def _range_badge(item) -> str:
    """What a picture says in its corner: ``1001–1120`` for frames,
    ``UDIM · 4`` for tiles."""
    if not item.frames:
        return ""
    if item.udim:
        return f"UDIM · {item.count}"
    a, b = item.frames
    return f"{a}–{b}"


def _number_of(item, source) -> str:
    """The frame or tile number of one file of a range (``""`` if unknown)."""
    try:
        return str(item.numbers[[str(f) for f in item.files].index(str(source))])
    except (ValueError, IndexError):
        return ""


def _content_text(item) -> str:
    """``1001–1120 · 120 frames · 34 MB`` — how much a resource stands for."""
    parts = []
    if item.frames:
        parts.append(core_library.frames_text(item))
    elif item.count != 1:
        parts.append(f"{item.count} files")
    parts.append("not reachable" if item.missing else fmt_bytes(item.size))
    return " · ".join(parts)


def _type_text(item) -> str:
    return f"{item.label} · {item.ext}" if item.ext else item.label


_FLAG_WARN = "#9A6B00"     # the amber of a flag drawn on a picture (white text reads on it)
_TILE_PICTURES = 60        # tiles of one map that get a picture (the rest show their number)


def _maps_html(maps) -> str:
    """The maps of a texture set, one per line; the tiles a map lacks next
    to the others are said in amber."""
    lines = []
    for row in maps:
        text = f"<b>{row.token}</b>&nbsp;&nbsp;{row.resolution}&nbsp;&nbsp;{row.color_space}"
        if row.udims:
            text += f" · {len(row.udims)} tile{'s' if len(row.udims) != 1 else ''}"
        if row.missing:
            text += (f' · <span style="color: {theme.WARN};">missing '
                     + ", ".join(str(u) for u in row.missing) + "</span>")
        lines.append(text)
    return "<br>".join(lines)


def _picture_source(item) -> Path | None:
    """The file a resource's picture is made from, when one can be."""
    src = item.preview
    if src is None or core_library.kind_of(src) not in _PICTURE_KINDS:
        return None
    return Path(src)


# ---------------------------------------------------------------------------
# Pictures, made off the interface's thread
# ---------------------------------------------------------------------------

class PictureJobs(QObject):
    """Makes the pictures on worker threads — reading a large image, or
    asking ffmpeg for a movie's frame, must never freeze the wall — and
    hands each back as ``ready(source, QImage or None)``. Pictures already
    made are kept for the session."""

    ready = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="escale-library")
        self._pending: set[str] = set()
        self._made: dict[str, QPixmap] = {}
        self.ready.connect(self._keep)

    def clear(self) -> None:
        """Forget the pictures made so far (a refresh: files may have changed)."""
        self._made.clear()

    def get(self, source) -> QPixmap | None:
        return self._made.get(str(source))

    def _keep(self, source: str, image) -> None:
        if image is not None:
            if len(self._made) > 600:                 # a long session: start again
                self._made.clear()
            self._made[source] = QPixmap.fromImage(image)

    def request(self, source, width: int = 560) -> None:
        key = str(source)
        if key in self._pending or key in self._made:
            return
        self._pending.add(key)

        def work():
            image = None
            try:
                preview = core_thumbs.media_thumbnail(Path(key))
                if preview is not None:
                    reader = QImageReader(str(preview))
                    reader.setAutoTransform(True)
                    size = reader.size()
                    if size.isValid() and size.width() > width:
                        reader.setScaledSize(size.scaled(
                            width, width, Qt.AspectRatioMode.KeepAspectRatio))
                    read = reader.read()
                    image = read if not read.isNull() else None
            except Exception:                         # a picture must never crash the page
                image = None
            self._pending.discard(key)
            self.ready.emit(key, image)               # queued to the interface's thread

        self._pool.submit(work)


class Picture(QWidget):
    """The picture of a resource: the image cover-fitted with round corners,
    or the kind's icon on a tinted ground. For a frame range, moving the
    mouse across it shows the frames (``scrubbed(index)`` asks the page for
    the picture of that frame)."""

    scrubbed = Signal(int)

    def __init__(self, height: int, hue: str, icon_name: str, radius: int = 9,
                 samples: int = 0, parent=None):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._hue, self._icon, self._radius = hue, icon_name, radius
        self._pixmap: QPixmap | None = None
        self._samples = samples
        self._at: int | None = None
        self.badge = ""                  # bottom right: a frame range
        self.flag = ""                   # top left: LINK / MISSING
        self.flag_color = _FLAG_DANGER
        if samples > 1:
            self.setMouseTracking(True)

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap
        self.update()

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        if self._samples > 1 and self.width() > 0:
            index = min(self._samples - 1,
                        max(0, int(_local_x(event) / self.width() * self._samples)))
            if index != self._at:
                self._at = index
                self.update()
                self.scrubbed.emit(index)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        if self._at is not None:
            self._at = None
            self.update()
            self.scrubbed.emit(-1)       # back to the resting picture

    def paintEvent(self, event) -> None:
        w, h = self.width(), self.height()
        if w <= 2 or h <= 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, w, h)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        p.setClipPath(path)
        p.fillRect(rect, QColor(theme.mix(theme.PANEL2, self._hue, 0.10)))
        if self._pixmap is not None and not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap((w - scaled.width()) // 2, (h - scaled.height()) // 2, scaled)
        else:
            size = max(20, min(40, h // 3))
            pm = icons.icon_pixmap(self._icon, self._hue, size)
            p.drawPixmap(QPointF((w - pm.width() / pm.devicePixelRatio()) / 2,
                                 (h - pm.height() / pm.devicePixelRatio()) / 2), pm)
        p.setFont(self.font())
        font = p.font()
        font.setPixelSize(FS_XS)
        font.setBold(True)
        p.setFont(font)
        metrics = p.fontMetrics()
        if self.badge:
            tw = metrics.horizontalAdvance(self.badge) + 12
            box = QRectF(w - tw - 6, h - 24, tw, 18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 170))
            p.drawRoundedRect(box, 5, 5)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), self.badge)
        if self.flag:
            tw = metrics.horizontalAdvance(self.flag) + 12
            box = QRectF(6, 6, tw, 18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.flag_color))
            p.drawRoundedRect(box, 5, 5)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), self.flag)
        if self._at is not None and self._samples > 1:      # where in the range we are
            x = (self._at + 0.5) / self._samples * w
            p.setPen(QPen(QColor(theme.INK), 2))
            p.drawLine(QPointF(x, h - 3), QPointF(x, h))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.hexa(theme.INK, 0.85)))
            p.drawRect(QRectF(0, h - 2, x, 2))
        p.end()


class _TileTarget:
    """Where the picture of one tile goes once it is made."""

    def __init__(self, view, number: int):
        self._view, self._number = view, number

    def set_pixmap(self, pixmap) -> None:
        self._view.set_tile_pixmap(self._number, pixmap)


class TileMapView(QWidget):
    """The UDIM tiles of a picture, drawn where they sit in the UV space:
    1001 bottom left, U to the right, V going up. A tile shows its picture
    and its number; a place with no file is a dashed box; a tile that some
    map of a texture set lacks has an amber frame. Moving over a tile shows
    it in the big picture (``hovered(number)``, -1 when the mouse leaves);
    a click keeps it there (``picked(number)``)."""

    hovered = Signal(int)
    picked = Signal(int)
    GAP = 4

    def __init__(self, tiles, width: int, hue: str, parent=None):
        super().__init__(parent)
        self._tiles, self._hue = tiles, hue
        self._grid = tiles.grid()
        columns = max(1, tiles.columns)
        self._cell = max(14, min(46, (width - (columns - 1) * self.GAP) // columns))
        self._pix: dict = {}
        self._over: int | None = None
        self._picked: int | None = None
        rows = len(self._grid)
        self.setFixedSize(columns * self._cell + (columns - 1) * self.GAP,
                          rows * self._cell + (rows - 1) * self.GAP)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_tile_pixmap(self, number: int, pixmap) -> None:
        self._pix[number] = pixmap
        self.update()

    def _rect(self, row: int, column: int) -> QRectF:
        step = self._cell + self.GAP
        return QRectF(column * step, row * step, self._cell, self._cell)

    def _at(self, event) -> int | None:
        try:
            pos = event.position()
        except AttributeError:  # pragma: no cover - Qt5 bindings
            pos = event.pos()
        step = self._cell + self.GAP
        column, row = int(pos.x() // step), int(pos.y() // step)
        if 0 <= row < len(self._grid) and 0 <= column < len(self._grid[row]) \
                and self._rect(row, column).contains(pos):
            return self._grid[row][column]
        return None

    def tile_tip(self, number: int) -> str:
        u, v = core_library.tile_uv(number)
        text = f"{number} · U{u + 1} V{v + 1}"
        if number not in self._tiles.tiles:
            return text + " · no file"
        lack = self._tiles.partial.get(number)
        return text + (f" · missing in {', '.join(lack)}" if lack else "")

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        number = self._at(event)
        if number != self._over:
            self._over = number
            self.setToolTip(self.tile_tip(number) if number is not None else "")
            self.update()
            self.hovered.emit(number if number in self._tiles.tiles else -1)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        if self._over is not None:
            self._over = None
            self.update()
        self.hovered.emit(self._picked if self._picked is not None else -1)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        number = self._at(event)
        if event.button() == Qt.MouseButton.LeftButton and number in self._tiles.tiles:
            self._picked = None if self._picked == number else number
            self.update()
            self.picked.emit(self._picked if self._picked is not None else -1)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = p.font()
        font.setFamily(theme.MONO)
        font.setPixelSize(9 if self._cell < 34 else 10)
        font.setBold(True)
        p.setFont(font)
        show_number = self._cell >= 28
        for r, row in enumerate(self._grid):
            for c, number in enumerate(row):
                rect = self._rect(r, c)
                inner = rect.adjusted(0.5, 0.5, -0.5, -0.5)
                there = number in self._tiles.tiles
                if not there:                              # a place with no file
                    pen = QPen(QColor(theme.LINE2), 1, Qt.PenStyle.DashLine)
                    p.setPen(pen)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(inner, 4, 4)
                    if show_number:
                        p.setPen(QColor(theme.FAINT))
                        p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), str(number))
                    continue
                path = QPainterPath()
                path.addRoundedRect(inner, 4, 4)
                p.save()
                p.setClipPath(path)
                p.fillRect(rect, QColor(theme.mix(theme.PANEL2, self._hue, 0.16)))
                pixmap = self._pix.get(number)
                if pixmap is not None and not pixmap.isNull():
                    side = int(self._cell)
                    scaled = pixmap.scaled(
                        side, side, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
                    p.drawPixmap(QPointF(rect.x() + (side - scaled.width()) / 2,
                                         rect.y() + (side - scaled.height()) / 2), scaled)
                    if show_number:                        # the number on a dark band
                        band = QRectF(rect.x(), rect.bottom() - 13, rect.width(), 13)
                        p.fillRect(band, QColor(0, 0, 0, 150))
                        p.setPen(QColor("#FFFFFF"))
                        p.drawText(band, int(Qt.AlignmentFlag.AlignCenter), str(number))
                elif show_number:
                    p.setPen(QColor(theme.MUTE))
                    p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), str(number))
                p.restore()
                partial = number in self._tiles.partial
                active = number in (self._over, self._picked)
                if active or partial:
                    color = theme.INK if active else theme.WARN
                    p.setPen(QPen(QColor(color), 1.5))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(rect.adjusted(0.75, 0.75, -0.75, -0.75), 4, 4)
        p.end()


def _mini_tag(text: str, color: str) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet(
        f"color: {color}; background: {theme.hexa(color, 0.14)}; border-radius: {RADIUS_SM}px;"
        f"padding: 0 6px; font-size: {FS_XS}px; font-weight: 700;")
    lab.setFixedHeight(17)
    lab.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return lab


def _publish_tag() -> QLabel:
    """PUBLISH on a texture set: the one lookdev reads. Set on the Export
    page; here it is only shown."""
    lab = _mini_tag("PUBLISH", theme.GREEN)
    lab.setToolTip("The set lookdev reads. The tag is set on the Export page.")
    return lab


class _Clickable(DragOut, QFrame):
    """What a card and a list row share: click selects, double-click opens,
    right-click asks for the menu, and it can be dragged out as files."""

    clicked = Signal()
    opened = Signal()
    menu_requested = Signal(object)   # global QPoint

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if self._drag_press(event):          # left press: decided on release
            return
        # emit last: the handler may rebuild the view and delete us
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(_global_pos(event))
        else:
            self.clicked.emit()

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        self._drag_move(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if self._drag_release(event):
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        # no super(): it would re-send a press and rebuild twice. Emit last.
        event.accept()
        self._drag_cancel()
        if event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit()


class ResourceCard(_Clickable):
    """One resource on the wall: its picture, its name, what it is, its
    first tags."""

    def __init__(self, item, selected: bool, picture_h: int, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("libCard")
        border = SELECT_LINE if selected else theme.LINE
        self.setStyleSheet(
            f"#libCard {{ background: {theme.PANEL2 if selected else theme.PANEL};"
            f"border: 1px solid {border}; border-radius: {RADIUS}px; }}"
            + ("" if selected else
               f"#libCard:hover {{ border-color: {theme.LINE2}; background: {theme.PANEL2}; }}"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(5, 5, 5, 8)
        lay.setSpacing(6)
        hue = KIND_COLORS.get(item.kind, theme.FAINT)
        scrub = item.kind == "sequence" and not item.missing
        self.samples = core_library.frame_samples(item) if scrub else []
        self.picture = Picture(picture_h, hue, _KIND_ICONS.get(item.kind, "file"),
                               samples=len(self.samples))
        if item.frames:
            self.picture.badge = _range_badge(item)
        elif item.kind == "texture_set":
            self.picture.badge = f"{item.count} files"
        if item.linked:
            self.picture.flag = "MISSING" if item.missing else "LINK"
            self.picture.flag_color = _FLAG_DANGER if item.missing else KIND_COLORS["link"]
        elif item.stray is not None:
            self.picture.flag, self.picture.flag_color = "UNRECOGNIZED", _FLAG_WARN
        elif item.strays:
            self.picture.flag = f"{item.strays} UNRECOGNIZED"
            self.picture.flag_color = _FLAG_WARN
        lay.addWidget(self.picture)

        text = QVBoxLayout()
        text.setContentsMargins(5, 0, 5, 0)
        text.setSpacing(4)
        name = ElidedLabel(item.name)
        name.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {FS_SM}px; font-weight: 600;'
            + (f"color: {theme.FAINT};" if item.missing else ""))
        name.setToolTip(item.name)
        text.addWidget(name)
        meta = QHBoxLayout()
        meta.setSpacing(6)
        meta.addWidget(_mini_tag(item.ext.upper() or item.label, hue if item.kind != "other"
                                 else theme.MUTE))
        if getattr(item, "published", False):      # the set lookdev reads
            meta.addWidget(_publish_tag())
        # the tags as one line that shortens with "…": a card is narrow
        words = ElidedLabel("  ".join(f"#{t}" for t in item.tags), "small")
        words.setStyleSheet(f"color: {TAG_HUE}; font-size: {FS_XS}px; font-weight: 600;")
        words.setToolTip(", ".join(item.tags))
        meta.addWidget(words, 1)
        text.addLayout(meta)
        lay.addLayout(text)


class LibraryRow(_Clickable):
    """One resource as a line of the list view."""

    def __init__(self, item, selected: bool, parent=None):
        super().__init__(parent)
        self.icon_label = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44)
        self.setObjectName("libRow")
        self.setStyleSheet(
            f"#libRow {{ background: {SELECT if selected else 'transparent'};"
            f"border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if selected else f"#libRow:hover {{ background: {theme.HOVER}; }}"))
        _mark_selected(self, selected)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(*_ROW_MARGINS)
        lay.setSpacing(_ROW_SPACING)
        widths = dict(_COLUMNS)
        hue = KIND_COLORS.get(item.kind, theme.FAINT)

        ico = QLabel()
        ico.setFixedSize(_ICON_W, _ICON_H)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setPixmap(icons.icon_pixmap(_KIND_ICONS.get(item.kind, "file"),
                                        theme.INK if selected else hue, 16))
        lay.addWidget(ico)
        self.icon_label = ico

        name_host = QWidget()
        nl = QHBoxLayout(name_host)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(8)
        name = ElidedLabel(item.name)
        name.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {FS_MD}px; font-weight: 600;'
            + (f"color: {theme.FAINT};" if item.missing else ""))
        nl.addWidget(name, 1)
        for tag in item.tags[:2]:                  # the name keeps most of the room
            nl.addWidget(_mini_tag(tag, TAG_HUE))
        if len(item.tags) > 2:
            more = label(f"+{len(item.tags) - 2}", "faint small")
            more.setToolTip(", ".join(item.tags))
            nl.addWidget(more)
        if item.linked:
            nl.addWidget(Tag("MISSING" if item.missing else "LINK",
                             DANGER if item.missing else KIND_COLORS["link"], mono=True))
        if getattr(item, "published", False):      # the set lookdev reads
            nl.addWidget(_publish_tag())
        lay.addWidget(name_host, 30)

        type_host = QWidget()
        tl = QHBoxLayout(type_host)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(Tag(_type_text(item), hue if item.kind != "other" else theme.MUTE,
                         mono=True))
        tl.addStretch(1)
        type_host.setFixedWidth(widths["TYPE"])
        lay.addWidget(type_host)

        # an ElidedLabel ignores its own width by design: the column is a
        # holder of the right width, or the name would take it
        content_host = QWidget()
        content_host.setFixedWidth(widths["CONTENT"])
        cl = QHBoxLayout(content_host)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(ElidedLabel(_content_text(item), "dim"))
        lay.addWidget(content_host)

        said = getattr(_widgets, "rel_time", None)       # "3 days ago" where ESCALE has it
        when = label((said(item.date) if said else item.date.strftime(DATE_FMT))
                     if item.date else "", "dim")
        if item.date:
            when.setToolTip(item.date.strftime(DATE_FMT))
        when.setFixedWidth(widths["DATE"])
        lay.addWidget(when)

        who = QWidget()
        wl = QHBoxLayout(who)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.addStretch(1)
        if item.user:
            av = Avatar(item.user, 18)
            av.setToolTip(item.user)
            wl.addWidget(av)
        who.setFixedWidth(widths["BY"])
        lay.addWidget(who)


class CardGrid(QWidget):
    """A wall of cards that folds into as many columns as the width allows.
    (A flow layout's height depends on its width, and that does not survive
    the box layouts around it: the room is claimed from the real width.)"""

    def __init__(self, min_width: int, parent=None):
        super().__init__(parent)
        self._flow = FlowGridLayout(min_width, 12, self)

    def add(self, widget: QWidget) -> None:
        self._flow.addWidget(widget)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        h = self._flow.heightForWidth(self.width())
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)
            self.updateGeometry()


class _Chip(QPushButton):
    """A chip of the filter strip: a category, or a tag (``# sky``)."""

    def __init__(self, text: str, on: bool, color: str | None = None, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        accent = color or theme.INK
        if on:
            self.setStyleSheet(
                f"QPushButton {{ background: "
                f"{theme.hexa(color, 0.18) if color else 'rgba(255,255,255,0.12)'};"
                f"color: {theme.INK}; border: 1px solid {color or SELECT_LINE};"
                f"border-radius: 13px; padding: 0 11px; font-weight: 700; font-size: {FS_SM}px; }}")
        else:
            self.setStyleSheet(
                f"QPushButton {{ background: {theme.PANEL}; color: {theme.MUTE};"
                f"border: 1px solid {theme.LINE}; border-radius: 13px; padding: 0 11px;"
                f"font-weight: 600; font-size: {FS_SM}px; }}"
                f"QPushButton:hover {{ color: {accent}; border-color: {theme.LINE2}; }}")


class ImportDialog(Modal):
    """Where do these files go? The level, the category (an existing one or
    a new name), copy or link, tags, a note. ``result_data`` = ``{"level":
    index, "category", "link", "tags", "comment"}``."""

    def __init__(self, parent, names: list[str], levels: list, current: int = 0,
                 category: str = ""):
        super().__init__(parent, "Import into the library",
                         f"{len(names)} item{'s' if len(names) != 1 else ''}", wide=True)
        self.result_data = None
        self._levels = levels
        shown = ", ".join(names[:3]) + (f"  + {len(names) - 3} more" if len(names) > 3 else "")
        what = ElidedLabel(shown, "dim small")
        what.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {FS_SM}px; color: {theme.MUTE};')
        self.body.addWidget(what)

        options = [(str(i), f"{lv.title} · {lv.label}", LEVEL_COLORS.get(lv.kind))
                   for i, lv in enumerate(levels)]
        self.level = PillRow(options, str(current), wrap=len(options) > 2)
        self.level.changed.connect(lambda _: self._fill_categories())
        self.body.addWidget(field("For", self.level,
                                  "who can use it: this asset or shot, its sequence, everybody"))

        self._cat_host = QWidget()
        self._cat_lay = QVBoxLayout(self._cat_host)
        self._cat_lay.setContentsMargins(0, 0, 0, 0)
        self._cat_lay.setSpacing(6)
        self.category = line_edit("HDRI", mono=True, text=category)
        self.category.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field("Category", self._cat_host,
                                  "a folder in that level · pick one or type a new name"))

        self.mode = PillRow([("copy", "Copy into the project", None),
                             ("link", "Link only", None)], "copy")
        self.mode.changed.connect(lambda _: self._sync())
        self.hint = label("", "faint small")
        self.hint.setWordWrap(True)
        mode_box = QWidget()
        ml = QVBoxLayout(mode_box)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        ml.addWidget(self.mode)
        ml.addWidget(self.hint)
        self.body.addWidget(field("How", mode_box))

        self.tags = line_edit("sky, sunset")
        self.tags.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field("Tags", self.tags, "optional · commas between tags"))
        self.comment = line_edit("what it is, where it comes from")
        self.body.addWidget(field("Note", self.comment, "optional"))

        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.go = btn("Import", accent=True)
        self.go.clicked.connect(self._import)
        self.foot.addWidget(self.go)
        self._fill_categories()
        self.category.setFocus()

    def _level(self):
        return self._levels[int(self.level.value() or 0)]

    def _fill_categories(self) -> None:
        clear_layout(self._cat_lay)
        existing = core_library.categories(self._level())
        if existing:
            current = self.category.text().strip()
            pills = PillRow([(c, c, None) for c in existing],
                            current if current in existing else "", wrap=True)
            pills.changed.connect(self.category.setText)
            self._cat_lay.addWidget(pills)
        self._cat_lay.addWidget(self.category)
        self._sync()

    def _tags(self) -> list | None:
        try:
            return core_library.split_tags(self.tags.text())
        except core_library.LibraryError:
            return None

    def _sync(self) -> None:
        text = self.category.text().strip()
        try:
            core_library.category_path(text)
            ok = True
        except core_library.LibraryError:
            ok = False
        tags_ok = self._tags() is not None
        mark_state(self.category, "" if text == "" else ("valid" if ok else "invalid"))
        mark_state(self.tags, "" if not self.tags.text().strip()
                   else ("valid" if tags_ok else "invalid"))
        self.go.setEnabled(ok and tags_ok)
        self.hint.setText(
            "The files are copied: the project holds everything it needs."
            if self.mode.value() == "copy" else
            "Nothing is copied: the library remembers where the files are. They show "
            "as missing when that place is not reachable.")

    def _import(self) -> None:
        self.result_data = {"level": int(self.level.value() or 0),
                            "category": self.category.text().strip(),
                            "link": self.mode.value() == "link",
                            "tags": self._tags() or [],
                            "comment": self.comment.text().strip()}
        self.accept()


def _image_resolution(path) -> str:
    """``4K`` from a picture's width, when the name does not say ("" if
    the picture cannot be read)."""
    try:
        size = QImageReader(str(path)).size()
    except Exception:
        return ""
    if not size.isValid() or size.width() < 512:
        return ""
    return f"{max(1, round(size.width() / 1024))}K"


class RenameTextureDialog(Modal):
    """Give a file of a texture set its name in the convention: which map
    it is, its resolution, its colour space — pre-filled with what its
    present name says. ``result_data`` = ``{"type", "resolution",
    "color_space"}``."""

    def __init__(self, parent, asset, item, resolution: str = "", maps: dict | None = None):
        tiles = len(item.files)
        super().__init__(parent, "Rename to the convention",
                         f"{tiles} tile{'s' if tiles != 1 else ''}" if item.udim else "texture",
                         wide=True)
        self.result_data = None
        self._asset, self._stray = asset, item.stray
        guess = item.stray.guess
        self._cs_touched = bool(guess.color_space)
        now = ElidedLabel(item.name)
        now.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {FS_MD}px; font-weight: 600;')
        now.setToolTip(item.name)
        self.body.addWidget(now)
        why = label(item.stray.reason, "small")
        why.setWordWrap(True)
        why.setStyleSheet(f"color: {theme.WARN};")
        self.body.addWidget(why)

        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        self._maps = dict(maps or core_naming.TEXTURE_TYPES)   # the rule's, then the project's own
        tokens = list(self._maps)
        self.types = PillRow([(t, t, None) for t in tokens],
                             guess.texture_type if guess.texture_type in tokens else "",
                             mono=True, wrap=True, cell=72)     # short words: many to a row
        for token, (pill, _hue) in getattr(self.types, "_buttons", {}).items():
            pill.setToolTip(self._maps.get(token, "") or "a map added to this project")
        self.types.changed.connect(self._pick_type)
        bl.addWidget(self.types)
        self.type_edit = line_edit("DIFF", mono=True, text=guess.texture_type)
        self.type_edit.textChanged.connect(lambda _: self._sync())
        bl.addWidget(self.type_edit)
        self.meaning = label("", "faint small")       # "DIFF = Base color"
        self.meaning.setWordWrap(True)
        bl.addWidget(self.meaning)
        # a name that is not a map yet: it can be added to the project
        self.new_label = line_edit("what it is — second base color (optional)")
        self.new_label.setVisible(False)
        bl.addWidget(self.new_label)
        self.body.addWidget(field(
            "Map", box, "pick one · ISO_<name> for a mask · or type a new name (DIFF2)"))

        res = guess.resolution or resolution
        options = ["1K", "2K", "4K"] + ([res] if res and res not in ("1K", "2K", "4K") else [])
        self.res = PillRow([(r, r, None) for r in options], res, mono=True)
        self.res.changed.connect(lambda _: self._sync())
        self.body.addWidget(field(
            "Resolution", self.res,
            "" if guess.resolution else ("read from the picture" if resolution
                                         else "the name does not say")))

        spaces = list(core_textures.COLOR_SPACES)
        cs = guess.color_space or core_textures.default_color_space(asset, guess.texture_type)
        if cs not in spaces:
            spaces.append(cs)
        self.cs = PillRow([(c, c, None) for c in spaces], cs, mono=True)
        self.cs.changed.connect(self._pick_cs)
        self.body.addWidget(field("Colour space", self.cs,
                                  "a colour map: the project's · anything else: raw"))

        self.becomes = label("", "small")
        self.becomes.setWordWrap(True)
        self.body.addWidget(field("Becomes", self.becomes))

        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.go = btn("Rename", accent=True)
        self.go.clicked.connect(self._rename)
        self.foot.addWidget(self.go)
        self._sync()

    def _pick_type(self, token: str) -> None:
        self.type_edit.setText(token)

    def _pick_cs(self, _value: str) -> None:
        self._cs_touched = True
        self._sync()

    def is_new_map(self) -> bool:
        """The name typed is not a map yet, and can become one of the project's."""
        token = self.type_edit.text().strip()
        return token not in self._maps and not token.startswith("ISO_") \
            and core_library.can_be_new_map(token)

    def values(self) -> dict:
        out = {"type": self.type_edit.text().strip(), "resolution": self.res.value(),
               "color_space": self.cs.value()}
        if self.is_new_map():                       # " " = add it, without a description
            out["new_map"] = self.new_label.text().strip() or " "
        return out

    def check(self) -> tuple[str, str]:
        """``(new name, problem)`` for what is chosen now."""
        v = self.values()
        tile = core_textures.UDIM_TOKEN if self._stray.udims else None
        allow = {"allow": [v["type"]]} if self.is_new_map() else {}
        try:
            name = core_textures.texture_filename(
                self._asset, v["resolution"], v["type"], v["color_space"], tile,
                self._stray.guess.extension, **allow)
        except core_textures.TextureError as exc:
            return "", str(exc)
        folder = Path(self._stray.files[0]).parent
        tiles = self._stray.udims or (None,)
        taken = [u for u in tiles if (folder / core_textures.texture_filename(
            self._asset, v["resolution"], v["type"], v["color_space"], u,
            self._stray.guess.extension, **allow)).exists()]
        if taken:
            return name, "already in this set" + (
                f" (tile {', '.join(str(u) for u in taken[:4])})" if taken[0] else "")
        return name, ""

    def _sync(self) -> None:
        token = self.type_edit.text().strip()
        known = token in self._maps or core_naming.is_texture_type(token)
        new = self.is_new_map()
        if not self._cs_touched and (known or new):
            want = core_textures.default_color_space(self._asset, token)
            if want != self.cs.value() and want in self.cs._buttons:
                self.cs.set_value(want)
        mark_state(self.type_edit, "" if not token else
                   ("valid" if known or new else "invalid"))
        self.new_label.setVisible(new)
        if token in self._maps:
            self.meaning.setText(f"{token} = {self._maps[token] or 'a map added to this project'}")
        elif token.startswith("ISO_") and core_naming.is_texture_type(token):
            self.meaning.setText(f"{token} = a mask map called {token[4:]}")
        elif new:
            self.meaning.setText(
                f"{token} is not a map yet: renaming adds it to the project, and every "
                f"asset can then use it.")
        else:
            self.meaning.setText("pick a map above, type ISO_<name> for a mask, or a new "
                                 "name: capitals and digits, 2 to 8 (DIFF2, DIRT)")
        self.go.setText(f"Add {token} and rename" if new else "Rename")
        if self.types.value() != (token if token in self._maps else ""):
            self.types.set_value(token if token in self._maps else "")
        name, problem = self.check()
        color = DANGER if problem else theme.OK
        self.becomes.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {FS_SM}px; color: {color};')
        self.becomes.setText(breakable(name) + (f"  —  {problem}" if name and problem
                                                else problem if problem else ""))
        self.go.setEnabled(not problem)

    def _rename(self) -> None:
        self.result_data = self.values()
        self.accept()


class MoveDialog(Modal):
    """Send a resource to another category of its level (an existing one or
    a new name). ``result_data`` = ``{"category"}``."""

    def __init__(self, parent, level, item):
        super().__init__(parent, "Move to a category", f"{level.title} · {level.label}")
        self.result_data = None
        what = ElidedLabel(item.name)
        what.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {FS_MD}px; font-weight: 600;')
        self.body.addWidget(what)
        if item.stray is not None:
            hint = label("Out of the texture set: it stays with the asset, beside the sets.",
                         "dim small")
            hint.setWordWrap(True)
            self.body.addWidget(hint)
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        existing = [c for c in core_library.categories(level) if c != item.category]
        self.category = line_edit("references", mono=True)
        if existing:
            pills = PillRow([(c, c, None) for c in existing], "", wrap=True)
            pills.changed.connect(self.category.setText)
            bl.addWidget(pills)
        bl.addWidget(self.category)
        self.category.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field("Category", box, "pick one or type a new name"))
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.go = btn("Move", accent=True)
        self.go.clicked.connect(self._move)
        self.foot.addWidget(self.go)
        self._sync()
        self.category.setFocus()

    def _sync(self) -> None:
        text = self.category.text().strip()
        try:
            ok = bool(core_library.category_path(text))
        except core_library.LibraryError:
            ok = False
        mark_state(self.category, "" if not text else ("valid" if ok else "invalid"))
        self.go.setEnabled(ok)

    def _move(self) -> None:
        self.result_data = {"category": self.category.text().strip()}
        self.accept()


class LibraryPage(ListKeys, QWidget):
    """The wall (or the list) of a level's resources + the details panel.
    The sections and what they hold take the keyboard: Up / Down, Right /
    Left to unfold and fold a section, the four arrows on the wall, Enter
    to open."""

    open_requested = Signal(str)
    follows_entity = True            # the shell keeps this tab when the selection changes

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        ui = window.user_settings.get("ui") if isinstance(
            window.user_settings.get("ui"), dict) else {}
        self.view = ui.get("library_view") if ui.get("library_view") in ("grid", "list") \
            else "grid"
        self.size = ui.get("library_size") if ui.get("library_size") in SIZES else "m"
        self.level_kind: str | None = None       # entity | sequence | project
        self.category = ALL                       # the category chip that is on
        self.tags_on: list[str] = []              # the tag chips that are on (all must match)
        self.query = ""
        self.sel: tuple | None = None             # (category, name)
        self.sel_header: str | None = None        # the section whose LINE has the keyboard
        self._unfolded: set[str] = set()              # sections unfolded (closed until opened)
        self.keys_reset()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("ring", "off")           # the selected line or card shows the keyboard
        self._older_open = False                  # older texture sets shown
        self._levels: list = []
        self._entity_key = None
        self._waiting: dict[str, list] = {}       # picture source -> widgets waiting for it
        self._preview = None                      # the right panel's Picture
        self._items: list = []                    # what is listed now (for the tests, the keys)
        self.setAcceptDrops(True)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.searched.connect(self._search)
        self._chips_host = QWidget()
        ch = QHBoxLayout(self._chips_host)
        ch.setContentsMargins(0, 0, 0, 0)
        self.pathbar.add_right(self._chips_host)
        main.addWidget(self.pathbar)

        # the filter strip: categories, tags — and how the wall is drawn
        strip = QWidget()
        edge(strip, "bottom")
        rows = QVBoxLayout(strip)
        rows.setContentsMargins(theme.GUTTER, 8, theme.GUTTER, 8)
        rows.setSpacing(6)
        sl = QHBoxLayout()
        sl.setSpacing(10)
        self._filters = self._chip_strip()           # the categories
        sl.addWidget(self._filters, 1)
        self._size_seg = ChipRow([("s", "S"), ("m", "M"), ("l", "L")], self.size)
        self._size_seg.setToolTip("Size of the pictures")
        self._size_seg.changed.connect(self._set_size)
        sl.addWidget(self._size_seg)
        self._view_seg = Seg2([("grid", "grid"), ("list", "list")], self.view)
        self._view_seg.changed.connect(self._set_view)
        sl.addWidget(self._view_seg)
        rows.addLayout(sl)
        self._tag_strip = self._chip_strip()         # the tags, on their own line
        rows.addWidget(self._tag_strip)
        main.addWidget(strip)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # the page takes the keys
        main.addWidget(self.scroll, 1)

        footer = QWidget()
        footer.setFixedHeight(theme.FOOTER_H)
        edge(footer, "top")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(theme.GUTTER, 0, theme.GUTTER, 0)
        fl.setSpacing(theme.SPACE)
        self._where = ElidedLabel("", "faint small")
        self._where.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {FS_SM}px; color: {theme.FAINT};')
        fl.addWidget(self._where, 1)
        new_cat = btn("New category", "folder")
        new_cat.clicked.connect(self.new_category)
        fl.addWidget(new_cat)
        folder_imp = btn("Import folder…", "folderOpen")
        folder_imp.clicked.connect(lambda *_: self.import_files(folder=True))
        fl.addWidget(folder_imp)
        imp = btn("Import…", "download", primary=True)
        imp.setToolTip("Bring files into the library — or drop files and folders on the page")
        imp.clicked.connect(lambda *_: self.import_files())
        fl.addWidget(imp)
        main.addWidget(footer)

        main_host = QWidget()
        main_host.setLayout(main)
        lay.addWidget(main_host, 1)

        insp_wrap = QWidget()
        wl = QHBoxLayout(insp_wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        self.insp = QWidget()
        wl.addWidget(right_panels().grip_for(self.insp))
        self.insp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.insp.setObjectName("insp")
        self.insp.setStyleSheet(f"#insp {{ background: {theme.PANEL}; }}")
        self._insp_lay = QVBoxLayout(self.insp)
        self._insp_lay.setContentsMargins(0, 0, 0, 0)
        self._insp_lay.setSpacing(0)
        wl.addWidget(self.insp)
        lay.addWidget(insp_wrap)

        self._drop_hint = QLabel("Drop files or folders to import them", self.scroll)
        self._drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop_hint.setStyleSheet(
            f"background: {theme.hexa(ACCENT, 0.10)}; border: 2px dashed {ACCENT};"
            f"border-radius: {RADIUS_LG}px; color: {theme.INK}; font-weight: 700; font-size: {FS_BASE}px;")
        self._drop_hint.hide()

        self.pictures = PictureJobs(self)
        self.pictures.ready.connect(self._picture_ready)

    @staticmethod
    def _chip_strip() -> QScrollArea:
        """A one-line strip of chips; the wheel scrolls it when it is long."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setFixedHeight(28)
        return area

    # -- state ---------------------------------------------------------------

    def reset(self) -> None:
        self.level_kind, self.query, self.sel = None, "", None
        self.sel_header = None
        self.category, self.tags_on = ALL, []

    # -- keyboard --------------------------------------------------------------

    def _key(self, row, select, selected, **more) -> None:
        """Register a line or a card for the keyboard (an ESCALE whose helper
        does not know an option yet: the row is simply not registered)."""
        try:
            self.key_row(row, select, selected, **more)
        except TypeError:
            pass

    def _select_header(self, category: str) -> None:
        """The keyboard is on a section's own line."""
        self.sel_header = category
        self.render_content()

    def keyPressEvent(self, event) -> None:
        if self.keys_press(event):
            event.accept()
        else:
            super().keyPressEvent(event)

    def _remember(self, key: str, value) -> None:
        keep = getattr(self.win, "_remember_ui", None)
        if callable(keep):
            keep(key, value)

    def _search(self, text: str) -> None:
        self.query = text
        self.render_content()

    def _entity(self):
        vm = self.win.entity
        return vm.entity if vm is not None else None

    def level(self):
        """The level being shown: the chosen one while it still applies, else
        the nearest to what is selected."""
        self._levels = core_library.levels_for(self.win.pvm.project, self._entity())
        chosen = next((lv for lv in self._levels if lv.kind == self.level_kind), None)
        return chosen or self._levels[0]

    def _set_level(self, kind: str) -> None:
        self.level_kind = kind
        self.sel, self.category, self.tags_on = None, ALL, []
        self.render()

    def _set_category(self, category: str) -> None:
        self.category = category
        self.render_content()

    def _toggle_tag(self, tag: str) -> None:
        if tag in self.tags_on:
            self.tags_on.remove(tag)
        else:
            self.tags_on.append(tag)
        self.render_content()

    def _clear_tags(self) -> None:
        self.tags_on = []
        self.render_content()

    def _set_size(self, size: str) -> None:
        self.size = size if size in SIZES else "m"
        self._remember("library_size", self.size)
        self.render_content()

    def _set_view(self, view: str) -> None:
        self.view = view
        self._remember("library_view", view)
        self.render_content()

    # -- rendering -----------------------------------------------------------

    def render(self) -> None:
        vm = self.win.entity
        key = vm.id if vm is not None else None
        if key != self._entity_key:                  # another asset or shot: its own level
            self._entity_key = key
            self.reset()
        level = self.level()
        # the project and the tab are said elsewhere: only the level in view
        crumbs = [{"label": f"{level.title} · {level.label}", "icon": "folder"}]
        self.pathbar.set_crumbs(crumbs)
        self.render_content()

    def on_refresh(self, current: bool) -> None:
        """The window's Refresh (F5): the files are re-listed by the next
        render anyway; the pictures kept for the session are made again."""
        self.pictures.clear()

    def _matches(self, item) -> bool:
        q = self.query.lower()
        words = [item.name, item.category, *item.tags]
        if item.stray is not None:                   # found by typing "unrecognized"
            words.append(core_library.UNRECOGNIZED)
        if q and not any(q in w.lower() for w in words):
            return False
        have = {t.lower() for t in item.tags}
        return all(t.lower() in have for t in self.tags_on)

    def render_content(self) -> None:
        level = self.level()
        self._waiting = {}
        self.keys_reset()
        self._size_seg.setVisible(self.view == "grid")
        clear_layout(self._chips_host.layout())
        options = []
        for lv in self._levels:
            try:
                n = core_library.count(lv)
            except OSError:
                n = 0
            options.append((lv.kind, lv.title, n))
        chips = ChipRow(options, level.kind)
        chips.changed.connect(self._set_level)
        self._chips_host.layout().addWidget(chips)
        try:
            shown_root = Path(level.root).relative_to(self.win.pvm.project.root).as_posix()
        except ValueError:
            shown_root = str(level.root)
        self._where.setText(shown_root + "/")
        self._where.setToolTip(str(level.root))

        try:
            groups = core_library.list_library(level)
        except OSError as exc:
            self._items = []
            self._fill_filters([], {})
            swap_widget(self.scroll, EmptyState("layers", f"Cannot read the library: {exc}"))
            self._render_insp(level, None)
            return
        tag_counts: dict[str, int] = {}
        for _c, items in groups:
            for item in items:
                for tag in item.tags:
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1
        self.tags_on = [t for t in self.tags_on if t in tag_counts]
        names = [c for c, _i in groups]
        if self.category != ALL and self.category not in names:
            self.category = ALL
        self._fill_filters(groups, tag_counts)

        every_item = [i for _c, items in groups for i in items]
        if self.category != ALL:
            groups = [(c, items) for c, items in groups if c == self.category]
        filtering = bool(self.query or self.tags_on)
        groups = [(c, [i for i in items if self._matches(i)]) for c, items in groups]
        if filtering:
            groups = [(c, items) for c, items in groups if items]
        self._items = [i for _c, items in groups for i in items]

        if not groups or (filtering and not self._items):
            empty_library = not every_item
            text = (f"No resource for this {level.title.lower()} yet. Press Import…, or drop "
                    f"files or folders here: HDRIs, texture packs, scans, references…"
                    if empty_library else "Nothing matches the search and the tags chosen.")
            swap_widget(self.scroll, EmptyState(
                "layers", text, title="The library is empty" if empty_library else ""))
            self._render_insp(level, None)
            return

        cur = next((i for i in self._items if (i.category, i.name) == self.sel), None)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(theme.GUTTER, 16, theme.GUTTER, 20)
        lay.setSpacing(6)
        if self.view == "list":
            lay.addWidget(self._list_table(level, groups, cur))
        else:
            for category, items in groups:
                self._wall_section(lay, level, category, items, cur)
        lay.addStretch(1)
        swap_widget(self.scroll, host)
        self.keys_show_selected(self.scroll)
        self._render_insp(level, cur)

    def _fill_filters(self, groups, tag_counts: dict) -> None:
        """The strip under the path bar: All and one chip per category, then
        one chip per tag (several tags narrow the wall together)."""
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        total = sum(len(items) for _c, items in groups)
        chip = _Chip(f"All  {total}", self.category == ALL)
        chip.clicked.connect(lambda *_: self._set_category(ALL))
        row.addWidget(chip)
        for category, items in groups:
            text = core_library.category_title(self.level(), category)
            chip = _Chip(f"{text}  {len(items)}", self.category == category)
            chip.clicked.connect(lambda *_, c=category: self._set_category(c))
            row.addWidget(chip)
        row.addStretch(1)
        self._filters.setWidget(host)

        tags_host = QWidget()
        trow = QHBoxLayout(tags_host)
        trow.setContentsMargins(0, 0, 0, 0)
        trow.setSpacing(6)
        tags_label = label("TAGS", "sec-title")
        trow.addWidget(tags_label)
        ordered = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))
        for tag, n in ordered:
            chip = _Chip(f"# {tag}  {n}", tag in self.tags_on, TAG_HUE)
            chip.setToolTip("Show only the resources carrying this tag "
                            "(several tags narrow it further)")
            chip.clicked.connect(lambda *_, t=tag: self._toggle_tag(t))
            trow.addWidget(chip)
        if self.tags_on:
            clear = _Chip("clear", False)
            clear.clicked.connect(lambda *_: self._clear_tags())
            trow.addWidget(clear)
        trow.addStretch(1)
        self._tag_strip.setWidget(tags_host)
        self._tag_strip.setVisible(bool(tag_counts))

    def _section_head(self, level, category: str, items) -> GroupHeader:
        is_sets = category == core_library.TEXTURE_SETS
        off_rule = _is_off_rule(level, category)
        title = category or "Loose files"
        hue = _VIOLET if is_sets else theme.FAINT if not category \
            else LEVEL_COLORS.get(level.kind, theme.FAINT)
        n = len(items)
        count = f"{n} item{'s' if n != 1 else ''}" if n else "empty — drop files here"
        if is_sets:
            count = f"{n} version{'s' if n != 1 else ''} · versioned as a whole"
            if core_library.CORE_TOO_OLD:            # said, never hidden
                count, hue = core_library.CORE_TOO_OLD, theme.WARN
        if off_rule:                             # in a texture set, not named by the rule
            title, hue = core_library.category_title(level, category), theme.WARN
            count = (f"{n} file{'s' if n != 1 else ''} the naming rule does not recognise — "
                     f"rename them, or move what is not a texture")
        newest = max((i.date for i in items if getattr(i, "date", None)), default=None)
        try:        # a closed section says when it last moved (ESCALE 0.2.1 and later)
            head = GroupHeader(title, count, hue, category in self._unfolded, flat=True,
                               when=newest)
        except TypeError:
            head = GroupHeader(title, count, hue, category in self._unfolded, flat=True)
        head.setProperty("category", category)        # a drop on it targets the category
        head.toggled.connect(lambda o, c=category: self._toggle(c, o))
        head.menu_requested.connect(lambda pos, c=category: self._category_menu(pos, c))
        on_line = self.sel_header == category
        if on_line and hasattr(head, "set_selected"):
            head.set_selected(True)
        open_ = category in self._unfolded
        self._key(head, lambda c=category: self._select_header(c), on_line,
                  toggle=lambda c=category, o=open_: self._toggle(c, not o), is_open=open_)
        return head

    def _visible(self, category: str, items) -> tuple[list, list]:
        """What a section shows, and the older texture sets it folds."""
        if category != core_library.TEXTURE_SETS:
            return list(items), []
        return fold(list(items), lambda i: (i.category, i.name) == self.sel)

    def _wall_section(self, lay, level, category: str, items, cur) -> None:
        lay.addWidget(self._section_head(level, category, items))
        if category not in self._unfolded:
            return
        shown, older = self._visible(category, items)
        min_w, picture_h = SIZES[self.size]
        grid = CardGrid(min_w)
        grid.setProperty("category", category)
        for item in shown + (older if self._older_open else []):
            picked = item is cur and self.sel_header is None
            card = ResourceCard(item, selected=picked, picture_h=picture_h)
            card.setProperty("category", category)
            self._wire(card, level, item)
            # the keyboard: the four arrows on the wall, Enter opens, Up from
            # the first line of cards goes back to the section's line
            self._key(card, lambda i=item: self._select(i), picked,
                      open_=lambda i=item: self._open(i),
                      parent=lambda c=category: self._select_header(c),
                      grid=f"wall:{category}",
                      cols=getattr(grid._flow, "columns", lambda: 1))
            self._give_picture(card.picture, item, width=min_w * 2)
            if card.samples:
                card.picture.scrubbed.connect(
                    lambda index, c=card, i=item: self._scrub(c.picture, c.samples, i, index))
            grid.add(card)
        if shown or self._older_open:
            lay.addWidget(grid)
        if older:
            fold_row = OlderRow(len(older), self._older_open, indent=10, card=True)
            fold_row.toggled.connect(self._toggle_older)
            lay.addWidget(fold_row)
        lay.addSpacing(10)

    def _list_table(self, level, groups, cur) -> QFrame:
        table = QFrame()
        table.setObjectName("card")
        table.setStyleSheet(
            f"#card {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f"border-radius: {RADIUS_LG}px; }}")
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        tl.addWidget(self._header())
        for category, items in groups:
            head = self._section_head(level, category, items)
            head.setStyleSheet(f"GroupHeader {{ background: {theme.PANEL2}; }}")
            head.layout().setContentsMargins(12, 0, 12, 0)
            tl.addWidget(head)
            if category not in self._unfolded:
                continue
            shown, older = self._visible(category, items)
            for item in shown + (older if self._older_open else []):
                picked = item is cur and self.sel_header is None
                row = LibraryRow(item, selected=picked)
                row.setProperty("category", category)
                self._wire(row, level, item)
                self._key(row, lambda i=item: self._select(i), picked,
                          open_=lambda i=item: self._open(i),
                          parent=lambda c=category: self._select_header(c))
                self._give_picture(row.icon_label, item, width=_ICON_W * 3, small=True)
                tl.addWidget(row)
            if older:
                fold_row = OlderRow(len(older), self._older_open, indent=_ROW_MARGINS[0])
                fold_row.toggled.connect(self._toggle_older)
                tl.addWidget(fold_row)
        return table

    def _header(self) -> QWidget:
        head = QWidget()
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setFixedHeight(38)
        head.setObjectName("libHead")
        head.setStyleSheet(
            f"#libHead {{ background: {theme.PANEL2}; border-bottom: 1px solid {theme.LINE};"
            f"border-top-left-radius: {RADIUS_LG}px; border-top-right-radius: {RADIUS_LG}px; }}")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(_ROW_MARGINS[0] + _ICON_W + _ROW_SPACING, 0, _ROW_MARGINS[2], 0)
        hl.setSpacing(_ROW_SPACING)
        hl.addWidget(label("NAME", "sec-title"), 30)
        for text, width in _COLUMNS:
            col = label(text, "sec-title")
            if text == "BY":
                col.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            col.setFixedWidth(width)
            hl.addWidget(col)
        return head

    def _wire(self, widget, level, item) -> None:
        widget.drag_paths = [str(f) for f in item.files]
        widget.clicked.connect(lambda i=item: self._select(i))
        widget.opened.connect(lambda i=item: self._open(i))
        widget.menu_requested.connect(lambda pos, i=item: self._item_menu(pos, level, i))

    # -- pictures ------------------------------------------------------------

    def _show(self, target, pixmap: QPixmap, small: bool) -> None:
        if small:
            target.setPixmap(pixmap.scaled(
                _ICON_W, _ICON_H, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation).copy(0, 0, _ICON_W, _ICON_H))
        else:
            target.set_pixmap(pixmap)

    def _give_picture(self, target, item, width: int, small: bool = False,
                      source: Path | None = None) -> None:
        """Put a resource's picture on *target* (a `Picture`, or a row's
        small label): at once when it is already made, else when the
        background job has made it."""
        src = source or _picture_source(item)
        if src is None or item.missing:
            return
        ready = self.pictures.get(src)
        if ready is not None:
            self._show(target, ready, small)
            return
        if core_thumbs.cached_thumbnail(src) is None and not core_thumbs.available_tool():
            return                                   # a movie or an EXR, and no tool
        self._waiting.setdefault(str(src), []).append((target, small))
        self.pictures.request(src, max(width, 240))

    def _picture_ready(self, source: str, image) -> None:
        pixmap = self.pictures.get(source)
        for target, small in self._waiting.pop(source, []):
            if pixmap is None:
                continue
            try:
                self._show(target, pixmap, small)
            except RuntimeError:                     # the card was rebuilt meanwhile
                continue

    def _scrub(self, picture, samples: list, item, index: int) -> None:
        """The mouse moved across a frame range: show that frame (or, with
        -1, go back to the resting picture)."""
        if index < 0:
            source = _picture_source(item)
        else:
            source = samples[index] if 0 <= index < len(samples) else None
        if source is None:
            return
        number = _number_of(item, source) if index >= 0 else ""
        picture.badge = number or _range_badge(item)   # which frame or tile is shown
        picture.update()
        ready = self.pictures.get(source)
        if ready is not None:
            picture.set_pixmap(ready)
            return
        if core_thumbs.cached_thumbnail(source) is None and not core_thumbs.available_tool():
            return
        waiting = self._waiting.setdefault(str(source), [])
        if (picture, False) not in waiting:
            waiting.append((picture, False))
        self.pictures.request(source, 560)

    def _toggle(self, category: str, open_: bool) -> None:
        (self._unfolded.add if open_ else self._unfolded.discard)(category)
        self.render_content()

    def _toggle_older(self, open_: bool) -> None:
        self._older_open = bool(open_)
        self.render_content()

    def _select(self, item) -> None:
        self.sel = (item.category, item.name)
        self.sel_header = None
        self.render_content()

    # -- the details panel ---------------------------------------------------

    def _render_insp(self, level, item) -> None:
        clear_layout(self._insp_lay)
        self._preview = None
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        if item is None:
            head = QVBoxLayout()
            head.setContentsMargins(18, 16, 18, 6)
            head.setSpacing(4)
            head.addWidget(label("LIBRARY", "insp-kind"))
            t = label(f"{level.title} · {level.label}", "insp-title")
            t.setWordWrap(True)
            head.addWidget(t)
            lay.addLayout(head)
            sec = QVBoxLayout()
            sec.setContentsMargins(18, 14, 18, 20)
            sec.setSpacing(0)
            for lv in self._levels:
                try:
                    n = core_library.count(lv)
                except OSError:
                    n = 0
                sec.addWidget(KVRow(lv.title, f"{lv.label} · {n} item{'s' if n != 1 else ''}",
                                    last=lv is self._levels[-1]))
            note = label("Drop files or folders on the wall to import them. Select a "
                         "resource to tag it and see where it came from; drag it onto "
                         "your software to use it.", "dim small")
            note.setWordWrap(True)
            sec.addSpacing(14)
            sec.addWidget(note)
            lay.addLayout(sec)
            lay.addStretch(1)
            scroll.setWidget(host)
            self._insp_lay.addWidget(scroll, 1)
            return

        hue = KIND_COLORS.get(item.kind, theme.FAINT)
        scrub = item.kind == "sequence" and not item.missing
        samples = core_library.frame_samples(item, 32) if scrub else []
        wrap = QWidget()
        tw = QVBoxLayout(wrap)
        tw.setContentsMargins(16, 16, 16, 0)
        preview = Picture(190, hue, _KIND_ICONS.get(item.kind, "file"), radius=10,
                          samples=len(samples))
        if item.frames:
            preview.badge = _range_badge(item)
        tw.addWidget(preview)
        lay.addWidget(wrap)
        self._preview = preview
        self._give_picture(preview, item, width=720)
        if samples:
            preview.scrubbed.connect(
                lambda index, i=item: self._scrub(preview, samples, i, index))

        head = QVBoxLayout()
        head.setContentsMargins(18, 14, 18, 6)
        head.setSpacing(4)
        head.addWidget(label(item.label.upper(), "insp-kind"))
        t = label(breakable(item.name), "insp-title-mono")
        t.setWordWrap(True)
        t.setToolTip(item.name)
        head.addWidget(t)
        tags_row = QHBoxLayout()
        tags_row.setSpacing(8)
        tags_row.addWidget(Tag(level.title, LEVEL_COLORS.get(level.kind, theme.FAINT)))
        if item.category and item.category != core_library.TEXTURE_SETS:
            tags_row.addWidget(Tag(item.category, theme.MUTE))
        if item.linked:
            tags_row.addWidget(Tag("missing" if item.missing else "link",
                                   DANGER if item.missing else KIND_COLORS["link"]))
        if item.stray is not None:
            tags_row.addWidget(Tag("unrecognized", theme.WARN))
        tags_row.addStretch(1)
        head.addLayout(tags_row)
        lay.addLayout(head)

        if item.stray is not None:
            lay.addLayout(self._naming_block(level, item))
        elif item.strays:
            lay.addLayout(self._strays_block(level, item))

        tiles, maps = self._tiles_of(level, item)
        if tiles is not None:
            lay.addLayout(self._tiles_block(item, tiles, preview))

        lay.addLayout(self._tags_block(level, item))

        sec = QVBoxLayout()
        sec.setContentsMargins(18, 6, 18, 20)
        sec.setSpacing(0)
        note = QLineEdit(item.comment)
        note.setPlaceholderText("add a note")
        note.setProperty("cls", "sm")
        note.editingFinished.connect(lambda: self._save_note(level, item, note.text()))
        sec.addWidget(KVRow("Note", note))
        sec.addWidget(KVRow("Type", _type_text(item)))
        if item.frames:
            sec.addWidget(KVRow("Tiles" if item.udim else "Frames",
                                core_library.frames_text(item), mono=True))
            if tiles is not None:
                sec.addWidget(KVRow("Layout", core_library.tiles_text(tiles), mono=True))
        elif item.count != 1:
            sec.addWidget(KVRow("Files", item.count))
        sec.addWidget(KVRow("Size", "—" if item.missing else fmt_bytes(item.size)))
        sec.addWidget(KVRow("Date", item.date.strftime(DATE_FMT)))
        if item.user:
            sec.addWidget(KVRow("Imported by", item.user))
        if item.source:
            sec.addWidget(KVRow("Points at" if item.linked else "Imported from",
                                item.source, mono=True))
        if item.kind == "texture_set":
            sec.addWidget(KVRow(
                "In use", "PUBLISH: the set lookdev reads" if getattr(item, "published", False)
                else "not tagged (the tag is set on the Export page)"))
        if item.kind == "texture_set" and level.textures and self._entity() is not None:
            box = QLabel(_maps_html(maps) if maps else "<br>".join(
                core_library.texture_summary(self._entity(), item)))
            box.setTextFormat(Qt.TextFormat.RichText)
            box.setWordWrap(True)
            box.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {FS_SM}px;'
                              f"color: {theme.MUTE};")
            sec.addWidget(KVRow("Maps", box))
            if tiles is not None:
                sec.addWidget(KVRow("Layout", core_library.tiles_text(tiles), mono=True))
        where = item.path if (item.linked or item.kind == "texture_set") \
            else Path(item.path).parent
        sec.addWidget(KVRow("Location", str(where), mono=True, last=True))
        lay.addLayout(sec)
        lay.addStretch(1)
        scroll.setWidget(host)
        self._insp_lay.addWidget(scroll, 1)

        actions = QWidget()
        actions.setFixedHeight(theme.FOOTER_H)
        edge(actions, "top")
        al = QHBoxLayout(actions)
        al.setContentsMargins(theme.GUTTER - 2, 0, theme.GUTTER - 2, 0)
        al.setSpacing(theme.SPACE)
        openb = btn("Open", "open")
        openb.setEnabled(not item.missing)
        openb.clicked.connect(lambda *_: self._open(item))
        al.addWidget(openb)
        folderb = btn("Folder", "folderOpen")
        folderb.setEnabled(not item.missing)
        folderb.clicked.connect(lambda *_: self._open_folder(item))
        al.addWidget(folderb)
        copyb = btn("Copy path", "copy")      # plain: Import is this page's main action
        copyb.clicked.connect(lambda *_: self._copy_path(item))
        al.addWidget(copyb, 1)
        self._insp_lay.addWidget(actions)

    def _strays_of(self, level, set_name: str) -> list:
        """The maps of a texture set that are not named by the rule (read
        from disk: the wall may be filtered)."""
        return [i for i in dict(core_library.list_library(level)).get(set_name, [])
                if i.stray is not None]

    def _naming_block(self, level, item) -> QVBoxLayout:
        """A file of a texture set the rule does not recognise: why, what it
        would be called, and the two ways out."""
        block = QVBoxLayout()
        block.setContentsMargins(18, 10, 18, 6)
        block.setSpacing(8)
        block.addWidget(label("UNRECOGNIZED", "insp-kind"))
        why = label(f"Not recognised as a texture of {level.label}: {item.stray.reason}. "
                    f"It is in no Texture Array, so nothing downstream sees it.", "small")
        why.setWordWrap(True)
        why.setStyleSheet(f"color: {theme.WARN};")
        block.addWidget(why)
        proposed, _res = self._proposal(level, item)
        if proposed:
            would = QLabel(breakable(proposed))
            would.setWordWrap(True)
            would.setToolTip(proposed)
            would.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {FS_SM}px;'
                                f"color: {theme.INK};")
            block.addWidget(label("would be", "faint small"))
            block.addWidget(would)
        elif item.stray.renamable:
            block.addWidget(label("Its name does not say enough to propose one: "
                                  "Rename asks what it is.", "dim small"))
        row = QHBoxLayout()
        row.setSpacing(8)
        if item.stray.renamable:
            rename = btn("Rename…", "tag", sm=True)
            rename.setToolTip("Give it its name in the convention (every tile)")
            rename.clicked.connect(lambda *_: self._rename_stray(level, item))
            row.addWidget(rename)
        move = btn("Move to a category…", "folder", sm=True)
        move.setToolTip("Out of the texture set, into a category of the asset "
                        "(a reference, a source file)")
        move.clicked.connect(lambda *_: self._move(level, item))
        row.addWidget(move)
        row.addStretch(1)
        block.addLayout(row)
        return block

    def _strays_block(self, level, item) -> QVBoxLayout:
        """On a texture set: how many of its maps are not named by the rule."""
        block = QVBoxLayout()
        block.setContentsMargins(18, 10, 18, 6)
        block.setSpacing(8)
        n = item.strays
        warn = label(f"{n} file{'s' if n != 1 else ''} of this set {'are' if n != 1 else 'is'} "
                     f"not recognised by the naming rule — listed under "
                     f"“{core_library.UNRECOGNIZED} · {item.name}”. Nothing downstream "
                     f"sees {'them' if n != 1 else 'it'}.", "small")
        warn.setWordWrap(True)
        warn.setStyleSheet(f"color: {theme.WARN};")
        block.addWidget(warn)
        ready = [i for i in self._strays_of(level, item.name) if self._proposal(level, i)[0]]
        if ready:
            every = btn(f"Rename {len(ready)} as proposed", "tag", sm=True)
            every.setToolTip("\n".join(f"{i.name}  →  {self._proposal(level, i)[0]}"
                                       for i in ready[:12]))
            every.clicked.connect(lambda *_: self._rename_all(level, item.name))
            row = QHBoxLayout()
            row.addWidget(every)
            row.addStretch(1)
            block.addLayout(row)
        return block

    def _tiles_of(self, level, item):
        """``(tile map or None, the maps of a texture set)`` of a resource."""
        if item.missing:
            return None, []
        if item.kind == "texture_set" and level.textures and self._entity() is not None:
            try:
                maps, tiles = core_library.texture_tiles(self._entity(), item)
            except Exception:                    # a set off the naming rule: said under Maps
                return None, []
            return tiles, maps
        return core_library.tile_map(item), []

    def _tiles_block(self, item, tiles, preview) -> QVBoxLayout:
        """The UDIM tiles, where they sit in the UV space. Over a tile: the
        big picture shows it; a click keeps it."""
        block = QVBoxLayout()
        block.setContentsMargins(18, 8, 18, 6)
        block.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label("UDIM TILES", "insp-kind"))
        head.addStretch(1)
        count = len(tiles.tiles)
        said = label(f"{count} tile{'s' if count != 1 else ''} · "
                     + core_library.tiles_text(tiles), "dim small")
        head.addWidget(said)
        block.addLayout(head)
        hue = KIND_COLORS.get(item.kind, theme.FAINT)
        view = TileMapView(tiles, right_panels().width - 36, hue)
        block.addWidget(view, 0, Qt.AlignmentFlag.AlignLeft)
        for number in tiles.numbers[:_TILE_PICTURES]:
            source = tiles.tiles.get(number)
            if source is not None and core_library.kind_of(source) in _PICTURE_KINDS:
                self._give_picture(_TileTarget(view, number), item, width=240, source=source)
        if tiles.partial:
            n = len(tiles.partial)
            warn = label(f"{n} tile{'s' if n != 1 else ''} not in every map "
                         f"(amber frame) — see Maps below.", "small")
            warn.setStyleSheet(f"color: {theme.WARN};")
            warn.setWordWrap(True)
            block.addWidget(warn)

        def show(number: int) -> None:
            source = tiles.tiles.get(number) if number >= 0 else None
            if source is None:
                self._scrub(preview, [], item, -1)
                return
            self._scrub(preview, [source], item, 0)
            preview.badge = str(number)
            preview.update()

        view.hovered.connect(show)
        view.picked.connect(show)
        self._tile_view = view
        return block

    def _tags_block(self, level, item) -> QVBoxLayout:
        """The tags of the selected resource: each one removable, a field to
        add more, and the level's other tags one click away."""
        block = QVBoxLayout()
        block.setContentsMargins(18, 10, 18, 4)
        block.setSpacing(8)
        block.addWidget(label("TAGS", "insp-kind"))
        chips = QWidget()
        flow = FlowGridLayout(100, 6, chips)
        for tag in item.tags:
            chip = _Chip(f"{tag}  ×", True, TAG_HUE)
            chip.setToolTip(f"Remove the tag {tag}")
            chip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            chip.clicked.connect(lambda *_, t=tag: self._remove_tag(level, item, t))
            flow.addWidget(chip)
        if item.tags:
            chips.setMinimumHeight(flow.heightForWidth(right_panels().width - 36))
            block.addWidget(chips)
        entry = QLineEdit()
        entry.setPlaceholderText("add a tag — Enter (commas for several)")
        entry.setProperty("cls", "sm")
        entry.returnPressed.connect(lambda: self._add_tags(level, item, entry.text()))
        block.addWidget(entry)
        self._tag_entry = entry
        others = [t for t in core_library.all_tags(level)
                  if t.lower() not in {x.lower() for x in item.tags}][:8]
        if others:
            sugg = QWidget()
            sflow = FlowGridLayout(100, 6, sugg)
            for tag in others:
                chip = _Chip(f"+ {tag}", False, TAG_HUE)
                chip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                chip.clicked.connect(lambda *_, t=tag: self._add_tags(level, item, t))
                sflow.addWidget(chip)
            sugg.setMinimumHeight(sflow.heightForWidth(right_panels().width - 36))
            block.addWidget(sugg)
        return block

    # -- actions -------------------------------------------------------------

    def _add_tags(self, level, item, text: str) -> None:
        try:
            tags = core_library.split_tags(text)
            if not tags:
                return
            core_library.add_tags(level, item, tags)
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Tags", str(exc))
            return
        self.render_content()

    def _remove_tag(self, level, item, tag: str) -> None:
        try:
            core_library.remove_tag(level, item, tag)
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Tags", str(exc))
            return
        self.render_content()

    def _save_note(self, level, item, text: str) -> None:
        if text.strip() == (item.comment or "").strip():
            return
        try:
            core_library.set_note(level, item, text)
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Note", str(exc))
            return
        self.win.toast("Note saved")

    def _open(self, item) -> None:
        target = item.first if item.kind in ("sequence", "link") else item.path
        if item.kind == "texture_set" or (item.linked and Path(item.path).is_dir()):
            target = item.path
        if target is None or item.missing:
            self.win.toast("That file is not reachable from this machine")
            return
        self.open_requested.emit(str(target))

    def _open_folder(self, item) -> None:
        path = Path(item.path)
        self.open_requested.emit(str(path if path.is_dir() else path.parent))

    def _copy_path(self, item) -> None:
        QGuiApplication.clipboard().setText(str(item.path))
        self.win.toast("Path copied")

    def _item_menu(self, pos, level, item) -> None:
        menu = QMenu(self)
        menu.setCursor(Qt.CursorShape.PointingHandCursor)
        if not item.missing:
            menu.addAction("Open", lambda: self._open(item))
            menu.addAction("Open folder", lambda: self._open_folder(item))
        menu.addAction("Copy path", lambda: self._copy_path(item))
        used = [t for t in core_library.all_tags(level)
                if t.lower() not in {x.lower() for x in item.tags}]
        if used:
            sub = menu.addMenu("Add tag")
            for tag in used[:20]:
                sub.addAction(tag, lambda t=tag: self._add_tags(level, item, t))
        if item.tags:
            sub = menu.addMenu("Remove tag")
            for tag in item.tags:
                sub.addAction(tag, lambda t=tag: self._remove_tag(level, item, t))
        if item.stray is not None or (not item.linked and item.kind != "texture_set"):
            menu.addSeparator()
            if item.stray is not None and item.stray.renamable:
                menu.addAction("Rename to the convention…",
                               lambda: self._rename_stray(level, item))
            menu.addAction("Move to a category…", lambda: self._move(level, item))
        if item.linked:
            menu.addSeparator()
            menu.addAction("Forget this link", lambda: self._forget(level, item))
        menu.exec(pos)

    def _category_menu(self, pos, category: str) -> None:
        if category == core_library.TEXTURE_SETS:
            return
        menu = QMenu(self)
        menu.setCursor(Qt.CursorShape.PointingHandCursor)
        if _is_off_rule(self.level(), category):     # a texture set: nothing is imported here
            level = self.level()
            ready = [i for i in self._strays_of(level, category) if self._proposal(level, i)[0]]
            act = menu.addAction(f"Rename {len(ready)} as proposed",
                                 lambda: self._rename_all(level, category))
            act.setEnabled(bool(ready))
            menu.addSeparator()
            menu.addAction("Open folder", lambda: self.open_requested.emit(
                str(level.root / category)))
            menu.exec(pos)
            return
        menu.addAction("Import here…", lambda: self.import_files(category=category))
        menu.addAction("Import a folder here…",
                       lambda: self.import_files(category=category, folder=True))
        menu.addSeparator()
        menu.addAction("Open folder", lambda: self.open_requested.emit(
            str(self.level().root.joinpath(*[p for p in category.split("/") if p]))))
        menu.exec(pos)

    # -- names and places ------------------------------------------------------

    def _login(self) -> str:
        try:
            return str(self.win.user_settings.get("login", "") or "")
        except AttributeError:
            return ""

    def _proposal(self, level, item) -> tuple[str, str]:
        """``(the convention's name for a stray map, the resolution used)``:
        what its name says, the resolution read from the picture when the
        name is silent. ``("", "")`` when a part is still missing."""
        stray = item.stray
        if stray is None or level.entity is None or not stray.renamable:
            return "", ""
        res = stray.guess.resolution or _image_resolution(stray.files[0])
        return core_textures.propose_name(level.entity, stray, resolution=res), res

    def _rename_stray(self, level, item) -> None:
        if item.stray is None or level.entity is None:
            return
        res = "" if item.stray.guess.resolution else _image_resolution(item.stray.files[0])
        dlg = RenameTextureDialog(self.window(), level.entity, item, res,
                                  maps=core_library.map_names(level))
        if not dlg.exec() or not dlg.result_data:
            return
        v = dlg.result_data
        try:
            done = core_library.rename_to_rule(level, item, v["type"], v["resolution"],
                                               v["color_space"], user=self._login(),
                                               new_map=v.get("new_map", ""))
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Library", str(exc))
            return
        self.sel = (core_library.TEXTURE_SETS, item.category)     # back on its set
        n = len(done)
        self.win.toast(f"Renamed {n} file{'s' if n != 1 else ''} · {v['type']} {v['resolution']}")
        self.render_content()

    def _rename_all(self, level, set_name: str) -> None:
        """Every stray map of a set whose proposed name is complete."""
        todo = [(i, self._proposal(level, i)) for i in self._strays_of(level, set_name)]
        todo = [(i, name, res) for i, (name, res) in todo if name]
        if not todo:
            return
        if not self._confirm_renames([(i.name, name) for i, name, _res in todo]):
            return
        todo = [(i, res) for i, _name, res in todo]
        done, failed = 0, []
        for item, res in todo:
            try:
                done += len(core_library.rename_to_rule(level, item, resolution=res,
                                                        user=self._login()))
            except (EscaleError, OSError) as exc:
                failed.append(f"{item.name}: {exc}")
        self.sel = (core_library.TEXTURE_SETS, set_name)
        self.render_content()
        if failed:
            QMessageBox.warning(self, "Library", "Not renamed:\n\n" + "\n".join(failed[:8]))
        if done:
            self.win.toast(f"Renamed {done} file{'s' if done != 1 else ''} to the convention")

    def _confirm_renames(self, pairs: list) -> bool:
        """Files are about to be renamed on disk: show old → new, ask once."""
        lines = [f"{old}\n    →  {new}" for old, new in pairs[:10]]
        if len(pairs) > 10:
            lines.append(f"… and {len(pairs) - 10} more")
        n = len(pairs)
        answer = QMessageBox.question(
            self, "Rename to the convention",
            f"Rename {n} map{'s' if n != 1 else ''} (every tile) in the texture set?\n\n"
            + "\n".join(lines) + "\n\nThe old names are kept in the set's notes.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        return answer == QMessageBox.StandardButton.Yes

    def _move(self, level, item) -> None:
        dlg = MoveDialog(self.window(), level, item)
        if not dlg.exec() or not dlg.result_data:
            return
        category = dlg.result_data["category"]
        try:
            core_library.move_item(level, item, category)
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Library", str(exc))
            return
        self.sel = ("/".join(core_library.category_path(category)), item.name)
        self.win.toast(f"Moved to {category} · {item.name}")
        self.render_content()

    def _forget(self, level, item) -> None:
        try:
            core_library.remove_link(level, item.category, item.name)
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Library", str(exc))
            return
        self.sel = None
        self.win.toast(f"Link forgotten · {item.name}")
        self.render_content()

    def new_category(self) -> None:
        from escale.gui.dialogs import SimplePrompt

        level = self.level()
        dlg = SimplePrompt(self, "New category", f"{level.title} · {level.label}",
                           "HDRI", "Create", field_label="Category name",
                           field_hint="a folder · letters, digits, spaces, - and _")
        if not dlg.exec() or dlg.result_data is None:
            return
        try:
            core_library.create_category(level, dlg.result_data["comment"])
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "New category", str(exc))
            return
        self.win.toast(f"Created category · {dlg.result_data['comment'].strip()}")
        self.render_content()

    def import_files(self, paths: list | None = None, category: str = "",
                     folder: bool = False) -> None:
        """Ask what to bring in (unless *paths* is given — a drop), then
        where; copy or link; tag; show the result."""
        if paths is None:
            start = str(Path.home())
            if folder:
                picked = QFileDialog.getExistingDirectory(self, "Import a folder", start)
                paths = [picked] if picked else []
            else:
                paths, _ = QFileDialog.getOpenFileNames(self, "Import files", start)
        paths = [p for p in (paths or []) if p]
        if not paths:
            return
        level = self.level()
        current = next((i for i, lv in enumerate(self._levels) if lv.kind == level.kind), 0)
        if not category and self.category not in (ALL, core_library.TEXTURE_SETS):
            category = self.category                 # the category being looked at
        dlg = ImportDialog(self, [Path(p).name for p in paths], self._levels, current,
                           category)
        if not dlg.exec() or dlg.result_data is None:
            return
        d = dlg.result_data
        target = self._levels[d["level"]]
        try:
            done = core_library.import_items(
                target, paths, category=d["category"], link=d["link"],
                user=str(self.win.user_settings.get("login", "") or ""),
                comment=d["comment"])
            if d.get("tags"):
                wanted = {Path(p).name for p in done}
                for _c, items in core_library.list_library(target):
                    for item in items:
                        if item.category == d["category"] and (
                                item.name in wanted
                                or any(Path(f).name in wanted for f in item.files)):
                            core_library.add_tags(target, item, d["tags"])
        except (EscaleError, OSError) as exc:
            log.warning("library import failed: %s", exc)
            QMessageBox.warning(self, "Import into the library", str(exc))
            return
        self.level_kind = target.kind
        self.category, self.tags_on = ALL, []
        self._unfolded.add(d["category"])
        if len(done) == 1:
            self.sel = (d["category"], Path(done[0]).name)
        verb = "Linked" if d["link"] else "Imported"
        self.win.toast(f"{verb} {len(done)} item{'s' if len(done) != 1 else ''} · "
                       f"{target.title} {target.label}")
        self.render()

    # -- drag and drop from outside --------------------------------------------

    @staticmethod
    def _dropped_paths(event) -> list[str]:
        mime = event.mimeData()
        if not mime.hasUrls():
            return []
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]

    def _category_at(self, event) -> str:
        """The category whose section the mouse is over ("" when none)."""
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        w = self.childAt(pos)
        while w is not None and w is not self:
            value = w.property("category")
            if value is not None and value != core_library.TEXTURE_SETS \
                    and not core_library.is_set_name(str(value)):
                return str(value)
            w = w.parentWidget()
        return ""

    def _set_drop_hint(self, on: bool, category: str = "") -> None:
        if on:
            self._drop_hint.setText(
                f"Drop to import into {category}" if category
                else "Drop files or folders to import them")
            self._drop_hint.setGeometry(self.scroll.rect().adjusted(20, 20, -20, -20))
            self._drop_hint.raise_()
        self._drop_hint.setVisible(on)

    def dragEnterEvent(self, event) -> None:
        # a drag born in this app (a card dragged out) is not an import
        if event.source() is None and self._dropped_paths(event):
            event.acceptProposedAction()
            self._drop_category = self._category_at(event)
            self._set_drop_hint(True, self._drop_category)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self._set_drop_hint(False)

    def dropEvent(self, event) -> None:
        self._set_drop_hint(False)
        paths = self._dropped_paths(event)
        category = getattr(self, "_drop_category", "")
        event.acceptProposedAction()
        if paths:
            self.import_files(paths, category=category)   # last: the dialog runs its own loop
