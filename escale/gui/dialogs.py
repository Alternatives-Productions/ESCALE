"""Modal dialogs — New Asset / New Shot / New Project / Save version /
Publish / Publish files (drag-and-drop) / New variable / New product type. Modal over a dimmed scrim, live validation,
primary disabled until valid."""

from __future__ import annotations

import re
from pathlib import Path

from qtpy.QtCore import QSize, Qt, Signal
from qtpy.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QScrollArea,
)

from escale.core import layout as core_layout
from escale.core import user_settings as core_user
from escale.core import naming as core_naming
from escale.gui import icons, theme
from escale.gui.widgets import (ElidedLabel, FlowGridLayout, btn, label, screen_area,
                                set_cls, vstr)

_CAMEL_RE = re.compile(r"^[a-z][a-zA-Z0-9]*$")
_VARIANT_RE = re.compile(r"^[0-9]+[A-Z]?$")


class _FitScroll(QScrollArea):
    """A scroll area as tall as what it holds — until the dialog reaches its
    maximum height; only then does it scroll."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)

    cap = 16777215      # the tallest it may ask for (set by the dialog from the screen)

    def sizeHint(self) -> QSize:
        inner = self.widget()
        if inner is None:
            return super().sizeHint()
        hint = inner.sizeHint()
        return QSize(hint.width(), min(hint.height(), self.cap))

    def minimumSizeHint(self) -> QSize:
        # the dialog still grows with what it holds (a row added, a hint
        # shown) — up to the cap; past it, the body scrolls
        inner = self.widget()
        needed = inner.minimumSizeHint().height() if inner is not None else 80
        return QSize(0, min(needed, self.cap))


class Modal(QDialog):
    """Frameless rounded modal, centered on the parent window.

    **Enter approves**: with the keyboard in a field, Enter (or Return)
    presses the dialog's main button — the red one of its footer — exactly
    as a click would, and does nothing while that button is greyed out (a
    name still missing or wrong) — also right after a pill was clicked.
    Enter on *Cancel*, when it has the keyboard, cancels. Escape cancels. A dialog that should not be
    approved by a stray Enter sets ``enter_accepts = False`` (a destructive
    confirmation), or narrows it in :meth:`enter_allowed`."""

    enter_accepts = True

    def __init__(self, parent, title: str, eyebrow: str = "", wide: bool = False):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        width = 540 if wide else 460
        self.setFixedWidth(width)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("modalCard")
        card.setStyleSheet(
            f"#modalCard {{ background: {theme.PANEL};"
            f"border: 1px solid {theme.LINE2}; border-radius: 14px; }}")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(22, 20, 22, 0)
        head_txt = QVBoxLayout()
        head_txt.setSpacing(2)
        if eyebrow:
            head_txt.addWidget(label(eyebrow.upper(), "insp-kind"))
        t = label(title)
        t.setStyleSheet("font-size: 19px; font-weight: 800;")
        head_txt.addWidget(t)
        head.addLayout(head_txt, 1)
        x = QPushButton()
        x.setIcon(icons.icon("x", theme.MUTE, 14))
        x.setFixedSize(30, 30)
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setStyleSheet(
            f"QPushButton {{ background: {theme.PANEL2}; border: 1px solid {theme.LINE};"
            f"border-radius: 8px; }} QPushButton:hover {{ border-color: {theme.LINE2}; }}")
        x.clicked.connect(self.reject)
        head.addWidget(x, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)

        # the body scrolls when the dialog would be taller than the screen
        body_host = QWidget()
        self.body = QVBoxLayout(body_host)
        self.body.setContentsMargins(22, 18, 22, 4)
        self.body.setSpacing(16)
        self._scroll = _FitScroll()
        self._scroll.setWidget(body_host)
        lay.addWidget(self._scroll, 1)

        self.foot = QHBoxLayout()
        self.foot.setContentsMargins(22, 16, 22, 20)
        self.foot.setSpacing(10)
        self.foot.addStretch(1)
        lay.addLayout(self.foot)

    def primary_button(self) -> QPushButton | None:
        """The dialog's main action: the last coloured button of its footer
        (*Create Asset*, *Publish*, *Rename*…)."""
        found = None
        for i in range(self.foot.count()):
            widget = self.foot.itemAt(i).widget()
            if isinstance(widget, QPushButton) and {"accent", "primary", "good"} & set(
                    str(widget.property("cls") or "").split()):
                found = widget
        return found

    def enter_allowed(self, focus) -> bool:
        """May Enter approve the dialog while *focus* has the keyboard?"""
        return True

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focus = self.focusWidget()
            primary = self.primary_button()
            in_foot = any(self.foot.itemAt(i).widget() is focus
                          for i in range(self.foot.count()))
            if isinstance(focus, QPushButton) and in_foot and focus is not primary:
                focus.click()                    # Enter on Cancel is Cancel
            elif isinstance(focus, (QTextEdit, QPlainTextEdit)):
                event.ignore()                   # a new line in a text box, nothing else
            elif self.enter_accepts and primary is not None and primary.isEnabled() \
                    and primary.isVisibleTo(self) and self.enter_allowed(focus):
                primary.click()
            # never Qt's own guess: it presses the first button it finds (the
            # close cross, a pill), which is why Enter used to do nothing
            return
        super().keyPressEvent(event)

    def showEvent(self, event) -> None:
        """Centred on the parent window, never larger than the screen and
        never off it (a small laptop, Windows' display scaling)."""
        # no button "takes" Enter for itself (Qt's auto-default): Enter is the
        # dialog's to decide - see keyPressEvent
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
            button.setDefault(False)
        area = screen_area(self)
        limit = int(area.height() * theme.SCREEN_SHARE)
        self.setMaximumHeight(limit)
        self._scroll.cap = 16777215
        body = self._scroll.sizeHint().height()
        chrome = self.sizeHint().height() - body          # header + footer
        self._scroll.cap = max(120, limit - chrome)
        self._scroll.updateGeometry()
        self.layout().invalidate()       # the window's minimum height follows at once
        self.layout().activate()
        if body > self._scroll.cap and not getattr(self, "_widened", False):
            # the body will scroll: its scroll bar must not eat into the fields
            self._widened = True
            bar = self._scroll.verticalScrollBar().sizeHint().width()
            self.setFixedWidth(self.width() + bar)
        self.layout().activate()
        # (not adjustSize(): Qt caps that at two thirds of the screen)
        self.resize(self.width(), min(self.sizeHint().height(), limit))
        parent = self.parentWidget()
        centre = parent.window().geometry().center() if parent is not None else area.center()
        x = centre.x() - self.width() // 2
        y = centre.y() - self.height() // 2
        x = max(area.left() + 8, min(x, area.right() - self.width() - 8))
        y = max(area.top() + 8, min(y, area.bottom() - self.height() - 8))
        self.move(x, y)
        super().showEvent(event)


def field(label_text: str, widget: QWidget, hint: str = "") -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(7)
    row = QHBoxLayout()
    row.setSpacing(8)
    lab = label(label_text)
    lab.setStyleSheet(f"color: {theme.MUTE}; font-weight: 600;")
    lab.setFixedHeight(20)               # the same with or without a hint beside it
    row.addWidget(lab)
    if hint:
        hint_lab = label(hint, "faint small")
        hint_lab.setFixedHeight(20)
        row.addWidget(hint_lab)
    row.addStretch(1)
    box_l = QWidget()
    box_l.setLayout(row)
    lay.addWidget(box_l)
    lay.addWidget(widget)
    return box


def _stack(*widgets: QWidget, spacing: int = 4) -> QWidget:
    """Widgets stacked tightly (a control and the hint under it), so the
    hint lives inside the field's block instead of taking a body slot."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for w in widgets:
        lay.addWidget(w)
    return box


def line_edit(placeholder: str = "", mono: bool = False, text: str = "") -> QLineEdit:
    e = QLineEdit(text)
    e.setPlaceholderText(placeholder)
    if mono:
        set_cls(e, "mono")
    return e


def mark_state(edit: QLineEdit, state: str) -> None:
    edit.setProperty("state", state)
    edit.style().unpolish(edit)
    edit.style().polish(edit)


class PillRow(QWidget):
    """Selectable pill buttons (category picker, product picker…)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str, str | None]],
                 value: str, mono: bool = False, wrap: bool = False, parent=None,
                 cell: int = 150):
        super().__init__(parent)
        self._value = value
        self._mono = mono
        self._wrap = wrap
        self._options = options
        if wrap:
            # many options (the product catalog): a uniform grid that folds
            # into as many rows as the dialog width needs
            lay = FlowGridLayout(cell, 6, self)      # *cell*: the least width of a pill
        else:
            lay = QHBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(6)
            self.setFixedHeight(theme.CONTROL_H)     # sits level with an input beside it
        self._buttons = {}
        for oid, text, hue in options:
            b = QPushButton(text)
            b.setAutoDefault(False)              # in a dialog, Enter is not this pill's
            b.setFixedHeight(theme.CONTROL_H)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=oid: self.set_value(i, emit=True))
            self._buttons[oid] = (b, hue)
            lay.addWidget(b)
        if not wrap:
            lay.addStretch(1)
        self._sync()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._wrap:
            # A flow grid's height depends on its width, and that dependency
            # does not survive the nested box layouts of a dialog (group ->
            # stack -> field -> body): the parents would give it one row's
            # height and clip the rest. Claim the room from the real width.
            h = self.layout().heightForWidth(self.width())
            if h > 0 and h != self.minimumHeight():
                self.setMinimumHeight(h)
                self.updateGeometry()

    def value(self) -> str:
        return self._value

    def set_value(self, value: str, emit: bool = False) -> None:
        self._value = value
        self._sync()
        if emit:
            self.changed.emit(value)

    def _sync(self) -> None:
        for oid, (b, hue) in self._buttons.items():
            on = oid == self._value
            font = f'font-family: "{theme.MONO}"; font-size: 12px;' if self._mono else ""
            if on:
                # the chosen pill: a neutral lift (its own hue when it has one)
                bg = theme.mix(theme.PANEL2, hue, 0.16) if hue else "rgba(255,255,255,0.12)"
                accent = hue or theme.SELECT_LINE
                b.setStyleSheet(
                    f"QPushButton {{ background: {bg}; color: {theme.INK};"
                    f"border: 1px solid {accent}; border-radius: 8px;"
                    f"padding: 0 12px; font-weight: 600; {font} }}")
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background: {theme.PANEL2}; color: {theme.MUTE};"
                    f"border: 1px solid {theme.LINE}; border-radius: 8px;"
                    f"padding: 6px 12px; font-weight: 600; {font} }}"
                    f"QPushButton:hover {{ color: {theme.INK};"
                    f"border-color: {theme.LINE2}; }}")


class GroupedPillRow(QWidget):
    """Several `PillRow` grids under small headers, one selection across
    them all — the product picker grouped by format (USD · ABC · BGEO…).
    *groups* is ``[(label, hue, [(id, text), …]), …]`` in display order;
    picking a pill in one group clears the others. Same API as `PillRow`:
    ``value()``, ``set_value()``, ``changed``."""

    changed = Signal(str)

    def __init__(self, groups: list, value: str, mono: bool = True, parent=None):
        super().__init__(parent)
        self._value = value
        self._rows: list[PillRow] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        for glabel, hue, options in groups:
            if not options:
                continue
            head = label(glabel, "faint small")
            head.setStyleSheet(
                f'font-family: "{theme.MONO}"; font-size: 11px; font-weight: 700;'
                f"letter-spacing: 0.5px; color: {hue or theme.MUTE};")
            lay.addWidget(head)
            row = PillRow([(oid, text, hue) for oid, text in options],
                          value if any(oid == value for oid, _ in options) else "",
                          mono=mono, wrap=True)
            row.changed.connect(self._picked)
            self._rows.append(row)
            lay.addWidget(row)

    def _picked(self, value: str) -> None:
        self.set_value(value, emit=True)

    def value(self) -> str:
        return self._value

    def set_value(self, value: str, emit: bool = False) -> None:
        self._value = value
        for row in self._rows:
            row.set_value(value if value in row._buttons else "")
        if emit:
            self.changed.emit(value)


class NamePreview(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(
            f"NamePreview {{ background: {theme.BG}; border: 1px solid {theme.LINE};"
            f"border-radius: 10px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(7)
        lay.addWidget(label("NAME PREVIEW", "insp-kind"))
        self._code = QLabel()
        self._code.setTextFormat(Qt.TextFormat.RichText)
        self._code.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 14px;')
        lay.addWidget(self._code)

    def set_parts(self, parts: list[tuple[str, bool, str | None]]) -> None:
        html = []
        for i, (text, ok, hue) in enumerate(parts):
            color = hue or (theme.INK if ok else theme.FAINT)
            html.append(f'<span style="color:{color}">{text}</span>')
            if i < len(parts) - 1:
                html.append(f'<span style="color:{theme.FAINT}">_</span>')
        self._code.setText("".join(html))


class CreateAssetDialog(Modal):
    """Category pills → optional sub-folder → camelCase name → optional
    variant → live preview. *folder* (``char/crowd``: a category then
    sub-folders) pre-fills the category and the folder — the *New asset
    here* entry of the sidebar's right-click menu."""

    def __init__(self, parent, pvm, folder: str = ""):
        super().__init__(parent, "New Asset", "Create")
        self.pvm = pvm
        self.result_data = None
        cats = [(c["code"], c["code"], c["hue"]) for c in pvm.categories]
        where = [p for p in str(folder or "").split("/") if p]
        first = where[0] if where and where[0] in [c[0] for c in cats] else (
            cats[0][0] if cats else "char")
        self.cat = PillRow(cats, first)
        self.cat.changed.connect(lambda _: self._sync())
        self.body.addWidget(field("Category", self.cat))
        self.folder = line_edit("crowd/elite", mono=True)
        self.folder.setText("/".join(where[1:]))
        self.folder.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field("Folder", self.folder,
                                  "optional · a sub-folder of the category, made if new"))
        self.name = line_edit("battleTank", mono=True)
        self.name.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field("Name", self.name, "camelCase"))
        self.variant = line_edit("1A", mono=True)
        self.variant.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field("Variant", self.variant, "optional · e.g. 1A"))
        self.preview = NamePreview()
        self.body.addWidget(self.preview)

        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.create = btn("Create Asset", accent=True)
        self.create.clicked.connect(self._create)
        self.foot.addWidget(self.create)
        self.name.setFocus()
        self._sync()

    def _sync(self) -> None:
        name = self.name.text()
        variant = self.variant.text()
        name_ok = bool(_CAMEL_RE.match(name))
        var_ok = variant == "" or bool(_VARIANT_RE.match(variant))
        folder = self.folder.text().strip()
        try:
            core_naming.split_folder(folder)
            folder_ok = True
        except core_naming.NamingError:
            folder_ok = False
        mark_state(self.folder, "" if folder == "" else ("valid" if folder_ok else "invalid"))
        mark_state(self.name, "" if name == "" else ("valid" if name_ok else "invalid"))
        mark_state(self.variant,
                   "" if variant == "" else ("valid" if var_ok else "invalid"))
        hue = self.pvm.category_hue(self.cat.value())
        parts = [(self.pvm.abbr, True, None), (self.cat.value(), True, hue),
                 (name or "name", name_ok, None)]
        if variant:
            parts.append((variant, var_ok, None))
        self.preview.set_parts(parts)
        self.create.setEnabled(name_ok and var_ok and folder_ok)

    def _create(self) -> None:
        self.result_data = {
            "category": self.cat.value(),
            "subfolder": "/".join(core_naming.split_folder(self.folder.text())),
            "name": self.name.text(),
            "variant": self.variant.text() or None,
        }
        self.accept()


_DEPT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")


class NewDepartmentDialog(Modal):
    """Name a new department for an entity — this one only, or for every
    asset / shot of the project (added to the project config). *planned*
    are the project's departments this entity does not have yet: one click
    on one fills the name."""

    def __init__(self, parent, entity_name: str, kind: str, existing: list[str],
                 planned: list[str] | None = None):
        super().__init__(parent, "New department", entity_name)
        self.result_data = None
        self._existing = {e.lower() for e in existing}
        self._planned = [p for p in (planned or []) if p.lower() not in self._existing]
        if self._planned:
            self.plan = PillRow([(p, p, None) for p in self._planned], "", wrap=True)
            self.plan.changed.connect(self._pick)
            self.body.addWidget(field("From the project's plan", self.plan,
                                      "not created on this one yet"))
        self.name = line_edit("Groom", mono=True)
        self.name.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field("Department", self.name,
                                  "letters and digits · e.g. Groom, FX, Lookdev"))
        self.hint = label("", "faint small")
        self.hint.setStyleSheet(f"color: {theme.DANGER}; font-size: 12px;")
        self.body.addWidget(self.hint)
        plural = "assets" if kind == "asset" else "shots"
        self.scope = PillRow([("entity", f"This {kind} only", None),
                              ("project", f"All {plural} of the project", None)],
                             "entity")
        self.body.addWidget(field("Applies to", self.scope,
                                  "project-wide = added to the project's plan"))
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.create = btn("Create department", accent=True)
        self.create.clicked.connect(self._create)
        self.foot.addWidget(self.create)
        self.name.setFocus()
        self._sync()

    def _pick(self, name: str) -> None:
        """A department of the plan was clicked: it is the name. It is in
        the project's list already, so it applies to this entity only."""
        self.name.setText(name)
        self.scope.set_value("entity")

    def _sync(self) -> None:
        name = self.name.text().strip()
        ok = bool(_DEPT_RE.match(name))
        exists = name.lower() in self._existing
        mark_state(self.name, "" if name == "" else
                   ("valid" if ok and not exists else "invalid"))
        self.hint.setText("already exists" if exists else
                          ("" if ok or name == "" else
                           "letters and digits only, starting with a letter"))
        self.create.setEnabled(ok and not exists)

    def _create(self) -> None:
        self.result_data = {"department": self.name.text().strip(),
                            "scope": self.scope.value()}
        self.accept()


class NewTaskDialog(Modal):
    """Name a new task inside a department (default ``main``)."""

    def __init__(self, parent, entity_name: str, dept: str, existing: list[str],
                 default: str = "main"):
        super().__init__(parent, "New task", f"{entity_name} · {dept}")
        self.result_data = None
        self._existing = set(existing)
        self.name = line_edit("main", mono=True, text=default)
        self.name.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field("Task", self.name, "camelCase · e.g. main, review, layoutA"))
        self.hint = label("", "faint small")
        self.hint.setStyleSheet(f"color: {theme.DANGER}; font-size: 12px;")
        self.body.addWidget(self.hint)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.create = btn("Create task", accent=True)
        self.create.clicked.connect(self._create)
        self.foot.addWidget(self.create)
        self.name.setFocus()
        self.name.selectAll()
        self._sync()

    def _sync(self) -> None:
        name = self.name.text().strip()
        ok = bool(_CAMEL_RE.match(name))
        exists = name in self._existing
        mark_state(self.name, "" if name == "" else
                   ("valid" if ok and not exists else "invalid"))
        self.hint.setText("already exists" if exists else
                          ("" if ok or name == "" else "camelCase: start lowercase, no spaces"))
        self.create.setEnabled(ok and not exists)

    def _create(self) -> None:
        self.result_data = {"task": self.name.text().strip()}
        self.accept()


class NewProductDialog(Modal):
    """A custom product type for the project (Export page → right-click →
    New product → Custom…): camelCase name and owning department. The file
    format is implicit in the name (``usdGroom`` publishes ``.usd`` —
    `publish.product_ext`) and previewed live under the field. Names
    already in the catalog or on disk are refused live."""

    def __init__(self, parent, entity_name: str, kind: str, existing: list[str],
                 departments: list[str]):
        super().__init__(parent, "New product type", f"{entity_name} · {kind}")
        self.result_data = None
        self._existing = set(existing)
        self.name = line_edit("usdModeling", mono=True)
        self.name.textChanged.connect(lambda _: self._sync())
        self.fmt = label("", "faint small")
        self.fmt.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12px; color: {theme.MUTE};')
        self.hint = label("", "faint small")
        self.hint.setStyleSheet(f"color: {theme.DANGER}; font-size: 12px;")
        self.body.addWidget(field("Product", _stack(self.name, self.fmt, self.hint),
                                  "camelCase · format first, then what: usdGroom, abcCrowd"))
        self.dept = None
        if departments:
            # a wrapping grid: a project may have many departments, and a
            # single row would squeeze the names until they are unreadable
            self.dept = PillRow([(dp, dp, None) for dp in departments], departments[0],
                                mono=True, wrap=True)
            self.body.addWidget(field("Department", self.dept,
                                      "the one a publish turns Done"))
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.create = btn("Create product", accent=True)
        self.create.clicked.connect(self._create)
        self.foot.addWidget(self.create)
        self.name.setFocus()
        self._sync()

    def _sync(self) -> None:
        from escale.core.publish import product_ext
        name = self.name.text().strip()
        ok = bool(_CAMEL_RE.match(name))
        exists = name in self._existing
        mark_state(self.name, "" if name == "" else
                   ("valid" if ok and not exists else "invalid"))
        ext = product_ext(name) if ok else ""
        self.fmt.setText(f"publishes {ext} files" if ext else "")
        self.hint.setText("already exists" if exists else
                          ("" if ok or name == "" else "camelCase: start lowercase, no spaces"))
        self.create.setEnabled(ok and not exists)

    def _create(self) -> None:
        self.result_data = {
            "name": self.name.text().strip(),
            "dept": self.dept.value() if self.dept is not None else "",
        }
        self.accept()


class CreateShotDialog(Modal):
    def __init__(self, parent, pvm):
        super().__init__(parent, "New Shot", "Create")
        self.pvm = pvm
        self.result_data = None
        grid = QHBoxLayout()
        grid.setSpacing(14)
        self.seq = line_edit("20", mono=True)
        self.seq.textChanged.connect(lambda _: self._sync())
        grid.addWidget(field("Sequence", self.seq, "number"), 1)
        self.shot = line_edit("10", mono=True)
        self.shot.textChanged.connect(lambda _: self._sync())
        grid.addWidget(field("Shot", self.shot, "number"), 1)
        host = QWidget()
        host.setLayout(grid)
        self.body.addWidget(host)

        if pvm.sequences:
            sug = QVBoxLayout()
            sug.setSpacing(8)
            sug.addWidget(label("EXISTING SEQUENCES", "insp-kind"))
            row = QHBoxLayout()
            row.setSpacing(6)
            for s in pvm.sequences:
                b = btn(s["code"], sm=True)
                b.clicked.connect(
                    lambda _=False, c=s["code"]: self.seq.setText(str(int(c[2:]))))
                row.addWidget(b)
            row.addStretch(1)
            sug.addLayout(row)
            host2 = QWidget()
            host2.setLayout(sug)
            self.body.addWidget(host2)

        self.preview = NamePreview()
        self.body.addWidget(self.preview)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.create = btn("Create Shot", accent=True)
        self.create.clicked.connect(self._create)
        self.foot.addWidget(self.create)
        self.seq.setFocus()
        self._sync()

    def _sync(self) -> None:
        seq, shot = self.seq.text(), self.shot.text()
        seq_ok, shot_ok = seq.isdigit(), shot.isdigit()
        mark_state(self.seq, "" if not seq else ("valid" if seq_ok else "invalid"))
        mark_state(self.shot, "" if not shot else ("valid" if shot_ok else "invalid"))
        seq_code = f"sq{int(seq):04d}" if seq_ok else "sq____"
        shot_code = f"sh{int(shot):04d}" if shot_ok else "sh____"
        self.preview.set_parts([(seq_code, seq_ok, theme.SHOT_HUE),
                                (shot_code, shot_ok, None)])
        self.create.setEnabled(seq_ok and shot_ok)

    def _create(self) -> None:
        self.result_data = {"sequence": int(self.seq.text()),
                            "shot": int(self.shot.text())}
        self.accept()


class NewProjectDialog(Modal):
    """Name, abbreviation, root folder — and the folder layout the project
    will be scaffolded with (your default layout if you saved one, else THE
    PROTOCOL's), editable right here."""

    def enter_allowed(self, focus) -> bool:
        """Not while a folder of the layout is being typed: Enter there ends
        the name, it must not create the project."""
        editor = getattr(self, "editor", None)
        return not (editor is not None and focus is not None and editor.isAncestorOf(focus))

    def __init__(self, parent, default_root: str = "", layout: dict | None = None):
        super().__init__(parent, "New Project", "Project", wide=True)
        self.editor = None                       # built below (see enter_allowed)
        self.setFixedWidth(680)
        self.result_data = None
        grid = QHBoxLayout()
        grid.setSpacing(14)
        self.name = line_edit("Adept")
        self.name.textChanged.connect(lambda _: self._sync())
        grid.addWidget(field("Project name", self.name, "PascalCase"), 1)
        self.abbr = line_edit("ADP", mono=True)
        self.abbr.textChanged.connect(self._upper)
        grid.addWidget(field("Abbreviation", self.abbr, "3 caps or more"), 1)
        host = QWidget()
        host.setLayout(grid)
        self.body.addWidget(host)
        self.root = line_edit("Where the project folder is created", mono=True,
                              text=default_root)
        self.root.textChanged.connect(lambda _: self._sync())
        # the folder icon at the right end of the field opens a folder picker
        pick = self.root.addAction(icons.icon("folderOpen", theme.MUTE, 15),
                                   QLineEdit.ActionPosition.TrailingPosition)
        pick.setToolTip("Choose the folder…")
        pick.triggered.connect(self._pick_root)
        self.body.addWidget(field("Root folder", self.root,
                                  "type a path, or click the folder icon"))

        from escale.gui.layout_editor import LayoutEditor
        from qtpy.QtWidgets import QScrollArea

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label("FOLDERS", "insp-kind"))
        hint = ElidedLabel("rename, add or remove — created with the project", "faint small")
        head.addWidget(hint, 1)              # gives way to the buttons, never pushes them
        reset = btn("PROTOCOL layout", "refresh", sm=True, ghost=True)
        reset.setToolTip("Back to THE PROTOCOL's default folders")
        reset.clicked.connect(lambda *_: self.editor.set_layout(core_layout.default_layout()))
        head.addWidget(reset)
        self.save_default = btn("Save as my default", sm=True)
        self.save_default.setToolTip("New projects will start from this layout")
        self.save_default.clicked.connect(self._save_default)
        head.addWidget(self.save_default)
        self.body.addLayout(head)
        self.editor = LayoutEditor(layout or core_layout.default_layout(),
                                   project_name="Project")
        self.editor.changed.connect(self._sync)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(340)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.editor)
        self.body.addWidget(scroll)
        self._problems = label("", "small")
        self._problems.setStyleSheet(f"color: {theme.DANGER}; font-size: 12px;")
        self._problems.setWordWrap(True)
        self._problems.hide()
        self.body.addWidget(self._problems)

        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.create = btn("Create Project", accent=True)
        self.create.clicked.connect(self._create)
        self.foot.addWidget(self.create)
        self.name.setFocus()
        self._sync()

    def _pick_root(self) -> None:
        start = self.root.text().strip()
        if not start or not Path(start).is_dir():
            start = str(Path.home())
        path = QFileDialog.getExistingDirectory(
            self, "Where to create the project", start)
        if path:
            self.root.setText(path)

    def _upper(self, text: str) -> None:
        self.abbr.blockSignals(True)
        self.abbr.setText(text.upper())
        self.abbr.blockSignals(False)
        self._sync()

    def _sync(self) -> None:
        name_ok = bool(re.match(r"^[A-Z][A-Za-z0-9]+$", self.name.text()))
        abbr_ok = bool(re.match(r"^[A-Z]{3,}$", self.abbr.text()))
        mark_state(self.name, "" if not self.name.text()
                   else ("valid" if name_ok else "invalid"))
        mark_state(self.abbr, "" if not self.abbr.text()
                   else ("valid" if abbr_ok else "invalid"))
        self.editor.set_project_name(self.name.text() or "Project")
        problems = self.editor.problems()
        self._problems.setText(" · ".join(problems))
        self._problems.setVisible(bool(problems))
        self.save_default.setEnabled(not problems)
        self.create.setEnabled(name_ok and abbr_ok and bool(self.root.text())
                               and not problems)

    def _save_default(self) -> None:
        if self.editor.problems():
            return
        core_user.update(layout=self.editor.current())
        self.save_default.setText("Saved as my default")

    def _create(self) -> None:
        self.result_data = {"name": self.name.text(), "abbr": self.abbr.text(),
                            "root": self.root.text(), "layout": self.editor.current()}
        self.accept()


class SimplePrompt(Modal):
    """Save-version / Publish prompt: optional pill options + a comment.
    *field_label* / *field_hint* rename the text field when it is not a
    comment (the New asset / New shot prompt of a Prism project)."""

    def __init__(self, parent, title: str, eyebrow: str, placeholder: str,
                 submit_label: str, options: list[str] | None = None,
                 options_label: str = "", option_text: dict | None = None,
                 option_hints: dict | None = None,
                 field_label: str = "Comment", field_hint: str = "optional"):
        super().__init__(parent, title, eyebrow)
        self.result_data = None
        self.options = None
        self._hints = option_hints or {}
        if options:
            texts = option_text or {}
            self.options = PillRow([(o, texts.get(o, o), None) for o in options],
                                   options[0], mono=not option_text)
            self.body.addWidget(field(options_label or "Type", self.options))
            if self._hints:
                self.hint = label(self._hints.get(options[0], ""), "faint small")
                self.hint.setStyleSheet(
                    f'font-family: "{theme.MONO}"; font-size: 12px; color: {theme.MUTE};')
                self.body.addWidget(self.hint)
                self.options.changed.connect(
                    lambda v: self.hint.setText(self._hints.get(v, "")))
        self.comment = line_edit(placeholder)
        self.body.addWidget(field(field_label, self.comment, field_hint))
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        submit = btn(submit_label, accent=True)
        submit.clicked.connect(self._submit)
        self.foot.addWidget(submit)
        self.comment.setFocus()

    def _submit(self) -> None:
        self.result_data = {
            "value": self.options.value() if self.options else "",
            "comment": self.comment.text(),
        }
        self.accept()


class PublishFilesDialog(Modal):
    """The Publish dialog — for the latest scene file (the Publish button)
    or for files dropped on the Export page: *which product is this, and is
    it a minor or a major?* The file names, the product types as a wrapping
    pill grid **grouped by format** (USD · ABC · BGEO…, *formats* =
    ``{product: bucket}``; the groups whose format matches the files come
    first — `suggest_products` order — with a live ``.usd · modeling`` hint), the
    step — **Minor** (files added to the current major folder, ``v02.004``)
    or **Major** (a new folder, ``v03.001``) — previewing the version each
    would write for the chosen product (*nexts*: ``{product: {"minor":
    Version, "major": Version}}``), a comment. *New product type…* hands
    back ``{"new_product": True}`` so the shell can create one and come
    back here."""

    _SHOWN = 6          # file names listed before "+ N more"
    STEPS = ("minor", "major")
    _STEP_TEXT = {"minor": "Minor", "major": "Major"}
    _STEP_HINT = {"minor": "into the current major folder",
                  "major": "a new take, a new folder"}

    def __init__(self, parent, entity_name: str, filenames: list[str],
                 products: list[str], hints: dict | None = None,
                 nexts: dict | None = None, formats: dict | None = None):
        super().__init__(parent, "Publish", f"{entity_name} · publish", wide=True)
        self.result_data = None
        self._hints = hints or {}
        self._nexts = nexts or {}
        n = len(filenames)
        shown = filenames[:self._SHOWN]
        if n > self._SHOWN:
            shown.append(f"+ {n - self._SHOWN} more")
        files = QLabel("\n".join(shown))
        files.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12px; color: {theme.MUTE};'
            f"background: {theme.BG}; border-radius: 8px; padding: 8px 10px;")
        self.body.addWidget(field(f"{n} file{'s' if n != 1 else ''}", files,
                                  "copied into export/<product>/v02/ as name_v003.ext"))
        self.options = GroupedPillRow(
            self._grouped(products, formats or {}), products[0], mono=True)
        self.hint = label(self._hints.get(products[0], ""), "faint small")
        self.hint.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12px; color: {theme.MUTE};')
        self.body.addWidget(field("Product", _stack(self.options, self.hint),
                                  "by format · matching formats first"))
        self.step = PillRow([(b, self._STEP_TEXT[b], None) for b in self.STEPS],
                            self.STEPS[0])
        self.step_hint = label("", "faint small")
        self.step_hint.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12px; color: {theme.MUTE};')
        self.body.addWidget(field("Step", _stack(self.step, self.step_hint)))
        self.options.changed.connect(self._sync_hints)
        self.step.changed.connect(self._sync_hints)
        self.comment = line_edit("Publish note (optional)")
        self.body.addWidget(field("Comment", self.comment, "optional"))
        new = btn("New product type…", ghost=True)
        new.clicked.connect(self._new_product)
        self.foot.insertWidget(0, new)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        submit = btn("Publish", accent=True)
        submit.clicked.connect(self._submit)
        self.foot.addWidget(submit)
        self.comment.setFocus()
        self._sync_hints()

    @staticmethod
    def _grouped(products: list[str], formats: dict) -> list:
        """``[(label, hue, [(product, product), …]), …]`` — one group per
        format bucket, in order of first appearance (so the matching
        formats stay first), the pills in the given order inside."""
        groups: dict[str, list] = {}
        for p in products:
            groups.setdefault(str(formats.get(p) or "other"), []).append((p, p))
        return [(bucket.upper(), theme.FMT_COLORS.get(bucket), opts)
                for bucket, opts in groups.items()]

    def _sync_hints(self, *_) -> None:
        product = self.options.value()
        step = self.step.value()
        self.hint.setText(self._hints.get(product, ""))
        nxt = (self._nexts.get(product) or {}).get(step)
        self.step_hint.setText(
            (f"{vstr(nxt)}  ·  " if nxt else "") + self._STEP_HINT.get(step, ""))

    def _new_product(self) -> None:
        self.result_data = {"new_product": True}
        self.accept()

    def _submit(self) -> None:
        self.result_data = {
            "value": self.options.value(),
            "bump": self.step.value() or "minor",
            "comment": self.comment.text(),
        }
        self.accept()


class NewIdentifierDialog(Modal):
    """A custom media identifier for the project (Media page → right-click
    → New identifier → Custom…): letters and digits, starting with a letter
    (``QC``, ``turntable``, ``char04``). Names already in the catalog or on
    disk are refused live, case-insensitively."""

    _RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")

    def __init__(self, parent, entity_name: str, existing: list[str]):
        super().__init__(parent, "New identifier", f"{entity_name} · media")
        self.result_data = None
        self._existing = {e.lower() for e in existing}
        self.name = line_edit("QC", mono=True)
        self.name.textChanged.connect(lambda _: self._sync())
        self.hint = label("", "faint small")
        self.hint.setStyleSheet(f"color: {theme.DANGER}; font-size: 12px;")
        self.body.addWidget(field(
            "Identifier", _stack(self.name, self.hint),
            "letters and digits · saved for every asset and shot"))
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.create = btn("Create identifier", accent=True)
        self.create.clicked.connect(self._create)
        self.foot.addWidget(self.create)
        self.name.setFocus()
        self._sync()

    def _sync(self) -> None:
        name = self.name.text().strip()
        ok = bool(self._RE.match(name))
        exists = name.lower() in self._existing
        mark_state(self.name, "" if name == "" else
                   ("valid" if ok and not exists else "invalid"))
        self.hint.setText("already exists" if exists and name else
                          ("" if ok or name == "" else
                           "letters and digits only, starting with a letter"))
        self.create.setEnabled(ok and not exists)

    def _create(self) -> None:
        self.result_data = {"name": self.name.text().strip()}
        self.accept()


class PublishMediaDialog(Modal):
    """Media dropped on the Media page (or picked for *Publish to X…*):
    *which identifier?* The dropped names (folders end in ``/`` and are
    copied whole), the identifiers as pill grids grouped by family (3D ·
    2D · Review · Custom · on disk — *groups* is ``[(family, [names])]``),
    a line previewing the version it opens (*nexts* ``{identifier:
    "v0004"}``), a comment. *New identifier…* hands back
    ``{"new_identifier": True}`` so the shell can create one and come back."""

    _SHOWN = 6

    def __init__(self, parent, entity_name: str, names: list[str],
                 groups: list, selected: str, nexts: dict | None = None):
        super().__init__(parent, "Publish media", f"{entity_name} · media", wide=True)
        self.result_data = None
        self._nexts = nexts or {}
        n = len(names)
        shown = names[:self._SHOWN] + ([f"+ {n - self._SHOWN} more"] if n > self._SHOWN else [])
        box = QLabel("\n".join(shown))
        box.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12px; color: {theme.MUTE};'
            f"background: {theme.BG}; border-radius: 8px; padding: 8px 10px;")
        self.body.addWidget(field(f"{n} item{'s' if n != 1 else ''}", box,
                                  "copied into renders/<identifier>/v0004/"))
        hues = {"3D": theme.TYPE_COLORS["render"], "2D": theme.TYPE_COLORS["mov"],
                "Review": theme.TYPE_COLORS["playblast"],
                "Custom": theme.TYPE_COLORS["still"]}
        self.options = GroupedPillRow(
            [(fam.upper(), hues.get(fam), [(i, i) for i in idents])
             for fam, idents in groups], selected, mono=True)
        self.hint = label("", "faint small")
        self.hint.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12px; color: {theme.MUTE};')
        self.body.addWidget(field("Identifier", _stack(self.options, self.hint),
                                  "media under one identifier version up"))
        self.options.changed.connect(self._sync)
        self.comment = line_edit("What is this version? (optional)")
        self.body.addWidget(field("Comment", self.comment, "optional"))
        new = btn("New identifier…", ghost=True)
        new.clicked.connect(self._new_identifier)
        self.foot.insertWidget(0, new)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        submit = btn("Publish", accent=True)
        submit.clicked.connect(self._submit)
        self.foot.addWidget(submit)
        self.comment.setFocus()
        self._sync()

    def _sync(self, *_) -> None:
        ident = self.options.value()
        nxt = self._nexts.get(ident)
        self.hint.setText(f"{nxt}  ·  next version of {ident}" if nxt and ident else "")

    def _new_identifier(self) -> None:
        self.result_data = {"new_identifier": True}
        self.accept()

    def _submit(self) -> None:
        if not self.options.value():
            return
        self.result_data = {"value": self.options.value(),
                            "comment": self.comment.text()}
        self.accept()


class NewVariableDialog(Modal):
    def __init__(self, parent, existing_keys: set):
        super().__init__(parent, "New Variable", "Variables")
        self.result_data = None
        self._existing = existing_keys
        self.key = line_edit("MY_TOKEN", mono=True)
        self.key.textChanged.connect(self._upper)
        self.body.addWidget(field("Name", self.key, "UPPER_SNAKE, used as $NAME"))
        self.value = line_edit(mono=True)
        self.body.addWidget(field("Value", self.value))
        self.desc = line_edit()
        self.body.addWidget(field("Description", self.desc, "optional"))
        self.scope = PillRow([("project", "project", theme.SCOPE_COLORS["project"]),
                              ("user", "user", theme.SCOPE_COLORS["user"])], "project")
        self.body.addWidget(field("Scope", self.scope))
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.create = btn("Create Variable", accent=True)
        self.create.clicked.connect(self._create)
        self.foot.addWidget(self.create)
        self.key.setFocus()
        self._sync()

    def _upper(self, text: str) -> None:
        self.key.blockSignals(True)
        self.key.setText(re.sub(r"[^A-Z0-9_]", "", text.upper()))
        self.key.blockSignals(False)
        self._sync()

    def _sync(self) -> None:
        from escale.core.variables import is_valid_key
        key = self.key.text()
        ok = is_valid_key(key) and key not in self._existing
        mark_state(self.key, "" if not key else ("valid" if ok else "invalid"))
        self.create.setEnabled(ok)

    def _create(self) -> None:
        self.result_data = {
            "key": self.key.text(), "value": self.value.text(),
            "desc": self.desc.text(), "scope": self.scope.value(),
        }
        self.accept()
