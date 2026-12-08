"""Is this name right, here? — a name read against a project's convention.

``project.convention`` builds and reads every name; this module asks it the
question a person (or the assistant inside Houdini) asks: *I have this
name, what is it, and is it a valid one in this project?* It tries the
name against each kind the convention can read back — a scene file, a
texture, an asset, a shot, a sequence — and says which one it is and what
it says, or why it is none of them.

Nothing is decided here: every answer comes from the convention's own
``parse_…`` functions, so it is the answer ESCALE itself would act on.
Published files and renders are written by the convention but not read
back by it (ESCALE finds them by their folder): they are not checked here.
No Qt.
"""

from __future__ import annotations

from pathlib import Path

from escale.core import convention as core_convention
from escale.core import filetypes, naming
from escale.core.exceptions import EscaleError

KINDS = ("scene", "texture", "asset", "shot", "sequence")
WORDS = {"scene": "scene file", "texture": "texture", "asset": "asset name",
         "shot": "shot name", "sequence": "sequence name"}


def _reason(exc: Exception) -> str:
    return str(exc).strip() or type(exc).__name__


def _try_scene(conv, name: str, entity_name) -> dict:
    software = filetypes.detect(name)
    if software.id == "other":
        raise naming.NamingError(
            f"'{Path(name).suffix or 'no extension'}' is not a file of one of the "
            "softwares ESCALE lists")
    read = conv.parse_scene(name, entity_name)
    out = {"entity": read["entity_name"], "department": read["department"],
           "task": read["task"], "version": read["version"].text,
           "extension": read["extension"], "software": software.label}
    built = conv.scene_filename(read["entity_name"], read["department"], read["task"],
                                read["version"], read["extension"])
    if built != name:
        # read by an earlier pattern of the project: still a version, but
        # not the name ESCALE would write today
        out["written today as"] = built
    return out


def _try_texture(conv, name: str, extra) -> dict:
    if Path(name).suffix.lower() not in naming.TEXTURE_EXTENSIONS:
        raise naming.NamingError(
            f"'{Path(name).suffix or 'no extension'}' is not a texture format "
            f"({', '.join(naming.TEXTURE_EXTENSIONS)})")
    read = conv.parse_texture(name, extra)
    return {key: value for key, value in read.items() if value not in ("", None)}


def _try_asset(conv, name: str) -> dict:
    read = conv.parse_asset(name)
    out = {"abbreviation": read["abbreviation"], "category": read["category"],
           "name": read["name"]}
    if read.get("variant"):
        out["variant"] = f"{read['variant']['lod']}{read['variant']['geo']}"
    if conv.categories and read["category"] not in conv.categories:
        raise naming.NamingError(
            f"'{read['category']}' is not a category of this project "
            f"({', '.join(conv.categories)})")
    return out


def _try_shot(conv, name: str) -> dict:
    read = conv.parse_shot(name)
    return {"sequence": conv.normalize_sequence(read["sequence"]),
            "shot": conv.normalize_shot(read["shot"])}


def _try_sequence(conv, name: str) -> dict:
    if not conv.is_sequence_name(name):
        raise naming.NamingError(f"'{name}' is not written like a sequence")
    return {"sequence": name}


def read(project, name: str, kind: str = "", entity_name: str | None = None) -> dict:
    """What *name* is in *project* (THE PROTOCOL's rules without one).

    Returns ``{"name", "valid", "kind", "reads", "why"}``: ``kind`` is one of
    `KINDS` when the name is valid (``reads`` = what it says, in order), and
    ``why`` lists, for each kind tried, the reason it is not that —
    ``{"asset": "Cannot parse asset name …"}``. With *kind* given, only that
    kind is tried.
    """
    conv = core_convention.of(project)
    name = str(name or "").strip()
    wanted = str(kind or "").strip().lower()
    aliases = {"scene file": "scene", "file": "scene", "map": "texture"}
    wanted = aliases.get(wanted, wanted)
    if wanted and wanted not in KINDS:
        raise EscaleError(f"Unknown kind '{kind}' (one of: {', '.join(KINDS)})")
    extra = ()
    if project is not None:
        try:
            from escale.core import textures

            extra = tuple(textures.project_texture_types(project))
        except Exception:
            extra = ()
    tries = {
        "scene": lambda: _try_scene(conv, name, entity_name),
        "texture": lambda: _try_texture(conv, name, extra),
        "asset": lambda: _try_asset(conv, name),
        "shot": lambda: _try_shot(conv, name),
        "sequence": lambda: _try_sequence(conv, name),
    }
    out = {"name": name, "valid": False, "kind": "", "reads": {}, "why": {}}
    if not name:
        out["why"] = {k: "no name given" for k in ([wanted] if wanted else KINDS)}
        return out
    for candidate in ([wanted] if wanted else KINDS):
        try:
            reads = tries[candidate]()
        except (EscaleError, ValueError, KeyError, TypeError) as exc:
            out["why"][candidate] = _reason(exc)
            continue
        out.update(valid=True, kind=candidate, reads=reads, why={})
        return out
    return out


def _a(word: str) -> str:
    return ("an " if word[:1] in "aeiou" else "a ") + word


def report(project, name: str, kind: str = "", entity_name: str | None = None) -> str:
    """:func:`read` in a few lines of plain words."""
    found = read(project, name, kind, entity_name)
    if found["valid"]:
        lines = [f"'{found['name']}' is a valid {WORDS[found['kind']]} here. It reads:"]
        lines += [f"- {key}: {value}" for key, value in found["reads"].items()]
        if "written today as" in found["reads"]:
            lines.append("It is read (an earlier pattern of the project), but ESCALE would "
                         "write that name differently today.")
        return "\n".join(lines)
    lines = [f"'{found['name']}' is not a valid name here."]
    lines += [f"- not {_a(WORDS.get(k, k))}: {why}" for k, why in found["why"].items()]
    return "\n".join(lines)
