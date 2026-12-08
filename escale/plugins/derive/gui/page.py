"""The DERIVE page: the node canvas, the parameter panel, and the scene
graph / layer stack / messages pane under the canvas.

The page follows the asset or shot selected in the sidebar and opens its
graph (``<entity>/derive/*.derive``). Every edit goes the same way:

    change the graph -> record undo -> save the file -> cook -> redraw

so the file on disk is always what you see, and what the scene graph shows
is exactly what Write will save. Nothing is written to USD until Write.

USD or Alembic files dropped from the file explorer onto the canvas become
Import nodes (:func:`..session.drop_specs`): a publish's file an Import
publish pinned to its version, any other file an Import file. Dropped on a
Sublayer node, they join its Files instead.

When the node shown in the bottom pane failed, the pane shows the scene of
its input instead of nothing, so its prims can still be picked.
"""

from __future__ import annotations

import logging
from pathlib import Path

from qtpy.QtCore import Qt, QTimer, QUrl
from qtpy.QtGui import QDesktopServices, QKeySequence, QShortcut
from qtpy.QtWidgets import QHBoxLayout, QMenu, QSplitter, QStackedWidget, QVBoxLayout, QWidget

from escale.gui import theme
from escale.gui.dialogs import Modal, field, line_edit
from escale.gui.plugin_page import PluginPage
from escale.gui.widgets import IconButton, btn, clear_layout, label

from .. import registry, session
from ..errors import DeriveError
from ..graph import Graph
from ..scene import prim_rows
from ..write import execute
from .canvas import NodeView
from .node_search import NodeSearch
from .panels import BottomPane, notice
from .params import ParamPanel

log = logging.getLogger(__name__)


class WriteDialog(Modal):
    """Confirm a write: what each Write node will publish or save."""

    def __init__(self, parent, results, plans, project):
        n = len(results)
        super().__init__(parent, f"Write {n} node{'s' if n != 1 else ''}", "DERIVE", wide=True)
        from .. import paths
        for res in results:
            plan = plans[res.node]
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(3)
            if plan.mode == "publish":
                head = f"{res.node}  ·  publishes {plan.product} {plan.version.text}"
            else:
                head = f"{res.node}  ·  writes a file"
            t = label(head)
            t.setStyleSheet("font-weight: 700;")
            bl.addWidget(t)
            for f in res.files:
                where = paths.contract(f, project.root) if project is not None else str(f)
                row = label(where, "faint small")
                row.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px;')
                row.setWordWrap(True)
                bl.addWidget(row)
            self.body.addWidget(box)
        comments = {plans[r.node].comment for r in results if plans[r.node].mode == "publish"}
        self.comment = None
        if any(plans[r.node].mode == "publish" for r in results):
            self.comment = line_edit("what changed", text=next(iter(comments)) if len(comments) == 1 else "")
            self.body.addWidget(field("Comment", self.comment, "shown on the Publishes page"))
        note = label("Every path in these files is written relative to them, so the "
                     "package opens from any machine.", "faint small")
        note.setWordWrap(True)
        self.body.addWidget(note)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        go = btn("Write", accent=True)
        go.clicked.connect(self.accept)
        self.foot.addWidget(go)


class DerivePage(PluginPage):
    follows_entity = True          # stay on this page when the sidebar selection changes

    def __init__(self, window, parent=None):
        self.graph: Graph | None = None
        self.history: session.History | None = None
        self.report: session.CookReport | None = None
        self.selected: str | None = None
        self.entity_id: str | None = None
        self._remember: dict[str, Path] = {}
        self._mtime = None
        self._extra: list = []
        self._frame_pending = False
        super().__init__(window, "DERIVE", "node", inspector=True, parent=parent)

    # -- building ------------------------------------------------------------

    def build(self) -> None:
        pb = self.pathbar
        self.graph_btn = btn("No graph", "node", sm=True)
        self.graph_btn.clicked.connect(self._graph_menu)
        pb.add_right(self.graph_btn)
        self.add_btn = btn("Add node", "plus", sm=True)
        self.add_btn.clicked.connect(self._add_menu)
        pb.add_right(self.add_btn)
        self.undo_btn = IconButton("undo", 15)
        self.undo_btn.setToolTip("Undo (Ctrl+Z)")
        self.undo_btn.clicked.connect(self.undo)
        pb.add_right(self.undo_btn)
        self.redo_btn = IconButton("redo", 15)
        self.redo_btn.setToolTip("Redo (Ctrl+Shift+Z)")
        self.redo_btn.clicked.connect(self.redo)
        pb.add_right(self.redo_btn)
        self.frame_btn = IconButton("frame", 15)
        self.frame_btn.setToolTip("Frame the graph (F)")
        self.frame_btn.clicked.connect(lambda: self.view.frame())
        pb.add_right(self.frame_btn)
        self.write_btn = btn("Write", "save", primary=True)
        self.write_btn.clicked.connect(lambda: self.write_nodes(None))
        pb.add_right(self.write_btn)

        self.stack = QStackedWidget()
        self.empty_host = QWidget()
        QVBoxLayout(self.empty_host).setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self.empty_host)

        self.split = QSplitter(Qt.Orientation.Vertical)
        self.split.setHandleWidth(1)
        self.split.setStyleSheet(f"QSplitter::handle {{ background: {theme.LINE}; }}")
        self.view = NodeView()
        self.split.addWidget(self.view)
        self.bottom = BottomPane()
        self.split.addWidget(self.bottom)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.split.setSizes([560, 300])
        self.split.setCollapsible(0, False)
        self.stack.addWidget(self.split)
        self.body.addWidget(self.stack, 1)

        self.side.setContentsMargins(0, 0, 0, 0)
        self.panel = ParamPanel()
        self.side.addWidget(self.panel, 1)

        v = self.view
        v.selection.connect(self._selected)
        v.link_requested.connect(self.link)
        v.relink_requested.connect(self.relink)
        v.unlink_requested.connect(self.unlink)
        v.move_requested.connect(self.move_nodes)
        v.add_requested.connect(self.add_node)
        v.delete_requested.connect(self.delete)
        v.context_requested.connect(self._node_context)
        v.files_dropped.connect(self.drop_files)
        p = self.panel
        p.param_changed.connect(self.set_param)
        p.params_changed.connect(self.set_params)
        p.rename_requested.connect(self.rename)
        p.unlink_requested.connect(lambda s, d, port: self.unlink([(s, d, port)]))
        p.move_link_requested.connect(self.move_link)
        p.write_requested.connect(self.write_nodes)
        p.node_clicked.connect(self.select)
        self.bottom.node_clicked.connect(self.select)
        self.bottom.copied.connect(lambda path: self.win.toast(f"Copied {path}"))

        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut
        for keys, fn in ((QKeySequence.StandardKey.Undo, self.undo),
                         (QKeySequence.StandardKey.Redo, self.redo),
                         (QKeySequence("Ctrl+Shift+Z"), self.redo)):
            sc = QShortcut(QKeySequence(keys), self)
            sc.setContext(ctx)
            sc.activated.connect(fn)

    # -- shell ---------------------------------------------------------------

    def crumbs(self) -> list[dict]:
        ent = self.win.entity
        if ent is None:
            return [{"label": "No asset or shot selected", "quiet": True}]
        return [{"label": ent.full_name if ent.kind == "shot" else ent.name,
                 "icon": "cube" if ent.kind == "asset" else "clap"}]

    def refresh(self) -> None:
        ent = self.win.entity
        if ent is None:
            self._show_empty(None)
            return
        if ent.id != self.entity_id:
            self._load_entity(ent)
        elif self.graph is not None and self._changed_on_disk():
            self._open(self.graph.path)
        if self.graph is None:
            self._show_empty(ent)
            return
        self._cook()
        self._sync()
        self.pathbar.set_crumbs(self.crumbs())

    def _changed_on_disk(self) -> bool:
        try:
            return Path(self.graph.path).stat().st_mtime != self._mtime
        except OSError:
            return False

    # -- graphs ----------------------------------------------------------------

    def _load_entity(self, ent) -> None:
        self.entity_id = ent.id
        graphs = session.list_graphs(ent.entity)
        path = self._remember.get(ent.id)
        if path not in graphs:
            path = graphs[0] if graphs else None
        if path is None:
            self.graph = self.history = self.report = None
            self.selected = None
            return
        self._open(path)

    def _open(self, path) -> None:
        try:
            graph = Graph.load(path)
        except DeriveError as exc:
            self.win.toast(str(exc), kind="error")
            self.graph = self.history = self.report = None
            return
        self.graph = graph
        self.history = session.History(graph)
        if self.selected not in graph.nodes:
            self.selected = None
        self._mtime = self._stat(path)
        if self.win.entity is not None:
            self._remember[self.win.entity.id] = Path(path)
        self._frame_pending = True
        log.debug("derive: opened %s", path)

    @staticmethod
    def _stat(path):
        try:
            return Path(path).stat().st_mtime
        except OSError:
            return None

    def new_graph(self, template: str) -> None:
        ent = self.win.entity
        if ent is None:
            return
        try:
            graph = session.new_graph(self.win.pvm.project, ent.entity, template)
        except (DeriveError, OSError) as exc:
            self.win.toast(f"Could not create the graph: {exc}")
            return
        self.selected = None
        self._open(graph.path)
        self.win.toast(f"Created {Path(graph.path).name}")
        self.render()

    def _graph_menu(self) -> None:
        ent = self.win.entity
        if ent is None:
            return
        menu = QMenu(self)
        for path in session.list_graphs(ent.entity):
            act = menu.addAction(path.stem)
            act.setCheckable(True)
            act.setChecked(self.graph is not None and Path(self.graph.path) == path)
            act.triggered.connect(lambda _=False, p=path: self._switch(p))
        if not menu.isEmpty():
            menu.addSeparator()
        sub = menu.addMenu("New graph")
        for tid in session.templates_for(ent.entity):
            label_text, doc, _kinds, _fn = session.TEMPLATES[tid]
            act = sub.addAction(label_text)
            act.setToolTip(doc)
            act.triggered.connect(lambda _=False, t=tid: self.new_graph(t))
        sub.setToolTipsVisible(True)
        folder = session.graph_dir(ent.entity)
        act = menu.addAction("Show graph folder")
        act.setEnabled(folder.is_dir())
        act.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))))
        menu.exec(self.graph_btn.mapToGlobal(self.graph_btn.rect().bottomLeft()))

    def _switch(self, path) -> None:
        self.selected = None
        self._open(path)
        self.render()

    def _show_empty(self, ent) -> None:
        lay = self.empty_host.layout()
        clear_layout(lay)
        self.graph_btn.setText("No graph")
        for b in (self.add_btn, self.write_btn, self.undo_btn, self.redo_btn, self.frame_btn):
            b.setEnabled(False)
        self.graph_btn.setEnabled(ent is not None)
        if ent is None:
            box = notice("node", "Select an asset or a shot in the sidebar: DERIVE "
                                 "builds its USD package.", title="DERIVE")
            box.extra.addStretch(1)
            lay.addWidget(box, 1)
        else:
            box = notice(
                "node", f"{ent.full_name} has no DERIVE graph yet. Start from a "
                        f"template: the nodes come pre-wired, you only check the fields.",
                title="No graph yet")
            bl = box.extra
            bl.addSpacing(6)
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addStretch(1)
            for i, tid in enumerate(session.templates_for(ent.entity)):
                text = session.TEMPLATES[tid][0]
                b = btn(text if tid == "empty" else f"New {text.lower()}",
                        "node" if tid != "empty" else "plus", accent=i == 0, ghost=i != 0)
                b.setToolTip(session.TEMPLATES[tid][1])
                b.clicked.connect(lambda _=False, t=tid: self.new_graph(t))
                row.addWidget(b)
            row.addStretch(1)
            bl.addLayout(row)
            bl.addStretch(1)
            lay.addWidget(box, 1)
        self.stack.setCurrentIndex(0)
        self.panel.show_node(None, None, None, None, None)
        self.pathbar.set_crumbs(self.crumbs())

    # -- cooking + drawing ------------------------------------------------------

    def _cook(self) -> None:
        self._extra = []
        try:
            self.report = session.cook_graph(self.graph, project=self.win.pvm.project)
        except Exception as exc:          # a bug must not take the page down
            log.exception("derive: cook crashed")
            self.report = session.CookReport(None, {"": f"{type(exc).__name__}: {exc}"})

    def shown_node(self) -> str | None:
        """The node the bottom pane shows: the selection, else the first
        Write node, else the last node nothing reads from."""
        if self.graph is None:
            return None
        if self.selected in self.graph.nodes:
            return self.selected
        writes = [n for n in self.graph.order() if self.graph.nodes[n].type == "write"]
        if writes:
            return writes[0]
        leaves = self.graph.leaves()
        return leaves[-1] if leaves else None

    def _sync(self, panel: bool = True) -> None:
        if self.graph is None:
            return
        self.stack.setCurrentIndex(1)
        self.graph_btn.setText(Path(self.graph.path).stem if self.graph.path else "unsaved")
        for b in (self.graph_btn, self.add_btn, self.frame_btn):
            b.setEnabled(True)
        self.undo_btn.setEnabled(self.history.can_undo())
        self.redo_btn.setEnabled(self.history.can_redo())
        writes = [n for n, nd in self.graph.nodes.items() if nd.type == "write"]
        ok = [n for n in writes if self.report and self.report.status(n) in ("ok", "warning")]
        self.write_btn.setEnabled(bool(ok))
        self.write_btn.setToolTip("Write every Write node" if ok else
                                  "No Write node is ready (add one, or fix its errors)")
        summaries, notes = {}, {}
        for name in self.graph.nodes:
            try:
                summaries[name] = session.summary(self.graph, name, self.report)
            except Exception:
                summaries[name] = ""
            if self.report is not None:
                if name in self.report.errors:
                    notes[name] = self.report.errors[name]
                elif self.report.warnings(name):
                    notes[name] = "\n".join(m.text for m in self.report.warnings(name))
        self.view.node_scene.sync(self.graph, self.report, summaries, notes,
                                  [self.selected] if self.selected else [])
        if self._frame_pending:
            self._frame_pending = False
            QTimer.singleShot(0, self.view.frame)
        self._fill_bottom()
        project = self.win.pvm.project
        entity = self.win.entity.entity if self.win.entity is not None else None
        if panel:
            self.panel.show_node(self.graph, self.selected, self.report, entity, project)
        else:
            self.panel.update_status(self.report)

    def _fill_bottom(self) -> None:
        name = self.shown_node()
        report = self.report
        rows, opaque, stack, stage, via = None, False, [], None, ""
        at = name
        if name is not None and report is not None and report.value(name) is None:
            # it failed: show what comes into it, so its prims can still be picked
            src, _value = session.input_value(report, self.graph, name)
            if src is not None:
                at, via = src, src
        if at is not None and report is not None and report.value(at) is not None:
            value = report.value(at)
            opaque = value.opaque
            if not opaque:
                try:
                    stage = report.cooker.stage(at)
                    rows = prim_rows(stage)
                except Exception as exc:
                    log.warning("derive: scene graph at %s failed: %s", at, exc)
                    rows, stage = None, None
            try:
                stack = session.layer_stack(report, at)
            except Exception as exc:
                log.warning("derive: layer stack at %s failed: %s", at, exc)
        messages = []
        if report is not None:
            messages += [("error", n, t) for n, t in report.errors.items()]
            messages += [(m.level, m.node, m.text) for m in report.messages]
        messages += self._extra
        self.bottom.show_node(name, report, rows, opaque, stack, messages,
                              stage=stage, via=via)

    # -- selection ----------------------------------------------------------------

    def _selected(self, name) -> None:
        if name == self.selected:
            return
        self.selected = name
        self._fill_bottom()
        project = self.win.pvm.project
        entity = self.win.entity.entity if self.win.entity is not None else None
        self.panel.show_node(self.graph, name, self.report, entity, project)

    def select(self, name: str) -> None:
        if self.graph is None or name not in self.graph.nodes:
            return
        scene = self.view.node_scene
        scene.clearSelection()
        item = scene.nodes.get(name)
        if item is not None:
            item.setSelected(True)
            self.view.ensureVisible(item, 60, 60)
        self._selected(name)

    # -- editing ------------------------------------------------------------------

    def _edit(self, change, panel: bool = True, cook: bool = True) -> bool:
        """Apply *change(graph)*, then record, save, cook and redraw."""
        if self.graph is None:
            return False
        try:
            change(self.graph)
        except DeriveError as exc:
            self.win.toast(exc.text, kind="error")
            return False
        if not self.history.record(self.graph):
            return False
        self._save()
        if cook:
            self._cook()
        QTimer.singleShot(0, lambda: self._sync(panel))
        return True

    def _save(self) -> None:
        try:
            self.graph.save()
            self._mtime = self._stat(self.graph.path)
        except OSError as exc:
            self.win.toast(f"Could not save the graph: {exc}")

    def link(self, src: str, dst: str, port: str) -> None:
        def change(g):
            spec = registry.get(g.node(dst).type).port(port)
            if spec is not None and not spec.multi:
                for old in [ln for ln in g.links if ln.dst == dst and ln.port == port]:
                    g.disconnect(old.src, old.dst, old.port)
            elif any(ln.src == src and ln.dst == dst and ln.port == port for ln in g.links):
                return
            g.connect(src, dst, port)
        self._edit(change)

    def relink(self, old, src: str, dst: str, port: str) -> None:
        def change(g):
            g.disconnect(*old)
            spec = registry.get(g.node(dst).type).port(port)
            if spec is not None and not spec.multi:
                for ln in [ln for ln in g.links if ln.dst == dst and ln.port == port]:
                    g.disconnect(ln.src, ln.dst, ln.port)
            g.connect(src, dst, port)
        self._edit(change)

    def unlink(self, keys) -> None:
        def change(g):
            for key in keys:
                g.disconnect(*key)
        self._edit(change)

    def move_link(self, src: str, dst: str, port: str, step: int) -> None:
        self._edit(lambda g: g.move_link(src, dst, port, step))

    def move_nodes(self, moved: dict) -> None:
        def change(g):
            for name, (x, y) in moved.items():
                if name in g.nodes:
                    g.nodes[name].pos = (float(x), float(y))
        self._edit(change, panel=False, cook=False)

    def add_node(self, type_id: str, x: float, y: float) -> None:
        """Add a node at (x, y). With one node selected, the new node is
        wired after it (its first required input, else its first input),
        like Houdini's Tab — except a *standalone* type (Create prim), which
        starts its own branch: build from nothing, merge later."""
        added = []
        after = self.selected

        def change(g):
            n = 1
            while f"{type_id}{n}" in g.nodes:
                n += 1
            node = g.add_node(type_id, f"{type_id}{n}",
                              pos=(round(x / 10) * 10, round(y / 10) * 10))
            added.append(node.name)
            ntype = registry.get(type_id)
            port = next((p for p in ntype.inputs if p.required),
                        ntype.inputs[0] if ntype.inputs else None)
            if after in g.nodes and port is not None and not ntype.standalone:
                g.connect(after, node.name, port.name)

        if self._edit(change):
            self.selected = added[0]

    def delete(self, nodes, edges) -> None:
        def change(g):
            for key in edges:
                g.disconnect(*key)
            for name in nodes:
                if name in g.nodes:
                    g.remove_node(name)
        if self._edit(change) and self.selected in nodes:
            self.selected = None

    def set_param(self, name: str, key: str, value) -> None:
        self.set_params(name, {key: value}, panel=False)

    def _drop_on_sublayer(self, name: str, files, project) -> None:
        from .. import paths
        from ..nodes import OPAQUE_EXTENSIONS, USD_EXTENSIONS

        ok = [f for f in files if Path(f).is_file()
              and Path(f).suffix.lower() in USD_EXTENSIONS + OPAQUE_EXTENSIONS]
        refused = [Path(f).name for f in files if f not in ok]
        current = list(self.graph.node(name).params.get("files") or [])
        new = [paths.contract(f, project.root) if project is not None else Path(f).as_posix()
               for f in ok]
        new = [f for f in new if f not in current]
        if new:
            self.select(name)
            self.set_params(name, {"files": current + new})
        parts = [f"{len(new)} file{'s' if len(new) != 1 else ''} added to {name}"] if new else []
        if refused:
            parts.append("not a USD or Alembic file: " + ", ".join(refused))
        if parts:
            self.win.toast(" · ".join(parts))

    def _drop_on_file_node(self, name: str, files, project) -> None:
        """A file dropped on a Reference or Import file node becomes its File."""
        from .. import paths
        from ..nodes import OPAQUE_EXTENSIONS, USD_EXTENSIONS

        ok = [f for f in files if Path(f).is_file()
              and Path(f).suffix.lower() in USD_EXTENSIONS + OPAQUE_EXTENSIONS]
        if not ok:
            self.win.toast("Not a USD or Alembic file: " + ", ".join(Path(f).name for f in files))
            return
        f = ok[0]
        self.select(name)
        self.set_params(name, {"file": paths.contract(f, project.root) if project is not None
                               else Path(f).as_posix()})
        extra = f" (one file per node: {len(ok) - 1} ignored)" if len(ok) > 1 else ""
        self.win.toast(f"{name} now reads {Path(f).name}{extra}")

    def set_params(self, name: str, values: dict, panel: bool = True) -> None:
        """Set several parameters in one undo step (a picker sets the product
        and its entity together). A default value is removed from the file."""
        def change(g):
            node = g.node(name)
            ntype = registry.get(node.type)
            for key, value in values.items():
                spec = ntype.param(key)
                if spec is not None and value == spec.default:
                    node.params.pop(key, None)
                else:
                    node.params[key] = value
        self._edit(change, panel=panel)

    def drop_files(self, files, x: float, y: float, target: str = "") -> None:
        """Import files dropped from the file explorer, one node each, stacked
        down from where they were dropped (one undo step). Dropped on a
        Sublayer node, they are added to its Files."""
        if self.graph is None:
            return
        project = self.win.pvm.project
        entity = self.win.entity.entity if self.win.entity is not None else None
        kind = self.graph.node(target).type if target in self.graph.nodes else ""
        if kind == "sublayer":
            self._drop_on_sublayer(target, files, project)
            return
        if kind in ("reference", "import_file"):
            self._drop_on_file_node(target, files, project)
            return
        specs, skipped = session.drop_specs(project, entity, files)
        refused = ("not a USD or Alembic file: " + ", ".join(skipped)) if skipped else ""
        if not specs:
            if refused:
                self.win.toast(refused[0].upper() + refused[1:])
            return
        added = []

        def change(g):
            for i, (type_id, base, params) in enumerate(specs):
                name, n = base, 2
                while name in g.nodes:
                    name, n = f"{base}{n}", n + 1
                g.add_node(type_id, name, params,
                           pos=(round(x / 10) * 10, round((y + i * 110) / 10) * 10))
                added.append(name)

        if self._edit(change):
            self.selected = added[-1]
            self.win.toast("Imported " + ", ".join(added) + (f" · {refused}" if refused else ""))

    def rename(self, old: str, new: str) -> None:
        if self._edit(lambda g: g.rename_node(old, new)):
            self.selected = new
            if self.history is not None:
                self.pathbar.set_crumbs(self.crumbs())

    def undo(self) -> None:
        self._step(self.history.undo if self.history else None)

    def redo(self) -> None:
        self._step(self.history.redo if self.history else None)

    def _step(self, fn) -> None:
        if fn is None or self.graph is None:
            return
        graph = fn(self.graph)
        if graph is None:
            return
        self.graph = graph
        if self.selected not in graph.nodes:
            self.selected = None
        self._save()
        self._cook()
        QTimer.singleShot(0, self._sync)

    def _node_context(self, name: str, gpos) -> None:
        menu = QMenu(self)
        menu.addAction("Rename", lambda: self._focus_name(name))
        menu.addAction("Disconnect inputs", lambda: self.unlink(
            [(ln.src, ln.dst, ln.port) for ln in self.graph.links if ln.dst == name]))
        menu.addSeparator()
        if self.graph.node(name).type == "write":
            menu.addAction("Write this node", lambda: self.write_nodes([name]))
            menu.addSeparator()
        sel = self.view.node_scene.selected_nodes() or [name]
        menu.addAction("Delete" if len(sel) == 1 else f"Delete {len(sel)} nodes",
                       lambda: self.delete(sel, []))
        menu.exec(gpos)

    def _focus_name(self, name: str) -> None:
        self.select(name)
        edit = getattr(self.panel, "_name", None)
        if edit is not None:
            edit.setFocus()
            edit.selectAll()

    def _add_menu(self) -> None:
        center = self.view.mapToScene(self.view.viewport().rect().center())
        self._search = NodeSearch(self, lambda tid: QTimer.singleShot(
            0, lambda: self.add_node(tid, center.x() - 110, center.y() - 40)))
        self._search.popup(self.add_btn.mapToGlobal(self.add_btn.rect().bottomLeft()))

    # -- writing ------------------------------------------------------------------

    def write_nodes(self, names) -> None:
        """Confirm, then write *names* (None = every ready Write node)."""
        if self.graph is None:
            return
        project = self.win.pvm.project
        self._cook()                       # a fresh look at disk before writing
        report = self.report
        writes = [n for n in self.graph.order() if self.graph.nodes[n].type == "write"]
        targets = [n for n in (names or writes) if report.status(n) in ("ok", "warning")]
        if not targets:
            self.win.toast("Nothing to write: no Write node is ready")
            self._sync()
            return
        try:
            planned = execute(report.cooker, targets, dry_run=True)
        except DeriveError as exc:
            self.win.toast(str(exc), kind="error")
            self._sync()
            return
        dlg = WriteDialog(self, planned, report.plans, project)
        if not dlg.exec():
            self._sync()
            return
        if dlg.comment is not None:
            for n in targets:
                plan = report.cooker.plans.get(n)
                if plan is not None and plan.mode == "publish":
                    plan.comment = dlg.comment.text().strip()
        user = str(self.win.user_settings.get("login", "") or "")
        try:
            results = execute(report.cooker, targets, user=user)
        except DeriveError as exc:
            log.error("derive: write failed: %s", exc)
            self.win.toast(f"Write failed: {exc}")
            self._cook()
            self._extra = [("error", exc.node, f"write: {exc.text}")]
            self._sync()
            return
        except Exception as exc:
            log.exception("derive: write crashed")
            self.win.toast(f"Write failed: {type(exc).__name__}: {exc}")
            self._sync()
            return
        parts = []
        for res in results:
            plan = report.plans.get(res.node)
            if plan is not None and plan.mode == "publish":
                parts.append(f"{res.product} {res.version.text}")
            elif res.files:
                parts.append(Path(res.files[0]).name)
        self.win.toast("Wrote " + ", ".join(parts))
        if self.win.entity is not None:
            self.win.entity.invalidate()
        self._cook()
        self._sync()
