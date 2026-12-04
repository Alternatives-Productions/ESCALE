"""Project configuration management.

Handles loading/saving project_config.yaml and per-entity .escale.yaml sidecars.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from escale.core.exceptions import ConfigError

CONFIG_FILENAME = "project_config.yaml"
ENTITY_META_FILENAME = ".escale.yaml"

# The folders ESCALE relies on, by ROLE. A project names them as it likes
# (``config["folders"]``, editable in the New Project dialog and Settings →
# Folder structure); the code only ever asks for a role, never a name
# (``project.folder("scenefiles")``). The defaults follow THE PROTOCOL's
# file-management note: lowercase / camelCase folders. Extra folders (the
# other top-level ones, the pipeline subfolders…) are free lists.
#   (role, default name, where it lives, what it is for)
FOLDER_ROLES = (
    ("pipeline",   "00_pipeline",   "root",       "project_config.yaml, plugins, hooks, presets"),
    ("production", "03_production", "root",       "the folder ESCALE browses"),
    ("library",    "04_ressources", "root",       "the project's Library: HDRIs, texture packs, references"),
    ("assets",     "assets",        "production", "one folder per asset category"),
    ("shots",      "shots",         "production", "shots, grouped by sequence"),
    ("scenefiles", "scenefiles",    "entity",     "work files: <department>/<task>/"),
    ("export",     "export",        "entity",     "publishes"),
    ("playblasts", "playblasts",    "entity",     "previews and turntables (thumbnails)"),
    ("renders",    "renders",       "entity",     "renders"),
    ("textures",   "textures",      "asset",      "textures — assets only"),
)
DEFAULT_FOLDERS = {role: name for role, name, _where, _what in FOLDER_ROLES}
ROLE_PLACE = {role: where for role, _name, where, _what in FOLDER_ROLES}
ROLE_HINT = {role: what for role, _name, _where, what in FOLDER_ROLES}

# The defaults by name, for code that runs without a project (templates,
# tests). With a project in hand, always go through ``project.folder(role)``.
PIPELINE_DIR = DEFAULT_FOLDERS["pipeline"]
PRODUCTION_DIR = DEFAULT_FOLDERS["production"]
ASSETS_DIR = DEFAULT_FOLDERS["assets"]
SHOTS_DIR = DEFAULT_FOLDERS["shots"]
SCENEFILES_DIR = DEFAULT_FOLDERS["scenefiles"]
EXPORT_DIR = DEFAULT_FOLDERS["export"]
PLAYBLASTS_DIR = DEFAULT_FOLDERS["playblasts"]
RENDERS_DIR = DEFAULT_FOLDERS["renders"]
TEXTURES_DIR = DEFAULT_FOLDERS["textures"]

LIBRARY_DIR = DEFAULT_FOLDERS["library"]

# The Library's two other homes (free folders, no role — their names are
# fixed): a shot's own resources, and a sequence's, kept beside its shots
# (the underscore keeps it from being read as a shot). An asset's resources
# live in its ``textures`` folder, with its texture sets.
SHOT_RESOURCES_DIR = "resources"
SEQUENCE_LIBRARY_DIR = "_library"

# A free pipeline subfolder (no role — its name is fixed): the template
# scenes the DCC plugins offer from a task folder's right-click menu, one
# subfolder per category (``presetScenes/OSM/assetIngester.hip``).
PRESET_SCENES_DIR = "presetScenes"

# the config keys that together describe the folder layout
LAYOUT_KEYS = ("folders", "folder_hierarchy", "pipeline_subfolders",
               "production_subfolders", "entity_subfolders", "asset_category_folders")


def folder_name(config: dict | None, role: str) -> str:
    """The folder name a project uses for *role* (its own, else the default)."""
    if role not in DEFAULT_FOLDERS:
        raise KeyError(f"unknown folder role '{role}'")
    folders = (config or {}).get("folders") or {}
    name = str(folders.get(role, "") or "").strip()
    return name or DEFAULT_FOLDERS[role]


def _ensure_listed(items: list, names: list[str]) -> list:
    """*names* must appear in *items* (in order, at the front if missing)."""
    out = [str(x) for x in items if str(x).strip()]
    missing = [n for n in names if n not in out]
    return missing + out


def normalize_layout(config: dict) -> dict:
    """Make the layout keys of *config* complete and consistent, in place:
    every role has a name, and the role folders appear in the lists that
    scaffold them. Returns *config*."""
    folders = dict(config.get("folders") or {})
    for role, default in DEFAULT_FOLDERS.items():
        folders[role] = str(folders.get(role, "") or "").strip() or default
    config["folders"] = folders
    config["folder_hierarchy"] = _ensure_listed(
        config.get("folder_hierarchy") or [],
        [folders["pipeline"], folders["production"], folders["library"]])
    config["pipeline_subfolders"] = [
        str(x) for x in (config.get("pipeline_subfolders") or []) if str(x).strip()]
    config["production_subfolders"] = _ensure_listed(
        config.get("production_subfolders") or [], [folders["assets"], folders["shots"]])
    config["entity_subfolders"] = _ensure_listed(
        config.get("entity_subfolders") or [],
        [folders[r] for r, where in ROLE_PLACE.items() if where in ("entity", "asset")])
    cats = config.get("asset_category_folders")
    config["asset_category_folders"] = dict(cats) if isinstance(cats, dict) else {}
    return config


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
            "folders": dict(DEFAULT_FOLDERS),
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
                "plugin", "hooks", PRESET_SCENES_DIR, "HDA", "customAssets", "commands",
                "thumbnails",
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
            # custom product types per entity kind (core/publish.py)
            "product_types": {"asset": {}, "shot": {}},
        }

    @staticmethod
    def save(project_root: Path | str, config: dict) -> None:
        """Save config to ``<project_root>/<pipeline folder>/project_config.yaml``."""
        root = Path(project_root)
        pipeline_dir = root / folder_name(config, "pipeline")
        if not pipeline_dir.exists():
            pipeline_dir.mkdir(parents=True)
        config_path = pipeline_dir / CONFIG_FILENAME
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(config, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

    @staticmethod
    def find(project_root: Path | str) -> Path | None:
        """Where the project's config file is: ``<root>/00_pipeline/`` by
        default, else whichever first-level folder holds one (the pipeline
        folder can be renamed per project)."""
        root = Path(project_root)
        default = root / PIPELINE_DIR / CONFIG_FILENAME
        try:
            if default.is_file():
                return default
            if not root.is_dir():
                return None
            children = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return None
        for child in children:
            try:                      # a folder we may not read is not the one
                if child.is_dir() and not child.name.startswith("."):
                    candidate = child / CONFIG_FILENAME
                    if candidate.is_file():
                        return candidate
            except OSError:
                continue
        return None

    @staticmethod
    def load(project_root: Path | str) -> dict:
        """Load the project config (see :meth:`find`), with the layout keys
        normalized so old projects gain the defaults they lack."""
        root = Path(project_root)
        config_path = Config.find(root)
        if config_path is None:
            raise ConfigError(
                f"Project config not found at {root / PIPELINE_DIR / CONFIG_FILENAME}")
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ConfigError(f"Invalid config format in {config_path}")
        return normalize_layout(data)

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
