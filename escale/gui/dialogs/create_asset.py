"""Create Asset dialog — category + camelCase name + optional LOD/Geo variant."""

from __future__ import annotations

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSpinBox,
)

from escale.core import Asset
from escale.core import naming
from escale.gui.dialogs.base import BaseDialog
from escale.gui.theme import Palette, category_color
from escale.gui.widgets.validated_lineedit import ValidatedLineEdit


def _validate_name(text: str) -> tuple:
    if naming.validate_camel_case(text):
        return True, ""
    return False, "Must be camelCase: start lowercase, letters/numbers only (e.g. spaceMarine)."


class CreateAssetDialog(BaseDialog):
    def __init__(self, project, parent=None, preset_category: str | None = None):
        super().__init__("Create Asset", parent)
        self.project = project
        self.asset: Asset | None = None
        self.resize(520, 340)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self._cat = QComboBox()
        folders = project.config.get("asset_category_folders", {})
        for code in project.config.get("asset_categories", naming.ASSET_CATEGORIES):
            self._cat.addItem(f"{folders.get(code, code)}  ({code})", code)
        if preset_category:
            idx = self._cat.findData(preset_category)
            if idx >= 0:
                self._cat.setCurrentIndex(idx)
        self._cat.currentIndexChanged.connect(lambda _i: self._update_preview())
        form.addRow("Category", self._cat)

        self._name = ValidatedLineEdit(_validate_name, placeholder="spaceMarine")
        self._name.textChanged.connect(lambda _t: self._update_preview())
        self._name.validityChanged.connect(lambda _v: self._update_ok())
        form.addRow("Asset name", self._name)

        # variant
        self._variant_on = QCheckBox("Add LOD / Geo variant")
        self._variant_on.toggled.connect(self._toggle_variant)
        form.addRow("", self._variant_on)

        varrow = QHBoxLayout()
        self._lod = QSpinBox()
        self._lod.setRange(0, 4)
        self._lod.valueChanged.connect(lambda _v: self._update_preview())
        self._geo = QComboBox()
        for letter in "ABCDEF":
            self._geo.addItem(letter)
        self._geo.currentIndexChanged.connect(lambda _i: self._update_preview())
        varrow.addWidget(QLabel("LOD"))
        varrow.addWidget(self._lod)
        varrow.addSpacing(12)
        varrow.addWidget(QLabel("Geo"))
        varrow.addWidget(self._geo)
        varrow.addStretch(1)
        form.addRow("", varrow)
        self.body.addLayout(form)

        self._preview = QLabel("")
        self._preview.setProperty("role", "mono")
        f = self._preview.font()
        f.setPointSizeF(f.pointSizeF() + 2)
        self._preview.setFont(f)
        self.body.addWidget(self._preview)
        self.body.addStretch(1)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Create Asset")
        ok.setProperty("accent", "true")
        self._buttons.accepted.connect(self._accept)
        self._buttons.rejected.connect(self.reject)
        self.body.addWidget(self._buttons)

        self._toggle_variant(False)
        self._update_preview()

    def _toggle_variant(self, on: bool) -> None:
        self._lod.setEnabled(on)
        self._geo.setEnabled(on)
        self._update_preview()

    def _build_name(self) -> str | None:
        code = self._cat.currentData()
        name = self._name.text().strip()
        if not name:
            return None
        try:
            if self._variant_on.isChecked():
                return naming.build_asset_variant_name(
                    self.project.abbreviation, code, name,
                    self._lod.value(), self._geo.currentText(),
                )
            return naming.build_asset_name(self.project.abbreviation, code, name)
        except Exception:
            return None

    def _update_preview(self) -> None:
        full = self._build_name()
        code = self._cat.currentData()
        color = category_color(code)
        if full:
            self._preview.setText(full)
            self._preview.setStyleSheet(f"color: {color}; font-family: {Palette.MONO};")
        else:
            self._preview.setText("…")
            self._preview.setStyleSheet(f"color: {Palette.TEXT_FAINT}; font-family: {Palette.MONO};")
        self._update_ok()

    def _update_ok(self) -> None:
        btn = self._buttons.button(QDialogButtonBox.StandardButton.Ok) if hasattr(self, "_buttons") else None
        if btn:
            btn.setEnabled(self._name.is_valid() and self._build_name() is not None)

    def _accept(self) -> None:
        code = self._cat.currentData()
        name = self._name.text().strip()
        variant = None
        if self._variant_on.isChecked():
            variant = {"lod": self._lod.value(), "geo": self._geo.currentText()}
        try:
            self.asset = Asset.create(self.project, code, name, variant=variant)
        except Exception as exc:
            self._show_error(str(exc))
            return
        self.accept()
