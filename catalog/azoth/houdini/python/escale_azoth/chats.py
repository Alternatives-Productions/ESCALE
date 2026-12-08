"""The chats, kept — to take one up again later.

Every chat is one small file on the artist's own machine, beside AZOTH's
settings and never in a scene or a project::

    chats/
      2026-12/
        2026-12-08_143205_why-is-the-scatter-red.json
        2026-12-09_091500_build-a-turntable.json
      archive/
        2026-11.zip          chats left alone for two weeks, packed by month

The names start with the day and the hour the chat began, so a folder read
in order is the chats in order. A chat nobody touched for `ARCHIVE_DAYS`
days is moved into the zip of its month (it takes a fraction of the room)
and can still be taken up again from there.

**What a file holds**: what the pane showed (the questions, the answers,
the lines saying what AZOTH read or changed) and the *words* of the
exchange. Not what the tools had answered: a chat taken up again starts a
new conversation with the model from those words — the scene has moved on
since, and AZOTH looks again.

A chat can name nodes, files and whatever the artist typed: the files are
written for their owner only. Keeping chats can be switched off in AZOTH's
settings. No Houdini and no Qt here.
"""

from __future__ import annotations

import json
import os
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

ARCHIVE_DAYS = 14
ARCHIVE_DIR = "archive"
TITLE_MAX = 60
ANSWER_MAX = 600                # characters of a tool's answer kept for the pane
STAMP = "%Y-%m-%d_%H%M%S"
_MONTH = re.compile(r"^\d{4}-\d{2}$")
# what of the pane's lines is written (a change card is kept as one line)
KEPT = ("user", "text", "note", "error", "tool_start", "tool_end", "change")


def slug(text: str, limit: int = 40) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return words[:limit].strip("-") or "chat"


def title_of(text: str) -> str:
    line = " ".join(str(text or "").split())
    return line[:TITLE_MAX].rstrip() + ("…" if len(line) > TITLE_MAX else "")


def plain_event(kind: str, data) -> tuple | None:
    """One line of the pane as something that can be written to a file, or
    ``None`` for what is not kept (the pieces of an answer being written)."""
    if kind == "proposal":                       # a change card: what it was, how it ended
        approved = getattr(data, "approved", None)
        return "change", {"title": str(getattr(data, "title", "")),
                          "lines": [str(x) for x in (getattr(data, "lines", None) or [])][:40],
                          "approved": approved}
    if kind not in KEPT or not isinstance(data, dict):
        return None
    out = {}
    for key, value in data.items():
        if key == "answer":
            value = str(value)[:ANSWER_MAX]
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            value = str(value)
        out[key] = value
    return kind, out


class Chats:
    """The chats of one artist, in one folder."""

    def __init__(self, folder, archive_days: int = ARCHIVE_DAYS):
        self.folder = Path(folder)
        self.archive_days = max(1, int(archive_days or ARCHIVE_DAYS))

    # -- writing ----------------------------------------------------------------

    def new(self, now: datetime | None = None, provider: str = "", model: str = "") -> dict:
        now = now or datetime.now()
        return {"id": now.strftime(STAMP), "title": "", "created": now.isoformat(),
                "updated": now.isoformat(), "provider": provider, "model": model,
                "events": [], "said": [], "file": ""}

    def _place(self, chat: dict) -> Path:
        if chat.get("file"):
            return self.folder / chat["file"]
        month = str(chat["id"])[:7]
        name = f"{chat['id']}_{slug(chat.get('title', ''))}.json"
        chat["file"] = f"{month}/{name}"
        return self.folder / chat["file"]

    def save(self, chat: dict, now: datetime | None = None) -> Path | None:
        """Write *chat* (nothing for a chat in which nothing was said)."""
        if not chat.get("events"):
            return None
        chat["updated"] = (now or datetime.now()).isoformat()
        path = self._place(chat)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps(chat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)                 # a chat names nodes and files: its owner's only
        except OSError:
            pass
        os.replace(tmp, path)
        return path

    # -- reading ----------------------------------------------------------------

    @staticmethod
    def _row(chat: dict, where: str, archived: bool) -> dict:
        return {"id": str(chat.get("id", "")), "title": str(chat.get("title") or "chat"),
                "updated": str(chat.get("updated") or chat.get("created") or ""),
                "created": str(chat.get("created") or ""),
                "model": str(chat.get("model") or ""), "where": where, "archived": archived,
                "lines": len(chat.get("events") or [])}

    def rows(self, archived: bool = True, limit: int = 300) -> list:
        """Every chat, the most recently used first: ``{"id", "title",
        "updated", "model", "where", "archived"}`` (*where* is what `load`
        takes)."""
        out = []
        if self.folder.is_dir():
            for month in sorted(self.folder.iterdir(), reverse=True):
                if not month.is_dir() or not _MONTH.match(month.name):
                    continue
                for path in sorted(month.glob("*.json"), reverse=True):
                    try:
                        chat = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if isinstance(chat, dict):
                        out.append(self._row(chat, f"{month.name}/{path.name}", False))
            packed = self.folder / ARCHIVE_DIR
            if archived and packed.is_dir():
                for pack in sorted(packed.glob("*.zip"), reverse=True):
                    try:
                        with zipfile.ZipFile(pack) as zipped:
                            for name in sorted(zipped.namelist(), reverse=True):
                                try:
                                    chat = json.loads(zipped.read(name).decode("utf-8"))
                                except (ValueError, KeyError):
                                    continue
                                if isinstance(chat, dict):
                                    out.append(self._row(
                                        chat, f"{ARCHIVE_DIR}/{pack.name}::{name}", True))
                    except (OSError, zipfile.BadZipFile):
                        continue
        live = {row["id"] for row in out if not row["archived"]}
        out = [row for row in out if not (row["archived"] and row["id"] in live)]
        out.sort(key=lambda row: row["updated"], reverse=True)
        return out[:limit]

    def load(self, where: str) -> dict:
        """One chat, from its file or from the zip it was packed in."""
        where = str(where or "")
        if "::" in where:
            pack, name = where.split("::", 1)
            target = (self.folder / pack).resolve()
            if self.folder.resolve() not in target.parents:
                raise ValueError("Not a chat of this folder.")
            with zipfile.ZipFile(target) as zipped:
                chat = json.loads(zipped.read(name).decode("utf-8"))
            chat["file"] = ""                    # taken up again: it gets a file of its own
            chat["from_archive"] = where
            return chat
        target = (self.folder / where).resolve()
        if self.folder.resolve() not in target.parents:
            raise ValueError("Not a chat of this folder.")
        chat = json.loads(target.read_text(encoding="utf-8"))
        chat["file"] = where
        return chat

    # -- room -------------------------------------------------------------------

    def archive(self, now: datetime | None = None) -> int:
        """Pack the chats nobody touched for `archive_days` days into the
        zip of their month, and remove their files. Returns how many."""
        now = now or datetime.now()
        limit = now - timedelta(days=self.archive_days)
        packed = 0
        if not self.folder.is_dir():
            return 0
        for month in sorted(self.folder.iterdir()):
            if not month.is_dir() or not _MONTH.match(month.name):
                continue
            for path in sorted(month.glob("*.json")):
                try:
                    chat = json.loads(path.read_text(encoding="utf-8"))
                    updated = datetime.fromisoformat(str(chat.get("updated") or ""))
                except (OSError, ValueError):
                    try:                         # unreadable: judged by the file's own date
                        updated = datetime.fromtimestamp(path.stat().st_mtime)
                    except OSError:
                        continue
                if updated > limit:
                    continue
                pack = self.folder / ARCHIVE_DIR / f"{month.name}.zip"
                try:
                    pack.parent.mkdir(parents=True, exist_ok=True)
                    with zipfile.ZipFile(pack, "a", zipfile.ZIP_DEFLATED) as zipped:
                        if path.name not in zipped.namelist():
                            zipped.write(path, path.name)
                    try:
                        os.chmod(pack, 0o600)
                    except OSError:
                        pass
                    path.unlink()
                    packed += 1
                except (OSError, zipfile.BadZipFile):
                    continue
            try:
                month.rmdir()                    # a month with nothing left in it
            except OSError:
                pass
        return packed
