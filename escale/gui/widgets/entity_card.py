"""A clickable thumbnail card representing an Asset or Shot in the content grid."""

from __future__ import annotations

from qtpy.QtCore import QSize, Qt, Signal
from qtpy.QtGui import QPixmap
from qtpy.QtWidgets import QFrame, QLabel, QVBoxLayout

from escale.core import is_asset
from escale.gui import icons
from escale.gui.theme import Palette, category_color

_CARD_W = 150
_THUMB = 118


class EntityCard(QFrame):
    """Displays one entity. Emits ``clicked(entity)`` and ``activated(entity)``."""

    clicked = Signal(object)
    activated = Signal(object)

    def __init__(self, entity, parent=None):
        super().__init__(parent)
        self.entity = entity
        self._selected = False
        self.setFixedWidth(_CARD_W)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        if is_asset(entity):
            code = entity.category
            sub = entity.display_category
        else:
            code = "shot"
            sub = entity.sequence
        self._color = category_color(code)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        self._thumb = QLabel()
        self._thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._thumb.setFixedHeight(_THUMB)
        self._set_thumbnail()
        lay.addWidget(self._thumb)

        # assets show the short camelCase name; shots show the full id
        display = entity.name if is_asset(entity) else entity.full_name
        name = QLabel(self._elide(display, 18))
        name.setProperty("role", "mono")
        name.setStyleSheet(f"color: {Palette.TEXT}; font-weight: 600;")
        name.setToolTip(entity.full_name)
        lay.addWidget(name)

        chip = QLabel(sub)
        chip.setStyleSheet(f"color: {self._color}; font-size: 11px; font-weight: 700;")
        lay.addWidget(chip)

        self._apply_style()

    def _set_thumbnail(self) -> None:
        thumb = None
        try:
            thumb = self.entity.thumbnail()
        except Exception:
            thumb = None
        if thumb and str(thumb):
            pm = QPixmap(str(thumb))
            if not pm.isNull():
                pm = pm.scaled(QSize(_CARD_W - 16, _THUMB),
                               Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
                self._thumb.setPixmap(pm)
                return
        letter = (self.entity.name[:1] if is_asset(self.entity) else "S") or "?"
        self._thumb.setPixmap(icons.category_glyph(letter, self._color, _THUMB))

    def set_selected(self, value: bool) -> None:
        self._selected = value
        self._apply_style()

    def _apply_style(self) -> None:
        border = self._color if self._selected else Palette.BORDER
        bg = Palette.BG_ELEVATED if self._selected else Palette.BG_CARD
        self.setStyleSheet(
            f"EntityCard {{ background: {bg}; border: 1.5px solid {border};"
            f" border-radius: 12px; }}"
            f" EntityCard:hover {{ border-color: {Palette.TEXT_FAINT}; }}"
        )

    @staticmethod
    def _elide(text: str, n: int) -> str:
        return text if len(text) <= n else text[: n - 1] + "…"

    def mousePressEvent(self, event):
        self.clicked.emit(self.entity)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        self.activated.emit(self.entity)
        super().mouseDoubleClickEvent(event)
