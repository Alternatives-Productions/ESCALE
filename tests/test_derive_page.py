"""The DERIVE page, offscreen: it opens the selected asset's graph, edits go
to the file, wires drag, undo works, and Write publishes.

Skipped without USD or Qt.
"""

import os

import pytest

pytest.importorskip("pxr")
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtCore import QPoint, Qt  # noqa: E402
from qtpy.QtTest import QTest  # noqa: E402
from qtpy.QtWidgets import QApplication  # noqa: E402

from escale.core.publish import list_publishes  # noqa: E402
from escale.plugins.derive import registry, session  # noqa: E402
from escale.plugins.derive.graph import Graph  # noqa: E402

from .test_derive import HERO, hero, project  # noqa: E402,F401  (fixtures)


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _pump(app, n=20):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def page(app, hero, monkeypatch, tmp_path):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    from escale.gui.main_window import MainWindow

    session.new_graph(hero.project, hero, "asset")
    win = MainWindow(hero.project, {"login": "tester"})
    win.resize(1400, 900)
    win.show()
    vm = next(a for a in win.pvm.assets if a.full_name == HERO)
    win.select_entity(vm)
    win.set_page("derive")
    _pump(app)
    yield win.pages["derive"]
    win.close()


def test_page_opens_the_entity_graph(page):
    assert page.graph is not None and set(page.graph.nodes) == {
        "model", "lookdev", "textures", "package", "out"}
    assert page.report.ok
    assert page.shown_node() == "out"
    assert page.write_btn.isEnabled()
    # selecting another entity keeps the page (follows_entity)
    win = page.win
    other = next(s for s in win.pvm.assets + win.pvm.shots if s.full_name != HERO) \
        if len(win.pvm.assets + win.pvm.shots) > 1 else None
    if other is not None:
        win.select_entity(other)
        assert win.page == "derive"


def test_dragging_a_wire_off_an_input_unlinks_it(app, page):
    view = page.view
    start = view.mapFromScene(view.node_scene.nodes["package"].input_pos("lookdev"))
    end = start + QPoint(-40, 180)
    vp = view.viewport()
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(vp, start + QPoint(-20, 60))
    QTest.mouseMove(vp, end)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    _pump(app)
    assert "lookdev -> package.lookdev" not in [ln.text for ln in page.graph.links]
    on_disk = Graph.load(page.graph.path)
    assert "lookdev -> package.lookdev" not in [ln.text for ln in on_disk.links]
    page.undo()
    _pump(app)
    assert "lookdev -> package.lookdev" in [ln.text for ln in page.graph.links]


def test_add_param_and_write(app, page, monkeypatch):
    page.select("package")
    page.add_node("edit_prim", 300, 400)
    _pump(app)
    name = page.selected
    assert [ln.text for ln in page.graph.links if ln.dst == name] == [f"package -> {name}.stage"]
    page.set_param(name, "path", f"/{HERO}/geo/render")
    page.set_param(name, "active", "off")
    _pump(app)
    assert page.report.status(name) == "ok"
    page.set_param(name, "path", "/nowhere")
    _pump(app)
    assert page.report.status(name) == "error"
    page.delete([name], [])
    _pump(app)

    from escale.plugins.derive.gui import page as page_mod
    monkeypatch.setattr(page_mod.WriteDialog, "exec", lambda self: True)
    page.write_nodes(None)
    _pump(app)
    infos = list_publishes(page.win.entity.entity, "usdAssetPackage")
    assert [i.version.text for i in infos] == ["v01.001"]
    assert page.report.plans["out"].version.text == "v01.002"


def test_tab_types_and_enter_adds(app, page):
    view = page.view
    view.setFocus()
    view.node_scene.clearSelection()
    page._selected(None)
    before = set(page.graph.nodes)
    QTest.keyClick(view, Qt.Key.Key_Tab)
    _pump(app)
    search = view._search
    assert search.isVisible() and search.list.count() >= 13
    QTest.keyClicks(search.field, "ip")
    assert search.current_type() == "import_publish"
    QTest.keyClick(search.field, Qt.Key.Key_Return)
    _pump(app)
    assert set(page.graph.nodes) - before == {"import_publish1"}


def _labels(widget):
    from qtpy.QtWidgets import QLabel
    return [w.text() for w in widget.findChildren(QLabel)]


def test_node_help_is_a_tooltip_not_a_panel_line(app, page):
    item = page.view.node_scene.nodes["model"]
    assert "Bring one published product" in item.toolTip()
    page.select("model")
    _pump(app)
    assert not any("Bring one published product" in t for t in _labels(page.panel))


def test_import_version_button_lists_and_picks(app, page):
    from escale.plugins.derive.gui.pickers import VersionButton

    page.select("model")
    _pump(app)
    (button,) = page.panel.findChildren(VersionButton)
    assert "publish" in button.text() and "v01.001" in button.text()
    assert [i.version.text for i in button._versions()] == ["v01.001"]
    button._pick("latest")
    _pump(app)
    assert page.graph.node("model").params["version"] == "latest"
    assert session.summary(page.graph, "model", page.report) == "usdModeling v01.001 · latest"


def test_product_picker_sets_product_and_entity(app, page, monkeypatch):
    from escale.plugins.derive.gui import params as params_mod

    def fake_exec(dlg):
        names = [dlg.prods.item(i).text() for i in range(dlg.prods.count())]
        assert names == ["usdLookdev", "usdModeling"]
        dlg.prods.setCurrentRow(0)
        dlg._use()
        return True

    monkeypatch.setattr(params_mod.ProductPicker, "exec", fake_exec)
    page.select("model")
    _pump(app)
    page.panel._pick_product("model")
    _pump(app)
    p = page.graph.node("model").params
    assert p["product"] == "usdLookdev" and "entity" not in p     # own asset: no entity


def test_write_shows_the_version_it_publishes(app, page):
    page.select("out")
    _pump(app)
    assert any("Publishes" in t and "v01.001" in t and "first version" in t
               for t in _labels(page.panel))
    assert "overwrite" not in [p.name for p in registry.get("write").params]


def test_files_dropped_on_the_canvas(app, page):
    from qtpy.QtCore import QMimeData, QPointF, QUrl
    from qtpy.QtGui import QDropEvent

    model = list_publishes(page.win.entity.entity, "usdModeling")[0].files[0]
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(model))])
    ev = QDropEvent(QPointF(200, 200), Qt.DropAction.CopyAction, mime,
                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    page.view.dropEvent(ev)
    _pump(app)
    assert "usdModeling" in page.graph.nodes
    node = page.graph.node("usdModeling")
    assert node.type == "import_publish" and node.params["version"] == "v01.001"
    assert page.report.status("usdModeling") == "ok"


def test_empty_prim_field_shows_the_input_and_pick_fills_it(app, page):
    from qtpy.QtWidgets import QPushButton

    page.select("package")
    page.add_node("edit_prim", 300, 400)
    _pump(app)
    name = page.selected
    assert page.report.status(name) == "error"
    assert "showing its input" in page.bottom.at.text()
    assert page.bottom.prims.topLevelItemCount() == 1          # the package's scene, not blank
    pick = next(b for b in page.panel.findChildren(QPushButton) if b.text() == "Pick")
    pick.click()
    _pump(app)
    pop = page.panel._prim_popup
    item = next(pop.list.item(i) for i in range(pop.list.count())
                if pop.list.item(i).toolTip() == f"/{HERO}/geo/render")
    pop._choose(item)
    _pump(app)
    assert page.graph.node(name).params["path"] == f"/{HERO}/geo/render"
    assert page.report.status(name) == "ok"


def test_scene_graph_details_follow_the_selected_prim(app, page):
    page.select("package")
    _pump(app)
    tree, details = page.bottom.prims, page.bottom.details
    body = tree.findItems("body", Qt.MatchFlag.MatchRecursive | Qt.MatchFlag.MatchExactly)[0]
    tree.setCurrentItem(body)
    _pump(app)
    groups = [details.topLevelItem(i).text(0).split()[0] for i in range(details.topLevelItemCount())]
    assert groups[0] == "PRIM" and "ATTRIBUTES" in groups
    meta = {details.topLevelItem(0).child(i).text(0): details.topLevelItem(0).child(i).text(1)
            for i in range(details.topLevelItem(0).childCount())}
    assert meta["Path"] == body.data(0, Qt.ItemDataRole.UserRole)
    page._cook()
    page._sync()
    _pump(app)
    assert page.bottom.prims.currentItem().text(0) == "body"   # kept across a cook


def test_files_dropped_on_a_sublayer_join_its_files(app, page):
    look = list_publishes(page.win.entity.entity, "usdLookdev")[0].files[0]
    page.view.node_scene.clearSelection()
    page._selected(None)
    page.add_node("sublayer", 300, 500)
    _pump(app)
    name = page.selected
    page.drop_files([str(look)], 0, 0, name)
    _pump(app)
    files = page.graph.node(name).params["files"]
    assert len(files) == 1 and files[0].startswith("$ESCALE_PROJECT/")
    assert page.report.status(name) == "ok"


def test_tab_wiring_and_merge(app, page):
    page.select("package")
    page.add_node("create_prim", 300, 600)
    _pump(app)
    assert page.graph.inputs_of(page.selected) == {}                # starts its own branch
    page.select("package")
    page.add_node("stage_manager", 300, 700)
    _pump(app)
    assert page.graph.inputs_of(page.selected) == {"stage": ["package"]}


def test_stage_manager_tree_and_prim_drag(app, page):
    from escale.plugins.derive.gui.params import _PrimDrop
    from escale.plugins.derive.gui.stage_editor import StageEditor
    from qtpy.QtCore import QMimeData, QPointF
    from qtpy.QtGui import QDropEvent
    from qtpy.QtWidgets import QLineEdit

    page.select("package")
    page.add_node("stage_manager", 300, 600)
    _pump(app)
    sm = page.selected
    editor = page.panel.scroll.widget().findChildren(StageEditor)[0]
    editor._add({"op": "rename", "path": f"/{HERO}/geo/render", "to": "hi"})
    _pump(app)
    assert page.report.status(sm) == "ok"
    editor = page.panel.scroll.widget().findChildren(StageEditor)[0]
    names = [editor.tree.topLevelItem(0).child(i).text(0)
             for i in range(editor.tree.topLevelItem(0).childCount())]
    hi = editor.tree.findItems("hi", Qt.MatchFlag.MatchRecursive | Qt.MatchFlag.MatchExactly)
    assert hi and "render" not in [it.text(0) for it in editor.tree.findItems(
        "render", Qt.MatchFlag.MatchRecursive | Qt.MatchFlag.MatchExactly)], names
    # a prim dragged from the scene graph carries its path...
    tree = page.bottom.prims
    body = tree.findItems("body", Qt.MatchFlag.MatchRecursive | Qt.MatchFlag.MatchExactly)[0]
    path = body.data(0, Qt.ItemDataRole.UserRole)
    assert tree.mimeData([body]).text() == path
    # ...and a prim field takes it (the handler a real drop goes through)
    page.add_node("edit_prim", 300, 800)
    _pump(app)
    ep = page.selected
    edit = next(e for e in page.panel.scroll.widget().findChildren(QLineEdit)
                if "prim path" in e.toolTip().lower())
    handler = next(c for c in edit.children() if isinstance(c, _PrimDrop))
    mime = QMimeData()
    mime.setText(path)
    drop = QDropEvent(QPointF(4, 4), Qt.DropAction.CopyAction, mime,
                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    assert handler.eventFilter(edit, drop)
    _pump(app)
    assert page.graph.node(ep).params["path"] == path


def test_prim_picker_stays_on_screen(app, page):
    from qtpy.QtGui import QGuiApplication
    from qtpy.QtWidgets import QPushButton

    page.select("package")
    page.add_node("edit_prim", 300, 400)
    _pump(app)
    pick = next(b for b in page.panel.scroll.widget().findChildren(QPushButton)
                if b.text() == "Pick")
    pick.click()
    _pump(app)
    pop = page.panel._prim_popup
    area = QGuiApplication.primaryScreen().availableGeometry()
    assert area.contains(pop.frameGeometry())
    pop.close()
