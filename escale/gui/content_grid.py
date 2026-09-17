"""Center content area: a wrapping grid of entity cards with a header."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from escale.gui.widgets.entity_card import EntityCard
from escale.gui.widgets.flow_layout import FlowLayout


class ContentGrid(QWidget):
    """Shows the current set of entities as cards. Emits selection + activation."""

    entityClicked = Signal(object)
    entityActivated = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ContentArea")
        self._project = None
        self._cards = []
        self._selected = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        header = QHBoxLayout()
        self._title = QLabel("")
        self._title.setProperty("role", "h1")
        self._count = QLabel("")
        self._count.setProperty("role", "dim")
        header.addWidget(self._title)
        header.addSpacing(10)
        header.addWidget(self._count, 0, Qt.AlignmentFlag.AlignBottom)
        header.addStretch(1)
        outer.addLayout(header)

        self._stack = QStackedWidget()
        outer.addWidget(self._stack, 1)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._host = QWidget()
        self._flow = FlowLayout(self._host, margin=2, spacing=16)
        self._scroll.setWidget(self._host)
        self._stack.addWidget(self._scroll)

        empty_page = QWidget()
        epl = QVBoxLayout(empty_page)
        epl.addStretch(1)
        self._empty = QLabel("")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setProperty("role", "dim")
        self._empty.setWordWrap(True)
        epl.addWidget(self._empty)
        epl.addStretch(1)
        self._stack.addWidget(empty_page)

    def show_assets(self, project, category=None) -> None:
        self._project = project
        entities = project.list_assets(category) if project else []
        folders = project.config.get("asset_category_folders", {}) if project else {}
        title = folders.get(category, category.title()) if category else "All Assets"
        self._render(entities, title, "asset")

    def show_shots(self, project, sequence=None) -> None:
        self._project = project
        entities = project.list_shots(sequence) if project else []
        title = sequence if sequence else "All Shots"
        self._render(entities, title, "shot")

    def _render(self, entities, title, kind) -> None:
        self._clear()
        self._title.setText(title)
        self._count.setText(f"{len(entities)} item{'s' if len(entities) != 1 else ''}")
        if not entities:
            verb = "asset" if kind == "asset" else "shot"
            self._empty.setText(
                f"No {verb}s here yet.\nUse the “＋ {verb.title()}” button in the toolbar to create one."
            )
            self._stack.setCurrentIndex(1)
            return
        self._stack.setCurrentIndex(0)
        for ent in entities:
            card = EntityCard(ent)
            card.clicked.connect(self._on_card_clicked)
            card.activated.connect(self.entityActivated.emit)
            self._flow.addWidget(card)
            self._cards.append(card)

    def select_entity(self, entity) -> None:
        self._selected = entity
        target = str(getattr(entity, "path", ""))
        for card in self._cards:
            card.set_selected(str(getattr(card.entity, "path", "")) == target)

    def _on_card_clicked(self, entity) -> None:
        self.select_entity(entity)
        self.entityClicked.emit(entity)

    def _clear(self) -> None:
        self._selected = None
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        self._cards = []
        while self._flow.count():
            it = self._flow.takeAt(0)
            if it and it.widget():
                it.widget().setParent(None)

    def show_placeholder(self, message: str) -> None:
        self._clear()
        self._title.setText("")
        self._count.setText("")
        self._empty.setText(message)
        self._stack.setCurrentIndex(1)
