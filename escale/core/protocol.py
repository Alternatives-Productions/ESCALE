"""THE PROTOCOL reference notes shown on the Protocol tab.

A folder of Markdown files, browsed like a small vault: sub-folders are
chapters, ``.md`` files are notes, a leading number orders them and is hidden
(``1 Naming convention/2 Assets.md`` -> chapter *Naming convention*, note
*Assets*). The built-in copy ships in ``escale/protocol/``; the user
preference ``protocol_dir`` points the tab at another folder (their vault)
instead. No Qt here.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from escale.core import user_settings

log = logging.getLogger(__name__)

NOTE_SUFFIX = ".md"
PREF_KEY = "protocol_dir"        # user_settings["preferences"][PREF_KEY]

_ORDER_RE = re.compile(r"^\s*(\d+)[\s._-]+(.*)$")
_FRONTMATTER_RE = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.DOTALL)
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]")


@dataclass
class Node:
    """A chapter (folder) or a note (file) of the reference."""

    title: str
    path: Path
    is_dir: bool
    order: int = 10**6
    children: list["Node"] = field(default_factory=list)

    @property
    def id(self) -> str:
        return str(self.path)


def builtin_dir() -> Path:
    """The reference notes that ship with ESCALE."""
    return Path(__file__).resolve().parent.parent / "protocol"


def root(settings: dict | None = None) -> tuple[Path, bool]:
    """``(folder, is_builtin)``: the user's folder when set and present,
    else the built-in copy."""
    settings = user_settings.load() if settings is None else settings
    custom = str((settings.get("preferences") or {}).get(PREF_KEY, "") or "").strip()
    if custom:
        path = Path(custom).expanduser()
        if path.is_dir():
            return path, False
        log.warning("protocol folder %s not found, using the built-in notes", path)
    return builtin_dir(), True


def split_title(name: str) -> tuple[int, str]:
    """``"2 Assets"`` -> ``(2, "Assets")``; no number -> a large order."""
    m = _ORDER_RE.match(name)
    if m and m.group(2).strip():
        return int(m.group(1)), m.group(2).strip()
    return 10**6, name.strip()


def tree(folder: Path | None = None) -> list[Node]:
    """The chapters and notes under *folder*, ordered (number, then name).
    Hidden folders/files (``.``/``_`` prefix) and non-Markdown files are
    skipped; empty chapters too."""
    folder = root()[0] if folder is None else folder
    return _scan(folder)


def _scan(folder: Path) -> list[Node]:
    nodes: list[Node] = []
    try:
        entries = list(folder.iterdir())
    except OSError:
        return nodes
    for entry in entries:
        if entry.name.startswith((".", "_")):
            continue
        if entry.is_dir():
            children = _scan(entry)
            if not children:
                continue
            order, title = split_title(entry.name)
            nodes.append(Node(title, entry, True, order, children))
        elif entry.suffix.lower() == NOTE_SUFFIX and entry.name.lower() != "readme.md":
            order, title = split_title(entry.stem)
            nodes.append(Node(title, entry, False, order))
    nodes.sort(key=lambda n: (n.order, n.title.lower()))
    return nodes


def notes(folder: Path | None = None) -> list[Node]:
    """Every note, depth-first in display order."""
    out: list[Node] = []

    def walk(items):
        for n in items:
            if n.is_dir:
                walk(n.children)
            else:
                out.append(n)

    walk(tree(folder))
    return out


def _inside(path: Path, folder: Path) -> Path:
    target = Path(path).resolve()
    if folder.resolve() not in target.parents:
        raise ValueError(f"{path} is outside the protocol folder {folder}")
    return target


def raw(path: Path, folder: Path | None = None) -> str:
    """The note exactly as stored (for editing). Jailed like :func:`read`."""
    folder = root()[0] if folder is None else folder
    return _inside(path, folder).read_text(encoding="utf-8")


def write(path: Path, text: str, folder: Path | None = None) -> Path:
    """Save *text* into the note (jailed). Raises ``OSError`` when the
    folder is read-only (an installed package, a share without rights)."""
    folder = root()[0] if folder is None else folder
    target = _inside(path, folder)
    target.write_text(text, encoding="utf-8")
    log.info("protocol note saved: %s", target)
    return target


def read(path: Path, folder: Path | None = None) -> str:
    """The Markdown of a note, ready to render: frontmatter dropped,
    ``[[wikilinks]]`` reduced to their text. Refuses paths outside *folder*."""
    folder = root()[0] if folder is None else folder
    target = _inside(path, folder)
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as exc:
        return f"# Cannot read this note\n\n`{target.name}`: {exc}"
    text = _FRONTMATTER_RE.sub("", text, count=1)
    return _WIKILINK_RE.sub(lambda m: m.group(2) or m.group(1), text)
