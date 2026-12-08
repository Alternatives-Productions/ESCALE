"""Variables — the pipeline token table + editing inspector (page plugin)."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.core import templates as core_templates
from escale.core.exceptions import EscaleError
from escale.core import user_settings as core_user
from escale.core import variables as core_vars
from escale.gui import icons, theme
from escale.gui.browser import cap
from escale.gui.dialogs import NewVariableDialog, line_edit
from escale.gui.widgets import (
    mark_selected,
    right_panels,
    edge,
    btn,
    ChipRow,
    clear_layout,
    ElidedLabel,
    EmptyState,
    label,
    PathBar,
    swap_widget,
    Tag,
)


class VarRow(QFrame):
    clicked = Signal()

    def __init__(self, var, selected: bool, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)
        self.setStyleSheet(
            f"VarRow {{ background: {theme.SELECT if selected else 'transparent'};"
            f"border-bottom: 1px solid {theme.LINE}; }}"
            + ("" if selected else f"VarRow:hover {{ background: {theme.HOVER}; }}"))
        mark_selected(self, selected)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(12)
        ico = QLabel()
        ico.setPixmap(icons.icon_pixmap(
            "var", theme.INK if selected else theme.FAINT, 15))
        lay.addWidget(ico)
        key = ElidedLabel(f"${var.key}")
        key.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; font-weight: 600;')
        lay.addWidget(key, 13)
        value = ElidedLabel(var.value)
        value.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px;')
        lay.addWidget(value, 16)
        scope_host = QWidget()
        sl = QHBoxLayout(scope_host)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(Tag(var.scope, theme.SCOPE_COLORS.get(var.scope, theme.MUTE)),
                     0, Qt.AlignmentFlag.AlignVCenter)
        sl.addStretch(1)
        scope_host.setFixedWidth(96)
        lay.addWidget(scope_host)
        desc = ElidedLabel(var.desc, "dim")
        lay.addWidget(desc, 16)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        self.clicked.emit()


class VariablesPage(QWidget):
    toast = Signal(str)

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.scope = "all"
        self.query = ""
        self.sel_key = "PROJECT"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        main = QVBoxLayout()
        main.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.searched.connect(self._search)
        self._chips_host = QWidget()
        ch = QHBoxLayout(self._chips_host)
        ch.setContentsMargins(0, 0, 0, 0)
        self.pathbar.add_right(self._chips_host)
        new = btn("New variable", "plus", primary=True)
        new.clicked.connect(self._new_variable)
        self.pathbar.add_right(new)
        main.addWidget(self.pathbar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        main.addWidget(self.scroll, 1)
        main_host = QWidget()
        main_host.setLayout(main)
        lay.addWidget(main_host, 1)

        insp_wrap = QWidget()
        wl = QHBoxLayout(insp_wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        self.insp = QWidget()
        wl.addWidget(right_panels().grip_for(self.insp))    # its left edge: drag to resize
        self.insp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.insp.setObjectName("insp")
        self.insp.setStyleSheet(f"#insp {{ background: {theme.PANEL}; }}")
        self._insp_lay = QVBoxLayout(self.insp)
        self._insp_lay.setContentsMargins(0, 0, 0, 0)
        self._insp_lay.setSpacing(0)
        wl.addWidget(self.insp)
        lay.addWidget(insp_wrap)

    # ------------------------------------------------------------------

    def collect(self) -> dict:
        return core_vars.collect(
            self.win.pvm.project,
            context=core_templates.example_context(self.win.pvm.project),
            user_settings=self.win.user_settings,
        )

    def _search(self, text: str) -> None:
        self.query = text
        self.render_content()

    def render(self) -> None:
        self.pathbar.set_crumbs([{"label": "Variables", "icon": "var"}])
        self.render_content()

    def render_content(self) -> None:
        variables = self.collect()
        clear_layout(self._chips_host.layout())
        counts = {s: sum(1 for v in variables.values() if v.scope == s)
                  for s in core_vars.VARIABLE_SCOPES}
        options = [("all", "All", len(variables))] + [
            (s, cap(s), counts[s]) for s in core_vars.VARIABLE_SCOPES if counts[s]]
        chips = ChipRow(options, self.scope)
        chips.changed.connect(self._filter)
        self._chips_host.layout().addWidget(chips)

        q = self.query.lower()
        shown = [v for v in variables.values()
                 if (self.scope == "all" or v.scope == self.scope)
                 and (not q or q in v.key.lower() or q in v.value.lower())]
        cur = variables.get(self.sel_key) or (shown[0] if shown else None)

        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(14)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(label("Pipeline variables", "lvl-title"))
        head.addWidget(label(
            "Tokens you can use in naming templates and scripts, written as $NAME.",
            "lvl-sub"))
        lay.addLayout(head)

        table = QFrame()
        table.setObjectName("card")
        table.setStyleSheet(
            f"#card {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f"border-radius: {theme.RADIUS_LG}px; }}")
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        headr = QWidget()
        headr.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        headr.setFixedHeight(38)
        headr.setStyleSheet(
            f"background: {theme.PANEL2}; border-bottom: 1px solid {theme.LINE};"
            f"border-top-left-radius: {theme.RADIUS_LG}px; border-top-right-radius: {theme.RADIUS_LG}px;")
        hl = QHBoxLayout(headr)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(12)
        hl.addSpacing(24)
        hl.addWidget(label("VARIABLE", "sec-title"), 13)
        hl.addWidget(label("VALUE", "sec-title"), 16)
        scope_h = label("SCOPE", "sec-title")
        scope_h.setFixedWidth(96)
        hl.addWidget(scope_h)
        hl.addWidget(label("DESCRIPTION", "sec-title"), 16)
        tl.addWidget(headr)
        for var in shown:
            row = VarRow(var, selected=cur is not None and var.key == cur.key)
            row.clicked.connect(lambda k=var.key: self._select(k))
            tl.addWidget(row)
        lay.addWidget(table)
        lay.addStretch(1)
        swap_widget(self.scroll, host)
        self._render_insp(cur, variables)

    def _filter(self, value: str) -> None:
        self.scope = value
        self.render_content()

    def _select(self, key: str) -> None:
        self.sel_key = key
        self.render_content()

    # ------------------------------------------------------------------

    def _render_insp(self, var, variables: dict) -> None:
        clear_layout(self._insp_lay)
        if var is None:
            self._insp_lay.addWidget(EmptyState("var", "Select a variable."))
            return

        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QVBoxLayout()
        head.setContentsMargins(18, 22, 18, 6)
        head.setSpacing(4)
        head.addWidget(label("VARIABLE", "insp-kind"))
        t = label(f"${var.key}", "insp-title-mono")
        head.addWidget(t)
        tags = QHBoxLayout()
        tags.addWidget(Tag(var.scope, theme.SCOPE_COLORS.get(var.scope, theme.MUTE)))
        tags.addStretch(1)
        head.addLayout(tags)
        lay.addLayout(head)

        form = QVBoxLayout()
        form.setContentsMargins(18, 14, 18, 20)
        form.setSpacing(14)
        editable = var.editable and var.scope in ("project", "user")
        self._value_edit = line_edit(mono=True, text=var.value)
        self._value_edit.setEnabled(editable)
        form.addWidget(self._wrap_field("Value", self._value_edit))
        self._desc_edit = line_edit(text=var.desc)
        self._desc_edit.setEnabled(editable)
        form.addWidget(self._wrap_field("Description", self._desc_edit))

        used = core_vars.used_in(
            var.key, core_templates.get_templates(self.win.pvm.project),
            known_keys=variables.keys())
        used_box = QVBoxLayout()
        used_box.setSpacing(8)
        used_box.addWidget(label("Used in", "dim"))
        chips = QHBoxLayout()
        chips.setSpacing(6)
        if used:
            tpls = core_templates.get_templates(self.win.pvm.project)
            for key in used:
                chip = QLabel(tpls[key]["label"].lower())
                chip.setStyleSheet(
                    f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px;'
                    f"color: {theme.MUTE}; background: {theme.PANEL2};"
                    f"border-radius: {theme.RADIUS_SM}px; padding: 3px 8px;")
                chips.addWidget(chip)
        else:
            chips.addWidget(label("no template uses it", "faint small"))
        chips.addStretch(1)
        used_box.addLayout(chips)
        form.addLayout(used_box)

        form.addLayout(self._in_software(var))

        if var.scope == "derived":
            note = label("Derived variables are computed from other variables "
                         "and can't be edited directly.", "dim small")
            note.setWordWrap(True)
            form.addWidget(note)
        elif var.scope == "context":
            note = label("Context variables are filled in at resolve time "
                         "(current department, task, version…).", "dim small")
            note.setWordWrap(True)
            form.addWidget(note)
        lay.addLayout(form)
        lay.addStretch(1)
        self._insp_lay.addWidget(host, 1)

        actions = QWidget()
        actions.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        edge(actions, "top")
        al = QHBoxLayout(actions)
        al.setContentsMargins(16, 12, 16, 12)
        al.setSpacing(8)
        copy = btn("Copy", "copy")
        copy.clicked.connect(lambda: self._copy(var))
        al.addWidget(copy, 10)
        save = btn("Save", "check", primary=True)
        save.setEnabled(editable)
        save.clicked.connect(lambda: self._save(var))
        al.addWidget(save, 13)
        self._insp_lay.addWidget(actions)

    def _in_software(self, var) -> QVBoxLayout:
        """How this variable reaches a software started from ESCALE
        (Houdini…): its name there, or why it is not sent — the rules are
        `core.variables.env_name`."""
        box = QVBoxLayout()
        box.setSpacing(8)
        box.addWidget(label("In your software", "dim"))
        name, how = getattr(core_vars, "env_name", lambda v: ("", "no"))(var)
        if name:
            row = QHBoxLayout()
            row.addWidget(Tag(f"${name}", theme.INK, mono=True))
            row.addStretch(1)
            box.addLayout(row)
        said = {
            "builtin": "set by ESCALE in the software it starts",
            "sent": "sent under its own name",
            "added": "added to the software's own search path — nothing is replaced",
            "reserved": "not sent: the system or the software needs this name for itself",
            "no": "only used inside ESCALE",
        }.get(how, "")
        note = label(said, "faint small")
        note.setWordWrap(True)
        box.addWidget(note)
        return box

    def _wrap_field(self, text: str, widget: QWidget) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        lay.addWidget(label(text, "dim"))
        lay.addWidget(widget)
        return box

    def _copy(self, var) -> None:
        from qtpy.QtWidgets import QApplication
        QApplication.clipboard().setText(f"${var.key}")
        self.toast.emit(f"Copied ${var.key}")

    def _save(self, var) -> None:
        value = self._value_edit.text()
        desc = self._desc_edit.text()
        try:
            self.win.save_variable(var, value, desc)
        except EscaleError as exc:           # a value that cannot be kept: said, not saved
            self.win.toast_error(str(exc))
            return
        self.toast.emit(f"Saved ${var.key}")
        self.render_content()

    def _new_variable(self) -> None:
        dlg = NewVariableDialog(self, set(self.collect()))
        if dlg.exec() and dlg.result_data:
            d = dlg.result_data
            self.win.create_variable(d["key"], d["value"], d["desc"], d["scope"])
            self.sel_key = d["key"]
            self.toast.emit(f"Created ${d['key']}")
            self.render_content()


def create_page(window):
    page = VariablesPage(window)
    page.toast.connect(window.toast)
    return page
