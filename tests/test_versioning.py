"""Tests for versioning: list/get/save scene-file versions."""

import pytest

from escale.core.project import Project
from escale.core.entity import Asset, Shot
from escale.core import versioning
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
    assert list_versions(asset, "Modeling", "main") == []


def test_get_latest_none_when_empty(asset):
    assert get_latest_version(asset, "Modeling", "main") is None


def test_get_next_is_one_when_empty(asset):
    assert get_next_version(asset, "Modeling", "main") == 1


# --- save_version ---

def test_save_version_creates_file(asset):
    path = save_version(asset, "Modeling", "main", ".hip")
    assert path.exists()
    assert path.name == "ADP_char_hero_modeling_main_v0001.hip"


def test_save_version_auto_increments(asset):
    p1 = save_version(asset, "Modeling", "main", ".hip")
    p2 = save_version(asset, "Modeling", "main", ".hip")
    p3 = save_version(asset, "Modeling", "main", ".hip")
    assert p1.name.endswith("v0001.hip")
    assert p2.name.endswith("v0002.hip")
    assert p3.name.endswith("v0003.hip")


def test_save_version_copies_source(asset, tmp_path):
    src = tmp_path / "source.hip"
    src.write_text("scene data")
    dest = save_version(asset, "Modeling", "main", ".hip", source_path=src)
    assert dest.read_text() == "scene data"


def test_save_version_empty_when_no_source(asset):
    dest = save_version(asset, "Modeling", "main", ".hip")
    assert dest.read_text() == ""


def test_save_version_stores_comment_and_user(asset):
    save_version(asset, "Modeling", "main", ".hip", comment="blockout", user="thomas")
    versions = list_versions(asset, "Modeling", "main")
    assert versions[0].comment == "blockout"
    assert versions[0].user == "thomas"


# --- list / get ---

def test_get_latest_after_saves(asset):
    save_version(asset, "Modeling", "main", ".hip")
    save_version(asset, "Modeling", "main", ".hip")
    assert get_latest_version(asset, "Modeling", "main") == 2


def test_get_next_after_saves(asset):
    save_version(asset, "Modeling", "main", ".hip")
    assert get_next_version(asset, "Modeling", "main") == 2


def test_list_versions_sorted_and_typed(asset):
    save_version(asset, "Modeling", "main", ".hip")
    save_version(asset, "Modeling", "main", ".hip")
    versions = list_versions(asset, "Modeling", "main")
    assert [v.version for v in versions] == [1, 2]
    assert all(isinstance(v, VersionInfo) for v in versions)
    assert versions[0].size == 0
    assert versions[0].path.exists()


def test_list_versions_ignores_other_entities(asset, project):
    # save a version for the asset
    save_version(asset, "Modeling", "main", ".hip")
    # drop a foreign file in the same directory
    foreign = asset.scenefiles_path("Modeling", "main") / "OTHER_char_x_modeling_main_v0005.hip"
    foreign.write_text("")
    versions = list_versions(asset, "Modeling", "main")
    assert [v.version for v in versions] == [1]


def test_versions_isolated_per_task(asset):
    save_version(asset, "Modeling", "main", ".hip")
    save_version(asset, "Modeling", "secondary", ".hip")
    assert get_latest_version(asset, "Modeling", "main") == 1
    assert get_latest_version(asset, "Modeling", "secondary") == 1


def test_versions_isolated_per_department(asset):
    save_version(asset, "Modeling", "main", ".hip")
    assert get_latest_version(asset, "Rigging", "main") is None


def test_save_version_works_for_shot(project):
    shot = Shot.create(project, "sq0010", "sh0010")
    dest = save_version(shot, "Animation", "main", ".hip")
    assert dest.name == "sq0010_sh0010_animation_main_v0001.hip"


def test_version_info_has_date(asset):
    save_version(asset, "Modeling", "main", ".hip")
    v = list_versions(asset, "Modeling", "main")[0]
    from datetime import datetime
    assert isinstance(v.date, datetime)
