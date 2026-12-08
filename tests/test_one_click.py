"""One click unfolds: a department, a task, a product or an identifier is
selected and opened by a single click on its line — no arrow to aim at, no
double click. Skipped without Qt."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QApplication  # noqa: E402

from escale.core import user_settings as core_user  # noqa: E402
from escale.core.entity import Asset  # noqa: E402
from escale.core.media import publish_media  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.core.publish import publish  # noqa: E402
from escale.core.versioning import save_version  # noqa: E402
from escale.gui import theme, widgets  # noqa: E402


def _pump(app, n=20):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    monkeypatch.delenv("ESCALE_PLUGIN_PATH", raising=False)
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def win(app, tmp_path):
    from escale.gui.main_window import MainWindow

    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    hero = Asset.create(project, "char", "hero")
    for dept in ("modeling", "lookdev"):
        hero.create_department(dept)
        save_version(hero, dept, "main", ".hip")
    src = tmp_path / "hero.usd"
    src.write_text("x")
    publish(hero, "usdModeling", [src])
    publish(hero, "usdLookdev", [src])
    frame = tmp_path / "beauty.1001.exr"
    frame.write_text("x")
    publish_media(hero, "beauty", [frame])
    window = MainWindow(project, core_user.load())
    window.resize(1400, 900)
    window.show()
    window.select_entity(window.pvm.assets[0])
    _pump(app)
    return window


def _line(win, name):
    from escale.gui.browser import FolderLine
    from qtpy.QtWidgets import QLabel

    for line in win.browser.findChildren(FolderLine):
        if any(lab.text().lower() == name for lab in line.findChildren(QLabel)):
            return line
    raise AssertionError(f"no line {name}")


def test_one_click_selects_and_unfolds_a_department_then_a_task(app, win):
    from escale.gui.browser import GroupRow

    hero = win.entity
    page = win.browser
    assert not page._open_depts
    _line(win, "modeling").clicked.emit()                    # one click on the line
    _pump(app)
    assert win.sel == {"type": "dept", "dept": "modeling"}
    assert f"{hero.id}/modeling" in win.browser._open_depts     # selected AND unfolded
    _line(win, "main").clicked.emit()                        # its task, the same way
    _pump(app)
    assert win.sel == {"type": "task", "dept": "modeling", "task": "main"}
    assert win.browser.shows_task("modeling", "main")
    assert win.browser.findChildren(GroupRow)                 # the softwares of the task show

    # another open line is only selected; clicked again while selected, it folds
    _line(win, "modeling").clicked.emit()
    _pump(app)
    assert win.sel == {"type": "dept", "dept": "modeling"}
    assert f"{hero.id}/modeling" in win.browser._open_depts
    _line(win, "modeling").clicked.emit()
    _pump(app)
    assert f"{hero.id}/modeling" not in win.browser._open_depts
    assert win.sel == {"type": "dept", "dept": "modeling"}    # folded, still selected
    # the arrow still folds and unfolds without selecting
    _line(win, "lookdev").toggled.emit()
    _pump(app)
    assert f"{hero.id}/lookdev" in win.browser._open_depts
    assert win.sel == {"type": "dept", "dept": "modeling"}
    assert win.nav == {}                                      # never left the list


def test_one_click_on_a_product_opens_it_and_shows_its_panel(app, win):
    win.set_page("export")
    _pump(app)
    page = win.export_page
    assert page.sel_name in (None, "usdLookdev")              # the first product by default
    heads = {h.property("product"): h for h in page.findChildren(widgets.GroupHeader)}
    heads["usdModeling"].toggled.emit(True)                   # what a click on the line does
    _pump(app)
    assert page._open_groups["usdModeling"] and page.sel_name == "usdModeling"
    from qtpy.QtWidgets import QLabel

    assert "usdModeling" in [w.text() for w in page.insp.findChildren(QLabel)]
    heads = {h.property("product"): h for h in page.findChildren(widgets.GroupHeader)}
    heads["usdModeling"].toggled.emit(False)                  # folding keeps the panel
    _pump(app)
    assert not page._open_groups["usdModeling"] and page.sel_name == "usdModeling"

    win.set_page("media")
    _pump(app)
    media = win.media_page
    media._toggle("beauty", True)
    assert media._open_groups["beauty"] and media.sel_name == "beauty"
