"""Directory operations: create, delete (trash), browse, and scaffolding.

Pure Python on top of :mod:`pathlib`. No GUI or DCC dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from escale.core.config import Config, folder_name, normalize_layout

# ---------------------------------------------------------------------------
# Extension classification
# ---------------------------------------------------------------------------

_SCENE_EXTENSIONS = {".hip", ".hipnc", ".hiplc", ".ma", ".mb", ".nk"}
_EXPORT_EXTENSIONS = {".usd", ".usda", ".usdc", ".usdz", ".abc", ".fbx", ".bgeo", ".sc"}
_RENDER_EXTENSIONS = {".exr"}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
_VIDEO_EXTENSIONS = {".mov", ".mp4"}

_TRASH_DIRNAME = ".trash"


@dataclass
class FolderEntry:
    """A single entry returned by :func:`browse`.

    ``entry_type`` is one of: ``folder``, ``scene``, ``export``, ``render``,
    ``image``, ``video``, ``other``.
    """

    name: str
    path: Path
    entry_type: str
    size: int = 0


def _classify_extension(suffix: str) -> str:
    """Classify a file extension into an entry type string."""
    ext = suffix.lower()
    if ext in _SCENE_EXTENSIONS:
        return "scene"
    if ext in _EXPORT_EXTENSIONS:
        return "export"
    if ext in _RENDER_EXTENSIONS:
        return "render"
    if ext in _IMAGE_EXTENSIONS:
        return "image"
    if ext in _VIDEO_EXTENSIONS:
        return "video"
    return "other"


# ---------------------------------------------------------------------------
# Basic operations
# ---------------------------------------------------------------------------

def create_directory(path: Path | str, parents: bool = True) -> Path:
    """Create a directory and return its path.

    Idempotent: succeeds if the directory already exists.
    """
    p = Path(path)
    p.mkdir(parents=parents, exist_ok=True)
    return p


def delete_directory(path: Path | str, trash: bool = True) -> None:
    """Delete a directory.

    With ``trash=True`` (default) the directory is moved to
    ``<parent>/.trash/<name>`` (a numeric suffix is appended if a trashed
    entry with that name already exists). With ``trash=False`` the directory
    is permanently removed.

    Raises :class:`FileNotFoundError` if *path* does not exist.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Directory not found: {p}")

    if trash:
        trash_dir = p.parent / _TRASH_DIRNAME
        trash_dir.mkdir(parents=True, exist_ok=True)
        dest = trash_dir / p.name
        if dest.exists():
            suffix = 1
            while (trash_dir / f"{p.name}_{suffix}").exists():
                suffix += 1
            dest = trash_dir / f"{p.name}_{suffix}"
        p.rename(dest)
    else:
        import shutil

        shutil.rmtree(p)


def browse(path: Path | str) -> list[FolderEntry]:
    """Return a sorted list of :class:`FolderEntry` for the children of *path*.

    Directories are classified as ``folder``; files are classified by
    extension. Entries are sorted with folders first, then files, each
    alphabetically (case-insensitive). Returns an empty list for a path that
    does not exist.
    """
    p = Path(path)
    if not p.exists() or not p.is_dir():
        return []

    entries: list[FolderEntry] = []
    for child in p.iterdir():
        if child.is_dir():
            entries.append(FolderEntry(name=child.name, path=child, entry_type="folder", size=0))
        else:
            try:
                size = child.stat().st_size
            except OSError:
                size = 0
            entries.append(
                FolderEntry(
                    name=child.name,
                    path=child,
                    entry_type=_classify_extension(child.suffix),
                    size=size,
                )
            )

    entries.sort(key=lambda e: (e.entry_type != "folder", e.name.lower()))
    return entries


# ---------------------------------------------------------------------------
# Scaffolding
# ---------------------------------------------------------------------------

def scaffold_project(root: Path | str, config: dict) -> list[Path]:
    """Create the project folder hierarchy from *config* (see
    :func:`escale.core.config.normalize_layout` for the keys).

    Creates:
      * the top-level ``folder_hierarchy`` folders,
      * ``pipeline_subfolders`` under the pipeline folder,
      * ``production_subfolders`` under the production folder,
      * ``asset_category_folders`` under the assets folder.

    Persists *config* via :meth:`Config.save` and returns every created path.
    """
    root_path = Path(root)
    normalize_layout(config)
    created: list[Path] = [create_directory(root_path)]

    for folder in config.get("folder_hierarchy", []):
        created.append(create_directory(root_path / folder))

    pipeline_root = root_path / folder_name(config, "pipeline")
    for sub in config.get("pipeline_subfolders", []):
        created.append(create_directory(pipeline_root / sub))

    production_root = root_path / folder_name(config, "production")
    for sub in config.get("production_subfolders", []):
        created.append(create_directory(production_root / sub))

    assets_root = production_root / folder_name(config, "assets")
    for name in config.get("asset_category_folders", {}).values():
        created.append(create_directory(assets_root / name))

    Config.save(root_path, config)
    return created


def scaffold_entity(entity_path: Path | str, subfolders: list[str]) -> list[Path]:
    """Create an entity folder and its *subfolders*. Returns created paths."""
    base = Path(entity_path)
    created: list[Path] = [create_directory(base)]
    for sub in subfolders:
        created.append(create_directory(base / sub))
    return created
