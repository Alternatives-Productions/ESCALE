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
from escale.plugins.derive import session  # noqa: E402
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
