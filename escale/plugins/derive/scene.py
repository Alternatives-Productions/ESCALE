"""The scene graph: what a composed stage holds, as rows a view can show.

The DERIVE page's tree (like Solaris's Scene Graph Tree) and the
``derive tree`` command both read :func:`prim_rows` — the prims of the stage
at the selected node, with their type, kind, purpose, and whether they are
switched off, instanced, or come from a reference or payload.

:func:`prim_details` is the panel beside the tree (like Solaris's Scene
Graph Details): one prim's metadata, then every property — attributes,
primvars (with their interpolation) and relationships — with its type and
value, animated ones with their time samples, schema fallbacks marked.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pxr import Sdf, Usd, UsdGeom


@dataclass
class PrimRow:
    path: str
    name: str
    depth: int                     # 0 = a root prim
    type: str = ""
    kind: str = ""
    purpose: str = ""              # "" when default
    active: bool = True
    instanceable: bool = False
    arcs: tuple = ()               # ("reference", "payload", "variant"…) authored here

    @property
    def flags(self) -> str:
        bits = []
        if not self.active:
            bits.append("off")
        if self.instanceable:
            bits.append("instanceable")
        bits.extend(self.arcs)
        return ", ".join(bits)


def _arcs(prim: Usd.Prim) -> tuple:
    out = []
    if prim.HasAuthoredReferences():
        out.append("reference")
    if prim.HasAuthoredPayloads():
        out.append("payload")
    if prim.GetVariantSets().GetNames():
        out.append("variants")
    return tuple(out)


def prim_rows(stage: Usd.Stage, max_depth: int | None = None) -> list[PrimRow]:
    """Every prim of *stage*, parents before children, inactive ones too
    (shown switched off rather than hidden)."""
    rows = []
    it = iter(Usd.PrimRange(stage.GetPseudoRoot(), Usd.PrimAllPrimsPredicate))
    next(it)                       # the pseudo-root "/"
    for prim in it:
        depth = prim.GetPath().pathElementCount - 1
        if max_depth is not None and depth > max_depth:
            continue
        purpose = ""
        img = UsdGeom.Imageable(prim)
        if img:
            value = img.GetPurposeAttr().Get()
            purpose = "" if value in (None, UsdGeom.Tokens.default_) else str(value)
        rows.append(PrimRow(
            path=prim.GetPath().pathString, name=prim.GetName(), depth=depth,
            type=str(prim.GetTypeName() or ""), kind=str(Usd.ModelAPI(prim).GetKind() or ""),
            purpose=purpose, active=prim.IsActive(), instanceable=prim.IsInstanceable(),
            arcs=_arcs(prim)))
    return rows


def format_tree(rows: list[PrimRow]) -> str:
    """The rows as an indented text tree (for the terminal)."""
    lines = []
    for r in rows:
        meta = " ".join(x for x in (r.type, f"[{r.kind}]" if r.kind else "",
                                     f"purpose={r.purpose}" if r.purpose else "",
                                     f"({r.flags})" if r.flags else "") if x)
        lines.append(f"{'  ' * r.depth}{r.name}  {meta}".rstrip())
    return "\n".join(lines)


# -- one prim in detail (the Scene Graph Details panel) ---------------------------------

@dataclass
class PropRow:
    name: str
    group: str                 # "attribute" | "primvar" | "relationship"
    type: str                  # point3f[], token, rel…
    value: str                 # a short preview
    info: str = ""             # interpolation, "animated · 24 samples", "→ /mtl/skin"…
    authored: bool = True      # False = the schema's fallback value


@dataclass
class PrimDetails:
    path: str
    meta: list = field(default_factory=list)      # (label, value) pairs
    props: list = field(default_factory=list)     # PropRow


def _num(x) -> str:
    if isinstance(x, float):
        return f"{x:.6g}"
    return str(x)


def _value(v, limit: int = 120) -> str:
    """A one-line preview of a USD value: ``(0, 1, 0)``, ``[8] (0, 0, 0), (1, 0, 0), …``."""
    if v is None:
        return ""
    if isinstance(v, Sdf.AssetPath):
        text = f"@{v.path}@"
    elif isinstance(v, str):
        text = v
    elif isinstance(v, bool):
        text = "true" if v else "false"
    elif isinstance(v, (int, float)):
        text = _num(v)
    elif type(v).__module__.startswith("pxr.Vt") and hasattr(v, "__len__"):
        n = len(v)
        if not n:
            return "[]"
        shown = ", ".join(_value(v[i], 40) for i in range(min(n, 4)))
        text = f"[{n}] {shown}" + (", …" if n > 4 else "")
    elif type(v).__module__.startswith("pxr.Gf") and hasattr(v, "__len__"):
        try:
            items = list(v)
        except TypeError:
            items = []
        if items and hasattr(items[0], "__len__"):          # a matrix: its rows
            text = " ".join("(" + ", ".join(_num(x) for x in row) + ")" for row in items)
        else:
            text = "(" + ", ".join(_num(x) for x in items) + ")"
    elif isinstance(v, (list, tuple)):
        text = "[" + ", ".join(_value(x, 40) for x in v) + "]"
    else:
        text = str(v)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _attr_row(prim: Usd.Prim, attr: Usd.Attribute) -> PropRow:
    name = attr.GetName()
    group = "primvar" if name.startswith("primvars:") else "attribute"
    tname = str(attr.GetTypeName())
    info = []
    times = attr.GetTimeSamples()
    if times:
        value = attr.Get(times[0])
        info.append(f"animated · {len(times)} sample{'s' if len(times) != 1 else ''} "
                    f"{_num(times[0])}–{_num(times[-1])}" if len(times) > 1
                    else f"1 sample at {_num(times[0])}")
    else:
        value = attr.Get()
    if group == "primvar":
        pv = UsdGeom.Primvar(attr)
        info.insert(0, str(pv.GetInterpolation()))
        if pv.IsIndexed():
            info.append("indexed")
    if attr.HasAuthoredConnections():
        info.append("→ " + ", ".join(p.pathString for p in attr.GetConnections()))
    if attr.IsCustom():
        info.append("custom")
    authored = attr.HasAuthoredValue() or bool(times) or attr.HasAuthoredConnections()
    return PropRow(name, group, tname, _value(value), " · ".join(info), authored)


def _rel_row(rel: Usd.Relationship) -> PropRow:
    targets = rel.GetTargets()
    return PropRow(rel.GetName(), "relationship", "rel",
                   ", ".join(t.pathString for t in targets) or "(no target)",
                   f"{len(targets)} target{'s' if len(targets) != 1 else ''}" if targets else "",
                   rel.HasAuthoredTargets())


def _arc_paths(items) -> str:
    out = []
    for it in items:
        bits = it.assetPath or "(this layer)"
        if it.primPath:
            bits += f" <{it.primPath}>"
        out.append(bits)
    return ", ".join(out)


def prim_details(stage: Usd.Stage, path: str) -> PrimDetails | None:
    """Everything about the prim at *path*: its metadata (type, kind,
    purpose, specifier, schemas, arcs, the layers holding its opinions) and
    its properties, attributes first, then primvars, then relationships —
    each alphabetical. ``None`` when there is no such prim."""
    prim = stage.GetPrimAtPath(path) if path else None
    if not prim:
        return None
    meta = [("Path", path), ("Type", str(prim.GetTypeName() or "(typeless)"))]
    kind = Usd.ModelAPI(prim).GetKind()
    if kind:
        meta.append(("Kind", str(kind)))
    img = UsdGeom.Imageable(prim)
    if img:
        meta.append(("Purpose", str(img.GetPurposeAttr().Get() or "default")))
    meta.append(("Specifier", {Sdf.SpecifierDef: "def", Sdf.SpecifierOver: "over",
                               Sdf.SpecifierClass: "class"}.get(prim.GetSpecifier(), "?")))
    meta.append(("Active", "yes" if prim.IsActive() else "no (switched off)"))
    if prim.IsInstanceable() or prim.IsInstance():
        meta.append(("Instance", "instanceable" if prim.IsInstanceable() else "instance proxy"))
    schemas = prim.GetAppliedSchemas()
    if schemas:
        meta.append(("API schemas", ", ".join(schemas)))
    for label, getter in (("References", "referenceList"), ("Payloads", "payloadList")):
        items = []
        for spec in prim.GetPrimStack():
            lst = getattr(spec, getter)
            items += list(lst.prependedItems) + list(lst.appendedItems) + list(lst.explicitItems)
        if items:
            meta.append((label, _arc_paths(items)))
    for vset in prim.GetVariantSets().GetNames():
        sel = prim.GetVariantSet(vset).GetVariantSelection()
        meta.append((f"Variant {vset}", sel or "(none selected)"))
    layers = []
    for spec in prim.GetPrimStack():
        name = spec.layer.GetDisplayName() or spec.layer.identifier
        if name not in layers:
            layers.append(name)
    if layers:
        meta.append(("Opinions from", ", ".join(layers)))
    doc = prim.GetMetadata("documentation")
    if doc:
        meta.append(("Documentation", str(doc)))

    props = [_attr_row(prim, a) for a in prim.GetAttributes()]
    props.sort(key=lambda r: (r.group != "attribute", r.name))
    props += sorted((_rel_row(r) for r in prim.GetRelationships()), key=lambda r: r.name)
    return PrimDetails(path, meta, props)


def format_details(details: PrimDetails) -> str:
    """The details as text (for the terminal)."""
    lines = [f"{k}: {v}" for k, v in details.meta]
    for r in details.props:
        mark = "" if r.authored else "  (fallback)"
        info = f"  [{r.info}]" if r.info else ""
        lines.append(f"  {r.name}  {r.type}  = {r.value}{info}{mark}")
    return "\n".join(lines)
