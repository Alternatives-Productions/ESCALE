"""Documentation AZOTH can read without the internet.

Two shelves:

- **Houdini's own help.** Houdini ships its whole manual on disk, in
  ``$HFS/houdini/help`` — one text page per node, VEX function and Python
  (HOM) class, packed in a few zip files. It is the exact manual of the
  Houdini that is running, so a parameter it names exists. When a page is
  missing (a studio's own asset), the node type itself is asked: its help
  text and the help of each of its parameters.
- **The knowledge folders.** The documents AZOTH ships with
  (``soul/knowledge``) and the user's own folders of notes (settings →
  ``docs_dirs``): Markdown or plain text.

Nothing is loaded until asked for; the list of help pages is read once.
"""

from __future__ import annotations

import os
import re
import zipfile
from pathlib import Path

PAGE_MAX = 12000             # characters of a page handed over at once
KNOWLEDGE_EXT = (".md", ".txt", ".rst")
FILE_MAX = 1_000_000         # a larger file is not a note
_VERSION = re.compile(r"^\d+(\.\d+)*$")
_DROP = ("#icon", "#tags", "#bestbet", "#version", "#since", "#internal")
# context name -> the folder of its pages in the manual
CONTEXT_DIRS = {"sop": "sop", "object": "obj", "obj": "obj", "dop": "dop", "lop": "lop",
                "cop2": "cop2", "cop": "cop", "top": "top", "driver": "out", "rop": "out",
                "out": "out", "vop": "vop", "chop": "chop", "shop": "shop", "apex": "apex"}

_index_cache: dict = {}


def hfs() -> str:
    """Where Houdini is installed."""
    root = os.environ.get("HFS", "")
    if not root:
        try:
            import hou

            root = hou.getenv("HFS") or ""
        except Exception:
            root = ""
    return root


def help_root() -> Path | None:
    root = hfs()
    folder = Path(root) / "houdini" / "help" if root else None
    return folder if folder is not None and folder.is_dir() else None


def help_index(root: Path | None = None) -> dict:
    """Every help page: ``{key: (zip file or None, path inside)}`` where the
    key reads ``nodes/sop/scatter``, ``vex/functions/noise``, ``hom/hou/Node``."""
    root = help_root() if root is None else Path(root)
    if root is None:
        return {}
    cached = _index_cache.get(str(root))
    if cached is not None:
        return cached
    index: dict = {}
    try:
        entries = sorted(root.iterdir())
    except OSError:
        entries = []
    for entry in entries:
        if entry.suffix.lower() == ".zip" and entry.is_file():
            try:
                with zipfile.ZipFile(entry) as archive:
                    names = archive.namelist()
            except (OSError, zipfile.BadZipFile):
                continue
            stem = entry.stem.lower()
            for name in names:
                if not name.lower().endswith(".txt"):
                    continue
                key = name[:-4].strip("/")
                if key.split("/")[0].lower() != stem:
                    key = f"{stem}/{key}"
                index.setdefault(key.lower(), (entry, name))
        elif entry.is_dir():
            for page in entry.rglob("*.txt"):
                key = page.relative_to(root).as_posix()[:-4]
                index.setdefault(key.lower(), (None, str(page)))
    _index_cache[str(root)] = index
    return index


def read_page(key: str, root: Path | None = None) -> str:
    where = help_index(root).get(key.lower())
    if where is None:
        raise KeyError(key)
    archive, inner = where
    if archive is None:
        raw = Path(inner).read_bytes()
    else:
        with zipfile.ZipFile(archive) as opened:
            raw = opened.read(inner)
    lines = [line for line in raw.decode("utf-8", "replace").splitlines()
             if not line.startswith(_DROP)]
    return "\n".join(lines).strip()


def _page(text: str, offset: int = 0, title: str = "") -> str:
    offset = max(0, int(offset or 0))
    part = text[offset:offset + PAGE_MAX]
    head = f"# {title}\n" if title else ""
    rest = len(text) - offset - len(part)
    tail = f"\n[{rest} more characters: ask again with offset={offset + len(part)}]" \
        if rest > 0 else ""
    return head + part + tail


def type_names(full: str) -> list:
    """The names a node type may have in the manual. A type is written
    ``namespace::name::version`` in Houdini and ``namespace--name-version``
    in the manual: ``labs::edge_color::2.0`` is looked up as
    ``labs--edge_color-2.0``, then without the version, then without the
    namespace."""
    parts = [p for p in str(full).split("::") if p]
    version = parts.pop() if len(parts) > 1 and _VERSION.match(parts[-1]) else ""
    name = parts[-1] if parts else str(full)
    spaced = "--".join(parts)
    names = []
    if version:
        names += [f"{spaced}-{version}", f"{name}-{version}"]
    names += [spaced, name]
    seen, out = set(), []
    for candidate in names:
        if candidate and candidate.lower() not in seen:
            seen.add(candidate.lower())
            out.append(candidate.lower())
    return out


def find_node_page(context: str, kind: str, root: Path | None = None) -> str:
    index = help_index(root)
    folder = CONTEXT_DIRS.get(str(context).lower(), str(context).lower())
    for name in type_names(kind):
        key = f"nodes/{folder}/{name}"
        if key in index:
            return key
    return ""


def search_help(query: str, root: Path | None = None, limit: int = 25) -> list:
    words = [w for w in re.split(r"[\s/:.]+", str(query).lower()) if w]
    if not words:
        return []
    hits = []
    for key in help_index(root):
        if all(word in key for word in words):
            last = key.rsplit("/", 1)[-1]
            score = (0 if last == words[-1] else 1, len(key))
            hits.append((score, key))
    return [key for _, key in sorted(hits)[:limit]]


def _from_node_type(context: str, kind: str) -> str:
    """What the node type itself says, when the manual has no page for it."""
    import hou

    categories = hou.nodeTypeCategories()
    match = [c for name, c in categories.items() if name.lower() == str(context).lower()]
    node_type = match[0].nodeTypes().get(kind) if match else None
    if node_type is None:
        return ""
    lines = [f"{node_type.description()} ({context} {kind})", ""]
    try:
        embedded = node_type.embeddedHelp() or ""
    except Exception:
        embedded = ""
    if embedded.strip():
        lines += [embedded.strip(), ""]
    lines.append("Parameters:")
    try:
        templates = node_type.parmTemplateGroup().entriesWithoutFolders()
    except Exception:
        templates = node_type.parmTemplates()
    for template in templates:
        try:
            kind_name = template.type().name()
            if kind_name in ("Separator", "Label", "Folder", "FolderSet"):
                continue
            help_text = (template.help() or "").strip().replace("\n", " ")
            lines.append(f"- {template.name()} ({template.label()}, {kind_name})"
                         + (f": {help_text}" if help_text else ""))
        except Exception:
            continue
    return "\n".join(lines)


def houdini_help(args: dict, ctx=None) -> str:
    """The tool: a node, a VEX function, a HOM class, or a search."""
    topic = str(args.get("topic") or "").strip()
    offset = int(args.get("offset") or 0)
    root = args.get("_root")                       # the tests point at a made-up manual
    index = help_index(root)
    context, kind = str(args.get("context") or ""), ""
    if topic.startswith("/"):                      # a node of the scene: its type
        import hou

        node = hou.node(topic)
        if node is None:
            raise ValueError(f"No node at {topic!r}.")
        context, kind = node.type().category().name(), node.type().name()
    elif context:
        kind = topic
    if kind:
        key = find_node_page(context, kind, root)
        if key:
            return _page(read_page(key, root), offset, key)
        text = ""
        try:
            text = _from_node_type(context, kind)
        except Exception:
            pass
        if text:
            return _page(text, offset, f"{context} {kind} (from the node type: no manual page)")
        raise ValueError(f"No help found for the {context} operator {kind!r}.")
    low = topic.lower()
    if low.startswith("hou."):                     # hou.Node, hou.Node.createNode
        name = low.split(".")[1]
        key = f"hom/hou/{name}"
        if key in index:
            return _page(read_page(key, root), offset, key)
    direct = [low, f"nodes/{low}", f"vex/functions/{low}", f"expressions/{low}"]
    for key in direct:
        if key in index:
            return _page(read_page(key, root), offset, key)
    hits = search_help(topic, root)
    if len(hits) == 1:
        return _page(read_page(hits[0], root), offset, hits[0])
    if hits:
        return ("Several pages match - ask again with one of these as the topic:\n"
                + "\n".join(hits))
    if not index:
        return ("Houdini's help files were not found on this machine "
                "($HFS/houdini/help). Use web_fetch on "
                "https://www.sidefx.com/docs/houdini/ instead.")
    raise ValueError(f"No help page matches {topic!r}. Try fewer words, or a context "
                     "and an operator name.")


# -- the knowledge folders --------------------------------------------------------

def shipped_dir() -> Path:
    return Path(__file__).resolve().parent / "soul" / "knowledge"


def knowledge_dirs(settings: dict | None = None) -> list:
    """``[(label, folder)]`` — AZOTH's own documents first, then the user's."""
    dirs = [("azoth", shipped_dir())]
    for index, folder in enumerate((settings or {}).get("docs_dirs") or []):
        path = Path(str(folder)).expanduser()
        if path.is_dir():
            dirs.append((f"docs{index + 1}", path))
    return [(label, path) for label, path in dirs if path.is_dir()]


def knowledge_files(settings: dict | None = None, limit: int = 3000) -> list:
    """``[(id, path)]`` — the id (``azoth:usd/layers.md``) is what the model
    gives back to read one."""
    found = []
    for label, folder in knowledge_dirs(settings):
        for path in sorted(folder.rglob("*")):
            if len(found) >= limit:
                return found
            if path.suffix.lower() not in KNOWLEDGE_EXT or not path.is_file():
                continue
            if any(part.startswith(".") for part in path.relative_to(folder).parts):
                continue
            if path.name.lower() == "readme.md" and label == "azoth":
                continue
            found.append((f"{label}:{path.relative_to(folder).as_posix()}", path))
    return found


def _title(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for _ in range(30):
                line = handle.readline()
                if not line:
                    break
                if line.startswith("#"):
                    return line.lstrip("#").strip()
    except OSError:
        pass
    return path.stem


def knowledge_list(settings: dict | None = None, limit: int = 60) -> list:
    """Titles of the documents, for the model's starting instructions."""
    return [f"{ident} - {_title(path)}" for ident, path in knowledge_files(settings)[:limit]]


def docs_search(args: dict, ctx=None) -> str:
    query = str(args.get("query") or "")
    words = [w for w in re.split(r"\W+", query.lower()) if len(w) > 1]
    if not words:
        raise ValueError("query is required.")
    files = knowledge_files(getattr(ctx, "settings", None))
    if not files:
        return "There is no document to search: no knowledge folder is set."
    hits = []
    for ident, path in files:
        try:
            if path.stat().st_size > FILE_MAX:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        low = text.lower()
        name = ident.lower()
        score = sum(low.count(word) + 5 * name.count(word) for word in words)
        if not all(word in low or word in name for word in words):
            score = score // 4
        if score <= 0:
            continue
        lines = [line.strip() for line in text.splitlines()
                 if any(word in line.lower() for word in words)][:3]
        hits.append((score, ident, _title(path), lines))
    if not hits:
        return f"Nothing in the documents about {query!r}."
    out = []
    for _, ident, title, lines in sorted(hits, reverse=True)[:8]:
        out.append(f"{ident} - {title}")
        out += [f"    {line[:200]}" for line in lines]
    return "\n".join(out) + "\n\nRead one with docs_read."


def docs_read(args: dict, ctx=None) -> str:
    ident = str(args.get("doc") or "")
    for known, path in knowledge_files(getattr(ctx, "settings", None)):
        if known == ident:
            if path.stat().st_size > FILE_MAX:
                raise ValueError("That file is too large to be a note.")
            text = path.read_text(encoding="utf-8", errors="replace")
            return _page(text, int(args.get("offset") or 0), ident)
    raise ValueError(f"No document {ident!r}. Find the exact name with docs_search.")
