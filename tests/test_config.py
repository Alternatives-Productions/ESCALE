"""Tests for project configuration management."""

from pathlib import Path

import pytest

from escale.core.config import Config
from escale.core.exceptions import ConfigError


@pytest.fixture
def tmp_project(tmp_path):
    """Create a minimal project directory with the 00_pipeline folder."""
    pipeline_dir = tmp_path / "00_pipeline"
    pipeline_dir.mkdir()
    return tmp_path


@pytest.fixture
def sample_config():
    """Return a minimal valid project config dict."""
    return {
        "project": {"name": "ADEPT", "abbreviation": "ADP"},
        "departments": {
            "asset": ["modeling", "rigging", "texturing", "lookdev", "fur"],
            "shot": [
                "layout", "environment", "mattepainting", "cfx",
                "fx", "animation", "lighting", "compositing",
            ],
        },
        "tasks": {"default": ["main", "secondary"]},
        "asset_categories": ["char", "prop", "env", "clus", "lib"],
        "folder_hierarchy": [
            "00_pipeline", "02_preproduction",
            "03_production", "04_ressources", "05_deliverables", "06_environment",
        ],
        "versioning": {"padding": 4},
    }


class TestGetDefaultConfig:
    def test_returns_dict(self):
        assert isinstance(Config.get_default_config(), dict)

    def test_has_project_key(self):
        assert "project" in Config.get_default_config()

    def test_has_departments(self):
        config = Config.get_default_config()
        assert "asset" in config["departments"]
        assert "shot" in config["departments"]

    def test_has_folder_hierarchy(self):
        config = Config.get_default_config()
        assert "00_pipeline" in config["folder_hierarchy"]

    def test_has_versioning(self):
        config = Config.get_default_config()
        assert config["versioning"]["padding"] == 4

    def test_writes_no_key_that_nothing_reads(self):
        """A new project's file holds only what the code reads: a key
        nothing reads looked like a setting and changed nothing."""
        config = Config.get_default_config()
        for gone in ("shot_increment", "dcc", "texture", "render_identifiers"):
            assert gone not in config
        assert config["versioning"] == {"padding": 4}


class TestSaveAndLoad:
    def test_save_creates_yaml(self, tmp_project, sample_config):
        Config.save(tmp_project, sample_config)
        assert (tmp_project / "00_pipeline" / "project_config.yaml").exists()

    def test_load_reads_back(self, tmp_project, sample_config):
        Config.save(tmp_project, sample_config)
        loaded = Config.load(tmp_project)
        assert loaded["project"]["name"] == "ADEPT"
        assert loaded["project"]["abbreviation"] == "ADP"

    def test_load_missing_raises(self, tmp_path):
        with pytest.raises(ConfigError, match="not found"):
            Config.load(tmp_path)

    def test_load_no_pipeline_dir_raises(self, tmp_path):
        with pytest.raises(ConfigError):
            Config.load(tmp_path)

    def test_save_creates_pipeline_dir_if_missing(self, tmp_path, sample_config):
        Config.save(tmp_path, sample_config)
        assert (tmp_path / "00_pipeline" / "project_config.yaml").exists()


class TestEntityMetadata:
    def test_set_and_get(self, tmp_path):
        entity_path = tmp_path / "some_entity"
        entity_path.mkdir()
        Config.set_entity_metadata(entity_path, {"created_by": "a.rourke", "comment": "initial"})
        loaded = Config.get_entity_metadata(entity_path)
        assert loaded["created_by"] == "a.rourke"
        assert loaded["comment"] == "initial"

    def test_get_missing_returns_empty(self, tmp_path):
        assert Config.get_entity_metadata(tmp_path) == {}

    def test_set_updates_existing(self, tmp_path):
        entity_path = tmp_path / "some_entity"
        entity_path.mkdir()
        Config.set_entity_metadata(entity_path, {"created_by": "a.rourke"})
        Config.set_entity_metadata(entity_path, {"created_by": "alex", "note": "updated"})
        loaded = Config.get_entity_metadata(entity_path)
        assert loaded["created_by"] == "alex"
        assert loaded["note"] == "updated"
