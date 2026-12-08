"""DERIVE's built-in node types.

Each function below is one node. Its docstring is the help text people
read; its ``params`` are the fields of the parameter panel. Ids (the first
argument of ``@node``) are stored in graph files and never change.

Strength — which opinion wins — is always **top of the list first**: in a
multi input the first link is the strongest, and a package lists its
layers from the strongest (lookdev, lighting…) down to the base (model,
sequence).

The prim hierarchy every package follows (decided 2026-10-21)::

    /<assetName>            kind = component, the layer's default prim
        geo/render, geo/proxy
        mtl/                materials, and mtl/textures = the Texture Array
"""

from __future__ import annotations

from pathlib import Path

from pxr import Kind, Sdf, Tf, Usd, UsdGeom, UsdUtils, Vt

from escale.core import textures as core_textures
from escale.core.entity import is_asset
from escale.core.publish import (find_publish, list_publishes, next_version, product_ext,
                                 publish_filename, version_dir)

from . import paths
from .cook import LayerValue, WritePlan, merge_sources, open_stage
from .errors import CookError
from .registry import Param, Port, node

USD_EXTENSIONS = (".usd", ".usda", ".usdc", ".usdz")
OPAQUE_EXTENSIONS = (".abc",)          # pointed at, opened only where a plugin exists
KINDS = ("", "component", "assembly", "group", "subcomponent")
PURPOSES = ("", "default", "render", "proxy", "guide")
PRIM_TYPES = ("Xform", "Scope")
KEEP = "keep"


# -- helpers ------------------------------------------------------------------

def _prim_path(ctx, text: str, what: str = "path") -> Sdf.Path:
    text = (text or "").strip()
    if not text.startswith("/"):
        ctx.fail(f"{what} must start with / (got {text!r})")
    path = Sdf.Path(text)
    if not path.IsPrimPath():
        ctx.fail(f"{text!r} is not a prim path")
    return path


def _sources(entity, product: str, version, path: Path) -> tuple:
    return ({"entity": entity.full_name, "product": product,
             "version": getattr(version, "text", str(version)), "file": path.name},)


def _layer_data(layer: Sdf.Layer, **values) -> None:
    data = dict(layer.customLayerData or {})
    data.update({k: v for k, v in values.items() if v not in (None, "")})
    layer.customLayerData = data


def _def(layer: Sdf.Layer, path: Sdf.Path, type_name: str = "Xform") -> Sdf.PrimSpec:
    """``def <type> "<name>"`` at *path* in *layer* (ancestors made too)."""
    spec = Sdf.CreatePrimInLayer(layer, path)
    spec.specifier = Sdf.SpecifierDef
    if not spec.typeName:
        spec.typeName = type_name
    return spec


def _stack(layer: Sdf.Layer, values) -> None:
    """Sublayer *values* in order (strongest first), skipping nothing."""
    for v in values:
        if v is not None:
            layer.subLayerPaths.append(v.asset_path)


def _composed(ctx, value: LayerValue) -> Usd.Stage | None:
    """The composed stage of *value*, or ``None`` (with a note) when it is a
    file this USD cannot open."""
    if value.opaque:
        return None
    return open_stage(value.layer)


# -- Import -------------------------------------------------------------------

def pick_publish(ctx, entity, product: str, version: str):
    """The publish an Import node uses: the PUBLISH-tagged one first (the
    newest tagged), else the latest — or the exact ``v02.003`` asked for."""
    found = list_publishes(entity, product)
    if not found:
        ctx.fail(f"{entity.full_name} has no publish of {product}")
    version = (version or "publish").strip()
    if version == "latest":
        return found[-1]
    if version == "publish":
        tagged = [p for p in found if p.published]
        if tagged:
            return tagged[-1]
        ctx.info(f"no PUBLISH tag on {product}: using the latest, {found[-1].version.text}")
        return found[-1]
    try:
        info = find_publish(entity, product, version)
    except Exception:
        ctx.fail(f"version must be publish, latest or like v02.003 (got {version!r})")
    if info is None:
        have = ", ".join(p.version.text for p in found)
        ctx.fail(f"{product} has no version {version} (has {have})")
    return info


def pick_file(ctx, info, wanted: str = "") -> Path:
    usable = [f for f in info.files
              if f.suffix.lower() in USD_EXTENSIONS + OPAQUE_EXTENSIONS]
    if wanted:
        usable = [f for f in usable if wanted in f.name]
    if not usable:
        ctx.fail(f"{info.product_type} {info.version.text} has no USD or Alembic file"
                 + (f" matching {wanted!r}" if wanted else ""))
    if len(usable) > 1 and not wanted and getattr(info, "main", None) in usable:
        return info.main                  # recorded at publish time
    if len(usable) > 1 and not wanted:
        top = _top_files(usable)
        if len(top) == 1:
            return top[0]
    if len(usable) > 1:
        ctx.fail(f"{info.product_type} {info.version.text} has {len(usable)} files "
                 f"({', '.join(f.name for f in usable)}) — say which in 'file'")
    return usable[0]


def _top_files(files: list[Path]) -> list[Path]:
    """The files of one publish that no other file of it points at — the
    top of a package published with its extra files (the Texture Array…)."""
    pointed: set[Path] = set()
    for f in files:
        if f.suffix.lower() not in USD_EXTENSIONS:
            continue
        layer = Sdf.Layer.FindOrOpen(str(f))
        if layer is None:
            continue
        refs = UsdUtils.ExtractExternalReferences(str(f))
        for ref in [*refs[0], *refs[1], *refs[2]]:
            try:
                pointed.add(Path(layer.ComputeAbsolutePath(ref)).resolve())
            except Exception:
                continue
    return [f for f in files if f.resolve() not in pointed]


def open_file(ctx, path: Path, sources: tuple) -> LayerValue:
    if Sdf.FileFormat.FindByExtension(path.suffix.lstrip(".").lower()) is not None:
        layer = Sdf.Layer.FindOrOpen(str(path))
        if layer is not None:
            return LayerValue(layer, ctx.name, file=path, sources=sources)
        ctx.fail(f"USD cannot read {path}")
    if path.suffix.lower() in OPAQUE_EXTENSIONS:
        ctx.info(f"{path.name}: Alembic is referenced as is — Houdini and Maya open "
                 f"it, this USD cannot show what is inside")
        return LayerValue(Sdf.Layer.CreateAnonymous(ctx.name), ctx.name, file=path,
                          sources=sources, opaque=True)
    ctx.fail(f"USD cannot open {path}")


@node("import_publish", "Import publish", "Import", params=[
    Param("product", "", required=True, label="Product",
          doc="The product to import: usdModeling, usdLookdev, usdAnimationJoel…"),
    Param("version", "publish", label="Version",
          doc="publish = the PUBLISH-tagged version (else the latest) · latest · "
              "or one version, picked in the list"),
    Param("entity", "", kind="path", label="Asset / shot",
          doc="Empty = the graph's own asset or shot. Another one: its folder "
              "($ESCALE_PROJECT/03_production/…)"),
    Param("file", "", label="File",
          doc="Only when the publish holds several files: part of the name to pick"),
])
def import_publish(ctx):
    """Bring one published product into the graph: a USD layer (usdModeling,
    usdLookdev…) or an Alembic (abcAnimation…). Nothing is copied or changed —
    downstream nodes point at the published file."""
    entity = ctx.entity(ctx.params["entity"])
    product = ctx.params["product"].strip()
    info = pick_publish(ctx, entity, product, ctx.params["version"])
    path = pick_file(ctx, info, ctx.params["file"].strip())
    ctx.info(f"{entity.full_name} {product} {info.version.text}: {path.name}")
    return open_file(ctx, path, _sources(entity, product, info.version, path))


@node("import_file", "Import file", "Import", params=[
    Param("file", "", kind="path", required=True, label="File",
          doc="Any USD or Alembic file ($ESCALE_PROJECT/… or an absolute path)"),
])
def import_file(ctx):
    """Bring any USD or Alembic file into the graph — for what is not (yet)
    an ESCALE publish. Prefer Import publish: it follows versions."""
    root = ctx.cooker.project.root if ctx.cooker.project else Path.cwd()
    path = paths.expand(ctx.params["file"], root)
    if not path.is_file():
        ctx.fail(f"no such file: {path}")
    return open_file(ctx, path, ({"file": path.name},))


@node("import_textures", "Import textures", "Import", params=[
    Param("version", "publish", label="Version",
          doc="publish = the texture set tagged PUBLISH on the Export page (else the "
              "latest) · latest · a texture folder: v0003"),
    Param("resolution", "", label="Resolution",
          doc="4K, 2K, 1K… Empty = the largest of each map"),
    Param("entity", "", kind="path", label="Asset",
          doc="Empty = the graph's own asset"),
])
def import_textures(ctx):
    """Pack the asset's texture folder into a Texture Array: one entry per
    map token (DIFF, NRM, ISO_eyes…) on the prim /<asset>/mtl/textures, each
    holding its file (UDIMs as <UDIM>) and its colour space. Lookdev then
    asks for [DIFF] instead of a path, and a new texture version only
    changes this array. Which set: the one tagged PUBLISH first, else the
    latest — the rule of every import."""
    entity = ctx.entity(ctx.params["entity"])
    version = (ctx.params["version"] or "publish").strip()
    try:
        array = core_textures.texture_array(entity, version,
                                            ctx.params["resolution"].strip())
        if version.lower() == "publish" and not core_textures.published_name(entity):
            ctx.info(f"no PUBLISH tag on a texture set: using the latest, {array.version}")
    except core_textures.TextureError as exc:
        ctx.fail(str(exc))
    for w in array.warnings:
        ctx.warn(w)
    layer = ctx.new_layer()
    root = Sdf.Path("/" + entity.full_name)
    _def(layer, root, "Xform")
    _def(layer, root.AppendChild("mtl"), "Scope")
    prim = _def(layer, root.AppendChild("mtl").AppendChild("textures"), "Scope")
    prim.customData = {"escale": {"textureVersion": array.version,
                                  "textureTokens": " ".join(array.tokens)}}
    prim.documentation = "Texture Array — " + ", ".join(array.tokens)
    for token, tex in array.maps.items():
        attr = Sdf.AttributeSpec(prim, f"texture:{token}", Sdf.ValueTypeNames.Asset)
        attr.default = Sdf.AssetPath(tex.pattern.as_posix())
        attr.SetInfo("colorSpace", tex.color_space)
        attr.customData = {"resolution": tex.resolution,
                           "udims": " ".join(str(u) for u in tex.udims)}
        attr.documentation = tex.label
    layer.defaultPrim = entity.full_name
    ctx.info(f"{array.version}: {len(array.maps)} map(s) — {', '.join(array.tokens)}")
    return LayerValue(layer, ctx.name,
                      sources=({"entity": entity.full_name, "textures": array.version},))


# -- Package ------------------------------------------------------------------

def _root_check(ctx, value: LayerValue, root: str, port: str) -> None:
    stage = _composed(ctx, value)
    if stage is None:
        return
    if not stage.GetPrimAtPath("/" + root):
        roots = ", ".join(p.GetPath().pathString for p in stage.GetPseudoRoot().GetChildren())
        ctx.warn(f"{port}: no /{root} in it (its top prims: {roots or 'none'}) — "
                 f"a Move prim node can rename it")


@node("asset_package", "Asset package", "Package", inputs=[
    Port("model", "Model", required=True, doc="usdModeling — the base everything sits on"),
    Port("lookdev", "Lookdev", doc="usdLookdev — materials and their bindings"),
    Port("textures", "Textures", doc="Import textures — the Texture Array"),
    Port("fur", "Fur", multi=True, doc="usdStaticFur, usdStaticFurLookdev…"),
    Port("overrides", "Overrides", multi=True, doc="Anything that must win over the rest"),
], params=[
    Param("entity", "", kind="path", label="Asset", doc="Empty = the graph's own asset"),
])
def asset_package(ctx):
    """Combine an asset's publishes into its usdAssetPackage: one file whose
    default prim is /<asset> (kind component). The publishes are sublayered,
    strongest first — overrides, lookdev, fur, textures, then the model —
    so lookdev joins modeling by sublayer, as THE PROTOCOL decides."""
    entity = ctx.entity(ctx.params["entity"])
    root = entity.full_name
    model = ctx.input("model")
    _root_check(ctx, model, root, "model")
    layer = ctx.new_layer()
    _stack(layer, ctx.inputs.get("overrides") or [])
    _stack(layer, [ctx.input("lookdev")])
    _stack(layer, ctx.inputs.get("fur") or [])
    _stack(layer, [ctx.input("textures"), model])
    spec = Sdf.CreatePrimInLayer(layer, Sdf.Path("/" + root))
    spec.specifier = Sdf.SpecifierOver
    spec.kind = Kind.Tokens.component
    spec.assetInfo = {"name": root}
    layer.defaultPrim = root
    _layer_data(layer, escaleName=root, escaleKind="assetPackage")
    return LayerValue(layer, ctx.name, sources=ctx.sources())


@node("asset_animation_package", "Asset animation package", "Package", inputs=[
    Port("package", "Asset package", required=True,
         doc="The asset's usdAssetPackage (an Import publish of it, or the Asset package node)"),
    Port("animation", "Animation", required=True,
         doc="usdAnimation<Chara> (Houdini) or abcAnimation<Chara> (Maya)"),
    Port("overrides", "Overrides", multi=True,
         doc="usdDynamicFur, usdCFX… — layered over the animation"),
], params=[
    Param("name", "", label="Character",
          doc="Its name in the shot (the <Chara> of the product). Empty = the asset's name"),
    Param("mode", "auto", kind="choice", choices=("auto", "sublayer", "reference"),
          label="Animation arc",
          doc="auto: sublayer a USD that has the asset's prims, else reference. "
              "Alembic is always referenced"),
    Param("source_prim", "", kind="prim", port="animation", label="Source prim",
          doc="Reference mode: the animation's top prim (e.g. /hero_GRP) — "
              "required for Alembic, which has no default prim"),
])
def asset_animation_package(ctx):
    """Put an asset's animation on its package — everything the asset needs
    in a shot, in one layer. The animation wins over the package (its moving
    points over the static model); its prims must follow the asset's
    hierarchy (/<asset>/geo/…) for that to land."""
    package = ctx.input("package")
    anim = ctx.input("animation")
    root = package.layer.defaultPrim
    if not root:
        ctx.fail("the asset package has no default prim — is it an Asset package?")
    mode = ctx.params["mode"]
    if anim.opaque:
        mode = "reference"
    elif mode == "auto":
        stage = _composed(ctx, anim)
        mode = "sublayer" if stage and stage.GetPrimAtPath("/" + root) else "reference"
        ctx.info(f"animation {'has' if mode == 'sublayer' else 'has no'} /{root}: {mode}")
    layer = ctx.new_layer()
    _stack(layer, ctx.inputs.get("overrides") or [])
    root_path = Sdf.Path("/" + root)
    if mode == "sublayer":
        _stack(layer, [anim, package])
    else:
        src = ctx.params["source_prim"].strip()
        if anim.opaque and not src:
            ctx.fail("an Alembic has no default prim: set 'source prim' to the character's "
                     "top group in it (e.g. /hero_GRP)")
        src_path = _prim_path(ctx, src, "source prim") if src else Sdf.Path()
        spec = _def(layer, root_path, "Xform")
        # both as references, the animation first = the stronger
        spec.referenceList.prependedItems.append(Sdf.Reference(anim.asset_path, src_path))
        spec.referenceList.prependedItems.append(Sdf.Reference(package.asset_path, root_path))
    spec = Sdf.CreatePrimInLayer(layer, root_path)
    spec.kind = Kind.Tokens.component
    layer.defaultPrim = root
    name = ctx.params["name"].strip() or root
    _layer_data(layer, escaleName=name, escaleKind="assetAnimationPackage")
    return LayerValue(layer, ctx.name, sources=ctx.sources())


def _place_assets(ctx, layer: Sdf.Layer, values, root: str) -> None:
    """Reference each asset package at ``<root>/<its name>``."""
    if not values:
        return
    base = _prim_path(ctx, root, "assets root")
    group = _def(layer, base, "Xform")
    group.kind = Kind.Tokens.group
    used: set[str] = set()
    for v in values:
        name = Tf.MakeValidIdentifier(v.name or v.node)
        if name in used:
            n = 2
            while f"{name}_{n}" in used:
                n += 1
            ctx.warn(f"two assets named {name}: the second is {name}_{n} — set the "
                     f"Character name on its Asset animation package")
            name = f"{name}_{n}"
        used.add(name)
        spec = _def(layer, base.AppendChild(name), "Xform")
        spec.referenceList.prependedItems.append(Sdf.Reference(v.asset_path))


_SHOT_PORTS = ("lighting", "fx", "cfx", "environment", "layout")


@node("shot_package", "Shot package", "Package", inputs=[
    Port("lighting", "Lighting", multi=True, doc="usdLayerLighting, usdLayerMasterLighting"),
    Port("fx", "FX", multi=True, doc="usdFX<name>…"),
    Port("cfx", "CFX", multi=True, doc="usdCFX…"),
    Port("environment", "Environment", multi=True,
         doc="usdLayerEnvironment, usdLayerMasterEnvironment"),
    Port("layout", "Layout", multi=True, doc="usdLayerMasterLayout"),
    Port("camera", "Camera", doc="usdCamera"),
    Port("assets", "Assets", multi=True,
         doc="Asset animation packages (or asset packages) — each referenced once"),
    Port("sequence", "Sequence", doc="The sequence package — shared context, at the bottom"),
], params=[
    Param("assets_root", "/assets", label="Assets under",
          doc="Where the assets go in the shot: /assets/<name>"),
    Param("entity", "", kind="path", label="Shot", doc="Empty = the graph's own shot"),
])
def shot_package(ctx):
    """Combine a shot's layers into its usdShotPackage. Sublayered strongest
    first: lighting, FX, CFX, environment, layout, camera — with the
    sequence package at the very bottom. Each asset is referenced at
    /assets/<name>, so the lighting layer can still override it."""
    entity = ctx.entity(ctx.params["entity"])
    layer = ctx.new_layer()
    for port in _SHOT_PORTS:
        _stack(layer, ctx.inputs.get(port) or [])
    _stack(layer, [ctx.input("camera"), ctx.input("sequence")])
    _place_assets(ctx, layer, ctx.inputs.get("assets") or [], ctx.params["assets_root"])
    _layer_data(layer, escaleName=entity.full_name, escaleKind="shotPackage")
    return LayerValue(layer, ctx.name, sources=ctx.sources())


@node("sequence_package", "Sequence package", "Package", inputs=[
    Port("layers", "Layers", multi=True,
         doc="What every shot of the sequence shares: environment, lighting rig…"),
    Port("assets", "Assets", multi=True, doc="Assets present in every shot"),
], params=[
    Param("assets_root", "/assets", label="Assets under", doc="As on the Shot package"),
])
def sequence_package(ctx):
    """The context every shot of a sequence shares. Write it as the
    usdShotPackage of the sequence's sqXXXX_sh0000 shot; each Shot package
    then takes it in its Sequence input, at the bottom of its stack."""
    layer = ctx.new_layer()
    _stack(layer, ctx.inputs.get("layers") or [])
    _place_assets(ctx, layer, ctx.inputs.get("assets") or [], ctx.params["assets_root"])
    _layer_data(layer, escaleKind="sequencePackage")
    return LayerValue(layer, ctx.name, sources=ctx.sources())


# -- Layer --------------------------------------------------------------------

@node("sublayer", "Sublayer", "Layer", inputs=[
    Port("layers", "Layers", multi=True, doc="Strongest first (optional when Files has some)"),
], params=[
    Param("files", [], kind="paths", label="Files",
          doc="USD files to stack, strongest first: Browse, or drop them on the node. "
              "For a publish prefer Import publish, which follows its versions"),
    Param("order", "files over inputs", kind="choice",
          choices=("files over inputs", "inputs over files"), label="Order",
          doc="Which wins when Files and wired layers say different things"),
])
def sublayer(ctx):
    """Stack layers: every opinion of the first wins over the second, and
    so on — the simplest way to combine departments working on the same
    prims. Like Houdini's Sublayer, it reads USD files straight from disk
    (Files) and/or stacks the layers wired into it."""
    root = ctx.cooker.project.root if ctx.cooker.project else Path.cwd()
    files = []
    for text in ctx.params["files"]:
        path = paths.expand(text, root)
        if not path.is_file():
            ctx.fail(f"no such file: {path}")
        if path.suffix.lower() not in USD_EXTENSIONS + OPAQUE_EXTENSIONS:
            ctx.fail(f"{path.name}: not a USD or Alembic file")
        files.append(open_file(ctx, path, ({"file": path.name},)))
    wired = ctx.inputs.get("layers") or []
    if not files and not wired:
        ctx.fail("nothing to stack: add a file in Files, or wire a layer in")
    layer = ctx.new_layer()
    _stack(layer, files + wired if ctx.params["order"] == "files over inputs" else wired + files)
    return LayerValue(layer, ctx.name,
                      sources=merge_sources(ctx.sources(), *(f.sources for f in files)))


@node("reference", "Reference", "Layer", inputs=[
    Port("stage", "Stage", doc="The layer to add it to (empty = a new one)"),
    Port("source", "Source", doc="What to bring in, when File is empty"),
], params=[
    Param("file", "", kind="path", label="File",
          doc="A USD or Alembic file to bring in: Browse, or drop it on the node. "
              "Empty = the layer wired into Source"),
    Param("prim", "", kind="prim", port="stage", required=True, label="At prim",
          doc="Where it lands: /assets/crate (a new prim, or an existing one)"),
    Param("source_prim", "", kind="prim", port="source", label="Source prim",
          doc="Its prim to take; empty = its default prim"),
    Param("arc", "reference", kind="choice", choices=("reference", "payload"), label="Arc",
          doc="payload = loaded only when asked: for heavy things"),
    Param("instanceable", False, kind="bool", label="Instanceable",
          doc="Many copies share one in memory (props, crowds)"),
])
def reference(ctx):
    """Bring a file or a layer in under a prim, as a reference (always
    loaded) or a payload (loaded on demand). Like Houdini's Reference, it
    reads a file straight from disk (File), or takes what is wired into
    Source. Use it to place things; use Sublayer to stack departments."""
    layer = ctx.edit(ctx.input("stage"))
    path = _prim_path(ctx, ctx.params["prim"], "at prim")
    src = ctx.params["source_prim"].strip()
    src_path = _prim_path(ctx, src, "source prim") if src else Sdf.Path()
    if ctx.params["file"].strip():
        root = ctx.cooker.project.root if ctx.cooker.project else Path.cwd()
        file = paths.expand(ctx.params["file"], root)
        if not file.is_file():
            ctx.fail(f"no such file: {file}")
        source = open_file(ctx, file, ({"file": file.name},))
        if ctx.input("source") is not None:
            ctx.warn("File is set: the layer wired into Source is ignored")
    else:
        source = ctx.input("source")
        if source is None:
            ctx.fail("nothing to bring in: set File, or wire a layer into Source")
    if source.opaque and not src:
        ctx.fail("an Alembic has no default prim: set 'source prim'")
    ctx.define_parents(layer, path)
    spec = _def(layer, path, "Xform")
    if ctx.params["arc"] == "payload":
        spec.payloadList.prependedItems.append(Sdf.Payload(source.asset_path, src_path))
    else:
        spec.referenceList.prependedItems.append(Sdf.Reference(source.asset_path, src_path))
    if ctx.params["instanceable"]:
        spec.instanceable = True
    return LayerValue(layer, ctx.name, sources=merge_sources(ctx.sources(), source.sources))


@node("merge", "Merge", "Layer", inputs=[
    Port("layers", "Layers", multi=True, required=True, doc="Strongest first"),
], params=[
    Param("style", "layers", kind="choice", choices=("layers", "flatten"), label="Merge style",
          doc="layers = each input stays its own layer, stacked (first strongest) · "
              "flatten = all of them become one layer (references stay references)"),
])
def merge(ctx):
    """Combine several branches of the graph into one, like Houdini's Merge:
    build prims from nothing in one branch (Create prim, Reference…), import
    in another, and merge them. The first input wins where they disagree."""
    layer = ctx.new_layer()
    _stack(layer, ctx.inputs.get("layers") or [])
    if ctx.params["style"] == "flatten":
        flat = UsdUtils.FlattenLayerStack(open_stage(layer))
        out = ctx.new_layer()
        out.TransferContent(flat)
        if flat.defaultPrim:
            out.defaultPrim = flat.defaultPrim
        layer = out
    return LayerValue(layer, ctx.name, sources=ctx.sources())


# -- Prim ---------------------------------------------------------------------

def _existing(ctx, layer: Sdf.Layer, text: str):
    stage = open_stage(layer)
    path = _prim_path(ctx, text)
    prim = stage.GetPrimAtPath(path)
    if not prim:
        ctx.fail(f"no prim at {path}")
    return stage, prim


@node("create_prim", "Create prim", "Prim", inputs=[
    Port("stage", "Stage", doc="Empty = a new layer"),
], params=[
    Param("path", "", kind="prim", port="stage", required=True, label="Prim path",
          doc="The prim to create: /assets, /lights/key… Pick starts from an existing one"),
    Param("type", "Xform", kind="choice", choices=PRIM_TYPES, label="Type",
          doc="Xform = can be moved · Scope = a plain folder"),
    Param("kind", "", kind="choice", choices=KINDS, label="Kind",
          doc="component = an asset · assembly = a set of assets · group = a folder of assets"),
    Param("purpose", "", kind="choice", choices=PURPOSES, label="Purpose",
          doc="render / proxy / guide — what shows in renders, the viewport, or never"),
], standalone=True)
def create_prim(ctx):
    """Create a prim (and the ones above it) — the folders of a hierarchy.
    It needs no input: build from nothing, then join it to the rest with a
    Merge (or wire a stage in to add the prim to it)."""
    layer = ctx.edit(ctx.input("stage"))
    path = _prim_path(ctx, ctx.params["path"])
    ctx.define_parents(layer, path)
    spec = _def(layer, path, ctx.params["type"])
    spec.typeName = ctx.params["type"]
    if ctx.params["kind"]:
        spec.kind = ctx.params["kind"]
    if ctx.params["purpose"]:
        attr = Sdf.AttributeSpec(spec, "purpose", Sdf.ValueTypeNames.Token,
                                 Sdf.VariabilityUniform)
        attr.default = ctx.params["purpose"]
    return LayerValue(layer, ctx.name, sources=ctx.sources())


@node("edit_prim", "Edit prim", "Prim", inputs=[
    Port("stage", "Stage", required=True),
], params=[
    Param("path", "", kind="prim", port="stage", required=True, label="Prim path",
          doc="The prim to change, e.g. /ADP_char_hero/geo/render — Pick lists the "
              "input's prims, or copy one from the scene graph"),
    Param("kind", KEEP, kind="choice", choices=(KEEP,) + KINDS, label="Kind"),
    Param("purpose", KEEP, kind="choice", choices=(KEEP,) + PURPOSES, label="Purpose"),
    Param("active", KEEP, kind="choice", choices=(KEEP, "on", "off"), label="Active",
          doc="off = the prim and everything under it disappear (without deleting)"),
    Param("instanceable", KEEP, kind="choice", choices=(KEEP, "on", "off"),
          label="Instanceable"),
])
def edit_prim(ctx):
    """Change an existing prim: its kind, its purpose, switch it off, make
    it instanceable. 'keep' leaves a field as it is. The files it came from
    are never touched — the change is an opinion on top."""
    layer = ctx.edit(ctx.input("stage"))
    stage, prim = _existing(ctx, layer, ctx.params["path"])
    p = ctx.params
    if p["kind"] != KEEP:
        Usd.ModelAPI(prim).SetKind(p["kind"])
    if p["purpose"] != KEEP:
        img = UsdGeom.Imageable(prim)
        if not img:
            ctx.warn(f"{prim.GetPath()} is a {prim.GetTypeName() or 'typeless prim'}: "
                     f"purpose only applies to geometry and Xforms")
        else:
            img.CreatePurposeAttr().Set(p["purpose"] or UsdGeom.Tokens.default_)
    if p["instanceable"] != KEEP:
        prim.SetInstanceable(p["instanceable"] == "on")
    if p["active"] != KEEP:
        prim.SetActive(p["active"] == "on")
    return LayerValue(layer, ctx.name, sources=ctx.sources())


@node("move_prim", "Move prim", "Prim", inputs=[
    Port("stage", "Stage", required=True),
], params=[
    Param("path", "", kind="prim", port="stage", required=True, label="From",
          doc="The prim to move: /hero_GRP"),
    Param("to", "", kind="prim", port="stage", required=True, label="To",
          doc="Its new path (/ADP_char_hero), or an existing prim (see If To exists)"),
    Param("exists", "inside", kind="choice", choices=("inside", "merge"), label="If To exists",
          doc="inside = it goes under that prim (/geo + body = /geo/body) · "
              "merge = it is combined with that prim, whose own opinions win"),
])
def move_prim(ctx):
    """Rename or move a prim. The original stays in its file, switched off;
    the new path brings in all of it (children, bindings, kind) — the way
    that works in every USD, Houdini's and Maya's included. Moving onto a
    prim that already exists puts it inside that prim, or merges the two."""
    layer = ctx.edit(ctx.input("stage"))
    _move(ctx, layer, ctx.params["path"], ctx.params["to"], ctx.params["exists"])
    return LayerValue(layer, ctx.name, sources=ctx.sources())


def _move(ctx, layer: Sdf.Layer, src_text: str, dst_text: str, if_exists: str = "inside") -> Sdf.Path:
    """Move the prim at *src_text* to *dst_text* in *layer*: an internal
    reference at the new path, the original switched off. When the new path
    exists: ``inside`` puts it under that prim, ``merge`` references it onto
    that prim (whose own opinions win), ``fail`` refuses. Returns the path."""
    stage, prim = _existing(ctx, layer, src_text)
    src = prim.GetPath()
    dst_text = (dst_text or "").strip()
    dst = (Sdf.Path.absoluteRootPath.AppendChild(src.name) if dst_text == "/"
           else _prim_path(ctx, dst_text, "to"))
    merge_onto = False
    if stage.GetPrimAtPath(dst) and dst != src:
        if if_exists == "inside":
            dst = dst.AppendChild(src.name)
            if stage.GetPrimAtPath(dst):
                ctx.fail(f"{dst} already exists — move it under another name, or "
                         f"choose 'merge' in If To exists")
        elif if_exists == "merge":
            if src.HasPrefix(dst):
                ctx.fail(f"cannot merge {src} onto {dst}, which holds it")
            merge_onto = True
        else:
            ctx.fail(f"{dst} already exists")
    if dst == src or dst.HasPrefix(src):
        ctx.fail(f"cannot move {src} inside itself")
    if merge_onto:
        spec = Sdf.CreatePrimInLayer(layer, dst)
    else:
        type_name = prim.GetTypeName() or "Xform"
        ctx.define_parents(layer, dst)
        spec = _def(layer, dst, type_name)
        spec.typeName = type_name
    spec.referenceList.prependedItems.append(Sdf.Reference("", src))
    spec.active = True                  # the reference carries src's "off" below
    old = Sdf.CreatePrimInLayer(layer, src)
    old.active = False
    if layer.defaultPrim == src.name and src.IsRootPrimPath():
        layer.defaultPrim = dst.name if dst.IsRootPrimPath() else layer.defaultPrim
    return dst


EDIT_OPS = ("create", "rename", "move", "remove")


@node("stage_manager", "Stage manager", "Prim", inputs=[
    Port("stage", "Stage", doc="Empty = start from nothing"),
], params=[
    Param("edits", [], kind="edits", label="Edits",
          doc="Right-click a prim in the tree: rename, move, remove, new prim inside; "
              "drag a prim onto another to put it inside. Applied in order"),
])
def stage_manager(ctx):
    """Restructure the scene by hand, like Houdini's Stage Manager: rename,
    move, remove (switch off) and create prims from a tree, in one node.
    Every edit is an opinion on top — the files it came from are untouched."""
    layer = ctx.edit(ctx.input("stage"))
    for i, edit in enumerate(ctx.params["edits"], 1):
        op, path = edit.get("op", ""), edit.get("path", "")
        try:
            if op == "remove":
                _existing(ctx, layer, path)
                Sdf.CreatePrimInLayer(layer, Sdf.Path(path)).active = False
            elif op == "rename":
                name = edit.get("to", "").strip()
                if not Tf.IsValidIdentifier(name):
                    ctx.fail(f"{name!r} is not a valid prim name (letters, digits, _)")
                target = Sdf.Path(path).GetParentPath().AppendChild(name)
                _move(ctx, layer, path, target.pathString, "fail")
            elif op == "move":
                _move(ctx, layer, path, edit.get("to", ""), "inside")
            elif op == "create":
                p = _prim_path(ctx, path)
                if open_stage(layer).GetPrimAtPath(p):
                    ctx.fail(f"{p} already exists")
                ctx.define_parents(layer, p)
                _def(layer, p, edit.get("type") or "Xform")
            else:
                ctx.fail(f"unknown edit {op!r}")
        except CookError as exc:
            ctx.fail(f"edit {i} ({op} {path}): {exc.text}")
    return LayerValue(layer, ctx.name, sources=ctx.sources())


# -- Output -------------------------------------------------------------------

def default_package(entity) -> str:
    """What a Write publishes when its Product is empty: the entity's
    package — usdAssetPackage for an asset, usdShotPackage for a shot."""
    return "usdAssetPackage" if is_asset(entity) else "usdShotPackage"


@node("write", "Write", "Output", inputs=[
    Port("layer", "Layer", required=True),
], params=[
    Param("mode", "publish", kind="choice", choices=("publish", "file"), label="Write as",
          doc="publish = the next version of a product, like any ESCALE publish · "
              "file = a file you name"),
    Param("product", "", label="Product",
          doc="Empty = usdAssetPackage (usdShotPackage for a shot). Or another: "
              "usdAssetAnimationPackageJoel…"),
    Param("bump", "minor", kind="choice", choices=("minor", "major"), label="Step"),
    Param("comment", "", label="Comment"),
    Param("entity", "", kind="path", label="Asset / shot", doc="Empty = the graph's own"),
    Param("file", "", kind="path", label="File", doc="File mode: where to write"),
    Param("format", "usda", kind="choice", choices=("usda", "usdc"), label="Encoding",
          doc="usda = text, small packages you can read · usdc = binary, heavy data"),
    Param("up_axis", "Y", kind="choice", choices=("Y", "Z"), label="Up axis",
          doc="Y for Houdini and Maya"),
    Param("meters_per_unit", 1.0, kind="float", label="Meters per unit",
          doc="1 = meters (Houdini) · 0.01 = centimeters (Maya's default); "
              "both apps convert on load when this is right"),
], retired=("overwrite",))
def write(ctx):
    """Save the layer. Cooking a Write only plans it (file and version are
    shown); Write in the app — or `derive write` — saves it. Every path in
    the file is written relative to it, so the package works from any drive
    and any machine. Layers made in the graph that nothing else writes are
    saved next to it as small extra files. Publish mode never replaces
    anything (each Write is a new version); file mode replaces the file."""
    p = ctx.params
    value = ctx.input("layer")
    layer = ctx.edit(value)
    stage = open_stage(layer)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y if p["up_axis"] == "Y" else UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, float(p["meters_per_unit"]))
    if not layer.defaultPrim:
        roots = [c for c in stage.GetPseudoRoot().GetChildren() if c.IsActive()]
        if len(roots) == 1:               # one top prim: that is what a reference takes
            layer.defaultPrim = roots[0].GetName()
    data = dict((value.layer.customLayerData or {}))
    data.update(layer.customLayerData or {})
    data["escaleSources"] = Vt.StringArray([" ".join(str(s[k]) for k in ("entity", "product", "version", "file",
                                                          "textures") if k in s)
                             for s in ctx.sources()])
    layer.customLayerData = data
    if p["mode"] == "file":
        if not p["file"].strip():
            ctx.fail("file mode: set 'file'")
        root = ctx.cooker.project.root if ctx.cooker.project else Path.cwd()
        target = paths.expand(p["file"], root)
        if target.suffix.lower() not in USD_EXTENSIONS:
            ctx.fail(f"{target.name}: a USD file name (.usd, .usda, .usdc)")
        if target.exists():
            ctx.info(f"{target.name} exists — Write replaces it")
        plan = WritePlan(ctx.name, layer, target, "file", p["format"], sources=ctx.sources())
    else:
        entity = ctx.entity(p["entity"])
        product = p["product"].strip() or default_package(entity)
        ext = product_ext(product) or ".usd"
        if ext not in USD_EXTENSIONS:
            ctx.fail(f"{product} publishes {ext} files, not USD")
        version = next_version(entity, product, p["bump"])
        from escale.core import convention

        stem = convention.of(entity).export_stem(entity.full_name, product)
        name = publish_filename(f"{stem}{ext}", version.minor,
                                convention.of(entity).digits)
        target = version_dir(entity, product, version) / name
        plan = WritePlan(ctx.name, layer, target, "publish", p["format"], entity=entity,
                         product=product, version=version, bump=p["bump"],
                         comment=p["comment"], sources=ctx.sources())
        ctx.info(f"will publish {product} {version.text}: {name}")
    ctx.cooker.plans[ctx.name] = plan
    return LayerValue(layer, ctx.name, file=target, sources=ctx.sources())
