"""The Houdini plugin's colour half (catalog/houdini/houdini/python/
escale_houdini/color.py, and the step of ``startup.py`` that calls it):
Houdini is put on the project's colour configuration from the inside —
the OpenColorIO variables, then Houdini reads its configuration again.
No Houdini here: a small stand-in for ``hou`` and for ``PyOpenColorIO``."""

import os
import sys
import types

import pytest

from escale.core import color as core_color
from escale.core.entity import Asset
from escale.core.plugin_store import repo_catalog
from escale.core.project import Project
from escale.core.versioning import save_version

PLUGIN = repo_catalog() / "houdini"
sys.path.insert(0, str(PLUGIN / "houdini" / "python"))

from escale_houdini import color, startup  # noqa: E402

CG = "ocio://cg-config-v1.0.0_aces-v1.3_ocio-v2.1"
CG_NAME = "cg-config-v1.0.0_aces-v1.3_ocio-v2.1"
SHIPPED = "/opt/hfs/packages/ocio/houdini-config.ocio"      # what Houdini starts on


def _fake_hou(scene="", refuses=False):
    """Houdini as far as colour goes: its own environment, the configuration
    it is on (the one ``$OCIO`` named the last time it read it — or always
    its own, when it *refuses*), and how many times it read it."""
    hou = types.ModuleType("hou")
    hou.env, hou.reloads = {}, []

    class Color:
        @staticmethod
        def reloadOCIO():                                    # noqa: N802 - Houdini's name
            hou.reloads.append(os.environ.get("OCIO", ""))

        @staticmethod
        def ocio_configPath():                               # noqa: N802
            if refuses or not hou.reloads:
                return SHIPPED
            return hou.reloads[-1]

    hou.Color = Color
    hou.getenv = lambda name, default=None: hou.env.get(name, default)
    hou.putenv = lambda name, value: hou.env.__setitem__(name, value)
    hou.unsetenv = lambda name: hou.env.pop(name, None)
    hou.hscript = lambda command: ("", "")
    hou.isUIAvailable = lambda: False
    hou.hipFile = types.SimpleNamespace(path=lambda: str(scene),
                                        addEventCallback=lambda callback: None)
    hou.hipFile.isNewFile = lambda: not hou.hipFile.path()
    hou.hipFileEventType = types.SimpleNamespace(AfterLoad="AfterLoad")
    hou.hda = types.SimpleNamespace(loadedFiles=lambda: (), installFile=lambda *a, **k: None)
    return hou


def _fake_ocio(known=(CG_NAME,)):
    """OpenColorIO as far as a built-in configuration goes."""
    module = types.ModuleType("PyOpenColorIO")

    class Config:
        def __init__(self, name):
            self.name = name

        @staticmethod
        def CreateFromFile(value):                           # noqa: N802 - OpenColorIO's name
            name = value[len("ocio://"):]
            if name not in known:
                raise RuntimeError(f"no such built-in config: {name}")
            return Config(name)

        CreateFromBuiltinConfig = CreateFromFile             # noqa: N815

        def serialize(self):
            return f"ocio_profile_version: 2.1\nname: {self.name}\n"

        def getName(self):                                   # noqa: N802
            return self.name

    module.Config = Config
    return module


def _forget_menu():
    """``menu`` keeps the ``hou`` it was imported with: it must not be
    handed to another test (nor found again as the package's attribute)."""
    import escale_houdini

    sys.modules.pop("escale_houdini.menu", None)
    if hasattr(escale_houdini, "menu"):
        delattr(escale_houdini, "menu")


@pytest.fixture
def houdini(tmp_path, monkeypatch):
    """A Houdini that started on its own configuration, with OpenColorIO's
    Python; everything the code puts in the environment is taken back."""
    before = dict(os.environ)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    for name in color.VARIABLES + ("ESCALE_PROJECT",):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OCIO", SHIPPED)
    hou = _fake_hou()
    hou.env["OCIO"] = SHIPPED
    monkeypatch.setitem(sys.modules, "hou", hou)
    monkeypatch.setitem(sys.modules, "PyOpenColorIO", _fake_ocio())
    _forget_menu()
    monkeypatch.setitem(color._state, "before", None)
    monkeypatch.setitem(startup._state, "said", set())
    yield hou
    _forget_menu()
    for name in set(os.environ) - set(before):
        del os.environ[name]
    os.environ.update(before)


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def studio(project):
    folder = project.pipeline_dir / "OCIO"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "config.ocio"
    path.write_text("ocio_profile_version: 2.1\nname: studio\n")
    return path


def test_houdini_is_put_on_the_config_and_reads_it_again(houdini, studio):
    """The variable alone changes nothing in a Houdini that is running: it
    is set where Houdini shows it AND where OpenColorIO reads it, then
    Houdini is asked to read its configuration again — once."""
    asked = {"OCIO": studio.as_posix(), "OCIO_ACTIVE_DISPLAYS": "sRGB - Display:Rec.709"}
    note = color.apply(asked)
    assert os.environ["OCIO"] == houdini.env["OCIO"] == studio.as_posix()
    assert os.environ["OCIO_ACTIVE_DISPLAYS"] == houdini.env["OCIO_ACTIVE_DISPLAYS"] \
        == "sRGB - Display:Rec.709"
    assert houdini.reloads == [studio.as_posix()]
    assert note == f"colour configuration: {studio.as_posix()}"
    # already on it: left alone, nothing said
    steps = []
    assert color.apply(asked, guard=steps.append) == "" and len(houdini.reloads) == 1
    assert steps == []
    # the step is written down while Houdini reads, and taken back after
    color.apply(asked, force=True, guard=steps.append)
    assert steps == ["reading the project's colour configuration", ""]
    houdini.reloads.pop()
    # asked by hand (the menu): read again even so
    assert color.apply(asked, force=True) == note and len(houdini.reloads) == 2


def test_a_variable_only_half_set_is_set_again(houdini, studio):
    """What Houdini shows and what OpenColorIO reads can differ (a package
    read after Python started): both must hold the project's."""
    os.environ["OCIO"] = studio.as_posix()                   # OpenColorIO's side only
    assert color.apply({"OCIO": studio.as_posix()})
    assert houdini.env["OCIO"] == studio.as_posix() and len(houdini.reloads) == 1


def test_a_built_in_config_is_given_as_a_file(houdini, tmp_path):
    """``ocio://…`` is a name: this Houdini's own OpenColorIO writes it as a
    file in ESCALE's cache, and Houdini is given the file."""
    path = color.cache_dir() / f"{CG_NAME}.ocio"
    assert color.as_file(CG) == path.as_posix()
    assert f"name: {CG_NAME}" in path.read_text()
    stamp = path.stat().st_mtime_ns
    assert color.as_file(CG) == path.as_posix() and path.stat().st_mtime_ns == stamp
    assert not list(path.parent.glob("*.new"))               # nothing half-written left
    # a file, and a name this OpenColorIO does not know, come back as they are
    assert color.as_file("/studio/config.ocio") == "/studio/config.ocio"
    assert color.as_file("ocio://cg-config-latest") == "ocio://cg-config-latest"
    note = color.apply({"OCIO": CG})
    assert os.environ["OCIO"] == path.as_posix() and houdini.reloads == [path.as_posix()]
    assert note == f"colour configuration: {path.as_posix()}"


def test_without_opencolorio_s_python_the_name_is_given(houdini, monkeypatch):
    monkeypatch.setitem(sys.modules, "PyOpenColorIO", None)   # the import fails
    assert color.as_file(CG) == CG
    note = color.apply({"OCIO": CG})
    assert os.environ["OCIO"] == CG and houdini.reloads == [CG]
    assert note.startswith(f"colour configuration asked by its name: {CG}")


def test_a_houdini_that_keeps_its_own_is_said(houdini, studio, monkeypatch):
    refusing = _fake_hou(refuses=True)
    monkeypatch.setitem(sys.modules, "hou", refusing)
    note = color.apply({"OCIO": studio.as_posix()})
    assert "NOT taken by Houdini" in note and SHIPPED in note and studio.as_posix() in note


def test_a_project_that_asks_for_nothing_gives_houdini_its_own_back(houdini, studio):
    color.apply({"OCIO": studio.as_posix(), "OCIO_ACTIVE_VIEWS": "Raw"})
    note = color.apply({})
    assert os.environ["OCIO"] == houdini.env["OCIO"] == SHIPPED
    assert "OCIO_ACTIVE_VIEWS" not in os.environ and "OCIO_ACTIVE_VIEWS" not in houdini.env
    assert houdini.reloads[-1] == SHIPPED
    assert note == ("colour configuration: Houdini's own (the project asks for none)"
                    f" - {SHIPPED}")
    assert color.apply({}) == ""                             # and then left alone


def test_two_ways_of_writing_one_file(tmp_path):
    path = tmp_path / "config.ocio"
    path.write_text("x")
    assert color.same(str(path), path.as_posix())
    assert color.same(str(tmp_path / "." / "config.ocio"), str(path))
    assert not color.same(str(path), str(tmp_path / "other.ocio"))
    assert color.same("", "") and not color.same("", str(path))


# -- the start-up step ------------------------------------------------------------------

def test_opening_a_scene_puts_houdini_on_its_project_s_colours(houdini, project, monkeypatch):
    """A scene opened by hand, in a Houdini started outside ESCALE: the
    project's ACES configuration is forced, with its display and view."""
    core_color.set_choice(project, "builtin:aces_cg", "sRGB - Display", "ACES 1.0 - SDR Video")
    hero = Asset.create(project, "char", "hero")
    scene = save_version(hero, "lookdev", "main", ".hip")
    houdini.hipFile.path = lambda: str(scene)
    startup.sync_project()
    path = (color.cache_dir() / f"{CG_NAME}.ocio").as_posix()
    assert os.environ["OCIO"] == houdini.env["OCIO"] == path
    assert os.environ["OCIO_ACTIVE_DISPLAYS"] == "sRGB - Display"
    assert os.environ["OCIO_ACTIVE_VIEWS"] == "ACES 1.0 - SDR Video"
    assert houdini.reloads == [path]                         # read again, once
    assert os.environ["ESCALE_FPS"]                          # the other variables as before
    startup.sync_project("AfterLoad")                        # the same scene again: nothing
    assert houdini.reloads == [path]
    assert startup.colour_line() == f"  Colour      {path} (the project's)"
    # the choice is changed in ESCALE while Houdini is open: the next scene
    # opened, or the menu's Reload Project Colours, follows it
    core_color.set_choice(project, core_color.SOFTWARE)
    assert "NOT the project's" not in startup.colour_line()
    assert "Houdini's own" in startup.sync_colour(project.root, force=True)
    assert os.environ["OCIO"] == SHIPPED and "OCIO_ACTIVE_VIEWS" not in os.environ


def test_a_houdini_started_for_a_project_with_no_scene(houdini, project, studio):
    """Started from ESCALE's launch menu: no scene, ``$ESCALE_PROJECT`` set.
    A package of Houdini put its own configuration back in ``$OCIO`` — the
    project's is forced all the same."""
    core_color.set_choice(project, core_color.file_id(project, studio))
    os.environ["ESCALE_PROJECT"] = houdini.env["ESCALE_PROJECT"] = project.root.as_posix()
    startup.sync_project()
    assert os.environ["OCIO"] == studio.as_posix() and houdini.reloads == [studio.as_posix()]


def test_outside_any_project_houdini_is_left_alone(houdini, project, studio, monkeypatch):
    core_color.set_choice(project, core_color.file_id(project, studio))
    # the project's variables cannot be read (an error was said): not "it asks for none"
    monkeypatch.setattr(startup, "_pipeline_variables", lambda root: {})
    assert startup.sync_colour(project.root) == "" and houdini.reloads == []
    monkeypatch.setattr(startup, "_project_at", lambda root: None)
    assert startup.sync_colour(None) == "" and startup.colour_line() == ""
    assert houdini.reloads == [] and os.environ["OCIO"] == SHIPPED


def test_the_menu_reloads_and_where_am_i_says_the_colours(houdini, project, studio):
    core_color.set_choice(project, core_color.file_id(project, studio))
    scene = save_version(Asset.create(project, "char", "hero"), "lookdev", "main", ".hip")
    houdini.hipFile.path = lambda: str(scene)
    from escale_houdini import menu

    assert f"NOT the project's ({studio.as_posix()})" in "\n".join(menu.where())
    menu.run("colours")
    assert houdini.reloads == [studio.as_posix()]
    lines = menu.where()
    assert f"  Colour      {studio.as_posix()} (the project's)" in lines
    assert lines[-1].startswith("  Running     ESCALE ")     # the versions stay last
