"""Tests for Asset and Shot entities."""

import pytest

from escale.core.project import Project
from escale.core.entity import Asset, Shot, is_asset, is_shot
from escale.core.config import Config
from escale.core.exceptions import EntityExistsError, NamingError


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


# ====================== ASSET ======================

def test_asset_full_name(project):
    a = Asset(project, "char", "spaceMarine")
    assert a.full_name == "ADP_char_spaceMarine"


def test_asset_full_name_with_variant(project):
    a = Asset(project, "prop", "gun", variant={"lod": 0, "geo": "A"})
    assert a.full_name == "ADP_prop_gun_0A"


def test_asset_display_category(project):
    """The category folder name as the config spells it (lowercase on disk;
    the interface capitalises it for display)."""
    a = Asset(project, "char", "hero")
    assert a.display_category == "character"
    b = Asset(project, "env", "city")
    assert b.display_category == "environment"


def test_asset_path(project):
    a = Asset(project, "char", "hero")
    assert a.path == project.assets_root / "character" / "ADP_char_hero"


def test_asset_create_scaffolds_subfolders(project):
    a = Asset.create(project, "char", "hero")
    assert a.path.is_dir()
    for sub in ["export", "playblasts", "renders", "scenefiles", "textures"]:
        assert (a.path / sub).is_dir()


def test_asset_create_writes_metadata(project):
    a = Asset.create(project, "char", "hero")
    meta = Config.get_entity_metadata(a.path)
    assert "created" in meta
    assert "created_by" in meta


def test_asset_create_existing_raises(project):
    Asset.create(project, "char", "hero")
    with pytest.raises(EntityExistsError):
        Asset.create(project, "char", "hero")


def test_asset_from_path(project):
    a = Asset.create(project, "char", "hero")
    b = Asset.from_path(project, a.path)
    assert b.full_name == "ADP_char_hero"
    assert b.category == "char"
    assert b.name == "hero"


def test_asset_from_path_with_variant(project):
    a = Asset.create(project, "prop", "gun", variant={"lod": 1, "geo": "B"})
    b = Asset.from_path(project, a.path)
    assert b.full_name == "ADP_prop_gun_1B"
    assert b.variant == {"lod": 1, "geo": "B"}


def test_asset_subfolder_paths(project):
    a = Asset.create(project, "char", "hero")
    assert a.export_path() == a.path / "export"
    assert a.textures_path() == a.path / "textures"
    assert a.renders_path() == a.path / "renders"
    assert a.playblasts_path() == a.path / "playblasts"
    assert a.scenefiles_path("modeling", "main") == a.path / "scenefiles" / "modeling" / "main"


def test_asset_list_departments_and_tasks(project):
    a = Asset.create(project, "char", "hero")
    assert a.list_departments() == []
    (a.path / "scenefiles" / "modeling" / "main").mkdir(parents=True)
    (a.path / "scenefiles" / "rigging" / "main").mkdir(parents=True)
    assert a.list_departments() == ["modeling", "rigging"]
    assert a.list_tasks("modeling") == ["main"]


def test_create_department(project):
    a = Asset.create(project, "char", "hero")
    path = a.create_department("Groom")
    assert path == a.department_path("Groom") and path.is_dir()
    assert a.list_departments() == ["Groom"]
    assert a.list_tasks("Groom") == []          # empty until a task is added
    with pytest.raises(EntityExistsError):
        a.create_department("Groom")
    for bad in ("", "my dept", "2d", "look-dev"):
        with pytest.raises(NamingError):
            a.create_department(bad)


def test_create_task_default_is_main(project):
    a = Asset.create(project, "char", "hero")
    path = a.create_task("modeling")
    assert path == a.scenefiles_path("modeling", "main")
    assert path.is_dir()
    assert a.list_tasks("modeling") == ["main"]


def test_create_task_named(project):
    a = Asset.create(project, "char", "hero")
    a.create_task("modeling", "main")
    a.create_task("modeling", "layoutA")
    assert a.list_tasks("modeling") == ["layoutA", "main"]


def test_create_task_existing_raises(project):
    a = Asset.create(project, "char", "hero")
    a.create_task("modeling", "main")
    with pytest.raises(EntityExistsError):
        a.create_task("modeling", "main")


def test_create_task_invalid_name_raises(project):
    a = Asset.create(project, "char", "hero")
    for bad in ("Main", "my task", "layout-A", ""):
        with pytest.raises(NamingError):
            a.create_task("modeling", bad)
    assert a.list_tasks("modeling") == []


def test_asset_thumbnail_none_when_empty(project):
    a = Asset.create(project, "char", "hero")
    assert a.thumbnail() is None


def test_asset_thumbnail_returns_newest(project):
    import os
    import time

    a = Asset.create(project, "char", "hero")
    old = a.playblasts_path() / "old.png"
    new = a.playblasts_path() / "new.jpg"
    old.write_text("")
    time.sleep(0.01)
    new.write_text("")
    # ensure mtime ordering even on coarse filesystems
    os.utime(new, (time.time() + 10, time.time() + 10))
    assert a.thumbnail() == new


def test_asset_delete_trash(project):
    a = Asset.create(project, "char", "hero")
    a.delete(trash=True)
    assert not a.path.exists()
    assert (project.assets_root / "character" / ".trash" / "ADP_char_hero").is_dir()


def test_is_asset_helper(project):
    a = Asset(project, "char", "hero")
    assert is_asset(a) is True
    assert is_shot(a) is False


# ====================== SHOT ======================

def test_shot_full_name(project):
    s = Shot(project, "sq0010", "sh0010")
    assert s.full_name == "sq0010_sh0010"


def test_shot_accepts_ints(project):
    s = Shot(project, 10, 20)
    assert s.sequence == "sq0010"
    assert s.name == "sh0020"
    assert s.full_name == "sq0010_sh0020"


def test_shot_accepts_bare_digit_strings(project):
    s = Shot(project, "10", "20")
    assert s.full_name == "sq0010_sh0020"


def test_shot_path(project):
    s = Shot(project, "sq0010", "sh0010")
    assert s.path == project.shots_root / "sq0010" / "sq0010_sh0010"


def test_shot_create_scaffolds(project):
    s = Shot.create(project, "sq0010", "sh0010")
    assert s.path.is_dir()
    for sub in ["export", "playblasts", "renders", "scenefiles"]:
        assert (s.path / sub).is_dir()


def test_shot_create_existing_raises(project):
    Shot.create(project, "sq0010", "sh0010")
    with pytest.raises(EntityExistsError):
        Shot.create(project, "sq0010", "sh0010")


def test_shot_from_path(project):
    s = Shot.create(project, "sq0010", "sh0010")
    t = Shot.from_path(project, s.path)
    assert t.full_name == "sq0010_sh0010"
    assert t.sequence == "sq0010"
    assert t.name == "sh0010"


def test_shot_subfolder_paths(project):
    s = Shot.create(project, "sq0010", "sh0010")
    assert s.export_path() == s.path / "export"
    assert s.renders_path() == s.path / "renders"
    assert s.playblasts_path() == s.path / "playblasts"
    assert s.scenefiles_path("animation", "main") == s.path / "scenefiles" / "animation" / "main"


def test_shot_delete_trash(project):
    s = Shot.create(project, "sq0010", "sh0010")
    s.delete(trash=True)
    assert not s.path.exists()
    assert (project.shots_root / "sq0010" / ".trash" / "sq0010_sh0010").is_dir()


def test_is_shot_helper(project):
    s = Shot(project, "sq0010", "sh0010")
    assert is_shot(s) is True
    assert is_asset(s) is False


def test_shot_invalid_raises(project):
    with pytest.raises(NamingError):
        Shot(project, "notaseq", "sh0010")
