"""The Plugins page, offscreen and offline: a temporary folder is the only
source. Download, switch, update and uninstall go through the real page.

Skipped without Qt."""

import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QApplication  # noqa: E402

from escale.core import plugins  # noqa: E402
from escale.core.project import Project  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _pump(app, until=None, limit=200):
    for _ in range(limit):
        app.processEvents()
        if until is None or until():
            if until is None:
                continue
            app.processEvents()
            return
        time.sleep(0.02)


def _plugin(folder, pid, version="0.1.0"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.yaml").write_text(
        f'id: {pid}\nname: {pid.title()}\nversion: {version}\nicon: flame\n'
        f'color: "#F08A4B"\ndescription: A test plugin called {pid}\n')
    (folder / "plugin.py").write_text("def activate(window):\n    pass\n")


@pytest.fixture
def page(app, tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "cfg" / "settings.yaml"))
    monkeypatch.delenv(plugins.ENV_PATH, raising=False)
    share = tmp_path / "share"
    _plugin(share / "toolbox", "toolbox")
    from escale.gui.main_window import MainWindow

    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    win = MainWindow(project, {"login": "tester", "plugin_sources": [str(share)]})
    win.resize(1400, 900)
    win.show()
    win.set_page("plugins")
    page = win.plugins_page
    _pump(app, until=lambda: page.results is not None)
    page.share = share
    yield page
    win.close()


def test_lists_builtins_and_what_the_source_offers(page):
    states = {r.id: r.state for r in page.rows()}
    assert states == {"derive": "builtin", "variables": "builtin", "toolbox": "available"}
    assert "plugins" in page.win.pages and page.win.page == "plugins"
    page._search("called toolbox")
    assert [r.id for r in page.rows() if page._keep(r)] == ["toolbox"]
    page._search("")
    page.filter = "available"
    assert [r.id for r in page.rows() if page._keep(r)] == ["toolbox"]


def test_download_switch_update_uninstall(app, page, monkeypatch):
    row = next(r for r in page.rows() if r.id == "toolbox")
    page.install(row)
    _pump(app, until=lambda: not page._jobs)
    assert (plugins.user_dir() / "toolbox" / "plugin.py").is_file()
    assert page.win.user_settings["plugins"]["toolbox"] is True       # on once installed
    assert "toolbox" in page.win.plugin_modules                        # mounted
    assert {r.id: r.state for r in page.rows()}["toolbox"] == "installed"
    page.win.toggle_plugin("toolbox", False)
    assert "toolbox" not in page.win.plugin_modules
    # a newer version on the share: Update
    _plugin(page.share / "toolbox", "toolbox", "0.2.0")
    page.reload()
    _pump(app, until=lambda: page._reading is None)
    row = next(r for r in page.rows() if r.id == "toolbox")
    assert row.state == "update"
    page.install(row)
    _pump(app, until=lambda: not page._jobs)
    assert next(r for r in page.rows() if r.id == "toolbox").installed.version == "0.2.0"
    from escale.gui import plugins_page as mod
    monkeypatch.setattr(mod.ConfirmDialog, "exec", lambda self: True)
    page.uninstall(next(r for r in page.rows() if r.id == "toolbox"))
    assert not (plugins.user_dir() / "toolbox").exists()
    assert {r.id: r.state for r in page.rows()}["toolbox"] == "available"


def test_a_broken_source_shows_in_red_without_breaking(app, page, tmp_path):
    page.win.user_settings["plugin_sources"] = [str(page.share), str(tmp_path / "gone")]
    page.reload()
    _pump(app, until=lambda: page._reading is None)
    errors = {r.location: r.error for r in page.results}
    assert errors[str(tmp_path / "gone")] == "folder not found"
    assert "toolbox" in {r.id for r in page.rows()}


def test_the_store_is_cards_and_a_details_panel(app, page):
    from escale.gui import plugins_page as mod
    from escale.gui.widgets import Switch

    cards = {c.plugin_id: c for c in page.findChildren(mod.PluginCard)}
    assert set(cards) == {"derive", "variables", "toolbox"}
    assert len({c.height() for c in cards.values()}) == 1          # one height: a calm grid
    assert isinstance(cards["derive"].control, Switch) and cards["derive"].control.is_on()
    assert cards["toolbox"].control.text() == "Get"                 # one thing to do per card
    assert page.counts() == {"all": 3, "installed": 2, "updates": 0, "available": 1}
    # nothing selected: the panel is the overview, with the sources in words
    texts = [lab.text() for lab in page.insp.findChildren(mod.QLabel)]
    assert "Overview" in texts and "1 plugin" in texts
    # a click on a card: its details; again: back to the overview
    page.select("toolbox")
    texts = [lab.text() for lab in page.insp.findChildren(mod.QLabel)]
    assert page.sel == "toolbox" and "Toolbox" in texts and "Overview" not in texts
    from qtpy.QtWidgets import QPushButton
    assert any(b.text() == "Download" for b in page.insp.findChildren(QPushButton))
    page.select("toolbox")
    assert page.sel is None
    # a search drops the group titles and keeps what matches
    page._search("toolbox")
    assert [c.plugin_id for c in page.findChildren(mod.PluginCard)
            if c.isVisibleTo(page)] == ["toolbox"]


def test_the_switch_on_a_card_loads_and_unloads(app, page):
    from escale.gui import plugins_page as mod

    card = next(c for c in page.findChildren(mod.PluginCard) if c.plugin_id == "variables")
    assert "variables" in page.win.plugin_modules
    card.control.flip()                                             # what a click does
    _pump(app, limit=5)
    assert "variables" not in page.win.plugin_modules
    card = next(c for c in page.findChildren(mod.PluginCard) if c.plugin_id == "variables")
    assert not card.control.is_on() and card.banner.chip == "OFF"
    card.control.flip()
    _pump(app, limit=5)
    assert "variables" in page.win.plugin_modules


def test_switch_and_clamped_text(app):
    from escale.gui.widgets import ClampLabel, Switch

    switch = Switch(False)
    seen = []
    switch.changed.connect(seen.append)
    switch.flip()
    switch.set_on(False)                                            # set: says nothing
    assert seen == [True] and not switch.is_on()
    text = ClampLabel("one two three four five six seven eight nine ten " * 6, lines=2)
    lines = text.shown_lines(180)
    assert len(lines) == 2 and lines[-1].endswith("…") and lines[0].startswith("one")
    assert ClampLabel("short", lines=2).shown_lines(180) == ["short"]
    assert text.height() == ClampLabel("short", lines=2).height()   # same height whatever the text
