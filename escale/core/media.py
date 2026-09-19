"""Media helpers — thumbnails, playblast paths, and media listing.

:func:`list_media` scans an entity's ``Playblasts/`` and ``Renders/``
folders and returns typed :class:`MediaItem` entries for the Media page:

- movie files in Playblasts -> ``playblast``; in Renders -> ``mov``
- image sequences (``name.####.ext``) -> ``render`` (grouped, frame range)
- single images -> ``still``

Department and version are parsed from filenames that follow the scene
naming pattern (``<entity>_<dept>_<task>_v####``); anything else lands in
the ``"media"`` pseudo-department so nothing is hidden.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from escale.core import naming

_MOVIE_EXTENSIONS = {".mov", ".mp4", ".avi", ".mkv", ".webm"}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr"}
_SEQ_RE = re.compile(r"^(?P<stem>.+?)\.(?P<frame>\d{3,6})(?P<ext>\.[A-Za-z0-9]+)$")
_VERSION_RE = re.compile(r"_v(\d{2,6})(?:[._]|$)")


@dataclass
class MediaItem:
    name: str
    type: str                      # render | playblast | mov | still
    dept: str = "media"
    version: int | None = None
    frames: tuple[int, int] | None = None
    size: int = 0
    date: datetime = field(default_factory=datetime.now)
    path: Path | None = None
    codec: str = ""
    aov: list = field(default_factory=list)
    file_count: int = 1


def get_thumbnail(entity) -> Path | None:
    """Return the entity's thumbnail image (newest in Playblasts), or ``None``."""
    return entity.thumbnail()


def playblast_path(entity, department: str, task: str, version: int) -> Path:
    """Return the conventional playblast path for an entity/dept/task/version.

    Format: ``<Playblasts>/<full_name>_<dept>_<task>_v####.mp4``.
    """
    filename = f"{entity.full_name}_{department}_{task}_v{version:04d}.mp4"
    return entity.playblasts_path() / filename


# ---------------------------------------------------------------------------
# Media listing
# ---------------------------------------------------------------------------

def _parse_dept_version(filename: str, entity_name: str) -> tuple[str | None, int | None]:
    """Best-effort dept/version from a scene-style filename."""
    try:
        parsed = naming.parse_scene_filename(filename)
        if parsed["entity_name"] == entity_name:
            return parsed["department"], parsed["version"]
    except Exception:
        pass
    dept = None
    stem = Path(filename).stem
    if stem.startswith(entity_name + "_"):
        rest = stem[len(entity_name) + 1:]
        dept = rest.split("_", 1)[0] or None
    m = _VERSION_RE.search(filename)
    return dept, (int(m.group(1)) if m else None)


def _walk_files(root: Path):
    if not root.exists():
        return
    for f in sorted(root.rglob("*")):
        if f.is_file() and not f.name.startswith("."):
            yield f


def _scan_folder(entity, root: Path, movie_type: str) -> list[MediaItem]:
    items: list[MediaItem] = []
    sequences: dict[tuple, dict] = {}

    for f in _walk_files(root):
        ext = f.suffix.lower()
        stat = f.stat()
        seq_match = _SEQ_RE.match(f.name)

        if seq_match and ext in _IMAGE_EXTENSIONS:
            stem = seq_match.group("stem")
            key = (f.parent, stem, ext)
            frame = int(seq_match.group("frame"))
            bucket = sequences.setdefault(key, {
                "frames": [], "size": 0, "mtime": 0.0, "count": 0,
            })
            bucket["frames"].append(frame)
            bucket["size"] += stat.st_size
            bucket["mtime"] = max(bucket["mtime"], stat.st_mtime)
            bucket["count"] += 1
            continue

        if ext in _MOVIE_EXTENSIONS:
            dept, version = _parse_dept_version(f.name, entity.full_name)
            items.append(MediaItem(
                name=f.stem, type=movie_type, dept=dept or "media",
                version=version, size=stat.st_size,
                date=datetime.fromtimestamp(stat.st_mtime), path=f,
                codec=ext.lstrip("."),
            ))
        elif ext in _IMAGE_EXTENSIONS:
            dept, version = _parse_dept_version(f.name, entity.full_name)
            items.append(MediaItem(
                name=f.stem, type="still", dept=dept or "media",
                version=version, size=stat.st_size,
                date=datetime.fromtimestamp(stat.st_mtime), path=f,
                codec=ext.lstrip("."),
            ))

    for (parent, stem, ext), bucket in sequences.items():
        frames = sorted(bucket["frames"])
        dept, version = _parse_dept_version(f"{stem}{ext}", entity.full_name)
        # AOV-style layout wins over filename guesses:
        # Renders/<dept>/<version>/<aov>/file.####.exr
        try:
            rel = parent.relative_to(entity.renders_path())
        except ValueError:
            rel = None
        if rel is not None and rel.parts:
            dept = rel.parts[0]
            for part in rel.parts:
                m = re.fullmatch(r"v(\d{2,6})", part)
                if m:
                    version = int(m.group(1))
        aov = [parent.name] if parent != entity.renders_path() and parent.name != dept else []
        items.append(MediaItem(
            name=stem, type="render" if bucket["count"] > 1 else "still",
            dept=dept or "media", version=version,
            frames=(frames[0], frames[-1]) if frames else None,
            size=bucket["size"], date=datetime.fromtimestamp(bucket["mtime"]),
            path=parent / f"{stem}{ext}", codec=ext.lstrip("."),
            aov=aov, file_count=bucket["count"],
        ))

    return items


def list_media(entity) -> list[MediaItem]:
    """Return every media item of *entity*, newest first."""
    items = _scan_folder(entity, entity.playblasts_path(), "playblast")
    items += _scan_folder(entity, entity.renders_path(), "mov")
    items.sort(key=lambda m: m.date, reverse=True)
    return items
