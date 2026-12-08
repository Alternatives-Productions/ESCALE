"""What AZOTH can read in Houdini — nothing here changes the scene.

Every function takes the arguments the model gave (a dict) and returns
plain data. They must run on Houdini's own thread; ``tools.py`` sees to it.

The answers are kept small on purpose — a model reads every character it is
sent: only the parameters that differ from their default are listed, long
texts are cut, big networks are capped, and empty fields are left out.

``hou`` is imported when a function runs, never when this file loads, so
the file can be read (and tested, with a stand-in ``hou``) outside Houdini.
"""

from __future__ import annotations

NODES_MAX = 400              # nodes listed by one answer
PARMS_MAX = 120              # parameters listed for one node
TEXT_MAX = 300               # characters of an ordinary text value
CODE_MAX = 6000              # characters of a code value (a wrangle's snippet)
CODE_PARMS = ("snippet", "python", "code", "script", "vex", "expr", "kernelcode")
_SKIP_TEMPLATES = ("Folder", "FolderSet", "Label", "Separator", "Button")
ESCALE_VARS = ("ESCALE_PROJECT_NAME", "ESCALE_KIND", "ESCALE_ENTITY",
               "ESCALE_DEPARTMENT", "ESCALE_TASK", "ESCALE_VERSION")


def _hou():
    import hou

    return hou


def node_at(path: str):
    node = _hou().node(str(path or ""))
    if node is None:
        raise ValueError(f"No node at {path!r}. Give the full path, as in /obj/geo1/scatter1.")
    return node


def _try(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _cut(value, limit: int):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + f"...[+{len(value) - limit} characters]"
    return value


def flags(node) -> list:
    """The flags that are set on a node, by name."""
    found = []
    for name, method in (("display", "isDisplayFlagSet"), ("render", "isRenderFlagSet"),
                         ("bypass", "isBypassed"), ("template", "isTemplateFlagSet"),
                         ("locked", "isHardLocked")):
        fn = getattr(node, method, None)
        if fn is not None and _try(fn, False):
            found.append(name)
    return found


def brief(node) -> dict:
    """One node in a few fields; the empty ones are left out."""
    kind = node.type()
    row = {"path": node.path(), "type": kind.name(),
           "context": kind.category().name()}
    for key, value in (("flags", flags(node)),
                       ("errors", list(_try(lambda: node.errors(), ()) or ())),
                       ("warnings", list(_try(lambda: node.warnings(), ()) or ())),
                       ("comment", _try(lambda: node.comment(), "") or "")):
        if value:
            row[key] = value
    return row


# -- parameters ----------------------------------------------------------------

def _is_code(name: str) -> bool:
    low = name.lower()
    return any(mark in low for mark in CODE_PARMS)


def _value(parm, limit: int):
    value = _try(lambda: parm.eval())
    if isinstance(value, float):
        value = round(value, 6)
    return _cut(value, limit)


def _expression(parm):
    return _try(lambda: parm.expression())             # raises when there is none


def parameters(node, everything: bool = False, names=None, limit: int = PARMS_MAX) -> tuple:
    """The node's parameters as rows ``{"name", "value", …}`` — by default
    only those that differ from their default. Returns ``(rows, cut)``."""
    rows, cut = [], False
    wanted = set(names or ())
    for group in node.parmTuples():
        template = _try(lambda: group.parmTemplate())
        kind = _try(lambda: template.type().name(), "")
        if kind in _SKIP_TEMPLATES:
            continue
        name = group.name()
        members = list(group)
        if wanted:
            if name not in wanted and not any(p.name() in wanted for p in members):
                continue
        elif not everything and _try(lambda: group.isAtDefault(), False):
            continue
        if len(rows) >= limit:
            cut = True
            break
        text_limit = CODE_MAX if _is_code(name) else TEXT_MAX
        values = [_value(p, text_limit) for p in members]
        row = {"name": name, "value": values[0] if len(values) == 1 else values}
        label = _try(lambda: template.label(), "")
        if label and label.lower() != name.lower():
            row["label"] = label
        expressions = {}
        for parm in members:
            expression = _expression(parm)
            if expression:
                expressions[parm.name()] = _cut(expression, TEXT_MAX)
        if expressions:
            row["expression"] = expressions
        rows.append(row)
    return rows, cut


def _compact(node, limit: int = 16) -> dict:
    """Changed parameters as ``{name: value}`` — for lists of many nodes."""
    rows, cut = parameters(node, limit=limit)
    out = {}
    for row in rows:
        value = row["value"]
        if "expression" in row:
            value = {"value": value, "expression": row["expression"]}
        out[row["name"]] = value
    if cut:
        out["..."] = "more changed parameters: ask houdini_node_info"
    return out


# -- the tools -------------------------------------------------------------------

def scene_info(args: dict | None = None) -> dict:
    hou = _hou()
    hip = hou.hipFile
    info = {"file": hip.path(),
            "unsaved_changes": bool(_try(lambda: hip.hasUnsavedChanges(), False)),
            "houdini": hou.applicationVersionString(),
            "license": _try(lambda: hou.licenseCategory().name(), ""),
            "fps": hou.fps(), "frame": hou.frame(),
            "frame_range": list(_try(lambda: hou.playbar.frameRange(), ()) or ())}
    escale = {}
    for name in ESCALE_VARS:
        value = _try(lambda n=name: hou.getenv(n), "")
        if value:
            escale[name[len("ESCALE_"):].lower()] = value
    if escale:
        info["escale"] = escale              # where ESCALE says this scene is
    return info


def pipeline_place() -> dict:
    """Where the open scene is, for ``pipeline.py``: its file, the project
    ESCALE opened Houdini for (``$ESCALE_PROJECT``) and what that project,
    its asset or shot are called, when set."""
    hou = _hou()
    read = lambda name: _try(lambda: hou.getenv(name), "") or ""      # noqa: E731
    return {"file": _try(lambda: hou.hipFile.path(), "") or "",
            "project": read("ESCALE_PROJECT"),
            # what the project of the scene is called (memory.forbidden)
            "name": read("ESCALE_PROJECT_NAME"), "abbr": read("ESCALE_PROJECT_ABBR"),
            "entity": read("ESCALE_ENTITY"), "sequence": read("ESCALE_SEQUENCE")}


def _editor():
    hou = _hou()
    if not _try(lambda: hou.isUIAvailable(), False):
        return None
    return _try(lambda: hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor))


def selection(args: dict | None = None) -> dict:
    hou = _hou()
    nodes = list(_try(lambda: hou.selectedNodes(), ()) or ())
    out = {"selected": [brief(n) for n in nodes[:50]]}
    if len(nodes) > 50:
        out["more_selected"] = len(nodes) - 50
    editor = _editor()
    if editor is not None:
        here = _try(lambda: editor.pwd())
        if here is not None:
            out["network_in_view"] = here.path()
            shown = _try(lambda: here.displayNode())
            if shown is not None:
                out["display_node"] = shown.path()
        current = _try(lambda: editor.currentNode())
        if current is not None:
            out["current_node"] = current.path()
    return out


def _wires(node, parent_path: str) -> list:
    """Where each input of *node* comes from."""
    def short(source):
        path = source.path()
        return source.name() if path.rsplit("/", 1)[0] == parent_path else path

    wires = []
    connections = _try(lambda: node.inputConnections())
    if connections is not None:
        for wire in connections:
            source = _try(lambda: wire.inputNode())
            if source is None:
                continue
            row = {"in": wire.inputIndex(), "from": short(source)}
            out_index = _try(lambda: wire.outputIndex(), 0)
            if out_index:
                row["out"] = out_index
            wires.append(row)
        return wires
    for index, source in enumerate(_try(lambda: node.inputs(), ()) or ()):
        if source is not None:
            wires.append({"in": index, "from": short(source)})
    return wires


def network(args: dict) -> dict:
    """The nodes inside a network and how they are wired."""
    parent = node_at(args.get("path") or "/obj")
    depth = max(1, min(int(args.get("depth") or 1), 4))
    count = [0]

    def walk(node, level):
        rows = []
        here = node.path()
        for child in node.children():
            if count[0] >= NODES_MAX:
                break
            count[0] += 1
            row = brief(child)
            row["name"] = child.name()
            del row["path"]
            wires = _wires(child, here)
            if wires:
                row["inputs"] = wires
            inside = len(_try(lambda: child.children(), ()) or ())
            if inside:
                if level < depth:
                    row["children"] = walk(child, level + 1)
                else:
                    row["children_count"] = inside
            rows.append(row)
        return rows

    out = {"path": parent.path(),
           "context": _try(lambda: parent.childTypeCategory().name(), ""),
           "nodes": walk(parent, 1)}
    if count[0] >= NODES_MAX:
        out["truncated"] = f"only the first {NODES_MAX} nodes are listed"
    notes = []
    for sticky in _try(lambda: parent.stickyNotes(), ()) or ():
        text = _try(lambda s=sticky: s.text(), "")
        if text:
            notes.append(text)
    if notes:
        out["sticky_notes"] = [_cut(text, 600) for text in notes[:12]]
    boxes = []
    for box in (_try(lambda: parent.networkBoxes(), ()) or ())[:20]:
        names = [n.name() for n in (_try(lambda: box.nodes(), ()) or ())]
        if names:
            boxes.append({"comment": _try(lambda: box.comment(), "") or "", "nodes": names})
    if boxes:
        out["network_boxes"] = boxes
    return out


def node_info(args: dict) -> dict:
    """One node in full: what it is, its changed parameters, its wires."""
    node = node_at(args.get("path"))
    kind = node.type()
    info = brief(node)
    label = _try(lambda: kind.description(), "")
    if label:
        info["type_label"] = label
    definition = _try(lambda: kind.definition())
    if definition is not None:                   # a digital asset (HDA)
        info["hda_file"] = _try(lambda: definition.libraryFilePath(), "")
        info["hda_locked"] = bool(_try(lambda: node.isLockedHDA(), False))
    names = args.get("parm_names") or None
    rows, cut = parameters(node, everything=bool(args.get("all_parms")), names=names)
    info["parms"] = rows
    if cut:
        info["parms_truncated"] = f"only the first {PARMS_MAX} are listed: ask with parm_names"
    if not args.get("all_parms") and not names:
        info["parms_note"] = "only parameters that differ from their default"
    labels = list(_try(lambda: node.inputLabels(), ()) or ())
    inputs = []
    for index, source in enumerate(_try(lambda: node.inputs(), ()) or ()):
        if source is None:
            continue
        row = {"in": index, "from": source.path()}
        if index < len(labels) and labels[index]:
            row["label"] = labels[index]
        inputs.append(row)
    if inputs:
        info["inputs"] = inputs
    outputs = [n.path() for n in (_try(lambda: node.outputs(), ()) or ())]
    if outputs:
        info["outputs"] = outputs
    inside = len(_try(lambda: node.children(), ()) or ())
    if inside:
        info["children_count"] = inside
    refs = [n.path() for n in (_try(lambda: node.references(False), ()) or ())
            if n.path() != node.path()]
    if refs:
        info["references"] = refs[:20]       # nodes its parameters point at
    messages = list(_try(lambda: node.messages(), ()) or ())
    if messages:
        info["messages"] = messages
    return info


def upstream(args: dict) -> dict:
    """What is above a node: its inputs, their inputs, and so on — nearest
    first. This is how the model reads a setup the way an artist does."""
    start = node_at(args.get("path"))
    depth = max(1, min(int(args.get("depth") or 6), 30))
    limit = max(1, min(int(args.get("max_nodes") or 60), 200))
    seen, order, queue = {start.path()}, [], [(start, 0)]
    cut = False
    while queue:
        node, level = queue.pop(0)
        row = brief(node)
        row["depth"] = level
        sources = [s for s in (_try(lambda: node.inputs(), ()) or ()) if s is not None]
        if sources:
            row["inputs"] = [s.path() for s in sources]
        parms = _compact(node)
        if parms:
            row["parms"] = parms
        order.append(row)
        if level >= depth:
            if sources:
                row["more_above"] = True
            continue
        for source in sources:
            path = source.path()
            if path in seen:
                continue
            if len(seen) >= limit:
                cut = True
                break
            seen.add(path)
            queue.append((source, level + 1))
    out = {"node": start.path(), "chain": order}
    if cut:
        out["truncated"] = f"stopped at {limit} nodes"
    return out


def cook_errors(args: dict) -> dict:
    """Every node with an error (or a warning) under a network."""
    root = node_at(args.get("path") or "/")
    with_warnings = args.get("warnings", True) not in (False, "false", 0)
    found = []
    nodes = _try(lambda: root.allSubChildren(), None)
    if nodes is None:
        nodes = list(_try(lambda: root.children(), ()) or ())
    for node in nodes:
        errors = list(_try(lambda: node.errors(), ()) or ())
        warnings = list(_try(lambda: node.warnings(), ()) or ()) if with_warnings else []
        if errors or warnings:
            if len(found) >= 100:
                return {"path": root.path(), "nodes": found,
                        "truncated": "more than 100: ask a narrower path"}
            found.append(brief(node))
    return {"path": root.path(), "nodes": found}


def _attributes(getter) -> list:
    rows = []
    for attribute in _try(getter, ()) or ():
        kind = _try(lambda a=attribute: a.dataType().name(), "")
        size = _try(lambda: attribute.size(), 1)
        rows.append(f"{attribute.name()} ({kind}{size if size and size > 1 else ''})")
    return rows


def geometry(args: dict) -> dict:
    """What a node outputs: for a SOP, counts, attributes and groups; for a
    LOP, the prims of its USD stage. The node is cooked if it was not."""
    node = node_at(args.get("path"))
    context = node.type().category().name()
    if context == "Sop":
        geo = _try(lambda: node.geometry())
        if geo is None:
            return {"path": node.path(), "geometry": None,
                    "note": "no geometry: the node did not cook",
                    "errors": list(_try(lambda: node.errors(), ()) or ())}
        out = {"path": node.path(), "context": "Sop"}
        for key, name in (("points", "pointcount"), ("primitives", "primitivecount"),
                          ("vertices", "vertexcount")):
            out[key] = _try(lambda n=name: geo.intrinsicValue(n))
        for key, getter in (("point", geo.pointAttribs), ("primitive", geo.primAttribs),
                            ("vertex", geo.vertexAttribs), ("detail", geo.globalAttribs)):
            rows = _attributes(getter)
            if rows:
                out.setdefault("attributes", {})[key] = rows
        for key, getter in (("point", "pointGroups"), ("primitive", "primGroups"),
                            ("edge", "edgeGroups")):
            names = [g.name() for g in (_try(getattr(geo, getter, None), ()) or ())]
            if names:
                out.setdefault("groups", {})[key] = names[:80]
        box = _try(lambda: geo.boundingBox())
        if box is not None:
            out["bounds"] = {"min": [round(v, 4) for v in box.minvec()],
                             "max": [round(v, 4) for v in box.maxvec()]}
        return out
    if context == "Lop":
        stage = _try(lambda: node.stage())
        if stage is None:
            return {"path": node.path(), "stage": None, "note": "no USD stage: did not cook"}
        under = str(args.get("under") or "")
        out = {"path": node.path(), "context": "Lop"}
        default = _try(lambda: stage.GetDefaultPrim().GetPath().pathString, "")
        if default:
            out["default_prim"] = default
        prims, more = [], 0
        for prim in _try(lambda: list(stage.Traverse()), []) or []:
            path = str(prim.GetPath())
            if under and not path.startswith(under):
                continue
            if len(prims) >= 300:
                more += 1
                continue
            row = {"path": path, "type": str(prim.GetTypeName())}
            prims.append(row)
        out["prims"] = prims
        if more:
            out["more_prims"] = more
        edited = [str(p) for p in (_try(lambda: node.lastModifiedPrims(), ()) or ())]
        if edited:
            out["edited_by_this_node"] = edited[:60]
        layers = [str(_try(lambda l=layer: l.identifier, layer))
                  for layer in (_try(lambda: stage.GetLayerStack(), ()) or ())]
        if layers:
            out["layers"] = layers[:30]
        return out
    return {"path": node.path(), "context": context,
            "note": "houdini_geometry reads SOP and LOP nodes only"}


def node_types(args: dict) -> dict:
    """The operators that exist in a context (Sop, Lop, Dop, Object, Cop,
    Top, Driver, Vop…), searched by name or label."""
    hou = _hou()
    categories = hou.nodeTypeCategories()
    wanted = str(args.get("context") or "").strip().lower()
    search = str(args.get("search") or "").strip().lower()
    limit = max(1, min(int(args.get("limit") or 40), 200))
    if not wanted:
        return {"contexts": sorted(categories),
                "note": "give a context (and a search word) to list its operators"}
    match = [name for name in categories if name.lower() == wanted]
    if not match:
        raise ValueError(f"No context named {args.get('context')!r}. "
                         f"They are: {', '.join(sorted(categories))}.")
    words = search.split()
    rows = []
    for name, kind in sorted(categories[match[0]].nodeTypes().items()):
        if _try(lambda: kind.hidden(), False) or _try(lambda: kind.deprecated(), False):
            continue
        label = _try(lambda: kind.description(), "") or ""
        hay = f"{name} {label}".lower()
        if words and not all(word in hay for word in words):
            continue
        rows.append({"name": name, "label": label})
    out = {"context": match[0], "count": len(rows), "types": rows[:limit]}
    if len(rows) > limit:
        out["truncated"] = f"{len(rows) - limit} more: narrow the search"
    return out


def context_header(mode: str = "ask") -> str:
    """The few lines about the scene sent in front of every message, so the
    model knows where the artist is without asking."""
    try:
        info = scene_info()
        here = selection()
    except Exception:
        return ""
    line = [f"file: {info['file']}" + (" (unsaved changes)" if info["unsaved_changes"] else ""),
            f"frame {info['frame']:g}"]
    if here.get("network_in_view"):
        line.append(f"network in view: {here['network_in_view']}")
    line.append("changes: applied at once" if mode == "act" else "changes: asked first")
    lines = ["[scene] " + " | ".join(line)]
    chosen = here.get("selected") or []
    if chosen:
        parts = []
        for row in chosen[:12]:
            text = f"{row['path']} ({row['context']} {row['type']}"
            if row.get("errors"):
                text += f", {len(row['errors'])} error(s)"
            parts.append(text + ")")
        if len(chosen) > 12 or here.get("more_selected"):
            parts.append("and more")
        lines.append("[selected] " + ", ".join(parts))
    else:
        lines.append("[selected] nothing")
    escale = info.get("escale")
    if escale:
        lines.append("[escale] " + " | ".join(f"{k}: {v}" for k, v in escale.items()))
    return "\n".join(lines)
