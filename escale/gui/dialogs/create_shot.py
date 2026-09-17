"""Create Shot dialog — pick/insert a sequence, auto-suggest the next shot number."""

from __future__ import annotations

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
)

from escale.core import Shot
from escale.core import naming
from escale.gui.dialogs.base import BaseDialog
from escale.gui.theme import Palette, category_color

_NEW = "＋ New sequence…"


class CreateShotDialog(BaseDialog):
    def __init__(self, project, parent=None):
        super().__init__("Create Shot", parent)
        self.project = project
        self.shot: Shot | None = None
        self._inc = int(project.config.get("shot_increment", 10))
        self.resize(500, 300)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self._seq_combo = QComboBox()
        self._sequences = project.list_sequences()
        for s in self._sequences:
            self._seq_combo.addItem(s)
        self._seq_combo.addItem(_NEW)
        self._seq_combo.currentIndexChanged.connect(self._on_seq_changed)
        form.addRow("Sequence", self._seq_combo)

        self._seq_num = QSpinBox()
        self._seq_num.setRange(self._inc, 9999)
        self._seq_num.setSingleStep(self._inc)
        self._seq_num.valueChanged.connect(lambda _v: self._update_preview())
        form.addRow("Sequence #", self._seq_num)

        self._shot_num = QSpinBox()
        self._shot_num.setRange(self._inc, 9999)
        self._shot_num.setSingleStep(self._inc)
        self._shot_num.valueChanged.connect(lambda _v: self._update_preview())
        form.addRow("Shot #", self._shot_num)
        self.body.addLayout(form)

        self._preview = QLabel("")
        f = self._preview.font()
        f.setPointSizeF(f.pointSizeF() + 2)
        self._preview.setFont(f)
        self.body.addWidget(self._preview)
        self.body.addStretch(1)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Create Shot")
        ok.setProperty("accent", "true")
        self._buttons.accepted.connect(self._accept)
        self._buttons.rejected.connect(self.reject)
        self.body.addWidget(self._buttons)

        self._on_seq_changed()

    def _current_seq_num(self) -> int:
        text = self._seq_combo.currentText()
        if text == _NEW:
            return self._seq_num.value()
        return naming.parse_shot_name(f"{text}_sh0010")["sequence"]

    def _on_seq_changed(self, *_) -> None:
        is_new = self._seq_combo.currentText() == _NEW
        self._seq_num.setEnabled(is_new)
        if is_new:
            existing = [naming.parse_shot_name(f"{s}_sh0010")["sequence"] for s in self._sequences]
            self._seq_num.blockSignals(True)
            self._seq_num.setValue((max(existing) + self._inc) if existing else self._inc)
            self._seq_num.blockSignals(False)
        # suggest next shot number in the chosen sequence
        self._shot_num.blockSignals(True)
        self._shot_num.setValue(self._suggest_shot())
        self._shot_num.blockSignals(False)
        self._update_preview()

    def _suggest_shot(self) -> int:
        text = self._seq_combo.currentText()
        if text == _NEW:
            return self._inc
        shots = self.project.list_shots(text)
        nums = []
        for sh in shots:
            try:
                nums.append(naming.parse_shot_name(sh.full_name)["shot"])
            except Exception:
                pass
        return (max(nums) + self._inc) if nums else self._inc

    def _build_name(self) -> str | None:
        try:
            return naming.build_shot_name(self._current_seq_num(), self._shot_num.value())
        except Exception:
            return None

    def _update_preview(self) -> None:
        full = self._build_name()
        color = category_color("shot")
        if full:
            self._preview.setText(full)
            self._preview.setStyleSheet(f"color: {color}; font-family: {Palette.MONO};")
        else:
            self._preview.setText("…")
        btn = self._buttons.button(QDialogButtonBox.StandardButton.Ok) if hasattr(self, "_buttons") else None
        if btn:
            btn.setEnabled(full is not None)

    def _accept(self) -> None:
        try:
            self.shot = Shot.create(self.project, self._current_seq_num(), self._shot_num.value())
        except Exception as exc:
            self._show_error(str(exc))
            return
        self.accept()
