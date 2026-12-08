"""Every setting does what it says: what is typed in Settings is checked,
saved, and reaches the place that uses it — and the dialogs that build a
name follow the project's own naming rules. Skipped without Qt."""

import os
import re

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QAbstractButton, QApplication  # noqa: E402

from escale.core import convention as core_convention  # noqa: E402
from escale.core import user_settings as core_user  # noqa: E402
from escale.core import variables as core_vars  # noqa: E402
from escale.core.entity import Asset, Shot  # noqa: E402
from escale.core.exceptions import EscaleError  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.core.versioning import save_version  # noqa: E402
from escale.gui import dialogs, theme, viewmodel  # noqa: E402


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


def _window(app, project):
    from escale.gui.main_window import MainWindow

    window = MainWindow(project, core_user.load())
    window.resize(1400, 900)
    window.show()
    _pump(app)
    return window


@pytest.fixture
def empty(app, tmp_path):
    """A project with no asset yet."""
    return _window(app, Project.create(tmp_path / "NEW", "New", "NEW"))


@pytest.fixture
def win(app, tmp_path):
    """A project with an asset, a shot and a saved scene."""
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    hero = Asset.create(project, "char", "hero")
    hero.create_department("modeling")
    save_version(hero, "modeling", "main", ".hip")
    Shot.create(project, 10, 10)
    Shot.create(project, 10, 20)
    return _window(app, project)


def _settings(win, app, cat, sub):
    win.set_page("settings")
    _pump(app)
    win.settings_page.show_section(cat, sub)
    _pump(app)
    return win.settings_page


def _errors(win):
    """What the window said in red since the test began."""
    return win._said


@pytest.fixture(autouse=True)
def _said(request, monkeypatch):
    """Keep what a window says in red (`toast_error`)."""
    from escale.gui.main_window import MainWindow

    real = MainWindow.toast_error

    def keep(self, message):
        self.__dict__.setdefault("_said", []).append(message)
        real(self, message)

    monkeypatch.setattr(MainWindow, "toast_error", keep)


# -- Settings > Project > General ----------------------------------------------------------

def test_the_abbreviation_is_locked_once_an_asset_carries_it(app, win, empty):
    # an asset's folder and every one of its files start with the abbreviation:
    # changing it would leave them all behind
    project = win.pvm.project
    assert project.abbreviation_locked
    page = _settings(win, app, "project", "general")
    assert not page._g_abbr.isEnabled()
    page._general["abbr"] = "XYZ"                     # even forced past the field
    page.save_btn.click()
    _pump(app)
    assert "cannot change once an asset exists" in _errors(win)[-1]
    assert Project.load(project.root).abbreviation == "ADP"
    win.save_settings({**page._general, "abbr": "XYZ"}, {}, page._user)      # the last guard
    assert Project.load(project.root).abbreviation == "ADP"
    assert [a.entity.path.exists() for a in win.pvm.assets] == [True]

    # no asset yet: it can still be corrected, to something that is an abbreviation
    project = empty.pvm.project
    assert not project.abbreviation_locked
    page = _settings(empty, app, "project", "general")
    assert page._g_abbr.isEnabled()
    page._g_abbr.setText("ab")
    page.save_btn.click()
    _pump(app)
    assert "3 capital letters or more" in _errors(empty)[-1]
    assert Project.load(project.root).abbreviation == "NEW"
    page._g_abbr.setText("nxt")
    page.save_btn.click()
    _pump(app)
    assert Project.load(project.root).abbreviation == "NXT"


def test_general_refuses_what_cannot_be_kept_and_says_why(app, win):
    project = win.pvm.project
    page = _settings(win, app, "project", "general")
    page._g_name.setText("   ")
    page.save_btn.click()
    _pump(app)
    assert _errors(win)[-1] == "The project needs a name"
    assert Project.load(project.root).name == "ADEPT"
    page._g_name.setText("ADEPT")
    page._g_w.setText("wide")
    page.save_btn.click()
    _pump(app)
    assert _errors(win)[-1] == "The width must be a whole number"
    assert Project.load(project.root).config["resolution"] == [3840, 2160]
    page._g_w.setText("2048")
    page._g_h.setText("858")
    page.save_btn.click()
    _pump(app)
    config = Project.load(project.root).config
    assert config["resolution"] == [2048, 858]
    # ...and a software started from ESCALE receives it
    env = core_vars.environment(Project.load(project.root), core_user.load())
    assert (env["ESCALE_RES_W"], env["ESCALE_RES_H"]) == ("2048", "858")


# -- Settings > User -----------------------------------------------------------------------

def test_the_login_and_the_default_view_apply_at_once(app, win):
    page = _settings(win, app, "user", "profile")
    page._user["login"] = "j.doe"
    page.save_btn.click()
    _pump(app)
    assert core_user.load()["login"] == "j.doe"
    assert viewmodel.CURRENT_USER == "j.doe"          # whose work in progress a file is

    assert win.view == "list"
    page = _settings(win, app, "user", "prefs")
    page._user["preferences"]["default_view"] = "grid"
    page.save_btn.click()
    _pump(app)
    assert core_user.load()["preferences"]["default_view"] == "grid"
    assert win.view == "grid"                         # not only at the next start
    win._set_view("list")                             # the artist's own choice for now...
    page.save_btn.click()                             # ...is not taken back by another save
    _pump(app)
    assert win.view == "list"


def test_open_after_saving_a_version_opens_it(app, win, monkeypatch):
    from escale.gui import main_window

    class Said:                                       # the Save version dialog, answered
        result_data = {"comment": "tidy", "value": "minor"}

        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return True

    monkeypatch.setattr(main_window, "SimplePrompt", Said)
    opened = []
    monkeypatch.setattr(win, "open_path", lambda path: opened.append(path))
    win.select_entity(win.pvm.assets[0])
    win.nav = {"dept": "modeling", "task": "main"}
    win.save_version()
    assert opened == []                               # "Stay in ESCALE", the default

    win.user_settings["preferences"]["open_after_save"] = "open"
    win.save_version()
    assert len(opened) == 1 and re.search(r"_v01\.003\.hip$", opened[0])


# -- the Variables page writes the same settings: the same care ------------------------------

def test_the_variables_page_refuses_a_value_that_cannot_be_kept(app, win):
    project = win.pvm.project
    known = {v.key: v for v in core_vars.builtin_project_variables(project)}
    assert not known["PROJECT_ROOT"].editable         # moving a project is not done here
    for key, value, why in (("PROJECT_ABBR", "XYZ", "cannot change once an asset exists"),
                            ("PROJECT", "  ", "needs a name"),
                            ("FPS", "fast", "must be a number"),
                            ("RES_W", "wide", "must be a whole number"),
                            ("START_FRAME", "1.5", "must be a whole number"),
                            ("VERSION_PADDING", "0", "too small")):
        with pytest.raises(EscaleError, match=why):
            win.save_variable(known[key], value, "")
    config = Project.load(project.root).config
    assert (config["fps"], config["resolution"], config["start_frame"]) == (24, [3840, 2160], 1001)
    assert Project.load(project.root).abbreviation == "ADP"
    win.save_variable(known["FPS"], "23.976", "")
    win.save_variable(known["START_FRAME"], "101", "")
    config = Project.load(project.root).config
    assert (config["fps"], config["start_frame"]) == (23.976, 101)

    # a variable the artist created is kept as a variable, whatever its name: one
    # ending in _PATH used to be filed with the applications, and never changed
    win.create_variable("HOUDINI_OTLSCAN_PATH", "/first", "my HDAs", "user")
    mine = core_vars.collect(project, None, win.user_settings)["HOUDINI_OTLSCAN_PATH"]
    win.save_variable(mine, "/second", "my HDAs")
    saved = core_user.load()
    assert saved["variables"]["HOUDINI_OTLSCAN_PATH"]["value"] == "/second"
    assert set(saved["dcc"]) == {"houdini", "maya", "nuke", "resolve"}
    # ...while the path of a software, set in Settings, is still edited from here
    win.user_settings["dcc"]["maya"] = "/opt/maya"
    app_path = core_vars.collect(project, None, win.user_settings)["MAYA_PATH"]
    win.save_variable(app_path, "/opt/maya2026", "")
    assert core_user.load()["dcc"]["maya"] == "/opt/maya2026"

    # the page says the reason instead of "Saved"
    page = win.pages["variables"]
    win.set_page("variables")
    page._select("FPS")
    _pump(app)
    page._value_edit.setText("fast")
    page._save(page.collect()["FPS"])
    assert _errors(win)[-1] == "$FPS must be a number"
    assert Project.load(project.root).config["fps"] == 23.976


# -- the dialogs that build a name ask the project's convention ------------------------------

def _preview(dialog) -> str:
    return re.sub("<[^>]+>", "", dialog.preview._code.text())


def test_new_shot_counts_and_writes_the_way_the_project_does(app, win, tmp_path):
    # THE PROTOCOL: numbered by 10; the next free number is proposed
    dlg = dialogs.CreateShotDialog(win, win.pvm)
    assert (dlg.seq.placeholderText(), dlg.shot.placeholderText()) == ("20", "10")
    assert not dlg.create.isEnabled()                 # nothing is typed for the artist
    next(b for b in dlg.findChildren(QAbstractButton) if b.text() == "sq0010").click()
    assert (dlg.seq.text(), dlg.shot.text()) == ("10", "30")      # after sh0010 and sh0020
    assert _preview(dlg) == "sq0010_sh0030" and dlg.create.isEnabled()
    dlg.seq.setText("0")
    assert not dlg.create.isEnabled()                 # numbers start at 1

    # a project that changed the rule: prefixes, digits, separator, numbered by 5
    project = Project.create(tmp_path / "OTHER", "Other", "OTH")
    data = {rule: dict(values) for rule, values in project.convention.data.items()}
    data["shot"].update(sequence_prefix="seq", shot_prefix="shot", padding=3,
                        separator="-", step=5)
    core_convention.save(project, data)
    Shot.create(project, 5, 5)
    Shot.create(project, 5, 10)
    other = _window(app, project)
    dlg = dialogs.CreateShotDialog(other, other.pvm)
    assert (dlg.seq.placeholderText(), dlg.shot.placeholderText()) == ("10", "5")
    assert _preview(dlg) == "seq___-shot___"
    next(b for b in dlg.findChildren(QAbstractButton) if b.text() == "seq005").click()
    assert (dlg.seq.text(), dlg.shot.text()) == ("5", "15")
    assert _preview(dlg) == "seq005-shot015" and dlg.create.isEnabled()


def test_new_asset_and_new_task_accept_the_names_the_project_accepts(app, win, tmp_path):
    protocol = win.pvm.project.convention
    asset = dialogs.CreateAssetDialog(win, win.pvm)
    asset.name.setText("heroTank")
    assert _preview(asset) == "ADP_char_heroTank" and asset.create.isEnabled()
    asset.name.setText("HeroTank2")
    assert not asset.create.isEnabled()               # camelCase, in THE PROTOCOL
    task = dialogs.NewTaskDialog(win, "hero", "modeling", ["main"], default="",
                                 convention=protocol)
    task.name.setText("Review2")
    assert not task.create.isEnabled()

    project = Project.create(tmp_path / "FREE", "Free", "FRE")
    data = {rule: dict(values) for rule, values in project.convention.data.items()}
    data["names"]["case"] = "free"                    # "Letters and digits"
    core_convention.save(project, data)
    free = _window(app, project)
    asset = dialogs.CreateAssetDialog(free, free.pvm)
    asset.name.setText("HeroTank2")
    assert asset.create.isEnabled()                   # what Asset.create accepts too
    Asset.create(project, "char", "HeroTank2")
    asset.name.setText("hero tank")
    assert not asset.create.isEnabled()
    task = dialogs.NewTaskDialog(free, "hero", "modeling", ["main"], default="",
                                 convention=project.convention)
    task.name.setText("Review2")
    assert task.create.isEnabled()
    task.name.setText("main")
    assert not task.create.isEnabled()                # already there


# -- found by clicking everything -------------------------------------------------------------

def test_a_click_on_a_version_of_the_activity_list_selects_it(app, win):
    from escale.gui.inspector import TimelineEntry

    hero = win.pvm.assets[0]
    save_version(hero.entity, "modeling", "main", ".hip")
    hero.invalidate()
    versions = [v.version for v in hero.versions_for("modeling", "main")]
    assert len(versions) == 2
    win.select_entity(hero)
    win.inspector.tab = "activity"
    picked = []
    win.inspector.file_picked.connect(picked.append)
    for index in range(2):               # each line selects ITS version (it used to select none)
        win.nav = {"dept": "modeling", "task": "main"}
        win.sel = {"type": "file", "dept": "modeling", "task": "main",
                   "version": versions[-1]}
        win.render()
        _pump(app)
        entries = [e for e in win.inspector.findChildren(TimelineEntry)
                   if e.isVisibleTo(win)]
        assert len(entries) == 2
        entries[index].clicked.emit()
        assert win.sel["version"] == picked[-1]
        _pump(app)
    assert sorted(picked) == sorted(versions)


def test_the_search_field_of_production_filters_what_is_in_view(app, win):
    # it was shown, with its hotkeys, and connected to nothing
    from qtpy.QtTest import QTest
    from qtpy.QtWidgets import QLabel

    from escale.gui.browser import FileRow, FolderLine
    from escale.gui.widgets import EmptyState

    hero = win.pvm.assets[0]
    hero.entity.create_department("lookdev")
    save_version(hero.entity, "lookdev", "main", ".hip", comment="first shader pass",
                 user="j.doe")
    save_version(hero.entity, "lookdev", "main", ".hip", comment="tidy", user="a.rourke")
    hero.invalidate()
    win.select_entity(hero)
    win.set_page("production")
    _pump(app)
    box = win.browser.pathbar.search
    assert box.isVisibleTo(win)

    def lines(kind=FolderLine):
        return [next(lab.text() for lab in row.findChildren(QLabel) if lab.text())
                for row in win.browser.findChildren(kind) if row.isVisibleTo(win)]

    assert [n.lower() for n in lines()] == ["modeling", "lookdev"]
    win.focus_search()                                # "/" and Ctrl+K lead here
    QTest.keyClicks(box, "look")
    _pump(app)
    assert [n.lower() for n in lines()] == ["lookdev"]
    assert box.text() == "look"                       # the field is not redrawn under the typing
    box.setText("zzz")
    _pump(app)
    assert lines() == []
    said = [lab.text() for e in win.browser.findChildren(EmptyState)
            for lab in e.findChildren(QLabel)]
    assert any("Nothing here matches" in text and "zzz" in text for text in said)
    box.setText("MAIN")                               # a department is found by its task too
    _pump(app)
    assert [n.lower() for n in lines()] == ["modeling", "lookdev"]

    # the files of a task: by name, by note, by who saved them
    win._set_nav({"dept": "lookdev", "task": "main"})
    _pump(app)
    assert box.text() == ""                           # another folder starts unfiltered
    win.browser._open_groups.add(f"{hero.id}/lookdev/main/houdini")
    win.browser._older_open.add(f"{hero.id}/lookdev/main/houdini")
    win.render()
    _pump(app)
    assert len(win.browser.findChildren(FileRow)) == 2
    for typed, count in (("shader", 1), ("a.rourke", 1), ("v01.00", 2), ("nothing", 0)):
        box.setText(typed)
        _pump(app)
        assert len(win.browser.findChildren(FileRow)) == count, typed
    win.select_entity(win.pvm.shots[0])               # another shot: unfiltered again
    _pump(app)
    assert box.text() == "" and win.browser.query == ""


def test_the_frame_padding_of_the_project_is_what_houdini_writes(tmp_path):
    # Settings > General > Frame padding reached nothing but a variable: the
    # Houdini plugin always wrote four digits
    import sys

    from escale.core.plugin_store import repo_catalog

    sys.path.insert(0, str(repo_catalog() / "houdini" / "houdini" / "python"))
    from escale_houdini import library

    project = Project.create(tmp_path / "PAD", "Pad", "PAD")
    shot = Shot.create(project, 10, 10)
    assert library.frame_token(shot) == "$F4"
    assert library.write_name(shot, "bgeoFX", "bgeo.sc", frames=True).endswith(".$F4.bgeo.sc")
    assert library.render_output(shot, "beauty")["name"].endswith(".$F4.exr")
    project.config["frame_padding"] = 5
    assert library.frame_token(shot) == "$F5"
    assert library.write_name(shot, "bgeoFX", "bgeo.sc", frames=True).endswith(".$F5.bgeo.sc")
    assert library.write_name(shot, "usdFX", "usd", frames=True).endswith("_usdFX.usd")
    assert library.render_output(shot, "beauty")["name"].endswith(".$F5.exr")
    project.config["frame_padding"] = "many"           # a file edited by hand
    assert library.frame_token(shot) == "$F4"
