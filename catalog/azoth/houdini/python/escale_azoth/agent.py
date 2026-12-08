"""The loop — the model asks for a tool, the tool answers, and again.

A *tool* is one thing AZOTH can do (read a node, look up the help, propose
a change). The model never touches Houdini: it asks for a tool by name with
a few arguments, this loop runs it and hands the answer back, until the
model has what it needs and writes its reply.

No Houdini and no Qt here: the tools themselves are in ``tools.py``, and
the model is reached through a *conversation* (``providers.py``) — the tests
put a pretend one in its place.
"""

from __future__ import annotations

import json
import threading

from .providers import Stopped

RESULT_MAX = 24000           # characters of one tool answer handed to the model
STOPPED = "Stopped by the user."


class Tool:
    """One tool: its name, what it is for (read by the model), the
    arguments it takes (a JSON schema) and the function that does it."""

    def __init__(self, name: str, description: str, fn, properties: dict | None = None,
                 required=(), changes: bool = False, main: bool = False, mcp: bool = True):
        self.name = name
        self.description = description
        self.fn = fn                         # fn(args, ctx) -> text or data
        self.schema = {"type": "object", "properties": dict(properties or {}),
                       "required": list(required)}
        self.changes = changes               # it can change the scene or the memory
        self.main = main                     # must run on Houdini's own thread
        self.mcp = mcp                       # offered to outside applications too


class Context:
    """What a tool gets beside its arguments."""

    def __init__(self, settings: dict | None = None, memory=None, gate=None,
                 run_main=None, source: str = "panel"):
        self.settings = settings if settings is not None else {}
        self.memory = memory
        self.gate = gate
        self.run_main = run_main or (lambda fn: fn())
        self.source = source                 # panel | mcp


def as_text(value) -> str:
    """A tool's answer as the text the model reads."""
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) > RESULT_MAX:
        text = (text[:RESULT_MAX] + f"\n[cut at {RESULT_MAX} of {len(text)} characters - "
                "ask for less: a narrower path, fewer parameters, or an offset]")
    return text


class Registry:
    """The tools, by name."""

    def __init__(self, tools=()):
        self._tools: dict = {}
        for tool in tools:
            self.add(tool)

    def add(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str):
        return self._tools.get(name)

    def tools(self, mcp_only: bool = False) -> list:
        return [t for t in self._tools.values() if t.mcp or not mcp_only]

    def specs(self) -> list:
        """What the model is told about the tools."""
        return [{"name": t.name, "description": t.description, "schema": t.schema}
                for t in self._tools.values()]

    def run(self, name: str, args, ctx: Context) -> tuple:
        """Run one tool. Returns ``(text, is_error)`` — a failure is an
        answer too: the model reads it and tries something else."""
        tool = self._tools.get(name)
        if tool is None:
            return f"Unknown tool {name}. The tools are: {', '.join(sorted(self._tools))}.", True
        if not isinstance(args, dict):
            return "The arguments must be a JSON object.", True
        missing = [key for key in tool.schema["required"] if args.get(key) in (None, "")]
        if missing:
            return f"{name}: missing argument(s): {', '.join(missing)}.", True
        try:
            if tool.main:
                value = ctx.run_main(lambda: tool.fn(args, ctx))
            else:
                value = tool.fn(args, ctx)
        except Exception as exc:                 # said to the model, never thrown at the artist
            return f"{name} failed - {type(exc).__name__}: {exc}", True
        return as_text(value), False


class Agent:
    """One chat: the conversation with the model, and the loop around it.

    ``make_conversation()`` gives a fresh conversation (``providers.py``);
    ``system()`` the instructions the model starts from; ``context()`` a
    few lines about the scene, put in front of each message; ``on_event``
    is told what happens (``text``, ``tool_start``, ``tool_end``, ``note``)
    so the panel can show it as it goes.
    """

    def __init__(self, registry: Registry, make_conversation, system, ctx: Context,
                 context=None, on_event=None, max_rounds: int = 24):
        self.registry = registry
        self.make_conversation = make_conversation
        self.system = system
        self.ctx = ctx
        self.context = context
        self.on_event = on_event or (lambda kind, **data: None)
        self.max_rounds = max(1, int(max_rounds))
        self.cancel = threading.Event()
        self.conversation = None
        self._system_text = None
        self._carry: list = []               # the words of a chat taken up again

    # -- the conversation ----------------------------------------------------

    def resume(self, said) -> None:
        """Take up a chat again from its words: a new conversation with
        the model, which starts knowing what was said (not what the tools
        had read then - the scene has moved on, it looks again)."""
        self.reset()
        self._carry = [(str(role), str(text)) for role, text in (said or []) if text]

    def reset(self) -> None:
        """Start a new chat: the model forgets this one (not its memory)."""
        self.conversation = None
        self._system_text = None
        self._carry = []

    def switch(self, make_conversation) -> None:
        """Change model in the middle of a chat: the words said so far are
        kept, the tool calls behind them are not (each service writes those
        its own way)."""
        said = self.conversation.plain() if self.conversation is not None else []
        self.make_conversation = make_conversation
        self.conversation = None
        if said:
            self.conversation = make_conversation()
            self.conversation.load_plain(said)

    def _ensure(self) -> None:
        if self.conversation is None:
            self.conversation = self.make_conversation()
            if self._carry:
                self.conversation.load_plain(self._carry)
                self._carry = []
        if self._system_text is None:            # fixed for the whole chat
            self._system_text = self.system() if callable(self.system) else str(self.system)

    # -- one question ----------------------------------------------------------

    def ask(self, text: str) -> str:
        """Send one message and run the loop until the model has answered.
        Returns everything the model wrote."""
        self.cancel.clear()
        self._ensure()
        self.conversation.ready()                # a Stop pressed earlier is forgotten
        header = ""
        if self.context is not None:
            try:
                header = self.context() or ""
            except Exception:
                header = ""
        self.conversation.user(f"{header}\n\n{text}" if header else text)
        said = []
        for _ in range(self.max_rounds):
            if self.cancel.is_set():
                self.on_event("note", text=STOPPED)
                break
            try:
                # each piece of the answer is shown as it is written ("delta");
                # the whole text follows once ("text") and replaces the pieces
                reply = self.conversation.send(
                    self._system_text,
                    on_delta=lambda piece: self.on_event("delta", text=piece))
            except Stopped as cut:
                # Stop pressed while the answer was being written: what had
                # arrived is kept, shown, and left in the conversation
                if cut.text.strip():
                    said.append(cut.text)
                    self.on_event("text", text=cut.text)
                self.conversation.interrupted(cut.text)
                self.on_event("note", text=STOPPED)
                break
            if reply.note:
                self.on_event("note", text=reply.note)
            if reply.text:
                said.append(reply.text)
                self.on_event("text", text=reply.text)
            if not reply.calls:
                break
            results = []
            for call in reply.calls:
                if self.cancel.is_set():
                    results.append((call, STOPPED, True))
                    continue
                if reply.stop == "length":
                    results.append((call, "The reply was cut short before this call was "
                                          "complete. Call it again.", True))
                    continue
                if call.bad:
                    results.append((call, call.bad, True))
                    continue
                self.on_event("tool_start", name=call.name, args=call.args)
                answer, failed = self.registry.run(call.name, call.args, self.ctx)
                self.on_event("tool_end", name=call.name, args=call.args, failed=failed,
                              answer=answer)
                results.append((call, answer, failed))
            self.conversation.results(results)
            if self.cancel.is_set():
                self.on_event("note", text=STOPPED)
                break
        else:
            self.on_event("note", text=f"Stopped after {self.max_rounds} rounds of tools. "
                                       "Say 'continue' to go on.")
        return "\n\n".join(said)

    def stop(self) -> None:
        """Stop now: the answer being written is cut at once (the
        connection is closed), a tool under way finishes, nothing more is
        asked."""
        self.cancel.set()
        conversation = self.conversation
        if conversation is not None:
            try:
                conversation.abort()
            except Exception:
                pass
        if self.ctx.gate is not None:
            self.ctx.gate.cancel_all()
