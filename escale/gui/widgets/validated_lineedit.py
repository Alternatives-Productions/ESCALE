"""A QLineEdit that runs a live validator and shows red/green border feedback."""

from __future__ import annotations

from typing import Callable

from qtpy.QtCore import Signal
from qtpy.QtWidgets import QLineEdit


class ValidatedLineEdit(QLineEdit):
    """Calls ``validator(text) -> (bool, message)`` on every change.

    Emits ``validityChanged(bool)``. Sets the dynamic properties ``valid`` /
    ``invalid`` so the stylesheet can colour the border.
    """

    validityChanged = Signal(bool)

    def __init__(self, validator: Callable[[str], tuple], parent=None,
                 placeholder: str = "", allow_empty: bool = False):
        super().__init__(parent)
        self._validator = validator
        self._allow_empty = allow_empty
        self._valid = False
        self._message = ""
        if placeholder:
            self.setPlaceholderText(placeholder)
        self.textChanged.connect(self._revalidate)
        self._revalidate(self.text())

    @property
    def message(self) -> str:
        return self._message

    def is_valid(self) -> bool:
        return self._valid

    def _revalidate(self, text: str) -> None:
        if not text:
            valid, msg = (self._allow_empty, "")
        else:
            valid, msg = self._validator(text)
        self._valid = bool(valid)
        self._message = msg or ""
        # toggle dynamic props (only highlight green/red once the user typed)
        self.setProperty("valid", bool(text) and self._valid)
        self.setProperty("invalid", bool(text) and not self._valid)
        self.setToolTip(self._message)
        # force style re-evaluation
        self.style().unpolish(self)
        self.style().polish(self)
        self.validityChanged.emit(self._valid)
