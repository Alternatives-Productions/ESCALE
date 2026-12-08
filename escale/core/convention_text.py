"""THE PROTOCOL of a project as plain text — the third reader of the page.

``convention_doc.build`` makes one document; the web page
(``convention_html``) and the Settings page (``gui/convention_section``)
draw it for people. This module writes it as plain Markdown, for readers
that are not people in front of ESCALE: the assistant inside Houdini
(AZOTH reads a project's rules through it), a terminal, a note.

- :func:`short` — the few lines to know first: whose rules they are, what
  the project changed, and one line per kind of name with its pattern and
  an example (the *At a glance* table).
- :func:`chapter_text` — one chapter; :func:`find_chapter` finds it by its
  id, its number or words of its title.
- :func:`render` — the whole page.

Every kind of block of the document is written here too
(`BLOCKS`): a test fails when a new kind is added to the document and not
to the three readers. No Qt.
"""

from __future__ import annotations

from escale.core import convention_doc

# the kinds of block this reader writes (see convention_doc's table)
BLOCKS = ("p", "note", "rule", "list", "table", "examples", "path", "tree")


def _cell(text) -> str:
    return str(text).replace("|", "/").replace("\n", " ")


def block_text(kind: str, value) -> str:
    """One block of a chapter, as Markdown."""
    if kind == "p":
        return str(value)
    if kind == "note":
        return f"Note: {value}"
    if kind == "path":
        return f"On disk: `{value}`"
    if kind == "list":
        return "\n".join(f"- {item}" for item in value)
    if kind == "examples":
        return "\n".join(f"- `{name}`" + (f" ({what})" if what else "")
                         for name, what in value)
    if kind == "table":
        mono = set(value.get("mono") or ())
        lines = [f"{value['caption']}:"] if value.get("caption") else []
        lines.append("| " + " | ".join(_cell(h) for h in value["head"]) + " |")
        lines.append("|" + "|".join(" --- " for _h in value["head"]) + "|")
        for row in value["rows"]:
            cells = [f"`{_cell(c)}`" if i in mono and str(c) else _cell(c)
                     for i, c in enumerate(row)]
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines)
    if kind == "tree":
        lines = [f"{value['caption']}:"] if value.get("caption") else []
        for depth, name, what in value["rows"]:
            lines.append("  " * int(depth) + f"- `{name}`" + (f" - {what}" if what else ""))
        return "\n".join(lines)
    if kind == "rule":
        state = convention_doc.STATE_TEXT.get(value.get("state", ""), value.get("state", ""))
        lines = [f"Rule - {value['title']} ({state.lower()}):",
                 f"- pattern: `{value['pattern']}`",
                 f"- example: `{value['example']}`"]
        for word, meaning in value.get("words") or ():
            lines.append(f"- `{word}`: {meaning}")
        if value.get("why"):
            lines.append(f"- {value['why']}")
        return "\n".join(lines)
    return ""


def chapter_text(chapter: dict, number: int = 0) -> str:
    """One chapter: its title, then its blocks."""
    head = f"## {number:02d} {chapter['title']}" if number else f"## {chapter['title']}"
    body = [block_text(kind, value) for kind, value in chapter["blocks"]]
    return "\n\n".join([head] + [b for b in body if b])


def chapter_names(doc: dict) -> list:
    """``["01 general - General rules (Naming convention)", …]`` — what a
    reader picks a chapter from."""
    return [f"{number:02d} {c['id']} - {c['title']} ({c.get('part', '')})"
            for number, c in enumerate(doc["chapters"], 1)]


def find_chapter(doc: dict, key) -> tuple:
    """``(number, chapter)`` for *key* — an id (``textures``), a number
    (``7``), or words of the title (``folder``); ``(0, None)`` when nothing
    fits."""
    wanted = str(key or "").strip().lower()
    if not wanted:
        return 0, None
    chapters = list(enumerate(doc["chapters"], 1))
    if wanted.lstrip("0").isdigit():
        index = int(wanted)
        return next(((n, c) for n, c in chapters if n == index), (0, None))
    for test in (lambda c: c["id"].lower() == wanted,
                 lambda c: c["title"].lower() == wanted,
                 lambda c: wanted in c["title"].lower() or wanted in c["id"].lower(),
                 lambda c: all(word in (c["title"] + " " + c.get("part", "")).lower()
                               for word in wanted.split())):
        for number, chapter in chapters:
            if test(chapter):
                return number, chapter
    return 0, None


def whose(doc: dict) -> str:
    """One sentence: whose rules these are, and what the project changed."""
    project = doc.get("project") or ""
    if doc.get("prism"):
        return (f"{project or 'This project'} follows Prism's own names and folders; "
                "THE PROTOCOL's rules are given for reference.")
    if not project:
        return "THE PROTOCOL's own rules (no project)."
    if doc.get("protocol", True):
        return f"Project {project} ({doc.get('abbreviation', '')}): THE PROTOCOL's rules, unchanged."
    changed = ", ".join(doc.get("changed_titles") or [])
    return (f"Project {project} ({doc.get('abbreviation', '')}): THE PROTOCOL's rules, "
            f"with its own for: {changed}.")


def short(doc: dict) -> str:
    """The rules in a dozen lines: whose they are, then each kind of name
    with its pattern and one example."""
    lines = [whose(doc)]
    for row in doc["glance"]:
        lines.append(f"- {row['thing']}: `{row['pattern']}`  e.g. `{row['example']}`")
    return "\n".join(lines)


def render(doc: dict) -> str:
    """The whole page as Markdown."""
    parts = [f"# {doc.get('title') or convention_doc.TITLE}", doc.get("lead", ""),
             "## At a glance", short(doc)]
    part = None
    for number, chapter in enumerate(doc["chapters"], 1):
        if chapter.get("part") and chapter["part"] != part:
            part = chapter["part"]
            parts.append(f"# {part}")
        parts.append(chapter_text(chapter, number))
    editing = doc.get("editing") or {}
    if editing.get("title"):
        points = "\n".join(f"- {title}: {text}" for title, text in editing.get("points") or [])
        parts.append("\n\n".join(x for x in (
            f"## {editing['title']}", editing.get("lead", ""), points,
            f"Where: {editing['where']}" if editing.get("where") else "") if x))
    return "\n\n".join(p for p in parts if p).strip() + "\n"


def for_project(project=None) -> str:
    """:func:`render` of *project*'s page (THE PROTOCOL's own without one)."""
    return render(convention_doc.build(project))
