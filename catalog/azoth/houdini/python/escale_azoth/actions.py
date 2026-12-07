"""What AZOTH can change in Houdini — always through the gate.

Each change goes the same way:

1. it is checked and **described** (on Houdini's thread): the node exists,
   the parameter exists, old value → new value;
2. it waits at the **gate** (``gate.py``): shown with *Apply* / *Skip* when
   the panel is on "ask first", let through when it is on "act";
3. it is **applied** (on Houdini's thread) inside one undo step named
   ``AZOTH: …`` — Ctrl+Z takes back the whole change.

A refused change is an answer too: the model is told it was not applied.
"""

from __future__ import annotations

import contextlib
import difflib
import io
import traceback

from .gate import Proposal
from .scene import _try, node_at

NOT_APPLIED = "NOT APPLIED."


def _hou():
    import hou

    return hou


def _close(name: str, names, what: str) -> str:
    near = difflib.get_close_matches(name, list(names), n=5, cutoff=0.5)
    return f" Close {what}: {', '.join(near)}." if near else ""


def _through_gate(ctx, proposal: Proposal, apply):
    """Steps 2 and 3. Returns the text the model reads."""
    if ctx.gate is None:
        return f"{NOT_APPLIED} No gate: changes are not allowed here."
    approved, reason = ctx.gate.request(proposal)
    if not approved:
        return f"{NOT_APPLIED} {reason}".strip()

    def run():
        hou = _hou()
        with hou.undos.group(f"AZOTH: {proposal.title}"[:120]):
            return apply()

    result = ctx.run_main(run)
    return f"Applied: {proposal.title}." + (f" {result}" if result else "")


# -- parameters ----------------------------------------------------------------

def _target(node, name: str, value):
    """The parameter (or group of parameters, for a list) called *name*."""
    target = None
    if isinstance(value, (list, tuple)):
        target = node.parmTuple(name)
    else:
        target = node.parm(name)
        if target is None:
            group = node.parmTuple(name)
            if group is not None and len(group) == 1:
                target = group[0]
    if target is None:
        names = [p.name() for p in node.parms()]
        raise ValueError(f"{node.path()} has no parameter {name!r}."
                         + _close(name, names, "names")
                         + " Read the node with houdini_node_info (all_parms) first.")
    return target


def _coerce(parm, value):
    """Give the value the type the parameter wants (a model often sends
    ``"5"`` or ``5.0`` for a whole number)."""
    kind = _try(lambda: parm.parmTemplate().type().name(), "")
    try:
        if kind == "Int":
            return int(float(value))
        if kind == "Float":
            return float(value)
        if kind == "Toggle":
            if isinstance(value, str):
                return 0 if value.strip().lower() in ("", "0", "false", "off", "no") else 1
            return int(bool(value))
        if kind == "String":
            return str(value)
    except (TypeError, ValueError):
        pass
    return value


def _describe_values(node, values: dict, expressions: dict) -> list:
    lines = []
    for name, value in values.items():
        target = _target(node, name, value)
        old = _try(lambda: target.eval())
        lines.append(f"{name}: {old!r} -> {value!r}")
    for name, expression in expressions.items():
        _target(node, name, "")
        lines.append(f"{name}: expression  {expression}")
    return lines


def _set_values(node, values: dict, expressions: dict, language: str = "hscript") -> None:
    hou = _hou()
    for name, value in values.items():
        target = _target(node, name, value)
        if isinstance(value, (list, tuple)):
            target.set([_coerce(p, v) for p, v in zip(target, value)])
        else:
            target.set(_coerce(target, value))
    lang = hou.exprLanguage.Python if str(language).lower() == "python" \
        else hou.exprLanguage.Hscript
    for name, expression in expressions.items():
        _target(node, name, "").setExpression(str(expression), lang)


def set_parms(args: dict, ctx) -> str:
    path = args.get("path")
    values = dict(args.get("values") or {})
    expressions = dict(args.get("expressions") or {})
    if not values and not expressions:
        raise ValueError("Give values and/or expressions: {parameter name: value}.")
    lines = ctx.run_main(lambda: _describe_values(node_at(path), values, expressions))
    count = len(values) + len(expressions)
    proposal = Proposal(f"Set {count} parameter{'s' if count != 1 else ''} on {path}",
                        lines, source=ctx.source)
    return _through_gate(ctx, proposal, lambda: _set_values(
        node_at(path), values, expressions, args.get("language") or "hscript"))


# -- nodes and wires -------------------------------------------------------------

def create_node(args: dict, ctx) -> str:
    parent_path = args.get("parent")
    kind = str(args.get("type") or "")
    name = str(args.get("name") or "")
    source_path = str(args.get("input") or "")
    values = dict(args.get("values") or {})
    display = bool(args.get("display"))

    def describe():
        parent = node_at(parent_path)
        category = _try(lambda: parent.childTypeCategory())
        if category is None:
            raise ValueError(f"{parent_path} cannot hold nodes.")
        types = category.nodeTypes()
        if kind not in types:
            raise ValueError(f"No {category.name()} operator named {kind!r}."
                             + _close(kind, types, "names")
                             + " Search with houdini_node_types.")
        lines = [f"new {category.name()} node: {kind}" + (f" named {name}" if name else "")]
        if source_path:
            node_at(source_path)
            lines.append(f"wired after {source_path}")
        lines += [f"{key} = {value!r}" for key, value in values.items()]
        if display:
            lines.append("display flag on it")
        return lines

    lines = ctx.run_main(describe)
    proposal = Proposal(f"Create {kind} in {parent_path}", lines, source=ctx.source)

    def apply():
        parent = node_at(parent_path)
        node = parent.createNode(kind, node_name=name) if name else parent.createNode(kind)
        if source_path:
            node.setInput(0, node_at(source_path))
        _try(lambda: node.moveToGoodPosition())
        if values:
            _set_values(node, values, {})
        if display:
            for method in ("setDisplayFlag", "setRenderFlag"):
                fn = getattr(node, method, None)
                if fn is not None:
                    _try(lambda f=fn: f(True))
        return f"The new node is {node.path()}"

    return _through_gate(ctx, proposal, apply)


def connect(args: dict, ctx) -> str:
    path = args.get("path")
    source_path = str(args.get("source") or "")
    index = int(args.get("input") or 0)
    output = int(args.get("output") or 0)

    def describe():
        node = node_at(path)
        if source_path:
            node_at(source_path)
        current = (list(_try(lambda: node.inputs(), ()) or ()) + [None] * (index + 1))[index]
        before = current.path() if current is not None else "nothing"
        after = source_path or "nothing"
        return [f"input {index}: {before} -> {after}"
                + (f" (its output {output})" if output else "")]

    lines = ctx.run_main(describe)
    title = f"Wire {source_path} into {path}" if source_path \
        else f"Unwire input {index} of {path}"
    proposal = Proposal(title, lines, source=ctx.source)

    def apply():
        node = node_at(path)
        node.setInput(index, node_at(source_path) if source_path else None, output)

    return _through_gate(ctx, proposal, apply)


_FLAGS = {"display": "setDisplayFlag", "render": "setRenderFlag",
          "bypass": "bypass", "template": "setTemplateFlag"}


def set_flags(args: dict, ctx) -> str:
    path = args.get("path")
    wanted = {key: bool(args[key]) for key in _FLAGS if args.get(key) is not None}
    comment = args.get("comment")
    if not wanted and comment is None:
        raise ValueError("Give at least one of: display, render, bypass, template, comment.")

    def describe():
        node = node_at(path)
        lines = []
        for key, value in wanted.items():
            if not hasattr(node, _FLAGS[key]):
                raise ValueError(f"{path} has no {key} flag.")
            lines.append(f"{key}: {'on' if value else 'off'}")
        if comment is not None:
            lines.append(f"comment: {comment}")
        return lines

    lines = ctx.run_main(describe)
    proposal = Proposal(f"Set flags on {path}", lines, source=ctx.source)

    def apply():
        hou = _hou()
        node = node_at(path)
        for key, value in wanted.items():
            getattr(node, _FLAGS[key])(value)
        if comment is not None:
            node.setComment(str(comment))
            _try(lambda: node.setGenericFlag(hou.nodeFlag.DisplayComment, bool(comment)))

    return _through_gate(ctx, proposal, apply)


# -- Python ------------------------------------------------------------------------

def run_python(args: dict, ctx) -> str:
    """Run Python in Houdini — the way to do anything the other tools do
    not cover, and to build several nodes as one change."""
    code = str(args.get("code") or "")
    title = str(args.get("title") or "Run Python in Houdini").strip()[:100]
    if not code.strip():
        raise ValueError("code is required.")
    compile(code, "<azoth>", "exec")             # a typing mistake is caught before asking
    proposal = Proposal(title, code=code, source=ctx.source)

    def apply():
        hou = _hou()
        printed = io.StringIO()
        scope = {"hou": hou, "__name__": "__azoth__"}
        failed = ""
        with contextlib.redirect_stdout(printed):
            try:
                exec(compile(code, "<azoth>", "exec"), scope)   # approved at the gate
            except Exception:
                failed = traceback.format_exc(limit=4)
        parts = []
        if printed.getvalue().strip():
            parts.append("Printed:\n" + printed.getvalue().strip())
        if "result" in scope:
            parts.append(f"result = {scope['result']!r}")
        if failed:
            parts.append("IT FAILED part-way - what it did before the error is in the scene "
                         "(one undo step):\n" + failed)
        return "\n".join(parts)

    return _through_gate(ctx, proposal, apply)
