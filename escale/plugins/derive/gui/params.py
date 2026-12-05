"""The parameter panel (the page's right column): the selected node's
name, status, inputs and fields; with no node selected, the graph's
overview and its Write nodes. (What a node *does* is its tooltip on the
canvas — rest the mouse on it.)

Fields commit when you leave them (or press Enter); choices and switches
commit at once. The panel is rebuilt only when the selection or the wiring
changes: after a field edit only the status, the write plan and the live
version readouts update, so the field you moved to is never destroyed
under the caret.

Import publish and Write nodes get pickers (:mod:`.pickers`): *Browse* on
the Product field opens the project's products, the Import's Version field
lists every version, and a Write shows the version it will publish.
"""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import QEvent, QObject, Qt, QTimer, Signal
from qtpy.QtGui import QDoubleValidator, QIntValidator
from qtpy.QtWidgets import (QCheckBox, QCompleter, QFileDialog, QHBoxLayout, QLabel,
                            QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from escale.gui import icons, theme
from escale.gui.dialogs import PillRow, line_edit, mark_state
from escale.gui.widgets import EmptyState, Tag, btn, label, swap_widget

from .. import paths, registry, session
from ..graph import is_valid_name
from .canvas import hue
from .pickers import PathList, PrimPicker, ProductPicker, VersionButton, entity_param
from .stage_editor import StageEditor


class _PrimDrop(QObject):
    """Lets a prim field take a prim dragged from a scene graph: the path
    replaces the text and commits (Qt's own drop would insert at the caret)."""

    def __init__(self, edit, done):
        super().__init__(edit)
        self._edit, self._done = edit, done

    @staticmethod
    def _path(event) -> str:
        mime = event.mimeData()
        text = mime.text().strip() if mime is not None and mime.hasText() else ""
        return text if text.startswith("/") and "\n" not in text else ""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            if self._path(event):
                event.acceptProposedAction()
                return True
            return False
        if kind == QEvent.Type.Drop:
            path = self._path(event)
            if not path:
                return False
            event.acceptProposedAction()
            self._edit.setText(path)
            self._done()
            return True
        return False

STATUS_TEXT = {"ok": ("Cooked", theme.OK), "warning": ("Cooked with warnings", theme.WARN),
               "error": ("Failed", theme.DANGER), "blocked": ("Waiting", theme.MUTE)}
_PRODUCT_PARAMS = {("import_publish", "product"), ("write", "product")}


def _breakable(path: str) -> str:
    """Text that may wrap after each slash or underscore (zero-width
    spaces), so a long file name never widens the column."""
    return path.replace("/", "/\u200b").replace("_", "_\u200b")


def _choice_text(value: str) -> str:
    return value if value else "none"


def _section(title: str) -> QVBoxLayout:
    box = QVBoxLayout()
    box.setContentsMargins(18, 14, 18, 4)
    box.setSpacing(10)
    box.addWidget(label(title.upper(), "sec-title"))
    return box


class _HowTo:
    """Whether the how-to list of the graph overview is unfolded (kept while
    the app runs: the panel is rebuilt on every change)."""

    shown = False


class ChoiceButton(QPushButton):
    """A compact drop-down for a choice with many values."""

    changed = Signal(str)

    def __init__(self, choices, value: str, parent=None):
        super().__init__(parent)
        self._value = value
        self._choices = list(choices)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"QPushButton {{ background: {theme.BG}; border: 1px solid {theme.LINE2};"
            f"border-radius: {theme.RADIUS}px; padding: 6px 12px; text-align: left;"
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; color: {theme.INK}; }}'
            f"QPushButton:hover {{ border-color: {theme.MUTE}; }}")
        self.setText(_choice_text(value) + "   ▾")
        self.clicked.connect(self._open)

    def _open(self) -> None:
        menu = QMenu(self)
        for choice in self._choices:
            act = menu.addAction(_choice_text(choice))
            act.setCheckable(True)
            act.setChecked(choice == self._value)
            act.triggered.connect(lambda _=False, c=choice: self._pick(c))
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _pick(self, choice: str) -> None:
        if choice != self._value:
            self._value = choice
            self.setText(_choice_text(choice) + "   ▾")
            self.changed.emit(choice)


class ParamPanel(QWidget):
    param_changed = Signal(str, str, object)      # node, param, value
    params_changed = Signal(str, object)          # node, {param: value} (one undo step)
    rename_requested = Signal(str, str)
    unlink_requested = Signal(str, str, str)      # src, dst, port
    move_link_requested = Signal(str, str, str, int)
    write_requested = Signal(object)              # [node names] or None = all
    node_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # a fixed content width: long words wrap instead of widening the column
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        lay.addWidget(self.scroll, 1)
        self._status_box: QVBoxLayout | None = None
        self._write_btn = None
        self._ctx = None
        self._live: list = []          # refreshers run after every cook (version readouts)

    # -- building -------------------------------------------------------------

    def show_node(self, graph, name, report, entity, project) -> None:
        """Rebuild the panel for node *name* (None = the graph overview)."""
        self._ctx = (graph, name, report, entity, project)
        self._live = []
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 18)
        lay.setSpacing(0)
        if graph is None:
            lay.addWidget(EmptyState("node", "Open or create a graph to edit it here."), 1)
        elif name is None or name not in graph.nodes:
            self._overview(lay, graph, report, entity, project)
        else:
            self._node(lay, graph, name, report, entity, project)
        lay.addStretch(1)
        host.setFixedWidth(max(240, self.width() - 12))
        swap_widget(self.scroll, host)

    def update_status(self, report) -> None:
        """After a cook: refresh status and write plan only."""
        if self._ctx is None:
            return
        graph, name, _old, entity, project = self._ctx
        self._ctx = (graph, name, report, entity, project)
        if self._status_box is not None:
            try:
                self._fill_status(self._status_box, graph, name, report, project)
            except RuntimeError:          # the box was rebuilt meanwhile
                pass
        for refresh in list(self._live):
            try:
                refresh(report)
            except RuntimeError:          # its widget is gone
                self._live.remove(refresh)

    # -- the graph overview ----------------------------------------------------

    def _overview(self, lay, graph, report, entity, project) -> None:
        head = QVBoxLayout()
        head.setContentsMargins(18, 22, 18, 6)
        head.setSpacing(4)
        head.addWidget(label("DERIVE GRAPH", "insp-kind"))
        title = label(Path(graph.path).stem if graph.path else "unsaved", "insp-title-mono")
        title.setWordWrap(True)
        head.addWidget(title)
        if entity is not None:
            head.addWidget(label(entity.full_name, "dim small"))
        lay.addLayout(head)
        sec = _section("Status")
        self._status_box = QVBoxLayout()
        self._status_box.setSpacing(8)
        sec.addLayout(self._status_box)
        lay.addLayout(sec)
        self._fill_status(self._status_box, graph, None, report, project)

        # the "how to" list is one click away, behind a ? — a panel that
        # always carried nine lines of instructions read as "this is hard"
        head_row = QHBoxLayout()
        head_row.setContentsMargins(18, 10, 18, 0)
        how = btn("Hide the how-to" if _HowTo.shown else "How to use the graph", "help",
                  sm=True, ghost=True)
        how.setToolTip("The mouse and keyboard of the graph, in nine lines")
        head_row.addWidget(how)
        head_row.addStretch(1)
        lay.addLayout(head_row)
        how_box = QWidget()
        sec = QVBoxLayout(how_box)
        sec.setContentsMargins(18, 8, 18, 4)
        sec.setSpacing(10)

        def toggle(*_):
            _HowTo.shown = not _HowTo.shown
            how_box.setVisible(_HowTo.shown)
            how.setText("Hide the how-to" if _HowTo.shown else "How to use the graph")

        how.clicked.connect(toggle)
        how_box.setVisible(_HowTo.shown)
        for line in ("Tab or right-click: search a node (ip = Import publish), Enter adds it",
                     "Drag from an output (right dot) to an input to link",
                     "Drag a linked input away to unlink it",
                     "Rest the mouse on a node: what it does",
                     "Drop USD or Alembic files from the file explorer to import them",
                     "Drag a prim from the scene graph onto a prim field to fill it",
                     "Build branches from nothing (Create prim, Reference) and join them "
                     "with Merge",
                     "Wheel: zoom · middle button or Alt-drag: pan · F: frame",
                     "Delete: remove · Ctrl+Z / Ctrl+Shift+Z: undo / redo"):
            row = label(line, "dim small")
            row.setWordWrap(True)
            sec.addWidget(row)
        lay.addWidget(how_box)
        hint = label("Every change is saved in the graph file at once; nothing is "
                     "written to USD until you press Write.", "faint small")
        hint.setWordWrap(True)
        hint.setContentsMargins(18, 10, 18, 4)
        lay.addWidget(hint)

    # -- one node --------------------------------------------------------------

    def _node(self, lay, graph, name, report, entity, project) -> None:
        node = graph.node(name)
        try:
            ntype = registry.get(node.type)
        except Exception:
            ntype = None
        color = hue(ntype.category if ntype else "")

        head = QVBoxLayout()
        head.setContentsMargins(18, 20, 18, 6)
        head.setSpacing(8)
        tags = QHBoxLayout()
        tags.setSpacing(6)
        tags.addWidget(Tag((ntype.category if ntype else "Unknown").upper(), color))
        tags.addWidget(label(ntype.label if ntype else node.type, "dim small"))
        tags.addStretch(1)
        head.addLayout(tags)
        self._name = line_edit(mono=True, text=name)
        self._name.setStyleSheet("font-weight: 600;")
        self._name.editingFinished.connect(lambda: self._rename(name))
        head.addWidget(self._name)
        lay.addLayout(head)

        if ntype is None:
            note = label(f"This graph uses a node type this ESCALE does not know "
                         f"('{node.type}'): made by a newer DERIVE, or a studio node "
                         f"that is not installed. It is kept in the file as it is.", "dim")
            note.setWordWrap(True)
            note.setContentsMargins(18, 8, 18, 8)
            lay.addWidget(note)
            return

        sec = _section("Status")
        self._status_box = QVBoxLayout()
        self._status_box.setSpacing(8)
        sec.addLayout(self._status_box)
        lay.addLayout(sec)
        self._fill_status(self._status_box, graph, name, report, project)

        if ntype.inputs:
            sec = _section("Inputs")
            links = graph.inputs_of(name)
            for port in ntype.inputs:
                sec.addWidget(self._port_block(name, port, links.get(port.name, [])))
            lay.addLayout(sec)

        if ntype.params:
            sec = _section("Parameters")
            for param in ntype.params:
                sec.addWidget(self._field(graph, name, node, param, entity, project))
            lay.addLayout(sec)

    def _port_block(self, name, port, sources) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        lab = label(port.label or port.name)
        lab.setStyleSheet(f"color: {theme.MUTE}; font-weight: 600;")
        top.addWidget(lab)
        if port.multi:
            top.addWidget(label("several · first wins", "faint small"))
        top.addStretch(1)
        lay.addLayout(top)
        if port.doc:
            d = label(port.doc, "faint small")
            d.setWordWrap(True)
            lay.addWidget(d)
        if not sources:
            text, cls = (("required: not connected", "small")
                         if port.required else ("not connected", "faint small"))
            empty = label(text, cls)
            if port.required:
                empty.setStyleSheet(f"color: {theme.DANGER};")
            lay.addWidget(empty)
        for i, src in enumerate(sources):
            lay.addWidget(self._link_row(name, port, src, i, len(sources)))
        return box

    def _link_row(self, name, port, src, index, count) -> QWidget:
        row = QWidget()
        row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row.setObjectName("dvLink")
        row.setStyleSheet(f"#dvLink {{ background: {theme.PANEL2}; border-radius: {theme.RADIUS_SM}px; }}")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(8, 3, 4, 3)
        rl.setSpacing(4)
        if count > 1:
            rl.addWidget(label(str(index + 1), "faint small"))
        go = QPushButton(src)
        go.setCursor(Qt.CursorShape.PointingHandCursor)
        go.setStyleSheet(
            f'QPushButton {{ background: transparent; border: none; color: {theme.INK};'
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px; text-align: left; padding: 3px 2px; }}'
            f"QPushButton:hover {{ color: {theme.DANGER}; }}")
        go.clicked.connect(lambda _=False, s=src: self.node_clicked.emit(s))
        rl.addWidget(go, 1)

        def small(icon_name, tip, fn, enabled=True):
            b = QPushButton()
            b.setIcon(icons.icon(icon_name, theme.MUTE, 13))
            b.setFixedSize(24, 24)
            b.setToolTip(tip)
            b.setEnabled(enabled)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background: transparent; border: none;"
                            f"border-radius: {theme.RADIUS_SM}px; }} QPushButton:hover {{ background: {theme.HOVER}; }}"
                            f"QPushButton:disabled {{ background: transparent; }}")
            b.clicked.connect(fn)
            rl.addWidget(b)

        if count > 1:
            small("up", "Stronger (up)",
                  lambda: self.move_link_requested.emit(src, name, port.name, -1), index > 0)
            small("down", "Weaker (down)",
                  lambda: self.move_link_requested.emit(src, name, port.name, 1),
                  index < count - 1)
        small("x", "Unlink", lambda: self.unlink_requested.emit(src, name, port.name))
        return row

    # -- fields ------------------------------------------------------------------

    def _field(self, graph, name, node, param, entity, project) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 2)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        lab = label(param.label or param.name)
        lab.setStyleSheet(f"color: {theme.MUTE}; font-weight: 600;")
        top.addWidget(lab)
        if param.required:
            top.addWidget(label("required", "faint small"))
        top.addStretch(1)
        lay.addLayout(top)
        value = node.params.get(param.name, param.default)

        def commit(v, _n=name, _p=param.name):
            self.param_changed.emit(_n, _p, v)

        if node.type == "import_publish" and param.name == "version":
            w = VersionButton(str(value or "publish"),
                              lambda _n=name: self._versions_of(_n))
            w.changed.connect(commit)
            self._live_version(w, name)
            lay.addWidget(w)
        elif param.kind == "choice":
            choices = list(param.choices)
            short = len(choices) <= 4 and sum(len(_choice_text(c)) for c in choices) <= 30
            if short:
                w = PillRow([(c, _choice_text(c), None) for c in choices], str(value), mono=True)
            else:
                w = ChoiceButton(choices, str(value))
            w.changed.connect(commit)
            lay.addWidget(w)
        elif param.kind == "edits":
            w = StageEditor(value if isinstance(value, list) else [])
            w.changed.connect(commit)
            self._live_stage(w, name)
            lay.addWidget(w)
        elif param.kind == "paths":
            w = PathList(value if isinstance(value, list) else [],
                         lambda: self._browse_files(project))
            w.changed.connect(commit)
            lay.addWidget(w)
        elif param.kind == "bool":
            w = QCheckBox("On")
            w.setChecked(bool(value) if not isinstance(value, str)
                         else value.lower() in ("1", "true", "yes", "on"))
            w.toggled.connect(commit)
            lay.addWidget(w)
        else:
            edit = line_edit(mono=param.kind != "string" or param.name == "product",
                             text="" if value is None else str(value))
            if param.kind == "int":
                edit.setValidator(QIntValidator())
            elif param.kind == "float":
                v = QDoubleValidator()
                v.setNotation(QDoubleValidator.Notation.StandardNotation)
                edit.setValidator(v)
            if param.name == "entity":
                edit.setPlaceholderText("this graph's own")
            elif param.name == "source_prim":
                edit.setPlaceholderText("its default prim")
            if param.required and not str(value or "").strip():
                mark_state(edit, "invalid")
            is_product = (node.type, param.name) in _PRODUCT_PARAMS
            if is_product and node.type == "write":
                target = session.node_entity(project, entity, node.params.get("entity", ""))
                if target is not None:
                    edit.setPlaceholderText(session.default_write_product(target))
            if is_product and entity is not None:
                words = session.product_suggestions(entity, for_write=node.type == "write")
                comp = QCompleter(words, edit)
                comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                comp.setFilterMode(Qt.MatchFlag.MatchContains)
                edit.setCompleter(comp)
            start = edit.text()

            def done(e=edit, p=param, _start=[start]):
                text = e.text().strip()
                if text == _start[0]:
                    return
                _start[0] = text
                if p.required:
                    mark_state(e, "invalid" if not text else "")
                if p.kind == "int":
                    commit(int(text) if text else p.default)
                elif p.kind == "float":
                    try:
                        commit(float(text.replace(",", ".")) if text else p.default)
                    except ValueError:
                        commit(p.default)
                else:
                    commit(text)

            edit.editingFinished.connect(done)
            if is_product:
                row = QHBoxLayout()
                row.setSpacing(6)
                row.addWidget(edit, 1)
                browse = btn("Browse", sm=True)
                browse.setToolTip("Pick an asset or shot and one of its products")
                browse.clicked.connect(lambda _=False, n=name: self._pick_product(n))
                browse.setEnabled(project is not None)
                row.addWidget(browse)
                lay.addLayout(row)
            elif param.kind == "prim":
                edit.installEventFilter(_PrimDrop(edit, done))
                edit.setToolTip("A prim path: Pick, or drag a prim here from the scene graph")
                row = QHBoxLayout()
                row.setSpacing(6)
                row.addWidget(edit, 1)
                pick = btn("Pick", sm=True)
                pick.setToolTip("Choose among the prims of its input")
                pick.clicked.connect(
                    lambda _=False, e=edit, p=param, d=done, b=pick, n=name:
                    self._pick_prim(n, p, e, d, b))
                row.addWidget(pick)
                lay.addLayout(row)
            elif param.kind == "path":
                row = QHBoxLayout()
                row.setSpacing(6)
                row.addWidget(edit, 1)
                browse = btn("Browse", sm=True)
                browse.clicked.connect(
                    lambda _=False, e=edit, p=param, d=done: self._browse(e, p, node, project, d))
                row.addWidget(browse)
                lay.addLayout(row)
            else:
                lay.addWidget(edit)
        if node.type == "write" and param.name == "product":
            lay.addWidget(self._write_version(name))
        if param.doc:
            d = label(param.doc, "faint small")
            d.setWordWrap(True)
            lay.addWidget(d)
        return box

    # -- the pickers ----------------------------------------------------------------

    def _node_params(self, name: str) -> dict:
        graph = self._ctx[0] if self._ctx else None
        if graph is None or name not in graph.nodes:
            return {}
        return dict(graph.node(name).params)

    def _versions_of(self, name: str) -> list:
        """Every publish the Import node *name* could use, newest first."""
        _g, _n, _r, entity, project = self._ctx
        p = self._node_params(name)
        target = session.node_entity(project, entity, p.get("entity", ""))
        return session.import_versions(target, p.get("product", ""))

    def _live_stage(self, editor: StageEditor, name: str) -> None:
        def refresh(report, e=editor, n=name):
            graph = self._ctx[0]
            e.set_rows(*session.node_prims(report, graph, n))
        refresh(self._ctx[2])
        self._live.append(refresh)

    def _live_version(self, button: VersionButton, name: str) -> None:
        def refresh(report, b=button, n=name):
            b.set_resolved(session.imported_version(report, n))
        refresh(self._ctx[2])
        self._live.append(refresh)

    def _write_version(self, name: str) -> QWidget:
        """The Write node's version readout, kept current after each cook."""
        line = label("", "small")
        line.setWordWrap(True)
        line.setTextFormat(Qt.TextFormat.RichText)

        def refresh(report, w=line, n=name):
            w.setText(self._write_version_text(report, n))
        refresh(self._ctx[2])
        self._live.append(refresh)
        return line

    def _write_version_text(self, report, name: str) -> str:
        plan = report.plans.get(name) if report is not None else None
        if plan is None:
            why = (report.errors.get(name) if report is not None else "") or "not cooked yet"
            return f'<span style="color:{theme.MUTE};">Version: {why}</span>'
        if plan.mode != "publish" or plan.version is None:
            return (f'<span style="color:{theme.MUTE};">File mode: writes '
                    f'{plan.target.name} (no version)</span>')
        infos = session.import_versions(plan.entity, plan.product)
        tagged = next((i for i in infos if i.published), None)
        text = (f'<span style="color:{theme.MUTE};">Publishes</span> '
                f'<b style="font-family:\'{theme.MONO}\';">{plan.version.text}</b>')
        if infos:
            text += (f'<span style="color:{theme.MUTE};"> · after {infos[0].version.text}'
                     + (f" · PUBLISH tag on {tagged.version.text}" if tagged else "")
                     + "</span>")
        else:
            text += f'<span style="color:{theme.MUTE};"> · the first version</span>'
        return text

    def _pick_product(self, name: str) -> None:
        graph, _n, _r, entity, project = self._ctx
        if graph is None or name not in graph.nodes or project is None:
            return
        node = graph.node(name)
        p = dict(node.params)
        for_write = node.type == "write"
        current = session.node_entity(project, entity, p.get("entity", ""))
        dlg = ProductPicker(self.window(), project, entity, current, p.get("product", ""),
                            for_write)
        if not dlg.exec() or dlg.entity is None:
            return
        values = {"product": dlg.product,
                  "entity": entity_param(dlg.entity, entity, project)}
        if not for_write:
            pinned = str(p.get("version") or "publish") not in ("publish", "latest")
            moved = values["product"] != p.get("product", "") or \
                values["entity"] != p.get("entity", "")
            if pinned and moved:
                values["version"] = "publish"     # a pinned version belongs to the old product
        if all(p.get(k, "") == v for k, v in values.items()):
            return
        QTimer.singleShot(0, lambda: self.params_changed.emit(name, values))

    def _pick_prim(self, name, param, edit, done, button) -> None:
        graph, _n, report, _e, _p = self._ctx
        rows, why = session.prim_choices(report, graph, name, param.port or "stage")

        def picked(path, e=edit, d=done):
            try:
                e.setText(path)
            except RuntimeError:          # the panel was rebuilt meanwhile
                return
            d()

        self._prim_popup = PrimPicker(self, rows, picked, why)
        self._prim_popup.popup_at(button)

    def _browse_files(self, project) -> list:
        root = str(project.root) if project is not None else str(Path.home())
        found, _ = QFileDialog.getOpenFileNames(
            self.window(), "USD files to sublayer", root, "USD or Alembic (*.usd *.usda *.usdc *.usdz *.abc)")
        return [paths.contract(f, root) if project is not None else f for f in found]

    def _browse(self, edit, param, node, project, done) -> None:
        root = str(project.root) if project is not None else str(Path.home())
        current = edit.text().strip()
        start = str(paths.expand(current, root)) if current else root
        win = self.window()                 # dialogs centre on the window, not the panel
        if param.name == "entity":
            path = QFileDialog.getExistingDirectory(win, "Asset or shot folder", start)
        elif node.type == "write":
            path, _ = QFileDialog.getSaveFileName(win, "Write to", start,
                                                  "USD (*.usd *.usda *.usdc)")
        else:
            path, _ = QFileDialog.getOpenFileName(win, "File to import", start,
                                                  "USD or Alembic (*.usd *.usda *.usdc *.usdz *.abc)")
        if path:
            edit.setText(paths.contract(path, root) if project is not None else path)
            done()

    def _rename(self, old: str) -> None:
        new = self._name.text().strip()
        if new == old:
            return
        if not is_valid_name(new):
            mark_state(self._name, "invalid")
            return
        mark_state(self._name, "")
        QTimer.singleShot(0, lambda: self.rename_requested.emit(old, new))

    # -- status + write plans ---------------------------------------------------

    def _fill_status(self, box: QVBoxLayout, graph, name, report, project) -> None:
        from escale.gui.widgets import clear_layout
        clear_layout(box)
        if report is None:
            box.addWidget(label("Not cooked yet.", "dim"))
            return
        if name is None:
            line = QLabel(report.headline())
            line.setWordWrap(True)
            color = theme.DANGER if report.errors else (theme.WARN if any(
                m.level == "warning" for m in report.messages) else theme.OK)
            line.setStyleSheet(f"color: {color}; font-weight: 600;")
            box.addWidget(line)
            writes = [n for n, nd in graph.nodes.items() if nd.type == "write"]
            if not writes:
                box.addWidget(label("No Write node yet: add one (Output > Write) to save "
                                    "a package.", "dim small"))
                return
            for w in writes:
                box.addWidget(self._plan_line(w, report, project, link=True))
            ok = [w for w in writes if report.status(w) in ("ok", "warning")]
            b = btn(f"Write {len(ok)} node{'s' if len(ok) != 1 else ''}" if ok else "Write",
                    "save", accent=True)
            b.setEnabled(bool(ok))
            b.clicked.connect(lambda: self.write_requested.emit(None))
            box.addWidget(b)
            return
        status = report.status(name)
        text, color = STATUS_TEXT[status]
        head = QLabel(text)
        head.setStyleSheet(f"color: {color}; font-weight: 700;")
        box.addWidget(head)
        if status == "error":
            msg = label(_breakable(report.errors.get(name, "")), "small")
            msg.setWordWrap(True)
            msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            box.addWidget(msg)
        elif status == "blocked":
            up = report.blocked.get(name, "")
            msg = label(f"An input upstream failed ({up}). Fix it and this node cooks again.",
                        "dim small")
            msg.setWordWrap(True)
            box.addWidget(msg)
        is_write = graph.node(name).type == "write"
        for m in report.messages:
            if m.node != name or (is_write and m.level == "info"):
                continue
            row = label(_breakable(("! " if m.level == "warning" else "") + m.text),
                        "small" if m.level == "warning" else "dim small")
            if m.level == "warning":
                row.setStyleSheet(f"color: {theme.WARN};")
            row.setWordWrap(True)
            box.addWidget(row)
        if graph.node(name).type == "write" and status in ("ok", "warning"):
            box.addWidget(self._plan_line(name, report, project))
            b = btn("Write this node", "save", accent=True)
            b.clicked.connect(lambda: self.write_requested.emit([name]))
            box.addWidget(b)

    def _plan_line(self, name, report, project, link: bool = False) -> QWidget:
        plan = report.plans.get(name)
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(2)
        status = report.status(name)
        if link:
            go = QPushButton(name)
            go.setCursor(Qt.CursorShape.PointingHandCursor)
            go.setStyleSheet(
                f'QPushButton {{ background: transparent; border: none; color: {theme.INK};'
                f'font-family: "{theme.MONO}"; font-weight: 600; text-align: left; padding: 0; }}'
                f"QPushButton:hover {{ color: {theme.DANGER}; }}")
            go.clicked.connect(lambda _=False, n=name: self.node_clicked.emit(n))
            lay.addWidget(go)
        if plan is None:
            why = report.errors.get(name) or (
                f"waiting on {report.blocked.get(name)}" if status == "blocked" else "not planned")
            w = label(why, "small")
            w.setStyleSheet(f"color: {theme.DANGER};")
            w.setWordWrap(True)
            lay.addWidget(w)
            return box
        if plan.mode == "publish":
            what = f"Publishes {plan.product} {plan.version.text}"
            if plan.entity is not None:
                what += f" of {plan.entity.full_name}"
        else:
            what = "Writes " + plan.target.name + (" (replaces it)" if plan.target.exists() else "")
        w = label(what, "small")
        w.setWordWrap(True)
        lay.addWidget(w)
        where = paths.contract(plan.target, project.root) if project is not None else str(plan.target)
        p = label(_breakable(where), "faint small")
        p.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px;')
        p.setWordWrap(True)
        p.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(p)
        return box
