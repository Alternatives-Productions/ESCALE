"""Folder layout — the shape of a project on disk, as data you can edit.

A *layout* is the slice of the project config that describes its folders
(:data:`escale.core.config.LAYOUT_KEYS`):

- ``folders`` — role → name for the folders ESCALE relies on (renamable,
  never removable): pipeline, production, assets, shots, scenefiles, export,
  playblasts, renders, textures;
- ``folder_hierarchy`` — the top-level folders, in order (the pipeline and
  production ones plus any number of free folders);
- ``pipeline_subfolders`` — free folders inside the pipeline folder;
- ``production_subfolders`` — assets, shots and any free folder;
- ``entity_subfolders`` — what every asset / shot gets (the role folders
  plus free ones; the textures one is skipped for shots);
- ``asset_category_folders`` — category code → folder name.

This module validates a layout, and applies one to an **existing** project:
role renames move the folders on disk, added folders are created, removed
folders are deleted only when empty (a non-empty one is kept, and reported).
A new project just scaffolds its layout (:func:`folder_ops.scaffold_project`).
"""

from __future__ import annotations

import copy
import logging
import re
from pathlib import Path

from escale.core.config import LAYOUT_KEYS, ROLE_PLACE, Config, normalize_layout

log = logging.getLogger(__name__)

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\- ]*$")


def default_layout() -> dict:
    """THE PROTOCOL's layout (what a new project gets unless told otherwise)."""
    return layout_of(Config.get_default_config())


def layout_of(config: dict) -> dict:
    """A normalized copy of the layout keys of *config*."""
    cfg = normalize_layout(copy.deepcopy(config))
    return {key: copy.deepcopy(cfg[key]) for key in LAYOUT_KEYS}


def with_layout(config: dict, layout: dict) -> dict:
    """*config* with the layout keys replaced by *layout* (normalized)."""
    cfg = copy.deepcopy(config)
    for key in LAYOUT_KEYS:
        if key in layout:
            cfg[key] = copy.deepcopy(layout[key])
    return normalize_layout(cfg)


def valid_name(name: str) -> bool:
    """A folder name ESCALE accepts: no path separators, no leading dot."""
    return bool(_NAME_RE.match(name or "")) and name not in (".", "..")


def validate(layout: dict) -> list[str]:
    """Human-readable problems with *layout* (empty list = fine)."""
    problems: list[str] = []
    lay = normalize_layout(copy.deepcopy(layout))
    folders = lay["folders"]
    for role, name in folders.items():
        if not valid_name(name):
            problems.append(f"'{name or '(empty)'}' is not a valid folder name for {role}")
    for where, roles in (("root", ("pipeline", "production", "library")),
                         ("production", ("assets", "shots")),
                         ("entity", ("scenefiles", "export", "playblasts", "renders", "textures"))):
        names = [folders[r] for r in roles]
        if len(set(names)) != len(names):
            problems.append(f"two {where} folders share the same name ({', '.join(names)})")
    for key, title in (("folder_hierarchy", "top-level folders"),
                       ("pipeline_subfolders", "pipeline subfolders"),
                       ("production_subfolders", "production subfolders"),
                       ("entity_subfolders", "asset / shot subfolders")):
        names = lay[key]
        for name in names:
            if not valid_name(name):
                problems.append(f"'{name or '(empty)'}' is not a valid folder name ({title})")
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            problems.append(f"duplicate {title}: {', '.join(dup)}")
    cats = lay["asset_category_folders"]
    for code, name in cats.items():
        if not valid_name(str(name)):
            problems.append(f"'{name or '(empty)'}' is not a valid folder name (category {code})")
    cat_names = list(cats.values())
    if len(set(cat_names)) != len(cat_names):
        problems.append("two asset categories share the same folder name")
    return problems


def renamed_roles(old: dict, new: dict) -> dict:
    """*new* normalized, with a role's old name replaced by its new one in
    the free lists too — so renaming ``03_production`` to ``work`` does not
    leave a stray ``03_production`` entry behind."""
    out = copy.deepcopy(new)
    out["folders"] = {**old["folders"], **(out.get("folders") or {})}
    for key, places in (("folder_hierarchy", ("root",)),
                        ("production_subfolders", ("production",)),
                        ("entity_subfolders", ("entity", "asset"))):
        table = {old["folders"][r]: out["folders"][r] for r in old["folders"]
                 if ROLE_PLACE[r] in places and old["folders"][r] != out["folders"][r]}
        names = [table.get(str(n), str(n)) for n in (out.get(key) or [])]
        out[key] = list(dict.fromkeys(names))     # dedupe, order kept
    return normalize_layout(out)


# -- applying a layout to a project that exists on disk --------------------

def _entity_dirs(project, layout: dict) -> list[Path]:
    """Every asset and shot folder of *project* as *layout* names them."""
    root = project.root
    folders = layout["folders"]
    production = root / folders["production"]
    out: list[Path] = []
    assets = production / folders["assets"]
    if assets.is_dir():
        for cat in assets.iterdir():
            if cat.is_dir() and not cat.name.startswith("."):
                out.extend(p for p in cat.iterdir()
                           if p.is_dir() and not p.name.startswith("."))
    shots = production / folders["shots"]
    if shots.is_dir():
        for seq in shots.iterdir():
            if seq.is_dir() and not seq.name.startswith("."):
                out.extend(p for p in seq.iterdir()
                           if p.is_dir() and not p.name.startswith("."))
    return out


def _rename(old: Path, new: Path, report: list[str], what: str) -> bool:
    """Rename a folder on disk; False (and a report line) when it can't."""
    if old == new:
        return True
    if not old.exists():
        return True                      # nothing on disk yet — the config just changes
    if new.exists():
        report.append(f"{what}: cannot rename {old.name} → {new.name}, {new.name} already exists")
        return False
    old.rename(new)
    log.info("renamed %s -> %s", old, new)
    return True


def _remove_if_empty(path: Path, report: list[str], what: str) -> bool:
    if not path.exists():
        return True
    if not path.is_dir():
        report.append(f"{what}: {path.name} is a file, left alone")
        return False
    if any(path.iterdir()):
        report.append(f"{what}: {path.name} is not empty, kept")
        return False
    path.rmdir()
    log.info("removed empty folder %s", path)
    return True


def apply(project, new_layout: dict) -> list[str]:
    """Change *project*'s folders to *new_layout* — on disk and in its
    config (saved). Returns the list of things that could **not** be done
    (each kept as it was, in the config too), empty when all went well.

    Order: role folders are renamed first (top-level, then inside the
    production folder, then inside every asset and shot), category folders
    renamed, then free folders are added, and removed when empty.
    """
    old = layout_of(project.config)
    new = renamed_roles(old, new_layout)
    problems = validate(new)
    if problems:
        raise ValueError("; ".join(problems))
    report: list[str] = []
    root = project.root

    # 1. role folders — rename, keeping the old name on refusal
    cur = copy.deepcopy(old)          # what is on disk right now, as we go
    for role in ("pipeline", "production", "library"):
        if not _rename(root / cur["folders"][role], root / new["folders"][role],
                       report, role):
            new["folders"][role] = cur["folders"][role]
        cur["folders"][role] = new["folders"][role]
    production = root / cur["folders"]["production"]
    for role in ("assets", "shots"):
        if not _rename(production / cur["folders"][role],
                       production / new["folders"][role], report, role):
            new["folders"][role] = cur["folders"][role]
        cur["folders"][role] = new["folders"][role]
    entity_roles = [r for r, where in ROLE_PLACE.items() if where in ("entity", "asset")]
    entities = _entity_dirs(project, cur)
    for role in entity_roles:
        old_name, new_name = cur["folders"][role], new["folders"][role]
        if old_name == new_name:
            continue
        ok = True
        for entity in entities:
            if not _rename(entity / old_name, entity / new_name, report,
                           f"{role} in {entity.name}"):
                ok = False
        if not ok:
            # some entities kept the old name: keep it in the config so
            # ESCALE still finds them; the renamed ones are renamed back
            for entity in entities:
                _rename(entity / new_name, entity / old_name, report, role)
            new["folders"][role] = old_name
        cur["folders"][role] = new["folders"][role]

    # 2. category folders
    assets_root = production / cur["folders"]["assets"]
    for code, old_name in old["asset_category_folders"].items():
        new_name = new["asset_category_folders"].get(code, old_name)
        if not _rename(assets_root / old_name, assets_root / new_name, report,
                       f"category {code}"):
            new["asset_category_folders"][code] = old_name
    for code, name in new["asset_category_folders"].items():
        if code not in old["asset_category_folders"]:
            _mkdir(assets_root / name)

    # 3. free lists: role names are translated old → new before comparing
    def translate(names: list[str], place: tuple[str, ...]) -> list[str]:
        table = {old["folders"][r]: new["folders"][r] for r in old["folders"]
                 if ROLE_PLACE[r] in place}
        return [table.get(n, n) for n in names]

    def sync(base: Path, old_names: list[str], new_names: list[str], what: str,
             key: str) -> None:
        for name in new_names:
            if name not in old_names:
                _mkdir(base / name)
        for name in old_names:
            if name not in new_names and not _remove_if_empty(base / name, report, what):
                new[key].append(name)

    sync(root, translate(old["folder_hierarchy"], ("root",)), new["folder_hierarchy"],
         "top-level folder", "folder_hierarchy")
    pipeline = root / cur["folders"]["pipeline"]
    sync(pipeline, old["pipeline_subfolders"], new["pipeline_subfolders"],
         "pipeline subfolder", "pipeline_subfolders")
    sync(production, translate(old["production_subfolders"], ("production",)),
         new["production_subfolders"], "production subfolder", "production_subfolders")
    old_entity = translate(old["entity_subfolders"], ("entity", "asset"))
    textures = cur["folders"]["textures"]
    for entity in entities:
        is_shot = entity.parent.parent == production / cur["folders"]["shots"]
        wanted = [n for n in new["entity_subfolders"] if not (is_shot and n == textures)]
        had = [n for n in old_entity if not (is_shot and n == textures)]
        for name in wanted:
            if name not in had:
                _mkdir(entity / name)
        for name in had:
            if name not in wanted and not _remove_if_empty(
                    entity / name, report, f"subfolder of {entity.name}"):
                if name not in new["entity_subfolders"]:
                    new["entity_subfolders"].append(name)

    # 4. config — written into the (possibly renamed) pipeline folder
    for key in LAYOUT_KEYS:
        project.config[key] = new[key]
    normalize_layout(project.config)
    project.save_config()
    log.info("layout applied to %s (%d problem(s))", project.name, len(report))
    return report


def _mkdir(path: Path) -> None:
    """mkdir -p, logged (kept tiny so the module stays free of folder_ops)."""
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        log.info("created folder %s", path)


__all__ = ["default_layout", "layout_of", "with_layout", "renamed_roles",
           "valid_name", "validate", "apply", "LAYOUT_KEYS"]
