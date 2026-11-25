"""The scene graph: what a composed stage holds, as rows a view can show.

The DERIVE page's tree (like Solaris's Scene Graph Tree) and the
``derive tree`` command both read :func:`prim_rows` — the prims of the stage
at the selected node, with their type, kind, purpose, and whether they are
switched off, instanced, or come from a reference or payload.
"""

from __future__ import annotations

from dataclasses import dataclass

from pxr import Usd, UsdGeom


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
