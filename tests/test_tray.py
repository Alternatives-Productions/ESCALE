"""ESCALE's icon in the system tray: the launch menu, and what closing the
window does. Offscreen there is no system tray, so the icon itself is never
shown here — the menu's lines, the hooks a plugin uses and the choice made
when the window closes are what is checked. Skipped without Qt."""

import os
import shutil

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QApplication  # noqa: E402

from escale.core import plugin_store, plugins  # noqa: E402
from escale.core import user_settings as core_user  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.gui import theme, tray  # noqa: E402


def _pump(app, n=20):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "cfg" / "settings.yaml"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv(plugins.ENV_PATH, raising=False)
    monkeypatch.delenv("HFS", raising=False)
    (tmp_path / "home").mkdir()
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    yield app
    app.setQuitOnLastWindowClosed(True)


@pytest.fixture
def win(app, tmp_path):
    from escale.gui.main_window import MainWindow

    window = MainWindow(Project.create(tmp_path / "ADEPT", "ADEPT", "ADP"), core_user.load())
    window.resize(1400, 900)
    window.show()
    _pump(app)
    return window


def _texts(lines):
    return [line if line is None else line[0] for line in lines]


def test_the_menu_without_a_project_and_without_a_software(win):
    nothing = tray.menu_entries(None, lambda: None, lambda: None)
    assert _texts(nothing) == [tray.OPEN, None, tray.NO_PROJECT, None, tray.QUIT]
    assert nothing[2][1] is None                       # a greyed line: it only says
    assert _texts(tray.menu_entries(win, lambda: None, lambda: None)) == [
        tray.OPEN, None, tray.NO_SOFTWARE, None, tray.QUIT]


def test_a_plugin_adds_its_software_to_the_menu(win):
    started = []
    changed = []
    win.launchers_changed.connect(lambda: changed.append(1))
    win.register_launcher("Houdini", lambda: started.append("houdini"),
                          detail=lambda: "21.0.512 · Core")
    win.register_launcher("Maya", lambda: 1 / 0)                  # a plugin with a bug
    win.register_launcher("Houdini", lambda: started.append("houdini"),
                          detail=lambda: 1 / 0)                   # given twice: listed once
    lines = tray.menu_entries(win, lambda: started.append("open"), lambda: started.append("quit"))
    assert _texts(lines) == [tray.OPEN, None, "Start for ADEPT", "Maya", "Houdini",
                             None, tray.QUIT]
    said = []
    win.said.connect(lambda text, kind: said.append(kind))
    lines[4][1]()
    lines[3][1]()                                      # the bug is caught and said
    lines[0][1]()
    assert started == ["houdini", "open"] and said == ["error"]
    # switching plugins empties the list and tells the menu
    win.mount_plugins()
    assert win.launchers == [] and changed


def test_the_tray_menu_is_written_from_the_window(app, win):
    asked = []
    icon = tray.Tray(lambda: asked.append("open"), lambda: asked.append("quit"))
    icon.set_window(win)
    assert [a.text() for a in icon.menu.actions() if not a.isSeparator()] == [
        tray.OPEN, tray.NO_SOFTWARE, tray.QUIT]
    win.register_launcher("Houdini", lambda: asked.append("houdini"), detail=lambda: "21.0")
    win.launchers_changed.emit()
    actions = {a.text(): a for a in icon.menu.actions() if not a.isSeparator()}
    assert list(actions) == [tray.OPEN, "Start for ADEPT", "Houdini  ·  21.0", tray.QUIT]
    assert not actions["Start for ADEPT"].isEnabled()
    actions["Houdini  ·  21.0"].trigger()
    actions[tray.QUIT].trigger()
    assert asked == ["houdini", "quit"]
    icon.set_window(None)                              # back on the landing page
    assert [a.text() for a in icon.menu.actions() if not a.isSeparator()] == [
        tray.OPEN, tray.NO_PROJECT, tray.QUIT]
    assert icon.available() is False                   # offscreen: no system tray


class _Icon:
    """A system tray that is there (offscreen has none)."""

    def __init__(self, there=True):
        self.there, self.told, self.window, self.hidden = there, 0, "unset", False

    def available(self):
        return self.there

    def tell_still_running(self):
        self.told += 1

    def set_window(self, window):
        self.window = window

    def hide(self):
        self.hidden = True


def test_closing_the_window_quits_unless_the_user_chose_to_stay(app, win):
    from escale.gui.app import _AppFlow

    flow = _AppFlow()
    flow.window = win
    win.keep_on_close = flow.keep_on_close
    flow.tray = _Icon()
    # the choice is off (as installed): closing closes
    assert tray.keeps_running(core_user.defaults()) is False
    assert flow.keep_on_close() is False
    # on: the window is put away, ESCALE does not quit, and it is said once
    win.user_settings["preferences"]["close_to_tray"] = True
    win.close()
    _pump(app)
    assert not win.isVisible() and app.quitOnLastWindowClosed() is False
    assert flow.tray.told == 1
    # the icon brings it back, and closing means quitting again
    flow.show_window()
    _pump(app)
    assert win.isVisible() and app.quitOnLastWindowClosed() is True
    # on a desktop with no tray the choice is ignored: never a hidden ESCALE
    flow.tray.there = False
    assert flow.keep_on_close() is False
    flow.tray = None
    assert flow.keep_on_close() is False
    # Quit ESCALE closes for good, whatever the choice
    flow.tray = _Icon()
    flow.quit()
    _pump(app)
    assert not win.isVisible() and flow.tray.hidden and flow.keep_on_close() is False


def test_going_back_to_the_projects_really_closes_the_window(app, win, monkeypatch):
    from escale.gui import landing
    from escale.gui.app import _AppFlow

    class _Landing:
        project_opened = type("S", (), {"connect": lambda self, slot: None})()

        def show(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(landing, "Landing", _Landing)
    flow = _AppFlow()
    flow.window = win
    flow.tray = _Icon()
    win.keep_on_close = flow.keep_on_close
    win.user_settings["preferences"]["close_to_tray"] = True
    flow.show_landing()
    _pump(app)
    assert flow.window is None and flow.tray.told == 0 and flow.tray.window is None
    assert app.quitOnLastWindowClosed() is True


def test_both_settings_are_saved_from_the_settings_page(app, win):
    win.set_page("settings")
    _pump(app)
    page = win.settings_page
    page.show_section("user", "apps")
    _pump(app)
    page._houdini_pills.changed.emit("core")
    page.show_section("user", "prefs")
    _pump(app)
    page._user["preferences"]["close_to_tray"] = True
    page._save()
    saved = core_user.load()
    assert saved["houdini_product"] == "core" and saved["preferences"]["close_to_tray"] is True
    assert win.user_settings["houdini_product"] == "core"
    # a value written by hand that means nothing is put right, not kept
    page._user["houdini_product"] = "Solaris"
    page._save()
    assert core_user.load()["houdini_product"] == "auto"


def test_uninstalling_the_houdini_plugin_takes_escale_out_of_houdini(app, tmp_path):
    """Plugins page -> Uninstall: the plugin's folder is deleted AND the one
    file it had put in Houdini's preferences goes with it — so the ESCALE
    nodes and the ESCALE menu are gone from the next Houdini."""
    from escale.gui.main_window import MainWindow

    mine = plugins.ensure_user_dir()
    shutil.copytree(plugin_store.repo_catalog() / "houdini", mine / "houdini",
                    ignore=shutil.ignore_patterns("__pycache__"))
    hfs = tmp_path / "hfs21.0.512"
    (hfs / "bin").mkdir(parents=True)
    (hfs / "bin" / "houdini").write_text("#!/bin/sh\n")
    settings = core_user.load()
    settings["dcc"]["houdini"] = str(hfs)
    window = MainWindow(Project.create(tmp_path / "SHOW", "SHOW", "SHW"), settings)
    package = tmp_path / "home" / "houdini21.0" / "packages" / "escale.json"
    assert package.is_file() and [entry[0] for entry in window.launchers] == ["Houdini"]
    (info,) = [p for p in plugins.discover() if p.id == "houdini"]
    plugin_store.uninstall(info)
    window.mount_plugins()
    assert not (mine / "houdini").exists() and not package.exists()
    assert window.launchers == []
    plugins.forget_modules("houdini")


def test_settings_shows_the_houdinis_found_on_this_computer(app, tmp_path, monkeypatch):
    """Applications -> Houdini left blank: the newest Houdini found is used,
    and the field says which one; *Found…* lists every install to pick one."""
    from escale.gui.main_window import MainWindow

    project = Project.create(tmp_path / "SHOW", "SHOW", "SHW")
    # no plugin looks for Houdini: the field is as it always was
    plain = MainWindow(project, core_user.load())
    plain.set_page("settings")
    plain.settings_page.show_section("user", "apps")
    _pump(app)
    assert plain.found_applications("houdini") == [] and plain.settings_page._found_buttons == {}
    plain.close()

    mine = plugins.ensure_user_dir()
    shutil.copytree(plugin_store.repo_catalog() / "houdini", mine / "houdini",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for version in ("20.5.278", "21.0.512"):
        hfs = tmp_path / "installs" / f"hfs{version}"
        (hfs / "bin").mkdir(parents=True)
        (hfs / "bin" / "houdini").write_text("#!/bin/sh\n")
    window = MainWindow(project, core_user.load())
    houdini_app = window.plugin_modules["houdini"].houdini_app
    monkeypatch.setattr(houdini_app, "default_roots",
                        lambda: [str(tmp_path / "installs" / "hfs*")])
    newest, older = (str(tmp_path / "installs" / f"hfs{v}") for v in ("21.0.512", "20.5.278"))
    assert window.found_applications("houdini") == [
        ("Houdini 21.0.512", newest), ("Houdini 20.5.278", older)]
    window.set_page("settings")
    page = window.settings_page
    page.show_section("user", "apps")
    _pump(app)
    field = page._app_edits["houdini"]
    assert field.text() == "" and field.placeholderText() == newest
    assert page._found_buttons["houdini"].isEnabled() and set(page._found_buttons) == {"houdini"}
    choices = page.found_choices(window.found_applications("houdini"))
    assert [value for _text, value in choices] == ["", newest, older]
    # picking the older one writes it in the field; saving keeps it
    field.setText(choices[2][1])
    page._save()
    assert core_user.load()["dcc"]["houdini"] == older
    assert window.plugin_modules["houdini"]._current(window).version == (20, 5, 278)
    # a finder that fails, or none found, never breaks the page
    monkeypatch.setattr(houdini_app, "default_roots", lambda: [str(tmp_path / "nothing*")])
    page.begin()
    page.show_section("user", "apps")
    _pump(app)
    assert not page._found_buttons["houdini"].isEnabled()
    window.register_app_finder("houdini", lambda: 1 / 0)
    assert window.found_applications("houdini") == []
    window.close()
    plugins.forget_modules("houdini")
