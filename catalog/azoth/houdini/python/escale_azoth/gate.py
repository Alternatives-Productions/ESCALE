"""The gate — every change AZOTH wants to make waits here.

Two positions, chosen in the panel:

- **ask** (ask first): the change is shown — what it is, line by line — and
  nothing happens until *Apply* is pressed. *Skip* refuses it.
- **act**: a change to the scene is applied at once.

A change to AZOTH's memory has its own rule (asked unless the user turned
that off): acting freely in a scene is not a licence to rewrite notes. A
change to a **project's** notebook is always asked: that notebook is read
by everyone who works on the project, and no setting of one artist decides
for the others.

The gate is the same for the chat panel and for an outside application
coming through the MCP door: with nobody in front of Houdini to press
*Apply*, a change asked in **ask** mode is refused, and the answer says so.

No Houdini and no Qt here. The one who asks waits on a worker thread; the
panel answers from the interface's own thread.
"""

from __future__ import annotations

import itertools
import threading

_ids = itertools.count(1)


class Proposal:
    """One change, described before it is made."""

    def __init__(self, title: str, lines=(), code: str = "", kind: str = "scene",
                 source: str = "panel"):
        self.id = next(_ids)
        self.title = title               # "Set 2 parameters on /obj/geo1/scatter1"
        self.lines = list(lines)         # "npts: 1000 -> 5000"
        self.code = code                 # Python about to be run, when any
        self.kind = kind                 # scene | memory | project_memory
        self.source = source             # panel | mcp
        self.approved = None             # None while waiting
        self.reason = ""
        self._done = threading.Event()

    def text(self) -> str:
        parts = [self.title] + [f"  {line}" for line in self.lines]
        if self.code:
            parts += ["", self.code]
        return "\n".join(parts)


class Gate:
    def __init__(self, mode=lambda: "ask", approve_memory=lambda: True,
                 timeout: float = 900.0):
        self._mode = mode
        self._approve_memory = approve_memory
        self.timeout = timeout
        self.present = None              # set by the panel: present(proposal)
        self._waiting: dict = {}
        self._lock = threading.Lock()

    @property
    def mode(self) -> str:
        return "act" if self._mode() == "act" else "ask"

    def needs_asking(self, proposal: Proposal) -> bool:
        if proposal.kind == "project_memory":
            return True                      # shared with the team: always shown first
        if proposal.kind == "memory":
            return bool(self._approve_memory())
        return self.mode != "act"

    def request(self, proposal: Proposal) -> tuple:
        """Ask for *proposal*. Returns ``(approved, reason)``. Blocks the
        calling thread until somebody answers — never call it from the
        interface's own thread."""
        if not self.needs_asking(proposal):
            proposal.approved = True
            return True, ""
        present = self.present
        if present is None:
            return False, ("Nobody can approve it: open the AZOTH panel in Houdini, or "
                           "switch it to Act.")
        with self._lock:
            self._waiting[proposal.id] = proposal
        try:
            present(proposal)
            if not proposal._done.wait(self.timeout):
                return False, "Nobody answered in time."
        finally:
            with self._lock:
                self._waiting.pop(proposal.id, None)
        return bool(proposal.approved), proposal.reason

    def resolve(self, proposal_id: int, approved: bool, reason: str = "") -> bool:
        """The answer from the panel: *Apply* or *Skip*."""
        with self._lock:
            proposal = self._waiting.get(proposal_id)
        if proposal is None:
            return False
        proposal.approved = bool(approved)
        proposal.reason = reason or ("" if approved else "The user skipped this change.")
        proposal._done.set()
        return True

    def cancel_all(self, reason: str = "Stopped by the user.") -> None:
        with self._lock:
            waiting = list(self._waiting.values())
        for proposal in waiting:
            proposal.approved = False
            proposal.reason = reason
            proposal._done.set()

    def waiting(self) -> list:
        with self._lock:
            return list(self._waiting.values())
