"""Project management: create, load, and enumerate assets/shots/sequences."""

from __future__ import annotations

import re
from pathlib import Path

from escale.core import folder_ops
from escale.core.config import CONFIG_FILENAME, Config, folder_name, normalize_layout
from escale.core.exceptions import ProjectNotFoundError

_SEQUENCE_RE = re.compile(r"^sq\d{4}$")


class Project:
    """A VFX project rooted at a folder on disk.

    Attributes:
        name: Human-readable project name.
        abbreviation: uppercase project code (3 letters or more) used as a name prefix.
        root: Project root directory.
        config: The loaded project configuration dict.
    """

    def __init__(self, name: str, abbreviation: str, root: Path | str, config: dict):
        self.name = name
        self.abbreviation = abbreviation
        self.root = Path(root)
        self.config = config

    # -- construction ------------------------------------------------------

    @classmethod
    def create(
        cls,
        root: Path | str,
        name: str,
        abbreviation: str,
        config: dict | None = None,
    ) -> "Project":
        """Create a new project: build config, scaffold the folder tree, return instance."""
        root_path = Path(root)
        if config is None:
            config = Config.get_default_config()
        normalize_layout(config)
        config.setdefault("project", {})
        config["project"]["name"] = name
        config["project"]["abbreviation"] = abbreviation.upper()

        folder_ops.scaffold_project(root_path, config)

        return cls(name=name, abbreviation=abbreviation.upper(), root=root_path, config=config)

    @classmethod
    def load(cls, root: Path | str) -> "Project":
        """Load an existing project from its ``00_pipeline/project_config.yaml``.

        Raises :class:`ProjectNotFoundError` if no config is present.
        """
        root_path = Path(root)
        config_path = Config.find(root_path)
        if config_path is None:
            raise ProjectNotFoundError(
                f"No project found at {root_path} (no folder with {CONFIG_FILENAME})")
        config = Config.load(root_path)
        project_section = config.get("project", {})
        name = project_section.get("name", "")
        abbreviation = project_section.get("abbreviation", "")
        return cls(name=name, abbreviation=abbreviation, root=root_path, config=config)

    def save_config(self) -> None:
        """Persist the current config to disk."""
        Config.save(self.root, self.config)

    def add_department(self, kind: str, department: str) -> bool:
        """Append *department* to the project's default list for *kind*
        (``asset`` / ``shot``) and save. Returns False if already listed."""
        if kind not in ("asset", "shot"):
            raise ValueError(f"kind must be 'asset' or 'shot', not {kind!r}")
        depts = self.config.setdefault("departments", {})
        listed = depts.get(kind)
        if not isinstance(listed, list):
            listed = []
        if department in listed:
            return False
        depts[kind] = list(listed) + [department]
        self.save_config()
        return True

    # -- properties --------------------------------------------------------

    def folder(self, role: str) -> str:
        """The name this project gives to a folder role (``"scenefiles"`` →
        ``"scenefiles"`` unless renamed in the layout)."""
        return folder_name(self.config, role)

    @property
    def is_prism(self) -> bool:
        """True for an adopted Prism project (``naming_style: prism`` in its
        config): names are read and written Prism's way — ``core/prism.py``."""
        return str(self.config.get("naming_style", "") or "").lower() == "prism"

    @property
    def pipeline_dir(self) -> Path:
        return self.root / self.folder("pipeline")

    @property
    def production_root(self) -> Path:
        return self.root / self.folder("production")

    @property
    def assets_root(self) -> Path:
        return self.production_root / self.folder("assets")

    @property
    def shots_root(self) -> Path:
        return self.production_root / self.folder("shots")

    @property
    def asset_departments(self) -> list[str]:
        return self.config.get("departments", {}).get("asset", [])

    @property
    def shot_departments(self) -> list[str]:
        return self.config.get("departments", {}).get("shot", [])

    @property
    def default_tasks(self) -> list[str]:
        return self.config.get("tasks", {}).get("default", [])

    # -- enumeration -------------------------------------------------------

    def list_sequences(self) -> list[str]:
        """Return sorted ``sqXXXX`` sequence directory names under Shots."""
        if self.is_prism:
            from escale.core import prism
            return prism.list_sequences(self)
        shots_root = self.shots_root
        if not shots_root.exists():
            return []
        sequences = [
            child.name
            for child in shots_root.iterdir()
            if child.is_dir() and _SEQUENCE_RE.match(child.name)
        ]
        return sorted(sequences)

    def list_assets(self, category: str | None = None) -> list:
        """Return :class:`Asset` instances found on disk.

        If *category* is given (a category code such as ``char``) only assets
        of that category are returned.
        """
        from escale.core.entity import Asset

        if self.is_prism:
            from escale.core import prism
            return prism.list_assets(self, category)
        assets_root = self.assets_root
        if not assets_root.exists():
            return []

        category_folders = self.config.get("asset_category_folders", {})
        # Map display folder name -> category code, for optional filtering.
        folder_to_code = {v: k for k, v in category_folders.items()}

        results: list = []
        for category_dir in sorted(assets_root.iterdir(), key=lambda p: p.name.lower()):
            if not category_dir.is_dir():
                continue
            dir_code = folder_to_code.get(category_dir.name)
            if category is not None and dir_code != category:
                continue
            for asset_dir in sorted(category_dir.iterdir(), key=lambda p: p.name.lower()):
                if not asset_dir.is_dir() or asset_dir.name.startswith("."):
                    continue
                try:
                    results.append(Asset.from_path(self, asset_dir))
                except Exception:
                    # Skip directories that don't parse as valid asset names.
                    continue
        return results

    def list_shots(self, sequence: str | None = None) -> list:
        """Return :class:`Shot` instances found on disk, optionally for one *sequence*."""
        from escale.core.entity import Shot

        if self.is_prism:
            from escale.core import prism
            return prism.list_shots(self, sequence)
        shots_root = self.shots_root
        if not shots_root.exists():
            return []

        if sequence is not None:
            sequences = [sequence] if (shots_root / sequence).is_dir() else []
        else:
            sequences = self.list_sequences()

        results: list = []
        for seq in sequences:
            seq_dir = shots_root / seq
            if not seq_dir.is_dir():
                continue
            for shot_dir in sorted(seq_dir.iterdir(), key=lambda p: p.name.lower()):
                if not shot_dir.is_dir() or shot_dir.name.startswith("."):
                    continue
                try:
                    results.append(Shot.from_path(self, shot_dir))
                except Exception:
                    continue
        return results
