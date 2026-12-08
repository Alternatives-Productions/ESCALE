"""The project's own rules, read from ESCALE — when ESCALE can be reached.

AZOTH must give the names of **this** project, not THE PROTOCOL's from
memory: a project may change its patterns, its folders, its departments.
ESCALE already writes all of it out as one document (the page of Settings ›
Project › Naming convention). This file asks ESCALE for that document.

**This is the only file of AZOTH's Houdini half that touches ESCALE's
code, and it never needs it.** AZOTH still starts, chats and reads the
scene in a Houdini opened by hand on a machine that has no ESCALE:

- ESCALE's code is looked for only when a question needs it (`core`), in
  the folders ESCALE said it is in (``$ESCALE_AZOTH_ESCALE``, written by
  AZOTH's own package file, or ``$ESCALE_ROOT``, written by ESCALE's
  Houdini plugin). Every call is guarded: a failure is an answer in plain
  words, never an error in the artist's face.
- When it is not there, or the open scene is in no project, the answer
  falls back to **THE PROTOCOL's own rules** — a note shipped with AZOTH
  (``soul/knowledge/escale/the-protocol.md``), written by ESCALE's code and
  checked by a test so it cannot fall behind — and says that a project may
  have changed them.

Three things come out of here: the few lines put in AZOTH's starting
instructions (`block`), and its two tools, ``escale_convention`` (a chapter
of the page) and ``escale_check_name`` (is this name valid here?).
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

ENV_ROOTS = ("ESCALE_AZOTH_ESCALE", "ESCALE_ROOT")      # where ESCALE's code may be
NOTE = Path(__file__).resolve().parent / "soul" / "knowledge" / "escale" / "the-protocol.md"
NOTE_ID = "azoth:escale/the-protocol.md"
PAGE_MAX = 12000             # characters of a chapter handed over at once

NOT_REACHED = ("ESCALE's code cannot be reached from this Houdini (ESCALE's Houdini plugin "
               "is off, or Houdini was not set up by ESCALE on this machine)")
NO_PROJECT = "The open scene is in no ESCALE project"

_found: dict = {}


def _load() -> SimpleNamespace:
    from escale.core import context, convention_doc, convention_text, name_check
    from escale.core.project import Project

    return SimpleNamespace(context=context, convention_doc=convention_doc,
                           convention_text=convention_text, name_check=name_check,
                           Project=Project)


def core(env=None):
    """ESCALE's code, or ``None`` when it cannot be reached. Looked for
    again each time it was not found (the artist may switch the plugin on);
    kept once found."""
    if "core" in _found:
        return _found["core"]
    env = os.environ if env is None else env
    try:
        _found["core"] = _load()
        return _found["core"]
    except Exception:
        pass
    added = []
    for name in ENV_ROOTS:
        root = str(env.get(name, "") or "")
        if root and root not in sys.path and os.path.isdir(os.path.join(root, "escale")):
            sys.path.append(root)
            added.append(root)
    if not added:
        return None
    try:
        _found["core"] = _load()
        return _found["core"]
    except Exception:
        for root in added:                    # leave Python's path as it was
            if root in sys.path:
                sys.path.remove(root)
        return None


def forget() -> None:
    """Look for ESCALE's code again next time (tests; a plugin switched on)."""
    _found.clear()


def project_of(place: dict | None, env=None):
    """``(core, project)`` for *place* (``{"file": the scene, "project":
    $ESCALE_PROJECT}``): the project the scene file is in, else the one
    ESCALE opened Houdini for. Either may be ``None``."""
    found = core(env)
    if found is None:
        return None, None
    place = place or {}
    project = None
    scene = str(place.get("file") or "")
    if scene:
        try:
            here = found.context.context_of(scene)
            project = here.project if here is not None else None
        except Exception:
            project = None
    root = str(place.get("project") or "")
    if project is None and root:
        try:
            project = found.Project.load(root)
        except Exception:
            project = None
    return found, project


def document(place: dict | None = None, env=None) -> tuple:
    """``(core, doc, where)``: the page of the scene's project (*where* =
    ``"project"``), THE PROTOCOL's own when the scene is in none
    (``"protocol"``), or ``(None, None, "none")`` without ESCALE's code."""
    found, project = project_of(place, env)
    if found is None:
        return None, None, "none"
    try:
        doc = found.convention_doc.build(project)
    except Exception:
        try:
            doc, project = found.convention_doc.build(None), None
        except Exception:
            return None, None, "none"
    return found, doc, "project" if project is not None else "protocol"


# -- the project's notebook, and the project's names ---------------------------------------

CONFIG_FILE = "project_config.yaml"      # what marks a project's pipeline folder
NOTES_DIR = "azoth"                      # the project's notebook lives in <pipeline>/azoth


def _pipeline_without_escale(place: dict) -> Path | None:
    """The project's pipeline folder found by looking only: the folder,
    right under the project's root, that holds the project's settings file.
    The root is ``$ESCALE_PROJECT``, else looked for above the scene file."""
    candidates = []
    root = str((place or {}).get("project") or "")
    if root:
        candidates.append(Path(root))
    scene = str((place or {}).get("file") or "")
    if scene and Path(scene).is_absolute():
        candidates += list(Path(scene).parents)[:12]
    for folder in candidates:
        try:
            for child in sorted(folder.iterdir()):
                if child.is_dir() and (child / CONFIG_FILE).is_file():
                    return child
        except OSError:
            continue
    return None


def notes_folder(place: dict | None, env=None) -> Path | None:
    """Where the notebook of the scene's project is kept —
    ``<pipeline>/azoth`` — or ``None`` when the scene is in no project. The
    pipeline folder is asked to ESCALE (a project may have renamed it), and
    found by looking when ESCALE cannot be reached."""
    try:
        _found, project = project_of(place, env)
    except Exception:
        project = None
    pipeline_dir = getattr(project, "pipeline_dir", None) if project is not None else None
    if pipeline_dir is None:
        pipeline_dir = _pipeline_without_escale(place or {})
    return Path(pipeline_dir) / NOTES_DIR if pipeline_dir is not None else None


def project_names(place: dict | None, env=None) -> tuple:
    """``(names, looks_like)`` — what the scene's project is called (its
    name, its abbreviation, the asset or shot of the scene, its sequence),
    and a function saying whether a word is written like one of its assets
    or shots (``None`` without ESCALE): what a personal notebook refuses."""
    place = place or {}
    names = [str(place.get(key) or "") for key in ("name", "abbr", "entity", "sequence")]
    looks_like = None
    try:
        _found, project = project_of(place, env)
    except Exception:
        project = None
    if project is not None:
        names += [str(getattr(project, "name", "") or ""),
                  str(getattr(project, "abbreviation", "") or "")]
        convention = getattr(project, "convention", None)
        if convention is not None:
            def looks_like(word: str) -> bool:
                if convention.is_asset_name(word):
                    return True
                try:
                    convention.parse_shot(word)
                    return True
                except Exception:
                    return False
    seen, unique = set(), []
    for name in names:
        if name and name not in seen:
            seen.add(name)
            unique.append(name)
    return unique, looks_like


def note_text() -> str:
    """THE PROTOCOL's own rules, as shipped with AZOTH."""
    try:
        return NOTE.read_text(encoding="utf-8")
    except OSError:
        return ""


def _note_short() -> str:
    """The *At a glance* lines of the shipped note."""
    text = note_text()
    match = re.search(r"^## At a glance\n+(.*?)(?=^#{1,2} )", text, re.S | re.M)
    return match.group(1).strip() if match else ""


def _note_chapters() -> list:
    """``[(heading, text)]`` — the chapters of the shipped note."""
    out = []
    for piece in re.split(r"(?m)^(?=## )", note_text()):
        if piece.startswith("## "):
            head = piece.splitlines()[0][3:].strip()
            # a part's own title ("# Task statuses") closes the chapter before it
            body = re.split(r"(?m)^# ", piece)[0]
            out.append((head, body.strip()))
    return out


def block(place: dict | None = None, env=None) -> str:
    """The lines about names in AZOTH's starting instructions: the short
    form of the scene's project, or what stands in for it and why."""
    found, doc, where = document(place, env)
    tools = ("escale_convention gives a whole chapter (textures, publishes, renders, task "
             "statuses, the folders); escale_check_name says whether a name is valid here.")
    if where == "project":
        return ("# The names of this project (read from ESCALE when this chat started)\n"
                + found.convention_text.short(doc) + "\n" + tools)
    if where == "protocol":
        return (f"# Names\n{NO_PROJECT}: no project's rules apply to it yet. THE PROTOCOL's "
                "own rules, which a project may change:\n"
                + found.convention_text.short(doc) + "\n" + tools)
    short = _note_short()
    return (f"# Names\n{NOT_REACHED}: the project's own rules cannot be read. THE PROTOCOL's "
            "own rules follow; a project may have changed them, so say that a name is "
            "THE PROTOCOL's default when you give one.\n" + short
            + f"\nThe whole of it is the document {NOTE_ID}.")


def _page(text: str, offset: int = 0) -> str:
    offset = max(0, int(offset or 0))
    piece = text[offset:offset + PAGE_MAX]
    rest = len(text) - offset - len(piece)
    if rest > 0:
        piece += f"\n\n[{rest} more characters: ask again with offset {offset + len(piece)}]"
    return piece


def _place(ctx) -> dict:
    """Where the open scene is, asked to Houdini (nothing without it)."""
    try:
        from . import scene

        return scene.pipeline_place()
    except Exception:
        return {}


def convention_tool(args: dict, ctx=None, place: dict | None = None, env=None) -> str:
    """A chapter of the project's page, or its short form and the list of
    chapters when none is asked for."""
    place = _place(ctx) if place is None else place
    key = str((args or {}).get("chapter") or "").strip()
    offset = int((args or {}).get("offset") or 0)
    found, doc, where = document(place, env)
    if where == "none":
        chapters = _note_chapters()
        head = (f"{NOT_REACHED}. These are THE PROTOCOL's own rules; the project may have "
                "changed them.\n\n")
        if not key:
            return head + _note_short() + "\n\nChapters: " + "; ".join(h for h, _t in chapters)
        wanted = key.lower()
        for heading, text in chapters:
            if wanted in heading.lower() or wanted.lstrip("0") == heading.split(" ")[0].lstrip("0"):
                return head + _page(text, offset)
        return head + f"No chapter {key!r}. Chapters: " + "; ".join(h for h, _t in chapters)
    text_of = found.convention_text
    whose = "" if where == "project" else f"{NO_PROJECT}: THE PROTOCOL's own rules.\n\n"
    if not key:
        return (whose + text_of.short(doc) + "\n\nChapters (ask for one by its id):\n"
                + "\n".join(f"- {line}" for line in text_of.chapter_names(doc)))
    number, chapter = text_of.find_chapter(doc, key)
    if chapter is None:
        return (f"No chapter {key!r}. Chapters:\n"
                + "\n".join(f"- {line}" for line in text_of.chapter_names(doc)))
    return whose + text_of.whose(doc) + "\n\n" + _page(text_of.chapter_text(chapter, number),
                                                      offset)


def check_name_tool(args: dict, ctx=None, place: dict | None = None, env=None) -> str:
    """Is this name valid in the scene's project, and what does it say?"""
    name = str((args or {}).get("name") or "").strip()
    if not name:
        raise ValueError("name is required.")
    kind = str((args or {}).get("kind") or "").strip()
    place = _place(ctx) if place is None else place
    found, project = project_of(place, env)
    if found is None:
        return (f"{NOT_REACHED}: a name cannot be checked here. THE PROTOCOL's own patterns "
                "(a project may have changed them):\n" + _note_short())
    try:
        report = found.name_check.report(project, name, kind)
    except Exception as exc:
        return f"The name could not be checked: {exc}"
    if project is None:
        return f"{NO_PROJECT}: checked against THE PROTOCOL's own rules.\n" + report
    return f"In project {getattr(project, 'name', '')}:\n" + report
