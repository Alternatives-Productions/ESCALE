"""View-model layer — shapes core data the way the v02 pages consume it.

`ProjectVM` loads once and caches; `EntityVM` lazy-loads its department /
version / product / media data on first access and can be invalidated
after a write (save version, publish…).
"""

from __future__ import annotations

import logging
from pathlib import Path

from escale.core import media as core_media
from escale.core.publish import (list_products, list_publishes, product_ext,
                                 products_for, split_extension)
from escale.core import status as core_status
from escale.core import textures as core_textures
from escale.core import versioning
from escale.core.config import Config
from escale.core.entity import Asset
from escale.gui import theme

log = logging.getLogger(__name__)

# Who renames a loose scene file when a task is read (set by the window), and
# what was just renamed, for the window to say (it empties the list).
CURRENT_USER = ""
ADOPTED: list = []

# attributes EntityVM computes from disk on first access (see __getattr__)
_LAZY = ("dept_order", "dept_planned", "depts", "files", "dept_status", "dept_overrides",
         "task_status", "task_overrides", "completion", "total_versions",
         "products", "media", "identifiers", "loose_media", "frames")

_FMT_BUCKETS = {
    ".usd": "usd", ".usda": "usd", ".usdc": "usd",
    ".abc": "abc",
    ".exr": "exr",
    ".tif": "tex", ".tiff": "tex", ".tex": "tex", ".png": "tex", ".jpg": "tex",
    ".mov": "mov", ".mp4": "mov",
    ".ma": "ma", ".mb": "ma",
    ".fbx": "fbx",
    ".sc": "bgeo", ".bgeo": "bgeo",
}


def product_format(product_type: str, products: dict, files: list) -> str:
    """Format bucket (usd/abc/exr/tex/mov/…) for a product: the catalog's
    extension, else the one implicit in the name (``usdHandMade`` → usd),
    else the first published file's."""
    ext = product_ext(product_type, products.get(product_type))
    if not ext and files:
        ext = Path(files[0]).suffix
    ext = "." + ext.split(".")[-1].lower() if ext else ""
    return _FMT_BUCKETS.get(ext, ext.lstrip(".") or "file")


def file_formats(files: list) -> list[tuple[str, str]]:
    """The real types of a publish's files, from their names — not the
    product's catalog extension: ``[("ABC", "abc")]``, ``[("BGEO.SC", "bgeo"),
    ("USD", "usd")]`` — one ``(text, colour bucket)`` per distinct
    extension, in the order the files come. Compound extensions hold
    together (``.bgeo.sc``), frame numbers do not (``.1001.exr`` -> EXR)."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for f in files:
        _stem, ext = split_extension(Path(f).name)
        ext = ext.lower()
        if not ext or ext in seen:
            continue
        seen.add(ext)
        bucket = _FMT_BUCKETS.get("." + ext.split(".")[-1], ext.split(".")[-1])
        out.append((ext.lstrip(".").upper(), bucket))
    return out


class ProductVM:
    """One product folder of the export folder (``usdModeling``…) and its
    publishes; a folder with no publish yet has ``latest`` None."""

    def __init__(self, name: str, fmt: str, dept: str, versions: list,
                 known: bool = True, folder=None, textures: bool = False):
        self.name = name
        self.fmt = fmt
        self.dept = dept
        self.known = known                # in the catalog (built-in or project)
        self.versions = versions          # list[PublishInfo], ascending
        self.latest = versions[-1] if versions else None
        self.folder = folder              # where it is on disk
        # the asset's texture sets (``textures/v0003/``), listed here to carry
        # the PUBLISH tag: nothing is published *into* it from this page
        self.textures = textures


class IdentifierVM:
    """One media identifier folder (``renders/QC/``) and its versions; a
    folder with no version yet has ``latest`` None."""

    def __init__(self, name: str, family: str, versions: list, known: bool = True):
        self.name = name
        self.family = family              # 3D / 2D / Review / Custom / folder
        self.known = known                # in the catalog (PROTOCOL or project)
        self.versions = versions          # list[MediaVersion], ascending
        self.latest = versions[-1] if versions else None


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


class EntityVM:
    """One asset or shot, with everything its pages need."""

    def __init__(self, project_vm: "ProjectVM", entity):
        self.pvm = project_vm
        self.entity = entity
        self.kind = "asset" if isinstance(entity, Asset) else "shot"
        self.full_name = entity.full_name
        self.id = f"{self.kind}:{self.full_name}"
        if project_vm.project.is_prism and self.kind == "asset":
            # Prism names are free: two categories may each hold a "hero"
            self.id = f"asset:{entity.category}/{self.full_name}"
        self.path: Path = entity.path
        if self.kind == "asset":
            self.category = entity.category
            self.folder = entity.folder          # its place in the asset tree
            self.name = entity.name + (
                f"_{entity.variant['lod']}{entity.variant['geo']}" if entity.variant else "")
            self.sub = project_vm.category_label(entity.category).rstrip("s")
            if project_vm.project.is_prism:      # a folder path, shown as it is
                self.sub = entity.category.replace("/", " / ") or "Assets"
            self.hue = project_vm.category_hue(entity.category)
            self.sequence = None
        else:
            self.category = None
            self.sequence = entity.sequence
            self.name = entity.name
            self.sub = entity.sequence
            self.hue = theme.SHOT_HUE
        self._loaded = False

    # -- lazy data ---------------------------------------------------------

    def invalidate(self) -> None:
        """Forget everything read from disk; the next access re-scans.

        The lazy attributes must actually be dropped: ``__getattr__`` only
        runs for *missing* attributes, so a stale ``depts`` would otherwise
        be served forever (a task created from the app never showed up).
        """
        self._loaded = False
        for key in _LAZY:
            self.__dict__.pop(key, None)

    def _load(self) -> None:
        if self._loaded:
            return
        entity = self.entity
        # only the departments that exist in this entity's folder; the ones
        # of the project's plan not created yet are proposed by Add department
        self.dept_order = core_status.existing_departments(entity)
        self.dept_planned = core_status.missing_departments(entity)

        self.depts: dict[str, dict[str, list]] = {}     # strict PROTOCOL versions
        self.files: dict[str, dict[str, list]] = {}     # every file, any name
        for dept in self.dept_order:
            tasks = {}
            files = {}
            for task in entity.list_tasks(dept):
                # a scene file put there by hand becomes the next version,
                # named by the rule, as soon as the task is read
                try:
                    for old, new in versioning.adopt_files(entity, dept, task,
                                                           user=CURRENT_USER):
                        ADOPTED.append((entity.full_name, dept, task, old, new))
                except Exception:                    # reading a task must never fail on it
                    log.warning("loose files of %s/%s not renamed", dept, task,
                                exc_info=True)
                tasks[task] = versioning.list_versions(entity, dept, task)
                files[task] = versioning.list_files(entity, dept, task, known_only=False)
            self.depts[dept] = tasks
            self.files[dept] = files

        self.dept_status = core_status.dept_statuses(entity, self.dept_order)
        self.dept_overrides = core_status.dept_overrides(entity)   # hand-set ones
        self.task_overrides = core_status.task_overrides(entity)   # {dept: {task: st}}
        self.task_status = {
            dept: core_status.task_statuses(entity, dept, self.dept_status[dept])
            for dept in self.dept_order
        }
        self.completion = core_status.completion(self.dept_status)
        self.total_versions = sum(
            len(vs) for tasks in self.depts.values() for vs in tasks.values())

        products_table = products_for(entity)
        grouped: dict[str, list] = {}
        for info in list_publishes(entity):
            grouped.setdefault(info.product_type, []).append(info)
        # an asset's texture sets stay in its textures folder (the Library
        # shows them too); they are listed with the products because lookdev
        # uses one of them, and that one carries the PUBLISH tag
        try:
            sets = core_textures.texture_sets(entity)
        except Exception:                        # an odd folder must not empty the page
            log.warning("texture sets of %s not read", entity.full_name, exc_info=True)
            sets = []
        self.products = []
        # every product folder on disk, the empty ones included
        for ptype in list_products(entity):
            infos = sorted(grouped.get(ptype, []), key=lambda i: i.version)
            spec = products_table.get(ptype, {})
            fmt = product_format(ptype, products_table,
                                 infos[-1].files if infos else [])
            dept = str(spec.get("dept", ""))
            if sets and ptype == core_textures.PRODUCT:
                continue                  # the name is the texture sets' (below)
            self.products.append(ProductVM(ptype, fmt, dept, infos,
                                           known=ptype in products_table,
                                           folder=entity.export_path() / ptype))
        if sets:
            self.products.append(ProductVM(
                core_textures.PRODUCT, "tex", "", sets, known=True,
                folder=entity.textures_path(), textures=True))
            self.products.sort(key=lambda p: p.name)

        self.media = core_media.list_media(entity)
        catalog = core_media.identifier_catalog(entity.project)
        families = core_media.identifier_families(entity)
        by_ident: dict[str, list] = {}
        for v in core_media.list_media_versions(entity):
            by_ident.setdefault(v.identifier, []).append(v)
        self.identifiers = [
            IdentifierVM(n, families.get(n, catalog.get(n, "folder")),
                         by_ident.get(n, []), known=n in catalog)
            for n in core_media.list_identifiers(entity)]
        self.loose_media = core_media.loose_media(entity)
        meta = Config.get_entity_metadata(entity.path)
        self.frames = meta.get("frames") if isinstance(meta, dict) else None
        self._loaded = True
        log.debug("scanned %s: %d departments, %d tasks, %d versions",
                  self.full_name, len(self.dept_order),
                  sum(len(t) for t in self.depts.values()), self.total_versions)

    # -- convenience -------------------------------------------------------

    def __getattr__(self, item):
        if item in _LAZY:
            self._load()
            return self.__dict__[item]
        raise AttributeError(item)

    def status_of(self, dept: str | None, task: str | None = None) -> str:
        """The status shown for a department, or for one of its tasks."""
        if not dept:
            return "todo"
        if task:
            return self.task_status.get(dept, {}).get(task, self.dept_status.get(dept, "todo"))
        return self.dept_status.get(dept, "todo")

    def latest_version(self):
        latest = None
        for tasks in self.depts.values():
            for vs in tasks.values():
                for v in vs:
                    if latest is None or v.date > latest.date:
                        latest = v
        return latest

    def versions_for(self, dept: str | None, task: str | None) -> list:
        if not dept or not task:
            return []
        return self.depts.get(dept, {}).get(task, [])

    def files_for(self, dept: str | None, task: str | None,
                  everything: bool = False) -> list:
        """The software files of a task folder — or every file with
        *everything* (see ``versioning.list_files``)."""
        if not dept or not task:
            return []
        files = self.files.get(dept, {}).get(task, [])
        return files if everything else [f for f in files if f.dcc != "other"]

    def scene_filename(self, dept: str, task: str, version: int) -> str:
        pad = self.pvm.version_padding
        return f"{self.full_name}_{dept.lower()}_{task.lower()}_v{version:0{pad}d}.hip"

    def thumbnail_image(self) -> Path | None:
        return self.entity.thumbnail()

    def file_preview(self, path) -> Path | None:
        """The picture saved beside a scene file (``<scene>preview.jpg`` —
        what Prism writes at each save), when there is one."""
        from escale.core import prism
        try:
            return prism.scene_preview(path)
        except OSError:
            return None


class ProjectVM:
    def __init__(self, project):
        self.project = project
        self._entities: dict[str, EntityVM] = {}
        self.reload()

    # -- refresh -----------------------------------------------------------

    def reload(self) -> None:
        cfg = self.project.config
        folders = cfg.get("asset_category_folders", {})
        # folders are lowercase on disk (``character``); shown capitalised
        self.categories = [
            {"code": code, "label": _cap(folders.get(code, code)),
             "hue": theme.category_hue(code, i)}
            for i, code in enumerate(cfg.get("asset_categories", list(folders)))
        ]
        found = self.project.list_assets()
        if self.project.is_prism:
            # a Prism project has no category list: the folders in use are it
            codes = list(dict.fromkeys(a.category for a in found))
            self.categories = [{"code": code, "label": code or "Assets",
                                "hue": theme.category_hue(code, i)}
                               for i, code in enumerate(codes)]
        self.assets = [self._vm(a) for a in found]
        self.shots = [self._vm(s) for s in self.project.list_shots()]
        labels = cfg.get("sequence_labels", {})
        self.sequences = [
            {"code": seq, "label": labels.get(seq, "")}
            for seq in self.project.list_sequences()
        ]

    def _vm(self, entity) -> EntityVM:
        vm = EntityVM(self, entity)
        cached = self._entities.get(vm.id)
        if cached is not None:
            cached.entity = entity
            cached.invalidate()
            return cached
        self._entities[vm.id] = vm
        return vm

    # -- lookups -----------------------------------------------------------

    @property
    def name(self) -> str:
        return self.project.name

    @property
    def abbr(self) -> str:
        return self.project.abbreviation

    @property
    def version_padding(self) -> int:
        return int(self.project.config.get("versioning", {}).get("padding", 4))

    def project_image(self):
        """The project's own picture (a Prism project keeps one), or None."""
        if not self.project.is_prism:
            return None
        from escale.core import prism
        try:
            return prism.project_image(self.project)
        except OSError:
            return None

    def category_label(self, code: str) -> str:
        for c in self.categories:
            if c["code"] == code:
                return c["label"]
        return code

    def category_hue(self, code: str) -> str:
        for c in self.categories:
            if c["code"] == code:
                return c["hue"]
        return theme.category_hue(code)

    def assets_in(self, code: str) -> list[EntityVM]:
        return [a for a in self.assets if a.category == code]

    def asset_tree(self) -> dict:
        """The assets as the folder tree they live in: a category, then the
        sub-folders made inside it (``char`` ▸ ``crowd`` ▸ ``elite``; in a
        Prism project, Prism's own asset folders). Folders with nothing in
        them yet are there too, so one made for later can be filled. Each
        node is ``{"path", "label", "hue", "count", "folders": [node, ...],
        "assets": [EntityVM, ...]}``; the root node (path ``""``) holds the
        top folders and any asset filed under no folder. ``count`` includes
        everything below. A category with no asset and no folder is left out."""
        root = {"path": "", "label": "", "hue": None, "count": 0,
                "folders": [], "assets": []}
        index = {"": root}
        by_folder: dict = {}
        for vm in self.assets:
            by_folder.setdefault(vm.folder, []).append(vm)
        try:
            empty = self.project.list_asset_folders()
        except OSError:
            empty = []
        rank = {c["code"]: i for i, c in enumerate(self.categories)}

        def order(path: str):
            top = path.split("/")[0]
            return (rank.get(top, len(rank)), top.lower(), path.lower())

        for path in sorted(set(by_folder) | set(empty), key=order):
            items = by_folder.get(path, [])
            node, walked = root, ""
            for part in [p for p in path.split("/") if p]:
                top = not walked
                walked = f"{walked}/{part}" if walked else part
                child = index.get(walked)
                if child is None:
                    child = {"path": walked, "hue": self.category_hue(walked.split("/")[0]),
                             "label": self.category_label(part) if top else part,
                             "count": 0, "folders": [], "assets": []}
                    index[walked] = child
                    node["folders"].append(child)
                node["count"] += len(items)
                node = child
            node["count"] += len(items)
            node["assets"] = node["assets"] + items
        return root

    def shots_in(self, seq: str) -> list[EntityVM]:
        return [s for s in self.shots if s.sequence == seq]

    def subtitle(self) -> str:
        cfg = self.project.config
        from escale.core.variables import project_resolution
        w, h = project_resolution(cfg)
        named = {(3840, 2160): "UHD", (4096, 2160): "4K DCI", (1920, 1080): "HD",
                 (2048, 1080): "2K DCI", (2048, 858): "2K scope", (1280, 720): "720p"}
        try:
            size = named.get((int(w), int(h)), f"{w}×{h}")
        except (TypeError, ValueError):
            size = f"{w}×{h}"
        return f"{self.abbr} · {cfg.get('fps', 24)} fps · {size}"

    def subtitle_full(self) -> str:
        """The same with the exact resolution (the tooltip)."""
        cfg = self.project.config
        from escale.core.variables import project_resolution
        w, h = project_resolution(cfg)
        return f"{self.name} · {self.abbr} · {cfg.get('fps', 24)} fps · {w} × {h}"
