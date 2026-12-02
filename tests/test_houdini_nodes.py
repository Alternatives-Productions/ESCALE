"""Tests for the Houdini plugin's nodes half (catalog/houdini): the package
file ESCALE writes into Houdini's preferences, and the library the ESCALE
Importer browses. Nothing here needs Houdini — the parts that do
(``build``, ``importer``, ``startup``) are only checked for syntax."""

import importlib.util
import json
import py_compile
import sys
from pathlib import Path

import pytest

from escale.core.entity import Asset, Shot
from escale.core.plugin_store import repo_catalog
from escale.core.project import Project
from escale.core.publish import publish, set_published

PLUGIN = repo_catalog() / "houdini"
sys.path.insert(0, str(PLUGIN / "houdini" / "python"))

from escale_houdini import library  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(f"escale_catalog_{name}", PLUGIN / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


package = _load("houdini_package")


# -- the package file -----------------------------------------------------------

def test_package_is_written_in_every_pref_folder(tmp_path):
    prefs = tmp_path / "home"
    (prefs / "houdini20.5").mkdir(parents=True)
    (prefs / "houdini_not_a_pref").mkdir()
    startup = tmp_path / "cache" / "hpath"
    written = package.install([(21, 0, 512)], parent=prefs, env={}, startup=startup)
    assert sorted(p.parent.parent.name for p in written) == ["houdini20.5", "houdini21.0"]
    data = json.loads(written[0].read_text())
    env = {k: v for entry in data["env"] for k, v in entry.items()}
    assert env["ESCALE_ROOT"] == package.escale_root().as_posix()
    assert env["ESCALE_HOUDINI"] == (PLUGIN / "houdini").as_posix()
    assert env["HOUDINI_PATH"] == {"value": startup.as_posix(), "method": "append"}
    assert "\\" not in written[0].read_text()
    # one start-up pair per Python version, each a valid script
    for name in ("pythonrc.py", "ready.py", "uiready.py"):
        stub = startup / "python3.11libs" / name
        assert "escale_houdini" in stub.read_text()
        py_compile.compile(str(stub), doraise=True)
    assert (startup / "python3.9libs" / "ready.py").is_file()


def test_package_install_is_repeatable_and_removable(tmp_path):
    prefs = tmp_path / "home"
    (prefs / "houdini21.0").mkdir(parents=True)
    startup = tmp_path / "hpath"
    (first,) = package.install(parent=prefs, env={}, startup=startup)
    stamp = first.stat().st_mtime_ns
    (again,) = package.install(parent=prefs, env={}, startup=startup)
    assert again == first and again.stat().st_mtime_ns == stamp      # not rewritten
    assert package.installed(parent=prefs, env={}) == [first]
    assert package.uninstall(parent=prefs, env={}) == [first]
    assert not first.exists() and package.installed(parent=prefs, env={}) == []


def test_package_never_touches_a_file_that_is_not_ours(tmp_path):
    prefs = tmp_path / "home"
    theirs = prefs / "houdini21.0" / "packages" / package.PACKAGE_NAME
    theirs.parent.mkdir(parents=True)
    theirs.write_text('{"env": []}')
    assert package.install(parent=prefs, env={}, startup=tmp_path / "h") == []
    assert package.uninstall(parent=prefs, env={}) == []
    assert theirs.read_text() == '{"env": []}'


def test_pref_dir_from_environment(tmp_path):
    custom = tmp_path / "prefs"
    found = package.pref_dirs(parent=tmp_path / "none",
                              env={"HOUDINI_USER_PREF_DIR": str(custom)})
    assert found == [custom]
    assert package.pref_dirs(parent=tmp_path / "none",
                             env={"HOUDINI_USER_PREF_DIR": "/x/houdini__HVER__"}) == []


# -- the library ------------------------------------------------------------------

@pytest.fixture
def show(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    hero = Asset.create(project, "char", "hero")
    Asset.create(project, "prop", "sword")
    shot = Shot.create(project, 10, 10)
    src = tmp_path / "src"
    src.mkdir()
    for name in ("hero.usd", "hero.abc", "notes.txt", "cam.abc"):
        (src / name).write_text("x")
    publish(hero, "usdModeling", [src / "hero.usd"], comment="first")
    publish(hero, "usdModeling", [src / "hero.usd"], comment="second")
    publish(hero, "abcModeling", [src / "hero.abc"])
    publish(hero, "maRigging", [src / "notes.txt"])
    publish(shot, "abcCamera", [src / "cam.abc"])
    return project, hero, shot


def test_entities_are_grouped_and_ids_round_trip(show):
    project, hero, shot = show
    groups = dict(library.entities(project, "asset"))
    assert [a.name for members in groups.values() for a in members] == ["hero", "sword"]
    assert [s.full_name for _, members in library.entities(project, "shot")
            for s in members] == [shot.full_name]
    for entity in (hero, shot):
        ident = library.entity_id(entity)
        assert "\\" not in ident
        back = library.entity_from_id(project, ident)
        assert back.full_name == entity.full_name
        assert library.kind_of(back) == library.kind_of(entity)
    with pytest.raises(library.LibraryError, match="Browse"):
        library.entity_from_id(project, "")
    with pytest.raises(library.LibraryError, match="Not in project"):
        library.entity_from_id(project, "nowhere/at_all")


def test_products_only_list_what_the_node_can_read(show):
    _, hero, _ = show
    names = [n for n, _ in library.products(hero, library.SOP_EXTENSIONS)]
    assert names == ["abcModeling", "usdModeling"]               # no maRigging (.txt)
    assert [n for n, _ in library.products(hero)] == ["abcModeling", "maRigging", "usdModeling"]
    (_, infos), = [p for p in library.products(hero, library.LOP_EXTENSIONS)
                   if p[0] == "usdModeling"]
    assert [i.version.text for i in infos] == ["v01.002", "v01.001"]   # newest first


def test_rules_publish_first_then_latest(show):
    _, hero, _ = show
    info, note = library.pick_publish(hero, "usdModeling", "publish")
    assert info.version.text == "v01.002" and "no PUBLISH tag" in note
    set_published(hero, "usdModeling", "v01.001")
    info, note = library.pick_publish(hero, "usdModeling", "publish")
    assert info.version.text == "v01.001" and note == ""
    assert library.pick_publish(hero, "usdModeling", "latest")[0].version.text == "v01.002"
    assert library.pick_publish(hero, "usdModeling", "v01.002")[0].version.text == "v01.002"
    for rule, match in (("v09.001", "no version"), ("soon", "publish, latest or like")):
        with pytest.raises(library.LibraryError, match=match):
            library.pick_publish(hero, "usdModeling", rule)
    with pytest.raises(library.LibraryError, match="no publish of usdLookdev"):
        library.pick_publish(hero, "usdLookdev", "publish")


def test_resolve_stores_a_portable_path(show):
    project, hero, _ = show
    result = library.resolve(project, library.entity_id(hero), "usdModeling",
                             "latest", library.LOP_EXTENSIONS)
    assert result["file"].startswith("$ESCALE_PROJECT/") and result["file"].endswith(".usd")
    assert library.expand(result["file"], project.root) == result["path"]
    assert result["path"].is_file()
    assert result["label"] == f"{hero.full_name} · usdModeling · v01.002"
    with pytest.raises(library.LibraryError, match="no file this node can read"):
        library.resolve(project, library.entity_id(hero), "maRigging", "latest",
                        library.SOP_EXTENSIONS)
    assert library.contract("/elsewhere/a.usd", project.root) == "/elsewhere/a.usd"


def test_project_is_found_from_env_then_scene(show, tmp_path, monkeypatch):
    project, hero, _ = show
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "none.yaml"))
    scene = hero.path / "modeling" / "main" / "scene.hip"
    assert library.project_root_of(scene) == project.root
    assert library.project_root_of(tmp_path / "src" / "x.hip") is None
    assert library.find_project(str(scene), env={}).root == project.root
    assert library.find_project("", env={"ESCALE_PROJECT": str(project.root)}).name == "ADEPT"
    assert library.find_project("", env={}) is None


def test_houdini_side_files_compile():
    for f in sorted((PLUGIN / "houdini" / "python" / "escale_houdini").glob("*.py")):
        py_compile.compile(str(f), doraise=True)
    for name in ("plugin.py", "houdini_app.py", "houdini_package.py"):
        py_compile.compile(str(PLUGIN / name), doraise=True)


def test_startup_stays_off_after_a_start_that_died(tmp_path, monkeypatch):
    """A hard crash leaves the step's note behind; the next start must skip
    ESCALE (before touching Houdini) until the note is removed."""
    from escale_houdini import startup

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert startup.state_file() == str(package.startup_state())
    assert startup.interrupted() == ""
    startup._mark("ready: loading the ESCALE nodes")
    assert startup.interrupted() == "ready: loading the ESCALE nodes"
    startup.run("ready")                    # returns: no ``hou`` import attempted
    assert startup.interrupted()            # still off
    package.clear_startup_state()           # what switching the plugin on does
    assert startup.interrupted() == ""


def test_a_cache_written_one_file_per_frame_is_read_as_a_sequence(show, tmp_path):
    project, hero, shot = show
    src = tmp_path / "frames"
    src.mkdir()
    frames = [src / f"smoke.{n:04d}.vdb" for n in (101, 102, 103)]
    for f in frames:
        f.write_text("v")
    publish(shot, "usdFX", frames)                   # ESCALE names them smoke.0101_v001.vdb
    result = library.resolve(project, library.entity_id(shot), "usdFX", "latest",
                             library.LOP_EXTENSIONS)
    assert result["file"].endswith("/smoke.$F4_v001.vdb"), result["file"]
    assert result["sequence"] == {"name": "smoke.$F4_v001.vdb", "first": 101,
                                  "last": 103, "count": 3}
    assert result["path"].is_file() and result["label"].endswith("frames 101-103")
    # the frame is found wherever it sits; a version shared by all is not a frame
    files = [Path(f"/x/fire_v003.{n}.bgeo.sc") for n in (9, 10, 11)]
    assert library.sequence_of(files[0], files)["name"] == "fire_v003.$F.bgeo.sc"
    # one file, files of another kind, or files differing by more than a number: no sequence
    assert library.sequence_of(Path("/x/a_v003.vdb"), [Path("/x/a_v003.vdb")]) is None
    assert library.sequence_of(Path("/x/l1_v003.usd"), [Path("/x/l1_v003.usd"),
                                                        Path("/x/l2_v003.usd")]) is None
    assert library.sequence_of(Path("/x/a1_b1.vdb"), [Path("/x/a1_b1.vdb"),
                                                      Path("/x/a2_b2.vdb")]) is None
    single = library.resolve(project, library.entity_id(hero), "abcModeling", "latest",
                             library.SOP_EXTENSIONS)
    assert single["sequence"] is None and "$F" not in single["file"]
