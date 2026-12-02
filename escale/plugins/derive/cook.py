"""Cooking: turn a graph into in-memory USD layers, without writing a file.

What travels along a wire is a :class:`LayerValue` — one USD layer and what
DERIVE knows about it:

- a **file layer** is (or will be) a file on disk: the publish an Import
  node opened, or the layer a Write node will save. Sublayer, Reference,
  Payload and the package nodes point at file layers.
- an **opaque** file layer is a file this USD cannot open — an Alembic,
  since the ``usd-core`` package has no Alembic plugin (Houdini's and
  Maya's USD do). DERIVE still points arcs at it; it just cannot show what
  is inside, and says so.
- an **edit layer** lives in memory only. Prim edits go into one. Editing
  never touches what came in: an edit node copies an edit layer before
  changing it, and starts a fresh edit layer *on top of* a file layer
  (sublayering it) — a publish is never modified.

Cooking is lazy and cached per :class:`Cooker`: asking for a node cooks it
and what it depends on, once. A Write node does not write when cooked — it
*plans* (decides the file and version) and hands back the exact layer that
:func:`.write.execute` will save, so what the scene graph shows is what
gets written.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from pxr import Sdf, Usd, UsdUtils

from escale.core import entity as _entity
from escale.core.config import Config
from escale.core.project import Project

from . import paths, registry
from .errors import CookError, DeriveError, GraphError
from .graph import Graph

log = logging.getLogger(__name__)


@dataclass
class LayerValue:
    layer: Sdf.Layer
    node: str                          # the node that made it
    file: Path | None = None           # the file it is / will be (None: edit layer)
    sources: tuple = ()                # the publishes it was built from (dicts)
    opaque: bool = False               # a file this USD cannot open (Alembic in usd-core)

    @property
    def is_file(self) -> bool:
        return self.file is not None

    @property
    def identifier(self) -> str:
        return self.layer.identifier

    @property
    def asset_path(self) -> str:
        """What a sublayer / reference / payload pointing at this value
        stores: the file for an opaque layer, else the layer's identifier —
        a real path for a publish, an in-memory id for an edit layer or a
        layer a Write node has not saved yet (the writer swaps those for the
        files they become)."""
        if self.opaque:
            return str(self.file)
        return self.layer.identifier

    @property
    def name(self) -> str:
        """The name it goes by downstream: what a package recorded
        (``escaleName`` in its layer data), else its default prim."""
        data = self.layer.customLayerData or {}
        return str(data.get("escaleName") or self.layer.defaultPrim or "")


@dataclass
class Message:
    level: str      # "info" | "warning"
    node: str
    text: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.node}: {self.text}" if self.node else f"[{self.level}] {self.text}"


@dataclass
class WritePlan:
    """What a Write node will do: save *layer* as *target*."""
    node: str
    layer: Sdf.Layer
    target: Path
    mode: str                          # "publish" | "file"
    file_format: str                   # "usda" | "usdc"
    entity: object = None
    product: str = ""
    version: object = None             # naming.Version (publish mode)
    bump: str = "minor"
    comment: str = ""
    sources: tuple = ()


def merge_sources(*groups) -> tuple:
    """Union of source lists, first-seen order, no duplicates."""
    seen, out = set(), []
    for group in groups:
        for src in group:
            key = tuple(sorted(src.items()))
            if key not in seen:
                seen.add(key)
                out.append(src)
    return tuple(out)


def copy_layer(src: Sdf.Layer, tag: str = "") -> Sdf.Layer:
    """A new in-memory layer with *src*'s content. Relative asset paths in a
    file layer are made absolute first — once copied, the layer no longer
    sits next to the files they were relative to."""
    out = Sdf.Layer.CreateAnonymous(tag or "derive")
    out.TransferContent(src)
    if not src.anonymous:
        def absolute(path: str) -> str:
            if not path or path.startswith("anon:") or Path(path).is_absolute():
                return path
            if path.startswith(("./", "../")):
                return Sdf.ComputeAssetPathRelativeToLayer(src, path)
            return path                    # a search path: left to the resolver
        UsdUtils.ModifyAssetPaths(out, absolute)
    return out


def open_stage(layer: Sdf.Layer, load_payloads: bool = False) -> Usd.Stage:
    """The composed stage of *layer* (payloads unloaded unless asked)."""
    load = Usd.Stage.LoadAll if load_payloads else Usd.Stage.LoadNone
    return Usd.Stage.Open(layer, load)


def find_project(start: Path | str) -> Project | None:
    """The project a file belongs to: the nearest folder above it that holds
    a project config."""
    start = Path(start).absolute()
    for folder in [start, *start.parents]:
        if folder.is_dir() and Config.find(folder) is not None:
            return Project.load(folder)
    return None


def entity_at(project: Project, path: Path | str):
    """The asset or shot whose folder is *path* (or contains it)."""
    path = Path(path).absolute()
    for root, cls, depth in ((project.assets_root, _entity.Asset, 2),
                             (project.shots_root, _entity.Shot, 2)):
        root = Path(root).absolute()
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue
        if len(rel.parts) < depth:
            break
        folder = root.joinpath(*rel.parts[:depth])
        if cls is _entity.Asset:
            # assets may be filed in sub-folders: the asset is the first
            # folder down the path that reads as one
            for deeper in range(depth, len(rel.parts) + 1):
                candidate = root.joinpath(*rel.parts[:deeper])
                try:
                    found = cls.from_path(project, candidate)
                except Exception:
                    continue
                if Path(found.path).absolute() == candidate:
                    return found
        try:
            return cls.from_path(project, folder)
        except DeriveError:
            raise
        except Exception as exc:
            raise CookError(f"{folder.name} is not a PROTOCOL {cls.__name__.lower()} "
                            f"name ({exc})") from None
    raise CookError(f"{path} is not inside an asset or shot of {project.name}")


class NodeContext:
    """What a cook function sees: its parameters, its inputs and helpers."""

    def __init__(self, cooker: "Cooker", name: str, params: dict, inputs: dict):
        self.cooker = cooker
        self.name = name
        self.params = params
        self.inputs: dict[str, list[LayerValue]] = inputs

    # -- inputs ----------------------------------------------------------

    def input(self, port: str) -> LayerValue | None:
        values = self.inputs.get(port) or []
        return values[0] if values else None

    def all_inputs(self) -> list[LayerValue]:
        return [v for values in self.inputs.values() for v in values]

    def sources(self) -> tuple:
        return merge_sources(*(v.sources for v in self.all_inputs()))

    # -- context ---------------------------------------------------------

    @property
    def project(self) -> Project:
        if self.cooker.project is None:
            self.fail("No ESCALE project: save the graph inside a project, or pass one")
        return self.cooker.project

    def entity(self, text: str = ""):
        """The asset/shot named by a parameter (``$ESCALE_PROJECT/...`` path),
        or the graph's own entity when *text* is empty."""
        if text:
            try:
                return entity_at(self.project, paths.expand(text, self.project.root))
            except CookError as exc:
                self.fail(str(exc))
        if self.cooker.entity is None:
            self.fail("This graph belongs to no asset or shot — set the entity parameter")
        return self.cooker.entity

    # -- authoring -------------------------------------------------------

    def new_layer(self) -> Sdf.Layer:
        return Sdf.Layer.CreateAnonymous(self.name)

    def edit(self, value: LayerValue | None) -> Sdf.Layer:
        """A layer this node may change: a copy of an edit layer, a new
        layer over a file layer, or an empty one."""
        if value is None:
            return self.new_layer()
        if value.is_file:
            layer = self.new_layer()
            layer.subLayerPaths.append(value.asset_path)
            return layer
        return copy_layer(value.layer, self.name)

    def define_parents(self, layer: Sdf.Layer, path: Sdf.Path) -> None:
        """Make sure every ancestor of *path* exists as a real prim (``def
        Xform``) — an ancestor only *overridden* would hide the prim from
        Houdini, Maya and renders."""
        stage = open_stage(layer)
        for anc in reversed(path.GetParentPath().GetPrefixes()):
            prim = stage.GetPrimAtPath(anc)
            if prim and prim.IsDefined():
                continue
            spec = Sdf.CreatePrimInLayer(layer, anc)
            spec.specifier = Sdf.SpecifierDef
            if not spec.typeName:
                spec.typeName = "Xform"

    # -- messages --------------------------------------------------------

    def warn(self, text: str) -> None:
        self.cooker.messages.append(Message("warning", self.name, text))

    def info(self, text: str) -> None:
        self.cooker.messages.append(Message("info", self.name, text))

    def fail(self, text: str):
        raise CookError(text, self.name)


class Cooker:
    """Cooks one graph. Values are cached: create a new Cooker after the
    graph or the files on disk change."""

    def __init__(self, graph: Graph, project: Project | None = None, entity=None):
        from . import nodes  # noqa: F401  (registers the built-in node types)

        self.graph = graph
        self.project = project
        if self.project is None and graph.path is not None:
            self.project = find_project(Path(graph.path).parent)
        self.entity = entity
        if self.entity is None and self.project is not None and graph.context.get("entity"):
            self.entity = entity_at(self.project,
                                    paths.expand(graph.context["entity"], self.project.root))
        self.values: dict[str, LayerValue] = {}
        self.plans: dict[str, WritePlan] = {}
        self.messages: list[Message] = []
        # every layer a node produced, by identifier — the writer maps the
        # in-memory identifiers to the files they become
        self.made: dict[str, LayerValue] = {}

    def cook(self, name: str) -> LayerValue:
        """The value of node *name* (cooking what it needs first)."""
        for n in self.graph.order([name]):
            if n not in self.values:
                self._cook_one(n)
        return self.values[name]

    def cook_all(self) -> None:
        for n in self.graph.order():
            if n not in self.values:
                self._cook_one(n)

    def stage(self, name: str, load_payloads: bool = False) -> Usd.Stage:
        """The composed stage at node *name* — what the scene graph shows."""
        return open_stage(self.cook(name).layer, load_payloads)

    def _cook_one(self, name: str) -> None:
        node = self.graph.node(name)
        try:
            node_type = registry.get(node.type)
        except GraphError as exc:
            raise GraphError(str(exc), name) from None
        params, warnings = registry.resolve_params(node_type, node.params, name)
        for w in warnings:
            self.messages.append(Message("warning", name, w))
        linked = self.graph.inputs_of(name)
        inputs: dict[str, list[LayerValue]] = {}
        for port, srcs in linked.items():
            spec = node_type.port(port)
            if spec is None:
                raise GraphError(f"has no input '{port}' (linked from {', '.join(srcs)})", name)
            if len(srcs) > 1 and not spec.multi:
                raise GraphError(f"input '{port}' takes one link, got {len(srcs)}", name)
            inputs[port] = [self.values[s] for s in srcs]
        for spec in node_type.inputs:
            if spec.required and not inputs.get(spec.name):
                raise CookError(f"input '{spec.label or spec.name}' is not connected", name)
        ctx = NodeContext(self, name, params, inputs)
        try:
            value = node_type.cook(ctx)
        except DeriveError:
            raise
        except Exception as exc:          # a USD error must name its node
            raise CookError(f"{type(exc).__name__}: {exc}", name) from exc
        if not isinstance(value, LayerValue):
            raise CookError("cooked to nothing (node bug)", name)
        self.values[name] = value
        self.made.setdefault(value.identifier, value)
        log.debug("cooked %s (%s) -> %s", name, node.type, value.identifier)
