"""What the DERIVE page works on, without Qt: graph files, cooking with a
status per node, the layer stack, undo, and the starter graphs.

The page (``gui/``) only draws what this module computes, so everything here
is testable headless and reusable by a future in-DCC panel.

- :func:`graph_dir` / :func:`list_graphs` / :func:`new_graph` — where an
  asset's or shot's graphs live and how a new one starts (a template).
- :func:`cook_graph` — cooks every node it can and reports, per node,
  ``ok`` / ``warning`` / ``error`` / ``blocked`` (downstream of an error),
  instead of stopping at the first failure the way the command line does.
- :func:`layer_stack` — the layers of the stage at a node, strongest first,
  each named after the publish or node it came from.
- :class:`History` — undo / redo as snapshots of the graph file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import paths, registry
from .cook import Cooker, LayerValue, Message
from .errors import DeriveError
from .graph import EXTENSION, Graph

# Where an entity's graphs live: <asset or shot>/derive/<name>.derive.
# One constant on purpose — the final home (a department's versioned scene
# files?) is still an open decision.
GRAPH_FOLDER = "derive"

STATUSES = ("ok", "warning", "error", "blocked")


# -- graph files ----------------------------------------------------------------

def graph_dir(entity) -> Path:
    return Path(entity.path) / GRAPH_FOLDER


def list_graphs(entity) -> list[Path]:
    """The entity's graph files, by name."""
    folder = graph_dir(entity)
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir()
                   if p.suffix == EXTENSION and p.is_file()), key=lambda p: p.name.lower())


def _wire(graph: Graph, links) -> None:
    for src, dst, port in links:
        graph.connect(src, dst, port)


def _asset_template(graph: Graph, entity) -> None:
    graph.add_node("import_publish", "model", {"product": "usdModeling"}, pos=(0, 0))
    graph.add_node("import_publish", "lookdev", {"product": "usdLookdev"}, pos=(0, 150))
    graph.add_node("import_textures", "textures", pos=(0, 300))
    graph.add_node("asset_package", "package", pos=(300, 100))
    graph.add_node("write", "out", {"product": "usdAssetPackage"}, pos=(620, 160))
    _wire(graph, [("model", "package", "model"), ("lookdev", "package", "lookdev"),
                  ("textures", "package", "textures"), ("package", "out", "layer")])


def _shot_template(graph: Graph, entity) -> None:
    graph.add_node("import_publish", "lighting", {"product": "usdLayerLighting"}, pos=(0, 0))
    graph.add_node("import_publish", "layout", {"product": "usdLayerMasterLayout"},
                   pos=(0, 150))
    graph.add_node("import_publish", "camera", {"product": "usdCamera"}, pos=(0, 300))
    graph.add_node("shot_package", "package", pos=(300, 80))
    graph.add_node("write", "out", {"product": "usdShotPackage"}, pos=(620, 160))
    _wire(graph, [("lighting", "package", "lighting"), ("layout", "package", "layout"),
                  ("camera", "package", "camera"), ("package", "out", "layer")])


def _empty_template(graph: Graph, entity) -> None:
    return None


# id: (label, what it is for, entity kinds it suits, builder)
TEMPLATES = {
    "asset": ("Asset package", "Modeling + lookdev + textures, written as usdAssetPackage",
              ("asset",), _asset_template),
    "shot": ("Shot package", "Lighting, layout and camera, written as usdShotPackage",
             ("shot",), _shot_template),
    "empty": ("Empty", "A blank canvas", ("asset", "shot"), _empty_template),
}


def entity_kind(entity) -> str:
    return "asset" if hasattr(entity, "category") else "shot"


def templates_for(entity) -> list[str]:
    kind = entity_kind(entity)
    return [tid for tid, spec in TEMPLATES.items() if kind in spec[2]]


def new_graph(project, entity, template: str = "empty", name: str = "") -> Graph:
    """Create and save a graph for *entity* from a template. *name* defaults
    to the entity's full name; an existing file is never overwritten (a
    ``_2``, ``_3``… is added)."""
    if template not in TEMPLATES:
        raise DeriveError(f"Unknown template '{template}'")
    graph = Graph({"entity": paths.contract(entity.path, project.root)})
    TEMPLATES[template][3](graph, entity)
    folder = graph_dir(entity)
    stem = (name or entity.full_name).strip()
    if stem.endswith(EXTENSION):
        stem = stem[:-len(EXTENSION)]
    target, n = folder / f"{stem}{EXTENSION}", 2
    while target.exists():
        target, n = folder / f"{stem}_{n}{EXTENSION}", n + 1
    graph.save(target)
    return graph


# -- cooking ----------------------------------------------------------------------

@dataclass
class CookReport:
    """The result of cooking a whole graph for the page."""
    cooker: Cooker | None
    errors: dict = field(default_factory=dict)        # node ("" = the graph) -> text
    blocked: dict = field(default_factory=dict)       # node -> the failing node upstream

    @property
    def messages(self) -> list[Message]:
        return list(self.cooker.messages) if self.cooker else []

    @property
    def plans(self) -> dict:
        return dict(self.cooker.plans) if self.cooker else {}

    def value(self, name: str) -> LayerValue | None:
        return self.cooker.values.get(name) if self.cooker else None

    def warnings(self, name: str) -> list[Message]:
        return [m for m in self.messages if m.node == name and m.level == "warning"]

    def status(self, name: str) -> str:
        if name in self.errors:
            return "error"
        if name in self.blocked:
            return "blocked"
        if self.warnings(name):
            return "warning"
        return "ok"

    @property
    def ok(self) -> bool:
        return not self.errors

    def headline(self) -> str:
        """One line for the status bar."""
        if "" in self.errors:
            return self.errors[""]
        if self.errors:
            name = next(iter(self.errors))
            more = len(self.errors) - 1
            return f"{name}: {self.errors[name]}" + (f"  (+{more} more)" if more else "")
        n_warn = sum(1 for m in self.messages if m.level == "warning")
        cooked = len(self.cooker.values) if self.cooker else 0
        text = f"{cooked} node{'s' if cooked != 1 else ''} cooked"
        if n_warn:
            text += f" · {n_warn} warning{'s' if n_warn != 1 else ''}"
        return text


def cook_graph(graph: Graph, project=None, entity=None) -> CookReport:
    """Cook every node that can be cooked. A failing node is recorded and
    everything downstream of it is *blocked*; the rest still cooks, so the
    page can show the scene graph of a healthy branch next to a broken one."""
    try:
        cooker = Cooker(graph, project=project, entity=entity)
    except DeriveError as exc:
        return CookReport(None, {"": str(exc)})
    report = CookReport(cooker)
    for name in graph.order():
        failed_up = [n for n in graph.upstream(name) if n in report.errors]
        if failed_up:
            report.blocked[name] = failed_up[0]
            continue
        try:
            cooker.cook(name)
        except DeriveError as exc:
            report.errors[exc.node or name] = exc.text
            if (exc.node or name) != name:
                report.blocked[name] = exc.node
    return report


# -- the layer stack ------------------------------------------------------------------

@dataclass
class LayerRow:
    label: str          # what it is: "model · usdModeling v01.001", "package (in memory)"
    detail: str         # its file ($ESCALE_PROJECT/…) or "in memory"
    depth: int          # 0 = the node's own layer, 1 = its sublayers…
    arc: str            # "root" | "sublayer" | "reference"
    node: str = ""      # the node that made it, when known


def _describe(report: CookReport, identifier: str, project) -> tuple[str, str, str]:
    """(label, detail, node) for one layer identifier."""
    cooker = report.cooker
    made = cooker.made.get(identifier) if cooker else None
    plan = next((p for p in report.plans.values() if p.layer.identifier == identifier), None)
    if plan is not None:
        what = (f"{plan.product} {plan.version.text}" if plan.mode == "publish" and plan.version
                else plan.target.name)
        return f"{plan.node} · will be {what}", _show_path(plan.target, project), plan.node
    if made is not None and made.file is not None:
        src = next(iter(made.sources), None) if made.sources else None
        what = f"{src['product']} {src['version']}" if src else made.file.name
        return f"{made.node} · {what}", _show_path(made.file, project), made.node
    if made is not None:
        return f"{made.node}", "in memory", made.node
    for value in (cooker.values.values() if cooker else ()):
        if value.file is not None and str(value.file) == identifier:
            return value.file.name, _show_path(value.file, project), value.node
    return Path(identifier).name or identifier, _show_path(identifier, project), ""


def _show_path(path, project) -> str:
    text = str(path)
    if Path(text).is_absolute() and project is not None:
        return paths.contract(text, project.root)
    return text


def layer_stack(report: CookReport, name: str) -> list[LayerRow]:
    """The layers composing node *name*'s stage: its root layer stack
    (strongest first, sublayers indented under the layer that holds them),
    then every layer it references."""
    value = report.value(name)
    if value is None:
        return []
    project = report.cooker.project if report.cooker else None
    rows: list[LayerRow] = []
    seen: set[str] = set()

    def walk(layer, depth: int, arc: str) -> None:
        ident = layer.identifier
        if ident in seen:
            return
        seen.add(ident)
        label, detail, node = _describe(report, ident, project)
        rows.append(LayerRow(label, detail, depth, arc, node))
        for sub in layer.subLayerPaths:
            child = _find_layer(layer, sub)
            if child is None:
                lbl, det, nd = _describe(report, _absolute(layer, sub), project)
                rows.append(LayerRow(lbl + "  (not opened)", det, depth + 1, "sublayer", nd))
                continue
            walk(child, depth + 1, "sublayer")

    walk(value.layer, 0, "root")
    if value.opaque:
        return rows
    try:
        stage = report.cooker.stage(name)
    except Exception:
        return rows
    for layer in stage.GetUsedLayers(includeClipLayers=False):
        if layer.identifier in seen or layer == stage.GetSessionLayer():
            continue
        if layer.anonymous and not report.cooker.made.get(layer.identifier):
            continue
        seen.add(layer.identifier)
        label, detail, node = _describe(report, layer.identifier, project)
        rows.append(LayerRow(label, detail, 0, "reference", node))
    return rows


def _absolute(layer, sub: str) -> str:
    if sub.startswith("anon:") or Path(sub).is_absolute():
        return sub
    try:
        from pxr import Sdf
        return Sdf.ComputeAssetPathRelativeToLayer(layer, sub)
    except Exception:
        return sub


def _find_layer(layer, sub: str):
    from pxr import Sdf
    try:
        return Sdf.Layer.FindOrOpen(_absolute(layer, sub))
    except Exception:
        return None


# -- what a node's input holds ----------------------------------------------------------

def input_value(report: CookReport, graph: Graph, name: str, port: str = ""):
    """``(source node, LayerValue)`` wired into *name* — into *port*, else
    into its first wired input (in the type's port order) — or
    ``(None, None)`` when nothing cooked is wired in."""
    if report is None or name not in graph.nodes:
        return None, None
    links = graph.inputs_of(name)
    if port:
        ports = [port]
    else:
        try:
            ports = [p.name for p in registry.get(graph.node(name).type).inputs]
        except DeriveError:
            ports = sorted(links)
    for p in ports:
        for src in links.get(p, []):
            value = report.value(src)
            if value is not None:
                return src, value
    return None, None


def prim_choices(report: CookReport, graph: Graph, name: str, port: str):
    """What the Pick button of a prim field lists: ``(rows, why)`` — the
    prim rows of the stage wired into *port* of node *name*, or ``None``
    and the reason there are none to show."""
    from .scene import prim_rows

    src, value = input_value(report, graph, name, port)
    if value is None:
        wired = graph.inputs_of(name).get(port) if name in graph.nodes else None
        return None, ("its input failed to cook" if wired else "nothing is wired into it yet")
    if value.opaque:
        return None, "an Alembic file: this USD cannot list what is inside"
    try:
        return prim_rows(report.cooker.stage(src)), ""
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def node_prims(report: CookReport, graph: Graph, name: str):
    """``(rows, note)`` for a tree of what node *name* builds — its own
    stage, or its input's when it failed (the note says so); ``(None,
    why)`` when there is nothing to show. The Stage manager's tree."""
    from .scene import prim_rows

    if report is None or name not in graph.nodes:
        return None, "not cooked yet"
    at, note = name, ""
    if report.value(name) is None:
        src, _v = input_value(report, graph, name)
        if src is None:
            return None, report.errors.get(name) or "nothing to show"
        at, note = src, f"it failed ({report.errors.get(name, 'upstream')}): showing its input"
    value = report.value(at)
    if value.opaque:
        return None, "an Alembic file: this USD cannot list what is inside"
    try:
        return prim_rows(report.cooker.stage(at)), note
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


# -- the node card's one-liner ------------------------------------------------------

def summary(graph: Graph, name: str, report: "CookReport | None" = None) -> str:
    """The few words a node card shows under its name: what it imports,
    writes or changes. With the cook *report*, an Import publish shows the
    version it resolved to (``publish v01.003``) and a Write the version it
    will publish."""
    node = graph.node(name)
    p = node.params
    t = node.type
    if t == "import_publish":
        version = p.get("version") or "publish"
        got = imported_version(report, name)
        product = p.get("product") or "(no product)"
        if got and got != version:          # the version first: the card may cut the end
            return f"{product} {got} · {version}"
        return f"{product} · {version}"
    if t == "import_file":
        return Path(str(p.get("file") or "(no file)")).name
    if t == "import_textures":
        bits = [p.get("version") or "latest"]
        if p.get("resolution"):
            bits.append(p["resolution"])
        return "textures · " + " · ".join(bits)
    if t == "write":
        if (p.get("mode") or "publish") == "file":
            return "file · " + (Path(str(p.get("file") or "(no file)")).name)
        plan = report.plans.get(name) if report is not None else None
        if plan is not None and plan.mode == "publish" and plan.version is not None:
            return f"{plan.product} · {plan.version.text}"
        return f"{p.get('product') or '(package)'} · {p.get('bump') or 'minor'}"
    if t in ("create_prim", "edit_prim"):
        return str(p.get("path") or "(no path)")
    if t == "move_prim":
        return f"{p.get('path') or '?'} -> {p.get('to') or '?'}"
    if t == "reference":
        what = f" {Path(str(p['file'])).name}" if p.get("file") else ""
        return f"{p.get('arc') or 'reference'}{what} at {p.get('prim') or '?'}"
    if t == "stage_manager":
        n = len(p.get("edits") or [])
        return f"{n} edit{'s' if n != 1 else ''}" if n else "no edit yet"
    links = graph.inputs_of(name)
    if t == "merge":
        n = len(links.get("layers", []))
        return f"{n} input{'s' if n != 1 else ''} · {p.get('style') or 'layers'}"
    if t == "asset_animation_package" and p.get("name"):
        return f"{p['name']} · {p.get('mode') or 'auto'}"
    if t == "sublayer":
        n, nf = len(links.get("layers", [])), len(p.get("files") or [])
        parts = ([f"{nf} file{'s' if nf != 1 else ''}"] if nf else []) + \
            ([f"{n} input{'s' if n != 1 else ''}"] if n else [])
        return (" + ".join(parts) + ", first wins") if parts else "nothing to stack yet"
    if links:
        try:
            order = [port.name for port in registry.get(t).inputs]
        except DeriveError:
            order = sorted(links)
        parts = [f"{port}" + (f" x{len(links[port])}" if len(links[port]) > 1 else "")
                 for port in order if port in links]
        return " + ".join(parts)
    try:
        return registry.get(t).label.lower()
    except DeriveError:
        return t


def imported_version(report, name: str) -> str:
    """The version an Import publish node resolved to, from its cook."""
    value = report.value(name) if report is not None else None
    if value is None:
        return ""
    src = next(iter(value.sources), None)
    return str(src.get("version", "")) if src else ""


# -- what the Import / Write pickers offer ----------------------------------------------

@dataclass
class ProductRow:
    """One product in the picker: its versions on the entity, if any."""
    name: str
    versions: list = field(default_factory=list)   # PublishInfo, oldest first
    next_version: object = None                    # naming.Version a Write would publish

    @property
    def latest(self):
        return self.versions[-1] if self.versions else None

    @property
    def tagged(self):
        """The newest PUBLISH-tagged version, or None."""
        return next((v for v in reversed(self.versions) if v.published), None)


def node_entity(project, own, text: str = ""):
    """The asset or shot an Import / Write node works on: the one its
    ``entity`` parameter names, else the graph's own (*own*). ``None`` when
    the parameter names nothing usable."""
    from .cook import entity_at

    text = (text or "").strip()
    if not text:
        return own
    if project is None:
        return None
    try:
        return entity_at(project, paths.expand(text, project.root))
    except Exception:
        return None


def browse_entities(project, own=None) -> list:
    """What the product picker lists on its left: the graph's own entity
    first, then every asset, then every shot of the project."""
    out = [own] if own is not None else []
    if project is None:
        return out
    seen = {Path(e.path) for e in out}
    for ent in [*project.list_assets(), *project.list_shots()]:
        if Path(ent.path) not in seen:
            seen.add(Path(ent.path))
            out.append(ent)
    return out


_IMPORTABLE = (".usd", ".usda", ".usdc", ".usdz", ".abc")


def product_rows(entity, for_write: bool = False) -> list[ProductRow]:
    """The products the picker offers for *entity*.

    For an Import: every product it has published with a USD or Alembic
    file in it. For a Write: every USD product of its catalog plus the USD
    products it already has, each with the version a Write would publish
    next."""
    from escale.core.publish import list_publishes, next_version, product_ext, products_for

    rows: dict[str, ProductRow] = {}
    try:
        infos = list_publishes(entity)
    except Exception:
        infos = []
    for info in infos:
        if not for_write and not any(f.suffix.lower() in _IMPORTABLE for f in info.files):
            continue
        rows.setdefault(info.product_type, ProductRow(info.product_type)).versions.append(info)
    if for_write:
        try:
            catalog = products_for(entity)
        except Exception:
            catalog = {}
        for prod, spec in catalog.items():
            if product_ext(prod, spec) == ".usd":
                rows.setdefault(prod, ProductRow(prod))
        rows = {n: r for n, r in rows.items()
                if product_ext(n, catalog.get(n)) == ".usd"}
        for row in rows.values():
            try:
                row.next_version = next_version(entity, row.name, "minor")
            except Exception:
                row.next_version = None
        first = default_write_product(entity)
        order = sorted(rows, key=lambda n: (n != first, not rows[n].versions, n.lower()))
    else:
        order = sorted(rows, key=str.lower)
    return [rows[n] for n in order]


def import_versions(entity, product: str) -> list:
    """Every publish of *product* on *entity*, newest first."""
    from escale.core.publish import list_publishes

    if entity is None or not (product or "").strip():
        return []
    try:
        return list(reversed(list_publishes(entity, product.strip())))
    except Exception:
        return []


def resolve_version(infos, wanted: str = "publish"):
    """What a version choice picks among *infos* (any order): ``publish`` =
    the newest PUBLISH-tagged (else the latest), ``latest``, or the exact
    ``v02.003``. ``None`` when nothing matches."""
    infos = sorted(infos, key=lambda i: i.version)
    if not infos:
        return None
    wanted = (wanted or "publish").strip()
    if wanted == "latest":
        return infos[-1]
    if wanted == "publish":
        tagged = [i for i in infos if i.published]
        return tagged[-1] if tagged else infos[-1]
    return next((i for i in infos if i.version.text == wanted), None)


def default_write_product(entity) -> str:
    """The product a Write publishes when its Product field is empty."""
    from .nodes import default_package
    return default_package(entity)


# -- files dropped on the canvas ---------------------------------------------------------

def publish_at(project, path):
    """``(entity, product, PublishInfo)`` when *path* is a file of an ESCALE
    publish (``<entity>/export/<product>/v01/…_v003.usd``), else ``None``."""
    from escale.core.publish import list_publishes

    from .cook import entity_at

    path = Path(path).absolute()
    try:
        entity = entity_at(project, path)
        rel = path.relative_to(Path(entity.export_path()).absolute())
    except Exception:
        return None
    if len(rel.parts) < 3:
        return None
    product = rel.parts[0]
    try:
        infos = list_publishes(entity, product)
    except Exception:
        return None
    for info in infos:
        if any(Path(f).absolute() == path for f in info.files):
            return entity, product, info
    return None


def drop_specs(project, own, files) -> tuple[list[tuple[str, str, dict]], list[str]]:
    """What dropping *files* on the canvas adds: ``(type id, name, params)``
    per usable file, and the names of the files skipped.

    A file of a publish becomes an **Import publish** pinned to that exact
    version (switch it to publish / latest in its Version field); any other
    USD or Alembic file becomes an **Import file**."""
    from .graph import is_valid_name

    specs, skipped = [], []
    for f in files:
        path = Path(f)
        if not path.is_file() or path.suffix.lower() not in _IMPORTABLE:
            skipped.append(path.name)
            continue
        hit = publish_at(project, path) if project is not None else None
        if hit is not None:
            entity, product, info = hit
            params = {"product": product, "version": info.version.text}
            if own is None or Path(entity.path).absolute() != Path(own.path).absolute():
                params["entity"] = paths.contract(entity.path, project.root)
            specs.append(("import_publish", product, params))
            continue
        where = paths.contract(path, project.root) if project is not None else path.as_posix()
        stem = "".join(c if c.isalnum() or c == "_" else "_" for c in path.stem.split(".")[0])
        specs.append(("import_file", stem if is_valid_name(stem) else "import_file",
                      {"file": where}))
    return specs, skipped


# -- the Tab search -------------------------------------------------------------------

def _subsequence(query: str, text: str) -> bool:
    it = iter(text)
    return all(ch in it for ch in query)


def _score(query: str, node_type) -> int | None:
    """How well *query* names *node_type* (lower is better), or None.

    Like Houdini's Tab menu: the whole name first (``import p``), then the
    initials (``ip`` = Import publish), then any word starting with it
    (``pub``), several words each starting a word in order (``imp pub``),
    a piece of the name or id, the category, and last the letters in order
    (``imppb``)."""
    label = node_type.label.lower()
    words = label.split()
    initials = "".join(w[0] for w in words)
    if query == label:
        return 0
    if label.startswith(query):
        return 1
    if " " not in query and initials.startswith(query):
        return 2
    if any(w.startswith(query) for w in words):
        return 3
    parts = query.split()
    if len(parts) > 1:
        rest = iter(words)
        if all(any(w.startswith(part) for w in rest) for part in parts):
            return 4
    if query in label or query.replace(" ", "_") in node_type.id:
        return 5
    if node_type.category.lower().startswith(query):
        return 6
    if _subsequence(query.replace(" ", ""), label.replace(" ", "")):
        return 7
    return None


def search_types(query: str = "") -> list:
    """The node types matching *query*, best first; every type (by category,
    then name) when it is empty — what the Tab search lists."""
    from . import nodes  # noqa: F401  (registers the built-in types)
    types = registry.all_types()
    query = " ".join((query or "").lower().split())
    if not query:
        return types
    order = {c: i for i, c in enumerate(registry.CATEGORIES)}
    scored = [(score, order.get(t.category, 99), t.label, t)
              for t in types for score in [_score(query, t)] if score is not None]
    return [t for *_rest, t in sorted(scored, key=lambda x: x[:3])]


# -- products to suggest ----------------------------------------------------------------

def product_suggestions(entity, for_write: bool = False) -> list[str]:
    """Products to offer in a Product field: what the entity has published
    (first), then the catalog's USD/Alembic products for its kind."""
    from escale.core.publish import list_publishes, product_ext, products_for

    out: list[str] = []
    try:
        if not for_write:
            for info in list_publishes(entity):
                if info.product_type not in out:
                    out.append(info.product_type)
        for prod, spec in products_for(entity).items():
            ext = product_ext(prod, spec)
            if ext in (".usd", ".abc") and prod not in out:
                if for_write and ext != ".usd":
                    continue
                out.append(prod)
    except Exception:
        return out
    return out


# -- undo ---------------------------------------------------------------------------

class History:
    """Undo / redo as snapshots of the graph's file content (small JSON) —
    simple and exact: whatever the edit, undo gives back the graph as it was."""

    def __init__(self, graph: Graph, limit: int = 200):
        self.limit = limit
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._last = self._snap(graph)

    @staticmethod
    def _snap(graph: Graph) -> str:
        return json.dumps(graph.to_dict(), sort_keys=True)

    def record(self, graph: Graph) -> bool:
        """Call after every edit. Returns False when nothing changed."""
        snap = self._snap(graph)
        if snap == self._last:
            return False
        self._undo.append(self._last)
        del self._undo[:-self.limit]
        self._redo.clear()
        self._last = snap
        return True

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def _restore(self, snap: str, path) -> Graph:
        graph = Graph.from_dict(json.loads(snap))
        graph.path = path
        self._last = snap
        return graph

    def undo(self, graph: Graph) -> Graph | None:
        if not self._undo:
            return None
        self._redo.append(self._last)
        return self._restore(self._undo.pop(), graph.path)

    def redo(self, graph: Graph) -> Graph | None:
        if not self._redo:
            return None
        self._undo.append(self._last)
        return self._restore(self._redo.pop(), graph.path)
