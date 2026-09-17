"""Media helpers — thumbnails and playblast path generation."""

from __future__ import annotations

from pathlib import Path


def get_thumbnail(entity) -> Path | None:
    """Return the entity's thumbnail image (newest in Playblasts), or ``None``."""
    return entity.thumbnail()


def playblast_path(entity, department: str, task: str, version: int) -> Path:
    """Return the conventional playblast path for an entity/dept/task/version.

    Format: ``<Playblasts>/<full_name>_<dept>_<task>_v####.mp4``.
    """
    filename = f"{entity.full_name}_{department}_{task}_v{version:04d}.mp4"
    return entity.playblasts_path() / filename
