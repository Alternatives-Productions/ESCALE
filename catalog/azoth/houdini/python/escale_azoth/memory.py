"""AZOTH's memory — two small notebooks kept between sessions.

- ``MEMORY.md`` — what AZOTH learned: how a setup is built here, a
  convention, a trap of a tool.
- ``USER.md``   — who it works with: preferences, habits.

And a third one that is **not the artist's**: ``PROJECT.md``, the notebook
of the project the open scene belongs to. It is kept **with the project**,
in its pipeline folder (``<pipeline>/azoth/PROJECT.md``), so everyone who
works on that project reads the same notes, and they stay with the project
when it is archived or handed over. It is the one place where the names of
a project — its assets, its shots, its client — may be written.

**What the personal notebooks refuse** (`forbidden`): a file path, and
the names of the project the artist is in (the project, the asset or shot
of the open scene, anything written like one of its assets or shots). Those
notebooks follow the artist from project to project: what belongs to one
project must not travel to the next. The refusal says where it goes
instead — the project's notebook.

**Two machines.** `Memory.incoming` lists what another machine's notebooks
hold that this one's do not; `Memory.take` adds the entries the artist
keeps. Nothing of this machine is ever replaced.

The format is Hermes's own, so the notebooks can travel to and from an
AZOTH that runs elsewhere: plain text, one entry after the other, separated
by a line holding only ``§``. Each notebook has a size limit (2200 and 1375
characters): when it is full, AZOTH must merge or drop entries before it
can add one — a memory that stays small stays useful.

**The template.** What each notebook is for is written once, in `TEMPLATE`:
those lines tell AZOTH what is worth keeping, and are shown, greyed, where
the artist writes in the notebooks themselves (AZOTH's settings › Memory).
A notebook also **starts** with a few entries: the starting set, shipped
with AZOTH (``soul/memory/``) or a studio's private one kept outside the
plugin (`starter_dir`). `Memory.start` gives them once — an entry that was
rewritten or removed never comes back, and one added to the starting set
later reaches everybody once (``starter.json`` remembers what was given).

The artist writes in the notebooks too (`text` / `set_text`): there, two
entries are simply two paragraphs, an empty line between them.

No Houdini and no Qt here.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SEP = "\n§\n"
FILES = {"memory": "MEMORY.md", "user": "USER.md"}
PROJECT = "project"                  # the third notebook: the project's, kept with it
PROJECT_FILE = "PROJECT.md"
PROJECT_DIR = "azoth"                # inside the project's pipeline folder
TITLES = {"memory": "MEMORY (your own notes)", "user": "USER (who you work with)",
          "project": "PROJECT (this project's notes, shared with everyone who works on it)"}
LIMITS = {"memory": 2200, "user": 1375, "project": 2200}
_SPLIT = re.compile(r"\r?\n§\r?\n")
STARTER = "starter.json"             # in the notebooks' folder: the starting entries given
# What each notebook is for: said to AZOTH, and shown to the artist as hints.
TEMPLATE = {
    "user": (
        # worded for both readers: the model (about the artist) and the artist
        "the department, and the work done most in Houdini",
        "the softwares and the renderer in use",
        "how answers are liked: short or explained, in which language",
        "what must always be asked before it is done",
    ),
    "memory": (
        "a convention of the team that ESCALE does not hold",
        "a trap of a tool or of a setup, and the way around it",
        "a way of building something that worked here",
    ),
    "project": (
        "a convention of this project that its naming rules do not say",
        "how its scenes and its assets are organised",
        "a trap of this project: an asset, a shot, a setup to handle with care",
    ),
}
ASK = {"user": "About you", "memory": "What AZOTH learned", "project": "This project"}

# -- what a personal notebook must not hold ------------------------------------------------

# where files live on a machine: a path starting there is a file path
_ROOTS = ("home", "mnt", "media", "users", "volumes", "net", "srv", "var", "opt", "tmp",
          "data", "jobs", "job", "prod", "projects", "project", "show", "shows", "work")
_PATH = re.compile(
    r"(?:\b[A-Za-z]:[\\/])"                       # C:\ or D:/
    r"|(?:\\\\[\w.$-]+[\\/])"                  # \\server\share
    r"|(?:(?<![\w.])/(?:" + "|".join(_ROOTS) + r")/[\w.$-]+)"   # /mnt/..., /home/...
    r"|(?:(?<![\w$])~[\\/])",                     # ~/...
    re.IGNORECASE)


def forbidden(content: str, names=(), looks_like=None) -> str:
    """Why *content* must not go in a **personal** notebook, or ``""``.

    *names*: what the project of the open scene is called (its name, its
    abbreviation, the asset or shot of the scene, the sequence).
    *looks_like(word)*: says whether a word is written like one of the
    project's assets or shots (asked to ESCALE when it can be reached)."""
    text = str(content or "")
    found = _PATH.search(text)
    if found:
        return (f"It holds a file path ({found.group(0).strip()}…): a path belongs to one "
                "machine and one project, not to a notebook that follows the artist. Say "
                "the same without the path.")
    for name in names or ():
        name = str(name or "").strip()
        if len(name) < 3:
            continue
        # a short code in capitals (an abbreviation) is matched as it is
        # written; a name, whatever its case
        flags = 0 if (name.isupper() and len(name) <= 4) else re.IGNORECASE
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text, flags):
            return (f"It names this project ({name}). The personal notebooks follow the "
                    "artist to other projects: what is about one project goes in the "
                    "project's own notebook (target 'project'), which stays with it.")
    if looks_like is not None:
        for word in re.findall(r"[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+", text):
            try:
                if looks_like(word):
                    return (f"It names an asset or a shot ({word}). That belongs to the "
                            "project: use the project's own notebook (target 'project').")
            except Exception:
                continue
    return ""


ENV_STARTER = "ESCALE_AZOTH_STARTER"     # a folder holding a studio's own starting set


def shipped_starter() -> Path:
    """The starting set shipped with AZOTH (public, neutral)."""
    return Path(__file__).resolve().parent / "soul" / "memory"


def starter_dir(settings: dict | None = None, env=None) -> Path:
    """The starting set in use: **a private one when there is one**, else
    the one shipped with AZOTH.

    A studio writes its own starting notes in a folder of its own — outside
    the plugin, which is public — and points AZOTH at it: the
    ``ESCALE_AZOTH_STARTER`` variable (for a whole studio), or *Starting
    set* in AZOTH's settings (for one machine). A private set takes the
    place of the shipped one; a folder that is not there is ignored."""
    import os

    env = os.environ if env is None else env
    for candidate in (env.get(ENV_STARTER, ""),
                      ((settings or {}).get("memory") or {}).get("starter", "")):
        candidate = str(candidate or "").strip()
        if candidate:
            folder = Path(candidate).expanduser()
            if folder.is_dir():
                return folder
    return shipped_starter()


def guide(project: bool = False) -> str:
    """What each notebook is for, in the words given to the model."""
    text = ("USER is for: " + "; ".join(TEMPLATE["user"]) + ".\n"
            "MEMORY is for: " + "; ".join(TEMPLATE["memory"]) + ".")
    if project:
        text += ("\nPROJECT is for: " + "; ".join(TEMPLATE["project"]) + ". It is kept "
                 "with the project and read by everyone who works on it: it is the only "
                 "notebook where the project, its assets and its shots may be named.")
    return text


def hint(target: str) -> str:
    """The greyed lines shown where the artist writes in a notebook."""
    target = str(target).lower() if str(target).lower() in TEMPLATE else "memory"
    lead = "One note per paragraph, an empty line between two notes. For example:\n"
    return lead + "\n".join(f"- {line}" for line in TEMPLATE[target])


class MemoryProblem(Exception):
    """The change cannot be made as asked; the message says why."""


def parse_entries(text: str) -> list:
    return [part.strip() for part in _SPLIT.split(text or "") if part.strip()]


def join_entries(entries) -> str:
    entries = list(entries)
    return SEP.join(entries) + ("\n" if entries else "")


def norm(text: str) -> str:
    """How two entries are compared: case and spacing do not count."""
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


class Memory:
    """The two notebooks of one user, in one folder."""

    def __init__(self, folder, limits: dict | None = None, project_folder=None):
        self.folder = Path(folder)
        # the folder of the project's notebook (<pipeline>/azoth), when the
        # open scene is in a project; set again when the scene changes
        self.project_folder = Path(project_folder) if project_folder else None
        self.limits = dict(LIMITS)
        for key, value in (limits or {}).items():        # "memory_limit" or "memory"
            name = str(key).replace("_limit", "")
            if name in LIMITS and value:
                self.limits[name] = int(value)

    def path(self, target: str) -> Path:
        target = self._target(target)
        if target == PROJECT:
            if self.project_folder is None:
                raise MemoryProblem(
                    "The open scene is in no ESCALE project: there is no project notebook "
                    "to write in. Save the scene in a project first.")
            return self.project_folder / PROJECT_FILE
        return self.folder / FILES[target]

    @staticmethod
    def _target(target: str) -> str:
        target = str(target or "").lower()
        return target if target in ("user", PROJECT) else "memory"

    def has_project(self) -> bool:
        return self.project_folder is not None

    def read(self, target: str) -> list:
        try:
            return parse_entries(self.path(target).read_text(encoding="utf-8"))
        except (OSError, MemoryProblem):
            return []

    def write(self, target: str, entries) -> None:
        path = self.path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_text(join_entries(entries), encoding="utf-8")
        tmp.replace(path)

    def plan(self, action: str, target: str = "memory", content: str = "",
             old_text: str = "") -> dict:
        """Work out a change without making it. Returns ``{"entries", "preview",
        "size", "limit", "same"}`` — *preview* is what is shown before the
        change is approved. Raises :class:`MemoryProblem` when it cannot be
        done (nothing to replace, notebook full…)."""
        target = self._target(target)
        if target == PROJECT:
            self.path(target)                    # says so when the scene is in no project
        limit = self.limits[target]
        entries = self.read(target)
        content = str(content or "").strip().replace(SEP, "\n")
        index = -1
        if action in ("replace", "remove"):
            needle = norm(old_text)
            if not needle:
                raise MemoryProblem("old_text is required: a few words of the entry to change.")
            found = [i for i, entry in enumerate(entries) if needle in norm(entry)]
            if not found:
                raise MemoryProblem("No entry contains old_text.")
            if len(found) > 1:
                raise MemoryProblem("old_text matches several entries - be more specific.")
            index = found[0]
        after = list(entries)
        if action == "add":
            if not content:
                raise MemoryProblem("content is required.")
            if any(norm(entry) == norm(content) for entry in entries):
                return {"entries": entries, "preview": "", "size": len(join_entries(entries)),
                        "limit": limit, "same": True, "target": target}
            after.append(content)
            preview = f"+ {content}"
        elif action == "replace":
            if not content:
                raise MemoryProblem("content is required.")
            preview = f"- {entries[index]}\n+ {content}"
            after[index] = content
        elif action == "remove":
            preview = f"- {entries[index]}"
            del after[index]
        else:
            raise MemoryProblem("action must be add, replace or remove.")
        size = len(join_entries(after))
        if size > limit:
            raise MemoryProblem(
                f"Memory full: this would be {size}/{limit} characters. "
                "Replace or remove entries first (merge what belongs together).")
        return {"entries": after, "preview": preview, "size": size, "limit": limit,
                "same": False, "target": target}

    # -- the starting set ---------------------------------------------------------

    def _given(self) -> list:
        try:
            read = json.loads((self.folder / STARTER).read_text(encoding="utf-8"))
            return [str(x) for x in read] if isinstance(read, list) else []
        except (OSError, ValueError):
            return []

    def start(self, source=None, again: bool = False) -> list:
        """Give the notebooks their starting entries (the starting set in
        use, see `starter_dir`) — each **once**: what was given is
        remembered, so an entry rewritten or removed since does not come
        back. Returns what was added, ``[(target, entry)]``. An entry that
        does not fit is not forced in.

        *again*: forget what was given and give the set anew — the entries
        that are missing are added, nothing is removed (to try a starting
        set while writing it)."""
        source = starter_dir() if source is None else Path(source)
        given = [] if again else self._given()
        seen = set(given)
        added = []
        for target, filename in FILES.items():
            try:
                fresh = parse_entries((source / filename).read_text(encoding="utf-8"))
            except OSError:
                continue
            entries = self.read(target)
            changed = False
            for entry in fresh:
                key = f"{target}:{norm(entry)}"
                if key in seen:
                    continue
                seen.add(key)
                given.append(key)
                if any(norm(old) == norm(entry) for old in entries):
                    continue
                if len(join_entries(entries + [entry])) > self.limits[target]:
                    continue
                entries.append(entry)
                added.append((target, entry))
                changed = True
            if changed:
                self.write(target, entries)
        if again or len(given) != len(self._given()):
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / STARTER).write_text(json.dumps(given, indent=1) + "\n",
                                                   encoding="utf-8")
            except OSError:
                pass
        return added

    # -- written by the artist ----------------------------------------------------------

    def text(self, target: str) -> str:
        """A notebook as the artist edits it: one note per paragraph."""
        return "\n\n".join(re.sub(r"\n\s*\n+", "\n", entry) for entry in self.read(target))

    def set_text(self, target: str, text: str) -> list:
        """Replace a notebook by what the artist wrote (paragraphs apart by
        an empty line). Raises :class:`MemoryProblem` when it is too long."""
        target = self._target(target)
        entries = [part.strip().replace(SEP, "\n")
                   for part in re.split(r"\r?\n\s*\r?\n", str(text or "")) if part.strip()]
        kept = []
        for entry in entries:                       # the same note twice is kept once
            if not any(norm(entry) == norm(old) for old in kept):
                kept.append(entry)
        size, limit = len(join_entries(kept)), self.limits[target]
        if size > limit:
            raise MemoryProblem(f"{ASK[target]}: {size} characters, the notebook holds "
                                f"{limit}. Shorten or merge notes.")
        if kept != self.read(target):
            self.write(target, kept)
        return kept

    def size(self, text: str) -> int:
        """How many characters *text* (as the artist writes it) would take."""
        parts = [p.strip() for p in re.split(r"\r?\n\s*\r?\n", str(text or "")) if p.strip()]
        return len(join_entries(parts))

    # -- two machines ---------------------------------------------------------------

    def incoming(self, other_folder) -> list:
        """What the notebooks of another machine (a copy of its ``memories``
        folder) hold that this one's do not: ``[(target, entry)]``, the
        personal notebooks only."""
        other = Path(other_folder)
        out = []
        for target, filename in FILES.items():
            try:
                theirs = parse_entries((other / filename).read_text(encoding="utf-8"))
            except OSError:
                continue
            mine = {norm(entry) for entry in self.read(target)}
            for entry in theirs:
                if norm(entry) not in mine:
                    mine.add(norm(entry))
                    out.append((target, entry))
        return out

    def take(self, entries) -> dict:
        """Add the *entries* the artist keeps (``[(target, entry)]``).
        Nothing here is replaced; an entry that does not fit is left out and
        named. Returns ``{"added": [...], "left": [(target, entry, why)]}``."""
        added, left = [], []
        for target in FILES:
            current = self.read(target)
            changed = False
            for kind, entry in entries:
                if kind != target or any(norm(entry) == norm(old) for old in current):
                    continue
                if len(join_entries(current + [entry])) > self.limits[target]:
                    left.append((target, entry, "the notebook is full"))
                    continue
                current.append(entry)
                added.append((target, entry))
                changed = True
            if changed:
                self.write(target, current)
        return {"added": added, "left": left}

    def block(self) -> str:
        """Both notebooks as the model reads them at the start of a session."""
        parts = []
        for target in ("memory", "user") + ((PROJECT,) if self.has_project() else ()):
            entries = self.read(target)
            size, limit = len(join_entries(entries)), self.limits[target]
            body = join_entries(entries).rstrip("\n") or "(empty)"
            parts.append(f"{TITLES[target]} [{size}/{limit} characters]\n{body}")
        return "\n\n".join(parts)
