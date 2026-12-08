"""Project management: create, load, and enumerate assets/shots/sequences."""

from __future__ import annotations

from pathlib import Path

from escale.core import folder_ops
from escale.core.config import CONFIG_FILENAME, Config, folder_name, normalize_layout
from escale.core.exceptions import ProjectNotFoundError
from escale.core.naming import MAX_FOLDER_DEPTH



def _subdirs(folder: Path) -> list:
    """The sub-folders of *folder*, hidden ones aside, sorted without case."""
    try:
        return sorted((c for c in folder.iterdir()
                       if c.is_dir() and not c.name.startswith(".")),
                      key=lambda p: p.name.lower())
    except OSError:
        return []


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
    def convention(self):
        """The project's naming convention — THE PROTOCOL's names, with what
        this project changed (``core/convention.py``). Everything that
        builds or reads a name asks it."""
        from escale.core import convention

        return convention.for_project(self)

    @property
    def is_prism(self) -> bool:
        """True for an adopted Prism project (``naming_style: prism`` in its
        config): names are read and written Prism's way — ``core/prism.py``."""
        return str(self.config.get("naming_style", "") or "").lower() == "prism"

    @property
    def abbreviation_locked(self) -> bool:
        """True once the abbreviation is written on disk: it starts the name
        of every asset, of its folder and of its files, and nothing renames
        those. Changing it then would leave every asset pointing at a folder
        that does not exist — so it is locked as soon as one asset is made.
        (An adopted Prism project writes no abbreviation in its names.)"""
        if self.is_prism:
            return False
        try:
            if "PROJECT_ABBR" not in str(self.convention.asset_template):
                return False
            return bool(self.list_assets())
        except Exception:   # a project that cannot be read: nothing is changed in it
            return True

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
            if child.is_dir() and self.convention.is_sequence_name(child.name)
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

        def walk(folder: Path, depth: int) -> None:
            for child in _subdirs(folder):
                try:
                    results.append(Asset.from_path(self, child))
                except Exception:
                    # not an asset name: a sub-folder that groups assets
                    if depth < MAX_FOLDER_DEPTH:
                        walk(child, depth + 1)

        for category_dir in _subdirs(assets_root):
            dir_code = folder_to_code.get(category_dir.name)
            if category is not None and dir_code != category:
                continue
            walk(category_dir, 0)
        return results

    # -- asset folders -------------------------------------------------------

    def asset_folder_path(self, folder: str) -> Path:
        """The directory of a place in the asset tree: ``char`` → the
        category folder, ``char/crowd`` → its sub-folder ``crowd``. (In a
        Prism project the tree is the folders themselves.)"""
        parts = [p for p in str(folder or "").replace("\\", "/").split("/") if p]
        if not parts:
            return self.assets_root
        if not self.is_prism:
            names = self.config.get("asset_category_folders", {})
            parts[0] = names.get(parts[0], parts[0])
        return self.assets_root.joinpath(*parts)

    def list_asset_folders(self) -> list[str]:
        """Every sub-folder of the asset tree that is not an asset — the
        empty ones included, so a folder made for later shows up: ``["char/
        crowd", "char/crowd/elite", …]``. Category folders themselves are
        not listed (a Prism project has no categories: all its folders are)."""
        if self.is_prism:
            from escale.core import prism
            return prism.list_asset_folders(self)
        found: list[str] = []
        code_of = {v: k for k, v in self.config.get("asset_category_folders", {}).items()}

        def walk(folder: Path, path: str, depth: int) -> None:
            for child in _subdirs(folder):
                if self.convention.is_asset_name(child.name) or depth >= MAX_FOLDER_DEPTH:
                    continue
                found.append(f"{path}/{child.name}")
                walk(child, f"{path}/{child.name}", depth + 1)

        for category_dir in _subdirs(self.assets_root):
            walk(category_dir, code_of.get(category_dir.name, category_dir.name), 0)
        return found

    def create_asset_folder(self, folder: str) -> Path:
        """Create an (empty) sub-folder in the asset tree and return it:
        ``char/crowd`` makes ``crowd`` in the character category, ``char/
        crowd/elite`` a folder inside it. Raises :class:`NamingError` on a
        bad name, :class:`EntityExistsError` when it is already there."""
        from escale.core import naming
        from escale.core.exceptions import EntityExistsError, NamingError

        parts = [p.strip() for p in str(folder or "").replace("\\", "/").split("/")
                 if p.strip()]
        if self.is_prism:
            from escale.core import prism
            for part in parts:
                prism.validate_task(part)            # the same free-name rule
            if not parts:
                raise NamingError("Give the folder a name")
        else:
            if len(parts) < 2:
                raise NamingError(
                    "A sub-folder lives inside a category: character/crowd")
            for part in naming.split_folder("/".join(parts[1:])):
                if self.convention.is_asset_name(part):
                    raise NamingError(
                        f"'{part}' reads as an asset name: pick another folder name")
        target = self.asset_folder_path("/".join(parts))
        if target.exists():
            raise EntityExistsError(f"Folder already exists: {'/'.join(parts)}")
        folder_ops.create_directory(target)
        return target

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
