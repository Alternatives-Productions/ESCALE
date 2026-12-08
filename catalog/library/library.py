"""The Library — resources kept beside the work, at four levels.

A *resource* is anything the work leans on without being the work: HDRIs,
texture packs, scans, reference images and movies, a look bible, a sound…
The Library tab shows them and brings new ones in. Each level is one folder:

=============  =============================================  ==============
level          folder                                         for
=============  =============================================  ==============
project        ``<project>/04_ressources/``                   everybody
sequence       ``shots/<sequence>/_library/``                 its shots
shot           ``<shot>/resources/``                          that shot
asset          ``<asset>/textures/``                          that asset
=============  =============================================  ==============

An asset's resources share its ``textures`` folder with its **texture sets**
(``textures/v0003/`` — versioned as a whole, see ``core/textures.py``): the
sets are listed first, the free sub-folders after. The same sets show on the
Export page as the product ``textureSet``, where one of them is tagged
**PUBLISH** — the set lookdev reads; the Library shows that tag
(`LibraryItem.published`) and leaves it to the Export page to set.

**Files a texture set holds that the naming rule does not recognise**
(``_4K_DIFF2_ACEScg.1002.tif``, another software's ``…_BaseColor.1001.exr``,
a stray ``reference.png``, a file in a sub-folder of the set) are in no
Texture Array: nothing downstream sees them. So that no file ever
disappears from the Library, they are listed right under the sets in an
**Unrecognized** section (one per set, `category_title`), each with
the reason and a proposed name; `rename_to_rule` gives a map its name in the
convention, `move_item` sends what is not a texture to a category.

Inside a level, the first sub-folders are **categories** (``HDRI``,
``references``, ``scans``…); deeper folders are part of the category's path.
Files that are frames or UDIM tiles of one picture (``sky.1001.exr``,
``sky.1002.exr``) are one line.

**Importing** copies files or whole folders into a level and category — the
project then holds what it needs. *Link only* copies nothing: the entry just
remembers where the files are (for a library too big to duplicate); it shows
as missing when that place is not reachable. Who imported what, from where
and when is kept in the category folder's ``.escale.yaml``.

**Tags** are free words put on a resource (``sky``, ``sunset``, ``hero``) to
find it again whatever its category; like the import notes they live in the
folder's ``.escale.yaml``, so they travel with the project.

**Frame ranges.** Files that only differ by a frame number are read as one
resource: ``plate.1001.exr`` … ``plate.1120.exr`` is *plate.####.exr ·
1001–1120 · 120 frames*, with the frames that are missing counted. A short
run inside 1001–1099 is taken for UDIM tiles (``<UDIM>``), a long one for
frames — in an asset's ``textures`` folder it is always tiles.

**UDIM tiles.** A picture cut in tiles is one resource too, in both
spellings: ``skin.1001.exr`` (*skin.<UDIM>.exr*) and ``skin_u1_v1.exr``
(*skin_<UVTILE>.exr* — Mudbox counts from 1, ZBrush from 0; both are
read). `tile_map` lays the tiles out as they sit in the UV space — 1001
bottom left, ten to a row, V going up — and names the numbers inside the
block that have no file. For an asset's texture set, `texture_tiles`
compares the maps with each other: a map with fewer tiles than the others
(one export forgotten) is named, tile by tile.

Disk is the database: whatever is put in these folders by hand shows up too.
Pure Python, no Qt. This file is the whole logic of the Library plugin.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from escale.core.config import (SEQUENCE_LIBRARY_DIR, SHOT_RESOURCES_DIR, Config)
from escale.core.entity import is_asset
from escale.core.exceptions import EscaleError

log = logging.getLogger(__name__)

LEVELS = ("entity", "sequence", "project")          # nearest first
TEXTURE_SETS = "Texture sets"                        # the group of an asset's v#### folders
UNRECOGNIZED = "Unrecognized"                        # what a texture set holds that the rule does not name
_JUNK = ("thumbs.db", "desktop.ini", "ehthumbs.db")  # left by the system: never a resource
# set when this plugin runs on an ESCALE too old to list unrecognized textures
# (a downloaded plugin can be newer than the application it is put in)
CORE_TOO_OLD = ""
LOOSE = ""                                           # files sitting at the level's root
MAX_DEPTH = 6

_META_FILENAME = ".escale.yaml"
_IMPORTS_KEY = "imports"                             # sidecar: {name: {source, user, date, comment}}
_LINKS_KEY = "links"                                 # sidecar: {name: {target, user, date, comment}}
_TAGS_KEY = "tags"                                   # sidecar: {name: [tag, …]}
_NOTES_KEY = "notes"                                 # sidecar: {name: text} (a note edited later)
_VERSION_DIR_RE = re.compile(r"^v(\d+)$")
_SEQ_RE = re.compile(r"^(?P<stem>.+?)(?P<sep>[._])(?P<frame>\d{3,8})(?P<ext>\.[A-Za-z0-9]+)$")
# the other way a tile is written: name_u1_v1.exr (Mudbox, from 1) or
# name_u0_v0.exr (ZBrush, from 0)
_UV_RE = re.compile(r"^(?P<stem>.+?)(?P<sep>[._])u(?P<u>\d{1,2})_v(?P<v>\d{1,2})"
                    r"(?P<ext>\.[A-Za-z0-9]+)$", re.IGNORECASE)
UDIM_TOKEN = "<UDIM>"        # name.1001.exr
UVTILE_TOKEN = "<UVTILE>"    # name_u1_v1.exr
UDIM_FIRST = 1001
UDIM_COLUMNS = 10            # tiles in a row of the UV space, before V goes up
_TAG_RE = re.compile(r"^[^\s,;/\\][^,;/\\]{0,39}$")
UDIM_MAX_TILES = 20          # more files than this in one run: frames, not tiles

KINDS = {
    "image": {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".tga", ".bmp", ".psd", ".dpx",
              ".tx", ".rat"},
    "hdri": {".hdr", ".exr"},
    "movie": {".mov", ".mp4", ".avi", ".mkv", ".webm", ".m4v", ".mxf"},
    "geometry": {".abc", ".usd", ".usda", ".usdc", ".usdz", ".obj", ".fbx", ".bgeo",
                 ".sc", ".vdb", ".ply", ".gltf", ".glb"},
    "scene": {".hip", ".hipnc", ".hiplc", ".hda", ".ma", ".mb", ".blend", ".nk", ".spp",
              ".sbs", ".sbsar"},
    "document": {".pdf", ".txt", ".md", ".doc", ".docx", ".xls", ".xlsx", ".csv"},
    "audio": {".wav", ".mp3", ".aif", ".aiff", ".flac", ".ogg"},
}
KIND_LABELS = {"image": "Image", "hdri": "HDRI / EXR", "movie": "Movie",
               "geometry": "Geometry", "scene": "Scene", "document": "Document",
               "audio": "Audio", "sequence": "Sequence", "texture_set": "Texture set",
               "folder": "Folder", "link": "Link", "other": "File"}


class LibraryError(EscaleError):
    """A library folder could not be read or an import could not be done."""


# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Level:
    """One place resources live in."""
    kind: str                 # project | sequence | entity
    label: str                # "ADEPT", "sq0010", "ADP_char_hero"
    root: Path
    textures: bool = False    # an asset's: texture sets (v####) sit here too
    entity: object = None     # the asset or shot, for an entity level

    @property
    def title(self) -> str:
        return {"project": "Project", "sequence": "Sequence",
                "entity": "Asset" if self.textures else "Shot"}[self.kind]


def project_root(project) -> Path:
    """The project's Library folder. When the configured name is not on disk
    but a folder that is plainly it is (``04_Resources`` in a Prism project,
    another spelling), that one is used — never a second folder beside it."""
    wanted = Path(project.root) / project.folder("library")
    if wanted.is_dir():
        return wanted
    pattern = re.compile(r"^\d*[_ ]?res+ou?rces?$", re.IGNORECASE)
    try:
        for child in sorted(Path(project.root).iterdir(), key=lambda p: p.name.lower()):
            if child.is_dir() and pattern.match(child.name):
                return child
    except OSError:
        pass
    return wanted


def project_level(project) -> Level:
    return Level("project", project.name or Path(project.root).name, project_root(project))


def sequence_level(project, sequence: str) -> Level:
    return Level("sequence", str(sequence),
                 Path(project.shots_root) / str(sequence) / SEQUENCE_LIBRARY_DIR)


def entity_level(entity) -> Level:
    if is_asset(entity):
        return Level("entity", entity.full_name, entity.textures_path(), textures=True,
                     entity=entity)
    return Level("entity", entity.full_name, entity.path / SHOT_RESOURCES_DIR, entity=entity)


def levels_for(project, entity=None) -> list[Level]:
    """The levels that matter for what is selected, nearest first: the asset
    or shot, the shot's sequence, the project. Nothing selected: the project."""
    out: list[Level] = []
    if entity is not None:
        out.append(entity_level(entity))
        if not is_asset(entity) and getattr(entity, "sequence", ""):
            out.append(sequence_level(project, entity.sequence))
    out.append(project_level(project))
    return out


# ---------------------------------------------------------------------------
# What is in a level
# ---------------------------------------------------------------------------

@dataclass
class LibraryItem:
    name: str                          # what is shown: "sky_sunset.hdr", "sky.####.exr"
    kind: str                          # image | hdri | movie | … | sequence | texture_set | link
    category: str                      # "HDRI", "references/set", "" (loose), "Texture sets"
    path: Path                         # the file, the sequence's folder/pattern, the set's folder
    first: Path | None = None          # a real file to open or preview
    ext: str = ""
    size: int = 0
    date: datetime = field(default_factory=datetime.now)
    count: int = 1                     # files it stands for
    frames: tuple | None = None        # (first, last) of a sequence / UDIM range
    linked: bool = False               # a link: nothing was copied
    missing: bool = False              # a link whose target is not reachable
    source: str = ""                   # where it was imported from
    user: str = ""
    comment: str = ""
    files: tuple = ()                  # every file (for a drag out)
    tags: tuple = ()                   # the words put on it
    udim: bool = False                 # a sequence that is UDIM tiles, not frames
    missing_frames: int = 0            # holes in a frame range
    numbers: tuple = ()                # the frame or tile number of each of `files`
    stray: object = None               # in a texture set but not named by the rule (a StrayTexture)
    strays: int = 0                    # a texture set: how many of its maps are not named by the rule
    published: bool = False            # a texture set: tagged PUBLISH on the Export page (lookdev reads it)

    @property
    def preview(self) -> Path | None:
        """The file to make a picture from: the middle frame of a range (a
        first frame is often black), else the first file."""
        if self.kind == "sequence" and not self.udim and len(self.files) > 2:
            return Path(self.files[len(self.files) // 2])
        return self.first

    @property
    def label(self) -> str:
        return KIND_LABELS.get(self.kind, "File")


def kind_of(path) -> str:
    ext = Path(path).suffix.lower()
    for kind, exts in KINDS.items():
        if ext in exts:
            return kind
    return "other"


def _stat(path: Path):
    try:
        return path.stat()
    except OSError:
        return None


def _sidecar(folder: Path) -> dict:
    try:
        meta = Config.get_entity_metadata(folder)
    except Exception:
        return {}
    return meta if isinstance(meta, dict) else {}


def _date(raw, fallback: datetime) -> datetime:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str):
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            pass
    return fallback


def _is_udim(numbers: list[int], textures: bool) -> bool:
    """Tiles or frames? Tiles are 1001…1999; in an asset's ``textures``
    folder that is enough. Elsewhere a run starting at 1001 is far more
    often a shot's frames, so only a short one counts as tiles."""
    if not numbers or not all(1001 <= n <= 1999 for n in numbers):
        return False
    return textures or (len(numbers) <= UDIM_MAX_TILES and max(numbers) - min(numbers) < 100)


def _group_files(files: list[Path], textures: bool = False) -> list[tuple]:
    """Fold frames and UDIM tiles into one entry:
    ``[(name, files, frames, udim, missing, numbers)]``. Tiles are read in
    both spellings — ``name.1001.exr`` and ``name_u1_v1.exr`` — and come
    out as tile numbers either way."""
    buckets: dict = {}
    uv_buckets: dict = {}
    singles: list[Path] = []
    for f in files:
        picture = kind_of(f) in ("image", "hdri", "geometry")
        uv = _UV_RE.match(f.name) if picture else None
        m = _SEQ_RE.match(f.name) if picture and not uv else None
        if uv:
            key = (uv.group("stem"), uv.group("sep"), uv.group("ext").lower())
            uv_buckets.setdefault(key, []).append((int(uv.group("u")), int(uv.group("v")), f))
        elif m:
            key = (m.group("stem"), m.group("sep"), m.group("ext").lower(),
                   len(m.group("frame")))
            buckets.setdefault(key, []).append((int(m.group("frame")), f))
        else:
            singles.append(f)
    out: list = [(f.name, [f], None, False, 0, ()) for f in singles]
    for (stem, sep, ext, pad), members in buckets.items():
        members.sort()
        numbers = [n for n, _f in members]
        if len(members) == 1 and not (textures and _is_udim(numbers, True)):
            # a lone numbered file is just a file (but one tile is a tile set)
            out.append((members[0][1].name, [members[0][1]], None, False, 0, ()))
            continue
        udim = _is_udim(numbers, textures)
        token = UDIM_TOKEN if udim else "#" * pad
        holes = 0 if udim else (numbers[-1] - numbers[0] + 1) - len(set(numbers))
        out.append((f"{stem}{sep}{token}{ext}", [f for _n, f in members],
                    (numbers[0], numbers[-1]), udim, holes, tuple(numbers)))
    for (stem, sep, ext), members in uv_buckets.items():
        base = 0 if any(u == 0 or v == 0 for u, v, _f in members) else 1
        tiles = sorted((tile_number(u - base, v - base), f) for u, v, f in members
                       if u - base < UDIM_COLUMNS)
        if not tiles:
            out += [(f.name, [f], None, False, 0, ()) for _u, _v, f in members]
            continue
        numbers = [n for n, _f in tiles]
        out.append((f"{stem}{sep}{UVTILE_TOKEN}{ext}", [f for _n, f in tiles],
                    (numbers[0], numbers[-1]), True, 0, tuple(numbers)))
    out.sort(key=lambda e: e[0].lower())
    return out


def _is_junk(path: Path) -> bool:
    return path.name.startswith(".") or path.name.lower() in _JUNK


def _files_in(folder: Path) -> list[Path]:
    try:
        return sorted((f for f in folder.iterdir() if f.is_file() and not _is_junk(f)),
                      key=lambda p: p.name.lower())
    except OSError:
        return []


def _dirs_in(folder: Path) -> list[Path]:
    try:
        return sorted((d for d in folder.iterdir()
                       if d.is_dir() and not d.name.startswith(".")),
                      key=lambda p: p.name.lower())
    except OSError:
        return []


def _table(meta: dict, key: str) -> dict:
    value = meta.get(key)
    return value if isinstance(value, dict) else {}


def _tags_of(table: dict, name: str) -> tuple:
    raw = table.get(name)
    return tuple(str(t) for t in raw) if isinstance(raw, (list, tuple)) else ()


def _items_of(folder: Path, category: str, textures: bool = False) -> list[LibraryItem]:
    meta = _sidecar(folder)
    imports, links = _table(meta, _IMPORTS_KEY), _table(meta, _LINKS_KEY)
    tags, notes = _table(meta, _TAGS_KEY), _table(meta, _NOTES_KEY)
    items: list[LibraryItem] = []
    for name, files, frames, udim, holes, numbers in _group_files(_files_in(folder), textures):
        stats = [s for s in (_stat(f) for f in files) if s is not None]
        if not stats:
            continue
        note = imports.get(name) or imports.get(files[0].name) or {}
        note = note if isinstance(note, dict) else {}
        mtime = datetime.fromtimestamp(max(s.st_mtime for s in stats))
        items.append(LibraryItem(
            name=name, kind="sequence" if frames else kind_of(files[0]), category=category,
            path=folder / name if frames else files[0], first=files[0],
            ext=files[0].suffix.lower().lstrip("."), size=sum(s.st_size for s in stats),
            date=mtime, count=len(files), frames=frames,
            source=str(note.get("source", "") or ""), user=str(note.get("user", "") or ""),
            comment=str(notes.get(name) if name in notes else note.get("comment", "") or ""),
            files=tuple(files), tags=_tags_of(tags, name), udim=udim,
            missing_frames=holes, numbers=numbers))
    for name, note in sorted(links.items()):
        if not isinstance(note, dict) or not note.get("target"):
            continue
        target = Path(str(note["target"]))
        there = target.exists()
        first = target
        count, size = 1, 0
        if there and target.is_dir():
            inside = [f for f in sorted(target.rglob("*")) if f.is_file()][:2000]
            first = inside[0] if inside else None
            count = len(inside)
            size = sum((_stat(f).st_size if _stat(f) else 0) for f in inside)
        elif there:
            size = _stat(target).st_size if _stat(target) else 0
        items.append(LibraryItem(
            name=str(name), kind="link", category=category, path=target,
            first=first if there else None,
            ext=target.suffix.lower().lstrip(".") if not (there and target.is_dir()) else "",
            size=size, date=_date(note.get("date"), datetime.now()), count=count,
            linked=True, missing=not there, source=str(target),
            user=str(note.get("user", "") or ""),
            comment=str(notes.get(name) if name in notes else note.get("comment", "") or ""),
            files=(target,) if there else (), tags=_tags_of(tags, str(name))))
    return items


def _texture_sets(level: Level) -> list[LibraryItem]:
    """An asset's versioned texture sets (``textures/v0003/``), newest first."""
    found = []
    root_meta = _sidecar(level.root)
    tags, notes = _table(root_meta, _TAGS_KEY), _table(root_meta, _NOTES_KEY)
    for folder in _dirs_in(level.root):
        m = _VERSION_DIR_RE.match(folder.name)
        if not m:
            continue
        files = [f for f in sorted(folder.rglob("*")) if f.is_file() and not _is_junk(f)]
        stats = [s for s in (_stat(f) for f in files) if s is not None]
        stamp = max((s.st_mtime for s in stats), default=None)
        note = _sidecar(folder)
        found.append((int(m.group(1)), LibraryItem(
            name=folder.name, kind="texture_set", category=TEXTURE_SETS, path=folder,
            first=files[0] if files else None, ext="", size=sum(s.st_size for s in stats),
            date=datetime.fromtimestamp(stamp) if stamp else datetime.now(),
            count=len(files), user=str(note.get("user", "") or ""),
            comment=str(notes.get(folder.name) if folder.name in notes
                        else note.get("comment", "") or ""),
            files=(folder,), tags=_tags_of(tags, folder.name),
            # the PUBLISH tag is set on the Export page (core/textures.py) and
            # kept in the set's own note: shown here, not changed here
            published=bool(note.get("published", False)))))
    return [item for _n, item in sorted(found, key=lambda e: e[0], reverse=True)]


def is_set_name(category: str) -> bool:
    """A category that is really a texture set's folder (``v0003``): the
    **Unrecognized** section — what that set holds that the rule does not name."""
    return bool(_VERSION_DIR_RE.match(str(category or "")))


def category_title(level: Level, category: str) -> str:
    """How a category is called on screen: its own name; ``Loose files`` for
    the level's root; ``Unrecognized · v0001`` for a texture set's leftovers."""
    if level.textures and is_set_name(category):
        return f"{UNRECOGNIZED} · {category}"
    return category or "Loose files"


def _stray_items(level: Level, set_name: str) -> list[LibraryItem]:
    """The maps of a texture set that the naming rule does not recognise —
    they are in no Texture Array, so nothing downstream sees them. One
    resource per map (its tiles together), carrying why and a proposed name
    (``item.stray``, a ``core.textures.StrayTexture``)."""
    global CORE_TOO_OLD
    if level.entity is None:
        return []
    from escale.core import textures

    if not hasattr(textures, "stray_textures"):      # never hide it: say it (see the page)
        CORE_TOO_OLD = ("This Library is newer than the ESCALE it runs in: files a texture "
                        "set does not recognise cannot be listed. Update ESCALE.")
        log.warning(CORE_TOO_OLD)
        return []
    try:
        found = textures.stray_textures(level.entity, set_name)
    except textures.TextureError:
        return []
    except Exception:
        log.exception("library: cannot list the unrecognized files of %s", set_name)
        return []
    folder = level.root / set_name
    meta = _sidecar(folder)
    tags, notes = _table(meta, _TAGS_KEY), _table(meta, _NOTES_KEY)
    items = []
    for stray in found:
        files = [Path(f) for f in stray.files]
        stats = [st for st in (_stat(f) for f in files) if st is not None]
        if not stats:
            continue
        tiled = bool(stray.udims)
        items.append(LibraryItem(
            name=stray.name, kind="sequence" if tiled else kind_of(files[0]),
            category=set_name,
            path=files[0].parent / Path(stray.name).name if tiled else files[0],
            first=files[0], ext=files[0].suffix.lower().lstrip("."),
            size=sum(st.st_size for st in stats),
            date=datetime.fromtimestamp(max(st.st_mtime for st in stats)),
            count=len(files), frames=(stray.udims[0], stray.udims[-1]) if tiled else None,
            comment=str(notes.get(stray.name, "") or ""), files=tuple(files),
            tags=_tags_of(tags, stray.name), udim=tiled, numbers=tuple(stray.udims),
            stray=stray))
    return items


def map_names(level: Level) -> dict:
    """``{map name: what it is}`` for a level's textures: the convention's
    22, then the ones the project added (``DIFF2``…)."""
    from escale.core import naming, textures

    known = getattr(textures, "texture_types", None)
    if known is not None and level.entity is not None:
        return dict(known(level.entity))
    return dict(naming.TEXTURE_TYPES)


def can_be_new_map(token: str) -> bool:
    """Could *token* be added to the project as a map of its own?"""
    from escale.core import naming

    check = getattr(naming, "is_custom_texture_type", None)
    return bool(check and check(str(token or "").strip()))


def rename_to_rule(level: Level, item: LibraryItem, texture_type: str = "",
                   resolution: str = "", color_space: str = "", user: str = "",
                   new_map: str = "") -> list:
    """Rename a stray map of a texture set to the convention (every tile).
    Its tags and note follow the new name. *new_map*: what a map name that
    does not exist yet is (``"second base color"``, may be ``" "``) — the
    name is then **added to the project** first, and the rule reads it from
    there on. Returns ``[(old, new)]``."""
    from escale.core import textures

    if item.stray is None or level.entity is None:
        raise LibraryError(f"{item.name} is not a texture waiting for a name")
    if new_map and texture_type not in map_names(level):
        try:
            textures.add_texture_type(level.entity.project, texture_type, new_map.strip())
        except (textures.TextureError, OSError) as exc:
            raise LibraryError(str(exc)) from exc
    try:
        done = textures.rename_stray(level.entity, item.stray, texture_type, resolution,
                                     color_space, user=user)
    except textures.TextureError as exc:
        raise LibraryError(str(exc)) from exc
    folder = level.root / item.category
    meta = _sidecar(folder)
    changed = {}
    for key in (_TAGS_KEY, _NOTES_KEY):              # nothing reads them under the old name
        table = _table(meta, key)
        if item.name in table:
            table.pop(item.name)
            changed[key] = table
    if changed:
        try:
            Config.set_entity_metadata(folder, changed)
        except OSError:
            pass
    return done


def move_item(level: Level, item: LibraryItem, category: str) -> list[Path]:
    """Move a resource's files to another category of the same level (made
    if needed) — what to do with a file that sits in a texture set and is
    not a texture: a reference, a source file. Tags and note travel with it.
    Nothing is overwritten: a name already there is refused before anything
    moves. Returns the new paths."""
    if item.linked or item.kind == "texture_set":
        raise LibraryError(f"{item.name} cannot be moved from here")
    parts = category_path(category)
    if not parts:
        raise LibraryError("Give the category a name")
    target = level.root.joinpath(*parts)
    source_folder = _folder_of(level, item)
    if target == source_folder:
        raise LibraryError(f"{item.name} is already in {'/'.join(parts)}")
    files = [Path(f) for f in item.files]
    taken = [f.name for f in files if (target / f.name).exists()]
    if taken:
        raise LibraryError(f"Already in {'/'.join(parts)}: {', '.join(taken[:3])}"
                           + ("…" if len(taken) > 3 else ""))
    try:
        target.mkdir(parents=True, exist_ok=True)
        moved = []
        for f in files:
            shutil.move(str(f), str(target / f.name))
            moved.append(target / f.name)
    except OSError as exc:
        raise LibraryError(f"Cannot move {item.name}: {exc}") from exc
    src_meta = _sidecar(source_folder)
    for key in (_TAGS_KEY, _NOTES_KEY):
        table = _table(src_meta, key)
        if item.name not in table:
            continue
        value = table.pop(item.name)
        try:
            Config.set_entity_metadata(source_folder, {key: table})
            there = _table(_sidecar(target), key)
            there[item.name] = value
            Config.set_entity_metadata(target, {key: there})
        except OSError:
            pass
    log.info("library: moved %d file(s) of %s to %s", len(moved), item.name, target)
    return moved


def list_library(level: Level) -> list[tuple[str, list[LibraryItem]]]:
    """What a level holds, as ``[(category, [items])]``: an asset's texture
    sets first (newest first), then the loose files (category ``""``), then
    one group per category folder, deeper folders as ``HDRI/sky``. A category
    folder that is still empty is listed too, so it can be filled."""
    root = level.root
    if not root.is_dir():
        return []
    out: list[tuple[str, list[LibraryItem]]] = []
    if level.textures:
        sets = _texture_sets(level)
        strays = {item.name: _stray_items(level, item.name) for item in sets}
        for item in sets:
            item.strays = len(strays[item.name])
        if sets:
            out.append((TEXTURE_SETS, sets))
        out += [(name, items) for name, items in strays.items() if items]
    loose = _items_of(root, LOOSE, level.textures)
    if loose:
        out.append((LOOSE, loose))

    def walk(folder: Path, category: str, depth: int) -> None:
        items = _items_of(folder, category, level.textures)
        subs = _dirs_in(folder)
        if items or not subs or depth == 0:
            out.append((category, items))
        if depth < MAX_DEPTH:
            for sub in subs:
                walk(sub, f"{category}/{sub.name}", depth + 1)

    for folder in _dirs_in(root):
        if level.textures and _VERSION_DIR_RE.match(folder.name):
            continue
        walk(folder, folder.name, 0)
    return out


def categories(level: Level) -> list[str]:
    """The category folders of a level (first level only), for the import
    dialog."""
    return [d.name for d in _dirs_in(level.root)
            if not (level.textures and _VERSION_DIR_RE.match(d.name))]


def count(level: Level) -> int:
    return sum(len(items) for _c, items in list_library(level))


# ---------------------------------------------------------------------------
# Bringing things in
# ---------------------------------------------------------------------------

def category_path(category: str) -> list[str]:
    """``"HDRI/sky"`` -> ``["HDRI", "sky"]``, each part a valid folder name
    (and never ``v0003``, which is a texture set). Raises :class:`LibraryError`."""
    parts = [p.strip() for p in str(category or "").replace("\\", "/").split("/") if p.strip()]
    if len(parts) > MAX_DEPTH:
        raise LibraryError(f"Too many folders in the category (at most {MAX_DEPTH})")
    for part in parts:
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9 _\-]*$", part) or part in (".", ".."):
            raise LibraryError(
                f"Invalid category '{part}': letters, digits, spaces, - and _ only")
        if _VERSION_DIR_RE.match(part):
            raise LibraryError(f"'{part}' reads as a texture-set version: pick another name")
    return parts


def create_category(level: Level, category: str) -> Path:
    """Make an (empty) category folder. Raises if it exists or is invalid."""
    parts = category_path(category)
    if not parts:
        raise LibraryError("Give the category a name")
    target = level.root.joinpath(*parts)
    if target.exists():
        raise LibraryError(f"Category already exists: {'/'.join(parts)}")
    target.mkdir(parents=True)
    log.info("library category created: %s", target)
    return target


def _note(folder: Path, key: str, name: str, entry: dict) -> None:
    meta = _sidecar(folder)
    table = meta.get(key)
    if not isinstance(table, dict):
        table = {}
    table[name] = entry
    Config.set_entity_metadata(folder, {key: table})


def import_items(level: Level, sources, category: str = "", link: bool = False,
                 user: str = "", comment: str = "") -> list[Path]:
    """Bring *sources* (files and/or folders) into a level.

    Copy (the default): each file is copied into ``<level>/<category>/``; a
    folder is copied whole, under its own name. *link*: nothing is copied —
    an entry pointing at each source is recorded instead. Either way the
    category folder's sidecar remembers the source, who and when.

    Nothing is ever overwritten: a name already there raises
    :class:`LibraryError` before anything is copied. Returns the new paths
    (the targets, for links)."""
    srcs = [Path(s) for s in sources]
    if not srcs:
        raise LibraryError("Nothing to import")
    missing = [s for s in srcs if not s.exists()]
    if missing:
        raise LibraryError(f"Not found: {', '.join(str(m) for m in missing)}")
    names = [s.name for s in srcs]
    if len(set(n.lower() for n in names)) != len(names):
        raise LibraryError("Two of the items have the same name")
    folder = level.root.joinpath(*category_path(category))
    taken = set()
    if folder.is_dir():
        taken = {p.name.lower() for p in folder.iterdir()}
        links = _sidecar(folder).get(_LINKS_KEY)
        if isinstance(links, dict):
            taken |= {str(k).lower() for k in links}
    clash = [n for n in names if n.lower() in taken]
    if clash:
        raise LibraryError(
            f"Already in this category: {', '.join(clash)}. Rename, or pick another category.")
    for s in srcs:
        try:
            Path(os.path.abspath(folder)).relative_to(os.path.abspath(s))
        except ValueError:
            continue
        raise LibraryError(f"Cannot import {s.name} into itself")

    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise LibraryError(f"Cannot create {folder}: {exc}") from exc
    stamp = datetime.now().isoformat(timespec="seconds")
    done: list[Path] = []
    for src in srcs:
        entry = {"user": user, "date": stamp, "comment": comment}
        if link:
            _note(folder, _LINKS_KEY, src.name, {"target": str(src), **entry})
            done.append(src)
            continue
        dest = folder / src.name
        try:
            if src.is_dir():
                shutil.copytree(src, dest)
            else:
                shutil.copy2(src, dest)
        except OSError as exc:
            raise LibraryError(f"Could not copy {src.name}: {exc}") from exc
        if src.is_dir():          # the copied folder remembers where it came from
            Config.set_entity_metadata(dest, {"imported_from": {"source": str(src), **entry}})
        else:
            _note(folder, _IMPORTS_KEY, src.name, {"source": str(src), **entry})
        done.append(dest)
    log.info("library: %d item(s) %s into %s", len(done),
             "linked" if link else "copied", folder)
    return done


def remove_link(level: Level, category: str, name: str) -> bool:
    """Forget a link (the files it points at are never touched)."""
    folder = level.root.joinpath(*category_path(category))
    meta = _sidecar(folder)
    links = meta.get(_LINKS_KEY)
    if not isinstance(links, dict) or name not in links:
        return False
    del links[name]
    Config.set_entity_metadata(folder, {_LINKS_KEY: links})
    return True


# ---------------------------------------------------------------------------
# Tags and notes
# ---------------------------------------------------------------------------

def _folder_of(level: Level, item: LibraryItem) -> Path:
    """The folder whose sidecar speaks of *item*."""
    if item.category in (LOOSE, TEXTURE_SETS):
        return level.root
    return level.root.joinpath(*[p for p in item.category.split("/") if p])


def clean_tag(text: str) -> str:
    """A tag as it is stored: trimmed, single spaces. Raises
    :class:`LibraryError` for an empty one or one with ``, ; /`` (they
    separate tags when several are typed at once)."""
    tag = " ".join(str(text or "").split())
    if not _TAG_RE.match(tag):
        raise LibraryError(f"Invalid tag '{text}': a word or two, no comma or slash")
    return tag


def split_tags(text: str) -> list[str]:
    """``"sky, sunset; warm"`` -> ``["sky", "sunset", "warm"]``."""
    out: list[str] = []
    for part in re.split(r"[,;]", str(text or "")):
        if part.strip():
            tag = clean_tag(part)
            if tag.lower() not in [t.lower() for t in out]:
                out.append(tag)
    return out


def set_tags(level: Level, item: LibraryItem, tags) -> tuple:
    """Replace the tags of a resource (an empty list removes them all)."""
    clean: list[str] = []
    for tag in tags:
        tag = clean_tag(tag)
        if tag.lower() not in [t.lower() for t in clean]:
            clean.append(tag)
    folder = _folder_of(level, item)
    table = _table(_sidecar(folder), _TAGS_KEY)
    if clean:
        table[item.name] = clean
    else:
        table.pop(item.name, None)
    try:
        Config.set_entity_metadata(folder, {_TAGS_KEY: table})
    except OSError as exc:
        raise LibraryError(f"Cannot save the tags: {exc}") from exc
    return tuple(clean)


def add_tags(level: Level, item: LibraryItem, tags) -> tuple:
    return set_tags(level, item, list(item.tags) + list(tags))


def remove_tag(level: Level, item: LibraryItem, tag: str) -> tuple:
    return set_tags(level, item, [t for t in item.tags if t.lower() != str(tag).lower()])


def all_tags(level: Level) -> dict[str, int]:
    """``{tag: how many resources carry it}`` in a level, most used first."""
    counts: dict[str, int] = {}
    for _category, items in list_library(level):
        for item in items:
            for tag in item.tags:
                counts[tag] = counts.get(tag, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower())))


def set_note(level: Level, item: LibraryItem, text: str) -> None:
    """Write (or clear) the note of a resource."""
    folder = _folder_of(level, item)
    table = _table(_sidecar(folder), _NOTES_KEY)
    table[item.name] = str(text or "").strip()
    try:
        Config.set_entity_metadata(folder, {_NOTES_KEY: table})
    except OSError as exc:
        raise LibraryError(f"Cannot save the note: {exc}") from exc


def frame_samples(item: LibraryItem, count: int = 16) -> list[Path]:
    """Up to *count* files spread over a frame range, first to last — what a
    preview scrubs through."""
    files = [Path(f) for f in item.files]
    if item.kind != "sequence" or item.udim or len(files) <= count:
        return files                          # tiles are never skipped: each is a place
    step = (len(files) - 1) / (count - 1)
    return [files[round(i * step)] for i in range(count)]


def frames_text(item: LibraryItem) -> str:
    """``1001–1120 · 120 frames · 2 missing`` / ``1001–1004 · 4 tiles``."""
    if not item.frames:
        return ""
    a, b = item.frames
    what = ("tile" if item.udim else "frame") + ("s" if item.count != 1 else "")
    text = (f"{a}" if a == b else f"{a}–{b}") + f" · {item.count} {what}"
    return text + (f" · {item.missing_frames} missing" if item.missing_frames else "")


# ---------------------------------------------------------------------------
# UDIM tiles
# ---------------------------------------------------------------------------

def tile_number(u: int, v: int) -> int:
    """The UDIM number of the tile at column *u*, row *v* (both from 0):
    ``1001 + u + 10 × v``."""
    return UDIM_FIRST + int(u) + UDIM_COLUMNS * int(v)


def tile_uv(number: int) -> tuple[int, int]:
    """Where a tile sits in the UV space: ``(column, row)`` from 0 —
    1001 is (0, 0), 1002 is one to the right, 1011 is one up."""
    n = int(number) - UDIM_FIRST
    return n % UDIM_COLUMNS, n // UDIM_COLUMNS


@dataclass
class TileMap:
    """The tiles of one picture, laid out as they sit in the UV space."""
    tiles: dict                        # {tile number: its file, or None}
    partial: dict = field(default_factory=dict)   # {tile number: (maps that lack it…)}

    @property
    def numbers(self) -> list[int]:
        return sorted(self.tiles)

    @property
    def box(self) -> tuple[int, int, int, int]:
        """``(first column, first row, columns, rows)`` around the tiles."""
        us = [tile_uv(n)[0] for n in self.tiles]
        vs = [tile_uv(n)[1] for n in self.tiles]
        return min(us), min(vs), max(us) - min(us) + 1, max(vs) - min(vs) + 1

    @property
    def columns(self) -> int:
        return self.box[2]

    @property
    def rows(self) -> int:
        return self.box[3]

    @property
    def empty(self) -> tuple:
        """The numbers inside the block that have no file. Not a fault by
        itself — a layout can be L-shaped — but worth a look."""
        return tuple(sorted(n for row in self.grid() for n in row if n not in self.tiles))

    def grid(self) -> list[list[int]]:
        """The block row by row, **top row first** (V goes up, as in a UV
        editor): ``[[1011, 1012], [1001, 1002]]``."""
        u0, v0, columns, rows = self.box
        return [[tile_number(u0 + u, v0 + v) for u in range(columns)]
                for v in range(rows - 1, -1, -1)]


def tile_map(item: LibraryItem) -> TileMap | None:
    """The tile map of a UDIM resource; None for anything else."""
    if not item.udim or not item.numbers:
        return None
    return TileMap({int(n): Path(f) for n, f in zip(item.numbers, item.files)})


def tiles_text(tiles: TileMap | None) -> str:
    """``2 × 2 · 1012 empty`` — the shape of the block, and what it lacks."""
    if tiles is None or not tiles.tiles:
        return ""
    text = f"{tiles.columns} × {tiles.rows}"
    empty = tiles.empty
    if empty:
        shown = ", ".join(str(n) for n in empty[:4]) + ("…" if len(empty) > 4 else "")
        text += f" · {shown} empty"
    return text


@dataclass
class TextureTiles:
    """One map of a texture set, and the tiles it lacks next to the others."""
    token: str                         # DIFF, ROUGH, NRM…
    resolution: str
    color_space: str
    udims: tuple = ()
    missing: tuple = ()                # tiles the other maps have and this one does not


def texture_tiles(asset, item: LibraryItem) -> tuple[list[TextureTiles], TileMap | None]:
    """The maps of a texture set with their tiles, and the set's tile map.
    A map with **fewer tiles than the others** is the usual texturing
    accident (one export forgotten): its missing tiles are named, and marked
    on the map. Raises what the Texture Array raises (a set off the rule)."""
    from escale.core import textures

    array = textures.texture_array(asset, item.name)
    every = sorted({u for tmap in array.maps.values() for u in tmap.udims})
    rows, partial = [], {}
    pictures: dict = {}
    for token, tmap in array.maps.items():
        missing = tuple(u for u in every if tmap.udims and u not in tmap.udims)
        rows.append(TextureTiles(token, tmap.resolution, tmap.color_space,
                                 tuple(tmap.udims), missing))
        for u in missing:
            partial.setdefault(u, []).append(token)
        if tmap.udims and len(tmap.files) == len(tmap.udims):
            for u, f in zip(tmap.udims, tmap.files):
                pictures.setdefault(u, Path(f))     # the first map that has the tile
    if not every:
        return rows, None
    return rows, TileMap({u: pictures.get(u) for u in every},
                         {u: tuple(t) for u, t in partial.items()})


def texture_summary(asset, item: LibraryItem) -> list[str]:
    """The maps of a texture set (``DIFF 4K · 4 tiles``…), read through the
    Texture Array; a line saying why when the set does not follow the rule."""
    try:
        rows, _tiles = texture_tiles(asset, item)
    except Exception as exc:
        return [str(exc)]
    lines = []
    for row in rows:
        tiles = f" · {len(row.udims)} tile{'s' if len(row.udims) != 1 else ''}" if row.udims else ""
        lack = (" · missing " + ", ".join(str(u) for u in row.missing)) if row.missing else ""
        lines.append(f"{row.token}  {row.resolution}  {row.color_space}{tiles}{lack}")
    return lines or ["no map follows the texture naming rule"]
