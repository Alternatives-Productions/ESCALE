"""The node registry: what each node type is called, takes and does.

A node type is declared once with :func:`node`::

    @node("prim", "Prim", "Prim",
          inputs=[Port("stage")],
          params=[Param("path", "", required=True), ...])
    def prim(ctx):
        ...
        return value

The id (``"prim"``) is what graph files store, so it never changes once
shipped; the label is what people read and may change freely. The cook
function receives a :class:`~.cook.NodeContext` and returns a
:class:`~.cook.LayerValue`. Its docstring is the node's help text.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .errors import GraphError

CATEGORIES = ("Import", "Package", "Layer", "Prim", "Output")

# string · path (a file or folder) · prim (a prim path, picked from the
# stage on the input named by Param.port) · paths (a list of files) ·
# edits (the Stage manager's list of {op, path, to, type}) · choice · bool · int · float
PARAM_KINDS = ("string", "path", "prim", "paths", "edits", "choice", "bool", "int", "float")


@dataclass(frozen=True)
class Port:
    """One input of a node. *multi* inputs take several links, strongest
    first."""
    name: str
    label: str = ""
    required: bool = False
    multi: bool = False
    doc: str = ""


@dataclass(frozen=True)
class Param:
    name: str
    default: Any = ""
    kind: str = "string"
    choices: tuple = ()
    label: str = ""
    doc: str = ""
    required: bool = False
    port: str = ""           # kind "prim": the input whose prims the picker lists


@dataclass(frozen=True)
class NodeType:
    id: str
    label: str
    category: str
    inputs: tuple
    params: tuple
    cook: Callable
    doc: str = ""
    retired: tuple = ()      # parameters it no longer has: read silently, never warned
    standalone: bool = False # Tab never wires it after the selection: it builds from nothing

    def port(self, name: str) -> Port | None:
        return next((p for p in self.inputs if p.name == name), None)

    def param(self, name: str) -> Param | None:
        return next((p for p in self.params if p.name == name), None)


_REGISTRY: dict[str, NodeType] = {}


def register(node_type: NodeType) -> NodeType:
    """Add (or replace) a node type — a studio node folder can override a
    built-in by reusing its id."""
    if node_type.category not in CATEGORIES:
        raise GraphError(f"Node type {node_type.id}: unknown category {node_type.category!r}")
    for p in node_type.params:
        if p.kind not in PARAM_KINDS:
            raise GraphError(f"Node type {node_type.id}: param {p.name} has unknown kind {p.kind!r}")
    _REGISTRY[node_type.id] = node_type
    return node_type


def node(type_id: str, label: str, category: str, inputs=(), params=(), retired=(),
         standalone: bool = False):
    """Decorator form of :func:`register` for a cook function. *retired*
    names parameters the type dropped: older graph files that still hold
    them open without a warning. *standalone* types (Create prim) are not
    wired after the selected node when added: they start a branch."""
    def wrap(fn):
        register(NodeType(type_id, label, category, tuple(inputs), tuple(params),
                          fn, (fn.__doc__ or "").strip(), tuple(retired), standalone))
        return fn
    return wrap


def get(type_id: str) -> NodeType:
    try:
        return _REGISTRY[type_id]
    except KeyError:
        raise GraphError(f"Unknown node type '{type_id}' — made by a newer DERIVE "
                         f"or a studio node that is not installed") from None


def all_types() -> list[NodeType]:
    """Every registered type, by category then label."""
    order = {c: i for i, c in enumerate(CATEGORIES)}
    return sorted(_REGISTRY.values(), key=lambda t: (order[t.category], t.label))


def _coerce(param: Param, value):
    if param.kind == "bool":
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if param.kind == "int":
        return int(value)
    if param.kind == "float":
        return float(value)
    if param.kind == "paths":
        if value in (None, ""):
            return []
        if isinstance(value, str):
            return [value]
        return [str(v) for v in value if str(v).strip()]
    if param.kind == "edits":
        if value in (None, ""):
            return []
        return [{str(k): str(v) for k, v in dict(e).items()} for e in value]
    return "" if value is None else str(value)


def resolve_params(node_type: NodeType, raw: dict, node_name: str = "") -> tuple[dict, list[str]]:
    """The node's parameter values with defaults filled in and types fixed,
    plus warnings. An unknown key is reported, never silently dropped (it
    stays in the graph file)."""
    raw = dict(raw or {})
    values: dict = {}
    warnings: list[str] = []
    for p in node_type.params:
        value = raw.pop(p.name, p.default)
        try:
            value = _coerce(p, value)
        except (TypeError, ValueError):
            raise GraphError(f"Parameter '{p.name}' should be a {p.kind}, got {value!r}",
                             node_name) from None
        if p.kind == "choice" and value not in p.choices:
            raise GraphError(f"Parameter '{p.name}' must be one of "
                             f"{', '.join(map(str, p.choices))} (got {value!r})", node_name)
        if p.required and value in ("", None, []):
            what = p.label or p.name
            hint = (" — Pick lists the prims of its input" if p.kind == "prim" else "")
            raise GraphError(f"{what} is empty: it is required{hint}", node_name)
        values[p.name] = value
    for key in raw:
        if key in node_type.retired:
            continue
        warnings.append(f"unknown parameter '{key}' ignored")
    return values, warnings
