"""Tests for Project: create, load, list_* and config-backed properties."""

import pytest

from escale.core.project import Project
from escale.core.entity import Asset, Shot
from escale.core.config import Config
from escale.core.exceptions import ProjectNotFoundError


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


# --- create / load ---

def test_create_sets_attributes(tmp_path):
    p = Project.create(tmp_path / "proj", "MyProject", "myp")
    assert p.name == "MyProject"
    assert p.abbreviation == "MYP"  # uppercased
    assert p.root == tmp_path / "proj"
    assert isinstance(p.config, dict)


def test_create_scaffolds_and_writes_config(tmp_path):
    p = Project.create(tmp_path / "proj", "MyProject", "MYP")
    assert (p.root / "00_pipeline" / "project_config.yaml").is_file()
    assert p.config["project"]["name"] == "MyProject"
    assert p.config["project"]["abbreviation"] == "MYP"


def test_create_with_custom_config(tmp_path):
    cfg = Config.get_default_config()
    cfg["tasks"]["default"] = ["main", "anim", "fx"]
    p = Project.create(tmp_path / "proj", "X", "XXX", config=cfg)
    assert p.default_tasks == ["main", "anim", "fx"]


def test_load_roundtrip(tmp_path):
    created = Project.create(tmp_path / "proj", "RoundTrip", "RTP")
    loaded = Project.load(tmp_path / "proj")
    assert loaded.name == "RoundTrip"
    assert loaded.abbreviation == "RTP"
    assert loaded.root == created.root


def test_load_missing_raises(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ProjectNotFoundError):
        Project.load(tmp_path / "empty")


def test_save_config(tmp_path):
    p = Project.create(tmp_path / "proj", "X", "XXX")
    p.config["custom_key"] = "value"
    p.save_config()
    reloaded = Config.load(p.root)
    assert reloaded["custom_key"] == "value"


# --- properties ---

def test_path_properties(project):
    assert project.assets_root == project.root / "03_production" / "assets"
    assert project.shots_root == project.root / "03_production" / "shots"


def test_department_properties(project):
    assert "modeling" in project.asset_departments
    assert "animation" in project.shot_departments


def test_add_department_to_config(project):
    assert project.add_department("asset", "Groom") is True
    assert project.asset_departments[-1] == "Groom"
    assert project.add_department("asset", "Groom") is False     # already listed
    reloaded = Project.load(project.root)
    assert "Groom" in reloaded.asset_departments                 # saved to disk
    assert "Groom" not in reloaded.shot_departments
    with pytest.raises(ValueError):
        project.add_department("scene", "Groom")
    assert "main" in project.default_tasks


# --- list_sequences ---

def test_list_sequences_empty(project):
    assert project.list_sequences() == []


def test_list_sequences_sorted(project):
    (project.shots_root / "sq0020").mkdir(parents=True)
    (project.shots_root / "sq0010").mkdir(parents=True)
    (project.shots_root / "notaseq").mkdir(parents=True)
    assert project.list_sequences() == ["sq0010", "sq0020"]


# --- list_assets ---

def test_list_assets_empty(project):
    assert project.list_assets() == []


def test_list_assets_finds_created(project):
    Asset.create(project, "char", "hero")
    Asset.create(project, "prop", "sword")
    assets = project.list_assets()
    names = sorted(a.full_name for a in assets)
    assert names == ["ADP_char_hero", "ADP_prop_sword"]


def test_list_assets_filter_by_category(project):
    Asset.create(project, "char", "hero")
    Asset.create(project, "prop", "sword")
    chars = project.list_assets(category="char")
    assert len(chars) == 1
    assert chars[0].full_name == "ADP_char_hero"


def test_list_assets_with_variant(project):
    Asset.create(project, "prop", "gun", variant={"lod": 0, "geo": "A"})
    assets = project.list_assets(category="prop")
    assert assets[0].full_name == "ADP_prop_gun_0A"
    assert assets[0].variant == {"lod": 0, "geo": "A"}


# --- list_shots ---

def test_list_shots_empty(project):
    assert project.list_shots() == []


def test_list_shots_finds_created(project):
    Shot.create(project, "sq0010", "sh0010")
    Shot.create(project, "sq0010", "sh0020")
    Shot.create(project, "sq0020", "sh0010")
    shots = project.list_shots()
    assert len(shots) == 3
    names = sorted(s.full_name for s in shots)
    assert names == ["sq0010_sh0010", "sq0010_sh0020", "sq0020_sh0010"]


def test_list_shots_filter_by_sequence(project):
    Shot.create(project, "sq0010", "sh0010")
    Shot.create(project, "sq0020", "sh0010")
    shots = project.list_shots(sequence="sq0010")
    assert len(shots) == 1
    assert shots[0].full_name == "sq0010_sh0010"
