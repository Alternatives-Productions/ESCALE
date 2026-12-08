"""Auto-increment scene-file versioning.

Versions live under ``<entity>/scenefiles/<dept>/<task>/`` as
``<full_name>_<dept>_<task>_v01.001.ext`` (major.minor — see naming.Version). Comments/users are stored in a
``.escale.yaml`` sidecar in that directory under a ``versions`` mapping.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from escale.core import filetypes, naming
from escale.core.config import Config
from escale.core.naming import FIRST_VERSION, Version

log = logging.getLogger(__name__)

_META_FILENAME = ".escale.yaml"


@dataclass
class VersionInfo:
    version: Version          # major.minor
    filename: str
    path: Path
    date: datetime
    size: int
    user: str = ""
    comment: str = ""


@dataclass
class FileInfo:
    """Any file found in a task folder — conforming to PROTOCOL or not."""

    filename: str
    path: Path
    date: datetime
    size: int
    dcc: str                 # filetypes id ("blender", "houdini", "other"…)
    dcc_label: str
    version: Version | None  # parsed from the name when there is one
    conforms: bool           # a proper entityName_dept_task_v01.001.ext
    user: str = ""
    comment: str = ""


def _version_key(version) -> str:
    """The sidecar key for a version, e.g. ``v01.001``."""
    return Version.parse(version).key


def _sidecar_for(versions_meta: dict, version) -> dict:
    """This version's sidecar entry — today's key, or the ``v0003`` /
    ``v2.0.1`` keys files saved by earlier versions of ESCALE were
    recorded under."""
    if not isinstance(versions_meta, dict):
        return {}
    version = Version.parse(version)
    entry = versions_meta.get(version.key)
    if entry is None and version.minor == 0:
        entry = versions_meta.get(f"v{version.major:04d}")
    if entry is None:
        for key, value in versions_meta.items():
            try:
                if Version.parse(key) == version:
                    entry = value
                    break
            except Exception:
                continue
    return entry if isinstance(entry, dict) else {}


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
    if _prism(entity):
        return [VersionInfo(version=i.version, filename=i.filename, path=i.path,
                            date=i.date, size=i.size, user=i.user, comment=i.comment)
                for i in _prism_files(directory, known_only=True) if i.version is not None]

    versions_meta = _read_versions_meta(directory)
    results: list[VersionInfo] = []

    for f in directory.iterdir():
        if not f.is_file() or f.name == _META_FILENAME:
            continue
        try:
            parsed = _convention(entity).parse_scene(f.name, entity.full_name)
        except Exception:
            continue
        if parsed["entity_name"] != entity.full_name:
            continue

        stat = f.stat()
        sidecar = _sidecar_for(versions_meta, parsed["version"])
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


def list_files(entity, department: str, task: str,
               known_only: bool = True) -> list[FileInfo]:
    """The software files in the task folder (hidden files and the sidecar
    aside; with *known_only* every file whose software ``filetypes`` does not
    know is left out too), newest version last, with the software detected
    and — for files that follow PROTOCOL — the sidecar's user/comment. Use
    this to *see* what is on disk; :func:`list_versions` is the strict view
    that drives versioning."""
    directory = entity.scenefiles_path(department, task)
    if not directory.exists():
        return []
    if _prism(entity):
        return _prism_files(directory, known_only)
    versions_meta = _read_versions_meta(directory)
    results: list[FileInfo] = []
    for f in directory.iterdir():
        if not f.is_file() or f.name.startswith("."):
            continue
        conforms = False
        version = None
        try:
            parsed = _convention(entity).parse_scene(f.name, entity.full_name)
            version = parsed["version"]
            conforms = parsed["entity_name"] == entity.full_name
        except Exception:
            version = naming.guess_version(f.name)
            if version is not None:
                version = _convention(entity).version(version)
        stat = f.stat()
        sidecar = _sidecar_for(versions_meta, version) \
            if conforms and version is not None else {}
        kind = filetypes.detect(f)
        if known_only and not kind.known:
            continue
        results.append(FileInfo(
            filename=f.name, path=f, date=_resolve_date(sidecar, stat),
            size=stat.st_size, dcc=kind.id, dcc_label=kind.label,
            version=version, conforms=conforms,
            user=str(sidecar.get("user", "") or ""),
            comment=str(sidecar.get("comment", "") or ""),
        ))
    results.sort(key=lambda i: (i.version is None, i.version or 0, i.date, i.filename))
    return results


# A file still being copied must not be renamed under the copy: one touched
# less than this many seconds ago is left for the next look.
ADOPT_SETTLE = 5.0
# Software files that are not scenes: they are named by other rules.
ADOPT_SKIP = (".hda", ".hdanc", ".hdalc", ".sbsar")


def adopt_files(entity, department: str, task: str, user: str = "",
                settle: float = ADOPT_SETTLE, now: float | None = None) -> list:
    """Bring the loose scene files of a task into the pipeline: a file put
    there by hand, whose name is not the one the naming convention gives,
    **is renamed as the next version of the task** — and noted like any
    saved version (who, when, the name it came with). Returns
    ``[(old name, new name), …]``.

    Only files of the studio's softwares are taken (``filetypes``), scenes
    only (not a digital asset); a file touched in the last *settle* seconds
    is left for the next look, so a copy under way is never renamed half
    done. Oldest first: several loose files become successive versions.
    A Prism project keeps Prism's names."""
    import time

    if _prism(entity):
        return []
    now = time.time() if now is None else now
    loose = []
    for info in list_files(entity, department, task, known_only=True):
        if info.conforms or info.path.suffix.lower() in ADOPT_SKIP:
            continue
        try:
            touched = info.path.stat().st_mtime
        except OSError:
            continue
        if now - touched < settle:
            continue
        loose.append((touched, info.filename, info))
    done = []
    for _touched, _name, info in sorted(loose, key=lambda item: item[:2]):
        extension = filetypes.detect(info.path).extension or info.path.suffix
        version, target = plan_version(entity, department, task, extension, "minor")
        try:
            if target.exists():
                continue
            info.path.rename(target)
        except OSError as exc:
            log.warning("could not bring %s into the pipeline: %s", info.path, exc)
            continue
        record_version(entity, department, task, version,
                       comment=f"renamed from {info.filename}", user=user)
        log.info("brought %s into the pipeline as %s", info.filename, target.name)
        done.append((info.filename, target.name))
    return done


def _convention(entity):
    """The naming convention of the entity's project (``core/convention.py``)."""
    from escale.core import convention

    return convention.of(entity)


def _prism(entity) -> bool:
    return bool(getattr(getattr(entity, "project", None), "is_prism", False))


def _prism_files(directory: Path, known_only: bool) -> list[FileInfo]:
    """A Prism task folder: every software file carrying a version is a
    version (whatever its name pattern); comment and user come from ESCALE's
    sidecar, else from the ``versioninfo`` file Prism wrote beside it."""
    from escale.core import prism

    versions_meta = _read_versions_meta(directory)
    results: list[FileInfo] = []
    for f, version in prism.scene_files(directory):
        kind = filetypes.detect(f)
        if known_only and not kind.known:
            continue
        stat = f.stat()
        sidecar = _sidecar_for(versions_meta, version) if version is not None else {}
        if not sidecar and version is not None:
            sidecar = prism._prism_info(f)
        results.append(FileInfo(
            filename=f.name, path=f,
            date=prism.resolve_date(sidecar, datetime.fromtimestamp(stat.st_mtime)),
            size=stat.st_size, dcc=kind.id, dcc_label=kind.label,
            version=version, conforms=version is not None,
            user=str(sidecar.get("user", "") or ""),
            comment=str(sidecar.get("comment", "") or "")))
    results.sort(key=lambda i: (i.version is None, i.version or 0, i.date, i.filename))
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


def get_latest_version(entity, department: str, task: str) -> Version | None:
    """The highest existing version, or ``None`` if there are none."""
    versions = list_versions(entity, department, task)
    if not versions:
        return None
    return versions[-1].version


def get_next_version(entity, department: str, task: str,
                     bump: str = "minor") -> Version:
    """The version the next save gets: ``v01.001`` for a first save, else the
    latest bumped on *bump* (``minor`` — the default everyday save — or
    ``major``, a new take)."""
    latest = get_latest_version(entity, department, task)
    if _prism(entity):
        from escale.core import prism
        return prism.FIRST_VERSION if latest is None else latest.bump(bump)
    return _convention(entity).version(
        FIRST_VERSION if latest is None else latest.bump(bump))


def plan_version(entity, department: str, task: str, extension: str,
                 bump: str = "minor") -> tuple[Version, Path]:
    """What the next save of a task will be — its version and the full path
    of its file — **without creating anything**. For a software that writes
    the file itself (Houdini saving its own scene): plan, let it save there,
    then :func:`record_version`."""
    version = get_next_version(entity, department, task, bump)
    if _prism(entity):
        from escale.core import prism
        filename = prism.scene_filename(entity, department, task, version, extension)
    else:
        filename = _convention(entity).scene_filename(
            entity.full_name, department, task, version, extension)
    return version, entity.scenefiles_path(department, task) / filename


def record_version(entity, department: str, task: str, version, comment: str = "",
                   user: str = "") -> None:
    """Write who saved a version, when and why in the task folder's sidecar
    (``versions: {v01.001: {...}}``) — the note every saved version has."""
    directory = entity.scenefiles_path(department, task)
    directory.mkdir(parents=True, exist_ok=True)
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


def save_version(
    entity,
    department: str,
    task: str,
    extension: str,
    source_path: Path | str | None = None,
    comment: str = "",
    user: str = "",
    bump: str = "minor",
) -> Path:
    """Create the next scene-file version and return its path.

    *bump* picks the step (``minor`` by default, ``major``).
    Copies *source_path* into place if provided, otherwise writes an empty
    file. Stores comment/user/date in the directory's sidecar.
    """
    version, dest = plan_version(entity, department, task, extension, bump)
    dest.parent.mkdir(parents=True, exist_ok=True)

    if source_path is not None:
        shutil.copy2(Path(source_path), dest)
    else:
        dest.touch()

    record_version(entity, department, task, version, comment, user)
    log.info("saved version %s (%s)", dest, user or "no user")
    return dest
