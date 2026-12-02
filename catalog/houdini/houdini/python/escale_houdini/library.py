"""What the ESCALE Importer can import — the project's publishes.

No Houdini and no Qt here: this is ESCALE's own core (``escale.core``) asked
a few simple questions, so the same answers serve the browser window, the
node's *Update* button and the tests.

An asset or shot is named by its **id**: its folder, written from the project
root with forward slashes (``03_production/assets/chara/ADP_chara_hero``).
That is what the node keeps in its *Entity* parameter.

Files are kept as ``$ESCALE_PROJECT/...`` so a scene opens the same on a
machine where the project lives elsewhere (``/mnt/projects`` here, ``D:\\``
there) — the rule DERIVE already follows.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from escale.core import user_settings
from escale.core.config import Config
from escale.core.entity import Asset, Shot, is_asset
from escale.core.project import Project
from escale.core.publish import find_publish, list_publishes

VARIABLE = "ESCALE_PROJECT"
RULE_PUBLISH = "publish"      # the PUBLISH-tagged version, else the latest
RULE_LATEST = "latest"
RULES = (RULE_PUBLISH, RULE_LATEST)

# what each kind of node can read, best first
SOP_EXTENSIONS = (".bgeo.sc", ".bgeo", ".abc", ".usd", ".usdc", ".usda", ".usdz",
                  ".obj", ".fbx", ".ply", ".vdb")
LOP_EXTENSIONS = (".usd", ".usdc", ".usda", ".usdz", ".abc", ".vdb")

# caches written one file per frame: such a publish is read as a sequence
SEQUENCE_EXTENSIONS = (".vdb", ".bgeo.sc", ".bgeo", ".ply", ".obj")
_DIGITS_RE = re.compile(r"(\d+)")

_TOKEN_RE = re.compile(r"^\$(?:ESCALE_PROJECT|\{ESCALE_PROJECT\})(?=[/\\]|$)")


class LibraryError(Exception):
    """Something the artist can fix: the message is shown as it is."""


# -- the project ------------------------------------------------------------

def project_root_of(path) -> Path | None:
    """The project a file belongs to: the first folder above it that holds
    an ESCALE project config."""
    if not path:
        return None
    here = Path(path)
    for folder in (here, *here.parents):
        try:
            if Config.find(folder) is not None:
                return folder
        except OSError:
            continue
    return None


def find_project(scene_path="", env=None) -> Project | None:
    """The project to browse: ``$ESCALE_PROJECT`` (set by ESCALE when it
    opens Houdini), else the project the scene file lives in, else the last
    project opened in ESCALE."""
    env = os.environ if env is None else env
    candidates = [env.get(VARIABLE, ""), project_root_of(scene_path)]
    try:
        settings = user_settings.load()
        candidates.append(settings.get("last_project", ""))
        candidates += [r.get("root", "") for r in settings.get("recent_projects", [])
                       if isinstance(r, dict)]
    except Exception:
        pass
    for root in candidates:
        if not root:
            continue
        try:
            return Project.load(root)
        except Exception:
            continue
    return None


def recent_projects() -> list:
    """``[(name, root), ...]`` — the projects ESCALE opened lately."""
    try:
        recent = user_settings.load().get("recent_projects", [])
    except Exception:
        return []
    return [(str(r.get("name") or Path(r["root"]).name), str(r["root"]))
            for r in recent if isinstance(r, dict) and r.get("root")]


# -- assets and shots ---------------------------------------------------------

def entity_id(entity) -> str:
    return Path(os.path.relpath(entity.path, entity.project.root)).as_posix()


def entity_from_id(project, ident: str):
    """The asset or shot an id names. Raises :class:`LibraryError`."""
    ident = str(ident or "").strip().strip("/")
    if not ident:
        raise LibraryError("No asset or shot chosen yet — press Browse")
    path = Path(project.root) / ident
    if not path.is_dir():
        raise LibraryError(f"Not in project {project.name}: {ident}")
    cls = Asset if _inside(path, project.assets_root) else Shot
    try:
        return cls.from_path(project, path)
    except Exception as exc:
        raise LibraryError(f"Not an ESCALE {cls.__name__.lower()}: {ident}") from exc


def _inside(path: Path, parent: Path) -> bool:
    try:
        Path(os.path.abspath(path)).relative_to(os.path.abspath(parent))
        return True
    except ValueError:
        return False


def entities(project, kind: str = "asset") -> list:
    """``[(group, [entity, ...]), ...]`` — assets by category folder, or
    shots by sequence."""
    groups: dict = {}
    if kind == "shot":
        for shot in project.list_shots():
            groups.setdefault(shot.sequence, []).append(shot)
    else:
        for asset in project.list_assets():
            sub = getattr(asset, "subfolder", "")
            group = f"{asset.display_category}/{sub}" if sub else asset.display_category
            groups.setdefault(group, []).append(asset)
    return sorted(groups.items(), key=lambda kv: str(kv[0]).lower())


def kind_of(entity) -> str:
    return "asset" if is_asset(entity) else "shot"


# -- publishes --------------------------------------------------------------

def products(entity, extensions=None) -> list:
    """``[(product, [PublishInfo newest first]), ...]`` — only products that
    have a publish (with a file one of *extensions* when given)."""
    found: dict = {}
    for info in list_publishes(entity):
        if extensions is None or _usable(info, extensions):
            found.setdefault(info.product_type, []).append(info)
    return [(name, sorted(infos, key=lambda p: p.version, reverse=True))
            for name, infos in sorted(found.items())]


def pick_publish(entity, product: str, rule: str = RULE_PUBLISH):
    """The publish a rule points at: ``publish`` = the newest version carrying
    the PUBLISH tag, the latest when none does; ``latest``; or an exact
    version (``v02.003``). Returns ``(PublishInfo, note)`` — the note says
    when the rule fell back."""
    if not product:
        raise LibraryError("No product chosen yet — press Browse")
    found = sorted(list_publishes(entity, product), key=lambda p: p.version)
    if not found:
        raise LibraryError(f"{entity.full_name} has no publish of {product}")
    rule = (rule or RULE_PUBLISH).strip()
    if rule == RULE_LATEST:
        return found[-1], ""
    if rule == RULE_PUBLISH:
        tagged = [p for p in found if p.published]
        if tagged:
            return tagged[-1], ""
        return found[-1], "no PUBLISH tag yet: using the latest"
    try:
        info = find_publish(entity, product, rule)
    except Exception:
        raise LibraryError(
            f"Version must be publish, latest or like v02.003 (got {rule!r})") from None
    if info is None:
        have = ", ".join(p.version.text for p in found)
        raise LibraryError(f"{product} has no version {rule} (has {have})")
    return info, ""


def _ext(path) -> str:
    name = Path(path).name.lower()
    return ".bgeo.sc" if name.endswith(".bgeo.sc") else Path(name).suffix


def _usable(info, extensions) -> bool:
    return any(_ext(f) in extensions for f in info.files)


def pick_file(info, extensions) -> Path:
    """The file of a publish a node should read: its main file when it has
    one, else the first file in the order of *extensions*."""
    for pool in (info.main_files, info.files):
        usable = [f for f in pool if _ext(f) in extensions]
        if usable:
            return min(usable, key=lambda f: (extensions.index(_ext(f)), f.name))
    raise LibraryError(
        f"{info.product_type} {info.version.text} holds no file this node can read "
        f"({', '.join(f.name for f in info.files) or 'empty'})")


def sequence_of(path, files) -> dict | None:
    """When *path* is one frame of a file-per-frame cache among *files*
    (``smoke.0101.vdb``, ``smoke.0102.vdb``…), how Houdini should read the
    whole of it: ``{"name": "smoke.$F4.vdb", "first": 101, "last": 140,
    "count": 40}``. ``None`` for a single file.

    The frame is the one number that changes from file to file — wherever it
    sits in the name (ESCALE publishes ``smoke.0101_v003.vdb``: the version
    is the same in every file, so it is never mistaken for the frame)."""
    path = Path(path)
    if _ext(path) not in SEQUENCE_EXTENSIONS:
        return None
    mine = _DIGITS_RE.split(path.name)             # text, digits, text, digits…
    frames: dict = {}
    for other in files:
        other = Path(other)
        if other.parent != path.parent:
            continue
        parts = _DIGITS_RE.split(other.name)
        if len(parts) != len(mine) or parts[0::2] != mine[0::2]:
            continue
        differ = [i for i in range(1, len(parts), 2) if parts[i] != mine[i]]
        if len(differ) > 1:
            continue
        frames[other] = (differ[0] if differ else None, parts)
    slots = {slot for slot, _parts in frames.values() if slot is not None}
    if len(slots) != 1:
        return None                                # alone, or not one varying number
    slot = slots.pop()
    numbers = sorted(parts[slot] for _slot, parts in frames.values())
    widths = {len(n) for n in numbers}
    token = f"$F{widths.pop()}" if len(widths) == 1 and len(numbers[0]) > 1 else "$F"
    values = sorted(int(n) for n in numbers)
    return {"name": "".join(mine[:slot] + [token] + mine[slot + 1:]),
            "first": values[0], "last": values[-1], "count": len(values)}


def resolve(project, ident: str, product: str, rule: str, extensions) -> dict:
    """Everything the node needs after a pick or an Update. A publish that
    is a file-per-frame cache gives a ``$F`` path (``sequence`` says which
    frames exist)."""
    entity = entity_from_id(project, ident)
    info, note = pick_publish(entity, product, rule)
    path = pick_file(info, extensions)
    sequence = sequence_of(path, info.files)
    target = path.with_name(sequence["name"]) if sequence else path
    label = describe(entity, info, note)
    if sequence:
        label += f" · frames {sequence['first']}-{sequence['last']}"
    return {
        "entity": entity,
        "info": info,
        "path": path,
        "sequence": sequence,
        "file": contract(target, project.root),
        "version": info.version.text,
        "note": note,
        "label": label,
    }


def describe(entity, info, note: str = "") -> str:
    text = f"{entity.full_name} · {info.product_type} · {info.version.text}"
    if info.published:
        text += " · PUBLISH"
    return f"{text} ({note})" if note else text


# -- $ESCALE_PROJECT ----------------------------------------------------------

def contract(path, root) -> str:
    """*path* as the node stores it: ``$ESCALE_PROJECT/...`` inside the
    project, the absolute path otherwise. Forward slashes on every system."""
    full = os.path.abspath(str(path))
    base = os.path.abspath(str(root))
    try:
        rel = os.path.relpath(full, base)
    except ValueError:                      # another drive on Windows
        return Path(full).as_posix()
    if rel == os.curdir:
        return f"${VARIABLE}"
    if rel.startswith(os.pardir):
        return Path(full).as_posix()
    return f"${VARIABLE}/{Path(rel).as_posix()}"


def expand(text: str, root) -> Path:
    text = str(text or "").strip()
    m = _TOKEN_RE.match(text)
    if m:
        rest = text[m.end():].lstrip("/\\")
        return Path(root) / rest if rest else Path(root)
    return Path(text)
