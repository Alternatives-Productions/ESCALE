"""Project configuration management.

Handles loading/saving project_config.yaml and per-entity .escale.yaml sidecars.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from escale.core.exceptions import ConfigError

# The folder names ESCALE relies on — the ONE place they are spelled. The
# lists in get_default_config() are built from them and every other module
# imports them (project.py, entity.py, folder_ops.py, templates.py). They
# follow THE PROTOCOL's file-management note: lowercase / camelCase folders.
CONFIG_FILENAME = "project_config.yaml"
ENTITY_META_FILENAME = ".escale.yaml"
PIPELINE_DIR = "00_pipeline"        # holds project_config.yaml + pipeline subfolders
PRODUCTION_DIR = "03_production"    # the folder ESCALE browses: assets + shots
ASSETS_DIR = "assets"
SHOTS_DIR = "shots"
SCENEFILES_DIR = "scenefiles"       # <entity>/scenefiles/<department>/<task>/
EXPORT_DIR = "export"               # publishes
PLAYBLASTS_DIR = "playblasts"
RENDERS_DIR = "renders"
TEXTURES_DIR = "textures"           # assets only


class Config:
    """Static methods for project configuration I/O."""

    @staticmethod
    def get_default_config() -> dict:
        """Return the default project configuration."""
        return {
            "project": {
                "name": "",
                "abbreviation": "",
            },
            "departments": {
                "asset": ["modeling", "rigging", "texturing", "lookdev", "fur"],
                "shot": [
                    "layout", "environment", "mattepainting", "cfx",
                    "fx", "animation", "lighting", "compositing",
                ],
            },
            "tasks": {"default": ["main", "secondary"]},
            "asset_categories": ["char", "prop", "env", "clus", "lib"],
            "shot_increment": 10,
            "folder_hierarchy": [
                PIPELINE_DIR,
                "02_preproduction",
                PRODUCTION_DIR,
                "04_ressources",
                "05_deliverables",
                "06_environment",
            ],
            # as listed in the vault note "PROTOCOL File management"
            "pipeline_subfolders": [
                "plugin", "hooks", "presetScenes", "HDA", "commands", "thumbnails",
            ],
            "production_subfolders": [ASSETS_DIR, SHOTS_DIR],
            "asset_category_folders": {
                "char": "character",
                "prop": "prop",
                "env": "environment",
                "clus": "cluster",
                "lib": "library",
            },
            "entity_subfolders": [EXPORT_DIR, PLAYBLASTS_DIR, RENDERS_DIR,
                                  SCENEFILES_DIR, TEXTURES_DIR],
            "dcc": {},
            "texture": {
                "default_resolution": "4K",
                "max_resolution": "8K",
                "format": ".exr",
                "bit_depth": {
                    "default": 16,
                    "high_precision": ["NRM", "BMP", "DISP"],
                },
                "udim_format": ".$UDIM.",
            },
            "render_identifiers": {
                "3d": {
                    "default": ["beauty"],
                    "layers": {
                        "characters": "char{nn}",
                        "environment": "env{nn}",
                        "fx": "fx{nn}",
                    },
                    "denoise": ["denoise"],
                },
                "2d": ["slapComp", "wipComp", "rotoPrep", "roto", "finalComp"],
            },
            "versioning": {"padding": 4, "prefix": "v"},
            "fps": 24,
            "resolution": [3840, 2160],
            "colorspace": "ACEScg",
            "start_frame": 1001,
            "frame_padding": 4,
            "sequence_labels": {},
            "variables": {},
            "naming_templates": {},
        }

    @staticmethod
    def save(project_root: Path | str, config: dict) -> None:
        """Save config to ``<project_root>/00_pipeline/project_config.yaml``."""
        root = Path(project_root)
        pipeline_dir = root / PIPELINE_DIR
        if not pipeline_dir.exists():
            pipeline_dir.mkdir(parents=True)
        config_path = pipeline_dir / CONFIG_FILENAME
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(config, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

    @staticmethod
    def load(project_root: Path | str) -> dict:
        """Load config from ``<project_root>/00_pipeline/project_config.yaml``."""
        root = Path(project_root)
        config_path = root / PIPELINE_DIR / CONFIG_FILENAME
        if not config_path.exists():
            raise ConfigError(f"Project config not found at {config_path}")
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ConfigError(f"Invalid config format in {config_path}")
        return data

    @staticmethod
    def get_entity_metadata(entity_path: Path | str) -> dict:
        """Load per-entity metadata from ``.escale.yaml`` sidecar."""
        meta_path = Path(entity_path) / ENTITY_META_FILENAME
        if not meta_path.exists():
            return {}
        with open(meta_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data if isinstance(data, dict) else {}

    @staticmethod
    def set_entity_metadata(entity_path: Path | str, metadata: dict) -> None:
        """Save per-entity metadata to ``.escale.yaml`` sidecar.

        Merges with existing metadata so partial updates don't clobber prior keys.
        """
        existing = Config.get_entity_metadata(entity_path)
        existing.update(metadata)
        meta_path = Path(entity_path) / ENTITY_META_FILENAME
        with open(meta_path, "w", encoding="utf-8") as f:
            yaml.dump(existing, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
