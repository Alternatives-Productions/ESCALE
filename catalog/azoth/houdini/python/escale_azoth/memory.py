"""AZOTH's memory — two small notebooks kept between sessions.

- ``MEMORY.md`` — what AZOTH learned: how a setup is built here, a
  convention, a trap of a tool.
- ``USER.md``   — who it works with: preferences, habits.

The format is Hermes's own, so the notebooks can travel to and from an
AZOTH that runs elsewhere: plain text, one entry after the other, separated
by a line holding only ``§``. Each notebook has a size limit (2200 and 1375
characters): when it is full, AZOTH must merge or drop entries before it
can add one — a memory that stays small stays useful.

No Houdini and no Qt here.
"""

from __future__ import annotations

import re
from pathlib import Path

SEP = "\n§\n"
FILES = {"memory": "MEMORY.md", "user": "USER.md"}
TITLES = {"memory": "MEMORY (your own notes)", "user": "USER (who you work with)"}
LIMITS = {"memory": 2200, "user": 1375}
_SPLIT = re.compile(r"\r?\n§\r?\n")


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

    def __init__(self, folder, limits: dict | None = None):
        self.folder = Path(folder)
        self.limits = dict(LIMITS)
        for key, value in (limits or {}).items():        # "memory_limit" or "memory"
            name = str(key).replace("_limit", "")
            if name in LIMITS and value:
                self.limits[name] = int(value)

    def path(self, target: str) -> Path:
        return self.folder / FILES[self._target(target)]

    @staticmethod
    def _target(target: str) -> str:
        return "user" if str(target or "").lower() == "user" else "memory"

    def read(self, target: str) -> list:
        try:
            return parse_entries(self.path(target).read_text(encoding="utf-8"))
        except OSError:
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

    def block(self) -> str:
        """Both notebooks as the model reads them at the start of a session."""
        parts = []
        for target in ("memory", "user"):
            entries = self.read(target)
            size, limit = len(join_entries(entries)), self.limits[target]
            body = join_entries(entries).rstrip("\n") or "(empty)"
            parts.append(f"{TITLES[target]} [{size}/{limit} characters]\n{body}")
        return "\n\n".join(parts)
