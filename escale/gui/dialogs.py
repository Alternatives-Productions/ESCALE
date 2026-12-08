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
from escale.gui import icons, motion, theme
from escale.gui.widgets import (ElidedLabel, FlowGridLayout, breakable, btn, label,
                                screen_area,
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


class _Scrim(QWidget):
    """The dimmed veil over the window while a dialog is open: it says "this
    comes first" and fades in (the dialog itself is never animated — its
    text is to be read at once)."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setGeometry(window.rect())
        self.alpha = 0.42

    def set_alpha(self, value: float) -> None:
        self.alpha = value
        self.update()

    def paintEvent(self, event) -> None:
        from qtpy.QtGui import QColor, QPainter
        painter = QPainter(self)
        veil = QColor(8, 8, 10)
        veil.setAlphaF(max(0.0, min(1.0, self.alpha)))
        painter.fillRect(self.rect(), veil)
        painter.end()


class Modal(QDialog):
    """Frameless rounded modal, centered on the parent window, over a
    dimmed veil (`_Scrim`).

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
            f"border: 1px solid {theme.LINE2}; border-radius: {theme.RADIUS_LG}px; }}")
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
        t.setStyleSheet(f"font-size: {theme.FS_LG}px; font-weight: 700;")
        head_txt.addWidget(t)
        head.addLayout(head_txt, 1)
        x = QPushButton()
        x.setIcon(icons.icon("x", theme.MUTE, 14))
        x.setFixedSize(30, 30)
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setStyleSheet(
            f"QPushButton {{ background: {theme.PANEL2}; border: 1px solid {theme.LINE};"
            f"border-radius: {theme.RADIUS}px; }} QPushButton:hover {{ border-color: {theme.LINE2}; }}")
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
        self._scrim = None
        self.finished.connect(self._lift_scrim)

    def _drop_scrim(self) -> None:
        """Dim the window behind the dialog (once it is on screen)."""
        parent = self.parentWidget()
        if parent is None or self._scrim is not None:
            return
        try:
            window = parent.window()
            if not window.isVisible():
                return
            self._scrim = _Scrim(window)
            self._scrim.show()
            self._scrim.raise_()
            if motion.enabled():
                self._scrim.set_alpha(0.0)
                motion.animate(self._scrim, 0.0, 0.42, motion.BASE, self._scrim.set_alpha)
        except RuntimeError:
            self._scrim = None

    def _lift_scrim(self, *_) -> None:
        scrim, self._scrim = self._scrim, None
        if scrim is not None:
            try:
                scrim.hide()
                scrim.setParent(None)
                scrim.deleteLater()
            except RuntimeError:
                pass

    def closeEvent(self, event) -> None:
        self._lift_scrim()
        super().closeEvent(event)

    def hideEvent(self, event) -> None:
        self._lift_scrim()
        super().hideEvent(event)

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
        self.fit()
        self._drop_scrim()
        super().showEvent(event)

    def fit(self) -> None:
        """Size the dialog to what it holds and centre it — at show time, and
        again when its content changes much (a section unfolded)."""
        # no button "takes" Enter for itself (Qt's auto-default): Enter is the
        # dialog's to decide - see keyPressEvent
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
            button.setDefault(False)
        area = screen_area(self)
        limit = int(area.height() * theme.SCREEN_SHARE)
        self.setMaximumHeight(limit)
        self._scroll.cap = 16777215
        self.body.invalidate()           # what it holds may have just changed
        body = self._scroll.sizeHint().height()
        if getattr(self, "_chrome", None) is None:
            # header + footer: measured once, at the first show. Later (a
            # section unfolded while the dialog is open) the dialog's own
            # size hint lags behind its content and the sum came out wrong —
            # the dialog then grew past the screen.
            self._chrome = self.sizeHint().height() - body
        chrome = self._chrome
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
        self.setMinimumHeight(0)         # let it shrink too: the layout sets its floor again
        self.resize(self.width(), min(chrome + min(body, self._scroll.cap), limit))
        parent = self.parentWidget()
        centre = parent.window().geometry().center() if parent is not None else area.center()
        x = centre.x() - self.width() // 2
        y = centre.y() - self.height() // 2
        x = max(area.left() + 8, min(x, area.right() - self.width() - 8))
        y = max(area.top() + 8, min(y, area.bottom() - self.height() - 8))
        self.move(x, y)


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
            font = f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px;' if self._mono else ""
            if on:
                # the chosen pill: a neutral lift (its own hue when it has one)
                bg = theme.mix(theme.PANEL2, hue, 0.16) if hue else "rgba(255,255,255,0.12)"
                accent = hue or theme.SELECT_LINE
                b.setStyleSheet(
                    f"QPushButton {{ background: {bg}; color: {theme.INK};"
                    f"border: 1px solid {accent}; border-radius: {theme.RADIUS}px;"
                    f"padding: 0 12px; font-weight: 600; {font} }}")
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background: {theme.PANEL2}; color: {theme.MUTE};"
                    f"border: 1px solid {theme.LINE}; border-radius: {theme.RADIUS}px;"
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
                f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px; font-weight: 700;'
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
            f"border-radius: {theme.RADIUS}px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(7)
        lay.addWidget(label("NAME PREVIEW", "insp-kind"))
        self._code = QLabel()
        self._code.setTextFormat(Qt.TextFormat.RichText)
        self._code.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_BASE}px;')
        lay.addWidget(self._code)

    def set_parts(self, parts: list[tuple[str, bool, str | None]],
                  separator: str = "_") -> None:
        html = []
        for i, (text, ok, hue) in enumerate(parts):
            color = hue or (theme.INK if ok else theme.FAINT)
            html.append(f'<span style="color:{color}">{text}</span>')
            if i < len(parts) - 1:
                html.append(f'<span style="color:{theme.FAINT}">{separator}</span>')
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
        # the project's own rule for names (camelCase, or letters and digits)
        conv = self.pvm.project.convention
        name_ok = bool(name) and conv.valid_name(name, "Asset name")[0]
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
        from escale.core import convention as core_convention

        if conv.asset_template != core_convention.DEFAULTS["asset"]["template"] \
                and name_ok and var_ok:
            # a project that changed the asset pattern: the name as IT writes it
            try:
                parts = [(conv.asset_name(self.cat.value(), name, variant or None),
                          True, None)]
            except Exception:  # noqa: BLE001 - the preview never stops the dialog
                pass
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
        self.hint.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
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
                 default: str = "main", convention=None):
        super().__init__(parent, "New task", f"{entity_name} · {dept}")
        self.result_data = None
        self._existing = set(existing)
        # the project's rule for names (None: THE PROTOCOL's camelCase)
        self._conv = convention
        self._free = getattr(convention, "case", "camel") != "camel"
        self.name = line_edit("main", mono=True, text=default)
        self.name.textChanged.connect(lambda _: self._sync())
        self.body.addWidget(field(
            "Task", self.name, ("letters and digits" if self._free else "camelCase")
            + " · e.g. main, review, layoutA"))
        self.hint = label("", "faint small")
        self.hint.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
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
        ok = (bool(name) and self._conv.valid_name(name, "Task name")[0]) \
            if self._conv is not None else bool(_CAMEL_RE.match(name))
        exists = name in self._existing
        mark_state(self.name, "" if name == "" else
                   ("valid" if ok and not exists else "invalid"))
        self.hint.setText("already exists" if exists else
                          ("" if ok or name == "" else
                           ("letters and digits only" if self._free
                            else "camelCase: start lowercase, no spaces")))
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
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.MUTE};')
        self.hint = label("", "faint small")
        self.hint.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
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
    """A sequence number and a shot number. How they are written (prefixes,
    digits, what stands between them) and how they are counted (*Numbered
    by*: 10, 20, 30…) is the project's naming convention: the preview shows
    the name as the project writes it, and the next free number is proposed
    — in grey in the fields, and typed for you by a click on a sequence."""

    def __init__(self, parent, pvm):
        super().__init__(parent, "New Shot", "Create")
        self.pvm = pvm
        self.result_data = None
        self.conv = pvm.project.convention
        self.step = self.conv.step
        self._taken: dict = {}               # sequence number -> its shot numbers
        for vm in pvm.shots:
            try:
                parsed = self.conv.parse_shot(vm.full_name)
            except Exception:  # noqa: BLE001 - a shot named another way: not counted
                continue
            self._taken.setdefault(int(parsed["sequence"]), []).append(int(parsed["shot"]))
        known = [n for n in (self._sequence_number(s["code"]) for s in pvm.sequences)
                 if n is not None] + list(self._taken)
        grid = QHBoxLayout()
        grid.setSpacing(14)
        # in grey: the next sequence, the next shot (what the convention counts by)
        self.seq = line_edit(str(max(known) + self.step if known else self.step), mono=True)
        self.seq.textChanged.connect(lambda _: self._sync())
        grid.addWidget(field("Sequence", self.seq, "number"), 1)
        self.shot = line_edit(str(self.step), mono=True)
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
                number = self._sequence_number(s["code"])
                if number is None:
                    continue
                b = btn(s["code"], sm=True)
                b.setToolTip("This sequence, and its next shot")
                b.clicked.connect(lambda _=False, n=number: self._pick_sequence(n))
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

    @staticmethod
    def _sequence_number(code: str):
        """``sq0020`` → 20, whatever the project's prefix is."""
        match = re.search(r"(\d+)$", str(code or ""))
        return int(match.group(1)) if match else None

    def next_shot(self, sequence: int) -> int:
        """The next shot of *sequence*: after its last one, by the
        convention's step (the first one when the sequence is new)."""
        taken = self._taken.get(int(sequence)) or []
        return (max(taken) + self.step) if taken else self.step

    def _pick_sequence(self, number: int) -> None:
        self.seq.setText(str(number))
        self.shot.setText(str(self.next_shot(number)))

    def _code(self, kind: str, text: str) -> tuple:
        """The sequence / shot as the project writes it, and whether it is one."""
        rule = self.conv.shot
        prefix = str(rule["sequence_prefix" if kind == "sequence" else "shot_prefix"])
        blank = prefix + "_" * int(rule["padding"])
        if not text.isdigit() or int(text) <= 0:
            return blank, False
        try:
            return (self.conv.normalize_sequence(int(text)) if kind == "sequence"
                    else self.conv.normalize_shot(int(text))), True
        except Exception:  # noqa: BLE001
            return blank, False

    def _sync(self) -> None:
        seq, shot = self.seq.text(), self.shot.text()
        seq_code, seq_ok = self._code("sequence", seq)
        shot_code, shot_ok = self._code("shot", shot)
        mark_state(self.seq, "" if not seq else ("valid" if seq_ok else "invalid"))
        mark_state(self.shot, "" if not shot else ("valid" if shot_ok else "invalid"))
        if seq_ok:                           # in grey: the next shot of that sequence
            self.shot.setPlaceholderText(str(self.next_shot(int(seq))))
        self.preview.set_parts([(seq_code, seq_ok, theme.SHOT_HUE),
                                (shot_code, shot_ok, None)],
                               separator=str(self.conv.shot["separator"]))
        self.create.setEnabled(seq_ok and shot_ok)

    def _create(self) -> None:
        self.result_data = {"sequence": int(self.seq.text()),
                            "shot": int(self.shot.text())}
        self.accept()


class NewProjectDialog(Modal):
    """A new project in two steps. **First** what every project needs: its
    name, its abbreviation, where it goes — then *Create Project*. The
    folder layout it is scaffolded with (your default one if you saved one,
    else THE PROTOCOL's) is the right one most of the time, so it is only
    named here; **Customise folders…** unfolds the whole tree for the
    projects that need another."""

    def enter_allowed(self, focus) -> bool:
        """Not while a folder of the layout is being typed: Enter there ends
        the name, it must not create the project."""
        editor = getattr(self, "editor", None)
        return not (editor is not None and focus is not None and editor.isAncestorOf(focus))

    def __init__(self, parent, default_root: str = "", layout: dict | None = None,
                 studio_names: bool = False):
        super().__init__(parent, "New Project", "Project", wide=True)
        self.editor = None                       # built below (see enter_allowed)
        self.result_data = None
        self.names = None                        # only when the studio has its own names
        self._own_layout = bool(layout)          # the user's saved default, not PROTOCOL's
        self._start_layout = layout or core_layout.default_layout()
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
        self.body.addWidget(field("Root folder", self.root))

        # step 1 only names the layout; the tree is one click away
        from escale.gui.layout_editor import LayoutEditor

        summary = QWidget()
        sl = QHBoxLayout(summary)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        ico = QLabel()
        ico.setPixmap(icons.icon_pixmap("folder", theme.FAINT, 15))
        sl.addWidget(ico)
        self._layout_name = ElidedLabel("", "dim")
        sl.addWidget(self._layout_name, 1)
        self.customise = btn("Customise folders…", sm=True, ghost=True)
        self.customise.setToolTip("See and change the folders the project is created with")
        self.customise.clicked.connect(lambda *_: self.set_folders_shown(not self.folders_shown()))
        sl.addWidget(self.customise)
        self.body.addWidget(summary)

        # step 2, folded: the folder tree and its two buttons
        self._folders = QWidget()
        fl = QVBoxLayout(self._folders)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label("FOLDERS", "insp-kind"))
        head.addStretch(1)
        reset = btn("PROTOCOL layout", "refresh", sm=True, ghost=True)
        reset.setToolTip("Back to THE PROTOCOL's default folders")
        reset.clicked.connect(lambda *_: self.editor.set_layout(core_layout.default_layout()))
        head.addWidget(reset)
        self.save_default = btn("Save as my default", sm=True)
        self.save_default.setToolTip("New projects will start from this layout")
        self.save_default.clicked.connect(self._save_default)
        head.addWidget(self.save_default)
        fl.addLayout(head)
        self.editor = LayoutEditor(self._start_layout, project_name="Project")
        self.editor.changed.connect(self._sync)
        fl.addWidget(self.editor)             # no scroll of its own: the dialog's body scrolls
        self._folders.hide()
        self.body.addWidget(self._folders)
        if studio_names:
            # the studio decided its names once (Settings → Project → Naming
            # convention): a new project starts with them, unless told otherwise
            self.names = PillRow([("studio", "The studio's", None),
                                  ("protocol", "THE PROTOCOL's", None)], "studio")
            self.body.addWidget(field("Names", self.names, "how assets, shots and files "
                                                           "are named"))
        self._problems = label("", "small")
        self._problems.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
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

    def folders_shown(self) -> bool:
        return not self._folders.isHidden()

    def set_folders_shown(self, on: bool) -> None:
        """Unfold (or fold) the folder tree; the dialog takes the room it
        needs, up to the screen."""
        self._folders.setVisible(bool(on))
        self.customise.setText("Hide folders" if on else "Customise folders…")
        self.setFixedWidth(680 if on else 540)
        self._widened = False
        if self.isVisible():
            self.fit()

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
        if problems and not self.folders_shown():
            self.set_folders_shown(True)         # what is wrong must be in view
        current = self.editor.current()
        if current == core_layout.default_layout():
            which = "THE PROTOCOL's folder layout"
        elif self._own_layout and current == self._start_layout:
            which = "Your default folder layout"
        else:
            which = "A folder layout of its own"
        self._layout_name.setText(which)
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
                            "root": self.root.text(), "layout": self.editor.current(),
                            "names": self.names.value() if self.names else "protocol"}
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
                    f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.MUTE};')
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
                 nexts: dict | None = None, formats: dict | None = None,
                 names=None):
        super().__init__(parent, "Publish", f"{entity_name} · publish", wide=True)
        self.result_data = None
        self._hints = hints or {}
        self._nexts = nexts or {}
        self._names = names            # names(product, step) -> what the files become
        n = len(filenames)
        shown = filenames[:self._SHOWN]
        if n > self._SHOWN:
            shown.append(f"+ {n - self._SHOWN} more")
        files = QLabel("\n".join(shown))
        files.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.MUTE};'
            f"background: {theme.BG}; border-radius: {theme.RADIUS}px; padding: 8px 10px;")
        self.body.addWidget(field(f"{n} file{'s' if n != 1 else ''}", files,
                                  "copied, and renamed by the naming convention"))
        self.options = GroupedPillRow(
            self._grouped(products, formats or {}), products[0], mono=True)
        self.hint = label(self._hints.get(products[0], ""), "faint small")
        self.hint.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.MUTE};')
        self.body.addWidget(field("Product", _stack(self.options, self.hint),
                                  "by format · matching formats first"))
        self.step = PillRow([(b, self._STEP_TEXT[b], None) for b in self.STEPS],
                            self.STEPS[0])
        self.step_hint = label("", "faint small")
        self.step_hint.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.MUTE};')
        self.body.addWidget(field("Step", _stack(self.step, self.step_hint)))
        self.options.changed.connect(self._sync_hints)
        self.step.changed.connect(self._sync_hints)
        # the name the file gets, before anything is copied: a publish is
        # renamed by the project's naming convention, whatever it was called
        self.becomes = QLabel("")
        self.becomes.setWordWrap(True)
        self.becomes.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.INK};'
            f"background: {theme.BG}; border-radius: {theme.RADIUS}px; padding: 8px 10px;")
        self._becomes_field = field("Published as", self.becomes)
        self._becomes_field.setVisible(names is not None)
        self.body.addWidget(self._becomes_field)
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
        if self._names is not None:
            try:
                found = list(self._names(product, step))
            except Exception:
                found = []
            shown = found[:self._SHOWN]
            if len(found) > self._SHOWN:
                shown.append(f"+ {len(found) - self._SHOWN} more")
            self.becomes.setText("\n".join(breakable(name) for name in shown))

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
        self.hint.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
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
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.MUTE};'
            f"background: {theme.BG}; border-radius: {theme.RADIUS}px; padding: 8px 10px;")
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
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.MUTE};')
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
