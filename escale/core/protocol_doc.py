"""The rest of THE PROTOCOL, written out from the code: the software files,
the task statuses and the folder hierarchy.

``convention_doc.py`` writes the naming convention; this module writes the
chapters that follow it on the same page, the same way — **from what the
code already knows**, never from a list typed a second time:

- *Software files* from ``filetypes.DCC_TYPES`` (the softwares whose files
  ESCALE lists);
- *Task statuses* from ``status.py`` (the statuses, their names, their
  meaning, what counts as approved, how completion is counted);
- *Project root*, *Asset folder* and *Shot folder* from the folder ROLES of
  ``config.py`` and **the project's own layout** — so a project that renamed
  a folder reads its own folder names.

What the code cannot know is said once, here: what each software is used
for (`SOFTWARE_USE`), what THE PROTOCOL's free folders are meant for
(`ROOT_MEANING`, `PIPELINE_MEANING`), and who sets which status in the
studio (a habit ESCALE does not check — the page says so).

:func:`chapters` returns chapters shaped like ``convention_doc``'s, each
with the ``part`` of THE PROTOCOL it belongs to. One more kind of block is
used here, ``tree``: a folder tree, ``{"caption", "rows": [(depth, name,
what)]}``. No Qt here.
"""

from __future__ import annotations

from escale.core import filetypes, naming, status
from escale.core.config import (FOLDER_ROLES, PRESET_SCENES_DIR, ROLE_HINT,
                                SEQUENCE_LIBRARY_DIR, SHOT_RESOURCES_DIR, Config,
                                folder_name)

PART_NAMING = "Naming convention"
PART_STATUSES = "Task statuses"
PART_FOLDERS = "Folder hierarchy"
PARTS = (PART_NAMING, PART_STATUSES, PART_FOLDERS)
WHERE_TO_EDIT_FOLDERS = "ESCALE › Settings › Project › Folder structure"

# What each software of ``filetypes.DCC_TYPES`` is used for in the studio.
SOFTWARE_USE = {
    "houdini": "Scene building (Solaris), FX, lookdev, rendering",
    "maya": "Modeling, rigging, animation",
    "blender": "Modeling, sculpt, previs",
    "max": "Modeling",
    "mari": "Texture painting",
    "painter": "Texture painting",
    "designer": "Procedural materials",
    "instamat": "Procedural materials",
    "photoshop": "Textures, matte painting, concept",
    "nuke": "Compositing",
    "resolve": "Grading, conform, delivery",
}

# THE PROTOCOL's top folders that have no role in the code: what they are for.
ROOT_MEANING = {
    "02_preproduction": "what is made to build the film: design, storyboard, script",
    "05_deliverables": "what is shown and delivered: edits, presentations, their updates",
    "06_environment": "variables and items shared with other projects",
}
# THE PROTOCOL's pipeline subfolders: what each is for, and whether ESCALE
# reads it today (said on the page: a folder nothing reads is still a place
# to keep things, not a switch).
PIPELINE_MEANING = {
    "plugin": ("plugins for this project only", False),
    "hooks": ("small scripts to run at a save, a publish, an export", False),
    PRESET_SCENES_DIR: ("template scenes, one subfolder per category; offered from a "
                        "task folder's right-click menu", True),
    "HDA": ("Houdini digital assets for this project only; Houdini loads them when it "
            "is started from ESCALE", True),
    "customAssets": ("what the template scenes need to open complete (a light rig, a "
                     "lookdev stage)", False),
    "commands": ("scripts to run by hand on the project (batch renames, batch exports)",
                 False),
    "thumbnails": ("the project's own icons and logo", False),
}
# Who sets what — THE PROTOCOL's habit; ESCALE lets anyone set any status.
WHO_SETS = (
    ("coordinators", ("ready", "omit")),
    ("artists", ("wip", "review")),
    ("supervisors", ("retake", "cbb", "done")),
)


def _label(key: str) -> str:
    return status.STATUS_LABELS[key][0]


def _share(weight: float) -> str:
    """A completion weight as people say it: ``half``, ``all of it``."""
    return {0.0: "nothing", 0.25: "a quarter", 0.5: "half", 0.75: "three quarters",
            1.0: "all of it"}.get(float(weight), f"{round(weight * 100)} %")


def _names(keys) -> str:
    """``*Done* and *Could Be Better*`` — statuses named in a sentence."""
    words = [f"*{_label(k)}*" for k in keys]
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def software_blocks() -> list:
    """The softwares whose files ESCALE lists, and what is not a scene."""
    rows = [[label, " ".join(f"`{e}`" for e in exts), SOFTWARE_USE.get(key, "")]
            for key, (label, exts) in filetypes.DCC_TYPES.items()]
    count = len(filetypes.DCC_TYPES)
    return [
        ("p", f"THE PROTOCOL is built on **{count} softwares**. A task folder holds work "
              "files only, and ESCALE lists a file there only if it belongs to one of "
              "them; *All files* shows the rest."),
        ("table", {"head": ["Software", "Files", "Used for"], "rows": rows,
                   "mono": [], "caption": "The softwares THE PROTOCOL is built on"}),
        ("list", [
            "A work file named by the *Scene file* rule is a **version**: ESCALE saves "
            "the next one, publishes from it, and shows who saved it, when and why.",
            "A digital asset (`.hda`, `.sbsar`) is not a scene: it keeps its name and is "
            "listed without a version.",
            "Versions are never numbered by hand.",
        ]),
    ]


def status_blocks() -> list:
    """The task statuses, from ``core/status.py``."""
    order = status.STATUSES
    weights = status.WEIGHTS
    rows = []
    for key in order:
        counts = "left out of the count" if key not in weights else _share(weights[key])
        rows.append([_label(key), status.STATUS_MEANING[key], counts])
    main_line = [k for k in ("todo", "ready", "wip", "review", "done") if k in order]
    approved = [k for k in order if k in status.APPROVED]
    who = []
    for people, keys in WHO_SETS:
        keys = [k for k in keys if k in order]
        if keys:
            who.append(f"{people.capitalize()} set {_names(keys)}.")
    by_share: dict = {}
    for key in order:
        if key in weights:
            by_share.setdefault(weights[key], []).append(key)
    counted = "; ".join(f"{_names(keys)} count{'s' if len(keys) == 1 else ''} for "
                        f"{_share(weight)}"
                        for weight, keys in sorted(by_share.items(), reverse=True))
    left_out = [k for k in order if k not in weights]
    return [
        ("p", f"One vocabulary for the state of a task — a department of an asset or a "
              f"shot, or one task inside it — everywhere: in ESCALE, in reviews, in "
              f"dailies. **{len(order)} statuses**, in the order the work goes through "
              "them."),
        ("table", {"head": ["Status", "Meaning", "Counts for"], "rows": rows, "mono": [],
                   "caption": "The statuses"}),
        ("p", "**How they flow.** " + " → ".join(_label(k) for k in main_line) + ". "
              f"A review answers with *{_label('done')}*, *{_label('retake')}* or "
              f"*{_label('cbb')}*: "
              f"*{_label('retake')}* sends the work back to *{_label('wip')}*; "
              f"*{_label('cbb')}* is an approval — the work moves on, and the note stays "
              f"as a retake to do if time allows. *{_label('omit')}* can be set from "
              "anywhere: the plan changed, the task is not needed any more."),
        ("list", [
            "One status per task, never two.",
            f"A status change is a message: a *{_label('retake')}* without a comment is "
            "not a retake. Write what to change where the team reads it.",
        ] + who + [
            "ESCALE does not check who sets a status: anyone who opens the project can. "
            "The line above is the studio's habit.",
        ]),
        ("p", "**What ESCALE sets by itself.** A department with no version is "
              f"*{_label('todo')}*; with versions it is *{_label('wip')}*; once one of "
              f"its products is published it is *{_label('done')}*. A status set by hand "
              "always wins over these. A task has the status of its department unless "
              "it is given its own."),
        ("list", [
            f"{_names(approved)} mean **approved**: the scene files of that department "
            "read *Approved*.",
            f"**Completion** of an asset or a shot: {counted}."
            + (f" {_names(left_out)} departments are left out of the count."
               if left_out else ""),
            "A status set by hand is kept in the asset's or shot's own `.escale.yaml`; "
            "*Automatic* in the status menu goes back to what ESCALE works out.",
        ]),
    ]


def _layout(project) -> dict:
    config = dict(Config.get_default_config())
    own = getattr(project, "config", None) or {}
    for key in ("folders", "folder_hierarchy", "pipeline_subfolders",
                "production_subfolders", "entity_subfolders", "asset_category_folders",
                "departments", "tasks", "asset_categories"):
        if own.get(key):
            config[key] = own[key]
    return config


def folder_chapters(project=None, examples: dict | None = None, digits=None) -> list:
    """*Project root*, *Asset folder*, *Shot folder* — the project's own
    layout (THE PROTOCOL's without a project, and for a Prism project, which
    keeps Prism's folders). *digits* = ``(major, counter)`` digits of the
    project's versions, for the folders that carry one."""
    prism = bool(getattr(project, "is_prism", False))
    config = _layout(None if prism else project)
    ex = examples or {}
    here = "in this project" if project is not None and not prism else "in THE PROTOCOL"
    major_d, counter_d = digits or (naming.MAJOR_PAD, 4)
    major_folder, counter_folder = "v" + "#" * major_d, "v" + "#" * counter_d
    name = lambda role: folder_name(config, role)                 # noqa: E731
    by_name = {name(role): role for role, _d, _w, _h in FOLDER_ROLES}
    defaults = {role: default for role, default, _w, _h in FOLDER_ROLES}
    renamed = [f"`{default}` is `{name(role)}` here"
               for role, default in defaults.items() if name(role) != default]
    departments = config.get("departments") or {}
    tasks = (config.get("tasks") or {}).get("default") or ["main"]
    categories = config.get("asset_categories") or list(naming.ASSET_CATEGORIES)
    category_folders = config.get("asset_category_folders") or {}

    # -- the project's root ---------------------------------------------------------
    root_rows = []
    for folder in config["folder_hierarchy"]:
        role = by_name.get(folder)
        what = ROLE_HINT[role] if role else ROOT_MEANING.get(folder, "this project's own")
        root_rows.append((0, f"{folder}/", what))
        if role == "pipeline":
            root_rows.append((1, "project_config.yaml",
                              "the project's settings: names, folders, departments"))
            for sub in config.get("pipeline_subfolders") or []:
                meaning, read = PIPELINE_MEANING.get(sub, ("this project's own", False))
                root_rows.append((1, f"{sub}/", meaning if read else
                                  f"{meaning} (not read by ESCALE yet)"))
        elif role == "production":
            for sub in config.get("production_subfolders") or []:
                sub_role = by_name.get(sub)
                root_rows.append((1, f"{sub}/", ROLE_HINT[sub_role] if sub_role
                                  else "this project's own"))
                if sub_role == "assets":
                    for code in categories:
                        root_rows.append((2, f"{category_folders.get(code, code)}/",
                                          f"the `{code}` assets"))
                elif sub_role == "shots":
                    root_rows.append((2, "<sequence>/", "one folder per sequence"))
    library_rows = [
        ["project", f"{name('library')}/<category>/", "everybody"],
        ["sequence", f"{name('shots')}/<sequence>/{SEQUENCE_LIBRARY_DIR}/<category>/",
         "the shots of that sequence"],
        ["shot", f"<shot>/{SHOT_RESOURCES_DIR}/<category>/", "that shot"],
        ["asset", f"<asset>/{name('textures')}/<category>/", "that asset"],
    ]
    root = [
        ("p", "A project is one folder. Everything ESCALE needs is found from the "
              "folders below: **the folders are the database**, and the small "
              "`.escale.yaml` notes beside the files hold the rest (who, when, why, the "
              "statuses set by hand)."),
        ("tree", {"caption": "The project's folder", "rows": root_rows}),
        ("list", [
            f"`{name('production')}` is the folder ESCALE browses; `{name('pipeline')}` "
            "holds the project's settings.",
            "The folders ESCALE relies on are known by their **role**, not their name: a "
            f"project may rename them ({WHERE_TO_EDIT_FOLDERS}) and add its own. A "
            "folder is removed from there only when it is empty.",
        ] + ([f"**In this project**: {'; '.join(renamed)}."] if renamed else [])),
        ("p", "**Where resources go.** HDRIs, texture packs, scans, references: what the "
              "work leans on without being the work. They are kept at four levels, the "
              "closest to where they are used."),
        ("table", {"head": ["Level", "Folder", "For"], "rows": library_rows, "mono": [1],
                   "caption": "The Library's four levels"}),
    ]
    if prism:
        root.insert(1, ("note", "This project keeps Prism's own folders. THE PROTOCOL's "
                                "are shown here for reference."))

    # -- an asset's folder -----------------------------------------------------------
    asset = ex.get("asset") or "XXX_char_assetName"
    scene = ex.get("scene") or f"{asset}_modeling_main_v01.001.hip"
    first_category = categories[0] if categories else "char"
    asset_home = (f"{name('production')}/{name('assets')}/"
                  f"{category_folders.get(first_category, first_category)}/{asset}/")

    def entity_rows(kind: str, scene_name: str, department: str) -> list:
        rows = [(0, ".escale.yaml", "who made it and when, the statuses set by hand")]
        for folder in config.get("entity_subfolders") or []:
            role = by_name.get(folder)
            if kind == "shot" and role == "textures":
                continue
            rows.append((0, f"{folder}/", ROLE_HINT[role] if role else "this project's own"))
            if role == "scenefiles":
                rows.append((1, f"{department}/", "a department"))
                rows.append((2, f"{tasks[0]}/", "a task"))
                rows.append((3, scene_name, "a version"))
                rows.append((3, ".escale.yaml", "who saved each version, when, its comment"))
            elif role == "export":
                rows.append((1, "<product>/", "one folder per product"))
                rows.append((2, f"{major_folder}/",
                             "a major version; the files end with their minor"))
            elif role == "renders":
                rows.append((1, "<identifier>/", "one folder per identifier"))
                rows.append((2, f"{counter_folder}/",
                             "one folder per publish of that identifier"))
            elif role == "textures":
                rows.append((1, "v####/", "a texture set, versioned as a whole"))
                rows.append((1, "<category>/", "the asset's own resources (the Library)"))
        if kind == "shot":
            rows.append((0, f"{SHOT_RESOURCES_DIR}/", "the shot's own resources (the Library)"))
        return rows

    asset_departments = departments.get("asset") or []
    asset_blocks = [
        ("path", asset_home),
        ("tree", {"caption": "Inside an asset",
                  "rows": entity_rows("asset", scene, (asset_departments or ["modeling"])[0])}),
        ("list", [
            f"`{name('scenefiles')}/<department>/<task>/` is where the work files are. "
            f"Every department starts with a `{tasks[0]}` task; departments are "
            "lowercase folders, the same word as in the file names.",
            f"The departments of an asset {here}: "
            + (", ".join(f"`{d}`" for d in asset_departments) or "none set") + ".",
            f"`{name('export')}/` is where publishes go; a publish is what makes a "
            f"department *{_label('done')}*.",
            f"An asset category may hold **sub-folders that group assets** "
            f"(`crowd/elite/`), {naming.MAX_FOLDER_DEPTH} levels at most. They never "
            "appear in a name: a folder named like an asset is an asset, anything else "
            "under a category is a sub-folder.",
        ]),
    ]

    # -- a shot's folder ---------------------------------------------------------------
    shot = ex.get("shot") or "sq0010_sh0020"
    sequence = ex.get("sequence") or "sq0010"
    shot_departments = departments.get("shot") or []
    shot_dept = "animation" if "animation" in shot_departments else \
        (shot_departments or ["layout"])[0]
    shot_scene = ex.get("shot_scene") or f"{shot}_{shot_dept}_{tasks[0]}_v01.001.hip"
    shot_blocks = [
        ("path", f"{name('production')}/{name('shots')}/{sequence}/{shot}/"),
        ("tree", {"caption": "Inside a shot",
                  "rows": entity_rows("shot", shot_scene, shot_dept)}),
        ("list", [
            "A shot is filed under its sequence. It has the same folders as an asset, "
            f"**without `{name('textures')}`**: a shot has no textures of its own.",
            f"The departments of a shot {here}: "
            + (", ".join(f"`{d}`" for d in shot_departments) or "none set") + ".",
            f"`{SEQUENCE_LIBRARY_DIR}/` beside the shots of a sequence holds the "
            "resources of that sequence (the underscore keeps it from being read as a "
            "shot).",
        ]),
    ]
    return [
        {"id": "root", "title": "Project root", "blocks": root, "part": PART_FOLDERS},
        {"id": "assetfolder", "title": "Asset folder", "blocks": asset_blocks,
         "part": PART_FOLDERS},
        {"id": "shotfolder", "title": "Shot folder", "blocks": shot_blocks,
         "part": PART_FOLDERS},
    ]


def chapters(project=None, examples: dict | None = None, digits=None) -> list:
    """The chapters that follow the naming ones: *Software files* (still
    part of the naming convention), *Task statuses*, then the folders."""
    return [
        {"id": "software", "title": "Software files", "blocks": software_blocks(),
         "part": PART_NAMING},
        {"id": "statuses", "title": "Task statuses", "blocks": status_blocks(),
         "part": PART_STATUSES},
    ] + folder_chapters(project, examples, digits)
