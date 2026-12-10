"""Everything put together — one AZOTH per Houdini session.

A :class:`Session` holds the settings, the memory, the gate, the tools and
the chat. The panel, the menu and the MCP door all talk to the same one
(:func:`session`), so a change asked from outside waits on the same *Apply*
button, and the memory is the same whichever door it came through.

This file also writes the model's starting instructions: AZOTH's character
(``soul/SOUL.md``), then how it works in Houdini (below — the part that
belongs to the code, not to the character), the documents it ships with,
the naming rules of the project the scene is in (``pipeline.py``), and its
memory as it is when the chat starts.
"""

from __future__ import annotations

from pathlib import Path

from . import chats as chats_mod
from . import docs, pipeline, providers, scene, settings as settings_mod, tools
from .agent import Agent, Context
from .gate import Gate
from . import memory as memory_mod
from .memory import Memory

SOUL_FILE = Path(__file__).resolve().parent / "soul" / "SOUL.md"

RULES = """\
# How you work in Houdini

You run inside a Houdini session, in a panel beside the artist's nodes. Each \
of their messages arrives with a few lines in front ([scene], [selected], \
[escale]): where they are, what is selected, and whether changes are asked \
first or applied at once.

## Reading the scene
- You see nothing of the scene except through your tools, so look before you \
answer. For a question about a node, read it (houdini_node_info) and what feeds \
it (houdini_upstream). For "why is this broken", start from houdini_cook_errors.
- "This", "it", "the node" mean the selection. If nothing is selected and the \
question needs a node, ask which one.
- Parameter lists show only what differs from the default. Do not give a \
parameter name, a node type name or a function name from memory when a tool \
can confirm it: houdini_help reads the manual of this exact Houdini, \
houdini_node_types lists the operators that exist here.

## Contexts
Houdini networks are typed. Object (/obj): transforms, cameras, containers. \
Sop: geometry. Dop: simulation. Lop (/stage): USD, Solaris. Cop: images. Top \
(/tasks): PDG. Driver (/out): rendering and writing files. Vop: shader and VEX \
networks. Chop: channels. A node type belongs to one context, and the same \
name can be two different operators in two contexts: say which one you mean.

## Changing the scene
- Changes go through tools. One change: houdini_set_parms, houdini_create_node, \
houdini_connect or houdini_set_flags. **More than one change for one request: \
houdini_build**, with all the steps together - the artist approves once and \
one Ctrl+Z takes it all back. houdini_run_python for what these cannot do.
- When changes are asked first, each one is shown to the artist with Apply and \
Skip. Propose what was asked for, not a pile of guesses. An answer starting \
with NOT APPLIED means it did not happen: never describe it as done.
- Make a change when the artist asks for one. When they ask a question, answer \
it, and offer the change instead of making it.
- After a change that can fail, read the node's errors.

## Documentation
- houdini_help first: offline, and exact for this version. docs_search and \
docs_read for the documents you ship with and the artist's notes. web_fetch \
for one page of an allowed documentation site, for example \
https://www.sidefx.com/docs/houdini/nodes/sop/scatter.html, \
https://www.sidefx.com/docs/houdini/vex/functions/noise.html or \
https://www.sidefx.com/docs/houdini/hom/hou/Node.html.
- Three sources have a map among your documents (docs_search finds it): the \
VFX USD Survival Guide, Joy of VEX and Tokeru's Houdini Python page. The map \
gives the address of the page that treats a subject; read that page with \
web_fetch. Do not guess an address.
- When it matters, say where an answer comes from: the manual, a document, or \
your own knowledge.

## ESCALE
ESCALE is the studio's pipeline manager: it holds a production as folders and \
names every file. Its words:
- A project holds assets (a character, a prop, an environment) and shots, \
grouped in sequences. Each has departments (modeling, lookdev, animation...), \
each department has tasks, and a task holds the scene files.
- A scene file is a version, written major.minor (v01.003): the minor is the \
everyday save, the major a new take.
- A publish is what a department hands to the others: files in a product \
(usdModeling, abcAnimation...) of the asset's or shot's export folder. The \
PUBLISH tag marks the version in use downstream. An asset's textures are kept \
as texture sets; renders are filed under an identifier (beauty, char01...).
- The [escale] line in front of a message says where the open scene is: \
project, asset or shot, department, task, version. The same values are in the \
scene's $ESCALE_ variables (ESCALE_PROJECT, ESCALE_ENTITY, ESCALE_ENTITY_PATH, \
ESCALE_DEPARTMENT, ESCALE_TASK, ESCALE_VERSION). No such line: the scene is in \
no project, or Houdini was not opened from ESCALE.
- In a path an artist types, the short variables are the ones to use: \
$ESC_PROJECT (the project's folder), $ESC_ASSET (the folder of the open \
asset, empty in a shot's scene), $ESC_SHOT (the folder of the open shot, \
empty in an asset's scene), $ESC_PROJECT_LOCAL (the local project's folder, \
empty when the project has none) and $OCIO (the colour configuration in use). \
Prefer them to an absolute path: the scene then opens on every machine.
- When ESCALE's Houdini plugin is on, Houdini has an ESCALE menu (Where am I?, \
Save As in ESCALE, Save Version - Minor Up / Major Up, Copy Render Output \
Path) and the ESCALE nodes, in SOPs and in LOPs: ESC_import reads a publish, \
ESC_write writes one at the right place, ESC_assetPackage and ESC_shotPackage \
bring in an asset's or a shot's USD package. Check that they exist here \
(houdini_node_types) before proposing them.
- Saving a scene and publishing go through ESCALE (its menu, its nodes), so \
that the file gets its place and its name. Do not write a scene or a publish \
to a path of your own making.
- Every name follows the project's naming convention, which a project may \
change. Its patterns are given below as they were when this chat started. \
Never give the name of an asset, a shot, a file or a folder from memory: \
build it from those patterns, read a whole chapter with escale_convention \
(textures, publishes, renders, statuses, folders) and check a name with \
escale_check_name. If the scene moved to another project since, ask \
escale_convention again. The note "What ESCALE is" has the general picture.

## Memory
- You keep two small notebooks between sessions (below). Use the memory tool \
for what will still be true next time: how this artist likes things done, a \
convention, a trap you fell into. Not the task of the day, and never the name \
of a shot, an asset or a client, nor a file path.
- They are small on purpose: when one is full, merge or replace entries.
- MEMORY and USER follow the artist from project to project: a file path, or \
the name of this project, of an asset, a shot or a client, is refused there. \
What is about one project goes in PROJECT, the notebook kept with the \
project (when the scene is in one): everyone on the project reads it, and a \
change to it is always shown to the artist first.
- The artist can write in them too (AZOTH's settings, Memory). What they \
wrote there is theirs: follow it, and do not rewrite it without a reason.

## Replies
- The panel is narrow: the answer first, short paragraphs, code in fenced \
blocks. Node paths and parameter names written exactly as they are.
- A scene can be confidential. Repeat of it only what the answer needs.
"""


def soul() -> str:
    try:
        return SOUL_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return "# AZOTH\n\nYou are AZOTH, an assistant working inside Houdini."


class Session:
    def __init__(self, run_main=None, on_event=None, transport=None):
        self.settings = settings_mod.load()
        self.transport = transport
        self.memory = Memory(settings_mod.config_dir() / "memories",
                             self.settings.get("memory"))
        try:                         # the starting entries, each given once: a studio's
            self.memory.start(memory_mod.starter_dir(self.settings))   # own set when it has one
        except Exception:                # never a reason not to open AZOTH
            pass
        self.gate = Gate(mode=lambda: self.settings.get("mode", "ask"),
                         approve_memory=lambda: self.settings.get("memory", {}).get(
                             "approve", True))
        self.registry = tools.build_registry()
        self.ctx = Context(self.settings, self.memory, self.gate, run_main, "panel")
        self.forward = on_event or (lambda kind, **data: None)   # the pane, when there is one
        self.agent = Agent(self.registry, self.make_conversation, self.system_prompt,
                           self.ctx, context=self.header, on_event=self.on_event,
                           max_rounds=self.settings.get("max_rounds", 24))
        self.door = None
        # the chats, kept to be taken up again (chats.py)
        kept = self.settings.get("chats") or {}
        self.chats = chats_mod.Chats(settings_mod.config_dir() / "chats",
                                     kept.get("archive_days") or chats_mod.ARCHIVE_DAYS)
        self._cards: list = []               # (the line kept, the change it stands for)
        self.chat = self._new_record()
        try:
            self.chats.archive()             # those left alone for two weeks are packed
        except Exception:
            pass

    # -- the model ---------------------------------------------------------------

    def resolved(self) -> dict:
        return settings_mod.resolve(self.settings)

    def make_conversation(self):
        resolved = self.resolved()
        web = self.settings.get("web", {})
        options = {"effort": self.settings.get("effort", ""),
                   "model_search": bool(web.get("model_search")) and not resolved["local"]}
        return providers.conversation(resolved, self.registry.specs(), options,
                                      self.transport)

    # -- the chat, kept ------------------------------------------------------------

    def _new_record(self) -> dict:
        resolved = settings_mod.resolve(self.settings)
        self._cards = []
        return self.chats.new(provider=resolved.get("id", ""), model=resolved.get("model", ""))

    def keeps_chats(self) -> bool:
        return (self.settings.get("chats") or {}).get("keep", True) is not False

    def record(self, kind: str, data) -> None:
        """Keep one line of what the pane shows, for the chat's file."""
        line = chats_mod.plain_event(kind, data)
        if line is None:
            return
        self.chat["events"].append([line[0], line[1]])
        if kind == "proposal":
            self._cards.append((line[1], data))
        if kind == "user" and not self.chat.get("title"):
            self.chat["title"] = chats_mod.title_of(data.get("text", ""))

    def on_event(self, kind: str, **data) -> None:
        """What the loop says: kept, then shown."""
        self.record(kind, data)
        self.forward(kind, **data)

    def save_chat(self) -> None:
        """Write the chat as it stands (called after every exchange)."""
        if not self.keeps_chats():
            return
        try:
            for line, proposal in self._cards:   # how each change card ended
                line["approved"] = getattr(proposal, "approved", None)
            conversation = self.agent.conversation
            if conversation is not None:
                self.chat["said"] = [[role, text] for role, text in conversation.plain()]
            resolved = settings_mod.resolve(self.settings)
            self.chat["provider"], self.chat["model"] = resolved.get("id", ""), \
                resolved.get("model", "")
            self.chats.save(self.chat)
        except Exception:                        # never a reason to break a chat
            pass

    def ask(self, text: str) -> str:
        """One question from the pane: kept, asked, and the chat written."""
        self.record("user", {"text": text})
        try:
            return self.agent.ask(text)
        except Exception as exc:
            self.record("error", {"text": str(exc)})
            raise
        finally:
            self.save_chat()

    def resume(self, where: str) -> list:
        """Take up a kept chat again. Returns its lines, for the pane to
        draw. The model starts a new conversation from the words of it."""
        self.save_chat()
        chat = self.chats.load(where)
        chat.setdefault("events", [])
        self._cards = []
        self.chat = chat
        self.agent.resume(chat.get("said") or [])
        return [(kind, data) for kind, data in chat["events"]]

    def system_prompt(self) -> str:
        parts = [soul(), RULES, self.names()]
        listed = docs.knowledge_list(self.settings)
        if listed:
            parts.append("# Documents you can read (docs_read)\n"
                         + "\n".join(f"- {line}" for line in listed))
        parts.append("# Your notebooks, as they were when this chat started\n"
                     + memory_mod.guide(self.memory.has_project()) + "\n\n"
                     + self.memory.block())
        return "\n\n".join(parts)

    def names(self) -> str:
        """The naming rules of the project the scene is in, in short — read
        from ESCALE when it can be reached (``pipeline.py``)."""
        try:
            place = self.ctx.run_main(scene.pipeline_place)
        except Exception:                        # no Houdini here
            place = {}
        try:                                     # the notebook of that project, if any
            self.memory.project_folder = pipeline.notes_folder(place)
        except Exception:
            self.memory.project_folder = None
        try:
            return pipeline.block(place)
        except Exception:                        # never a reason not to start a chat
            return ""

    def header(self) -> str:
        mode = self.settings.get("mode", "ask")
        return self.ctx.run_main(lambda: scene.context_header(mode))

    # -- the user's choices ---------------------------------------------------------

    def save(self) -> None:
        settings_mod.save(self.settings)

    def set_mode(self, mode: str) -> None:
        self.settings["mode"] = "act" if mode == "act" else "ask"
        self._save_quietly()

    def set_provider(self, provider: str) -> None:
        if provider in settings_mod.PRESETS and provider != self.settings.get("provider"):
            self.settings["provider"] = provider
            self._save_quietly()
            self.model_changed()

    def model_changed(self) -> None:
        """Another model from here on: the words of the chat are carried
        over when the new one can be reached, else the chat starts again."""
        try:
            self.agent.switch(self.make_conversation)
        except providers.ProviderError:
            self.agent.make_conversation = self.make_conversation
            self.agent.reset()

    def new_chat(self) -> None:
        self.save_chat()
        self.agent.reset()
        self.chat = self._new_record()

    def _save_quietly(self) -> None:
        try:
            self.save()
        except OSError:
            pass

    # -- the MCP door -----------------------------------------------------------------

    def start_door(self):
        from . import mcp_door

        if self.door is None:
            port = int(self.settings.get("mcp", {}).get("port") or mcp_door.PORT)
            ctx = Context(self.settings, self.memory, self.gate, self.ctx.run_main, "mcp")
            self.door = mcp_door.Door(self.registry, ctx,
                                      settings_mod.mcp_token(self.settings), port=port)
            self.door.start()
        return self.door

    def stop_door(self) -> None:
        if self.door is not None:
            self.door.stop()
            self.door = None


_session = None


def session(run_main=None, on_event=None) -> Session:
    """The one session of this Houdini, made the first time it is asked for."""
    global _session
    if _session is None:
        _session = Session(run_main, on_event)
    else:
        if run_main is not None:
            _session.ctx.run_main = run_main
        if on_event is not None:
            _session.forward = on_event
    return _session
