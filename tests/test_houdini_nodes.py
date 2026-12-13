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
    publish(shot, "usdFX", frames)                   # ESCALE names them by the rule: <shot>_usdFX_v001.0101.vdb
    result = library.resolve(project, library.entity_id(shot), "usdFX", "latest",
                             library.LOP_EXTENSIONS)
    assert result["file"].endswith("/sq0010_sh0010_usdFX_v001.$F4.vdb"), result["file"]
    assert result["sequence"] == {"name": "sq0010_sh0010_usdFX_v001.$F4.vdb", "first": 101,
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


def test_esc_write_rules(show, tmp_path):
    """The Houdini-free half of ESC_write: the format, the working name, and
    filing what was written as a publish."""
    project, hero, shot = show
    assert library.write_extension("usdLookdev") == "usd"
    assert library.write_extension("abcLayout") == "abc"
    assert library.write_extension("bgeoFX") == "bgeo.sc"
    assert library.write_extension("usdLookdev", "fbx") == "fbx"
    assert library.write_extension("anything", "auto", lop=True) == "usd"      # Solaris: USD
    for product, fmt, lop, match in (("maRigging", "auto", False, "Cannot tell the format"),
                                     ("usdLookdev", "abc", True, "cannot be written from Solaris"),
                                     ("usdLookdev", "exr", False, "cannot be written")):
        with pytest.raises(library.LibraryError, match=match):
            library.write_extension(product, fmt, lop)
    assert library.write_name(hero, "usdLookdev", "usd") == f"{hero.full_name}_usdLookdev.usd"
    assert library.write_name(hero, "bgeoFX", "bgeo.sc", frames=True) == \
        f"{hero.full_name}_bgeoFX.$F4.bgeo.sc"
    assert library.write_name(hero, "abcModeling", "abc", frames=True).endswith("abcModeling.abc")
    assert library.next_write(hero, "usdModeling") == "v01.003"
    assert library.next_write(hero, "usdModeling", "major") == "v02.001"

    work = tmp_path / "work"
    work.mkdir()
    written = work / library.write_name(hero, "usdLookdev", "usd")
    written.write_text("usd")
    result = library.publish_written(project, hero, "usdLookdev", [written],
                                     comment="first look", user="a.rourke", tag=True)
    info = result["info"]
    assert (info.version.text, info.comment, info.user, info.published) == \
        ("v01.001", "first look", "a.rourke", True)
    assert result["file"].startswith("$ESCALE_PROJECT/") and result["file"].endswith("_v001.usd")
    assert info.files[0].parent == hero.export_path() / "usdLookdev" / "v01"
    # a new product name is made on the way; a frame range comes back as $F
    frames = []
    for n in (1001, 1002, 1003):
        f = work / f"{shot.full_name}_bgeoDebris.{n}.bgeo.sc"
        f.write_text("g")
        frames.append(f)
    result = library.publish_written(project, shot, "bgeoDebris", frames)
    assert result["file"].endswith("_bgeoDebris_v001.$F4.bgeo.sc") and result["version"] == "v01.001"
    assert sorted(f.name for f in result["info"].files)[0].endswith("_bgeoDebris_v001.1001.bgeo.sc")
    with pytest.raises(library.LibraryError, match="Nothing was written"):
        library.publish_written(project, hero, "usdLookdev", [])


def test_the_write_is_for_the_scene_s_own_entity(show):
    project, hero, shot = show
    from escale.core.versioning import save_version

    scene = save_version(hero, "lookdev", "main", ".hip")
    assert library.scene_entity(project, "", scene).full_name == hero.full_name
    assert library.scene_entity(project, library.entity_id(shot), scene).full_name == \
        shot.full_name                                           # the node's Entity wins
    with pytest.raises(library.LibraryError, match="not inside an asset or shot"):
        library.scene_entity(project, "", project.root / "untitled.hip")
    assert "usdModeling" in library.write_products(hero)


class _FakeHou:
    """Just enough of Houdini's ``hou`` to run the node code as plain Python
    (it accepts everything, so it only catches our own mistakes)."""

    def __init__(self, scene):
        from unittest import mock

        self.module = mock.MagicMock(name="hou")
        self.module.Error = type("Error", (Exception,), {})
        self.module.OperationInterrupted = type("OperationInterrupted", (Exception,), {})
        self.module.hipFile.path.return_value = str(scene)
        self.module.isUIAvailable.return_value = False

    def __enter__(self):
        ours = ("escale_houdini.build", "escale_houdini.writer", "escale_houdini.importer",
                "escale_houdini.packages", "escale_houdini.menu")
        self._old = {name: sys.modules.get(name) for name in ("hou",) + ours}
        sys.modules["hou"] = self.module
        for name in ours:
            sys.modules.pop(name, None)
        return self

    def __exit__(self, *exc):
        for name, old in self._old.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old


class _FakeWriteNode:
    """An ESC_write node: its parameters, and inside nodes that 'write' by
    making the file the node asks for."""

    def __init__(self, lop=False, frames=(), **values):
        self.values = {"entity": "", "product": "", "format": "auto", "step": "minor",
                       "comment": "", "tag": 0, "trange": "current", "outfile": "",
                       "status": "", "result": "", **values}
        self.lop, self.frames, self.asked = lop, frames, []

    def evalParm(self, name):                    # noqa: N802 - Houdini's name
        return self.values[name]

    evalParmAsString = evalParm                  # noqa: N815

    def parm(self, name):
        from unittest import mock

        parm = mock.MagicMock()
        parm.set.side_effect = lambda value: self.values.__setitem__(name, value)
        return parm if name in self.values else None

    def node(self, name):
        from unittest import mock

        if not name:
            return None
        self.asked.append(name)
        inside = mock.MagicMock()

        def press():
            out = self.values["outfile"]
            for frame in (self.frames or (1,)):
                Path(out.replace("$F4", f"{frame:04d}")).write_text("data")
        inside.parm.return_value.pressButton.side_effect = press
        return inside


def test_esc_write_runs_end_to_end_without_houdini(show):
    """The button's whole path with a stand-in Houdini: context from the
    scene, the right inside node, and a real publish in the export folder."""
    project, hero, shot = show
    from escale.core.versioning import save_version

    scene = save_version(hero, "lookdev", "main", ".hip")
    with _FakeHou(scene) as fake:
        from escale_houdini import build, writer

        fake.module.lopNodeTypeCategory.return_value = "Lop"
        assert (build.IMPORT_TYPE, build.WRITE_TYPE) == ("ESC_import::1.0", "ESC_write::1.0")
        assert set(library.WRITE_SOP) <= set(build.SOP_WRITERS)        # every format has a node
        assert set(library.WRITE_LOP) <= set(build.LOP_WRITERS)
        assert {t for t, _l in build.SOP_FORMATS} == {"auto", *library.WRITE_SOP} - {"usda", "usdc"}
        assert len(build._write_parms(build.SOP_FORMATS)) > 10         # the interface builds

        node = _FakeWriteNode(product="usdLookdev", comment="from houdini", tag=1)
        node.type = lambda: type("T", (), {"category": lambda self: "Sop",
                                           "name": lambda self: "ESC_write"})()
        result = writer.write(node)
        assert node.asked == ["write_usd"] and result["version"] == "v01.001"
        assert node.values["outfile"] == "" and node.values["result"] == result["file"]
        assert (result["info"].comment, result["info"].published) == ("from houdini", True)
        assert result["info"].files[0].parent == hero.export_path() / "usdLookdev" / "v01"
        assert "next v01.002" in node.values["status"] and hero.full_name in node.values["status"]

        # another entity, one file per frame over a range
        node = _FakeWriteNode(product="bgeoDebris", trange="range", frames=(1001, 1002),
                              entity=library.entity_id(shot))
        node.type = lambda: type("T", (), {"category": lambda self: "Sop",
                                           "name": lambda self: "ESC_write"})()
        result = writer.write(node)
        assert node.asked == ["write_geometry"] and "$F4" in result["file"]
        assert len(result["info"].files) == 2

        # nothing chosen: said on the node, nothing written
        node = _FakeWriteNode()
        node.type = lambda: type("T", (), {"category": lambda self: "Sop",
                                           "name": lambda self: "ESC_write"})()
        assert writer.write(node) is None and node.asked == []
        assert writer.entity_menu(node)[0] == "" and library.entity_id(hero) in writer.entity_menu(node)
        assert "usdModeling" in writer.product_menu(node)
    assert "hou" not in sys.modules or sys.modules["hou"] is not fake.module


class _FakeParm:
    def __init__(self, values, name):
        self.values, self.name = values, name

    def set(self, value):
        self.values[self.name] = value

    def unexpandedString(self):                  # noqa: N802 - Houdini's name
        return str(self.values[self.name])


class _FakeNode:
    """A node with plain parameters and a type name."""

    def __init__(self, type_name, category="Lop", **values):
        self.values, self._type, self._category = values, type_name, category

    def type(self):
        node = self
        return type("T", (), {"name": lambda self: node._type,
                              "category": lambda self: node._category})()

    def evalParm(self, name):                    # noqa: N802
        return self.values[name]

    def parm(self, name):
        return _FakeParm(self.values, name) if name in self.values else None


def _package_node(kind="asset", **values):
    base = {"entity": "", "version": "publish", "product": "", "status": "", "file": "",
            "primpath": "/$OS", "autoupdate": 0}
    return _FakeNode(f"ESC_{kind}Package::1.0", **{**base, **values})


def test_package_rules_find_the_scene_s_own_package(show, tmp_path):
    project, hero, shot = show
    from escale.core.versioning import save_version

    src = tmp_path / f"{hero.full_name}_usdAssetPackage.usd"
    src.write_text("#usda 1.0")
    first = publish(hero, "usdAssetPackage", [src], comment="blocking")
    publish(hero, "usdAssetPackage", [src], comment="with the lookdev")
    set_published(hero, "usdAssetPackage", first.version, True)
    scene = save_version(hero, "lookdev", "main", ".hip")
    shot_scene = save_version(shot, "lighting", "main", ".hip")

    assert library.package_entity(project, "asset", "", scene).full_name == hero.full_name
    assert library.package_entity(project, "shot", "", shot_scene).full_name == shot.full_name
    # a lighting scene of a shot brings assets in by name
    assert library.package_entity(project, "asset", library.entity_id(hero),
                                  shot_scene).full_name == hero.full_name
    for kind, ident, where, match in (
            ("asset", "", shot_scene, "belongs to the shot .* pick the Asset"),
            ("shot", "", project.root / "x.hip", "is not inside a shot"),
            ("asset", library.entity_id(shot), scene, "is a shot: use ESC_shotPackage")):
        with pytest.raises(library.LibraryError, match=match):
            library.package_entity(project, kind, ident, where)

    result = library.resolve_package(project, "asset", "", scene)
    assert result["version"] == "v01.001" and result["label"].endswith("PUBLISH")   # the tag wins
    assert library.resolve_package(project, "asset", "", scene,
                                   rule="latest")["version"] == "v01.002"
    assert library.resolve_package(project, "asset", "", scene,
                                   rule="v01.002")["file"].endswith("_usdAssetPackage_v002.usd")
    with pytest.raises(library.LibraryError, match="has no usdShotPackage yet: build it with DERIVE"):
        library.resolve_package(project, "shot", "", shot_scene)
    assert library.package_versions(hero, "usdAssetPackage") == [
        ("v01.002", "v01.002 - with the lookdev"), ("v01.001", "v01.001 - PUBLISH - blocking")]
    assert library.package_versions(shot, "usdShotPackage") == []


def test_package_nodes_run_without_houdini(show, tmp_path):
    project, hero, shot = show
    from escale.core.versioning import save_version

    src = tmp_path / f"{hero.full_name}_usdAssetPackage.usd"
    src.write_text("#usda 1.0")
    publish(hero, "usdAssetPackage", [src])
    publish(hero, "usdAssetPackage", [src])
    scene = save_version(hero, "lookdev", "main", ".hip")
    with _FakeHou(scene) as fake:
        from escale_houdini import build, packages

        fake.module.lopNodeTypeCategory.return_value = "Lop"
        assert build.PACKAGE_NODES == {"asset": ("ESC_assetPackage::1.0", "ESC_assetPackage"),
                                       "shot": ("ESC_shotPackage::1.0", "ESC_shotPackage")}
        assert len(build._package_parms("asset")) > 6 and len(build._package_parms("shot")) > 6

        node = _package_node()                       # just put down: nothing chosen
        result = packages.update(node, quiet=True)
        assert result["version"] == "v01.002"        # no tag yet: the latest
        assert node.values["file"].startswith("$ESCALE_PROJECT/") and \
            node.values["file"].endswith("_usdAssetPackage_v002.usd")
        assert node.values["entity"] == ""           # still "the scene's own asset"
        assert node.values["primpath"] == f"/{hero.name}" and hero.full_name in node.values["status"]
        menu = packages.version_menu(node)
        assert menu[0::2] == ["publish", "latest", "v01.002", "v01.001"]
        assert packages.entity_menu(node)[0] == "" and \
            library.entity_id(hero) in packages.entity_menu(node)

        node.values["version"] = "v01.001"           # a version picked in the menu
        assert packages.update(node, quiet=True)["version"] == "v01.001"
        assert packages.loaded(node) is None         # a scene load changes nothing…
        node.values.update(version="latest", autoupdate=1)
        assert packages.loaded(node)["version"] == "v01.002"      # …unless asked to

        # the shot node in an asset's scene: said on the node, nothing read
        node = _package_node("shot")
        assert packages.kind_of(node) == "shot" and packages.update(node, quiet=True) is None
        assert "pick the Shot" in node.values["status"] and node.values["file"] == ""
        node.values["entity"] = library.entity_id(shot)
        assert packages.update(node, quiet=True) is None
        assert "has no usdShotPackage yet" in node.values["status"]


def test_the_menu_file_is_written_with_the_start_up_files(tmp_path):
    import xml.dom.minidom

    startup = package.write_startup(tmp_path / "hpath")
    text = (startup / package.MENU_FILE).read_text()
    doc = xml.dom.minidom.parseString(text)                       # valid XML
    labels = [n.firstChild.data for n in doc.getElementsByTagName("label")]
    assert labels == ["ESCALE", "Where am I?", "Save As in ESCALE...",
                      "Save Version - Minor Up", "Save Version - Major Up",
                      "Copy Render Output Path", "Reload Project Colours"]
    for action in ("where", "save_as", "minor", "major", "render_path", "colours"):
        assert f'_escale_menu.run("{action}")' in text
    assert "help_menu" in text and package.MARKER in text
    package.write_startup(tmp_path / "hpath")                     # repeatable


def test_where_am_i_ends_with_what_is_running():
    """The plugin Houdini runs is a copy: the last line of Where am I? says
    which ESCALE and which Houdini plugin, so an update that did not reach
    Houdini shows."""
    import escale

    line = library.versions_line()
    manifest = (Path(library.__file__).resolve().parents[3] / "plugin.yaml").read_text()
    plugin = line.rsplit(" ", 1)[-1]
    assert f"ESCALE {escale.__version__}" in line and f"version: {plugin}" in manifest


def test_where_am_i_says_the_scene_s_place(show, tmp_path):
    project, hero, shot = show
    from escale.core.versioning import save_version

    scene = save_version(hero, "lookdev", "main", ".hip")
    lines = library.where_lines(scene)
    text = "\n".join(lines)
    assert lines[0] == "ESCALE - where this scene is"
    assert f"Project     {project.name}" in text and f"Asset       {hero.full_name}" in text
    assert "Department  lookdev" in text and "Task        main" in text
    assert "Version     v01.001" in text
    assert "Shot        " in "\n".join(
        library.where_lines(save_version(shot, "lighting", "main", ".hip")))
    # outside any project; inside the project but in no asset
    outside = tmp_path / "elsewhere" / "test.hip"
    assert library.where_lines(outside)[0].startswith("ESCALE - You are not set in a project")
    assert library.where(outside)["set"] is False
    loose = project.root / "untitled.hip"
    assert "in no asset and no shot" in "\n".join(library.where_lines(loose))
    assert not library.where(loose)["set"]
    # the same lines for a window: no columns of spaces, the first line on its own
    said = library.where_message(lines + ["  Running     ESCALE 1 - Houdini plugin 2"])
    head, _blank, rest = said.partition("\n\n")
    assert head == "Where this scene is"
    assert rest.splitlines()[0].startswith(f"Project:  {project.name}   (")
    assert "Department:  lookdev" in rest and "Version:  v01.001" in rest
    assert rest.splitlines()[-1] == "Running:  ESCALE 1 - Houdini plugin 2"
    assert library.where_message(library.where_lines(outside)).startswith(
        "You are not set in a project")
    assert "This scene is in the project, but in no asset" in library.where_message(
        library.where_lines(loose))


def test_planning_a_scene_save(show):
    project, hero, shot = show
    from escale.core.versioning import save_version

    save_version(hero, "lookdev", "main", ".hip")
    plan = library.plan_scene(hero, "lookdev", "main", ".hip")
    assert plan["version"].text == "v01.002" and plan["name"].endswith("lookdev_main_v01.002.hip")
    assert not plan["path"].exists()                              # nothing is created
    assert library.plan_scene(hero, "lookdev", "main", ".hiplc", "major")["name"].endswith(
        "_v02.001.hiplc")
    assert library.plan_scene(hero, "rig", "blocking")["version"].text == "v01.001"   # a new place
    for dept, task, match in (("", "main", "Pick a department"), ("lookdev", "", "Pick a task"),
                              ("lookdev", "My Task", "camelCase"), ("look dev", "main", "")):
        with pytest.raises(library.LibraryError, match=match):
            library.plan_scene(hero, dept, task)
    have = dict(library.departments_for(hero))
    assert have["lookdev"] is True and False in have.values()     # the plan's others: new
    assert library.tasks_for(hero, "lookdev") == ["main"]
    assert library.tasks_for(hero, "rig") == ["main"]


def test_the_menu_saves_from_houdini_without_houdini(show, tmp_path, monkeypatch):
    """Where am I, Save As (the save itself) and version up, with a stand-in Houdini."""
    project, hero, shot = show
    outside = tmp_path / "desktop" / "blockout.hip"
    outside.parent.mkdir()
    outside.write_text("scene")
    with _FakeHou(outside) as fake:
        from escale_houdini import menu, startup

        monkeypatch.setattr(startup, "sync_project", lambda *a, **k: None)
        hou = fake.module
        hou.hipFile.isNewFile.return_value = False
        hou.licenseCategory.return_value = hou.licenseCategoryType.Commercial

        def save(file_name=None, **_k):
            Path(file_name).write_text("scene")
            hou.hipFile.path.return_value = str(file_name)
        hou.hipFile.save.side_effect = save

        assert menu.where()[0].startswith("ESCALE - You are not set in a project")
        hou.ui.displayMessage.assert_not_called()        # no interface (hython): no window
        assert menu.version_up("minor") is None          # not in a task yet: said, nothing saved
        assert not list(hero.path.rglob("*.hip"))

        # Save As: the scene from the desktop becomes a version of hero / lookdev / main
        result = menu._save(hero, "lookdev", "main", "minor", "from the desktop")
        saved = result["path"]
        assert saved.name == f"{hero.full_name}_lookdev_main_v01.001.hip" and saved.is_file()
        assert saved.parent == hero.scenefiles_path("lookdev", "main")
        from escale.core.versioning import list_versions
        only = list_versions(hero, "lookdev", "main")
        assert [(v.version.text, v.comment) for v in only] == [("v01.001", "from the desktop")]

        # now it is set: Where am I says so, and version up works from there
        assert f"Asset       {hero.full_name}" in "\n".join(menu.where())
        hou.isUIAvailable.return_value = True            # the comment is asked in a small box
        hou.ui.readInput.return_value = (0, "tweak")
        assert menu.version_up("minor")["version"] == "v01.002"
        assert list_versions(hero, "lookdev", "main")[-1].comment == "tweak"
        assert menu.version_up("major")["version"] == "v02.001"
        hou.ui.readInput.return_value = (1, "")           # Cancel: nothing saved
        assert menu.version_up("minor") is None
        assert [v.version.text for v in list_versions(hero, "lookdev", "main")] == [
            "v01.001", "v01.002", "v02.001"]
        menu.run("nonsense")                              # never raises into the menu
        # Where am I? opens a window: the console is not seen when Houdini was
        # started from ESCALE, and the menu line looked as if it did nothing
        hou.ui.displayMessage.reset_mock()
        menu.run("where")
        (text,), options = hou.ui.displayMessage.call_args
        assert options == {"title": "ESCALE"} and text.startswith("Where this scene is\n\n")
        assert f"Asset:  {hero.full_name}" in text and "Task:  main" in text
        assert "Version:  v02.001" in text and "Running:  ESCALE " in text

        # Copy Render Output Path: where the next render of the scene's asset goes,
        # named by the project's naming convention
        hou.ui.selectFromList.return_value = (0,)
        path = menu.render_path()
        asked = hou.ui.selectFromList.call_args
        assert asked.args[0][0] == "beauty" and "slapComp" in asked.args[0]
        assert path == (hero.path / "renders" / "beauty" / "v0001"
                        / f"{hero.full_name}_beauty_v0001.$F4.exr").as_posix()
        hou.ui.copyTextToClipboard.assert_called_with(path)
        hou.ui.selectFromList.return_value = ()           # Cancel
        assert menu.render_path() == ""
        menu.run("render_path")
