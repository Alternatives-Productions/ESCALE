"""Saving: turn the Write nodes' plans into files on disk.

Cooking a Write node only *plans* it (:class:`~.cook.WritePlan`: which file,
which version). :func:`execute` saves the plans, in graph order:

1. **In-memory layers get a file.** A layer a Write node saves is known by
   its target. Any other in-memory layer it points at (the Texture Array
   inside a package, say) is saved next to it as a small extra file,
   ``<name>_<node>_v003.usd`` — the exact same composition, nothing
   flattened.
2. **Every path becomes relative** to the file that holds it
   (``@../../usdModeling/v02/…_v003.usd@``, ``@./…_textures_v003.usd@``),
   so a package opens the same from ``/mnt/projects/…`` and ``D:\\…``.
3. **Publish mode** goes through ESCALE's own :func:`publish` (versions,
   comment, author, the Export page) — the files are first written in a
   temporary folder under their final names, then published together.
   **File mode** writes straight to the file asked for.

Layers already on disk (the publishes the graph imported) are never written.
"""

from __future__ import annotations

import logging
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from pxr import Sdf, UsdUtils

from escale.core.publish import publish as core_publish

from . import paths
from .cook import Cooker, WritePlan
from .errors import WriteError

log = logging.getLogger(__name__)

_MINOR_TAIL_RE = re.compile(r"(_v\d+)$")


@dataclass
class WriteResult:
    node: str
    files: list = field(default_factory=list)      # what was written, main file first
    version: object = None                         # naming.Version (publish mode)
    product: str = ""


def _sidecar_name(target: Path, node: str) -> str:
    """``ADP_char_hero_usdAssetPackage_v003.usd`` + ``textures`` ->
    ``ADP_char_hero_usdAssetPackage_textures_v003.usd`` (the minor stays
    last, so ESCALE's publish keeps it)."""
    stem, ext = target.stem, target.suffix
    m = _MINOR_TAIL_RE.search(stem)
    if m:
        return f"{stem[:m.start()]}_{node}{m.group(1)}{ext}"
    return f"{stem}_{node}{ext}"


def _anonymous_refs(layer: Sdf.Layer) -> list[str]:
    """In-memory layer ids *layer* points at (sublayers, references, payloads).
    ``ModifyAssetPaths`` with an identity function visits every asset path
    the layer holds without changing any."""
    found: list[str] = []

    def collect(path: str) -> str:
        if path and Sdf.Layer.IsAnonymousLayerIdentifier(path) and path not in found:
            found.append(path)
        return path

    UsdUtils.ModifyAssetPaths(layer, collect)
    return found


def _files_for(cooker: Cooker, plan: WritePlan, targets: dict) -> list[tuple[Sdf.Layer, Path]]:
    """The layers this plan saves — its own, then the in-memory layers it
    reaches that no Write node saves — with the file each becomes. Adds
    those extra files to *targets* (in-memory id -> file)."""
    out = [(plan.layer, plan.target)]
    todo = [plan.layer]
    seen = {plan.layer.identifier}
    while todo:
        layer = todo.pop(0)
        for ident in _anonymous_refs(layer):
            if ident in seen:
                continue
            seen.add(ident)
            if ident in targets:            # saved by a Write node (or already placed)
                continue
            value = cooker.made.get(ident)
            if value is None:
                raise WriteError(f"points at an in-memory layer the graph did not make "
                                 f"({ident})", plan.node)
            path = plan.target.with_name(_sidecar_name(plan.target, value.node))
            targets[ident] = path
            out.append((value.layer, path))
            todo.append(value.layer)
    return out


def _export(layer: Sdf.Layer, final: Path, write_to: Path, targets: dict, fmt: str) -> None:
    """Save a copy of *layer* at *write_to*, every path rewritten relative
    to *final* (where the file ends up)."""
    out = Sdf.Layer.CreateAnonymous("derive_out")
    out.TransferContent(layer)
    here = final.parent

    def fix(path: str) -> str:
        if not path:
            return path
        if Sdf.Layer.IsAnonymousLayerIdentifier(path):
            target = targets.get(path)
            if target is None:
                raise WriteError(f"unsaved in-memory layer {path} in {final.name}")
            path = str(target)
        if not Path(path).is_absolute():
            return path                     # already relative, or a search path
        rel = paths.relative_asset_path(path, here)
        return rel if rel is not None else Path(path).as_posix()

    UsdUtils.ModifyAssetPaths(out, fix)
    write_to.parent.mkdir(parents=True, exist_ok=True)
    if not out.Export(str(write_to), args={"format": fmt}):
        raise WriteError(f"USD could not write {write_to}")


def plan_all(cooker: Cooker, names=None) -> list[WritePlan]:
    """Cook the Write nodes *names* (default: every Write node) and return
    their plans in graph order."""
    graph = cooker.graph
    writes = [n for n in graph.order() if graph.nodes[n].type == "write"]
    if names:
        unknown = [n for n in names if n not in writes]
        if unknown:
            raise WriteError(f"not a Write node: {', '.join(unknown)}")
        writes = [n for n in writes if n in names]
    for n in writes:
        cooker.cook(n)
    return [cooker.plans[n] for n in writes]


def execute(cooker: Cooker, names=None, user: str = "", dry_run: bool = False) -> list[WriteResult]:
    """Save the Write nodes *names* (default: all of them), upstream first.

    With *dry_run* nothing is written: the results list the files that would
    be. Raises :class:`WriteError` (nothing of that node is half-written:
    files go to a temporary folder first in publish mode).
    """
    plans = plan_all(cooker, names)
    # every Write node's layer is known by its target, written or not —
    # a shot package written in the same run points at the asset package file
    targets: dict[str, Path] = {p.layer.identifier: p.target for p in cooker.plans.values()}
    results = []
    for plan in plans:
        files = _files_for(cooker, plan, targets)
        result = WriteResult(plan.node, [path for _, path in files], plan.version, plan.product)
        if dry_run:
            results.append(result)
            continue
        if plan.mode == "file":
            for layer, path in files:
                if path.exists() and not plan.overwrite:
                    raise WriteError(f"{path} exists (turn Overwrite on to replace it)", plan.node)
            for layer, path in files:
                _export(layer, path, path, targets, plan.file_format)
            log.info("derive: wrote %s", ", ".join(str(p) for p in result.files))
        else:
            tmp = Path(tempfile.mkdtemp(prefix="derive_"))
            try:
                staged = []
                for layer, path in files:
                    _export(layer, path, tmp / path.name, targets, plan.file_format)
                    staged.append(tmp / path.name)
                info = core_publish(plan.entity, plan.product, staged, comment=plan.comment,
                                    user=user, bump=plan.bump, main=staged[0])
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            if info.version != plan.version:
                raise WriteError(f"published as {info.version.text}, planned {plan.version.text} "
                                 f"— someone published at the same time; check the Export page",
                                 plan.node)
            result.files = list(info.files)
            log.info("derive: published %s %s for %s", plan.product, info.version.text,
                     plan.entity.full_name)
        results.append(result)
    return results
