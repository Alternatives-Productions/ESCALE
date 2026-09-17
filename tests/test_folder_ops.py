"""Tests for folder_ops: create, delete (trash), browse, scaffold."""

import pytest

from escale.core import folder_ops
from escale.core.config import Config
from escale.core.folder_ops import (
    FolderEntry,
    browse,
    create_directory,
    delete_directory,
    scaffold_entity,
    scaffold_project,
)


# --- create_directory ---

def test_create_directory_returns_path(tmp_path):
    target = tmp_path / "a" / "b" / "c"
    result = create_directory(target)
    assert result == target
    assert target.is_dir()


def test_create_directory_idempotent(tmp_path):
    target = tmp_path / "x"
    create_directory(target)
    # second call should not raise
    create_directory(target)
    assert target.is_dir()


# --- delete_directory ---

def test_delete_directory_missing_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        delete_directory(tmp_path / "does_not_exist")


def test_delete_directory_trash_moves_to_trash(tmp_path):
    d = tmp_path / "asset"
    d.mkdir()
    (d / "file.txt").write_text("hi")
    delete_directory(d, trash=True)
    assert not d.exists()
    trashed = tmp_path / ".trash" / "asset"
    assert trashed.is_dir()
    assert (trashed / "file.txt").read_text() == "hi"


def test_delete_directory_trash_suffix_on_collision(tmp_path):
    # first delete
    d1 = tmp_path / "asset"
    d1.mkdir()
    delete_directory(d1, trash=True)
    # recreate and delete again -> suffix
    d2 = tmp_path / "asset"
    d2.mkdir()
    delete_directory(d2, trash=True)
    assert (tmp_path / ".trash" / "asset").is_dir()
    assert (tmp_path / ".trash" / "asset_1").is_dir()


def test_delete_directory_permanent(tmp_path):
    d = tmp_path / "gone"
    d.mkdir()
    delete_directory(d, trash=False)
    assert not d.exists()
    assert not (tmp_path / ".trash").exists()


# --- browse ---

def test_browse_nonexistent_returns_empty(tmp_path):
    assert browse(tmp_path / "nope") == []


def test_browse_classifies_extensions(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "scene.hip").write_text("")
    (tmp_path / "model.usd").write_text("")
    (tmp_path / "render.exr").write_text("")
    (tmp_path / "thumb.png").write_text("")
    (tmp_path / "clip.mov").write_text("")
    (tmp_path / "notes.txt").write_text("")

    entries = browse(tmp_path)
    by_name = {e.name: e for e in entries}

    assert by_name["sub"].entry_type == "folder"
    assert by_name["scene.hip"].entry_type == "scene"
    assert by_name["model.usd"].entry_type == "export"
    assert by_name["render.exr"].entry_type == "render"
    assert by_name["thumb.png"].entry_type == "image"
    assert by_name["clip.mov"].entry_type == "video"
    assert by_name["notes.txt"].entry_type == "other"


def test_browse_folders_first_then_sorted(tmp_path):
    (tmp_path / "zfolder").mkdir()
    (tmp_path / "afile.txt").write_text("")
    (tmp_path / "bfile.txt").write_text("")
    entries = browse(tmp_path)
    assert entries[0].name == "zfolder"
    assert entries[0].entry_type == "folder"
    assert [e.name for e in entries[1:]] == ["afile.txt", "bfile.txt"]


def test_browse_reports_size(tmp_path):
    f = tmp_path / "data.txt"
    f.write_text("hello")
    entries = browse(tmp_path)
    assert entries[0].size == 5


def test_folder_entry_is_dataclass():
    e = FolderEntry(name="x", path=None, entry_type="folder")
    assert e.size == 0


def test_browse_scene_extensions_variants(tmp_path):
    for fn in ["a.hipnc", "b.ma", "c.mb", "d.nk", "e.hiplc"]:
        (tmp_path / fn).write_text("")
    types = {e.name: e.entry_type for e in browse(tmp_path)}
    assert all(t == "scene" for t in types.values())


def test_browse_export_extensions_variants(tmp_path):
    for fn in ["a.usda", "b.usdc", "c.abc", "d.fbx", "e.bgeo"]:
        (tmp_path / fn).write_text("")
    types = {e.name: e.entry_type for e in browse(tmp_path)}
    assert all(t == "export" for t in types.values())


# --- scaffold_project ---

def test_scaffold_project_creates_hierarchy(tmp_path):
    config = Config.get_default_config()
    config["project"]["name"] = "TEST"
    config["project"]["abbreviation"] = "TST"
    created = scaffold_project(tmp_path, config)

    # Top-level hierarchy
    for folder in config["folder_hierarchy"]:
        assert (tmp_path / folder).is_dir()

    # Pipeline subfolders
    for sub in config["pipeline_subfolders"]:
        assert (tmp_path / "00_Pipeline" / sub).is_dir()

    # Production subfolders
    for sub in config["production_subfolders"]:
        assert (tmp_path / "03_Production" / sub).is_dir()

    # Asset category folders
    for folder_name in config["asset_category_folders"].values():
        assert (tmp_path / "03_Production" / "Assets" / folder_name).is_dir()

    assert isinstance(created, list)
    assert all(p.exists() for p in created)


def test_scaffold_project_saves_config(tmp_path):
    config = Config.get_default_config()
    scaffold_project(tmp_path, config)
    assert (tmp_path / "00_Pipeline" / "project_config.yaml").is_file()
    loaded = Config.load(tmp_path)
    assert loaded["folder_hierarchy"] == config["folder_hierarchy"]


# --- scaffold_entity ---

def test_scaffold_entity(tmp_path):
    entity_path = tmp_path / "ADP_char_hero"
    subfolders = ["Export", "Playblasts", "Renders", "Scenefiles", "Textures"]
    created = scaffold_entity(entity_path, subfolders)
    assert entity_path.is_dir()
    for sub in subfolders:
        assert (entity_path / sub).is_dir()
    assert entity_path in created
