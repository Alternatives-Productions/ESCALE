"""The list of tools — what each one is for, in the words the model reads.

A tool's description is the only thing the model knows about it, so each
says what it returns and when to reach for it. The functions themselves are
in ``scene.py`` (reading), ``actions.py`` (changing), ``docs.py``, ``web.py``
``pipeline.py`` (the project's rules, read from ESCALE) and, for the memory
tool, just below.

``main=True`` — the tool touches Houdini and must run on Houdini's own
thread. ``changes=True`` — it goes through the gate. ``mcp=False`` — it is
AZOTH's own business and is not offered to an outside application.
"""

from __future__ import annotations

from . import actions, docs, pipeline, scene, web
from .agent import Registry, Tool
from .gate import Proposal
from .memory import MemoryProblem

_PATH = {"type": "string", "description": "Full node path, e.g. /obj/geo1/scatter1"}


def memory_tool(args: dict, ctx) -> str:
    """Add, replace or remove an entry of AZOTH's notebooks: the artist's
    two, or the notebook of the project the open scene belongs to."""
    if ctx.memory is None:
        return "There is no memory here."
    from . import memory as memory_mod

    action = str(args.get("action") or "")
    target = str(args.get("target") or "")
    content = str(args.get("content") or "")
    old_text = str(args.get("old_text") or "")
    try:                                         # where the scene is, asked to Houdini
        place = ctx.run_main(lambda: pipeline._place(ctx))
    except Exception:
        place = {}
    ctx.memory.project_folder = pipeline.notes_folder(place)
    shared = ctx.memory._target(target) == memory_mod.PROJECT
    if action in ("add", "replace") and content.strip():
        # a personal notebook follows the artist: no path, no name of this project
        why = memory_mod.forbidden(content) if shared \
            else memory_mod.forbidden(content, *pipeline.project_names(place))
        if why:
            raise ValueError("NOT SAVED. " + why)

    def plan():
        try:
            return ctx.memory.plan(action, target, content, old_text)
        except MemoryProblem as exc:
            raise ValueError(str(exc)) from exc

    first = plan()
    if first["same"]:
        return "Already in memory."
    if shared:
        title, kind = "AZOTH wants to change this project's notes (read by the whole team)", \
            "project_memory"
    else:
        what = "what it knows about you" if first["target"] == "user" else "its memory"
        title, kind = f"AZOTH wants to change {what}", "memory"
    proposal = Proposal(title, first["preview"].splitlines(), kind=kind, source=ctx.source)
    if ctx.gate is not None:
        approved, reason = ctx.gate.request(proposal)
        if not approved:
            return f"NOT SAVED. {reason}".strip()
    # worked out again at the moment of writing: a notebook kept with the
    # project may have been changed by someone else while this one waited
    final = plan()
    if final["same"]:
        return "Already in memory."
    ctx.memory.write(final["target"], final["entries"])
    where = " (the project's notebook)" if shared else ""
    return f"Saved{where} ({final['size']}/{final['limit']} characters)."


def _wrap(fn):
    """A reading function that takes only the arguments."""
    return lambda args, ctx: fn(args)


def build_registry() -> Registry:
    read = [
        Tool("houdini_scene_info",
             "The open scene: file, unsaved changes, Houdini version, fps, frame range, and "
             "where the ESCALE pipeline says the scene belongs (asset or shot, department, "
             "task) when it is in a project.",
             _wrap(scene.scene_info), main=True),
        Tool("houdini_selection",
             "The nodes the artist has selected, the network their editor shows and its "
             "display node. Use it when the question is about 'this' and the lines in front "
             "of the message are not enough.",
             _wrap(scene.selection), main=True),
        Tool("houdini_network",
             "The nodes inside a network and how they are wired (each node: type, flags, "
             "errors, where its inputs come from), with the sticky notes and network boxes. "
             "The first thing to read to understand a setup.",
             _wrap(scene.network),
             {"path": {"type": "string", "description": "The network, e.g. /obj/geo1. "
                                                        "Default /obj."},
              "depth": {"type": "integer",
                        "description": "How many levels of sub-networks to open (1-4). "
                                       "Default 1."}},
             main=True),
        Tool("houdini_node_info",
             "One node in full: type, flags, errors and warnings, inputs and outputs, and its "
             "parameters - by default only those that differ from their default, with their "
             "expressions. A wrangle's code is in its 'snippet' parameter.",
             _wrap(scene.node_info),
             {"path": _PATH,
              "all_parms": {"type": "boolean",
                            "description": "List every parameter, defaults included (to "
                                           "find the exact name of one)."},
              "parm_names": {"type": "array", "items": {"type": "string"},
                             "description": "Only these parameters."}},
             required=("path",), main=True),
        Tool("houdini_upstream",
             "What is above a node: its inputs, their inputs, and so on, nearest first - "
             "each with its type, its changed parameters and its errors. Use it to explain "
             "how a result is built, or to find where something goes wrong.",
             _wrap(scene.upstream),
             {"path": _PATH,
              "depth": {"type": "integer", "description": "How far up to walk. Default 6."},
              "max_nodes": {"type": "integer", "description": "Default 60."}},
             required=("path",), main=True),
        Tool("houdini_cook_errors",
             "Every node with an error or a warning under a network, with the messages.",
             _wrap(scene.cook_errors),
             {"path": {"type": "string", "description": "Where to look. Default / "
                                                        "(the whole scene)."},
              "warnings": {"type": "boolean", "description": "Include warnings. Default true."}},
             main=True),
        Tool("houdini_geometry",
             "What a node outputs. For a SOP: point, primitive and vertex counts, attributes "
             "with their types, groups, bounds. For a LOP (Solaris): the prims of its USD "
             "stage, the prims this node edited, the layers. Cooks the node if needed - on a "
             "heavy node this can take a while.",
             _wrap(scene.geometry),
             {"path": _PATH,
              "under": {"type": "string",
                        "description": "LOP only: list the prims under this USD path."}},
             required=("path",), main=True),
        Tool("houdini_node_types",
             "The operators that exist in this Houdini, per context (Sop, Lop, Dop, Object, "
             "Cop, Top, Driver, Vop...), searched by name or label. Use it to get the exact "
             "type name before creating a node. Without a context, lists the contexts.",
             _wrap(scene.node_types),
             {"context": {"type": "string", "description": "Sop, Lop, Dop, Object..."},
              "search": {"type": "string", "description": "Words of the name or label."},
              "limit": {"type": "integer", "description": "Default 40."}},
             main=True),
        Tool("houdini_help",
             "Houdini's own manual, read from this machine: the page of a node type, a VEX "
             "function, an expression function or a Python (hou) class - the exact manual of "
             "the running version. Give a node path (/obj/geo1/scatter1), or a context and "
             "an operator name, or 'hou.Node', or a function name, or a few words to search.",
             docs.houdini_help,
             {"topic": {"type": "string",
                        "description": "A node path, an operator name, hou.Class, a VEX "
                                       "function, or words to search."},
              "context": {"type": "string",
                          "description": "With an operator name: Sop, Lop, Dop..."},
              "offset": {"type": "integer", "description": "To read the rest of a long page."}},
             required=("topic",), main=True),
        Tool("docs_search",
             "Search the documents AZOTH ships with and the artist's own folders of notes "
             "(studio conventions, pipeline rules, techniques).",
             docs.docs_search,
             {"query": {"type": "string"}}, required=("query",)),
        Tool("docs_read",
             "Read one of those documents, by the name docs_search gave.",
             docs.docs_read,
             {"doc": {"type": "string", "description": "e.g. azoth:usd/layers.md"},
              "offset": {"type": "integer"}},
             required=("doc",)),
        Tool("web_fetch",
             "Read one page of a documentation site the artist allows (SideFX's "
             "documentation and a few others), as plain text. https only. Not a search: "
             "give the address of the page.",
             web.web_fetch,
             {"url": {"type": "string"},
              "offset": {"type": "integer", "description": "To read the rest of a long page."}},
             required=("url",), mcp=False),
        Tool("escale_convention",
             "The rules of the project the open scene belongs to, read from ESCALE: how its "
             "assets, shots, scene files, publishes, textures and renders are named, its "
             "task statuses, its folders. Without 'chapter': the patterns with one example "
             "each, and the list of chapters. With 'chapter' (an id such as textures, "
             "publishes, renders, statuses, root, assetfolder): that chapter whole. A project "
             "may have changed the default rules: read them here, never from memory.",
             pipeline.convention_tool,
             {"chapter": {"type": "string",
                          "description": "A chapter's id, number or title. Empty: the "
                                         "short form and the list of chapters."},
              "offset": {"type": "integer", "description": "To read the rest of a long chapter."}},
             main=True),
        Tool("escale_check_name",
             "Check a name against the project's naming convention: says whether it is a "
             "valid scene file, texture, asset, shot or sequence name here and what each "
             "part of it says, or why it is not. Use it before telling an artist a name is "
             "right or wrong.",
             pipeline.check_name_tool,
             {"name": {"type": "string", "description": "The name, with its extension for a file."},
              "kind": {"type": "string", "enum": ["scene", "texture", "asset", "shot", "sequence"],
                       "description": "Check it as that kind only. Empty: try each."}},
             required=("name",), main=True),
        Tool("memory",
             "Your notebooks, kept between sessions. Two follow the artist everywhere: "
             "'memory' (what you learned: a convention, a trap, how a setup is built) and "
             "'user' (who you work with: preferences, habits) - never a file path, never "
             "the name of a project, an asset, a shot or a client there: it is refused. The "
             "third, 'project', is the notebook of the project the open scene is in: kept "
             "with the project, read by everyone who works on it, and the place for what "
             "is about that project (its assets and shots may be named there; a change to "
             "it is always shown to the artist first). add, replace or remove one entry.",
             memory_tool,
             {"action": {"type": "string", "enum": ["add", "replace", "remove"]},
              "target": {"type": "string", "enum": ["memory", "user", "project"]},
              "content": {"type": "string", "description": "The entry (add, replace)."},
              "old_text": {"type": "string",
                           "description": "A few words of the entry to replace or remove."}},
             required=("action", "target"), changes=True, mcp=False),
    ]
    change = [
        Tool("houdini_set_parms",
             "Set parameters of a node. 'values' maps a parameter name to its value (a list "
             "for a vector such as t or scale); 'expressions' maps a name to an expression. "
             "The exact names come from houdini_node_info.",
             actions.set_parms,
             {"path": _PATH,
              "values": {"type": "object", "description": "{parameter name: value}"},
              "expressions": {"type": "object", "description": "{parameter name: expression}"},
              "language": {"type": "string", "enum": ["hscript", "python"],
                           "description": "Of the expressions. Default hscript."}},
             required=("path",), changes=True),
        Tool("houdini_create_node",
             "Create one node in a network, optionally wired after another node, with "
             "parameters set. The type name is exact (houdini_node_types).",
             actions.create_node,
             {"parent": {"type": "string", "description": "The network, e.g. /obj/geo1"},
              "type": {"type": "string", "description": "Operator type name, e.g. scatter"},
              "name": {"type": "string", "description": "Name for the new node (optional)."},
              "input": {"type": "string",
                        "description": "Path of the node to wire into its first input."},
              "values": {"type": "object", "description": "{parameter name: value}"},
              "display": {"type": "boolean",
                          "description": "Put the display flag on the new node."}},
             required=("parent", "type"), changes=True),
        Tool("houdini_connect",
             "Wire one node into an input of another, or unwire an input (empty source).",
             actions.connect,
             {"path": {"type": "string", "description": "The node whose input is wired."},
              "source": {"type": "string",
                         "description": "The node to wire in; empty to unwire."},
              "input": {"type": "integer", "description": "Input number, from 0. Default 0."},
              "output": {"type": "integer", "description": "Output of the source. Default 0."}},
             required=("path",), changes=True),
        Tool("houdini_set_flags",
             "Set a node's display, render, bypass or template flag, or its comment.",
             actions.set_flags,
             {"path": _PATH, "display": {"type": "boolean"}, "render": {"type": "boolean"},
              "bypass": {"type": "boolean"}, "template": {"type": "boolean"},
              "comment": {"type": "string"}},
             required=("path",), changes=True),
        Tool("houdini_build",
             "Several changes as ONE: one card for the artist to approve, one undo step. "
             "Use it whenever a request takes more than one change (create a node, set it, "
             "wire it...). 'steps' run in order; each is {do: create_node | set_parms | "
             "connect | set_flags} with the same fields as the tool of that name. A later "
             "step may use a node an earlier step creates: give the new node a 'name' and "
             "write its path. If a step fails, the whole build is taken back.",
             actions.build,
             {"title": {"type": "string",
                        "description": "A few words saying what is built, shown to the artist."},
              "steps": {"type": "array", "items": {"type": "object"},
                        "description": "[{do: 'create_node', parent, type, name, input, "
                                       "values, display} | {do: 'set_parms', path, values, "
                                       "expressions} | {do: 'connect', path, source, input, "
                                       "output} | {do: 'set_flags', path, display, render, "
                                       "bypass, template, comment}]"}},
             required=("title", "steps"), changes=True),
        Tool("houdini_run_python",
             "Run Python in Houdini (the hou module is there). For what the other tools do "
             "not cover, and for a change of several steps: it is shown to the artist as one "
             "change and undone in one step. Print what you want to read back, or set a "
             "variable named result.",
             actions.run_python,
             {"code": {"type": "string"},
              "title": {"type": "string",
                        "description": "A few words saying what it does, shown to the artist."}},
             required=("code", "title"), changes=True),
    ]
    return Registry(read + change)
