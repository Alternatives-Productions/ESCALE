"""Tests for versioning: list/get/save scene-file versions."""

import pytest

from escale.core.project import Project
from escale.core.entity import Asset, Shot
from escale.core import versioning
from escale.core.exceptions import NamingError
from escale.core.naming import Version
from escale.core.versioning import (
    VersionInfo,
    get_latest_version,
    get_next_version,
    list_versions,
    save_version,
)


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def asset(project):
    return Asset.create(project, "char", "hero")


# --- empty state ---

def test_list_versions_empty(asset):
    assert list_versions(asset, "modeling", "main") == []


def test_get_latest_none_when_empty(asset):
    assert get_latest_version(asset, "modeling", "main") is None


def test_get_next_is_one_when_empty(asset):
    assert get_next_version(asset, "modeling", "main") == Version(1, 1)


# --- save_version ---

def test_save_version_creates_file(asset):
    path = save_version(asset, "modeling", "main", ".hip")
    assert path.exists()
    assert path.name == "ADP_char_hero_modeling_main_v01.001.hip"


def test_save_version_auto_increments(asset):
    p1 = save_version(asset, "modeling", "main", ".hip")
    p2 = save_version(asset, "modeling", "main", ".hip")
    p3 = save_version(asset, "modeling", "main", ".hip")
    assert p1.name.endswith("v01.001.hip")
    assert p2.name.endswith("v01.002.hip")
    assert p3.name.endswith("v01.003.hip")


def test_save_version_bumps_minor_and_major(asset):
    save_version(asset, "modeling", "main", ".hip")
    p = save_version(asset, "modeling", "main", ".hip", bump="minor")
    assert p.name.endswith("v01.002.hip")
    p = save_version(asset, "modeling", "main", ".hip", bump="major")
    assert p.name.endswith("v02.001.hip")          # a new take starts at .001
    p = save_version(asset, "modeling", "main", ".hip")
    assert p.name.endswith("v02.002.hip")
    assert get_latest_version(asset, "modeling", "main") == Version(2, 2)
    assert get_next_version(asset, "modeling", "main", "minor") == Version(2, 3)
    assert get_next_version(asset, "modeling", "main", "major") == Version(3, 1)
    with pytest.raises(NamingError):
        save_version(asset, "modeling", "main", ".hip", bump="patch")


def test_legacy_padded_files_still_read(asset):
    folder = asset.scenefiles_path("modeling", "main")
    folder.mkdir(parents=True)
    (folder / "ADP_char_hero_modeling_main_v0003.hip").write_text("old")
    from escale.core.config import Config
    Config.set_entity_metadata(folder, {"versions": {"v0003": {"user": "old", "comment": "legacy"}}})
    (v,) = list_versions(asset, "modeling", "main")
    assert v.version == Version(3, 0) and v.version == 3
    assert v.user == "old" and v.comment == "legacy"
    # the next save continues from it in the new scheme
    assert save_version(asset, "modeling", "main", ".hip").name.endswith("v03.001.hip")


def test_early_dotted_files_still_read(asset):
    """Files saved by ESCALE's short-lived three-number scheme (v2.0.1)."""
    folder = asset.scenefiles_path("modeling", "main")
    folder.mkdir(parents=True)
    (folder / "ADP_char_hero_modeling_main_v2.0.1.hip").write_text("old")
    from escale.core.config import Config
    Config.set_entity_metadata(folder, {"versions": {"v2.0.1": {"user": "old", "comment": "dotted"}}})
    (v,) = list_versions(asset, "modeling", "main")
    assert v.version == Version(2, 0) and v.filename.endswith("v2.0.1.hip")
    assert v.user == "old" and v.comment == "dotted"
    assert save_version(asset, "modeling", "main", ".hip").name.endswith("v02.001.hip")


def test_save_version_copies_source(asset, tmp_path):
    src = tmp_path / "source.hip"
    src.write_text("scene data")
    dest = save_version(asset, "modeling", "main", ".hip", source_path=src)
    assert dest.read_text() == "scene data"


def test_save_version_empty_when_no_source(asset):
    dest = save_version(asset, "modeling", "main", ".hip")
    assert dest.read_text() == ""


def test_save_version_stores_comment_and_user(asset):
    save_version(asset, "modeling", "main", ".hip", comment="blockout", user="a.rourke")
    versions = list_versions(asset, "modeling", "main")
    assert versions[0].comment == "blockout"
    assert versions[0].user == "a.rourke"


# --- list / get ---

def test_get_latest_after_saves(asset):
    save_version(asset, "modeling", "main", ".hip")
    save_version(asset, "modeling", "main", ".hip")
    assert get_latest_version(asset, "modeling", "main") == Version(1, 2)


def test_get_next_after_saves(asset):
    save_version(asset, "modeling", "main", ".hip")
    assert get_next_version(asset, "modeling", "main") == Version(1, 2)


def test_list_versions_sorted_and_typed(asset):
    save_version(asset, "modeling", "main", ".hip")
    save_version(asset, "modeling", "main", ".hip")
    versions = list_versions(asset, "modeling", "main")
    assert [v.version for v in versions] == [Version(1, 1), Version(1, 2)]
    assert all(isinstance(v, VersionInfo) for v in versions)
    assert versions[0].size == 0
    assert versions[0].path.exists()


def test_list_versions_ignores_other_entities(asset, project):
    # save a version for the asset
    save_version(asset, "modeling", "main", ".hip")
    # drop a foreign file in the same directory
    foreign = asset.scenefiles_path("modeling", "main") / "OTHER_char_x_modeling_main_v0005.hip"
    foreign.write_text("")
    versions = list_versions(asset, "modeling", "main")
    assert [v.version for v in versions] == [Version(1, 1)]


def test_versions_isolated_per_task(asset):
    save_version(asset, "modeling", "main", ".hip")
    save_version(asset, "modeling", "secondary", ".hip")
    assert get_latest_version(asset, "modeling", "main") == Version(1, 1)
    assert get_latest_version(asset, "modeling", "secondary") == Version(1, 1)


def test_versions_isolated_per_department(asset):
    save_version(asset, "modeling", "main", ".hip")
    assert get_latest_version(asset, "Rigging", "main") is None


def test_save_version_works_for_shot(project):
    shot = Shot.create(project, "sq0010", "sh0010")
    dest = save_version(shot, "Animation", "main", ".hip")
    assert dest.name == "sq0010_sh0010_animation_main_v01.001.hip"


def test_version_info_has_date(asset):
    save_version(asset, "modeling", "main", ".hip")
    v = list_versions(asset, "modeling", "main")[0]
    from datetime import datetime
    assert isinstance(v.date, datetime)


# -- every file, conforming or not --------------------------------------------

def test_list_files_sees_everything(project):
    from escale.core.versioning import list_files
    a = Asset.create(project, "char", "hero")
    save_version(a, "modeling", "main", ".hip", comment="blockout", user="ann")
    folder = a.scenefiles_path("modeling", "main")
    (folder / "joel_sculpt_v003.blend").write_bytes(b"x" * 10)
    (folder / "scan.ztl").write_bytes(b"x")
    (folder / "notes.txt").write_text("hi")
    (folder / "paint.spp").write_bytes(b"x")
    (folder / ".hidden").write_text("no")
    files = list_files(a, "modeling", "main")
    by_name = {f.filename: f for f in files}
    # only the studio's software files; .ztl / .txt are not part of the list
    assert set(by_name) == {"ADP_char_hero_modeling_main_v01.001.hip",
                            "joel_sculpt_v003.blend", "paint.spp"}
    everything = {f.filename for f in list_files(a, "modeling", "main", known_only=False)}
    assert everything == set(by_name) | {"scan.ztl", "notes.txt"}
    hip = by_name["ADP_char_hero_modeling_main_v01.001.hip"]
    assert hip.conforms and hip.version == Version(1, 1) and hip.dcc == "houdini"
    assert hip.user == "ann" and hip.comment == "blockout"
    blend = by_name["joel_sculpt_v003.blend"]
    assert not blend.conforms and blend.version == Version(3) and blend.dcc_label == "Blender"
    assert by_name["paint.spp"].version is None and by_name["paint.spp"].dcc == "painter"
    # versioned files first, in order; unversioned last
    assert [f.filename for f in files][:2] == [
        "ADP_char_hero_modeling_main_v01.001.hip", "joel_sculpt_v003.blend"]
    # the strict view still only sees PROTOCOL names
    assert [v.filename for v in list_versions(a, "modeling", "main")] == [
        "ADP_char_hero_modeling_main_v01.001.hip"]


def test_list_files_missing_folder(project):
    from escale.core.versioning import list_files
    a = Asset.create(project, "char", "hero")
    assert list_files(a, "modeling", "nope") == []
