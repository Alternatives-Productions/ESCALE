"""THE PROTOCOL of a project, written out — the reference people read.

The naming convention is written here; the chapters that follow it on the
same page (the software files, the task statuses, the folder hierarchy)
come from ``protocol_doc.py``.

:func:`build` turns a project's convention (``core/convention.py``) into a
small document: chapters, each a list of blocks (a paragraph, a rule with
its pattern and a real example, a table, a list of examples, a place on
disk). Nothing in it is typed twice: the patterns, the examples, the
categories, the texture maps, the identifiers and the product types all
come from the code and from the project's own settings — so the page can
never say something ESCALE does not do, and a project that changed its
names reads **its** names.

The text is THE PROTOCOL's naming convention, kept up to date with what
ESCALE does. Two readers use the result: ``convention_html.py`` (the web
page) and the Settings page (the rules, with their *Change* buttons).

A block is a ``(kind, value)`` pair:

==========  ==============================================================
``p``       a paragraph (``code`` between backticks, ``**strong**``)
``rule``    a naming rule: ``key``, ``title``, ``pattern``, ``example``,
            ``state`` and ``why``, the ``words`` it is made of
``list``    bullet points
``table``   ``{"head": [...], "rows": [[...]], "mono": [columns]}``
``examples``  ``[(name, what it is), ...]``
``path``    where it lives on disk
``note``    a paragraph set apart
``tree``    a folder tree: ``{"caption", "rows": [(depth, name, what)]}``
==========  ==============================================================

Every chapter says which ``part`` of THE PROTOCOL it belongs to
(``protocol_doc.PARTS``): the readers group their lists of chapters by it.

A rule's ``state`` says whether it can be changed: ``editable``,
``locked`` (it could be, but names already carry it — ``why`` says so),
``fixed`` (part of how ESCALE works) or ``reference`` (a habit of the
studio that ESCALE does not check). No Qt here.
"""

from __future__ import annotations

from escale.core import convention as core_convention
from escale.core import media, naming, protocol_doc, textures
from escale.core.convention import TOKEN_MEANING, TOKEN_WORDS
# members, not the module: ``from escale.core import publish`` is a function
from escale.core.publish import (ASSET_PRODUCTS, SHOT_PRODUCTS, custom_products,
                                 product_ext)

STATE_TEXT = {
    "editable": "Can be changed",
    "locked": "Cannot be changed any more",
    "fixed": "Fixed in ESCALE",
    "reference": "Reference only",
}
WHERE_TO_EDIT = "ESCALE › Settings › Project › Naming convention"
# What the page is called: it holds the three parts of THE PROTOCOL.
TITLE = "Naming, statuses and folders"

CATEGORY_MEANING = {
    "char": ("Character", "Intended for rigging and animation"),
    "prop": ("Prop", "An object intended for rigging and animation"),
    "env": ("Environment", "An object not intended for rigging or animation"),
    "clus": ("Cluster", "A group of env assets kept together for convenience"),
    "lib": ("Library", "Bank assets (scans, kits, plant libraries)"),
}

def _words(tokens) -> list:
    return [(TOKEN_WORDS[t], TOKEN_MEANING[t]) for t in tokens]


def _folder(project, role: str, default: str) -> str:
    try:
        return project.folder(role)
    except Exception:
        return default


def build(project=None) -> dict:
    """The whole reference for *project* (THE PROTOCOL itself without one)."""
    conv = core_convention.of(project) if project is not None \
        else core_convention.Convention(abbreviation="ADP")      # a sample project
    prism = bool(getattr(project, "is_prism", False))
    locks = core_convention.locks(project) if project is not None else {}
    ex = conv.examples()
    config = getattr(project, "config", {}) or {}
    name = getattr(project, "name", "") or ""
    abbr = conv.abbreviation if project is not None else "ADP"
    camel = conv.case == "camel"

    def state(rule: str) -> tuple:
        if rule in locks:
            return "locked", locks[rule]
        return "editable", ""

    production = _folder(project, "production", "03_production")
    assets_dir = _folder(project, "assets", "assets")
    shots_dir = _folder(project, "shots", "shots")
    scenefiles = _folder(project, "scenefiles", "scenefiles")
    export = _folder(project, "export", "export")
    textures_dir = _folder(project, "textures", "textures")
    renders = _folder(project, "renders", "renders")
    pipeline = _folder(project, "pipeline", "00_pipeline")
    category_folders = config.get("asset_category_folders", {}) or {
        code: label.lower() for code, (label, _meaning) in CATEGORY_MEANING.items()}

    asset_state, asset_why = state("asset")
    shot_state, shot_why = state("shot")
    scene_state, scene_why = state("scene")
    export_state, export_why = state("export")
    names_state, names_why = state("names")
    version_state, version_why = state("version")
    render_state, render_why = state("render")
    major_d, minor_d = conv.digits
    counter_d = conv.counter_digits
    v = conv.version_text                         # v(1, 1) -> "v01.001"
    hashes = "v" + "#" * counter_d                # the counter, as a pattern
    minor_token = lambda n: f"_v{n:0{minor_d}d}"  # noqa: E731 - the end of a published file
    major_folder = lambda n: f"v{n:0{major_d}d}"  # noqa: E731
    asset_words = core_convention.human(conv.asset_template)
    step = conv.step
    seq_a, seq_b = conv.normalize_sequence(step), conv.normalize_sequence(2 * step)
    shot = lambda s, n: conv.shot_name(s, n)                    # noqa: E731

    split_words = ex["asset"].replace("spaceMarine", "space_marine").replace(
        "SpaceMarine", "Space_Marine")

    rules = {
        "names": {
            "key": "names", "title": "Names typed by people",
            "pattern": "camelCase" if camel else "letters and digits",
            "example": "spaceMarine" if camel else "SpaceMarine",
            "state": names_state, "why": names_why, "words": []},
        "asset": {
            "key": "asset", "title": "Asset name", "pattern": asset_words,
            "example": ex["asset"], "state": asset_state, "why": asset_why,
            "words": _words(core_convention.tokens_of(core_convention.tokenize(
                conv.asset_template, core_convention.ASSET_TOKENS)))},
        "shot": {
            "key": "shot", "title": "Shot name", "pattern": conv.shot_words(),
            "example": ex["shot"], "state": shot_state, "why": shot_why,
            "words": [("#" * int(conv.shot["padding"]),
                       f"a number on {conv.shot['padding']} digits")]},
        "scene": {
            "key": "scene", "title": "Scene file", "pattern": conv.scene_words(),
            "example": ex["scene"], "state": scene_state, "why": scene_why,
            "words": _words(core_convention.tokens_of(core_convention.tokenize(
                conv.scene_template, core_convention.SCENE_TOKENS)))
            + [(conv.version_words(), "the version, written by ESCALE"),
               ("ext", "the software's own extension")]},
        "export": {
            "key": "export", "title": "Exported file", "pattern": conv.export_words(),
            "example": ex["export"], "state": export_state, "why": export_why,
            "words": _words(core_convention.tokens_of(core_convention.tokenize(
                conv.export_template, core_convention.EXPORT_TOKENS)))
            + [("v" + "#" * minor_d, "the publish's minor number")]},
        "version": {
            "key": "version", "title": "Version", "pattern": conv.version_words(),
            "example": ex["version"], "state": version_state, "why": version_why, "words": [
                ("M" * major_d, f"major: a new take, on {major_d} digit"
                                f"{'s' if major_d != 1 else ''}"),
                ("m" * minor_d, f"minor: the everyday save, on {minor_d} digits"),
                (hashes, f"renders and media: one counter, on {counter_d} digits")]},
        "texture": {
            "key": "texture", "title": "Texture",
            "pattern": f"{asset_words}_res_TYPE_colorSpace[.UDIM].ext",
            "example": ex["texture"], "state": "fixed",
            "why": "The start follows the asset name; the end is the same in every project",
            "words": [("res", "resolution: 4K, 2K, 1K"),
                      ("TYPE", "the map, from the list below"),
                      ("colorSpace", "ACEScg, raw, sRGB…"),
                      ("UDIM", "the tile, when there are tiles")]},
        "material": {
            "key": "material", "title": "Material", "pattern": "assetName_matType_matName_MTL",
            "example": "spaceMarine_metal_blueArmor_MTL", "state": "reference",
            "why": "Written in your software; ESCALE does not check it", "words": [
                ("matType", "what the material is: metal, organic, glass, fabric"),
                ("matName", "what it is for: blueArmor, leaf"),
                ("MTL", "tells a material from a piece of geometry")]},
        "hda": {
            "key": "hda", "title": "Houdini digital asset",
            "pattern": "XXX_context_nameOfHDA.major.minor.hdanc",
            "example": f"{abbr}_sop_wheatTool.1.0.hdanc", "state": "reference",
            "why": "Written in Houdini; ESCALE does not check it", "words": [
                ("context", "the Houdini context: sop, lop, obj, dop, cop"),
                ("major.minor", "Houdini's own versioning: 2.0 breaks, 1.1 adds")]},
        "render": {
            "key": "render", "title": "Render", "pattern": conv.render_words(),
            "example": ex["render"], "state": render_state, "why": render_why,
            "words": _words(core_convention.tokens_of(core_convention.tokenize(
                conv.render_template, core_convention.RENDER_TOKENS)))
            + [("$F4", "the frame, written by the software that renders"),
               ("exr", "the image format")]},
    }
    if prism:
        for rule in rules.values():
            if rule["state"] in ("editable", "locked"):
                rule["state"], rule["why"] = "fixed", "This project follows Prism's naming"

    glance = [{"thing": rules[k]["title"], "pattern": rules[k]["pattern"],
               "example": rules[k]["example"], "state": rules[k]["state"], "anchor": anchor}
              for k, anchor in (("asset", "assets"), ("shot", "shots"), ("scene", "scenes"),
                                ("version", "versions"), ("export", "publishes"),
                                ("texture", "textures"), ("material", "materials"),
                                ("hda", "hdas"), ("render", "renders"))]

    # -- chapters ---------------------------------------------------------------------
    general = [
        ("p", "Every name follows the same handful of rules, from the first asset to the "
              "final render, so that any file can be understood — and found by a script — "
              "from its name alone."),
        ("rule", rules["names"]),
        ("list", [
            ("**camelCase** for the names you type: `spaceMarine`, `cityBlock`, `blueArmor`. "
             "Start lowercase; no space, no accent, no special character."
             if camel else
             "Names you type are **letters and digits** only: no space, no accent, no "
             "special character."),
            "**The parts of a name are kept apart**, and nothing splits the words inside "
            f"a part: `{ex['asset']}`, not `{split_words}`.",
            f"**The project abbreviation** is an uppercase code of 3 letters or more "
            f"(`{abbr}`). Letters only: no digit, no accent.",
            "**Numbers are padded with zeros** where they sort as text: sequences and "
            f"shots (`{ex['shot']}`), frames (`.1001.`), versions (`{ex['first']}`).",
            "**A version number is never typed by hand.** ESCALE and the software tools "
            "write it; you only say whether a save is a minor step or a new major take.",
            "**Names are chosen once.** Renaming an asset after work started means "
            "renaming every file that carries it: ESCALE never does it for you.",
        ]),
    ]

    category_rows = []
    for code in conv.categories:
        folder = str(category_folders.get(code, code))
        label, meaning = CATEGORY_MEANING.get(
            code, (folder[:1].upper() + folder[1:], "Added by this project"))
        category_rows.append([code, folder, label, meaning])
    assets = [
        ("rule", rules["asset"]),
        ("table", {"head": ["Code", "Folder", "Category", "Meaning"], "rows": category_rows,
                   "mono": [0, 1], "caption": "Categories"}),
        ("examples", [(ex["asset"], "an asset"),
                      (ex["variant"], "the same asset, LOD 1, geometry B")]),
        ("p", "**Variants.** The first character, `0` to `4`, is the **LOD**: `0` high-poly, "
              "`1` clean, `2` reduced, `3` highly reduced, `4` most reduced. The letter, "
              "`A` to `Z`, is the **geometry** variant. Material variants also run `A` to `Z`."),
        ("p", "**Sub-folders.** Assets can be filed in sub-folders of their category "
              "(`crowd/elite`), six levels at most. A sub-folder only places the asset on "
              "disk: the asset's name does not change, and stays unique in the project. A "
              "sub-folder cannot be named like an asset."),
        ("path", f"{production}/{assets_dir}/<category folder>/[sub-folders/]<asset name>/"),
    ]

    shots = [
        ("rule", rules["shot"]),
        ("list", [
            f"Sequences and shots are numbered **by {step}s**, which leaves room to slip a "
            "shot between two others without renumbering.",
            "A shot name always carries its sequence, so it is unique in the whole project.",
        ]),
        ("examples", [(shot(step, step), "first shot of the first sequence"),
                      (shot(step, 2 * step), "second shot"),
                      (shot(2 * step, step), "first shot of the second sequence")]),
        ("path", f"{production}/{shots_dir}/{seq_a}/{shot(step, step)}/"),
        ("note", f"`{seq_b}` is the next sequence."),
    ]

    scenes = [
        ("rule", rules["scene"]),
        ("list", [
            "The asset's or shot's full name comes as it is; the department and the task "
            "are written in lowercase in the file name.",
            "The version always closes the name. It is written by ESCALE: see *Versions*.",
            "Every department starts with a `main` task; add others when the work really "
            "splits. A department's folder is created when the department is.",
        ]),
        ("examples", [(ex["scene"], "an asset's scene"),
                      (conv.scene_filename(ex["shot"], "animation", "main",
                                           naming.Version(1, 1), ".hip"), "a shot's scene")]),
        ("path", f"<asset or shot>/{scenefiles}/<department>/<task>/"),
        ("p", "**Software files.** A task folder holds work files only, of the softwares "
              "listed in the chapter *Software files*. **A scene file put there by hand is "
              "renamed by the rule**, as the next version of the task, the next time "
              "ESCALE reads the folder; the name it came with is kept in its comment."),
    ]

    old_way = [f"`v0003` as `{v(3, 0)}`", f"the short-lived `v2.0.1` as `{v(2, 0)}`"]
    if (major_d, minor_d) != (naming.MAJOR_PAD, naming.MINOR_PAD):
        old_way.insert(0, f"THE PROTOCOL's `v01.004` as `{v(1, 4)}`")
    versions = [
        ("rule", rules["version"]),
        ("table", {"head": ["Part", "Moves when", "Example"], "mono": [2], "rows": [
            ["minor", "the everyday save: you keep working on the same thing",
             f"{v(1, 1)} → {v(1, 2)}"],
            ["major", "a new take: a restart, a different approach, a retake that changes "
                      "the base", f"{v(1, 2)} → {v(2, 1)}"]]}),
        ("list", [
            f"The first save of a task is `{v(1, 1)}`; a new major starts again at "
            f"`.{1:0{minor_d}d}`.",
            "**The version always closes the name**, whatever comes before it: it is how "
            "every tool finds it.",
            "Files numbered another way are still read: " + ", ".join(old_way)
            + ". The next save continues from there.",
            "**Publishes use the same major.minor**, spread over the folder and the file: "
            f"the folder is the major (`{major_folder(2)}/`), the end of each file its minor "
            f"(`{minor_token(3)}`). ESCALE shows it as `{v(2, 3)}`. Publishes are counted "
            "apart from work files.",
            f"**Renders and media keep one padded counter**, `{conv.counter_text(3)}`: they "
            "sort as text in file managers and on a farm.",
            "A project chooses the digits; the minor always has more digits than the "
            "major, which is how a version is told from a file number followed by a frame.",
        ]),
    ]

    def product_rows(table: dict) -> list:
        rows = []
        for product, spec in table.items():
            more = spec.get("suffix", "")
            rows.append([product + (f" + {more.strip('{}')}" if more else ""),
                         product_ext(product, spec) or spec.get("ext", ""),
                         str(spec.get("dept", "") or "the whole asset or shot")])
        return rows

    asset_products = dict(ASSET_PRODUCTS)
    shot_products = dict(SHOT_PRODUCTS)
    if project is not None:
        try:
            asset_products.update(custom_products(project, "asset"))
            shot_products.update(custom_products(project, "shot"))
        except Exception:
            pass
    publishes = [
        ("p", "A **publish** is the official output of a department: a copy of the files "
              "put where the next department picks them up, with its own version count."),
        ("path", f"<asset or shot>/{export}/<product type>/{major_folder(2)}/"
                 f"<name>{minor_token(3)}.ext"),
        ("rule", rules["export"]),
        ("list", [
            "**Every file is renamed when it is published**: it takes this name, whatever "
            "it was called on your disk. That is what makes a publish readable by "
            "everybody, and by a script.",
            "Several different files in one publish cannot share one name: the main one "
            f"takes it, each other keeps its own name after it (`{ex['asset']}_abcModeling_"
            f"body{minor_token(3)}.abc`).",
            "The name a file came with is kept in the publish's note.",
            "A frame number or a UDIM tile **stays last**, after the version, the way every "
            "software reads a sequence: `beauty.1001.exr` becomes "
            f"`beauty{minor_token(3)}.1001.exr`.",
        ]),
        ("p", "**LATEST and PUBLISH.** The highest version of a product is `LATEST`. "
              "`PUBLISH` is a tag set by hand on the version that is actually in use "
              "downstream — in a shot package or in the final USD package. Exporting does "
              "not set it; a person does, once the version is wired in."),
        ("table", {"head": ["Product type", "Format", "Department"],
                   "rows": product_rows(asset_products), "mono": [0, 1],
                   "caption": "Asset products"}),
        ("table", {"head": ["Product type", "Format", "Department"],
                   "rows": product_rows(shot_products), "mono": [0, 1],
                   "caption": "Shot products"}),
        ("note", "A project adds its own product types on the Export page (New product › "
                 "Custom): camelCase, the format first — `usdGroom`."),
    ]

    type_rows = [[code, what] for code, what in naming.TEXTURE_TYPES.items()]
    type_rows.append(["ISO_<name>", "Mask map for lookdev"])
    own_types = textures.project_texture_types(project) if project is not None else {}
    for code, what in own_types.items():
        type_rows.append([code, (what or "Added by this project")])
    texture_blocks = [
        ("rule", rules["texture"]),
        ("table", {"head": ["Code", "Map"], "rows": type_rows, "mono": [0],
                   "caption": "Maps"}),
        ("list", [
            f"Default resolution **4K**, {naming.MAX_TEXTURE_RESOLUTION}K at most; `2K`, "
            "`1K` where it does the job.",
            "Formats: " + " ".join(f"`{e}`" for e in naming.TEXTURE_EXTENSIONS)
            + ". 8-bit by default, **32-bit for "
            + ", ".join(f"`{t}`" for t in naming.HIGH_BIT_TEXTURE_TYPES) + "**.",
            "**Convert for the render engine when you can.** A renderer reads its own "
            "texture format faster than a raw `.exr` or `.tif`: `.tex` for RenderMan, "
            "`.rat` for Karma. Keep the `.exr` or `.tif` as the source, and convert it "
            "when that is doable.",
            "The UDIM tile sits between dots before the extension: `…_ACEScg.1001.tif`. A "
            "map without tiles has none.",
            "The **color space is in the name** (`ACEScg`, `raw`, `sRGB`), so tools can set "
            "it without asking.",
            "An asset variant comes right after the asset's name: `…_gun_1B_4K_DIFF_…`.",
            "A project adds its own maps when it needs them (`DIFF2`, `DIRT`): capital "
            "letters and digits, a letter first, 2 to 8 characters.",
        ]),
        ("examples", [(ex["texture"], "base color, first tile"),
                      (f"{ex['asset']}_2K_SPCR_raw.1001.tif", "specular roughness"),
                      (f"{ex['asset']}_4K_ISO_eyes_raw.exr", "a mask, no tiles")]),
        ("path", f"<asset>/{textures_dir}/v####/"),
        ("note", "A texture set is versioned as a whole. Files that are not named by the "
                 "rule are listed apart in the Library, which can rename them."),
        ("p", "**The set lookdev reads.** The sets also show on the Export page, as the "
              "product `textureSet`. They are not copied there: they stay in the textures "
              "folder. *Set as publish* on one of them tags it **PUBLISH**: lookdev then "
              "reads that set, whatever newer set is still being painted. With no tag, "
              "lookdev reads the latest."),
    ]

    materials = [
        ("rule", rules["material"]),
        ("list", [
            "With variants: `assetName_matType_matName_variantObjectVariantTexture_MTL`.",
            "`matType` says what the material is, `matName` what it is for.",
            "The `_MTL` ending is what lets a script tell a material from a piece of "
            "geometry.",
        ]),
        ("examples", [("spaceMarine_metal_blueArmor_MTL", ""), ("tree01_organic_leaf_MTL", "")]),
    ]

    hdas = [
        ("rule", rules["hda"]),
        ("list", [
            "Versioning follows Houdini's own: `2.0` is a breaking change, `1.1` a minor one.",
            f"Digital assets live in the project's `{pipeline}/HDA/` folder; ESCALE adds it "
            "to Houdini's search path, so every scene finds them.",
        ]),
        ("examples", [(f"{abbr}_sop_wheatTool.1.0.hdanc", ""),
                      (f"{abbr}_lop_folderGenerator.2.0.hdanc", "")]),
    ]

    families: dict = {}
    for ident, family in media.MEDIA_IDENTIFIERS.items():
        families.setdefault(family, []).append(ident)
    own_idents = media.custom_identifiers(project) if project is not None else []
    ident_rows = [[family, " ".join(f"`{i}`" for i in idents)]
                  for family, idents in families.items()]
    if own_idents:
        ident_rows.append(["This project", " ".join(f"`{i}`" for i in own_idents)])
    asset_render = conv.render_name(ex["asset"], "beauty", 3, frame="1001")
    render_blocks = [
        ("rule", rules["render"]),
        ("list", [
            "This is the name ESCALE gives when it is asked where a render goes (in "
            "Houdini: ESCALE › Copy Render Output Path). Frames you publish by hand on the "
            "Media page keep their own names.",
            "The project's abbreviation is not said twice: it is left out in front of an "
            f"asset, whose name already carries it (`{asset_render}`).",
            "The frame number and the extension always close the name.",
        ]),
        ("table", {"head": ["Family", "Identifiers"], "rows": ident_rows, "mono": [],
                   "caption": "Identifiers"}),
        ("list", [
            "`beauty` when there are no render layers; `char01`, `env01` (foreground), "
            "`env02` (middle), `env03` (background), `fx01`… one per layer; `denoise` for "
            "the denoised pass.",
            "A project adds its own identifiers on the Media page (New identifier › "
            "Custom): letters and digits, a letter first, no underscore.",
            f"Each new publish under an identifier opens the next `{hashes}` — one counter "
            "per identifier.",
        ]),
        ("path", f"<asset or shot>/{renders}/<identifier>/{hashes}/"),
        ("note", "Movies `.mov .mp4 .avi .mkv .webm` and images `.exr .png .jpg .jpeg .tif "
                 ".tiff` are listed; numbered frames are grouped as one render."),
    ]

    naming_chapters = [
        {"id": "general", "title": "General rules", "blocks": general},
        {"id": "assets", "title": "Assets", "blocks": assets},
        {"id": "shots", "title": "Shots", "blocks": shots},
        {"id": "scenes", "title": "Scene files", "blocks": scenes},
        {"id": "versions", "title": "Versions", "blocks": versions},
        {"id": "publishes", "title": "Publishes", "blocks": publishes},
        {"id": "textures", "title": "Textures", "blocks": texture_blocks},
        {"id": "materials", "title": "Materials", "blocks": materials},
        {"id": "hdas", "title": "HDAs", "blocks": hdas},
        {"id": "renders", "title": "Renders and media", "blocks": render_blocks},
    ]
    for chapter in naming_chapters:
        chapter["part"] = protocol_doc.PART_NAMING
    # the rest of THE PROTOCOL, from the code too: software files, statuses, folders
    chapters = naming_chapters + protocol_doc.chapters(
        project, {**ex, "shot_scene": conv.scene_filename(
            ex["shot"] or "shot", "animation", "main", naming.Version(1, 1), ".hip")},
        (major_d, counter_d))
    parts = [{"title": title, "chapters": [c["id"] for c in chapters if c["part"] == title]}
             for title in protocol_doc.PARTS]

    changed = [rule for rule in core_convention.RULES
               if conv.data[rule] != core_convention.DEFAULTS[rule]]
    titles = [rules[r]["title"] for r in changed]
    if conv.categories != list(naming.ASSET_CATEGORIES):
        titles.append("Asset categories")
    if prism:
        eyebrow, lead = "Prism project", (
            "This project follows Prism's own naming and folders. THE PROTOCOL is shown "
            "here for reference.")
    elif conv.is_protocol:
        eyebrow, lead = "THE PROTOCOL", (
            "How everything is named, tracked and filed, from the first asset to the "
            "final render — so that any file can be understood, and found by a script, "
            "from its name and its place alone.")
    else:
        eyebrow, lead = "THE PROTOCOL, adapted", (
            f"How everything is named, tracked and filed in {name or 'this project'}. "
            "This project changed some of THE PROTOCOL's naming rules; what you read here "
            "is what ESCALE writes and recognizes in this project.")
    return {
        "title": TITLE, "eyebrow": eyebrow, "lead": lead,
        "project": name, "abbreviation": abbr, "prism": prism,
        "protocol": conv.is_protocol, "changed": changed,
        "changed_titles": titles,
        "glance": glance, "chapters": chapters, "parts": parts, "rules": rules,
        "editing": editing(prism),
    }


def editing(prism: bool = False) -> dict:
    """The words said before a change — on the page, and in the dialog that
    opens before the first edit."""
    if prism:
        return {"title": "This project follows Prism",
                "lead": "Its names are Prism's own, so that Prism and ESCALE read the same "
                        "project. They are not changed from ESCALE.",
                "points": [], "where": ""}
    return {
        "title": "Changing the convention",
        "lead": "The names on this page are not a description: they are what ESCALE "
                "writes and what it recognizes. Changing a rule changes the software's "
                "behaviour, for everyone who opens the project.",
        "points": [
            ("New names only", "From the change on, ESCALE writes the new names. It never "
                               "renames what exists."),
            ("Names are chosen once", "The asset and shot patterns can change only while "
                                      "the project has no asset, no shot. After that they "
                                      "are locked."),
            ("Nothing saved is lost", "Scene files saved under an earlier pattern are "
                                      "still read and still count as versions."),
            ("Read back or refused", "A pattern is accepted only if ESCALE can read back "
                                     "the names it would write."),
            ("Everyone, every tool", "The convention is saved in the project: every artist, "
                                     "the Houdini nodes and DERIVE follow it at once."),
            ("Scripts of your own", "A script that reads names by itself does not follow: "
                                    "it has to be told."),
        ],
        "where": WHERE_TO_EDIT,
    }


def summary(project=None) -> str:
    """The convention in a few lines of plain text (the command line)."""
    doc = build(project)
    width = max(len(row["thing"]) for row in doc["glance"])
    # the names only: the statuses and the folders are read on the page
    lines = [f"Naming convention — {doc['project'] or 'THE PROTOCOL'}"
             + ("" if doc["protocol"] else "  (changed: " + ", ".join(doc["changed_titles"]) + ")")]
    for row in doc["glance"]:
        lines.append(f"  {row['thing']:<{width}}  {row['pattern']}")
        lines.append(f"  {'':<{width}}  e.g. {row['example']}")
    return "\n".join(lines)
