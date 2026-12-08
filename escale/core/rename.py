"""Rename what already exists to the project's naming convention.

Changing a rule never renames anything by itself: new saves and new
publishes follow the new rule, older files keep the name they were given
and stay readable. This module is the deliberate second step — **an action
a person launches**, after seeing what it would do:

- :func:`plan` walks the project and lists every scene file and every
  published file whose name is not the one the convention gives today,
  with the name it would get;
- :func:`apply` renames them, and keeps the publishes' notes in step.

What it covers: the **scene files** of every task (their version number,
their notes and their place do not change — only the name) and the
**published files** of every product. What it leaves alone, each with its
reason in the plan: a publish made of several different files (a USD
package and the layers it points at — renaming them would cut the links
between them), and a file whose new name is already taken. Folders are not
renamed; assets and shots are not either (their patterns are locked once
they exist).

Renaming a file changes its path: **anything that points at it — a scene
that references a publish, a package built from it — will not find it any
more.** That is why this is never automatic. No Qt here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from escale.core import convention as core_convention
from escale.core import versioning
from escale.core.config import Config
# members, not the module: ``from escale.core import publish`` is a function
from escale.core.publish import (PUBLISHES_KEY, _minor_key, list_publishes, main_files,
                                 published_names, split_extension, split_frame)

log = logging.getLogger(__name__)

SCENE, PUBLISH = "scene", "publish"


@dataclass
class Rename:
    """One file and the name the convention gives it today."""

    kind: str                  # scene | publish
    entity: str                # the asset's or shot's full name
    where: str                 # "modeling / main", "usdModeling v01.003"
    path: Path                 # the file as it is
    new_name: str              # the name it would get
    skip: str = ""             # why it is left alone, when it is
    minor: int = 0             # publish: the minor its note is kept under

    @property
    def old_name(self) -> str:
        return self.path.name

    @property
    def target(self) -> Path:
        return self.path.with_name(self.new_name)


def _entities(project) -> list:
    return list(project.list_assets()) + list(project.list_shots())


def _scene_items(entity, conv) -> list:
    out = []
    for department in entity.list_departments():
        for task in entity.list_tasks(department):
            for info in versioning.list_versions(entity, department, task):
                _stem, extension = split_extension(info.filename)
                try:
                    parsed = conv.parse_scene(info.filename, entity.full_name)
                    extension = parsed["extension"] or extension
                except Exception:
                    pass
                wanted = conv.scene_filename(entity.full_name, department, task,
                                             info.version, extension)
                if wanted != info.filename:
                    out.append(Rename(SCENE, entity.full_name, f"{department} / {task}",
                                      Path(info.path), wanted))
    return out


def _publish_items(entity, conv) -> list:
    out = []
    for info in list_publishes(entity):
        files = sorted(Path(f) for f in info.files)
        if not files:
            continue
        where = f"{info.product_type} {info.version.text}"
        digits = conv.digits
        bases = set()
        for f in files:
            stem, _ext = split_extension(f.name)
            bases.add(split_frame(stem, digits)[0])
        main = info.main if info.main is not None else None
        if main is None and len(bases) > 1:
            found = main_files(files)
            main = found[0] if len(found) == 1 else None
        wanted = published_names(entity, info.product_type, files, info.version.minor, main)
        changed = [(f, name) for f, name in zip(files, wanted) if f.name != name]
        if not changed:
            continue
        several = len(bases) > 1
        for f, name in changed:
            out.append(Rename(
                PUBLISH, entity.full_name, where, f, name, minor=info.version.minor,
                skip=("several files that point at each other: renaming them would cut "
                      "their links" if several else "")))
    return out


def plan(project) -> list:
    """Every file of *project* whose name is not the convention's today.
    Items with ``skip`` set are shown but not renamed."""
    if getattr(project, "is_prism", False):
        return []
    conv = core_convention.of(project)
    items: list = []
    for entity in _entities(project):
        try:
            items += _scene_items(entity, conv)
            items += _publish_items(entity, conv)
        except Exception:                        # one odd folder must not hide the rest
            log.warning("rename plan: %s could not be read", entity.full_name, exc_info=True)
    taken: dict = {}
    for item in items:                           # two files must never land on one name
        if item.skip:
            continue
        key = str(item.target)
        if item.target.exists() or key in taken:
            item.skip = "a file already has that name"
        taken[key] = True
    return items


def apply(project, items) -> dict:
    """Rename the *items* of a :func:`plan` (those not skipped). Nothing is
    ever overwritten; a file that cannot be renamed is reported and left
    as it was. Returns ``{"renamed": [...], "failed": [(item, why), ...]}``."""
    renamed, failed = [], []
    notes: dict = {}                             # publish folder -> {minor: {old: new}}
    for item in items:
        if item.skip:
            continue
        try:
            if item.target.exists():
                raise OSError("a file already has that name")
            item.path.rename(item.target)
        except OSError as exc:
            failed.append((item, str(exc)))
            continue
        renamed.append(item)
        if item.kind == PUBLISH:
            notes.setdefault(item.path.parent, {}).setdefault(item.minor, {})[
                item.old_name] = item.new_name
    for folder, minors in notes.items():         # the publishes' notes follow the names
        try:
            meta = Config.get_entity_metadata(folder)
            publishes = meta.get(PUBLISHES_KEY)
            if not isinstance(publishes, dict):
                continue
            for minor, names in minors.items():
                entry = publishes.get(_minor_key(minor))
                if not isinstance(entry, dict):
                    continue
                if isinstance(entry.get("files"), list):
                    entry["files"] = [names.get(n, n) for n in entry["files"]]
                if entry.get("main") in names:
                    entry["main"] = names[entry["main"]]
            Config.set_entity_metadata(folder, {PUBLISHES_KEY: publishes})
        except Exception:
            log.warning("publish note not updated in %s", folder, exc_info=True)
    log.info("renamed %d file(s) to the convention, %d failed", len(renamed), len(failed))
    return {"renamed": renamed, "failed": failed}
