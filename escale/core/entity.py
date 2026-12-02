"""Asset & Shot entities — creation, paths, departments/tasks, thumbnails."""

from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path

from escale.core import folder_ops, naming
from escale.core.config import Config
from escale.core.exceptions import EntityExistsError, NamingError

log = logging.getLogger(__name__)

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}

DEFAULT_TASK = "main"   # the task every department starts with


def _prism_style(project) -> bool:
    """True when the project follows Prism's naming (``core/prism.py``): the
    asset, shot and task names are then free, not PROTOCOL's."""
    config = getattr(project, "config", None) or {}
    return str(config.get("naming_style", "") or "").lower() == "prism"


def _list_subdirs(path: Path) -> list[str]:
    """Return sorted names of immediate subdirectories of *path* (skipping dotdirs)."""
    if not path.exists():
        return []
    return sorted(
        child.name
        for child in path.iterdir()
        if child.is_dir() and not child.name.startswith(".")
    )


def _newest_image(directory: Path) -> Path | None:
    """Return the most recently modified image file under *directory* (recursive)."""
    if not directory.exists():
        return None
    images = [
        f
        for f in directory.rglob("*")
        if f.is_file() and f.suffix.lower() in _IMAGE_EXTENSIONS
    ]
    if not images:
        return None
    return max(images, key=lambda f: f.stat().st_mtime)


class _EntityBase:
    """Shared path/department/task/thumbnail behaviour for Asset and Shot."""

    project: object
    name: str
    has_textures = True      # shots switch this off (no textures folder)

    @property
    def full_name(self) -> str:  # pragma: no cover - overridden
        raise NotImplementedError

    @property
    def path(self) -> Path:  # pragma: no cover - overridden
        raise NotImplementedError

    # -- subfolder paths ---------------------------------------------------

    def department_path(self, department: str) -> Path:
        return self.path / self.project.folder("scenefiles") / department

    def scenefiles_path(self, department: str, task: str) -> Path:
        return self.department_path(department) / task

    def export_path(self) -> Path:
        return self.path / self.project.folder("export")

    def renders_path(self) -> Path:
        return self.path / self.project.folder("renders")

    def playblasts_path(self) -> Path:
        return self.path / self.project.folder("playblasts")

    # -- enumeration -------------------------------------------------------

    def list_departments(self) -> list[str]:
        return _list_subdirs(self.path / self.project.folder("scenefiles"))

    def list_tasks(self, department: str) -> list[str]:
        return _list_subdirs(self.department_path(department))

    def create_department(self, department: str) -> Path:
        """Create ``scenefiles/<department>`` (empty — no task yet) and return it.

        Letters and digits only; an existing folder raises
        :class:`EntityExistsError`.
        """
        department = department.strip()
        ok, why = naming.validate_department_name(department)
        if not ok:
            raise NamingError(why)
        directory = self.department_path(department)
        if directory.exists():
            raise EntityExistsError(
                f"Department '{department}' already exists on {self.full_name}")
        folder_ops.create_directory(directory)
        log.info("created department %s for %s", department, self.full_name)
        return directory

    def create_task(self, department: str, task: str = DEFAULT_TASK) -> Path:
        """Create ``scenefiles/<department>/<task>`` and return it.

        The task name must be camelCase (``main``, ``review``, ``layoutA``);
        an existing task raises :class:`EntityExistsError`.
        """
        task = task.strip()
        if _prism_style(self.project):               # Prism: free task names
            from escale.core import prism
            task = prism.validate_task(task)
        elif not naming.validate_camel_case(task):
            raise NamingError(
                f"Task name '{task}' must be camelCase (start lowercase, "
                f"no spaces/special chars)")
        directory = self.scenefiles_path(department, task)
        if directory.exists():
            raise EntityExistsError(
                f"Task '{task}' already exists in {department}")
        folder_ops.create_directory(directory)
        log.info("created task %s/%s for %s", department, task, self.full_name)
        return directory

    # -- media -------------------------------------------------------------

    def thumbnail(self) -> Path | None:
        """Return the newest image in Playblasts, or ``None``."""
        return _newest_image(self.playblasts_path())

    # -- deletion ----------------------------------------------------------

    def delete(self, trash: bool = True) -> None:
        folder_ops.delete_directory(self.path, trash=trash)

    # -- internal scaffolding helper --------------------------------------

    def _scaffold(self, created_by: str = "") -> None:
        """Build the subfolder tree and write the metadata sidecar."""
        subfolders = list(self.project.config.get("entity_subfolders", []))
        if not self.has_textures:
            textures = self.project.folder("textures")
            subfolders = [s for s in subfolders if s != textures]
        folder_ops.scaffold_entity(self.path, subfolders)
        Config.set_entity_metadata(
            self.path,
            {
                "created": datetime.now().isoformat(),
                "created_by": created_by,
            },
        )


class Asset(_EntityBase):
    """An asset (character, prop, environment, cluster, or library item).

    *subfolder* is where it is filed inside its category folder
    (``"crowd/elite"`` → ``assets/character/crowd/elite/ADP_char_soldier``);
    empty for an asset sitting directly in the category, as most do. It only
    places the asset on disk — the asset's name does not change."""

    def __init__(self, project, category: str, name: str, variant: dict | None = None,
                 subfolder: str = ""):
        self.project = project
        self.category = category
        self.name = name
        self.variant = variant
        self.subfolder = "/".join(
            p for p in str(subfolder or "").replace("\\", "/").split("/") if p)

    # -- identity ----------------------------------------------------------

    @property
    def full_name(self) -> str:
        base = naming.build_asset_name(self.project.abbreviation, self.category, self.name)
        if self.variant:
            base = f"{base}_{self.variant['lod']}{self.variant['geo']}"
        return base

    @property
    def display_category(self) -> str:
        folders = self.project.config.get("asset_category_folders", {})
        return folders.get(self.category, self.category)

    @property
    def folder(self) -> str:
        """Where the asset sits in the asset tree: its category, then its
        sub-folders — ``char`` or ``char/crowd/elite``."""
        return f"{self.category}/{self.subfolder}" if self.subfolder else self.category

    @property
    def path(self) -> Path:
        base = self.project.assets_root / self.display_category
        return base / self.subfolder / self.full_name if self.subfolder \
            else base / self.full_name

    # -- construction ------------------------------------------------------

    @classmethod
    def create(cls, project, category: str, name: str, variant: dict | None = None,
               subfolder: str = "") -> "Asset":
        """Create the asset's folders. *subfolder* files it in a sub-folder
        of its category (created on the way, each name checked). An asset
        name is unique in the project, whatever folder it is in."""
        if cls is Asset and _prism_style(project):
            from escale.core import prism
            folder = "/".join(p for p in (category, subfolder) if p)
            return prism.PrismAsset.create(project, folder, name)
        asset = cls(project, category, name, variant,
                    "/".join(naming.split_folder(subfolder)))
        if asset.path.exists():
            raise EntityExistsError(f"Asset already exists: {asset.full_name}")
        twin = next((a for a in project.list_assets()
                     if a.full_name == asset.full_name), None)
        if twin is not None:
            raise EntityExistsError(
                f"Asset already exists: {asset.full_name} (in {twin.folder})")
        asset._scaffold()
        log.info("created asset %s at %s", asset.full_name, asset.path)
        return asset

    @classmethod
    def from_path(cls, project, path: Path | str) -> "Asset":
        """Reconstruct an :class:`Asset` from a folder path by parsing its name."""
        if cls is Asset and _prism_style(project):
            from escale.core import prism
            return prism.PrismAsset.from_path(project, path)
        p = Path(path)
        parsed = naming.parse_asset_name(p.name)
        subfolder = ""
        try:    # assets/<category folder>/<sub-folders…>/<asset>
            rel = Path(os.path.relpath(p.parent, project.assets_root)).parts
            if rel and rel[0] not in (os.pardir, os.curdir):
                subfolder = "/".join(rel[1:])
        except (ValueError, AttributeError, TypeError):
            pass
        return cls(
            project,
            category=parsed["category"],
            name=parsed["name"],
            variant=parsed["variant"],
            subfolder=subfolder,
        )

    # -- asset-specific paths ---------------------------------------------

    def textures_path(self) -> Path:
        return self.path / self.project.folder("textures")


class Shot(_EntityBase):
    """A shot, identified by sequence + shot number (``sq0010_sh0010``)."""

    has_textures = False

    def __init__(self, project, sequence, shot):
        self.project = project
        self.sequence = _normalize_sequence(sequence)
        self.name = _normalize_shot(shot)

    # -- identity ----------------------------------------------------------

    @property
    def full_name(self) -> str:
        return f"{self.sequence}_{self.name}"

    @property
    def path(self) -> Path:
        return self.project.shots_root / self.sequence / self.full_name

    # -- construction ------------------------------------------------------

    @classmethod
    def create(cls, project, sequence, shot) -> "Shot":
        if cls is Shot and _prism_style(project):
            from escale.core import prism
            return prism.PrismShot.create(project, sequence, shot)
        shot_obj = cls(project, sequence, shot)
        if shot_obj.path.exists():
            raise EntityExistsError(f"Shot already exists: {shot_obj.full_name}")
        shot_obj._scaffold()
        log.info("created shot %s at %s", shot_obj.full_name, shot_obj.path)
        return shot_obj

    @classmethod
    def from_path(cls, project, path: Path | str) -> "Shot":
        """Reconstruct a :class:`Shot` from a folder path (``<seq>_<shot>``)."""
        if cls is Shot and _prism_style(project):
            from escale.core import prism
            return prism.PrismShot.from_path(project, path)
        p = Path(path)
        parsed = naming.parse_shot_name(p.name)
        return cls(project, parsed["sequence"], parsed["shot"])


# ---------------------------------------------------------------------------
# Normalization helpers (accept ints or strings -> sqXXXX / shXXXX)
# ---------------------------------------------------------------------------

def _normalize_sequence(value) -> str:
    """Normalize a sequence identifier to ``sqXXXX``."""
    if isinstance(value, int):
        return f"sq{value:04d}"
    text = str(value).strip()
    if text.startswith("sq"):
        digits = text[2:]
        if not digits.isdigit():
            raise NamingError(f"Invalid sequence '{value}'")
        return f"sq{int(digits):04d}"
    if text.isdigit():
        return f"sq{int(text):04d}"
    raise NamingError(f"Invalid sequence '{value}'")


def _normalize_shot(value) -> str:
    """Normalize a shot identifier to ``shXXXX``."""
    if isinstance(value, int):
        return f"sh{value:04d}"
    text = str(value).strip()
    if text.startswith("sh"):
        digits = text[2:]
        if not digits.isdigit():
            raise NamingError(f"Invalid shot '{value}'")
        return f"sh{int(digits):04d}"
    if text.isdigit():
        return f"sh{int(text):04d}"
    raise NamingError(f"Invalid shot '{value}'")


# ---------------------------------------------------------------------------
# Type helpers
# ---------------------------------------------------------------------------

def is_asset(entity) -> bool:
    return isinstance(entity, Asset)


def is_shot(entity) -> bool:
    return isinstance(entity, Shot)
