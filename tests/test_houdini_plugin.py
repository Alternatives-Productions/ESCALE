"""Tests for the Houdini plugin's Qt-free half (catalog/houdini/houdini_app.py).

The plugin is no longer built in: it lives in the repo's ``catalog/`` and
is downloaded from the Plugins page. Its module is loaded from there."""

import os
import stat
import sys

import pytest

from escale.core import plugins
from escale.core.entity import Asset
from escale.core.project import Project
from escale.core.versioning import list_versions, save_version
from escale.core.plugin_store import repo_catalog


def _load_houdini_app():
    import importlib.util

    path = repo_catalog() / "houdini" / "houdini_app.py"
    spec = importlib.util.spec_from_file_location("escale_catalog_houdini_app", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module          # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


hou_app = _load_houdini_app()

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="fake executables are shell scripts")


def _fake_install(root, version="21.0.512", with_hython=True, launcher="houdini"):
    """A folder that looks like an HFS: bin/houdini + bin/hython shell scripts."""
    hfs = root / f"hfs{version}"
    (hfs / "bin").mkdir(parents=True)
    exe = hfs / "bin" / launcher
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    if with_hython:
        # "hython make_scene.py DEST": write DEST with the license's extension
        hy = hfs / "bin" / "hython"
        hy.write_text('#!/bin/sh\ncase "$2" in *.hip) out="${2%.hip}.hipnc";; *) out="$2";; esac\n'
                      'printf "hip" > "$out"\necho "$out"\n')
        hy.chmod(hy.stat().st_mode | stat.S_IEXEC)
    return hfs


def test_parse_version():
    assert hou_app.parse_version("hfs21.0.512") == (21, 0, 512)
    assert hou_app.parse_version("Houdini 20.5.278") == (20, 5, 278)
    assert hou_app.parse_version("/opt/hfs21.0") == (21, 0)
    assert hou_app.parse_version("nothing") == ()


def test_find_installs_newest_first_and_user_setting_wins(tmp_path, monkeypatch):
    monkeypatch.delenv("HFS", raising=False)
    old = _fake_install(tmp_path, "19.5.640")
    new = _fake_install(tmp_path, "21.0.512")
    found = hou_app.find_installs("", extra_roots=[str(tmp_path / "hfs*")])
    assert [i.version for i in found] == [(21, 0, 512), (19, 5, 640)]
    assert all(i.source == "found" and i.ok for i in found)
    assert hou_app.pick(found).root == new.resolve()
    # the user's setting (root, bin or the exe itself) goes first
    for user_path in (old, old / "bin", old / "bin" / "houdini"):
        found = hou_app.find_installs(str(user_path), extra_roots=[str(tmp_path / "hfs*")])
        assert found[0].source == "setting" and found[0].root == old.resolve()
        assert len(found) == 2          # not listed twice


def test_hfs_env_is_found(tmp_path, monkeypatch):
    hfs = _fake_install(tmp_path, "20.5.278")
    monkeypatch.setenv("HFS", str(hfs))
    found = hou_app.find_installs("", extra_roots=[])
    assert [i.source for i in found] == ["env"]
    assert found[0].label == "Houdini 20.5.278"


def test_install_without_launcher_is_not_ok(tmp_path, monkeypatch):
    hfs = _fake_install(tmp_path, "21.0.1", launcher="hkey")   # not a launcher
    (found,) = hou_app.find_installs(str(hfs), extra_roots=[])
    assert not found.ok and found.hython is not None


def test_create_empty_scene_follows_license_extension(tmp_path):
    hfs = _fake_install(tmp_path, "21.0.512")
    (inst,) = hou_app.find_installs(str(hfs), extra_roots=[])
    written = hou_app.create_empty_scene(inst, tmp_path / "out" / "scene.hip")
    assert written.name == "scene.hipnc"          # Apprentice-style rename honoured
    assert written.read_text() == "hip"
    tmp = hou_app.new_scene_in_temp(inst)
    assert tmp.is_file() and tmp.suffix == ".hipnc"


def test_create_empty_scene_reports_failure(tmp_path):
    hfs = _fake_install(tmp_path, "21.0.512", with_hython=False)
    (inst,) = hou_app.find_installs(str(hfs), extra_roots=[])
    with pytest.raises(RuntimeError, match="no hython"):
        hou_app.create_empty_scene(inst, tmp_path / "scene.hip")


def test_scene_becomes_a_protocol_version(tmp_path):
    hfs = _fake_install(tmp_path, "21.0.512")
    (inst,) = hou_app.find_installs(str(hfs), extra_roots=[])
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    asset = Asset.create(project, "char", "hero")
    tmp = hou_app.new_scene_in_temp(inst)
    path = save_version(asset, "modeling", "main", tmp.suffix, source_path=tmp,
                        comment="empty scene", user="ann")
    assert path.name == "ADP_char_hero_modeling_main_v01.001.hipnc"
    (v,) = list_versions(asset, "modeling", "main")
    assert v.comment == "empty scene" and v.path.read_text() == "hip"


def _preset_tree(root):
    """A presetScenes folder like a real project's: categories, a root-level
    scene, and the noise the menu must ignore (backups, notes, dot-folders)."""
    presets = root / "00_pipeline" / "presetScenes"
    (presets / "OSM").mkdir(parents=True)
    (presets / "OSM" / "shotTemplateRenderman.hip").write_text("shot")
    (presets / "OSM" / "assetIngesterRenderman.hipnc").write_text("asset")
    (presets / "OSM" / "notes.txt").write_text("not a scene")
    (presets / "OSM" / "backup").mkdir()
    (presets / "OSM" / "backup" / "assetIngesterRenderman_bak1.hip").write_text("old")
    (presets / "Karma" / "deep").mkdir(parents=True)          # only a nested scene
    (presets / "Karma" / "deep" / "hidden.hip").write_text("x")
    (presets / "Empty").mkdir()
    (presets / ".git").mkdir()
    (presets / "quickStart.hiplc").write_text("root")
    return presets


def test_list_presets_reads_category_roots_only(tmp_path):
    presets = _preset_tree(tmp_path)
    found = hou_app.list_presets(presets)
    assert [(cat, [p.name for p in scenes]) for cat, scenes in found] == [
        ("", ["quickStart.hiplc"]),
        ("OSM", ["assetIngesterRenderman.hipnc", "shotTemplateRenderman.hip"]),
    ]
    assert hou_app.list_presets(tmp_path / "nowhere") == []
    assert hou_app.list_presets(presets / "Empty") == []             # no scene at all


def test_preset_becomes_a_protocol_version(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    presets = _preset_tree(project.root)
    assert presets == project.pipeline_dir / "presetScenes"
    asset = Asset.create(project, "char", "hero")
    preset = presets / "OSM" / "shotTemplateRenderman.hip"
    path = save_version(asset, "lookdev", "main", preset.suffix, source_path=preset,
                        comment="from preset shotTemplateRenderman", user="ann")
    assert path.name == "ADP_char_hero_lookdev_main_v01.001.hip"
    assert path.read_text() == "shot" and preset.read_text() == "shot"   # copied, not moved
    (v,) = list_versions(asset, "lookdev", "main")
    assert v.comment == "from preset shotTemplateRenderman"


def test_open_scene_launches_houdini(tmp_path):
    hfs = _fake_install(tmp_path, "21.0.512")
    (inst,) = hou_app.find_installs(str(hfs), extra_roots=[])
    scene = tmp_path / "x.hip"
    scene.write_text("hip")
    proc = hou_app.open_scene(inst, scene)
    assert proc.wait(timeout=10) == 0
    assert hou_app.is_scene("a.HIPNC") and not hou_app.is_scene("a.ma")


def test_in_a_console_houdini_is_started_through_the_helper(tmp_path, monkeypatch):
    """ESCALE in a console window: Houdini goes through the no-console
    helper, with the same variables and folder; a helper that could not
    start it is said, a slow one is not an error."""
    import subprocess

    from escale.core import osutil

    hfs = _fake_install(tmp_path, "21.0.512")
    (inst,) = hou_app.find_installs(str(hfs), extra_roots=[])
    scene = tmp_path / "x.hip"
    scene.write_text("hip")
    calls = []

    class _Helper:
        code = 0

        def __init__(self, cmd, **options):
            calls.append((cmd, options))

        def wait(self, timeout=None):
            if self.code is None:
                raise subprocess.TimeoutExpired("helper", timeout)
            return self.code

    monkeypatch.setattr(osutil, "apart", lambda cmd: ["pythonw.exe", "-c", "relay", *cmd])
    monkeypatch.setattr(hou_app.subprocess, "Popen", _Helper)
    hou_app.open_scene(inst, scene, env={"ESCALE_PROJECT": "here"})
    (cmd, options), = calls
    assert cmd == ["pythonw.exe", "-c", "relay", str(inst.houdini), str(scene)]
    assert options["env"]["ESCALE_PROJECT"] == "here" and options["cwd"] == str(tmp_path)
    _Helper.code = 1
    with pytest.raises(RuntimeError, match="cannot start"):
        hou_app.open_scene(inst, scene)
    _Helper.code = None                                  # still starting after the wait
    assert hou_app.open_scene(inst, scene) is not None
    # an ESCALE that has no helper yet (the plugin is a copy, it can be newer): as before
    monkeypatch.delattr(osutil, "apart")
    _Helper.code = 1
    hou_app.open_scene(inst, scene)
    assert calls[-1][0] == [str(inst.houdini), str(scene)]


def test_on_windows_houdini_is_told_to_open_its_own_console(tmp_path, monkeypatch):
    """ESCALE starts Houdini with its output sent nowhere; a Houdini started
    that way opens no console window, and what it prints is lost. Houdini's
    own variable asks for the window — on Windows, for the Houdini with an
    interface only, and never against what the computer already says."""
    hfs = _fake_install(tmp_path, "21.0.512")
    (inst,) = hou_app.find_installs(str(hfs), extra_roots=[])
    names = ("HOUDINI_WINDOW_CONSOLE", "HOUDINI_DISABLE_CONSOLE", "HOUDINI_TEXT_CONSOLE")
    for name in names:
        monkeypatch.delenv(name, raising=False)
    assert "HOUDINI_WINDOW_CONSOLE" not in hou_app._window_env(inst)      # Linux: nothing
    monkeypatch.setattr(sys, "platform", "win32")
    assert hou_app._window_env(inst)["HOUDINI_WINDOW_CONSOLE"] == "1"
    assert hou_app._window_env(inst)["HFS"] == str(inst.root)
    assert "HOUDINI_WINDOW_CONSOLE" not in hou_app._env(inst)             # hython: no window
    for name in names[1:]:                       # the computer says otherwise: left alone
        monkeypatch.setenv(name, "1")
        assert "HOUDINI_WINDOW_CONSOLE" not in hou_app._window_env(inst)
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOUDINI_WINDOW_CONSOLE", "0")                     # theirs is kept
    assert hou_app._window_env(inst)["HOUDINI_WINDOW_CONSOLE"] == "0"
    # and it is what the Houdini that is started gets
    monkeypatch.delenv("HOUDINI_WINDOW_CONSOLE")
    calls = []

    class _Started:
        def __init__(self, cmd, **options):
            calls.append(options)

    monkeypatch.setattr(hou_app.subprocess, "Popen", _Started)
    hou_app.start(inst, env={"ESCALE_PROJECT": "here"})
    assert calls[0]["env"]["HOUDINI_WINDOW_CONSOLE"] == "1"
    assert calls[0]["env"]["ESCALE_PROJECT"] == "here"


def test_plugin_folder_loads_as_a_package_with_siblings(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "s.yaml"))
    folder = tmp_path / "withhelper"
    folder.mkdir()
    (folder / "plugin.yaml").write_text("id: withhelper\nname: With helper\n")
    (folder / "helper.py").write_text("VALUE = 42\n")
    (folder / "plugin.py").write_text(
        "from . import helper\n\ndef create_page(window):\n    return helper.VALUE\n")
    (info,) = plugins.discover([tmp_path])
    module = plugins.load_module(info)
    assert module.create_page(None) == 42


def test_houdini_manifest_ships():
    found = {p.id: p for p in plugins.discover([repo_catalog()])}
    assert found["houdini"].ok and found["houdini"].order < found["macro"].order
    assert "houdini" not in {p.id for p in plugins.discover([plugins.builtin_dir()])}


# -- HDA folders and variables for the Houdini ESCALE starts ---------------------------------

def test_hda_folders_are_the_projects_then_the_users_and_only_real_ones(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    assert hou_app.hda_dirs(project, {}) == [] or all(d.is_dir() for d in hou_app.hda_dirs(project, {}))
    project_hda = project.pipeline_dir / hou_app.HDA_DIR
    project_hda.mkdir(parents=True, exist_ok=True)
    mine = tmp_path / "my_hdas"
    mine.mkdir()
    settings = {hou_app.HDA_SETTING: [str(mine), str(tmp_path / "gone"), str(mine), "  "]}
    assert hou_app.hda_dirs(project, settings) == [project_hda, mine]
    (mine / "tool.hdanc").write_text("x")
    (mine / "notes.txt").write_text("x")
    (project_hda / "ADP_sop_wheat.1.0.hda").write_text("x")
    assert [f.name for f in hou_app.hda_files([project_hda, mine])] == [
        "ADP_sop_wheat.1.0.hda", "tool.hdanc"]


def test_the_hda_search_path_is_added_to_never_replaced():
    sep = os.pathsep
    assert hou_app.otl_scan_path(["/proj/HDA", "/mine"]) == sep.join(["/proj/HDA", "/mine", "&"])
    kept = hou_app.otl_scan_path(["/mine"], f"/studio/otls{sep}&{sep}/mine")
    assert kept.split(sep) == ["/mine", "/studio/otls", "&"]       # what was there stays; & last


def test_a_houdini_started_from_escale_gets_variables_context_and_hda_folders(
        tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "s.yaml"))
    monkeypatch.setenv("HOUDINI_OTLSCAN_PATH", "/studio/otls")
    (info,) = [p for p in plugins.discover([repo_catalog()]) if p.id == "houdini"]
    plugin = plugins.load_module(info)
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    project.config["variables"] = {"STUDIO_LUTS": {"value": "$PROJECT_ROOT/luts"}}
    (project.pipeline_dir / "HDA").mkdir(parents=True, exist_ok=True)
    mine = tmp_path / "my_hdas"
    mine.mkdir()
    asset = Asset.create(project, "char", "hero")
    scene = save_version(asset, "modeling", "main", ".hip")
    window = SimpleNamespace(pvm=SimpleNamespace(project=project),
                             user_settings={"login": "me", "houdini_hda_dirs": [str(mine)]})
    env = plugin._scene_env(window, scene)
    assert env["ESCALE_ENTITY"] == asset.full_name and env["ESCALE_DEPARTMENT"] == "modeling"
    assert env["ESCALE_FPS"] == "24" and env["ESCALE_USER"] == "me"
    assert env["STUDIO_LUTS"] == f"{project.root}/luts"
    assert env["ESCALE_PROJECT"] == project.root.as_posix()     # the folder, not the name
    assert env["HOUDINI_OTLSCAN_PATH"].split(os.pathsep) == [
        (project.pipeline_dir / "HDA").as_posix(), mine.as_posix(), "/studio/otls", "&"]


# -- which Houdini is started (Core, FX…) and the launch menu ---------------------------

def _telling_install(root, launchers, version="21.0.512"):
    """A fake Houdini whose programs write, in ``<root>/started``, which one
    ran, with what, and the project it was given."""
    hfs = root / f"hfs{version}"
    (hfs / "bin").mkdir(parents=True)
    for name in launchers:
        exe = hfs / "bin" / name
        exe.write_text('#!/bin/sh\nprintf "%s|%s|%s" "$(basename "$0")" "$*" "$ESCALE_PROJECT" '
                       f'> "{root}/started"\n')
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return hfs


def _started(root, proc=None, wait=10.0):
    import time

    if proc is not None:
        proc.wait(timeout=wait)
    end = time.time() + wait
    while time.time() < end and not (root / "started").is_file():
        time.sleep(0.05)
    return (root / "started").read_text().split("|")


def test_the_product_chosen_is_the_program_started(tmp_path):
    hfs = _telling_install(tmp_path, ("houdini", "houdinicore", "hindie"))
    (inst,) = hou_app.find_installs(str(hfs), extra_roots=[])
    assert inst.products == ["auto", "core", "indie"]
    assert inst.launcher("core").name == "houdinicore"
    assert inst.launcher("auto").name == "houdini" and inst.houdini.name == "houdini"
    assert inst.launcher("fx") is None
    # what the settings may hold: anything unknown is "let Houdini choose"
    assert [hou_app.product_id(v) for v in ("FX", " core ", "", None, "maya")] == [
        "fx", "core", "auto", "auto", "auto"]
    scene = tmp_path / "x.hip"
    scene.write_text("hip")
    assert _started(tmp_path, hou_app.open_scene(inst, scene, product="core"))[:2] == [
        "houdinicore", str(scene)]
    # a product this Houdini does not have is said — never another one in its
    # place, which would take a license nobody asked for
    with pytest.raises(RuntimeError, match="no Houdini FX"):
        hou_app.open_scene(inst, scene, product="fx")
    # the older name of a product is found too (hescape = Core)
    old = _telling_install(tmp_path / "old", ("houdini", "hescape"), "17.5.460")
    (older,) = hou_app.find_installs(str(old), extra_roots=[])
    assert older.launcher("core").name == "hescape"


def test_the_products_of_the_settings_page_are_the_plugins():
    from escale.core import user_settings

    assert [key for key, _text in user_settings.HOUDINI_PRODUCTS] == list(hou_app.PRODUCTS)
    assert user_settings.defaults()["houdini_product"] == hou_app.AUTO


def _shell(tmp_path, project, **settings):
    """What the plugin sees of ESCALE's window, and what it said."""
    from types import SimpleNamespace

    said = []
    window = SimpleNamespace(
        pvm=SimpleNamespace(project=project), user_settings=dict(settings),
        toast=lambda text, **_: said.append(text),
        toast_error=lambda text: said.append("ERROR " + text),
        openers={}, launchers=[])
    window.register_opener = lambda exts, handler, label="": window.openers.update(
        {e: handler for e in exts})
    window.register_file_action = lambda *a, **k: None
    window.register_file_menu = lambda *a, **k: None
    window.register_launcher = lambda label, handler, detail=None: window.launchers.append(
        (label, handler, detail))
    window.said = said
    return window


def _houdini_plugin(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "cfg" / "s.yaml"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))               # Houdini's preferences
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))    # ESCALE's cache
    monkeypatch.delenv("HFS", raising=False)
    monkeypatch.delenv("HOUDINI_USER_PREF_DIR", raising=False)
    (tmp_path / "home").mkdir(exist_ok=True)
    (info,) = [p for p in plugins.discover([repo_catalog()]) if p.id == "houdini"]
    return plugins.load_module(info)


def test_the_launch_menu_starts_the_chosen_houdini_with_the_projects_setup(
        tmp_path, monkeypatch):
    plugin = _houdini_plugin(tmp_path, monkeypatch)
    hfs = _telling_install(tmp_path, ("houdini", "houdinicore"))
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    window = _shell(tmp_path, project, login="me", dcc={"houdini": str(hfs)},
                    houdini_product="core")
    plugin.activate(window)
    ((label, start, detail),) = window.launchers
    assert label == "Houdini" and detail() == "21.0.512 · Core"
    assert start() is True and window.said[-1] == "Starting Houdini 21.0.512 (Houdini Core)…"
    exe, args, given = _started(tmp_path)
    assert (exe, args) == ("houdinicore", "")                 # no scene: an empty session
    assert given == project.root.as_posix()                   # ...that knows its project
    assert "starts as Houdini Core" in plugin.status(window)

    # a scene opened by a double-click starts the same product
    (tmp_path / "started").unlink()
    scene = tmp_path / "x.hip"
    scene.write_text("hip")
    assert window.openers[".hip"](scene) is True
    assert _started(tmp_path)[:2] == ["houdinicore", str(scene)]

    # a product this Houdini does not have: said in red, nothing started
    (tmp_path / "started").unlink()
    window.user_settings["houdini_product"] = "fx"
    assert start() is False and window.said[-1].startswith("ERROR Houdini: ")
    assert "no Houdini FX" in window.said[-1] and "not in this install" in plugin.status(window)
    assert not (tmp_path / "started").exists()

    # nothing chosen: the plain houdini, as before
    window.user_settings.pop("houdini_product")
    assert detail() == "21.0.512" and start() is True
    assert _started(tmp_path)[0] == "houdini"


def test_an_older_escale_without_a_launch_menu_still_gets_the_plugin(tmp_path, monkeypatch):
    plugin = _houdini_plugin(tmp_path, monkeypatch)
    window = _shell(tmp_path, Project.create(tmp_path / "ADEPT", "ADEPT", "ADP"))
    del window.register_launcher
    plugin.activate(window)
    assert ".hip" in window.openers


def test_switching_the_plugin_off_takes_everything_out_of_houdini(tmp_path, monkeypatch):
    """What Houdini gets from ESCALE — the nodes, the ESCALE menu, the start-up
    files — all hangs on ONE file in Houdini's preferences. Off: it is gone,
    and nothing else of ESCALE is left inside Houdini's own folders."""
    plugin = _houdini_plugin(tmp_path, monkeypatch)
    hfs = _telling_install(tmp_path, ("houdini",))
    window = _shell(tmp_path, Project.create(tmp_path / "ADEPT", "ADEPT", "ADP"),
                    dcc={"houdini": str(hfs)})
    prefs = tmp_path / "home" / "houdini21.0"
    plugin.activate(window)
    assert [p.relative_to(prefs).as_posix() for p in prefs.rglob("*") if p.is_file()] == [
        "packages/escale.json"]
    plugin.deactivate(window)
    assert [p for p in prefs.rglob("*") if p.is_file()] == []
