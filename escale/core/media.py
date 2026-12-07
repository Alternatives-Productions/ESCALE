"""Media helpers — identifiers and their versions, thumbnails, listing.

**Identifiers** (THE PROTOCOL, note *Renders*): every watchable output is
filed under an identifier — ``beauty``, ``char01``, ``slapComp``, ``QC``,
``comp``… — and versioned inside it::

    <entity>/renders/<identifier>/v0003/<files>

A new publish under an identifier opens the next ``v####`` folder (one
counter per identifier). The catalog is :data:`MEDIA_IDENTIFIERS`, extended
per project by ``project_config.yaml`` → ``media_identifiers``; any folder
already on disk counts too — the folders are the database.
:func:`publish_media` / :func:`list_media_versions` / :func:`loose_media`
are the Media page's API.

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

import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from escale.core import naming
from escale.core.config import Config
from escale.core.exceptions import MediaError

log = logging.getLogger(__name__)

_MOVIE_EXTENSIONS = {".mov", ".mp4", ".avi", ".mkv", ".webm", ".m4v", ".mxf"}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr",
                     ".tga", ".dpx", ".hdr", ".bmp"}
_SEQ_RE = re.compile(r"^(?P<stem>.+?)\.(?P<frame>\d{3,6})(?P<ext>\.[A-Za-z0-9]+)$")
_VERSION_RE = re.compile(r"_v(\d{2,6})(?:[._]|$)")


# THE PROTOCOL's identifiers (vault note *Renders*), by family. ``QC`` and
# ``comp`` are the review ones. Order is the menu order.
MEDIA_IDENTIFIERS: dict[str, str] = {
    "beauty": "3D", "char01": "3D", "char02": "3D",
    "env01": "3D", "env02": "3D", "env03": "3D",
    "fx01": "3D", "fx02": "3D", "denoise": "3D",
    "slapComp": "2D", "wipComp": "2D", "rotoPrep": "2D", "roto": "2D",
    "finalComp": "2D",
    "QC": "Review", "comp": "Review",
}
IDENTIFIERS_KEY = "media_identifiers"   # project config: custom identifiers
CUSTOM_FAMILY = "Custom"
MEDIA_VERSION_PAD = 4                   # renders keep v0003 (PROTOCOL Versioning)
_IDENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")   # no spaces, no underscores
_MEDIA_VERSION_DIR_RE = re.compile(r"^v(\d+)$")
_META_FILENAME = ".escale.yaml"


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
    first: Path | None = None      # a real file to play / preview (first frame)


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


def _scan_folder(entity, root: Path, movie_type: str,
                 files=None) -> list[MediaItem]:
    """Typed items for every file under *root* (or only *files*)."""
    items: list[MediaItem] = []
    sequences: dict[tuple, dict] = {}

    for f in (_walk_files(root) if files is None else files):
        ext = f.suffix.lower()
        stat = f.stat()
        seq_match = _SEQ_RE.match(f.name)

        if seq_match and ext in _IMAGE_EXTENSIONS:
            stem = seq_match.group("stem")
            key = (f.parent, stem, ext)
            frame = int(seq_match.group("frame"))
            bucket = sequences.setdefault(key, {
                "frames": [], "size": 0, "mtime": 0.0, "count": 0, "first": None,
            })
            if not bucket["frames"] or frame < min(bucket["frames"]):
                bucket["first"] = f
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
                codec=ext.lstrip("."), first=f,
            ))
        elif ext in _IMAGE_EXTENSIONS:
            dept, version = _parse_dept_version(f.name, entity.full_name)
            items.append(MediaItem(
                name=f.stem, type="still", dept=dept or "media",
                version=version, size=stat.st_size,
                date=datetime.fromtimestamp(stat.st_mtime), path=f,
                codec=ext.lstrip("."), first=f,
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
            aov=aov, file_count=bucket["count"], first=bucket["first"],
        ))

    return items


def list_media(entity) -> list[MediaItem]:
    """Return every media item of *entity*, newest first."""
    items = _scan_folder(entity, entity.playblasts_path(), "playblast")
    items += _scan_folder(entity, entity.renders_path(), "mov")
    items.sort(key=lambda m: m.date, reverse=True)
    return items


# ---------------------------------------------------------------------------
# Identifiers + versions:  renders/<identifier>/v0003/
# ---------------------------------------------------------------------------

@dataclass
class MediaVersion:
    """One publish of an identifier: the ``v0003`` folder and what is in it."""

    identifier: str
    version: int
    path: Path                     # the v#### folder
    items: list                    # MediaItem, newest first
    date: datetime
    comment: str = ""
    user: str = ""

    @property
    def text(self) -> str:
        """``v0003`` — as its folder is written (a project chooses the
        digits of this counter; older folders keep theirs)."""
        name = getattr(self.path, "name", "")
        if _MEDIA_VERSION_DIR_RE.match(name or ""):
            return name
        return f"v{self.version:0{MEDIA_VERSION_PAD}d}"

    @property
    def size(self) -> int:
        return sum(i.size for i in self.items)

    @property
    def file_count(self) -> int:
        return sum(i.file_count for i in self.items)


def is_valid_identifier(name: str) -> bool:
    """Letters and digits, starting with a letter — ``beauty``, ``QC``,
    ``slapComp``, ``char01``. No spaces, no underscore (the field
    separator of render names)."""
    return bool(_IDENT_RE.match(name or ""))


def custom_identifiers(project) -> list[str]:
    """The project's own identifiers (``project_config.yaml`` →
    ``media_identifiers``), in the order they were added."""
    raw = project.config.get(IDENTIFIERS_KEY) or []
    return [str(n) for n in raw if isinstance(n, str) and is_valid_identifier(n)]


def identifier_catalog(project) -> dict[str, str]:
    """``{identifier: family}`` — THE PROTOCOL's (3D / 2D / Review) then
    the project's custom ones (``Custom``)."""
    out = dict(MEDIA_IDENTIFIERS)
    for name in custom_identifiers(project):
        out.setdefault(name, CUSTOM_FAMILY)
    return out


def add_identifier(project, name: str) -> str:
    """Register a custom identifier for the whole project (saved to
    ``project_config.yaml`` at once) and return it. Raises
    :class:`MediaError` on a bad name or one the catalog already has
    (case-insensitive: ``qc`` next to ``QC`` would split one stream)."""
    name = (name or "").strip()
    if not is_valid_identifier(name):
        raise MediaError(
            f"Invalid identifier '{name}': letters and digits, starting with a "
            f"letter (QC, slapComp, char01)")
    if name.lower() in {n.lower() for n in identifier_catalog(project)}:
        raise MediaError(f"Identifier '{name}' already exists")
    table = project.config.get(IDENTIFIERS_KEY)
    if not isinstance(table, list):
        table = []
    table.append(name)
    project.config[IDENTIFIERS_KEY] = table
    project.save_config()
    log.info("media identifier added to %s: %s", project.name, name)
    return name


def _prism(entity) -> bool:
    return bool(getattr(getattr(entity, "project", None), "is_prism", False))


def _identifier_dir(entity, identifier: str) -> Path:
    if _prism(entity):
        from escale.core import prism
        return prism.media_identifier_dir(entity, identifier)
    return entity.renders_path() / identifier


def identifier_families(entity) -> dict[str, str]:
    """``{identifier: family}`` for the identifiers of *entity* that are on
    disk: THE PROTOCOL's catalog (3D / 2D / Review / Custom, ``folder`` for
    an unknown one) — or, in a Prism project, where Prism filed it (3D, 2D,
    External, Playblast)."""
    if _prism(entity):
        from escale.core import prism
        return {name: family for name, (family, _dir)
                in prism.media_identifiers(entity).items()}
    catalog = identifier_catalog(entity.project)
    return {name: catalog.get(name, "folder") for name in list_identifiers(entity)}


def list_identifiers(entity) -> list[str]:
    """The identifier folders on disk (empty ones included), sorted."""
    if _prism(entity):
        from escale.core import prism
        return sorted(prism.media_identifiers(entity), key=str.lower)
    root = entity.renders_path()
    if not root.is_dir():
        return []
    return sorted(d.name for d in root.iterdir()
                  if d.is_dir() and not d.name.startswith(".")
                  and not _MEDIA_VERSION_DIR_RE.match(d.name))


def identifier_names(entity) -> list[str]:
    """Everything *entity* can publish media under: the catalog (in its
    order) then any other folder on disk."""
    catalog = list(identifier_catalog(entity.project))
    return catalog + [n for n in list_identifiers(entity) if n not in catalog]


def create_identifier(entity, identifier: str) -> Path:
    """Make the empty ``renders/<identifier>/`` folder so it shows on the
    Media page before its first version. Raises :class:`MediaError` on a
    bad name or an existing folder."""
    name = (identifier or "").strip()
    if not is_valid_identifier(name):
        raise MediaError(f"Invalid identifier '{name}'")
    folder = _identifier_dir(entity, name)
    if folder.exists():
        raise MediaError(f"Identifier '{name}' already exists on {entity.full_name}")
    folder.mkdir(parents=True)
    log.info("media identifier folder created: %s", folder)
    return folder


def _version_dirs(ident_dir: Path) -> dict[int, Path]:
    if not ident_dir.is_dir():
        return {}
    out: dict[int, Path] = {}
    for child in sorted(ident_dir.iterdir(), key=lambda p: p.name):
        m = _MEDIA_VERSION_DIR_RE.match(child.name)
        if child.is_dir() and m:
            out.setdefault(int(m.group(1)), child)
    return out


def _loose_media_prism(entity) -> list[MediaItem]:
    """Prism project: every media file that is not inside a version folder
    of one of its identifiers."""
    from escale.core import prism

    owned = [vdir for _family, folder in prism.media_identifiers(entity).values()
             for vdir in prism.version_dirs(folder).values()]
    items: list[MediaItem] = []
    for root, kind in ((entity.playblasts_path(), "playblast"),
                       (entity.renders_path(), "mov")):
        stray = [f for f in _walk_files(root)
                 if f.name != _META_FILENAME and "versioninfo" not in f.name
                 and not any(vdir in f.parents for vdir in owned)]
        items += _scan_folder(entity, root, kind, files=stray)
    items.sort(key=lambda m: m.date, reverse=True)
    return items


def counter_text(entity, version: int) -> str:
    """A render or media version as the project writes it: ``v0003`` in THE
    PROTOCOL (the digits are a rule of the naming convention)."""
    from escale.core import convention

    return convention.of(entity).counter_text(version)


def render_output(entity, identifier: str, render_type: str = "", extension: str = "exr",
                  frame: str = "$F4") -> dict:
    """Where the **next** render of *identifier* goes and what its files
    are called, by the project's naming convention — for a software that
    writes the frames itself: ``{"version", "folder", "name", "path"}``.
    Nothing is created. *render_type* is the pass (``rgba``, ``depth``),
    *frame* the frame token of the software (``$F4`` in Houdini, ``####``
    elsewhere, ``""`` for a single file)."""
    from escale.core import convention

    name = (identifier or "").strip()
    if not is_valid_identifier(name):
        raise MediaError(f"'{identifier}' is not an identifier: letters and digits, "
                         "a letter first")
    conv = convention.of(entity)
    version = next_media_version(entity, name)
    folder = _identifier_dir(entity, name) / conv.counter_text(version)
    filename = conv.render_name(entity.full_name, name, version, render_type,
                                frame=frame, extension=extension)
    return {"version": version, "folder": folder, "name": filename,
            "path": folder / filename}


def next_media_version(entity, identifier: str) -> int:
    """The version the next publish under *identifier* gets (1 for the
    first)."""
    if _prism(entity):
        from escale.core import prism
        found = prism.version_dirs(_identifier_dir(entity, identifier))
        return (max(found) + 1) if found else 1
    found = _version_dirs(_identifier_dir(entity, identifier))
    return (max(found) + 1) if found else 1


def publish_media(entity, identifier: str, sources, comment: str = "",
                  user: str = "") -> MediaVersion:
    """Copy *sources* into the next ``renders/<identifier>/v####/`` and
    record who, when and the comment in the identifier's sidecar.

    Files keep their names (a frame sequence stays a sequence); a folder
    is copied whole, so AOV subfolders survive. The identifier must be in
    the catalog or already a folder on disk."""
    name = (identifier or "").strip()
    if name not in identifier_catalog(entity.project) and \
            not _identifier_dir(entity, name).is_dir():
        raise MediaError(f"Unknown identifier '{name}' — create it first")
    srcs = [Path(s) for s in sources]
    if not srcs:
        raise MediaError("Nothing to publish")
    missing = [s for s in srcs if not s.exists()]
    if missing:
        raise MediaError(f"Not found: {missing}")
    names = [s.name for s in srcs]
    if len(set(names)) != len(names):
        raise MediaError("Two of the dropped items have the same name")

    version = next_media_version(entity, name)
    vdir = _identifier_dir(entity, name) / counter_text(entity, version)
    vdir.mkdir(parents=True, exist_ok=False)
    for src in srcs:
        if src.is_dir():
            shutil.copytree(src, vdir / src.name)
        else:
            shutil.copy2(src, vdir / src.name)

    ident_dir = _identifier_dir(entity, name)
    meta = Config.get_entity_metadata(ident_dir)
    versions = meta.get("versions")
    if not isinstance(versions, dict):
        versions = {}
    date = datetime.now()
    versions[vdir.name] = {"comment": comment, "user": user,
                           "date": date.isoformat(), "sources": names}
    Config.set_entity_metadata(ident_dir, {"identifier": name, "versions": versions})
    log.info("media %s %s for %s: %d item(s) -> %s", name, vdir.name,
             entity.full_name, len(srcs), vdir)
    return _read_version(entity, name, version, vdir, versions)


def _read_version(entity, identifier: str, version: int, vdir: Path,
                  versions_meta: dict) -> MediaVersion:
    files = [f for f in _walk_files(vdir)
             if f.name != _META_FILENAME and not f.name.startswith("versioninfo.")]
    items = _scan_folder(entity, vdir, "mov", files=files)
    for item in items:                     # the version folder is the truth
        item.dept = identifier
        item.version = version
    items.sort(key=lambda m: m.date, reverse=True)
    entry = versions_meta.get(vdir.name) if isinstance(versions_meta, dict) else None
    entry = entry if isinstance(entry, dict) else {}
    raw = entry.get("date")
    try:
        date = datetime.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError:
        date = None
    if not entry and _prism(entity):          # what Prism wrote for this version
        from escale.core import prism
        entry = prism.media_info(vdir)
        date = prism.resolve_date(entry, None) if entry else None
    if date is None:
        stamps = [f.stat().st_mtime for f in files]
        date = datetime.fromtimestamp(max(stamps) if stamps else vdir.stat().st_mtime)
    return MediaVersion(identifier=identifier, version=version, path=vdir,
                        items=items, date=date,
                        comment=str(entry.get("comment", "") or ""),
                        user=str(entry.get("user", "") or ""))


def list_media_versions(entity, identifier: str | None = None) -> list[MediaVersion]:
    """Every version of every identifier on disk (or of one), sorted by
    identifier then version."""
    names = [identifier] if identifier else list_identifiers(entity)
    out: list[MediaVersion] = []
    for name in names:
        ident_dir = _identifier_dir(entity, name)
        meta = Config.get_entity_metadata(ident_dir) if ident_dir.is_dir() else {}
        versions_meta = meta.get("versions") if isinstance(meta, dict) else {}
        if _prism(entity):                     # v0003, and older v0003_comment_user
            from escale.core import prism
            found = prism.version_dirs(ident_dir)
        else:
            found = _version_dirs(ident_dir)
        for version, vdir in found.items():
            out.append(_read_version(entity, name, version, vdir, versions_meta or {}))
    out.sort(key=lambda v: (v.identifier, v.version))
    return out


def loose_media(entity) -> list[MediaItem]:
    """Everything watchable that is NOT inside an identifier's version
    folder: the playblasts folder, and render files lying outside a
    ``renders/<identifier>/v####/``. Shown so nothing is hidden."""
    if _prism(entity):
        return _loose_media_prism(entity)
    items = _scan_folder(entity, entity.playblasts_path(), "playblast")
    root = entity.renders_path()
    stray = []
    for f in _walk_files(root):
        parts = f.relative_to(root).parts
        if f.name == _META_FILENAME:
            continue
        if len(parts) >= 3 and _MEDIA_VERSION_DIR_RE.match(parts[1]):
            continue                         # inside <identifier>/v####/
        stray.append(f)
    items += _scan_folder(entity, root, "mov", files=stray)
    items.sort(key=lambda m: m.date, reverse=True)
    return items
