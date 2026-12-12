"""What the ESCALE nodes read and write — the project's publishes.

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
from escale.core import context as core_context
from escale.core.publish import (create_product, find_publish, list_publishes, next_version,
                                 product_ext, product_names, publish, set_published)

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

def _id_of(entity) -> str:
    return Path(os.path.relpath(entity.path, entity.project.root)).as_posix()


def entity_id(entity) -> str:
    return _id_of(entity)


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
    sits in the name (ESCALE publishes ``smoke_v003.0101.vdb``, and before
    2026-12-02 ``smoke.0101_v003.vdb``: the version is the same in every
    file, so it is never mistaken for the frame)."""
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


# -- packages (ESC_assetPackage, ESC_shotPackage) -------------------------------

# the product a package node reads, by kind (the names DERIVE publishes under)
PACKAGE_PRODUCTS = {"asset": "usdAssetPackage", "shot": "usdShotPackage"}


def package_entity(project, kind: str, entity_id: str = "", scene_path=""):
    """The asset (or shot) whose package a node reads: the one named by
    *entity_id*, else the one the scene belongs to. Raises
    :class:`LibraryError` when there is none, or when it is the other kind
    (a shot given to the asset node)."""
    other = "shot" if kind == "asset" else "asset"
    if str(entity_id or "").strip():
        entity = entity_from_id(project, entity_id)
        if kind_of(entity) != kind:
            raise LibraryError(
                f"{entity.full_name} is {'an' if other == 'asset' else 'a'} {other}: "
                f"use ESC_{other}Package for it")
        return entity
    found = core_context.context_of(scene_path, project) if scene_path else None
    entity = found.entity if found is not None else None
    if entity is None or kind_of(entity) != kind:
        where = (f"belongs to the {other} {entity.full_name}" if entity is not None
                 else f"is not inside {'an' if kind == 'asset' else 'a'} {kind}")
        raise LibraryError(f"This scene {where}: pick the {kind.capitalize()} on the node")
    return entity


def package_versions(entity, product: str) -> list:
    """``[(version, label)]`` of a package, newest first — for the Version
    menu: ``("v01.003", "v01.003 - PUBLISH - a comment")``."""
    try:
        found = sorted(list_publishes(entity, product), key=lambda p: p.version, reverse=True)
    except Exception:
        return []
    out = []
    for info in found:
        label = info.version.text + (" - PUBLISH" if info.published else "")
        comment = " ".join(str(info.comment or "").split())
        if comment:
            label += " - " + (comment if len(comment) <= 40 else comment[:39] + "…")
        out.append((info.version.text, label))
    return out


def resolve_package(project, kind: str, entity_id: str = "", scene_path="",
                    product: str = "", rule: str = RULE_PUBLISH, extensions=None) -> dict:
    """What a package node reads: like :func:`resolve`, with the entity
    found from the scene when none is named and the product being the
    kind's package."""
    entity = package_entity(project, kind, entity_id, scene_path)
    product = str(product or "").strip() or PACKAGE_PRODUCTS[kind]
    try:
        return resolve(project, _id_of(entity), product, rule or RULE_PUBLISH,
                       LOP_EXTENSIONS if extensions is None else extensions)
    except LibraryError as exc:
        if "has no publish" in str(exc):
            raise LibraryError(
                f"{entity.full_name} has no {product} yet: build it with DERIVE "
                f"(or publish one), then press Update") from None
        raise


# -- writing a publish (ESC_write) ----------------------------------------------

WRITE_SOP = ("usd", "usda", "usdc", "abc", "fbx", "obj", "bgeo.sc", "ply")
WRITE_LOP = ("usd", "usda", "usdc")
PER_FRAME = ("obj", "bgeo.sc", "bgeo", "ply")      # one file per frame over a range


def scene_entity(project, entity_id: str = "", scene_path=""):
    """The asset or shot a write is for: the one named by *entity_id*, else
    the one the scene file belongs to (its ESCALE context). Raises
    :class:`LibraryError` when neither gives one."""
    if str(entity_id or "").strip():
        return entity_from_id(project, entity_id)
    found = core_context.context_of(scene_path, project) if scene_path else None
    if found is None or found.entity is None:
        raise LibraryError(
            "This scene is not inside an asset or shot of the project. Save it "
            "with ESCALE first, or pick the Entity on the node.")
    return found.entity


def write_extension(product: str, fmt: str = "auto", lop: bool = False) -> str:
    """The extension a write uses (no dot): the format chosen, or with
    ``auto`` the one the product's name says (``usdModeling`` → ``usd``,
    ``abcLayout`` → ``abc``, ``bgeoFX`` → ``bgeo.sc``). Raises
    :class:`LibraryError` for a format this kind of node cannot write."""
    allowed = WRITE_LOP if lop else WRITE_SOP
    fmt = str(fmt or "auto").strip().lstrip(".").lower()
    if fmt == "auto":
        fmt = product_ext(product).lstrip(".").lower()
        if fmt not in allowed:
            if lop:
                fmt = "usd"                           # Solaris writes USD
            else:
                raise LibraryError(
                    f"Cannot tell the format from the product name '{product}': "
                    f"pick one in Format ({', '.join(allowed)})")
    if fmt not in allowed:
        where = "Solaris" if lop else "SOPs"
        raise LibraryError(f".{fmt} cannot be written from {where} "
                           f"(here: {', '.join(allowed)})")
    return fmt


def task_ok(entity, task: str) -> bool:
    """Is *task* written the way the project writes names? (camelCase in
    THE PROTOCOL; a project may have freed its names.)"""
    from escale.core import naming

    try:
        from escale.core import convention
    except ImportError:                      # an ESCALE older than 0.4.0
        return naming.validate_camel_case(task)
    return convention.of(entity).valid_name(task)[0]


# Houdini's frame token in the names ESCALE proposes. Four digits, always:
# how many digits a frame takes is the software's own business (change the
# token in the node's path for another count), not a setting of ESCALE.
# Reading the frames back never depends on it: the digits are read from the
# files themselves (`_sequence_of`).
FRAME_TOKEN = "$F4"


def write_name(entity, product: str, ext: str, frames: bool = False) -> str:
    """The working file name of a write: ``<entity>_<product>.<ext>``, with
    Houdini's frame token (``$F4``) before
    the extension when there is one file per frame. The publish gives it
    its version."""
    frame = f".{FRAME_TOKEN}" if frames and ext in PER_FRAME else ""
    return f"{export_stem(entity, product)}{frame}.{ext}"


def render_identifiers(entity) -> list:
    """The identifiers a render of *entity* can go under: those of THE
    PROTOCOL and the project's own."""
    from escale.core import media

    return list(media.identifier_catalog(entity.project))


def render_output(entity, identifier: str, render_type: str = "",
                  extension: str = "exr") -> dict:
    """Where the next render of *identifier* goes and what its frames are
    called, by the project's naming convention — with Houdini's frame token
    (``$F4``) as the frame. ``{"version", "folder", "name", "path"}``; nothing is made."""
    from escale.core import media
    from escale.core.exceptions import EscaleError

    if not hasattr(media, "render_output"):
        raise LibraryError("This needs ESCALE 0.5.3 or later")
    try:
        return media.render_output(entity, identifier, render_type, extension,
                                   frame=FRAME_TOKEN)
    except EscaleError as exc:
        raise LibraryError(str(exc)) from exc


def export_stem(entity, product: str) -> str:
    """What an exported file is called before its version — the project's
    naming convention says (``<entity>_<product>`` in THE PROTOCOL, and in
    an ESCALE older than 0.4.0, which has no convention to ask)."""
    try:
        from escale.core import convention
    except ImportError:
        return f"{entity.full_name}_{product}"
    return convention.of(entity).export_stem(entity.full_name, product)


def next_write(entity, product: str, step: str = "minor") -> str:
    """The version the next write of *product* gets (``v01.003``)."""
    try:
        return next_version(entity, product, step if step in ("minor", "major") else "minor").text
    except Exception:
        return ""


def publish_written(project, entity, product: str, files, comment: str = "",
                    user: str = "", step: str = "minor", tag: bool = False) -> dict:
    """Turn the files a node just wrote into a publish: copied to
    ``export/<product>/<version>/`` under their versioned names, with who,
    when and the comment; the product's folder is made the first time.
    Returns ``{"info", "file", "version", "label"}``."""
    files = [Path(f) for f in files]
    if not files:
        raise LibraryError("Nothing was written (check the node's input)")
    try:
        if product not in product_names(entity):
            create_product(entity, product)
        info = publish(entity, product, files, comment=comment, user=user,
                       bump=step if step in ("minor", "major") else "minor")
        if tag:
            info = set_published(entity, product, info.version, True, user=user) or info
    except LibraryError:
        raise
    except Exception as exc:
        raise LibraryError(str(exc)) from exc
    main = info.main_files[0] if info.main_files else info.files[0]
    sequence = None
    try:
        sequence = sequence_of(main, info.files)
    except Exception:
        sequence = None
    target = Path(main).with_name(sequence["name"]) if sequence else Path(main)
    return {"info": info, "file": contract(target, project.root),
            "version": info.version.text, "label": describe(entity, info)}


def write_products(entity) -> list:
    """The products a write can go to, for the node's menu."""
    try:
        return list(product_names(entity))
    except Exception:
        return []


# -- the ESCALE menu: where a scene is, saving it into ESCALE --------------------

SCENE_EXTENSIONS = (".hip", ".hiplc", ".hipnc")
NOT_SET = ("You are not set in a project. Open a scene from ESCALE, or use "
           "ESCALE > Save As in ESCALE... to put this one in an asset or a shot.")


def where(scene_path="") -> dict:
    """Where a scene is, in ESCALE's terms — its "oz": ``{"project",
    "entity", "kind", "department", "task", "version", "set"}`` (``set`` =
    it is inside an asset or a shot). Empty values for what does not apply;
    read from where the file is, never remembered."""
    out = {"project": None, "entity": None, "kind": "", "department": "", "task": "",
           "version": "", "set": False, "scene": str(scene_path or "")}
    found = core_context.context_of(scene_path) if scene_path else None
    if found is None:
        return out
    out["project"] = found.project
    out["entity"] = found.entity
    out["kind"] = found.kind
    out["department"] = found.department or ""
    out["task"] = found.task or ""
    out["version"] = str(getattr(found.version, "text", found.version) or "")
    out["set"] = found.entity is not None
    return out


def where_lines(scene_path="") -> list[str]:
    """What *Where am I?* prints: the project, the asset or shot, the
    department, the task and the version of the open scene — or that it is
    not set in a project."""
    here = where(scene_path)
    name = Path(str(scene_path)).name if scene_path else ""
    if here["project"] is None:
        return ["ESCALE - " + NOT_SET] + ([f"  Scene       {scene_path}"] if name else [])
    project = here["project"]
    lines = [f"ESCALE - where this scene is",
             f"  Project     {project.name}   ({Path(project.root).as_posix()})"]
    if not here["set"]:
        lines.append("  This scene is in the project, but in no asset and no shot: use "
                     "ESCALE > Save As in ESCALE... to put it in one.")
    else:
        entity = here["entity"]
        if here["kind"] == "asset":
            lines.append(f"  Asset       {entity.full_name}   ({entity.display_category})")
        else:
            lines.append(f"  Shot        {entity.full_name}   (sequence {entity.sequence})")
        lines.append(f"  Department  {here['department'] or '- (not in a department folder)'}")
        lines.append(f"  Task        {here['task'] or '-'}")
        lines.append(f"  Version     {here['version'] or '- (not a versioned scene name)'}")
    lines.append(f"  Scene       {name}")
    return lines


def where_message(lines) -> str:
    """The lines of *Where am I?* for a window. The console lines its
    columns up with spaces; a message box has no fixed-width letters, so
    each ``Label     value`` line becomes ``Label:  value`` there, under the
    first line said on its own."""
    import re

    out = []
    for line in lines:
        text = str(line)
        if text.startswith("ESCALE - "):
            text = text[len("ESCALE - "):]
            text = text[:1].upper() + text[1:]
        found = re.match(r"\s+([A-Z][A-Za-z]*) {2,}(\S.*)$", text)
        out.append(f"{found.group(1)}:  {found.group(2)}" if found else text.strip())
    return "\n\n".join(["\n".join(out[:1]), "\n".join(out[1:])]).strip()


def versions_line() -> str:
    """Which ESCALE and which Houdini plugin this Houdini is running — the
    last line of *Where am I?*. The plugin Houdini runs is a copy made when
    it was downloaded: when something looks unchanged after an update, this
    line says whether the update reached Houdini."""
    import re

    try:
        import escale
        app = str(getattr(escale, "__version__", "") or "unknown")
    except Exception:
        app = "unknown"
    plugin = "unknown"
    try:
        manifest = Path(__file__).resolve().parents[3] / "plugin.yaml"
        for line in manifest.read_text(encoding="utf-8").splitlines():
            found = re.match(r"\s*version\s*:\s*['\"]?([0-9][^'\"\s#]*)", line)
            if found:
                plugin = found.group(1)
                break
    except OSError:
        pass
    return f"  Running     ESCALE {app} - Houdini plugin {plugin}"


def departments_for(entity) -> list:
    """``[(department, exists)]`` an asset or shot can be saved in: the ones
    it has, then the ones of the project's plan it does not have yet."""
    from escale.core import status

    try:
        have = list(status.existing_departments(entity))
        plan = [d for d in status.planned_departments(entity) if d not in have]
    except Exception:
        have, plan = list(entity.list_departments()), []
    return [(d, True) for d in have] + [(d, False) for d in plan]


def tasks_for(entity, department: str) -> list[str]:
    """The tasks a department already has (``main`` first when it has none)."""
    from escale.core.entity import DEFAULT_TASK

    try:
        tasks = list(entity.list_tasks(department)) if department else []
    except Exception:
        tasks = []
    return tasks or [DEFAULT_TASK]


def plan_scene(entity, department: str, task: str, extension: str = ".hip",
               step: str = "minor") -> dict:
    """Where *Save As in ESCALE* / *Version up* will write: ``{"version",
    "path", "name"}`` — nothing is created. Raises :class:`LibraryError` for
    a department or task name the project's rules refuse."""
    from escale.core import naming, versioning

    department, task = str(department or "").strip(), str(task or "").strip()
    if not department:
        raise LibraryError("Pick a department")
    if not task:
        raise LibraryError("Pick a task, or type a new one (main)")
    ok, why = naming.validate_department_name(department)
    if not ok:
        raise LibraryError(why)
    if not getattr(entity.project, "is_prism", False) and not task_ok(entity, task):
        raise LibraryError(f"The task '{task}' must be camelCase: a lowercase letter "
                           f"first, no space (main, blocking, lookA)")
    extension = extension if extension in SCENE_EXTENSIONS else ".hip"
    try:
        version, path = versioning.plan_version(
            entity, department, task, extension,
            step if step in ("minor", "major") else "minor")
    except Exception as exc:
        raise LibraryError(str(exc)) from exc
    return {"version": version, "path": path, "name": path.name}


def record_scene(entity, department: str, task: str, version, comment: str = "",
                 user: str = "") -> None:
    """Note a scene Houdini just saved as a version (who, when, why)."""
    from escale.core import versioning

    try:
        versioning.record_version(entity, department, task, version, comment, user)
    except Exception as exc:
        raise LibraryError(f"The scene is saved, but its note could not be written: {exc}") \
            from exc

