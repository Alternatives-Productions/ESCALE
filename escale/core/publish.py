"""Export/publish — copy product files into versioned Export subfolders.

A *product type* is a folder under the entity's export folder
(``export/usdModeling/``). Publishes are numbered like scene files,
``major.minor`` (see naming.Version): the **major** is a folder
(``export/usdModeling/v02/``) and the **minor** is the ``_v003`` at the end
of every file inside it — ``export/abcModeling/v02/hero_v003.abc`` reads
``v02.003``. A minor publish adds files to the current major folder; a major
publish opens a new folder and starts again at ``_v001``. Older publishes
(``v0003/`` folders, one publish each) read as ``v03.000``.

The catalog is THE PROTOCOL's two tables below (vault note *Publishes*),
extended per project by ``project_config.yaml`` → ``product_types`` (custom
types the studio adds from the Export page), and any folder already on disk
counts too — the folders are the database.
"""

from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from escale.core import entity as _entity
from escale.core.config import Config
from escale.core.exceptions import PublishError
from escale.core.naming import FIRST_VERSION, MAJOR_PAD, MINOR_PAD, Version

PRODUCT_TYPES_KEY = "product_types"      # project config: {"asset": {...}, "shot": {...}}
_PRODUCT_RE = re.compile(r"^[a-z][a-zA-Z0-9]*$")   # camelCase, like usdModeling
_PREFIX_RE = re.compile(r"^[a-z]+")                # the format word: usd, abc, bgeo…
# A product's format is implicit in its name — the lowercase word it starts
# with (usdModeling → .usd, abcLayout → .abc). The exceptions are spelled here.
FORMAT_EXTENSIONS: dict[str, str] = {
    "bgeo": ".bgeo.sc",
}

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Product type tables (design spec section 5.4; departments spelled as the
# config's defaults — lowercase)
# ---------------------------------------------------------------------------

# Asset product types
ASSET_PRODUCTS = {
    "usdModeling":          {"ext": ".usd",  "dept": "modeling",  "dcc": "houdini"},
    "abcModeling":          {"ext": ".abc",  "dept": "modeling",  "dcc": "maya"},
    "usdLookdev":           {"ext": ".usd",  "dept": "lookdev",  "dcc": "houdini"},
    "usdStaticFur":         {"ext": ".usd",  "dept": "fur",      "dcc": "houdini"},
    "usdStaticFurLookdev":  {"ext": ".usd",  "dept": "fur",      "dcc": "houdini"},
    "abcStaticFurGuide":    {"ext": ".abc",  "dept": "fur",      "dcc": "houdini"},
    "usdDynamicFur":        {"ext": ".usd",  "dept": "cfx",      "dcc": "houdini"},
    "maRigging":            {"ext": ".ma",   "dept": "rigging",  "dcc": "maya"},
    # the asset's package, built by DERIVE from the publishes above (no
    # department: it belongs to the asset as a whole)
    "usdAssetPackage":      {"ext": ".usd",  "dept": ""},
}

# Shot product types
SHOT_PRODUCTS = {
    "abcLayout":                 {"ext": ".abc",     "dept": "layout"},
    "abcMasterLayout":           {"ext": ".abc",     "dept": "layout"},
    "usdLayerMasterLayout":      {"ext": ".usd",     "dept": "layout"},
    "fbxCamera":                 {"ext": ".fbx",     "dept": "layout"},
    "abcCamera":                 {"ext": ".abc",     "dept": "layout"},
    "usdCamera":                 {"ext": ".usd",     "dept": "layout"},
    "abcAnimation":              {"ext": ".abc",     "dept": "animation",      "suffix": "{charaName}"},
    "usdAnimation":              {"ext": ".usd",     "dept": "animation",      "suffix": "{charaName}"},
    "abcMattePainting":          {"ext": ".abc",     "dept": "mattepainting"},
    "usdLayerMasterEnvironment": {"ext": ".usd",     "dept": "environment"},
    "usdLayerMasterLighting":    {"ext": ".usd",     "dept": "lighting"},
    "bgeoFX":                    {"ext": ".bgeo.sc", "dept": "fx",             "suffix": "{fxName}"},
    "usdFX":                     {"ext": ".usd",     "dept": "fx",             "suffix": "{fxName}"},
    "usdLayerEnvironment":       {"ext": ".usd",     "dept": "environment"},
    "usdLayerLighting":          {"ext": ".usd",     "dept": "lighting"},
    "usdCFX":                    {"ext": ".usd",     "dept": "cfx",            "suffix": "{type}{chara}"},
    # the shot's package, built by DERIVE (in sqXXXX_sh0000: the sequence's)
    "usdShotPackage":            {"ext": ".usd",     "dept": ""},
}

# A major folder: today's ``v02`` or an older ``v0003`` — any padding.
_MAJOR_DIR_RE = re.compile(r"^v(\d+)$")
# The minor at the end of a published file: ``hero_v003.abc`` (one number;
# a two-number ``_v01.003`` is a scene version, not a publish minor).
_FILE_MINOR_RE = re.compile(r"_v(\d+)$")
# Any trailing version token to strip before renaming a source file:
# ``_v0001``, ``_v01.003``, ``_v2.0.1``.
_ANY_VERSION_RE = re.compile(r"_v\d+(?:\.\d+)*$")
# A frame or a UDIM tile at the very end of a name: ``.1001`` (three digits
# or more), or the token a software writes for it (``.<UDIM>``, ``.$F4``).
_FRAME_RE = re.compile(r"\.(?:\d{3,}|<UDIM>|<UVTILE>|\$F\d?)$")
# … which a scene version's minor is not: ``_v01.004`` is one version.
_SCENE_VERSION_RE = re.compile(rf"_v\d{{1,{MAJOR_PAD}}}\.\d{{{MINOR_PAD}}}$")
# The extension(s) of a file name: ``.abc``, ``.bgeo.sc`` — letters first,
# so a frame number (``.1001.exr``) is not taken for an extension.
_EXT_RE = re.compile(r"((?:\.[A-Za-z][A-Za-z0-9]{0,7})+)$")
_META_FILENAME = ".escale.yaml"
PUBLISHES_KEY = "publishes"        # sidecar of a major folder: {"v003": {...}}


PUBLISHED_KEY = "published"        # per-minor flag: the version in use downstream


@dataclass
class PublishInfo:
    product_type: str
    version: Version           # major.minor — ``v02.003``
    path: Path                 # the major folder the files live in
    files: list
    date: datetime
    comment: str = ""
    user: str = ""
    published: bool = False    # the PUBLISH tag: in a shot package / the final USD package
    main: Path | None = None   # the file to open when the publish is several files

    @property
    def main_files(self) -> list:
        """What stands for this publish when it is opened or dragged into a
        DCC: its main file when it has one (a DERIVE package and the small
        files it points at), else every file."""
        if self.main is not None:
            return [self.main]
        return main_files(self.files)


def main_files(files) -> list:
    """The file(s) a multi-file publish opens with, when the sidecar did not
    record one: a file whose name (version token aside) every other file's
    name starts with — ``hero_usdAssetPackage_v003.usd`` over
    ``hero_usdAssetPackage_textures_v003.usd``. Otherwise all of them."""
    files = list(files)
    if len(files) < 2:
        return files

    def base(f) -> str:
        stem, _ext = split_extension(Path(f).name)
        return _FILE_MINOR_RE.sub("", split_frame(stem)[0])

    for f in files:
        b = base(f) + "_"
        if all(base(o).startswith(b) for o in files if o is not f):
            return [f]
    return files


# Names the Export page uses for something that is not a folder of the
# export folder: no product may take them (``core/textures.py`` — the
# asset's texture sets stay in its textures folder and are listed as this).
RESERVED_PRODUCTS = {
    "textureSet": "it is the name of an asset's texture sets, which stay in its "
                  "textures folder and show on the Export page by themselves",
}


def _not_reserved(name: str) -> None:
    if name in RESERVED_PRODUCTS:
        raise PublishError(f"'{name}' cannot be a product: {RESERVED_PRODUCTS[name]}")


def _kind(entity) -> str:
    return "asset" if _entity.is_asset(entity) else "shot"


def custom_products(project, kind: str) -> dict:
    """The project's own product types for *kind* (``asset`` / ``shot``),
    from ``project_config.yaml`` → ``product_types``."""
    table = (project.config.get(PRODUCT_TYPES_KEY) or {}).get(kind) or {}
    return {str(k): dict(v) for k, v in table.items() if isinstance(v, dict)}


def products_for(entity) -> dict:
    """The product-type table for *entity*: THE PROTOCOL's table for its
    kind, plus the project's custom types (which may override a built-in)."""
    base = ASSET_PRODUCTS if _entity.is_asset(entity) else SHOT_PRODUCTS
    return {**base, **custom_products(entity.project, _kind(entity))}


def is_valid_product_name(name: str) -> bool:
    """camelCase, starting lowercase — ``usdModeling``, ``abcAnimation``."""
    return bool(_PRODUCT_RE.match(name or ""))


def product_ext(name: str, spec: dict | None = None) -> str:
    """The file format of a product: the catalog's ``ext`` when the spec
    has one, else the format word the name starts with — ``usdModeling`` →
    ``.usd``, ``abcLayout`` → ``.abc``, ``bgeoFX`` → ``.bgeo.sc``
    (`FORMAT_EXTENSIONS`). Empty for a name with no lowercase prefix."""
    ext = str((spec or {}).get("ext", "") or "").strip().lower()
    if ext:
        return ext if ext.startswith(".") else "." + ext
    m = _PREFIX_RE.match((name or "").strip())
    if not m:
        return ""
    word = m.group(0)
    return FORMAT_EXTENSIONS.get(word, "." + word)


def add_product_type(project, kind: str, name: str, dept: str = "",
                     ext: str | None = None) -> dict:
    """Register a custom product type for the project (saved to
    ``project_config.yaml``) and return its spec. *kind* is ``asset`` or
    ``shot``; *dept* the owning department (lowercase, as in the config).
    The format is implicit in the name (``usdGroom`` publishes ``.usd`` —
    `product_ext`), so *ext* is only for a name whose prefix is not its
    format (``.usdc`` for ``usdCache``); given, it is stored (dot added).
    Raises :class:`PublishError` on a bad name or a name the catalog
    already has."""
    name = (name or "").strip()
    if kind not in ("asset", "shot"):
        raise PublishError(f"Unknown entity kind '{kind}' (asset or shot)")
    if not is_valid_product_name(name):
        raise PublishError(
            f"Invalid product type '{name}': camelCase, start lowercase (usdModeling)")
    _not_reserved(name)
    base = ASSET_PRODUCTS if kind == "asset" else SHOT_PRODUCTS
    if name in base or name in custom_products(project, kind):
        raise PublishError(f"Product type '{name}' already exists")
    spec = {"dept": (dept or "").strip().lower()}
    ext = (ext or "").strip().lower()
    if ext:
        spec["ext"] = ext if ext.startswith(".") else "." + ext
    table = project.config.setdefault(PRODUCT_TYPES_KEY, {})
    if not isinstance(table, dict):
        table = {}
        project.config[PRODUCT_TYPES_KEY] = table
    table.setdefault(kind, {})[name] = spec
    project.save_config()
    log.info("product type added to %s (%s): %s %s", project.name, kind, name, spec)
    return spec


def list_products(entity) -> list[str]:
    """The product folders present on disk under the entity's export
    folder, empty ones included, sorted."""
    export_root = entity.export_path()
    if not export_root.is_dir():
        return []
    return sorted(d.name for d in export_root.iterdir()
                  if d.is_dir() and not d.name.startswith("."))


def product_names(entity) -> list[str]:
    """Everything *entity* can publish to: the catalog + the folders on disk."""
    return sorted(set(products_for(entity)) | set(list_products(entity)))


def suggest_products(entity, source_files) -> list[str]:
    """:func:`product_names` reordered for a set of files about to be
    published (the Export page's drag-and-drop): the types whose format
    (`product_ext` — the catalog's, else the name's prefix) matches one of
    the files (``.usd``, compound ``.bgeo.sc`` included) come first, then
    everything else — each part alphabetical."""
    table = products_for(entity)
    filenames = [Path(f).name.lower() for f in source_files]

    def matches(name: str) -> bool:
        ext = product_ext(name, table.get(name))
        return bool(ext) and any(fn.endswith(ext) for fn in filenames)

    names = product_names(entity)
    return [n for n in names if matches(n)] + [n for n in names if not matches(n)]


def create_product(entity, product_type: str) -> Path:
    """Create the empty product folder ``export/<product_type>/`` so it
    shows on the Export page before the first publish. Any camelCase name is
    accepted (the catalog is a guide, not a fence). Raises
    :class:`PublishError` on a bad name or an existing folder."""
    name = (product_type or "").strip()
    if _prism(entity):                           # Prism: free product names
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_\-]*$", name):
            raise PublishError(f"Invalid product name '{name}': letters, digits, - and _")
    elif not is_valid_product_name(name):
        raise PublishError(
            f"Invalid product type '{name}': camelCase, start lowercase (usdModeling)")
    _not_reserved(name)
    folder = _product_dir(entity, name)
    if folder.exists():
        raise PublishError(f"Product '{name}' already exists on {entity.full_name}")
    folder.mkdir(parents=True)
    log.info("product folder created: %s", folder)
    return folder


def _product_dir(entity, product_type: str) -> Path:
    """Return ``<entity>/Export/<product_type>``."""
    return entity.export_path() / product_type


def split_extension(filename: str) -> tuple[str, str]:
    """``hero_v0001.abc`` -> ``("hero_v0001", ".abc")``; compound extensions
    hold together (``debris.bgeo.sc`` -> ``.bgeo.sc``) while frame numbers do
    not (``beauty.1001.exr`` -> ``("beauty.1001", ".exr")``)."""
    m = _EXT_RE.search(filename)
    if not m or m.start() == 0:
        return filename, ""
    return filename[: m.start()], m.group(1)


def _scene_version_re(digits) -> "re.Pattern":
    """What a scene version looks like at the end of a name, for a project
    writing its versions on *digits* (major, minor)."""
    major, minor = digits
    return re.compile(rf"_v\d{{1,{int(major)}}}\.\d{{{int(minor)}}}$")


def split_frame(stem: str, digits=None) -> tuple[str, str]:
    """Cut the frame (or UDIM tile) off the end of a name without its
    extension: ``beauty.1001`` → ``("beauty", ".1001")``; ``("hero", "")``
    when there is none. A scene version (``hero_v01.004``) has no frame —
    in THE PROTOCOL's digits, and in the project's own (*digits*, when it
    writes its versions on others)."""
    if _SCENE_VERSION_RE.search(stem) or (
            digits and _scene_version_re(digits).search(stem)):
        return stem, ""
    m = _FRAME_RE.search(stem)
    return (stem[:m.start()], m.group(0)) if m else (stem, "")


def publish_filename(source_name: str, minor: int, digits=None) -> str:
    """The name a source file gets once published: its own name with any
    trailing version token replaced by the publish minor — ``_v003``.
    ``Char_Joel_Modeling_v0001.abc`` -> ``Char_Joel_Modeling_v003.abc``,
    ``hero_modeling_main_v01.004.hip`` -> ``hero_modeling_main_v003.hip``.

    A frame number or UDIM tile **stays last**, after the version, the way
    every software reads a sequence: ``beauty.1001.exr`` ->
    ``beauty_v003.1001.exr`` (so the whole range is ``beauty_v003.####.exr``)."""
    stem, ext = split_extension(source_name)
    stem, frame = split_frame(stem, digits)
    stem = _ANY_VERSION_RE.sub("", stem) or stem
    pad = int(digits[1]) if digits else MINOR_PAD     # *digits*: the project's (major, minor)
    return f"{stem}_v{int(minor):0{pad}d}{frame}{ext}"


def published_names(entity, product_type: str, sources, minor: int, main=None) -> list:
    """The name each of *sources* gets once published — **the project's
    naming convention decides, not the name the file came with**:

    - one file, or one sequence (frames, UDIM tiles), becomes
      ``<export name>_v003[.1001].ext`` — ``ADP_char_hero_usdModeling_v003.usd``
      in THE PROTOCOL, whatever it was called on the artist's disk;
    - several different files in one publish cannot share one name: the
      *main* one (when the publish has one) takes the export name, each
      other keeps its own name after it —
      ``ADP_char_hero_abcModeling_body_v003.abc``;
    - a file already named by the rule (what the Houdini write node and
      DERIVE hand over, a package's small files included) is left as it is.

    The version always closes the name, a frame or a tile after it. The
    names the files came with are kept in the publish's note (``sources``)."""
    conv = _convention(entity)
    digits = conv.digits
    stem = conv.export_stem(entity.full_name, product_type)
    sources = [Path(s) for s in sources]
    parts = []
    for source in sources:
        own, ext = split_extension(source.name)
        own, frame = split_frame(own, digits)
        own = _ANY_VERSION_RE.sub("", own) or own
        parts.append((own, frame, ext))
    different = {own for own, _frame, _ext in parts}
    main_own = None
    if main is not None and Path(main) in sources:
        main_own = parts[sources.index(Path(main))][0]
    names = []
    for own, frame, ext in parts:
        if own == stem or own.startswith(stem + "_"):
            named = own                              # already named by the rule
        elif len(different) == 1 or own == main_own:
            named = stem
        else:
            named = f"{stem}_{own}"
        names.append(f"{named}_v{int(minor):0{int(digits[1])}d}{frame}{ext}")
    return names


def file_minor(filename: str) -> int | None:
    """The minor a published file carries (``hero_v003.abc`` -> 3,
    ``beauty_v003.1001.exr`` -> 3), or ``None`` for a file with no
    ``_vNNN``. Publishes made before 2026-12-02 wrote the frame first
    (``beauty.1001_v003.exr``): still read."""
    stem, _ext = split_extension(filename)
    m = _FILE_MINOR_RE.search(stem) or _FILE_MINOR_RE.search(split_frame(stem)[0])
    return int(m.group(1)) if m else None


def _major_dirs(product_dir: Path) -> dict[int, Path]:
    """``{2: .../v02, 3: .../v0003}`` — every major folder of a product,
    whatever its padding."""
    if not product_dir.is_dir():
        return {}
    out: dict[int, Path] = {}
    for child in sorted(product_dir.iterdir(), key=lambda p: p.name):
        m = _MAJOR_DIR_RE.match(child.name)
        if child.is_dir() and m:
            out.setdefault(int(m.group(1)), child)
    return out


def _major_dir(product_dir: Path, major: int, pad: int = MAJOR_PAD) -> Path:
    """The folder of *major*: the existing one (an older ``v0003`` included)
    or the ``v02`` it would be created as (on the project's digits)."""
    return _major_dirs(product_dir).get(major) or product_dir / f"v{major:0{int(pad)}d}"


def _convention(entity):
    """The naming convention of the entity's project (``core/convention.py``)."""
    from escale.core import convention

    return convention.of(entity)


def version_dir(entity, product_type: str, version) -> Path:
    """The folder publish *version* of a product lives in (or will be
    created as): ``export/<product>/v02/`` — an older ``v0003/`` when that
    is the existing folder of the major."""
    return _major_dir(_product_dir(entity, product_type), _as_version(version).major,
                      _convention(entity).digits[0])


def latest_version(entity, product_type: str) -> Version | None:
    """The highest publish of a product, or ``None`` when there is none."""
    infos = list_publishes(entity, product_type)
    return infos[-1].version if infos else None


def next_version(entity, product_type: str, bump: str = "minor") -> Version:
    """The version the next publish gets: ``v01.001`` for a first publish,
    else the latest bumped on *bump* — ``minor`` (files added to the current
    major folder) or ``major`` (a new folder, back to ``_v001``)."""
    latest = latest_version(entity, product_type)
    if _prism(entity):
        from escale.core import prism
        return prism.FIRST_VERSION if latest is None else latest.bump(bump)
    return _convention(entity).version(
        FIRST_VERSION if latest is None else latest.bump(bump))


def publish(entity, product_type: str, source_files, comment: str = "",
            user: str = "", bump: str = "minor", main=None) -> PublishInfo:
    """Publish *source_files* as the next version of ``export/<product_type>/``.

    *bump* picks the step, like a scene save: ``minor`` (the default) puts the
    files into the current major folder; ``major`` opens the next folder
    (``v03/``) and starts it at ``_v001``. **The files are renamed on the
    way in**: the project's naming convention gives their name
    (:func:`published_names` — ``<entity>_<product>_v003.ext`` in THE
    PROTOCOL), whatever they were called. Every file of one publish carries
    the same minor. The publish counter is independent of scene versions. A sidecar in the major folder records
    comment, author, date and file list per minor.

    *main* (one of *source_files*) marks the file the publish opens with —
    the one dragged into a DCC — when the others only support it (a USD
    package and the layers it points at). It is recorded in the sidecar.

    Raises :class:`PublishError` if *product_type* is unknown for the entity,
    if no source files are provided, if *main* is not one of them, or if two
    sources would share one published name.
    """
    products = products_for(entity)
    if product_type not in products and not _product_dir(entity, product_type).is_dir():
        raise PublishError(
            f"Unknown product type '{product_type}' for this entity. "
            f"Valid types: {sorted(products)} — or create the product first"
        )

    sources = [Path(s) for s in source_files]
    if not sources:
        raise PublishError("No source files provided to publish")
    missing = [s for s in sources if not s.exists()]
    if missing:
        raise PublishError(f"Source file(s) not found: {missing}")

    if main is not None and Path(main) not in sources:
        raise PublishError(f"The main file {Path(main).name} is not one of the files to publish")
    product_dir = _product_dir(entity, product_type)
    version = next_version(entity, product_type, bump)
    if _prism(entity):
        return _publish_prism(entity, product_type, sources, version, comment, user, main)
    digits = _convention(entity).digits
    names = published_names(entity, product_type, sources, version.minor, main)
    if len(set(names)) != len(names):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise PublishError(
            f"Two source files would publish under the same name: {dupes}")
    version_dir = _major_dir(product_dir, version.major, digits[0])
    version_dir.mkdir(parents=True, exist_ok=True)

    copied: list[Path] = []
    for src, name in zip(sources, names):
        dest = version_dir / name
        shutil.copy2(src, dest)
        copied.append(dest)
    log.info("published %s %s for %s: %d file(s) -> %s",
             product_type, version.text, entity.full_name, len(copied), version_dir)

    date = datetime.now()
    meta = Config.get_entity_metadata(version_dir)
    publishes = meta.get(PUBLISHES_KEY)
    if not isinstance(publishes, dict):
        publishes = {}
    publishes[_minor_key(version.minor)] = {
        "comment": comment,
        "user": user,
        "date": date.isoformat(),
        "files": [f.name for f in copied],
        "sources": [s.name for s in sources],
    }
    main_path = None
    if main is not None:
        main_path = copied[sources.index(Path(main))]
        publishes[_minor_key(version.minor)]["main"] = main_path.name
    Config.set_entity_metadata(
        version_dir,
        {
            "product_type": product_type,
            "major": version.major,
            PUBLISHES_KEY: publishes,
        },
    )

    return PublishInfo(
        product_type=product_type,
        version=version,
        path=version_dir,
        files=copied,
        date=date,
        comment=comment,
        user=user,
        main=main_path,
    )


def _prism(entity) -> bool:
    return bool(getattr(getattr(entity, "project", None), "is_prism", False))


def _publish_prism(entity, product_type, sources, version, comment, user, main) -> PublishInfo:
    """A publish in a Prism project: one new ``v0003`` folder holding
    ``<entity>_<product>_v0003.ext`` (see ``core/prism.py``). ESCALE's
    sidecar records comment, author and date under minor ``0``."""
    from escale.core import prism

    version_dir, copied = prism.write_publish(entity, product_type, sources, version)
    version = prism.PrismVersion(version.major)
    date = datetime.now()
    entry = {"comment": comment, "user": user, "date": date.isoformat(),
             "files": [f.name for f in copied], "sources": [s.name for s in sources]}
    main_path = copied[sources.index(Path(main))] if main is not None else None
    if main_path is not None:
        entry["main"] = main_path.name
    Config.set_entity_metadata(version_dir, {
        "product_type": product_type, "major": version.major,
        PUBLISHES_KEY: {_minor_key(0): entry}})
    log.info("published %s %s for %s (Prism naming): %d file(s) -> %s",
             product_type, version.text, entity.full_name, len(copied), version_dir)
    return PublishInfo(product_type=product_type, version=version, path=version_dir,
                       files=copied, date=date, comment=comment, user=user, main=main_path)


def _minor_key(minor: int) -> str:
    """The sidecar key of a minor: ``v003``."""
    return f"v{int(minor):0{MINOR_PAD}d}"


def _minor_entry(meta: dict, minor: int) -> dict:
    """This minor's sidecar entry, else — for a folder published before
    minors existed (``v0003/`` with a top-level comment) — the folder's own
    note, else nothing."""
    if not isinstance(meta, dict):
        return {}
    publishes = meta.get(PUBLISHES_KEY)
    if isinstance(publishes, dict):
        entry = publishes.get(_minor_key(minor))
        if entry is None:
            for key, value in publishes.items():
                try:
                    if int(str(key).lstrip("vV")) == minor:
                        entry = value
                        break
                except ValueError:
                    continue
        return entry if isinstance(entry, dict) else {}
    return meta          # legacy: one publish per folder


def list_publishes(entity, product_type: str | None = None) -> list[PublishInfo]:
    """Return :class:`PublishInfo` for every publish, sorted by type then
    version. One entry per ``major.minor``: the files of a major folder are
    grouped by the ``_vNNN`` ending their names (a file with none is minor
    ``0`` — every file of an older ``v0003/`` publish reads ``v03.000``).

    With *product_type* given, only that product's publishes are returned.
    """
    export_root = entity.export_path()
    if not export_root.exists():
        return []

    if product_type is not None:
        product_dirs = [export_root / product_type] if (export_root / product_type).is_dir() else []
    else:
        product_dirs = [d for d in sorted(export_root.iterdir(), key=lambda p: p.name) if d.is_dir()]

    results: list[PublishInfo] = []
    conv = _convention(entity)               # its versions carry the project's digits
    if _prism(entity):
        results = _list_publishes_prism(product_dirs)
        product_dirs = []
    for product_dir in product_dirs:
        ptype = product_dir.name
        for major, version_dir in _major_dirs(product_dir).items():
            meta = Config.get_entity_metadata(version_dir)
            grouped: dict[int, list[Path]] = {}
            for f in sorted(version_dir.iterdir(), key=lambda p: p.name):
                if not f.is_file() or f.name == _META_FILENAME:
                    continue
                grouped.setdefault(file_minor(f.name) or 0, []).append(f)
            for minor, files in sorted(grouped.items()):
                entry = _minor_entry(meta, minor)
                main = next((f for f in files if f.name == entry.get("main")), None)
                results.append(
                    PublishInfo(
                        product_type=ptype,
                        version=conv.version(Version(major, minor)),
                        path=version_dir,
                        files=files,
                        date=_resolve_date(entry, version_dir, files),
                        comment=str(entry.get("comment", "") or ""),
                        user=str(entry.get("user", "") or ""),
                        published=bool(entry.get(PUBLISHED_KEY, False)),
                        main=main,
                    )
                )

    results.sort(key=lambda p: (p.product_type, p.version))
    return results


def _list_publishes_prism(product_dirs) -> list[PublishInfo]:
    """Prism's layout: every ``v0003`` folder of a product is one publish,
    all its files included. Comment / author come from ESCALE's sidecar,
    else from Prism's ``versioninfo`` file."""
    from escale.core import prism

    results: list[PublishInfo] = []
    for product_dir in product_dirs:
        for number, version_dir in prism.version_dirs(product_dir).items():
            files = prism.publish_files(version_dir)
            if not files:
                continue
            entry = _minor_entry(Config.get_entity_metadata(version_dir), 0)
            info = entry if (entry.get("date") or entry.get("comment") or entry.get("user")) \
                else prism._prism_info(version_dir)
            newest = datetime.fromtimestamp(max(f.stat().st_mtime for f in files))
            results.append(PublishInfo(
                product_type=product_dir.name, version=prism.PrismVersion(number),
                path=version_dir, files=files, date=prism.resolve_date(info, newest),
                comment=str(info.get("comment", "") or ""),
                user=str(info.get("user", "") or ""),
                published=bool(entry.get(PUBLISHED_KEY, False)),
                main=next((f for f in files if f.name == entry.get("main")), None)))
    return results


def find_publish(entity, product_type: str, version) -> PublishInfo | None:
    """The publish *version* (a Version, ``"v02.003"`` or a tuple) of a
    product, or ``None``."""
    version = _as_version(version)
    return next((p for p in list_publishes(entity, product_type)
                 if p.version == version), None)


def _as_version(version) -> Version:
    return Version(version) if isinstance(version, (tuple, list)) else Version.parse(version)


def set_published(entity, product_type: str, version, published: bool = True,
                  user: str = "") -> PublishInfo:
    """Set (or remove) the **PUBLISH** tag on one version — the one that sits
    in a shot package or in the final USD package, as opposed to the other
    versions of the product that were exported but are not in use. The tag
    lives in the major folder's sidecar under the minor (``published:
    true``, plus who set it and when); several versions of a product may
    carry it, and LATEST is unrelated. Raises :class:`PublishError` when
    the version does not exist."""
    info = find_publish(entity, product_type, version)
    if info is None:
        raise PublishError(
            f"No publish {_as_version(version).text} of {product_type} on {entity.full_name}")
    meta = Config.get_entity_metadata(info.path)
    publishes = meta.get(PUBLISHES_KEY)
    if not isinstance(publishes, dict):
        publishes = {}
    key = _minor_key(info.version.minor)
    entry = publishes.get(key)
    if not isinstance(entry, dict):
        # a folder published before minors existed: keep its note with the flag
        entry = {k: meta[k] for k in ("comment", "user", "date", "files")
                 if k in meta} if not publishes else {}
    entry[PUBLISHED_KEY] = bool(published)
    if published:
        entry["published_by"] = user
        entry["published_date"] = datetime.now().isoformat()
    else:
        entry.pop("published_by", None)
        entry.pop("published_date", None)
    publishes[key] = entry
    Config.set_entity_metadata(info.path, {PUBLISHES_KEY: publishes})
    log.info("%s %s %s: published=%s", entity.full_name, product_type,
             info.version.text, bool(published))
    info.published = bool(published)
    return info


def _resolve_date(meta: dict, version_dir: Path, files: list | None = None) -> datetime:
    """Prefer the sidecar ISO date; fall back to the newest file's mtime,
    then the folder's."""
    if isinstance(meta, dict):
        raw = meta.get("date")
        if isinstance(raw, datetime):
            return raw
        if isinstance(raw, str):
            try:
                return datetime.fromisoformat(raw)
            except ValueError:
                pass
    stamps = [f.stat().st_mtime for f in (files or []) if f.exists()]
    return datetime.fromtimestamp(max(stamps) if stamps else version_dir.stat().st_mtime)
