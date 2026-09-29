"""Export/publish — copy product files into versioned Export subfolders.

A *product type* is a folder under the entity's export folder
(``export/usdModeling/``); each publish is a ``v####`` folder inside it. The
catalog is THE PROTOCOL's two tables below (vault note *Publishes*), extended
per project by ``project_config.yaml`` → ``product_types`` (custom types
Thomas adds from the Export page), and any folder already on disk counts too
— the folders are the database.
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

PRODUCT_TYPES_KEY = "product_types"      # project config: {"asset": {...}, "shot": {...}}
_PRODUCT_RE = re.compile(r"^[a-z][a-zA-Z0-9]*$")   # camelCase, like usdModeling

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
}

_VERSION_DIR_RE = re.compile(r"^v(\d{4})$")
_META_FILENAME = ".escale.yaml"


@dataclass
class PublishInfo:
    product_type: str
    version: int
    path: Path
    files: list
    date: datetime
    comment: str = ""
    user: str = ""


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


def add_product_type(project, kind: str, name: str, ext: str, dept: str) -> dict:
    """Register a custom product type for the project (saved to
    ``project_config.yaml``) and return its spec. *kind* is ``asset`` or
    ``shot``; *ext* like ``.usd`` (the dot is added if missing); *dept* the
    owning department (lowercase, as in the config). Raises
    :class:`PublishError` on a bad name or a name the catalog already has."""
    name = (name or "").strip()
    if kind not in ("asset", "shot"):
        raise PublishError(f"Unknown entity kind '{kind}' (asset or shot)")
    if not is_valid_product_name(name):
        raise PublishError(
            f"Invalid product type '{name}': camelCase, start lowercase (usdModeling)")
    base = ASSET_PRODUCTS if kind == "asset" else SHOT_PRODUCTS
    if name in base or name in custom_products(project, kind):
        raise PublishError(f"Product type '{name}' already exists")
    ext = (ext or "").strip().lower()
    if ext and not ext.startswith("."):
        ext = "." + ext
    spec = {"ext": ext, "dept": (dept or "").strip().lower()}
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
    published (the Export page's drag-and-drop): the types whose catalog
    extension matches one of the files (``.usd``, compound ``.bgeo.sc``
    included) come first, then everything else — each part alphabetical.
    Folders with no catalog entry never match, so they stay behind."""
    table = products_for(entity)
    filenames = [Path(f).name.lower() for f in source_files]

    def matches(name: str) -> bool:
        ext = str(table.get(name, {}).get("ext", "")).lower()
        return bool(ext) and any(fn.endswith(ext) for fn in filenames)

    names = product_names(entity)
    return [n for n in names if matches(n)] + [n for n in names if not matches(n)]


def create_product(entity, product_type: str) -> Path:
    """Create the empty product folder ``export/<product_type>/`` so it
    shows on the Export page before the first publish. Any camelCase name is
    accepted (the catalog is a guide, not a fence). Raises
    :class:`PublishError` on a bad name or an existing folder."""
    name = (product_type or "").strip()
    if not is_valid_product_name(name):
        raise PublishError(
            f"Invalid product type '{name}': camelCase, start lowercase (usdModeling)")
    folder = _product_dir(entity, name)
    if folder.exists():
        raise PublishError(f"Product '{name}' already exists on {entity.full_name}")
    folder.mkdir(parents=True)
    log.info("product folder created: %s", folder)
    return folder


def _product_dir(entity, product_type: str) -> Path:
    """Return ``<entity>/Export/<product_type>``."""
    return entity.export_path() / product_type


def _next_publish_version(product_dir: Path) -> int:
    """Scan existing ``v####`` dirs and return the next version number."""
    if not product_dir.exists():
        return 1
    versions = [
        int(m.group(1))
        for child in product_dir.iterdir()
        if child.is_dir() and (m := _VERSION_DIR_RE.match(child.name))
    ]
    return (max(versions) + 1) if versions else 1


def publish(entity, product_type: str, source_files, comment: str = "",
            user: str = "") -> PublishInfo:
    """Publish *source_files* into ``Export/<product_type>/v####/``.

    The publish version auto-increments independently of scene versions.
    Source files are copied into the new version directory and a metadata
    sidecar records the comment, date and copied file list.

    Raises :class:`PublishError` if *product_type* is unknown for the entity
    or if no source files are provided.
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

    product_dir = _product_dir(entity, product_type)
    version = _next_publish_version(product_dir)
    version_dir = product_dir / f"v{version:04d}"
    version_dir.mkdir(parents=True, exist_ok=True)

    copied: list[Path] = []
    for src in sources:
        dest = version_dir / src.name
        shutil.copy2(src, dest)
        copied.append(dest)
    log.info("published %s v%04d for %s: %d file(s) -> %s",
             product_type, version, entity.full_name, len(copied), version_dir)

    date = datetime.now()
    Config.set_entity_metadata(
        version_dir,
        {
            "product_type": product_type,
            "version": version,
            "comment": comment,
            "user": user,
            "date": date.isoformat(),
            "files": [f.name for f in copied],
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
    )


def list_publishes(entity, product_type: str | None = None) -> list[PublishInfo]:
    """Return :class:`PublishInfo` for published versions, sorted by type then version.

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
    for product_dir in product_dirs:
        ptype = product_dir.name
        for version_dir in sorted(product_dir.iterdir(), key=lambda p: p.name):
            if not version_dir.is_dir():
                continue
            m = _VERSION_DIR_RE.match(version_dir.name)
            if not m:
                continue
            version = int(m.group(1))
            meta = Config.get_entity_metadata(version_dir)
            files = [
                f for f in sorted(version_dir.iterdir(), key=lambda p: p.name)
                if f.is_file() and f.name != _META_FILENAME
            ]
            date = _resolve_date(meta, version_dir)
            results.append(
                PublishInfo(
                    product_type=ptype,
                    version=version,
                    path=version_dir,
                    files=files,
                    date=date,
                    comment=meta.get("comment", "") if isinstance(meta, dict) else "",
                    user=meta.get("user", "") if isinstance(meta, dict) else "",
                )
            )

    results.sort(key=lambda p: (p.product_type, p.version))
    return results


def _resolve_date(meta: dict, version_dir: Path) -> datetime:
    """Prefer the sidecar ISO date; fall back to directory mtime."""
    if isinstance(meta, dict):
        raw = meta.get("date")
        if isinstance(raw, datetime):
            return raw
        if isinstance(raw, str):
            try:
                return datetime.fromisoformat(raw)
            except ValueError:
                pass
    return datetime.fromtimestamp(version_dir.stat().st_mtime)
