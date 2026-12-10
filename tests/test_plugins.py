"""Tests for plugin discovery, switches and loading (escale.core.plugins)."""

import os

import pytest

from escale.core import plugins, user_settings
from escale.core.exceptions import PluginError


def _isolate(tmp_path, monkeypatch):
    """Point the user settings (and so the user plugins folder) at tmp."""
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "escale" / "settings.yaml"))
    monkeypatch.delenv(plugins.ENV_PATH, raising=False)
    return tmp_path / "escale" / "plugins"


def _write_plugin(folder, pid, name=None, extra_yaml="", code=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / plugins.MANIFEST).write_text(
        f"id: {pid}\nname: {name or pid}\n{extra_yaml}", encoding="utf-8")
    (folder / plugins.ENTRY).write_text(
        code if code is not None else
        "def create_page(window):\n    return ('page', window)\n",
        encoding="utf-8")
    return folder


# -- built-ins --------------------------------------------------------------

def test_builtin_plugins_ship_with_the_package():
    # only DERIVE and Variables ship inside; the rest is downloaded from the
    # Plugins page (the repo's catalog/ folder, a share, the GitHub release)
    found = {p.id: p for p in plugins.discover([plugins.builtin_dir()])}
    assert set(found) == {"derive", "variables"}
    for p in found.values():
        assert p.ok, p.error
        assert p.builtin
        assert p.name and p.icon and p.description and p.color
    # sidebar order: DERIVE, Variables
    ids = [p.id for p in plugins.discover([plugins.builtin_dir()])]
    assert ids.index("derive") < ids.index("variables")


def test_catalog_plugins_are_valid():
    from escale.core.plugin_store import repo_catalog

    found = {p.id: p for p in plugins.discover([repo_catalog()])}
    assert set(found) >= {"macro", "houdini"}
    for p in found.values():
        assert p.ok, p.error
        assert not p.builtin and p.color


def test_builtin_readme_exists():
    assert (plugins.builtin_dir() / plugins.README).exists()


# -- user folder --------------------------------------------------------------

def test_user_dir_sits_next_to_settings(tmp_path, monkeypatch):
    expected = _isolate(tmp_path, monkeypatch)
    assert plugins.user_dir() == expected
    assert user_settings.plugins_dir() == expected


def test_ensure_user_dir_creates_folder_with_readme(tmp_path, monkeypatch):
    expected = _isolate(tmp_path, monkeypatch)
    assert plugins.ensure_user_dir() == expected
    assert expected.is_dir()
    assert (expected / plugins.README).exists()
    # idempotent, and never overwrites an edited README
    (expected / plugins.README).write_text("mine", encoding="utf-8")
    assert plugins.ensure_user_dir() == expected
    assert (expected / plugins.README).read_text(encoding="utf-8") == "mine"


def test_search_dirs_honours_env_path(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    a, b = tmp_path / "a", tmp_path / "b"
    monkeypatch.setenv(plugins.ENV_PATH, os.pathsep.join([str(a), "", str(b)]))
    dirs = plugins.search_dirs()
    assert dirs[0] == plugins.builtin_dir()
    assert dirs[1] == plugins.user_dir()
    assert dirs[2:] == [a, b]


# -- discovery ----------------------------------------------------------------

def test_discover_reads_manifest_fields(tmp_path, monkeypatch):
    _write_plugin(tmp_path / "shotgrid", "shotgrid", "ShotGrid sync",
                  "icon: film\ndescription: Push statuses\nversion: 2.1\n"
                  "author: Studio\norder: 5\nenabled: false\ncolor: red\n"
                  "homepage: https://example.com\n")
    (found,) = plugins.discover([tmp_path])
    assert found.id == "shotgrid"
    assert found.name == "ShotGrid sync"
    assert found.icon == "film"
    assert found.description == "Push statuses"
    assert found.version == "2.1"
    assert found.author == "Studio"
    assert found.order == 5
    assert found.default_enabled is False
    assert found.color == ""                       # not #RRGGBB: ignored
    assert found.extra == {"homepage": "https://example.com"}
    assert found.builtin is False
    assert found.ok


def test_discover_sorts_by_order_then_name(tmp_path, monkeypatch):
    _write_plugin(tmp_path / "zeta", "zeta", extra_yaml="order: 1\n")
    _write_plugin(tmp_path / "alpha", "alpha", extra_yaml="order: 1\n")
    _write_plugin(tmp_path / "first", "first", extra_yaml="order: 0\n")
    _write_plugin(tmp_path / "late", "late")   # default order 100
    assert [p.id for p in plugins.discover([tmp_path])] == \
        ["first", "alpha", "zeta", "late"]


def test_discover_skips_non_plugin_and_hidden_folders(tmp_path, monkeypatch):
    (tmp_path / "just_a_folder").mkdir()
    _write_plugin(tmp_path / ".hidden", "hidden")
    _write_plugin(tmp_path / "_private", "private")
    _write_plugin(tmp_path / "real", "real")
    assert [p.id for p in plugins.discover([tmp_path])] == ["real"]


def test_later_folder_overrides_same_id(tmp_path, monkeypatch):
    low, high = tmp_path / "low", tmp_path / "high"
    _write_plugin(low / "macro", "macro", "Built-in macro")
    _write_plugin(high / "macro", "macro", "My macro")
    (found,) = plugins.discover([low, high])
    assert found.name == "My macro"
    assert found.path == high / "macro"


def test_missing_manifest_is_reported_not_raised(tmp_path, monkeypatch):
    folder = tmp_path / "nomanifest"
    folder.mkdir()
    (folder / plugins.ENTRY).write_text("def create_page(w): pass\n")
    (found,) = plugins.discover([tmp_path])
    assert not found.ok
    assert plugins.MANIFEST in found.error
    assert found.id == "nomanifest"


def test_bad_id_and_missing_entry_are_reported(tmp_path, monkeypatch):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / plugins.MANIFEST).write_text("id: Bad Id!\nname: x\n")
    (bad / plugins.ENTRY).write_text("")
    noentry = tmp_path / "noentry"
    noentry.mkdir()
    (noentry / plugins.MANIFEST).write_text("id: noentry\nname: x\n")
    found = {p.id: p for p in plugins.discover([tmp_path])}
    assert "invalid" in found["bad"].error
    assert plugins.ENTRY in found["noentry"].error


def test_broken_yaml_is_reported(tmp_path, monkeypatch):
    folder = tmp_path / "broken"
    folder.mkdir()
    (folder / plugins.MANIFEST).write_text("- just\n- a list\n")
    (folder / plugins.ENTRY).write_text("")
    (found,) = plugins.discover([tmp_path])
    assert "mapping" in found.error


# -- switches -----------------------------------------------------------------

def test_is_enabled_uses_user_switch_then_manifest_default(tmp_path, monkeypatch):
    _write_plugin(tmp_path / "on_by_default", "on_by_default")
    _write_plugin(tmp_path / "off_by_default", "off_by_default",
                  extra_yaml="enabled: false\n")
    found = {p.id: p for p in plugins.discover([tmp_path])}
    settings = user_settings.defaults()
    assert plugins.is_enabled(found["on_by_default"], settings) is True
    assert plugins.is_enabled(found["off_by_default"], settings) is False
    plugins.set_enabled(settings, "on_by_default", False)
    plugins.set_enabled(settings, "off_by_default", True)
    assert plugins.is_enabled(found["on_by_default"], settings) is False
    assert plugins.is_enabled(found["off_by_default"], settings) is True


def test_enabled_filters_broken_and_switched_off(tmp_path, monkeypatch):
    _write_plugin(tmp_path / "a", "a")
    _write_plugin(tmp_path / "b", "b")
    broken = tmp_path / "c"
    broken.mkdir()
    (broken / plugins.MANIFEST).write_text("id: c\nname: c\n")   # no plugin.py
    all_ = plugins.discover([tmp_path])
    settings = plugins.set_enabled(user_settings.defaults(), "b", False)
    assert [p.id for p in plugins.enabled(all_, settings)] == ["a"]


def test_switches_persist_in_user_settings(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    settings = user_settings.load()
    assert settings["plugins"] == {}
    plugins.set_enabled(settings, "macro", False)
    user_settings.save(settings)
    assert user_settings.load()["plugins"] == {"macro": False}


# -- loading ------------------------------------------------------------------

def test_load_module_runs_create_page(tmp_path, monkeypatch):
    _write_plugin(tmp_path / "hello", "hello")
    (found,) = plugins.discover([tmp_path])
    module = plugins.load_module(found)
    assert module.create_page("win") == ("page", "win")


def test_load_module_reports_syntax_error(tmp_path, monkeypatch):
    _write_plugin(tmp_path / "oops", "oops", code="def create_page(:\n")
    (found,) = plugins.discover([tmp_path])
    with pytest.raises(PluginError) as exc:
        plugins.load_module(found)
    assert "oops" in str(exc.value)
    assert "SyntaxError" in str(exc.value)


def test_load_module_requires_create_page_or_activate(tmp_path, monkeypatch):
    _write_plugin(tmp_path / "nofunc", "nofunc", code="X = 1\n")
    (found,) = plugins.discover([tmp_path])
    with pytest.raises(PluginError, match="create_page"):
        plugins.load_module(found)


def test_load_module_accepts_a_plugin_without_page(tmp_path, monkeypatch):
    """A hooks-only plugin (like Houdini) has activate() and no page."""
    _write_plugin(tmp_path / "hooks", "hooks",
                  code="def activate(window):\n    window.append('hooked')\n")
    (found,) = plugins.discover([tmp_path])
    module = plugins.load_module(found)
    assert not hasattr(module, "create_page")
    seen = []
    module.activate(seen)
    assert seen == ["hooked"]


def test_load_module_refuses_broken_manifest(tmp_path, monkeypatch):
    folder = tmp_path / "nomanifest"
    folder.mkdir()
    (folder / plugins.ENTRY).write_text("def create_page(w): pass\n")
    (found,) = plugins.discover([tmp_path])
    with pytest.raises(PluginError):
        plugins.load_module(found)


def test_an_updated_plugin_reads_its_helper_files_again(tmp_path):
    """After an update, plugin.py was the new one and what it imports from
    its own folder the old one (Python keeps a file it has read) until
    ESCALE was restarted."""
    import sys

    from escale.core import plugins as core_plugins

    folder = tmp_path / "demo"
    folder.mkdir()
    (folder / "plugin.yaml").write_text("id: demo\nname: Demo\nversion: 0.1.0\n")
    (folder / "helper.py").write_text("WORD = 'old'\n")
    (folder / "plugin.py").write_text(
        "from . import helper\n\ndef activate(window):\n    return helper.WORD\n")
    info = next(p for p in core_plugins.discover([tmp_path]) if p.id == "demo")
    assert core_plugins.load_module(info).activate(None) == "old"
    (folder / "helper.py").write_text("WORD = 'new, and longer'\n")
    assert core_plugins.load_module(info).activate(None) == "old"      # the file kept in memory
    core_plugins.forget_modules("demo")
    assert core_plugins.load_module(info).activate(None) == "new, and longer"
    core_plugins.forget_modules("demo")
    sys.modules.pop("escale_plugin_demo", None)
