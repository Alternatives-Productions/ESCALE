"""Make the ESCALE nodes — run inside Houdini, by the user's own Houdini.

No ``.hda`` file ships with ESCALE: a binary made by one Houdini does not
suit every version or every license. Like the empty scenes
(``make_scene.py``), the nodes are built by the Houdini that will use them,
the first time it starts with the plugin on, and kept in ESCALE's cache
folder (``startup.hda_file``).

Every ESCALE node is named ``ESC_<what it does>`` and exists in geometry
(SOP) and in Solaris (LOP). Each is a locked subnet:

``ESC_import`` — reads a publish. The inside follows the *File* parameter:

    SOP   File / Alembic / USD Import, chosen by the file's extension,
          then: no polygon soups, unit scale
    LOP   Reference (under *Primitive path*), Sublayer, or a Volume for a
          .vdb; then: unit scale (all three), instanceable, load as class

``ESC_assetPackage`` / ``ESC_shotPackage`` — ``ESC_import`` with nothing to
browse: the same inside, but the node finds the package itself (the
``usdAssetPackage`` of the scene's own asset, the ``usdShotPackage`` of its
shot, or of the one picked in its menu) and follows the PUBLISH tag, the
latest or a chosen version. An asset comes in as a Reference, a shot as a
Sublayer. Their buttons call ``escale_houdini.packages``.

``ESC_write`` — writes what comes into it as a **publish**, at the right
place. The inside is one ROP per format, all writing to the *outfile*
parameter; ``escale_houdini.writer`` picks the one to run:

    SOP   USD Export / Alembic / FBX / Geometry (obj, bgeo.sc, ply)
    LOP   USD ROP (usd, usda, usdc)

Each node type is built on its own: one that fails in a Houdini leaves the
others in place (and says why in the console).

Houdini's own parameters are **not retyped here**: the Alembic options, the
Reference options and the whole Volume interface are *copied* from the
inside nodes at build time (``_promote``), so they are the ones of the
Houdini that builds the node, whatever its version. A parameter that
Houdini does not have is simply left out; if the richer interface cannot be
applied at all, the node falls back to its basic one and says so.

The buttons call ``escale_houdini.importer``. Change anything here → raise
``BUILD`` in ``__init__.py`` so every Houdini rebuilds its copy.
"""

from __future__ import annotations

from pathlib import Path

import hou

from . import NODE_VERSION

PREFIX = "ESC_"                   # every ESCALE node: ESC_import, ESC_write…
IMPORT_TYPE = f"{PREFIX}import::{NODE_VERSION}"
WRITE_TYPE = f"{PREFIX}write::{NODE_VERSION}"
IMPORT_LABEL = f"{PREFIX}import"
WRITE_LABEL = f"{PREFIX}write"
# the package nodes: {kind: (node type, label)} - kind is "asset" or "shot"
PACKAGE_NODES = {kind: (f"{PREFIX}{kind}Package::{NODE_VERSION}", f"{PREFIX}{kind}Package")
                 for kind in ("asset", "shot")}
ICON = "SOP_file"                 # the fallback when the ESCALE logo cannot be embedded
ICON_SIZE = 128
NOTES: list = []                  # what this Houdini could not do, said once after the build
SUBMENU = "ESCALE"

_WRITE_MODULE = '''\
def _writer():
    from escale_houdini import writer
    return writer


def write(kwargs):
    _writer().write(kwargs["node"])


def products(kwargs):
    return _writer().product_menu(kwargs["node"])


def entities(kwargs):
    return _writer().entity_menu(kwargs["node"])


def refresh(kwargs):
    _writer().refresh(kwargs["node"])
'''

_PACKAGE_MODULE = '''\
def _packages():
    from escale_houdini import packages
    return packages


def update(kwargs):
    _packages().update(kwargs["node"])


def refresh(kwargs):
    _packages().update(kwargs["node"], quiet=True)


def loaded(kwargs):
    _packages().loaded(kwargs["node"])


def entities(kwargs):
    return _packages().entity_menu(kwargs["node"])


def versions(kwargs):
    return _packages().version_menu(kwargs["node"])
'''

_ON_LOADED = '''\
try:
    kwargs["node"].hdaModule().loaded(kwargs)
except Exception:
    pass
'''

_ON_CREATED = '''\
try:
    kwargs["node"].hdaModule().refresh(kwargs)
except Exception:
    pass
'''

_MODULE = '''\
def _importer():
    from escale_houdini import importer
    return importer


def browse(kwargs):
    _importer().browse(kwargs["node"])


def update(kwargs):
    _importer().update(kwargs["node"])
'''

_TOOLS = '''\
<?xml version="1.0" encoding="UTF-8"?>
<shelfDocument>
  <tool name="$HDA_DEFAULT_TOOL" label="$HDA_LABEL" icon="$HDA_ICON">
    <toolMenuContext name="viewer">
      <contextNetType>{net}</contextNetType>
    </toolMenuContext>
    <toolMenuContext name="network">
      <contextOpType>$HDA_TABLE_AND_NAME</contextOpType>
    </toolMenuContext>
    <toolSubmenu>{submenu}</toolSubmenu>
    <script scriptType="python"><![CDATA[import {utils}
{utils}.genericTool(kwargs, '$HDA_NAME')]]></script>
  </tool>
</shelfDocument>
'''

# what the file is, from its extension: 0 other, 1 Alembic, 2 USD, 3 VDB
_FILE_KIND = ('if(strmatch("*.abc", tolower(chs("file"))), 1, '
              'if(strmatch("*.usd*", tolower(chs("file"))), 2, '
              'if(strmatch("*.vdb", tolower(chs("file"))), 3, 0)))')
# which loader the SOP uses: 3 = nothing chosen, 1 = Alembic, 2 = USD, 0 = File
_SOP_SWITCH = ('if(strlen(chs("../file"))==0, 3, '
               'if(ch("../filekind")==1, 1, if(ch("../filekind")==2, 2, 0)))')
_FILE_REF = '`chs("../file")`'
_PRIM_REF = '`chs("../primpath")`'

_ALEMBIC_OPTIONS = ("loadmode", "viewportlod", "frame", "fps", "objectPath",
                    "objectExclude", "addpath", "pathattrib", "addfile", "fileattrib")
_REFERENCE_OPTIONS = ("filerefprim1", "filerefprimpath1", "reftype", "primkind",
                      "parentprimtype", "timeoffset1", "timescale1")

_PREFIXES = ("abc_", "ref_", "vol_")       # the copied parameters, by inside node

# The small Python nodes read the importer's values through parameters of
# their own (added by ``_python_lop``), so Houdini knows when to recook them.
_SET_INSTANCEABLE = """\
node = hou.pwd()
prim = node.editableStage().GetPrimAtPath(node.evalParm("primpath"))
if prim and prim.IsValid():
    prim.SetInstanceable(True)
"""
_SET_CLASS = """\
from pxr import Sdf
node = hou.pwd()
prim = node.editableStage().GetPrimAtPath(node.evalParm("primpath"))
if prim and prim.IsValid():
    prim.SetSpecifier(Sdf.SpecifierClass)
"""
# Sublayer mode: there is no single primitive to scale, so every top
# primitive the file brings (the first transformable one down each branch)
# gets one scale, placed first so that positions are scaled too.
_SCALE_SUBLAYER = """\
from pxr import Gf, Sdf, UsdGeom
node = hou.pwd()
scale = node.evalParm("scale")
layer = Sdf.Layer.FindOrOpen(node.evalParm("file")) if node.evalParm("file") else None
stage = node.editableStage()

def apply(prim):
    if not prim or not prim.IsValid():
        return
    if not prim.IsA(UsdGeom.Xformable):
        for child in prim.GetChildren():
            apply(child)
        return
    xform = UsdGeom.Xformable(prim)
    ops = [op for op in xform.GetOrderedXformOps() if not op.GetOpName().endswith(":escaleUnit")]
    op = xform.AddScaleOp(UsdGeom.XformOp.PrecisionFloat, "escaleUnit")
    op.Set(Gf.Vec3f(scale, scale, scale))
    xform.SetXformOpOrder([op] + ops, xform.GetResetXformStack())

if layer is not None and scale != 1:
    for spec in layer.rootPrims:
        apply(stage.GetPrimAtPath(spec.path))
"""


def _note(text: str) -> None:
    if text not in NOTES:
        NOTES.append(text)


def _follow(node, names, text) -> bool:
    """Make the first parameter of *names* that this Houdini has follow a
    parameter of the importer (names changed between Houdini versions)."""
    for name in names:
        parm = node.parm(name)
        if parm is not None:
            parm.set(text)
            return True
    return False


def _expr(node, name, expression) -> bool:
    parm = node.parm(name)
    if parm is not None:
        parm.setExpression(expression)
    return parm is not None


def _make(parent, type_name: str, name: str):
    """A node of *type_name*, or None when this Houdini has no such node."""
    try:
        return parent.createNode(type_name, name)
    except hou.Error:
        _note(f"no '{type_name}' node in this Houdini: that option is left out")
        return None


def _bypass_unless(parent, name: str, straight, changed, expression: str):
    """A switch: *straight* while *expression* is 0, *changed* when it is 1."""
    switch = parent.createNode("switch", name)
    switch.setInput(0, straight)
    switch.setInput(1, changed)
    _expr(switch, "input", expression)
    return switch


# -- copying Houdini's own parameters onto the importer -----------------------

_SIMPLE = None


def _simple_types():
    global _SIMPLE
    if _SIMPLE is None:
        t = hou.parmTemplateType
        _SIMPLE = (t.Int, t.Float, t.String, t.Toggle, t.Menu)
    return _SIMPLE


def _promote_tuple(tup, prefix: str, hide_when: str):
    """Copy one parameter of an inside node: returns its template, renamed
    ``<prefix><name>``, and makes the inside parameter follow the copy."""
    template = tup.parmTemplate()
    if template.type() not in _simple_types() or template.isHidden():
        return None
    new_name = prefix + tup.name()
    template.setName(new_name)
    template.setJoinWithNext(False)
    for kind in (hou.parmCondType.DisableWhen, hou.parmCondType.HideWhen):
        try:
            template.setConditional(kind, "")       # they name inside parameters
        except hou.Error:
            pass
    if hide_when:
        template.setConditional(hou.parmCondType.HideWhen, hide_when)
    try:
        template.setScriptCallback("")
    except (hou.Error, AttributeError):
        pass
    is_string = template.type() == hou.parmTemplateType.String
    for parm in tup:
        suffix = parm.name()[len(tup.name()):]
        target = f"../{new_name}{suffix}"
        parm.deleteAllKeyframes()
        if is_string:
            parm.set(f'`chs("{target}")`')
        else:
            parm.setExpression(f'ch("{target}")')
    return template


def _unlink(tup) -> None:
    """Give an inside parameter back its own default (it followed a copy
    that will not exist)."""
    try:
        for parm in tup:
            parm.deleteAllKeyframes()
        tup.revertToDefaults()
    except hou.Error:
        pass


def _unlink_all(asset, definition) -> None:
    """The basic interface was kept: no inside parameter may go on following
    one of the copies (``../abc_…``, ``../ref_…``, ``../vol_…``)."""
    marks = tuple(f'"../{prefix}' for prefix in _PREFIXES)
    asset.allowEditingOfContents()
    for child in asset.children():
        for tup in child.parmTuples():
            texts = []
            for parm in tup:
                try:
                    texts.append(parm.expression())
                except hou.Error:
                    try:
                        texts.append(parm.unexpandedString())
                    except hou.Error:
                        pass
            if any(mark in text for text in texts for mark in marks):
                _unlink(tup)
    definition.updateFromNode(asset)


def _promote(node, names, prefix: str, hide_when: str = "") -> list:
    """Templates for the parameters *names* of *node* that this Houdini has."""
    out = []
    for name in names:
        tup = node.parmTuple(name)
        if tup is None:
            continue
        try:
            template = _promote_tuple(tup, prefix, hide_when)
        except hou.Error as exc:
            _note(f"{node.type().name()}.{name} not offered: {exc}")
            _unlink(tup)
            continue
        if template is not None:
            out.append(template)
    return out


def _promote_all(node, prefix: str, skip=(), hide_when: str = "") -> list:
    """Templates for every plain parameter of *node* (lists of repeated
    parameters — multiparms — aside), in the order of its own interface."""
    blocks = tuple(getattr(hou.folderType, n) for n in (
        "MultiparmBlock", "ScrollingMultiparmBlock", "TabbedMultiparmBlock")
        if hasattr(hou.folderType, n))
    names: list = []

    def walk(entries):
        for entry in entries:
            if entry.type() == hou.parmTemplateType.Folder:
                if entry.folderType() not in blocks:
                    walk(entry.parmTemplates())
            elif entry.name() not in skip:
                names.append(entry.name())

    walk(node.parmTemplateGroup().entries())
    return _promote(node, names, prefix, hide_when)


def _folder(name: str, label: str, templates: list, hide_when: str = ""):
    if not templates:
        return None
    folder = hou.FolderParmTemplate(name, label, parm_templates=templates,
                                    folder_type=hou.folderType.Simple)
    if hide_when:
        folder.setConditional(hou.parmCondType.HideWhen, hide_when)
    return folder


# -- the parameters -----------------------------------------------------------

def _common_parms() -> list:
    always_off = '{ file != "" } { file == "" }'      # a read-only line
    status = hou.StringParmTemplate(
        "status", "Imported", 1, default_value=("nothing yet - press Browse",),
        help="What this node reads now. Written by Browse and Update.")
    status.setConditional(hou.parmCondType.DisableWhen, always_off)
    return [
        hou.ButtonParmTemplate(
            "browse", "Browse ESCALE...", join_with_next=True,
            script_callback="hou.phm().browse(kwargs)",
            script_callback_language=hou.scriptLanguage.Python,
            help="Open the ESCALE browser and pick an asset or shot, a product "
                 "and a version."),
        hou.ButtonParmTemplate(
            "update", "Update",
            script_callback="hou.phm().update(kwargs)",
            script_callback_language=hou.scriptLanguage.Python,
            help="Look again for the version the rule points at (a new "
                 "PUBLISH tag, a newer version) and read it."),
        status,
        hou.SeparatorParmTemplate("sep_pick"),
        hou.StringParmTemplate(
            "entity", "Entity", 1,
            help="The asset or shot: its folder, from the project root."),
        hou.StringParmTemplate(
            "product", "Product", 1,
            help="The publish to read: usdModeling, abcModeling, usdAssetPackage..."),
        hou.StringParmTemplate(
            "version", "Version", 1, default_value=("publish",),
            menu_items=("publish", "latest"),
            menu_labels=("publish - the PUBLISH tag, else the latest", "latest"),
            menu_type=hou.menuType.StringReplace,
            help="publish, latest, or one exact version such as v02.003."),
    ] + _file_parms() + [hou.SeparatorParmTemplate("sep_opts")]


def _file_parms() -> list:
    """The two parameters the inside of every reading node follows."""
    return [
        hou.StringParmTemplate(
            "file", "File", 1, string_type=hou.stringParmType.FileReference,
            help="The file read. Filled by the node; $ESCALE_PROJECT is the "
                 "project folder."),
        hou.IntParmTemplate(
            "filekind", "File kind", 1, default_value=(0,),
            default_expression=(_FILE_KIND,),
            default_expression_language=(hou.scriptLanguage.Hscript,),
            is_hidden=True,
            help="0 other, 1 Alembic, 2 USD, 3 VDB - read from the file's extension."),
    ]


def _package_parms(kind: str) -> list:
    """The top of ESC_assetPackage / ESC_shotPackage: nothing to browse -
    the node finds the package by itself."""
    from . import library

    what = "asset" if kind == "asset" else "shot"
    refresh = dict(script_callback="hou.phm().refresh(kwargs)",
                   script_callback_language=hou.scriptLanguage.Python)
    always_off = '{ file != "" } { file == "" }'      # a read-only line
    status = hou.StringParmTemplate(
        "status", "Imported", 1, default_value=("looking for the package...",),
        help="What this node reads now.")
    status.setConditional(hou.parmCondType.DisableWhen, always_off)
    return [
        hou.ButtonParmTemplate(
            "update", "Update",
            script_callback="hou.phm().update(kwargs)",
            script_callback_language=hou.scriptLanguage.Python,
            help="Look again for the version the rule points at (a new "
                 "PUBLISH tag, a newer version) and read it."),
        status,
        hou.SeparatorParmTemplate("sep_pick"),
        hou.StringParmTemplate(
            "entity", what.capitalize(), 1,
            item_generator_script="hou.phm().entities(kwargs)",
            item_generator_script_language=hou.scriptLanguage.Python,
            menu_type=hou.menuType.StringReplace,
            help=f"The {what} whose package is read. Empty = the {what} this "
                 "scene belongs to (the scene's ESCALE context).", **refresh),
        hou.StringParmTemplate(
            "version", "Version", 1, default_value=("publish",),
            item_generator_script="hou.phm().versions(kwargs)",
            item_generator_script_language=hou.scriptLanguage.Python,
            menu_type=hou.menuType.StringReplace,
            help="publish (the version tagged PUBLISH, else the latest), "
                 "latest, or one exact version such as v02.003.", **refresh),
        hou.StringParmTemplate(
            "product", "Product", 1, default_value=(library.PACKAGE_PRODUCTS[kind],),
            help="The package's product name. Change it only if your project "
                 "names its packages differently.", **refresh),
        hou.ToggleParmTemplate(
            "autoupdate", "Update when the scene is opened", default_value=False,
            help="Off: the version only moves when you press Update. On: the "
                 "rule is asked again each time this scene is loaded."),
    ] + _file_parms() + [hou.SeparatorParmTemplate("sep_opts")]


def _scale_parm(disable_when: str = ""):
    scale = hou.FloatParmTemplate(
        "scale", "Unit Scale", 1, default_value=(1.0,), min=0.001, max=100.0,
        help="Scale applied to what is imported, to change units: 0.01 brings "
             "centimetres to metres, 100 the other way. 1 changes nothing. "
             "In Solaris' Sublayer mode it is set on every top primitive the "
             "file brings.")
    if disable_when:
        scale.setConditional(hou.parmCondType.DisableWhen, disable_when)
    return scale


def _group(templates: list):
    group = hou.ParmTemplateGroup()
    for template in templates:
        if template is not None:
            group.append(template)
    return group


def _sop_parms(extra: dict, head: list | None = None) -> list:
    return (_common_parms() if head is None else head) + [
        hou.ToggleParmTemplate(
            "unpack", "Unpack to polygons", default_value=True,
            help="Alembic and USD arrive packed; unpack them into editable geometry."),
        hou.ToggleParmTemplate(
            "nosoup", "No Polygon Soups", default_value=True,
            help="Turn polygon soups (what an unpacked Alembic gives) into "
                 "ordinary polygons, which every SOP can edit."),
        _scale_parm(),
        _folder("fd_alembic", "Alembic", extra.get("alembic", []), "{ filekind != 1 }"),
    ]


def _lop_parms(extra: dict, head: list | None = None, sublayer: bool = False) -> list:
    not_ref = "{ mode != reference filekind != 3 }"
    prim = hou.StringParmTemplate(
        "primpath", "Primitive path", 1, default_value=("/$OS",),
        help="Where the import lands in the scene graph, as on Houdini's "
             "Reference node. Browse fills it with /<asset name>.")
    prim.setConditional(hou.parmCondType.DisableWhen, not_ref)
    mode = hou.MenuParmTemplate(
        "mode", "Import as", ("reference", "sublayer"), ("Reference", "Sublayer"),
        default_value=1 if sublayer else 0,
        help="Reference: the file is brought under Primitive path (an asset). "
             "Sublayer: the file is stacked as a layer (a shot layer). "
             "A .vdb is always brought in as a volume, under Primitive path.")
    mode.setConditional(hou.parmCondType.DisableWhen, "{ filekind == 3 }")
    instanceable = hou.ToggleParmTemplate(
        "instanceable", "Make Instanceable", default_value=False,
        help="Mark the imported primitive instanceable: copies of it share "
             "one prototype (lighter scenes, no per-copy edits inside).")
    asclass = hou.ToggleParmTemplate(
        "asclass", "Load as Class (not shown in the viewer)", default_value=False,
        help="Bring the asset in as a class: it is in the scene graph, ready "
             "to be inherited or instanced, but is not drawn or rendered.")
    for template in (instanceable, asclass):
        template.setConditional(hou.parmCondType.DisableWhen, not_ref)
    return (_common_parms() if head is None else head) + [
        mode, prim, _scale_parm(), instanceable, asclass,
        _folder("fd_reference", "Reference", extra.get("reference", []),
                "{ mode != reference } { filekind == 3 }"),
        _folder("fd_volume", "Volume", extra.get("volume", []), "{ filekind != 3 }"),
    ]


# -- the insides --------------------------------------------------------------

def _soup_token(convert) -> str:
    """The *From Type* entry of the Convert node that means polygon soups."""
    parm = convert.parm("fromtype")
    if parm is None:
        return ""
    for token, label in zip(parm.menuItems(), parm.menuLabels()):
        if "soup" in label.lower() or "soup" in token.lower():
            return token
    return ""


def _sop_contents(sub) -> dict:
    for child in sub.children():
        child.destroy()
    file_sop = sub.createNode("file", "read_file")
    _follow(file_sop, ("file",), _FILE_REF)

    abc = sub.createNode("alembic", "read_alembic")
    _follow(abc, ("fileName",), _FILE_REF)
    abc_unpack = sub.createNode("unpack", "unpack_alembic")
    abc_unpack.setInput(0, abc)
    abc_pick = _bypass_unless(sub, "alembic_packed_or_not", abc, abc_unpack,
                              'ch("../unpack")')

    usd = sub.createNode("usdimport", "read_usd")
    _follow(usd, ("filepath1",), _FILE_REF)
    _expr(usd, "input_unpack", 'ch("../unpack")')
    geomtype = usd.parm("unpack_geomtype")
    if geomtype is not None:
        try:
            geomtype.set(1)                            # polygons
        except hou.Error:
            pass

    empty = sub.createNode("null", "nothing_chosen")
    pick = sub.createNode("switch", "by_file_type")
    for index, source in enumerate((file_sop, abc_pick, usd, empty)):
        pick.setInput(index, source)
    _expr(pick, "input", _SOP_SWITCH)
    last = pick

    convert = _make(sub, "convert", "soups_to_polygons")
    token = _soup_token(convert) if convert is not None else ""
    if token:
        convert.setInput(0, last)
        convert.parm("fromtype").set(token)
        last = _bypass_unless(sub, "soups_or_not", last, convert, 'ch("../nosoup")')
    else:
        if convert is not None:
            convert.destroy()
        _note("No Polygon Soups has no effect in this Houdini (Convert has no soup type)")

    xform = _make(sub, "xform", "unit_scale")
    if xform is not None and _expr(xform, "scale", 'ch("../scale")'):
        xform.setInput(0, last)
        last = _bypass_unless(sub, "scaled_or_not", last, xform, 'ch("../scale") != 1')

    out = sub.createNode("output", "output0")
    out.setInput(0, last)
    out.setDisplayFlag(True)
    out.setRenderFlag(True)
    sub.layoutChildren()
    return {"alembic": _promote(abc, _ALEMBIC_OPTIONS, "abc_")}


def _python_lop(sub, name: str, code: str, source, strings=(), floats=()):
    """A Python Script node running *code*. *strings* / *floats* name
    parameters of the importer the code reads: each is added to the node
    itself, following the importer's, so a change recooks the node."""
    node = _make(sub, "pythonscript", name)
    if node is None or node.parm("python") is None:
        return None
    try:
        for parm in strings:
            node.addSpareParmTuple(hou.StringParmTemplate(parm, parm, 1))
            node.parm(parm).set(f'`chs("../{parm}")`')
        for parm in floats:
            node.addSpareParmTuple(hou.FloatParmTemplate(parm, parm, 1, default_value=(1.0,)))
            node.parm(parm).setExpression(f'ch("../{parm}")')
    except hou.Error as exc:
        node.destroy()
        _note(f"{name}: not available in this Houdini ({exc})")
        return None
    node.parm("python").set(code)
    node.setInput(0, source)
    return node


def _lop_contents(sub) -> dict:
    for child in sub.children():
        child.destroy()
    extra: dict = {}
    source = sub.indirectInputs()[0]

    ref = sub.createNode("reference", "as_reference")
    ref.setInput(0, source)
    _follow(ref, ("filepath1",), _FILE_REF)
    if not _follow(ref, ("primpath1", "primpath"), _PRIM_REF):
        _note("the Reference node has no primitive path parameter this build knows")
    extra["reference"] = _promote(ref, _REFERENCE_OPTIONS, "ref_")
    placed = ref

    volume = _make(sub, "volume", "as_volume")
    if volume is not None:
        volume.setInput(0, source)
        file_parm = next((p for p in volume.parms()
                          if p.parmTemplate().type() == hou.parmTemplateType.String
                          and p.parmTemplate().stringType() == hou.stringParmType.FileReference),
                         None)
        prim_parm = next((p for p in volume.parms() if p.name() in ("primpath", "primpath1")),
                         None)
        if file_parm is None:
            volume.destroy()
            _note("the Volume node has no file parameter this build knows: "
                  "a .vdb is brought in as a reference")
        else:
            file_parm.set(_FILE_REF)
            skip = [file_parm.tuple().name()]
            if prim_parm is not None:
                prim_parm.set(_PRIM_REF)
                skip.append(prim_parm.tuple().name())
            extra["volume"] = _promote_all(volume, "vol_", skip)
            placed = sub.createNode("switch", "reference_or_volume")
            placed.setInput(0, ref)
            placed.setInput(1, volume)
            _expr(placed, "input", 'ch("../filekind") == 3')

    xform = _make(sub, "xform", "unit_scale")
    if xform is not None and _expr(xform, "scale", 'ch("../scale")') \
            and _follow(xform, ("primpattern",), _PRIM_REF):
        xform.setInput(0, placed)
        placed = _bypass_unless(sub, "scaled_or_not", placed, xform, 'ch("../scale") != 1')
    elif xform is not None:
        xform.destroy()
        _note("Unit Scale has no effect in Solaris in this Houdini")

    for name, code, toggle in (("make_instanceable", _SET_INSTANCEABLE, "instanceable"),
                               ("make_class", _SET_CLASS, "asclass")):
        node = _python_lop(sub, name, code, placed, strings=("primpath",))
        if node is not None:
            placed = _bypass_unless(sub, f"{toggle}_or_not", placed, node,
                                    f'ch("../{toggle}")')

    layer = sub.createNode("sublayer", "as_sublayer")
    layer.setInput(0, source)
    _follow(layer, ("filepath1",), _FILE_REF)
    scaled = _python_lop(sub, "unit_scale_sublayer", _SCALE_SUBLAYER, layer,
                         strings=("file",), floats=("scale",))
    if scaled is not None:
        layer = _bypass_unless(sub, "sublayer_scaled_or_not", layer, scaled,
                               'ch("../scale") != 1')
    else:
        _note("Unit Scale has no effect in Sublayer mode in this Houdini")

    empty = sub.createNode("null", "nothing_chosen")
    empty.setInput(0, source)

    pick = sub.createNode("switch", "by_mode")
    for index, node in enumerate((placed, layer, empty)):
        pick.setInput(index, node)
    _expr(pick, "input", 'if(strlen(chs("../file"))==0, 2, '
                         'if(ch("../filekind")==3, 0, ch("../mode")))')

    out = sub.createNode("output", "output0")
    out.setInput(0, pick)
    out.setDisplayFlag(True)
    sub.layoutChildren()
    return extra


# -- the build ----------------------------------------------------------------

def _logo_bytes():
    """ESCALE's logo as a small PNG (None when it cannot be read)."""
    try:
        import escale
        logo = Path(escale.__file__).resolve().parent / "gui" / "assets" / "logo.png"
        data = logo.read_bytes()
    except Exception:
        return None
    try:                                    # smaller, when Houdini's Qt is there
        from hutil.Qt import QtCore, QtGui
        image = QtGui.QImage.fromData(data)
        if not image.isNull():
            image = image.scaled(ICON_SIZE, ICON_SIZE, QtCore.Qt.KeepAspectRatio,
                                 QtCore.Qt.SmoothTransformation)
            buffer = QtCore.QBuffer()
            buffer.open(QtCore.QIODevice.WriteOnly)
            if image.save(buffer, "PNG"):
                data = bytes(buffer.data())
    except Exception:
        pass
    return data


def _set_icon(definition) -> None:
    """The ESCALE logo, kept inside the .hda so it shows on any machine."""
    data = _logo_bytes()
    if data:
        try:
            definition.addSection("IconImage", data)
            definition.setIcon(f"opdef:{definition.nodeType().nameWithCategory()}?IconImage")
            return
        except Exception as exc:
            _note(f"ESCALE icon not embedded ({type(exc).__name__}: {exc})")
    definition.setIcon(ICON)


# -- ESC_write -----------------------------------------------------------------

SOP_FORMATS = (("auto", "Automatic - from the product's name (usdModeling > usd)"),
               ("usd", "USD (.usd)"), ("abc", "Alembic (.abc)"), ("fbx", "FBX (.fbx)"),
               ("obj", "OBJ (.obj)"), ("bgeo.sc", "Houdini geometry (.bgeo.sc)"),
               ("ply", "PLY (.ply)"))
LOP_FORMATS = (("auto", "Automatic - USD (.usd)"), ("usd", "USD (.usd)"),
               ("usda", "USD text (.usda)"), ("usdc", "USD binary (.usdc)"))
# the inside node that writes each format (writer.py asks for it by name)
SOP_WRITERS = {"usd": "write_usd", "usda": "write_usd", "usdc": "write_usd",
               "abc": "write_alembic", "fbx": "write_fbx", "obj": "write_geometry",
               "bgeo.sc": "write_geometry", "bgeo": "write_geometry", "ply": "write_geometry"}
LOP_WRITERS = {"usd": "write_usd", "usda": "write_usd", "usdc": "write_usd"}
_OUT_REF = '`chs("../outfile")`'


def _write_parms(formats):
    always_off = '{ outfile != "" } { outfile == "" }'      # a read-only line
    status = hou.StringParmTemplate(
        "status", "Context", 1, default_value=("press Refresh",),
        help="The asset or shot this node writes for, and the version the next "
             "write gets.")
    status.setConditional(hou.parmCondType.DisableWhen, always_off)
    result = hou.StringParmTemplate(
        "result", "Last write", 1, string_type=hou.stringParmType.FileReference,
        help="The file written last. $ESCALE_PROJECT is the project folder.")
    result.setConditional(hou.parmCondType.DisableWhen, always_off)
    in_range = "{ trange != range }"
    f1 = hou.FloatParmTemplate(
        "f", "Start / End / Inc", 3, default_value=(1.0, 240.0, 1.0),
        default_expression=("$FSTART", "$FEND", ""),
        default_expression_language=(hou.scriptLanguage.Hscript,) * 3,
        naming_scheme=hou.parmNamingScheme.Base1)        # f1 f2 f3, like Houdini's own
    f1.setConditional(hou.parmCondType.DisableWhen, in_range)
    return [
        hou.ButtonParmTemplate(
            "write", "Write to ESCALE", join_with_next=True,
            script_callback="hou.phm().write(kwargs)",
            script_callback_language=hou.scriptLanguage.Python,
            help="Write what comes into this node as the next version of the "
                 "product, in the asset's or shot's export folder."),
        hou.ButtonParmTemplate(
            "refresh", "Refresh",
            script_callback="hou.phm().refresh(kwargs)",
            script_callback_language=hou.scriptLanguage.Python,
            help="Read the context again: which asset or shot, which version next."),
        status,
        hou.SeparatorParmTemplate("sep_what"),
        hou.StringParmTemplate(
            "entity", "Entity", 1,
            script_callback="hou.phm().refresh(kwargs)",
            script_callback_language=hou.scriptLanguage.Python,
            item_generator_script="hou.phm().entities(kwargs)",
            item_generator_script_language=hou.scriptLanguage.Python,
            menu_type=hou.menuType.StringReplace,
            help="The asset or shot written for. Empty = the one this scene "
                 "belongs to (the scene's ESCALE context)."),
        hou.StringParmTemplate(
            "product", "Product", 1,
            script_callback="hou.phm().refresh(kwargs)",
            script_callback_language=hou.scriptLanguage.Python,
            item_generator_script="hou.phm().products(kwargs)",
            item_generator_script_language=hou.scriptLanguage.Python,
            menu_type=hou.menuType.StringReplace,
            help="The publish to write: usdModeling, abcModeling, usdLookdev... "
                 "Pick one or type a new camelCase name."),
        hou.MenuParmTemplate(
            "format", "Format", tuple(t for t, _l in formats), tuple(l for _t, l in formats),
            default_value=0, help="The file format written."),
        hou.MenuParmTemplate(
            "step", "Version step", ("minor", "major"),
            ("Minor - the next file of the current take", "Major - a new take, a new folder"),
            default_value=0, script_callback="hou.phm().refresh(kwargs)",
            script_callback_language=hou.scriptLanguage.Python),
        hou.StringParmTemplate("comment", "Comment", 1,
                               help="What this version is. Kept with the publish."),
        hou.ToggleParmTemplate(
            "tag", "Tag as PUBLISH", default_value=False,
            help="Also mark this version as the one in use downstream."),
        hou.SeparatorParmTemplate("sep_range"),
        hou.MenuParmTemplate("trange", "Frames", ("current", "range"),
                             ("Current frame", "Frame range"), default_value=0),
        f1,
        hou.SeparatorParmTemplate("sep_result"),
        result,
        hou.StringParmTemplate("outfile", "Working file", 1, is_hidden=True,
                               help="Where the inside nodes write (set by Write)."),
    ]


def _range(node) -> None:
    """Make an inside output node follow the node's frame choice."""
    _expr(node, "trange", 'ch("../trange")')
    for name in ("f1", "f2", "f3"):
        _expr(node, name, f'ch("../{name}")')


def _write_sop_contents(sub) -> dict:
    for child in sub.children():
        child.destroy()
    source = sub.indirectInputs()[0]
    for type_name, name, parms in (
            ("usdexport", "write_usd", ("lopoutput", "sopoutput")),
            ("rop_alembic", "write_alembic", ("filename",)),
            ("rop_fbx", "write_fbx", ("sopoutput",)),
            ("rop_geometry", "write_geometry", ("sopoutput",))):
        node = _make(sub, type_name, name)
        if node is None:
            continue
        node.setInput(0, source)
        if not _follow(node, parms, _OUT_REF):
            _note(f"{type_name}: no output file parameter this build knows")
        _range(node)
    out = sub.createNode("output", "output0")
    out.setInput(0, source)                       # the node passes its input through
    out.setDisplayFlag(True)
    out.setRenderFlag(True)
    sub.layoutChildren()
    return {}


def _write_lop_contents(sub) -> dict:
    for child in sub.children():
        child.destroy()
    source = sub.indirectInputs()[0]
    node = _make(sub, "usd_rop", "write_usd")
    if node is not None:
        node.setInput(0, source)
        if not _follow(node, ("lopoutput",), _OUT_REF):
            _note("usd_rop: no output file parameter this build knows")
        _range(node)
    out = sub.createNode("output", "output0")
    out.setInput(0, source)
    out.setDisplayFlag(True)
    sub.layoutChildren()
    return {}


def _define(sub, path: Path, type_name: str, label_text: str, module: str, comment: str,
            parms, extra: dict, net: str, utils: str, min_inputs: int,
            max_inputs: int) -> None:
    asset = sub.createDigitalAsset(
        name=type_name, hda_file_name=path.as_posix(), description=label_text,
        min_num_inputs=min_inputs, max_num_inputs=max_inputs,
        ignore_external_references=True)
    definition = asset.type().definition()
    try:
        definition.setParmTemplateGroup(_group(parms(extra)))
    except hou.Error as exc:
        # the copied Houdini parameters did not fit: keep the basic interface
        _note(f"{label_text} ({net}): extra options left out ({exc})")
        definition.setParmTemplateGroup(_group(parms({})))
        try:
            _unlink_all(asset, definition)
        except hou.Error as exc2:
            _note(f"{label_text} ({net}): inside parameters not reset ({exc2})")
    definition.addSection("PythonModule", module)
    definition.setExtraFileOption("PythonModule/IsPython", True)
    if "def refresh(" in module:                 # say the context as soon as the node is put down
        try:
            definition.addSection("OnCreated", _ON_CREATED)
            definition.setExtraFileOption("OnCreated/IsPython", True)
        except hou.Error as exc:
            _note(f"{label_text} ({net}): no automatic refresh ({exc})")
    definition.addSection("Tools.shelf",
                          _TOOLS.format(net=net, utils=utils, submenu=SUBMENU))
    if "def loaded(" in module:                  # may follow its rule when a scene opens
        try:
            definition.addSection("OnLoaded", _ON_LOADED)
            definition.setExtraFileOption("OnLoaded/IsPython", True)
        except hou.Error as exc:
            _note(f"{label_text} ({net}): no update at scene load ({exc})")
    _set_icon(definition)
    definition.setComment(comment)


def build(path) -> Path:
    """Write the ESCALE nodes into the ``.hda`` file *path*. Each node type
    is built on its own: a failure is noted and the others are still made."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.stem + ".building.hda")
    if partial.exists():
        partial.unlink()
    obj = hou.node("/obj")
    if obj is None:
        raise RuntimeError("Houdini is not ready yet (/obj is missing)")
    del NOTES[:]
    import_note = "ESCALE - import a publish of the project"
    write_note = "ESCALE - write a publish at the right place"
    # (network, node type, label, button module, comment, contents, parameters,
    #  tab-menu context, tool helper, min inputs, max inputs)
    recipes = (
        ("sop", IMPORT_TYPE, IMPORT_LABEL, _MODULE, import_note, _sop_contents,
         _sop_parms, "SOP", "soptoolutils", 0, 0),
        ("lop", IMPORT_TYPE, IMPORT_LABEL, _MODULE, import_note, _lop_contents,
         _lop_parms, "LOP", "loptoolutils", 0, 1),
        ("sop", WRITE_TYPE, WRITE_LABEL, _WRITE_MODULE, write_note, _write_sop_contents,
         lambda extra: _write_parms(SOP_FORMATS), "SOP", "soptoolutils", 1, 1),
        ("lop", WRITE_TYPE, WRITE_LABEL, _WRITE_MODULE, write_note, _write_lop_contents,
         lambda extra: _write_parms(LOP_FORMATS), "LOP", "loptoolutils", 1, 1),
    )
    for kind, (type_name, label_text) in PACKAGE_NODES.items():
        note = f"ESCALE - the {kind} package, found by itself"
        recipes += (
            ("sop", type_name, label_text, _PACKAGE_MODULE, note, _sop_contents,
             lambda extra, k=kind: _sop_parms(extra, _package_parms(k)),
             "SOP", "soptoolutils", 0, 0),
            # an asset is referenced under its own primitive, a shot is a layer
            ("lop", type_name, label_text, _PACKAGE_MODULE, note, _lop_contents,
             lambda extra, k=kind: _lop_parms(extra, _package_parms(k), sublayer=k == "shot"),
             "LOP", "loptoolutils", 0, 1),
        )
    geo = lopnet = None
    made = 0
    try:
        with hou.undos.disabler():
            geo = obj.createNode("geo", "escale_build_sop")
            lopnet = obj.createNode("lopnet", "escale_build_lop")
            for (where, type_name, label_text, module, comment, contents, parms,
                 net, utils, min_in, max_in) in recipes:
                try:
                    parent = geo if where == "sop" else lopnet
                    sub = parent.createNode("subnet", label_text)
                    extra = contents(sub)
                    _define(sub, partial, type_name, label_text, module, comment, parms,
                            extra, net, utils, min_in, max_in)
                    made += 1
                except Exception as exc:        # one node must not cost the others
                    _note(f"{label_text} ({net}) not built - {type(exc).__name__}: {exc}")
    finally:
        for node in (geo, lopnet):
            if node is not None:
                try:
                    node.destroy()
                except Exception:
                    pass
        try:
            hou.hda.uninstallFile(partial.as_posix())
        except Exception:
            pass
    if not made or not partial.exists():
        raise RuntimeError("no ESCALE node could be built: " + "; ".join(NOTES))
    partial.replace(path)
    return path
