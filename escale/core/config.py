"""Project configuration management.

Handles loading/saving project_config.yaml and per-entity .escale.yaml sidecars.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from escale.core.exceptions import ConfigError

_CONFIG_FILENAME = "project_config.yaml"
_PIPELINE_DIR = "00_Pipeline"
_ENTITY_META_FILENAME = ".escale.yaml"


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
                "asset": ["Modeling", "Rigging", "Texturing", "Lookdev", "Fur"],
                "shot": [
                    "Layout", "Environment", "MattePainting", "CFX",
                    "FX", "Animation", "Lighting", "Compositing",
                ],
            },
            "tasks": {"default": ["main", "secondary"]},
            "asset_categories": ["char", "prop", "env", "clus", "lib"],
            "shot_increment": 10,
            "folder_hierarchy": [
                "00_Pipeline",
                "01_Management",
                "02_Art",
                "03_Production",
                "04_Ressources",
                "05_Tasks",
            ],
            "pipeline_subfolders": [
                "Fallbacks", "Plugin", "Hooks", "PresetScenes",
                "AssetInfo", "ShotInfo", "Commands", "Icons",
                "CustomAsset", "CustomModules",
            ],
            "production_subfolders": ["Assets", "Shots"],
            "asset_category_folders": {
                "char": "Character",
                "prop": "Prop",
                "env": "Environment",
                "clus": "Cluster",
                "lib": "Library",
            },
            "entity_subfolders": ["Export", "Playblasts", "Renders", "Scenefiles", "Textures"],
            "dcc": {},
            "texture": {
                "default_resolution": "4K",
                "max_resolution": "4K",
                "format": ".tif",
                "bit_depth": {
                    "default": 8,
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
        """Save config to ``<project_root>/00_Pipeline/project_config.yaml``."""
        root = Path(project_root)
        pipeline_dir = root / _PIPELINE_DIR
        if not pipeline_dir.exists():
            pipeline_dir.mkdir(parents=True)
        config_path = pipeline_dir / _CONFIG_FILENAME
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(config, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

    @staticmethod
    def load(project_root: Path | str) -> dict:
        """Load config from ``<project_root>/00_Pipeline/project_config.yaml``."""
        root = Path(project_root)
        config_path = root / _PIPELINE_DIR / _CONFIG_FILENAME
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
        meta_path = Path(entity_path) / _ENTITY_META_FILENAME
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
        meta_path = Path(entity_path) / _ENTITY_META_FILENAME
        with open(meta_path, "w", encoding="utf-8") as f:
            yaml.dump(existing, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
