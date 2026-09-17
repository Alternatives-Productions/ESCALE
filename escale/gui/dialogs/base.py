"""Shared base for ESCALE dialogs: titled header + body layout + error row."""

from __future__ import annotations

from qtpy.QtWidgets import QDialog, QLabel, QVBoxLayout

from escale.gui.theme import Palette, stylesheet


class BaseDialog(QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        # Ensure the dialog is themed even if shown standalone
        if not self.styleSheet():
            self.setStyleSheet(stylesheet())

        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(22, 20, 22, 20)
        self._outer.setSpacing(14)

        heading = QLabel(title)
        heading.setProperty("role", "h1")
        self._outer.addWidget(heading)

        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        self._outer.addLayout(self.body, 1)

        self._error = QLabel("")
        self._error.setStyleSheet(f"color: {Palette.ERROR}; font-weight: 600;")
        self._error.setWordWrap(True)
        self._error.hide()
        self._outer.addWidget(self._error)

    def _show_error(self, message: str) -> None:
        self._error.setText(message)
        self._error.show()
