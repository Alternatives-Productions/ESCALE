"""Prism projects — open them in ESCALE, work in them beside Prism.

A Prism project has no ``project_config.yaml`` and none of THE PROTOCOL's
names: assets are called what the artist typed (``hero``, not
``ADP_char_hero``), shots are ``sq01/sh010``, versions are one number
(``v0003``). Two things make such a project usable from ESCALE:

1. **Adopting it** (:func:`adopt`) — one file is added, ``project_config.yaml``
   next to Prism's own ``pipeline.json``. It records the names Prism gave
   its folders (ESCALE's folder *roles*: ``03_Production``, ``Assets``,
   ``Scenefiles``…) and ``naming_style: prism``. Nothing of Prism's is
   moved, renamed or edited; Prism keeps working on the project.

2. **The Prism naming style** — when a project says ``naming_style: prism``
   the core reads and writes Prism's names instead of PROTOCOL's:

   - an asset is any folder under ``Assets`` holding a ``Scenefiles`` /
     ``Export`` / … folder, however deep (the folders above it are its
     category: ``Props/Weapons``); a shot is ``Shots/<sequence>/<shot>``
     (or the flat ``Shots/<sequence>-<shot>`` of older Prism projects);
   - a scene file is any software file carrying a version (``_v0003``);
     a new save takes the next number and **the name of its neighbours**
     (the newest file of the task, version swapped) — so whatever
     template the Prism project uses is followed without being known;
   - a publish is one ``Export/<product>/v0003/`` folder.

Everything Prism-specific lives in this file; ``project``, ``entity``,
``versioning`` and ``publish`` only ask :func:`is_prism` and hand over.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

import yaml

from escale.core import filetypes
from escale.core.config import (CONFIG_FILENAME, DEFAULT_FOLDERS, ROLE_PLACE, Config,
                                normalize_layout)
from escale.core.entity import Asset, Shot
from escale.core.exceptions import EntityExistsError, EscaleError, NamingError
from escale.core.naming import Version

log = logging.getLogger(__name__)

STYLE_KEY = "naming_style"
STYLE_PROTOCOL = "protocol"
STYLE_PRISM = "prism"

PRISM_CONFIGS = ("pipeline.json", "pipeline.yml", "pipeline.yaml", "pipeline.ini")
VERSION_PAD = 4                              # v0003
MAX_ASSET_DEPTH = 6                          # Assets/a/b/c/d/e/<asset>

# what Prism calls the folders ESCALE knows by role (matched without case)
_ROLE_WORDS = {
    "scenefiles": ("scenefiles",),
    "export": ("export",),
    "playblasts": ("playblasts",),
    "renders": ("renders", "rendering"),
    "textures": ("textures",),
}
_LIBRARY_RE = re.compile(r"^\d*[_ ]?res+ou?rces?$", re.IGNORECASE)     # 04_Resources
_PRISM_FOLDERS = {"pipeline": "00_Pipeline", "production": "03_Production",
                  "library": "04_Resources",
                  "assets": "Assets", "shots": "Shots", "scenefiles": "Scenefiles",
                  "export": "Export", "playblasts": "Playblasts", "renders": "Renders",
                  "textures": "Textures"}

_VERSION_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])v(\d{2,})(?![A-Za-z0-9]|\.\d)")
_VERSION_DIR_RE = re.compile(r"^v(\d+)(?:_.*)?$")          # v0003, v0003_comment_user
_FREE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]*$")
_PRISM_SIDE_RE = re.compile(r"versioninfo\.(json|ya?ml)$|preview\.(jpg|png)$", re.IGNORECASE)


class PrismError(EscaleError):
    """A Prism project could not be read or adopted."""


def is_prism(project) -> bool:
    """True for a project that follows Prism's naming."""
    config = getattr(project, "config", None) or {}
    return str(config.get(STYLE_KEY, "") or "").lower() == STYLE_PRISM


# ---------------------------------------------------------------------------
# Versions: one number, written v0003
# ---------------------------------------------------------------------------

class PrismVersion(Version):
    """A Prism version — one number, ``v0003``. It is an ESCALE
    :class:`Version` whose minor is always zero, so it sorts, compares and
    travels through the interface like any other; only its spelling and its
    step differ (there is no minor / major: the next version is +1)."""

    __slots__ = ()

    def __new__(cls, major=1, minor=0):
        if isinstance(major, (tuple, list)):
            major = major[0]
        return tuple.__new__(cls, (int(major), 0))

    @property
    def text(self) -> str:
        return f"v{self[0]:0{VERSION_PAD}d}"

    def __repr__(self) -> str:
        return f"PrismVersion({self[0]})"

    def bump(self, part: str = "minor") -> "PrismVersion":
        return PrismVersion(self[0] + 1)


FIRST_VERSION = PrismVersion(1)


def version_in(name: str) -> PrismVersion | None:
    """The version a file or folder name carries (its last ``v0003`` token)."""
    found = _VERSION_TOKEN_RE.findall(name)
    return PrismVersion(int(found[-1])) if found else None


def with_version(name: str, version) -> str:
    """*name* with its last version token replaced by *version*."""
    matches = list(_VERSION_TOKEN_RE.finditer(name))
    if not matches:
        return name
    m = matches[-1]
    return name[: m.start()] + PrismVersion(Version.parse(version).major).text + name[m.end():]


# ---------------------------------------------------------------------------
# Finding and adopting a Prism project
# ---------------------------------------------------------------------------

def _config_in(folder: Path) -> Path | None:
    """Prism's config file sitting directly in *folder* (unreadable folders
    answer no)."""
    for name in PRISM_CONFIGS:
        try:
            if (folder / name).is_file():
                return folder / name
        except OSError:
            return None
    return None


def _subfolders(folder: Path) -> list:
    try:
        return sorted((c for c in folder.iterdir()
                       if c.is_dir() and not c.name.startswith((".", "$"))),
                      key=lambda p: p.name.lower())
    except OSError:
        return []


def find_prism_config(root) -> Path | None:
    """Prism's own config file for the project at *root*: normally
    ``<root>/00_Pipeline/pipeline.json`` (``pipeline.yml`` / ``pipeline.ini``
    in older Prism projects). The pipeline folder may have another name, the
    file may sit one folder deeper, or at the root itself."""
    root = Path(root)
    try:
        if not root.is_dir():
            return None
    except OSError:
        return None
    children = _subfolders(root)
    for child in children:                           # the usual place first
        found = _config_in(child)
        if found is not None:
            return found
    found = _config_in(root)
    if found is not None:
        return found
    if not _production(root):         # the folder *of* projects is not a project
        return None
    for child in children:                           # one folder deeper
        for grandchild in _subfolders(child):
            found = _config_in(grandchild)
            if found is not None:
                return found
    return None


def is_prism_project(root) -> bool:
    """A Prism project ESCALE has not adopted yet."""
    return find_prism_config(root) is not None and Config.find(root) is None


def _production(root: Path) -> str:
    """The name of the folder of *root* that holds Assets and/or Shots."""
    for child in _subfolders(root):
        if _child(child, ("assets",)) or _child(child, ("shots",)):
            return child.name
    return ""


def locate(picked) -> Path | None:
    """The Prism project a picked folder stands for: the folder itself, or
    its parent when the artist picked the pipeline folder
    (``…/MyShow/00_Pipeline``). ``None`` when there is no Prism project."""
    picked = Path(picked)
    inside = _config_in(picked)
    if inside is not None and not _production(picked) and (
            "pipeline" in picked.name.lower() or _production(picked.parent)):
        return picked.parent
    return picked if find_prism_config(picked) is not None else None


def _escale_config_dir(root: Path, prism_config: Path) -> Path:
    """Where ESCALE's own config goes: the first-level folder of the project
    that holds Prism's (ESCALE looks for its config one folder down). With
    Prism's config at the root itself: the project's pipeline folder."""
    rel = prism_config.relative_to(root).parts
    if len(rel) > 1:
        return root / rel[0]
    named = next((c for c in _subfolders(root) if "pipeline" in c.name.lower()), None)
    return named if named is not None else root / _PRISM_FOLDERS["pipeline"]


def read_prism_config(path) -> dict:
    """Prism's config as a dict ({} when it cannot be read)."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if path.suffix == ".ini":                    # the oldest Prism projects
            import configparser
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            parser.read_string(text)
            return {section: dict(parser[section]) for section in parser.sections()}
        data = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    except (OSError, ValueError, yaml.YAMLError, Exception):
        return {}
    return data if isinstance(data, dict) else {}


def _child(folder: Path, words) -> str:
    """The name of the subfolder of *folder* matching one of *words*
    (case ignored), or ""."""
    try:
        names = {c.name.lower(): c.name for c in folder.iterdir() if c.is_dir()}
    except OSError:
        return ""
    return next((names[w] for w in words if w in names), "")


def _first_entity(folder: Path, depth: int = MAX_ASSET_DEPTH) -> Path | None:
    """The first folder under *folder* that looks like an asset or shot."""
    words = [w for group in _ROLE_WORDS.values() for w in group]
    try:
        children = sorted(c for c in folder.iterdir()
                          if c.is_dir() and not c.name.startswith("."))
    except OSError:
        return None
    for child in children:
        if _child(child, words):
            return child
    if depth > 1:
        for child in children:
            found = _first_entity(child, depth - 1)
            if found is not None:
                return found
    return None


def describe(root) -> dict:
    """What adopting the Prism project at *root* would record — nothing is
    written. Keys: ``name``, ``abbreviation``, ``prism_config``, ``folders``
    (ESCALE role → the folder name found on disk), ``departments``
    (``asset`` / ``shot``: the department folders in use), ``assets``,
    ``shots`` (how many were found). Raises :class:`PrismError` when *root*
    is not a Prism project."""
    root = Path(root)
    prism_config = find_prism_config(root)
    if prism_config is None:
        raise PrismError(f"Not a Prism project: no {PRISM_CONFIGS[0]} in a folder of {root}")
    data = read_prism_config(prism_config)
    globals_ = data.get("globals") if isinstance(data.get("globals"), dict) else {}
    name = globals_.get("project_name") or data.get("project_name")
    name = name.strip() if isinstance(name, str) and name.strip() else root.name

    folders = dict(_PRISM_FOLDERS)
    folders["pipeline"] = _escale_config_dir(root, prism_config).name
    production = _production(root)
    library = next((c.name for c in _subfolders(root)
                    if _LIBRARY_RE.match(c.name)), "")
    folders["library"] = library or "04_Resources"
    if production:
        folders["production"] = production
        folders["assets"] = _child(root / production, ("assets",)) or folders["assets"]
        folders["shots"] = _child(root / production, ("shots",)) or folders["shots"]
    prod = root / folders["production"]
    for sample in (_first_entity(prod / folders["assets"]), _first_entity(prod / folders["shots"])):
        if sample is None:
            continue
        for role, words in _ROLE_WORDS.items():
            found = _child(sample, words)
            if found:
                folders[role] = found

    config = _config(name, folders, {"asset": [], "shot": []})
    project = _project(name, config, root)
    assets, shots = list_assets(project), list_shots(project)
    departments = {
        "asset": sorted({d for a in assets for d in a.list_departments()}, key=str.lower),
        "shot": sorted({d for s in shots for d in s.list_departments()}, key=str.lower),
    }
    return {"name": name, "abbreviation": config["project"]["abbreviation"],
            "prism_config": prism_config, "folders": folders,
            "departments": departments, "assets": len(assets), "shots": len(shots)}


def _abbreviation(name: str) -> str:
    letters = re.sub(r"[^A-Za-z]", "", name).upper()
    return (letters[:3] or "PRJ").ljust(3, "X")


def _config(name: str, folders: dict, departments: dict) -> dict:
    config = Config.get_default_config()
    config["project"] = {"name": name, "abbreviation": _abbreviation(name)}
    config[STYLE_KEY] = STYLE_PRISM
    config["folders"] = dict(folders)
    config["folder_hierarchy"] = []
    config["pipeline_subfolders"] = []
    config["production_subfolders"] = []
    config["entity_subfolders"] = [folders[r] for r in
                                   ("export", "playblasts", "renders", "scenefiles")]
    config["asset_category_folders"] = {}
    config["asset_categories"] = []
    config["departments"] = {k: list(v) for k, v in departments.items()}
    config["tasks"] = {"default": []}
    return normalize_layout(config)


def _project(name: str, config: dict, root):
    from escale.core.project import Project
    return Project(name=name, abbreviation=config["project"]["abbreviation"],
                   root=root, config=config)


def adopt(root):
    """Make the Prism project at *root* an ESCALE project too: write
    ``project_config.yaml`` beside Prism's config and return the loaded
    :class:`Project`. Nothing else is created or changed. Raises
    :class:`PrismError` when *root* is not a Prism project or already has an
    ESCALE config."""
    from escale.core.project import Project

    root = Path(root)
    if Config.find(root) is not None:
        raise PrismError(f"{root.name} already is an ESCALE project")
    found = describe(root)
    config = _config(found["name"], found["folders"], found["departments"])
    target = _escale_config_dir(root, found["prism_config"]) / CONFIG_FILENAME
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("# Written by ESCALE when it adopted this Prism project.\n"
                         "# Deleting this file undoes it; Prism does not read it.\n")
            yaml.safe_dump(config, handle, sort_keys=False, allow_unicode=True)
    except OSError as exc:
        raise PrismError(f"Cannot write {target}: {exc}") from exc
    log.info("adopted Prism project %s: %s", found["name"], target)
    return Project.load(root)


# ---------------------------------------------------------------------------
# Assets and shots with free names
# ---------------------------------------------------------------------------

def _free_name(text: str, what: str) -> str:
    text = str(text or "").strip()
    if not _FREE_NAME_RE.match(text) or text in (".", ".."):
        raise NamingError(f"Invalid {what} '{text}': letters, digits, - and _ only")
    return text


def _role_names(project) -> set:
    return {project.folder(r).lower() for r, where in ROLE_PLACE.items()
            if where in ("entity", "asset")}


def _is_entity_dir(folder: Path, roles: set) -> bool:
    try:
        return any(c.is_dir() and c.name.lower() in roles for c in folder.iterdir())
    except OSError:
        return False


class PrismAsset(Asset):
    """An asset named as Prism names it: the folder's own name, under any
    depth of category folders (``Assets/Props/Weapons/sword`` → category
    ``Props/Weapons``, name ``sword``)."""

    def __init__(self, project, category: str, name: str, variant: dict | None = None,
                 subfolder: str = ""):
        self.project = project
        self.subfolder = ""                      # the category is the whole path
        self.category = "/".join(p for p in str(category or "").replace("\\", "/").split("/") if p)
        self.name = name
        self.variant = None

    @property
    def full_name(self) -> str:
        return self.name

    @property
    def display_category(self) -> str:
        return self.category

    @property
    def folder(self) -> str:
        return self.category

    @property
    def path(self) -> Path:
        base = self.project.assets_root
        return (base / self.category / self.name) if self.category else base / self.name

    @classmethod
    def create(cls, project, category: str, name: str, variant: dict | None = None):
        parts = [_free_name(p, "asset category")
                 for p in str(category or "").replace("\\", "/").split("/") if p]
        asset = cls(project, "/".join(parts), _free_name(name, "asset name"))
        if asset.path.exists():
            raise EntityExistsError(f"Asset already exists: {asset.full_name}")
        asset._scaffold()
        log.info("created Prism asset %s at %s", asset.full_name, asset.path)
        return asset

    @classmethod
    def from_path(cls, project, path):
        p = Path(path)
        rel = Path(os.path.relpath(p, project.assets_root))
        if rel.parts and rel.parts[0] == os.pardir:
            raise NamingError(f"Not under the assets folder: {p}")
        return cls(project, "/".join(rel.parts[:-1]), p.name)

    def textures_path(self) -> Path:
        return self.path / self.project.folder("textures")

    def thumbnail(self) -> Path | None:
        """The preview Prism keeps for the asset, else ESCALE's own rule
        (the newest image in its playblasts)."""
        return entity_preview(self) or super().thumbnail()


class PrismShot(Shot):
    """A shot named as Prism names it: ``Shots/<sequence>/<shot>``, any
    names. *flat* is the layout of older Prism projects, one folder per shot
    (``Shots/<sequence>-<shot>``)."""

    def __init__(self, project, sequence, shot, flat: bool = False):
        self.project = project
        self.sequence = str(sequence or "")
        self.name = str(shot)
        self.flat = flat

    @property
    def full_name(self) -> str:
        return f"{self.sequence}-{self.name}" if self.sequence else self.name

    @property
    def path(self) -> Path:
        if self.flat:
            return self.project.shots_root / self.full_name
        return self.project.shots_root / self.sequence / self.name

    def thumbnail(self) -> Path | None:
        return entity_preview(self) or super().thumbnail()

    @classmethod
    def create(cls, project, sequence, shot):
        shot_obj = cls(project, _free_name(sequence, "sequence"), _free_name(shot, "shot"),
                       flat=_shots_are_flat(project))
        if shot_obj.path.exists():
            raise EntityExistsError(f"Shot already exists: {shot_obj.full_name}")
        shot_obj._scaffold()
        log.info("created Prism shot %s at %s", shot_obj.full_name, shot_obj.path)
        return shot_obj

    @classmethod
    def from_path(cls, project, path):
        p = Path(path)
        if p.parent == project.shots_root:               # flat: <sequence>-<shot>
            sequence, _, shot = p.name.partition("-")
            return cls(project, sequence, shot, flat=True) if shot \
                else cls(project, "", sequence, flat=True)
        return cls(project, p.parent.name, p.name)


# ---------------------------------------------------------------------------
# Pictures Prism already has: entity previews, scene previews, project image
# ---------------------------------------------------------------------------

_PICTURE_EXTS = (".jpg", ".jpeg", ".png")


def _prism_pipeline_dir(project) -> Path:
    """Prism's own pipeline folder (where ``pipeline.json`` is)."""
    found = find_prism_config(project.root)
    return found.parent if found is not None else project.pipeline_dir


def _picture(folder: Path, stem: str) -> Path | None:
    for ext in _PICTURE_EXTS:
        try:
            candidate = folder / f"{stem}{ext}"
            if candidate.is_file():
                return candidate
        except OSError:
            return None
    return None


def entity_preview(entity) -> Path | None:
    """The picture Prism saved for an asset or a shot (its *preview*, set
    from Prism's Project Browser): ``00_Pipeline/Assetinfo/<asset>_preview
    .jpg`` — the asset's own name, whatever folders it is in — and
    ``00_Pipeline/Shotinfo/<sequence>-<shot>_preview.jpg``."""
    pipe = _prism_pipeline_dir(entity.project)
    is_shot = isinstance(entity, Shot)
    folder_name = _child(pipe, ("shotinfo",) if is_shot else ("assetinfo",))
    if not folder_name:
        return None
    return _picture(pipe / folder_name, f"{entity.full_name}_preview")


def sequence_preview(project, sequence: str) -> Path | None:
    """``00_Pipeline/Shotinfo/seq_<sequence>_preview.jpg``."""
    pipe = _prism_pipeline_dir(project)
    folder_name = _child(pipe, ("shotinfo",))
    return _picture(pipe / folder_name, f"seq_{sequence}_preview") if folder_name else None


def scene_preview(path) -> Path | None:
    """The picture Prism saves beside a scene file when it is saved:
    ``hero_Modeling_v0003.hip`` → ``hero_Modeling_v0003preview.jpg``."""
    path = Path(path)
    stem = path.name[: -len(path.suffix)] if path.suffix else path.name
    return _picture(path.parent, stem + "preview")


def project_image(project) -> Path | None:
    """The project's own picture: ``00_Pipeline/project.jpg``."""
    return _picture(_prism_pipeline_dir(project), "project")


# ---------------------------------------------------------------------------
# Media: Renders/3dRender|2dRender|external/<identifier>/<version>/…,
#        Playblasts/<identifier>/<version>/…
# ---------------------------------------------------------------------------

# Prism's folders under Renders, and the family ESCALE files them under
_RENDER_KINDS = (("3D", ("3drender",)), ("2D", ("2drender",)), ("External", ("external",)))
PLAYBLAST_FAMILY = "Playblast"
EXTERNAL_DIR = "external"


def media_identifiers(entity) -> dict:
    """``{identifier: (family, folder)}`` — every media identifier of an
    asset or shot of a Prism project. Prism files them one folder deeper
    than ESCALE: ``Renders/3dRender/<identifier>``, ``Renders/2dRender/…``,
    ``Renders/external/…`` and ``Playblasts/<identifier>``. A name used in
    two of them is told apart by its family (``beauty (2D)``)."""
    out: dict = {}

    def add(name: str, family: str, folder: Path) -> None:
        key = name if name not in out else f"{name} ({family})"
        out[key] = (family, folder)

    renders = entity.renders_path()
    kind_dirs = set()
    for family, words in _RENDER_KINDS:
        sub = _child(renders, words)
        if not sub:
            continue
        kind_dirs.add(sub)
        for folder in _subfolders(renders / sub):
            add(folder.name, family, folder)
    for folder in _subfolders(renders):               # filed the ESCALE way
        if folder.name not in kind_dirs and version_dirs(folder):
            add(folder.name, "folder", folder)
    for folder in _subfolders(entity.playblasts_path()):
        if version_dirs(folder):
            add(folder.name, PLAYBLAST_FAMILY, folder)
    return out


def media_identifier_dir(entity, identifier: str) -> Path:
    """The folder of an identifier — a new one goes with Prism's external
    media (``Renders/external/<identifier>``), which is what it is."""
    known = media_identifiers(entity).get(identifier)
    return known[1] if known else entity.renders_path() / EXTERNAL_DIR / identifier


def media_info(version_dir: Path) -> dict:
    """Comment / user / date Prism recorded for a media version."""
    return _prism_info(version_dir)


def list_assets(project, category: str | None = None) -> list:
    """Every asset under the assets folder, sorted by category then name."""
    roles = _role_names(project)
    found: list = []

    def walk(folder: Path, parts: tuple) -> None:
        try:
            children = sorted((c for c in folder.iterdir()
                               if c.is_dir() and not c.name.startswith(".")),
                              key=lambda p: p.name.lower())
        except OSError:
            return
        for child in children:
            if _is_entity_dir(child, roles):
                found.append(PrismAsset(project, "/".join(parts), child.name))
            elif len(parts) + 1 < MAX_ASSET_DEPTH:
                walk(child, parts + (child.name,))

    if project.assets_root.is_dir():
        walk(project.assets_root, ())
    if category is not None:
        found = [a for a in found if a.category == category]
    return found


def list_asset_folders(project) -> list:
    """Every folder under the assets folder that is not an asset (the empty
    ones included), as paths: ``["LOOKDEV", "LOOKDEV/Stylized", …]``."""
    roles = _role_names(project)
    found: list = []

    def walk(folder: Path, parts: tuple) -> None:
        for child in _subfolders(folder):
            if _is_entity_dir(child, roles) or len(parts) + 1 >= MAX_ASSET_DEPTH:
                continue
            found.append("/".join(parts + (child.name,)))
            walk(child, parts + (child.name,))

    if project.assets_root.is_dir():
        walk(project.assets_root, ())
    return found


def _shots_are_flat(project) -> bool:
    roles = _role_names(project)
    root = project.shots_root
    try:
        return any(c.is_dir() and _is_entity_dir(c, roles) for c in root.iterdir())
    except OSError:
        return False


def list_shots(project, sequence: str | None = None) -> list:
    roles = _role_names(project)
    root = project.shots_root
    found: list = []
    if not root.is_dir():
        return found
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if _is_entity_dir(child, roles):                 # flat layout
            found.append(PrismShot.from_path(project, child))
            continue
        try:
            shots = sorted((c for c in child.iterdir()
                            if c.is_dir() and not c.name.startswith((".", "_"))),
                           key=lambda p: p.name.lower())
        except OSError:
            continue
        found += [PrismShot(project, child.name, s.name) for s in shots]
    if sequence is not None:
        found = [s for s in found if s.sequence == sequence]
    return found


def list_sequences(project) -> list:
    return sorted({s.sequence for s in list_shots(project) if s.sequence}, key=str.lower)


def validate_task(task: str) -> str:
    """Prism task names are free (``Modeling``, ``look_dev``)."""
    return _free_name(task, "task name")


# ---------------------------------------------------------------------------
# Scene files
# ---------------------------------------------------------------------------

def _is_side_file(path: Path) -> bool:
    return path.name.startswith(".") or bool(_PRISM_SIDE_RE.search(path.name))


def _prism_info(path: Path) -> dict:
    """Comment / user / date Prism recorded for a scene file or a publish
    folder (``<scene>versioninfo.json``, ``versioninfo.json``), when it did."""
    if path.is_dir():
        candidates = [path / "versioninfo.json", path / "versioninfo.yml"]
    else:
        stem = path.name[: -len(path.suffix)] if path.suffix else path.name
        candidates = [path.with_name(stem + "versioninfo.json"),
                      path.with_name(stem + "versioninfo.yml")]
    for candidate in candidates:
        if candidate.is_file():
            data = read_prism_config(candidate)
            return {"comment": str(data.get("comment", "") or ""),
                    "user": str(data.get("username") or data.get("user") or ""),
                    "date": data.get("date")}
    return {}


def scene_files(directory: Path) -> list:
    """``[(path, PrismVersion | None), ...]`` — the files of a task folder
    that are not Prism's or ESCALE's own side files."""
    try:
        files = [f for f in directory.iterdir() if f.is_file() and not _is_side_file(f)]
    except OSError:
        return []
    return [(f, version_in(f.name)) for f in sorted(files, key=lambda p: p.name)]


def latest_scene(directory: Path):
    """The newest versioned software file of a task folder, or ``None``."""
    versioned = [(v, f) for f, v in scene_files(directory)
                 if v is not None and filetypes.detect(f).known]
    return max(versioned, key=lambda vf: (vf[0], vf[1].stat().st_mtime))[1] if versioned else None


def scene_filename(entity, department: str, task: str, version, extension: str) -> str:
    """The name the next save gets. The newest file of the task shows the
    way (same name, new version); an empty task copies the pattern of
    another task of the same asset or shot; with nothing to copy it is
    Prism's default, ``<entity>_<task>_v0001``."""
    if not extension.startswith("."):
        extension = "." + extension
    version = PrismVersion(Version.parse(version).major)
    here = entity.scenefiles_path(department, task)
    model = latest_scene(here)
    swap: dict = {}
    if model is None:
        base = entity.path / entity.project.folder("scenefiles")
        for dept in entity.list_departments():
            for other in entity.list_tasks(dept):
                model = latest_scene(base / dept / other)
                if model is not None:
                    swap = {other: task, dept: department}
                    break
            if model is not None:
                break
    if model is None:
        return f"{entity.full_name}_{task}_{version.text}{extension}"
    from escale.core.publish import split_extension

    stem = split_extension(model.name)[0]
    if swap:
        m = list(_VERSION_TOKEN_RE.finditer(stem))[-1]
        head = "_".join(swap.get(tok, tok) for tok in stem[: m.start()].split("_"))
        stem = head + stem[m.start(): m.end()]           # drop any _comment_user tail
    return with_version(stem, version) + extension


# ---------------------------------------------------------------------------
# Publishes: Export/<product>/v0003/
# ---------------------------------------------------------------------------

def version_dirs(product_dir: Path) -> dict:
    """``{3: .../v0003}`` — the version folders of a product (Prism's
    ``master`` folder is not a version)."""
    out: dict = {}
    if not product_dir.is_dir():
        return out
    for child in sorted(product_dir.iterdir(), key=lambda p: p.name):
        m = _VERSION_DIR_RE.match(child.name)
        if child.is_dir() and m:
            out.setdefault(int(m.group(1)), child)
    return out


def publish_files(version_dir: Path) -> list:
    """The files of one publish, the ones in subfolders included (older
    Prism projects put a unit folder in between)."""
    try:
        return sorted((f for f in version_dir.rglob("*")
                       if f.is_file() and not _is_side_file(f)), key=lambda p: str(p).lower())
    except OSError:
        return []


def publish_filename(entity, product: str, source_name: str, version) -> str:
    """``<entity>_<product>_v0003.ext`` — Prism's product file name; a
    frame number or UDIM before the extension is kept."""
    from escale.core.publish import split_extension

    stem, ext = split_extension(source_name)
    m = re.search(r"(\.\d+|\.<UDIM>|\.\$F\d?)$", stem)
    frame = m.group(1) if m else ""
    return f"{entity.full_name}_{product}_{PrismVersion(Version.parse(version).major).text}{frame}{ext}"


def write_publish(entity, product: str, sources: list, version) -> tuple:
    """Copy *sources* into a new ``v0003`` folder; returns (folder, files)."""
    from escale.core.exceptions import PublishError

    version = PrismVersion(Version.parse(version).major)
    product_dir = entity.export_path() / product
    target = product_dir / version.text
    if target.exists():
        raise PublishError(f"{product} {version.text} already exists")
    names = [publish_filename(entity, product, s.name, version) for s in sources]
    if len(set(names)) != len(names):                    # several files: keep their own names
        names = [s.name for s in sources]
    if len(set(names)) != len(names):
        raise PublishError("Two source files would publish under the same name")
    target.mkdir(parents=True)
    copied = []
    for source, name in zip(sources, names):
        shutil.copy2(source, target / name)
        copied.append(target / name)
    return target, copied


def resolve_date(info: dict, fallback: datetime) -> datetime:
    raw = info.get("date") if isinstance(info, dict) else None
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
        try:                                   # Prism 2 stores a Unix time
            return datetime.fromtimestamp(raw)
        except (OverflowError, OSError, ValueError):
            return fallback
    if isinstance(raw, str):
        for fmt in (None, "%d.%m.%y %H:%M:%S", "%d.%m.%Y %H:%M:%S"):
            try:
                return datetime.fromisoformat(raw) if fmt is None else datetime.strptime(raw, fmt)
            except ValueError:
                continue
    return fallback
