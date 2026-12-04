"""The context of a file — which asset or shot, department and task it is in.

A scene opened from ESCALE lives *somewhere*: the scene ``ADP_char_
spaceMarine_modeling_main_v01.004.hip`` is in the environment of the asset
spaceMarine, department modeling, task main. That is what lets a tool inside
the DCC bring things in and write things out **at the right place** without
asking — the way an "oz" / "rez" environment does in larger pipelines.

:func:`context_of` reads that context **from the path alone** (disk is the
database: no state file, nothing to keep in step) and :func:`environment`
spells it as environment variables every DCC plugin hands to the software
it starts:

====================  ==================================================
variable              example
====================  ==================================================
``ESCALE_PROJECT``    ``/mnt/projects/ADEPT`` — the project folder
``ESCALE_PROJECT_NAME``  ``ADEPT``
``ESCALE_KIND``       ``asset`` or ``shot``
``ESCALE_ENTITY``     ``ADP_char_spaceMarine`` — the asset's or shot's name
``ESCALE_ENTITY_ID``  its folder from the project, forward slashes
``ESCALE_ENTITY_PATH``  its folder, absolute
``ESCALE_CATEGORY``   ``char`` (assets) · ``ESCALE_SEQUENCE`` ``sq0010`` (shots)
``ESCALE_DEPARTMENT`` ``modeling``
``ESCALE_TASK``       ``main``
``ESCALE_VERSION``    ``v01.004`` — the version of the scene file, if any
====================  ==================================================

Only what applies is set: a file that is not inside an asset or shot gets
the project variables and nothing else. Pure Python, no Qt.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from escale.core import naming
from escale.core.config import Config
from escale.core.entity import Asset, Shot, is_asset

PREFIX = "ESCALE_"
VARIABLES = ("PROJECT", "PROJECT_NAME", "KIND", "ENTITY", "ENTITY_ID", "ENTITY_PATH",
             "CATEGORY", "SEQUENCE", "DEPARTMENT", "TASK", "VERSION")


@dataclass
class Context:
    """Where a file is, as far as the path tells."""
    project: object
    entity: object = None            # Asset | Shot | None
    department: str = ""
    task: str = ""
    version: str = ""                # "v01.004", "" when the file has none

    @property
    def kind(self) -> str:
        if self.entity is None:
            return ""
        return "asset" if is_asset(self.entity) else "shot"

    @property
    def entity_id(self) -> str:
        if self.entity is None:
            return ""
        return Path(os.path.relpath(self.entity.path, self.project.root)).as_posix()


def find_project_root(path) -> Path | None:
    """The project a file belongs to: the first folder above it that holds an
    ESCALE project config."""
    if not path:
        return None
    here = Path(os.path.abspath(str(path)))
    for folder in (here, *here.parents):
        try:
            if folder.is_dir() and Config.find(folder) is not None:
                return folder
        except OSError:
            continue
    return None


def _under(path: Path, parent: Path):
    try:
        return path.relative_to(Path(os.path.abspath(parent))).parts
    except ValueError:
        return None


def entity_at(project, path):
    """The asset or shot whose folder is *path* or contains it, else None.
    An asset may be filed in sub-folders of its category (or, in a Prism
    project, in any folders): it is the first folder down the path that
    reads as one."""
    path = Path(os.path.abspath(str(path)))
    parts = _under(path, project.assets_root)
    if parts is not None:
        base = Path(os.path.abspath(project.assets_root))
        prism = bool(getattr(project, "is_prism", False))
        roles = {project.folder(r).lower() for r in
                 ("scenefiles", "export", "playblasts", "renders", "textures")}
        for depth in range(1 if prism else 2, len(parts) + 1):
            folder = base.joinpath(*parts[:depth])
            try:
                found = Asset.from_path(project, folder)
            except Exception:
                continue
            if prism:        # a Prism asset is a folder holding the role folders
                try:
                    inside = {c.name.lower() for c in folder.iterdir() if c.is_dir()}
                except OSError:
                    continue
                if not (inside & roles):
                    continue
            if Path(os.path.abspath(found.path)) == folder:
                return found
        return None
    parts = _under(path, project.shots_root)
    if parts is not None and len(parts) >= 2:
        base = Path(os.path.abspath(project.shots_root))
        for depth in (2, 1):                 # <sequence>/<shot>, or a flat <seq>-<shot>
            if len(parts) < depth:
                continue
            folder = base.joinpath(*parts[:depth])
            try:
                found = Shot.from_path(project, folder)
            except Exception:
                continue
            if Path(os.path.abspath(found.path)) == folder:
                return found
    return None


def context_of(path, project=None) -> Context | None:
    """The context of *path* (a scene file, or any file or folder of the
    project). ``None`` when it is in no ESCALE project."""
    if project is None:
        root = find_project_root(path)
        if root is None:
            return None
        from escale.core.project import Project
        try:
            project = Project.load(root)
        except Exception:
            return None
    ctx = Context(project=project)
    entity = entity_at(project, path)
    if entity is None:
        return ctx
    ctx.entity = entity
    here = Path(os.path.abspath(str(path)))
    parts = _under(here, Path(entity.path) / project.folder("scenefiles")) or ()
    is_file = here.suffix != "" and not here.is_dir()
    folders = parts[:-1] if is_file else parts
    if len(folders) >= 1:
        ctx.department = folders[0]
    if len(folders) >= 2:
        ctx.task = folders[1]
    if is_file:
        version = None
        if getattr(project, "is_prism", False):
            from escale.core import prism
            version = prism.version_in(here.name)
        else:
            version = naming.guess_version(here.name)
        ctx.version = version.text if version is not None else ""
    return ctx


def environment(path=None, project=None, context: Context | None = None) -> dict:
    """The ``ESCALE_*`` variables for a file (see the module text): what a
    DCC plugin adds to the environment of the software it starts on that
    file. Empty when the file is in no project."""
    ctx = context or (context_of(path, project) if path is not None else None)
    if ctx is None:
        if project is None:
            return {}
        ctx = Context(project=project)
    env = {"PROJECT": Path(ctx.project.root).as_posix(),
           "PROJECT_NAME": str(ctx.project.name or "")}
    if ctx.entity is not None:
        env.update({
            "KIND": ctx.kind,
            "ENTITY": ctx.entity.full_name,
            "ENTITY_ID": ctx.entity_id,
            "ENTITY_PATH": Path(ctx.entity.path).as_posix(),
        })
        if ctx.kind == "asset":
            env["CATEGORY"] = str(getattr(ctx.entity, "category", "") or "")
        else:
            env["SEQUENCE"] = str(getattr(ctx.entity, "sequence", "") or "")
        if ctx.department:
            env["DEPARTMENT"] = ctx.department
        if ctx.task:
            env["TASK"] = ctx.task
        if ctx.version:
            env["VERSION"] = ctx.version
    return {PREFIX + key: value for key, value in env.items()}


def cleared() -> dict:
    """Every context variable set to empty — to wipe the context of a scene
    before setting the next one's (a variable left from the previous scene
    would point the tools at the wrong asset)."""
    return {PREFIX + key: "" for key in VARIABLES}
