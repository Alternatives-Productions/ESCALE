"""New Project dialog — scaffolds a full PROTOCOL project on disk."""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from escale.core import Project
from escale.gui.dialogs.base import BaseDialog
from escale.gui.theme import Palette
from escale.gui.widgets.validated_lineedit import ValidatedLineEdit


def _validate_abbr(text: str) -> tuple:
    if len(text) != 3 or not text.isalpha():
        return False, "Abbreviation must be exactly 3 letters (e.g. ADP)."
    return True, ""


class NewProjectDialog(BaseDialog):
    def __init__(self, parent=None, default_root: str = ""):
        super().__init__("New Project", parent)
        self.project: Project | None = None
        self.resize(540, 300)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self._name = QLineEdit()
        self._name.setPlaceholderText("ADEPT")
        self._name.textChanged.connect(self._update_preview)
        form.addRow("Project name", self._name)

        self._abbr = ValidatedLineEdit(_validate_abbr, placeholder="ADP")
        self._abbr.setMaxLength(3)
        self._abbr.textChanged.connect(lambda _t: self._force_upper())
        self._abbr.validityChanged.connect(lambda _v: self._update_ok())
        form.addRow("Abbreviation", self._abbr)

        rootrow = QHBoxLayout()
        self._root = QLineEdit(default_root)
        self._root.textChanged.connect(self._update_preview)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._pick_root)
        rootrow.addWidget(self._root, 1)
        rootrow.addWidget(browse)
        form.addRow("Location", rootrow)

        self.body.addLayout(form)

        self._preview = QLabel("")
        self._preview.setProperty("role", "path")
        self._preview.setWordWrap(True)
        self.body.addWidget(self._preview)
        self.body.addStretch(1)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Create Project")
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("accent", "true")
        self._buttons.accepted.connect(self._accept)
        self._buttons.rejected.connect(self.reject)
        self.body.addWidget(self._buttons)

        self._update_preview()
        self._update_ok()

    def _force_upper(self) -> None:
        pos = self._abbr.cursorPosition()
        self._abbr.blockSignals(True)
        self._abbr.setText(self._abbr.text().upper())
        self._abbr.blockSignals(False)
        self._abbr.setCursorPosition(pos)
        self._abbr._revalidate(self._abbr.text())
        self._update_preview()

    def _pick_root(self) -> None:
        start = self._root.text() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Choose parent folder", start)
        if chosen:
            self._root.setText(chosen)

    def _update_preview(self) -> None:
        name = self._name.text().strip() or "Project"
        root = self._root.text().strip()
        if root:
            target = Path(root) / name
            self._preview.setText(f"Will scaffold:  {target}")
        else:
            self._preview.setText("Choose a location to see the target path.")
        self._update_ok()

    def _update_ok(self) -> None:
        ok = bool(self._name.text().strip()) and self._abbr.is_valid() and bool(self._root.text().strip())
        btn = self._buttons.button(QDialogButtonBox.StandardButton.Ok) if hasattr(self, "_buttons") else None
        if btn:
            btn.setEnabled(ok)

    def _accept(self) -> None:
        name = self._name.text().strip()
        abbr = self._abbr.text().strip().upper()
        root = Path(self._root.text().strip()) / name
        try:
            self.project = Project.create(root, name, abbr)
        except Exception as exc:  # surfaced by caller
            self._show_error(str(exc))
            return
        self.accept()
