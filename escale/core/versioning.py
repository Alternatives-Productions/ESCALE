"""Auto-increment scene-file versioning.

Versions live under ``<entity>/Scenefiles/<dept>/<task>/`` as
``<full_name>_<dept>_<task>_v####.ext``. Comments/users are stored in a
``.escale.yaml`` sidecar in that directory under a ``versions`` mapping.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from escale.core import naming
from escale.core.config import Config

log = logging.getLogger(__name__)

_META_FILENAME = ".escale.yaml"


@dataclass
class VersionInfo:
    version: int
    filename: str
    path: Path
    date: datetime
    size: int
    user: str = ""
    comment: str = ""


def _version_key(version: int) -> str:
    """Return the sidecar key for a version number, e.g. ``v0003``."""
    return f"v{version:04d}"


def _read_versions_meta(directory: Path) -> dict:
    """Return the ``versions`` mapping from the directory's sidecar (or empty)."""
    meta = Config.get_entity_metadata(directory)
    versions = meta.get("versions")
    return versions if isinstance(versions, dict) else {}


def list_versions(entity, department: str, task: str) -> list[VersionInfo]:
    """Return :class:`VersionInfo` for every scene-file version, sorted by version.

    Files are matched by parsing each filename and confirming the entity name
    matches ``entity.full_name``. Comment/user are read from the sidecar.
    """
    directory = entity.scenefiles_path(department, task)
    if not directory.exists():
        return []

    versions_meta = _read_versions_meta(directory)
    results: list[VersionInfo] = []

    for f in directory.iterdir():
        if not f.is_file() or f.name == _META_FILENAME:
            continue
        try:
            parsed = naming.parse_scene_filename(f.name)
        except Exception:
            continue
        if parsed["entity_name"] != entity.full_name:
            continue

        stat = f.stat()
        key = _version_key(parsed["version"])
        sidecar = versions_meta.get(key, {}) if isinstance(versions_meta, dict) else {}
        date = _resolve_date(sidecar, stat)

        results.append(
            VersionInfo(
                version=parsed["version"],
                filename=f.name,
                path=f,
                date=date,
                size=stat.st_size,
                user=sidecar.get("user", "") if isinstance(sidecar, dict) else "",
                comment=sidecar.get("comment", "") if isinstance(sidecar, dict) else "",
            )
        )

    results.sort(key=lambda v: v.version)
    return results


def _resolve_date(sidecar: dict, stat) -> datetime:
    """Prefer a sidecar ISO date string; fall back to file mtime."""
    if isinstance(sidecar, dict):
        raw = sidecar.get("date")
        if isinstance(raw, datetime):
            return raw
        if isinstance(raw, str):
            try:
                return datetime.fromisoformat(raw)
            except ValueError:
                pass
    return datetime.fromtimestamp(stat.st_mtime)


def get_latest_version(entity, department: str, task: str) -> int | None:
    """Return the highest existing version number, or ``None`` if there are none."""
    versions = list_versions(entity, department, task)
    if not versions:
        return None
    return versions[-1].version


def get_next_version(entity, department: str, task: str) -> int:
    """Return the next version number to use (latest + 1, or 1)."""
    latest = get_latest_version(entity, department, task)
    return 1 if latest is None else latest + 1


def save_version(
    entity,
    department: str,
    task: str,
    extension: str,
    source_path: Path | str | None = None,
    comment: str = "",
    user: str = "",
) -> Path:
    """Create the next scene-file version and return its path.

    Copies *source_path* into place if provided, otherwise writes an empty
    file. Stores comment/user/date in the directory's sidecar.
    """
    version = get_next_version(entity, department, task)
    filename = naming.build_scene_filename(entity.full_name, department, task, version, extension)
    directory = entity.scenefiles_path(department, task)
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / filename

    if source_path is not None:
        shutil.copy2(Path(source_path), dest)
    else:
        dest.touch()

    # Record metadata under versions/<vXXXX> in the directory sidecar.
    existing = Config.get_entity_metadata(directory)
    versions = existing.get("versions")
    if not isinstance(versions, dict):
        versions = {}
    versions[_version_key(version)] = {
        "comment": comment,
        "user": user,
        "date": datetime.now().isoformat(),
    }
    Config.set_entity_metadata(directory, {"versions": versions})

    log.info("saved version %s (%s)", dest, user or "no user")
    return dest
