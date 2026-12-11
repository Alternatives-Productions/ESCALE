"""Colour management — one OpenColorIO configuration for the whole project.

A project picks **one OCIO configuration**; every software ESCALE starts
receives it, so Houdini, and later Blender, Nuke and Maya, all show and
convert colours the same way. Nothing is set inside a software by hand.

**How a software is told.** Through the three environment variables
OpenColorIO itself defines, which those softwares read when they start:

- ``OCIO`` — the configuration: a ``.ocio`` file, or the name of one of the
  configurations built into OpenColorIO (``ocio://…``, OCIO 2.2 and later);
- ``OCIO_ACTIVE_DISPLAYS`` / ``OCIO_ACTIVE_VIEWS`` — when the project also
  picks a display and a view: the chosen one is put **first** (the first is
  the one a software opens with), the others kept after it.

They are added to what a software receives by ``variables.environment`` — so
every DCC plugin hands them over without knowing about colour. A software
only reads them when it starts: one already open keeps its colours, unless
its plugin makes it read them again — the Houdini plugin does (its
``escale_houdini/color.py``: at start, at every scene opened, and from the
ESCALE menu), because Houdini's own packages can otherwise have the last
word, and a built-in configuration is a name Houdini may not take.

**What can be chosen** (`choices`):

- *the software's own* — ESCALE sends nothing, each software keeps its default;
- the **configurations built into OpenColorIO** (the ACES ones): nothing to
  install, the same on every machine;
- the configurations **found in the project** (``<pipeline>/OCIO/``): a
  studio's own config kept with the project travels with it;
- a **file of your choice**.

The choice is kept in ``project_config.yaml`` under ``color`` (``ocio``,
``display``, ``view``). A file inside the project is kept as a path from the
project's root, so the project still works from another mount or machine.

`read_config` reads a ``.ocio`` file (it is YAML) for its displays, its
views and its working space — enough to offer them; it does not need
OpenColorIO itself. A built-in configuration has no file to read: its
display and view are typed by hand. No Qt here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import yaml

log = logging.getLogger(__name__)

CONFIG_KEY = "color"                 # project_config.yaml: {"ocio", "display", "view"}
PROJECT_DIR = "OCIO"                 # inside the project's pipeline folder
SOFTWARE = "software"                # the choice that sends nothing
ENV_CONFIG = "OCIO"
ENV_DISPLAYS = "OCIO_ACTIVE_DISPLAYS"
ENV_VIEWS = "OCIO_ACTIVE_VIEWS"
SEPARATOR = ":"                      # OpenColorIO's own, for the two lists (a comma works too)
FIND_DEPTH = 3                       # how deep the project's OCIO folder is searched

# The configurations built into OpenColorIO: (id, label, what OCIO is given, note).
BUILTIN = (
    ("aces_cg", "ACES - CG config", "ocio://cg-config-v1.0.0_aces-v1.3_ocio-v2.1",
     "Built into OpenColorIO 2.2 and later: ACEScg working space, the usual displays."),
    ("aces_studio", "ACES - Studio config", "ocio://studio-config-v1.0.0_aces-v1.3_ocio-v2.1",
     "Built into OpenColorIO 2.2 and later: the CG config plus the camera colour spaces."),
    ("aces_cg_latest", "ACES - CG config, latest", "ocio://cg-config-latest",
     "The newest CG config of the software's OpenColorIO (2.3 and later). It can differ "
     "from one software version to the next."),
    ("aces_studio_latest", "ACES - Studio config, latest", "ocio://studio-config-latest",
     "The newest Studio config of the software's OpenColorIO (2.3 and later). It can "
     "differ from one software version to the next."),
)
_BUILTIN_VALUE = {ident: value for ident, _label, value, _note in BUILTIN}


@dataclass
class Choice:
    """One configuration a project can pick."""
    id: str                 # what is kept in the project: "software", "builtin:aces_cg", …
    label: str
    value: str              # what OCIO is given: a file path or an ocio:// name ("" = nothing)
    note: str = ""
    kind: str = "builtin"   # software | builtin | project | file


@dataclass
class OcioConfig:
    """What a ``.ocio`` file says, as far as choosing goes."""
    name: str = ""
    displays: dict = None           # {"sRGB": ["ACES 1.0 - SDR Video", "Raw", …]}
    working_space: str = ""         # the scene_linear role
    colorspaces: tuple = ()

    def views(self, display: str) -> list:
        return list((self.displays or {}).get(display, []))


# -- reading a .ocio file ----------------------------------------------------------------

class _Loader(yaml.SafeLoader):
    """A .ocio file is YAML with OpenColorIO's own tags (``!<View>``…):
    they are read as the plain mapping, list or text they hold."""


def _any_tag(loader, _suffix, node):
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_scalar(node)


# every tag YAML does not know itself (``!<View>`` is the tag "View")
_Loader.add_multi_constructor("", _any_tag)


def read_config(path) -> OcioConfig | None:
    """The displays, views and working space of a ``.ocio`` file, or
    ``None`` when it cannot be read."""
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8", errors="replace"),
                         Loader=_Loader)
    except (OSError, yaml.YAMLError):
        log.debug("OCIO config not read: %s", path, exc_info=True)
        return None
    if not isinstance(data, dict):
        return None
    shared = [str(v.get("name")) for v in data.get("shared_views") or []
              if isinstance(v, dict) and v.get("name")]
    displays: dict = {}
    for display, entries in (data.get("displays") or {}).items():
        views = []
        for entry in entries or []:
            if isinstance(entry, dict) and entry.get("name"):
                views.append(str(entry["name"]))             # !<View> {name: …}
            elif isinstance(entry, list):                    # !<Views> [shared view names]
                views += [str(v) for v in entry if str(v) in shared or not shared]
            elif isinstance(entry, str):
                views.append(entry)
        displays[str(display)] = views
    for key in ("active_displays", "active_views"):          # the config's own order first
        active = [str(x) for x in data.get(key) or []]
        if not active:
            continue
        if key == "active_displays":
            displays = {**{d: displays[d] for d in active if d in displays},
                        **{d: v for d, v in displays.items() if d not in active}}
        else:
            displays = {d: [v for v in active if v in views]
                        + [v for v in views if v not in active]
                        for d, views in displays.items()}
    roles = data.get("roles") or {}
    spaces = tuple(str(c.get("name")) for c in data.get("colorspaces") or []
                   if isinstance(c, dict) and c.get("name"))
    return OcioConfig(name=str(data.get("name") or ""), displays=displays,
                      working_space=str(roles.get("scene_linear") or ""), colorspaces=spaces)


# -- what can be chosen --------------------------------------------------------------------

def project_dir(project) -> Path | None:
    """Where a project keeps its own configurations: ``<pipeline>/OCIO``."""
    pipeline = getattr(project, "pipeline_dir", None)
    return Path(pipeline) / PROJECT_DIR if pipeline is not None else None


def project_configs(project) -> list:
    """The ``.ocio`` files kept in the project, as paths from its root."""
    folder = project_dir(project)
    if folder is None or not folder.is_dir():
        return []
    root = Path(project.root)
    found = []
    for path in sorted(folder.rglob("*.ocio")):
        if len(path.relative_to(folder).parts) > FIND_DEPTH or not path.is_file():
            continue
        found.append(path.relative_to(root).as_posix())
    return found


def _settings(project) -> dict:
    value = (getattr(project, "config", None) or {}).get(CONFIG_KEY)
    return dict(value) if isinstance(value, dict) else {}


def chosen(project) -> str:
    """The id of the project's choice (``software`` when it made none)."""
    return str(_settings(project).get("ocio") or SOFTWARE)


def file_id(project, path) -> str:
    """The id kept for a file: ``project:<path from the root>`` when it is
    inside the project (it then travels with it), else ``file:<path>``."""
    path = Path(str(path)).expanduser()
    root = getattr(project, "root", None)
    if root is not None:
        try:
            return "project:" + path.resolve().relative_to(Path(root).resolve()).as_posix()
        except (ValueError, OSError):
            pass
    return "file:" + path.as_posix()


def choices(project=None) -> list:
    """Everything the project can pick, in the order it is shown. The
    project's current choice is always in the list, even a file that is no
    longer in the project's OCIO folder."""
    out = [Choice(SOFTWARE, "The software's own",
                  "", "ESCALE sends nothing: each software keeps its own default.", "software")]
    out += [Choice(f"builtin:{ident}", label, value, note, "builtin")
            for ident, label, value, note in BUILTIN]
    if project is not None:
        root = Path(project.root)
        for relative in project_configs(project):
            out.append(Choice(f"project:{relative}", Path(relative).name,
                              (root / relative).as_posix(),
                              f"In the project: {relative}", "project"))
        current = chosen(project)
        if current not in {c.id for c in out} and current.startswith(("project:", "file:")):
            kind, _sep, path = current.partition(":")
            value = (root / path).as_posix() if kind == "project" else path
            out.append(Choice(current, Path(path).name, value,
                              f"In the project: {path}" if kind == "project" else path, kind))
    return out


def value_of(project, ident: str) -> str:
    """What OCIO is given for the choice *ident* (``""`` for none)."""
    ident = str(ident or SOFTWARE)
    kind, _sep, rest = ident.partition(":")
    if kind == "builtin":
        return _BUILTIN_VALUE.get(rest, "")
    if kind == "project" and project is not None:
        return (Path(project.root) / rest).as_posix()
    if kind == "file":
        return Path(rest).expanduser().as_posix()
    return ""


def is_file(value: str) -> bool:
    return bool(value) and not str(value).startswith("ocio://")


def config_of(project, ident: str | None = None) -> OcioConfig | None:
    """The displays and views of the project's configuration (or of the
    choice *ident*), when it is a file that can be read."""
    value = value_of(project, chosen(project) if ident is None else ident)
    return read_config(value) if is_file(value) else None


def resolve(project) -> dict:
    """The project's colour settings as they stand: ``{"id", "ocio",
    "display", "view", "problem"}`` — *problem* says why nothing can be
    sent (a file that is not there any more)."""
    settings = _settings(project)
    ident = chosen(project)
    value = value_of(project, ident)
    problem = ""
    if ident != SOFTWARE and not value:
        problem = "This colour configuration is not known any more: choose one again."
    elif is_file(value) and not Path(value).is_file():
        problem = f"The colour configuration is not there: {value}"
    return {"id": ident, "ocio": value, "display": str(settings.get("display") or ""),
            "view": str(settings.get("view") or ""), "problem": problem}


def set_choice(project, ident: str, display: str = "", view: str = "") -> dict:
    """Keep the project's choice (saved in its settings). Returns `resolve`."""
    ident = str(ident or SOFTWARE)
    project.config[CONFIG_KEY] = {"ocio": ident, "display": str(display or "").strip(),
                                  "view": str(view or "").strip()}
    project.save_config()
    log.info("colour configuration of %s: %s", getattr(project, "name", ""), ident)
    return resolve(project)


# -- what a software receives ----------------------------------------------------------------

def _first(chosen_one: str, known) -> str:
    """*chosen_one* first, the others after it — nothing is hidden when the
    others are known; alone when they are not."""
    rest = [str(k) for k in known or [] if str(k) != chosen_one]
    return SEPARATOR.join([chosen_one] + rest)


def environment(project=None) -> dict:
    """The colour variables for a software ESCALE starts: ``OCIO`` and,
    when the project picked them, the display and the view to open with.
    Empty when the project leaves each software its own default, and when
    the chosen file is missing (a software must not start on a config that
    is not there)."""
    if project is None:
        return {}
    now = resolve(project)
    if not now["ocio"] or now["problem"]:
        if now["problem"]:
            log.warning("colour configuration not sent: %s", now["problem"])
        return {}
    out = {ENV_CONFIG: now["ocio"]}
    config = read_config(now["ocio"]) if is_file(now["ocio"]) else None
    if now["display"]:
        out[ENV_DISPLAYS] = _first(now["display"], list(config.displays) if config else [])
    if now["view"]:
        views = config.views(now["display"] or next(iter(config.displays), "")) \
            if config else []
        out[ENV_VIEWS] = _first(now["view"], views)
    return out
