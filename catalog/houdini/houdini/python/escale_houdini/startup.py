"""Run by Houdini when it starts (see ``houdini_package.py``).

Houdini calls :func:`run` three times: very early (``pythonrc``), once
everything is loaded (``ready``) and once its interface is up (``uiready``).
They do the same, safely repeatable, work:

1. make ESCALE's code importable (PyYAML included — ESCALE lends its own
   copy to a Houdini that has none);
2. load the ESCALE nodes — a small ``.hda`` kept in ESCALE's cache folder,
   built on the spot the first time (see ``build.py``);
3. keep ``$ESCALE_PROJECT`` pointing at the project of the open scene, so
   the paths the Importer stores (``$ESCALE_PROJECT/...``) resolve;
4. put Houdini on the project's **colour configuration** (``color.py``):
   Houdini only reads ``$OCIO`` when it starts, so it is told to read it
   again whenever the project asks for another one than it is on.

Nothing here may stop Houdini from starting: every step is allowed to fail
with one printed line. And because a hard crash cannot be caught, the two
risky steps (loading and building the nodes) are first written down in a
small file (``startup.state`` in ESCALE's cache; reading the colour
configuration again is written down the same way):
if Houdini died inside one, the next start finds the note, **skips ESCALE
entirely** and says which step it was — Houdini opens again, and the note
names the culprit. Delete the file (or switch the plugin off and on) to let
ESCALE try again. ``ESCALE_HOUDINI_OFF=1`` in the environment skips
everything too.

The nodes are never built *while* Houdini is starting: the build waits for
``uiready`` and one more turn of the interface loop.
"""

from __future__ import annotations

import importlib.util
import os
import sys

_state = {"callback": False, "said": set()}


def _say(text: str) -> None:
    if text not in _state["said"]:          # pythonrc and ready repeat themselves
        _state["said"].add(text)
        print(f"ESCALE: {text}")


def ensure_yaml() -> bool:
    """PyYAML, from Houdini's own Python or from ESCALE's copy."""
    try:
        import yaml  # noqa: F401
        return True
    except ImportError:
        pass
    folder = os.environ.get("ESCALE_YAML", "")
    init = os.path.join(folder, "__init__.py")
    if not os.path.isfile(init):
        return False
    try:
        spec = importlib.util.spec_from_file_location(
            "yaml", init, submodule_search_locations=[folder])
        module = importlib.util.module_from_spec(spec)
        sys.modules["yaml"] = module
        spec.loader.exec_module(module)
        return True
    except Exception:
        sys.modules.pop("yaml", None)
        return False


def hda_file():
    """Where this Houdini's copy of the ESCALE nodes lives: one file per
    Houdini version and license (an Apprentice-made file must not be handed
    to a commercial session), renamed whenever the nodes change."""
    import hou

    from escale.core.osutil import user_cache_dir

    from . import BUILD, NODE_VERSION

    major, minor = hou.applicationVersion()[:2]
    try:
        license_name = hou.licenseCategory().name()
    except Exception:
        license_name = "unknown"
    name = f"escale_nodes_h{major}.{minor}_{license_name}_{NODE_VERSION}b{BUILD}.hda"
    return user_cache_dir() / "houdini" / "otls" / name


def load_nodes(may_build: bool) -> bool:
    import hou

    path = hda_file()
    if not path.is_file():
        if not may_build:
            return False
        from . import build
        build.build(path)
        for note in build.NOTES:                 # what this Houdini could not do
            _say(note)
    name = path.as_posix()
    if name not in hou.hda.loadedFiles():        # never register it twice
        # this session only: nothing is written in Houdini's own OPlibraries
        hou.hda.installFile(name, change_oplibraries_file=False)
    return True


def sync_project(event_type=None) -> None:
    """Put the open scene's **context** in the environment: the project
    (``$ESC_PROJECT``) and, when the scene is inside an asset or shot,
    its folder (``$ESC_ASSET`` or ``$ESC_SHOT``), which one it is, its
    department and task (``$ESCALE_ENTITY``, ``$ESCALE_DEPARTMENT``… —
    see ``escale/core/context.py``). Called at
    start-up and after every scene load, so a scene opened by hand has the
    same context as one opened from ESCALE."""
    import hou

    if event_type is not None and event_type != hou.hipFileEventType.AfterLoad:
        return
    root, colour = _sync_variables()
    sync_colour(root, colour)


def _sync_variables() -> tuple:
    """The variables part of `sync_project`. Returns the scene's project
    folder (None outside a project) and the colour variables its project
    asks for — None when they were not read (nothing else had to be set):
    colour is not put with the others, `sync_colour` does it."""
    import hou

    from escale.core import context as core_context

    from . import library

    try:
        path = hou.hipFile.path()
        root = library.project_root_of(path)
    except Exception:
        path, root = "", None
    values: dict = {}
    if root is not None:
        try:
            values = core_context.environment(path)
        except Exception:
            values = {library.VARIABLE: str(root).replace("\\", "/")}
    elif not hou.getenv(library.VARIABLE):
        project = library.find_project()
        if project is not None:
            values = {library.VARIABLE: str(project.root).replace("\\", "/")}
    if not values:
        return root, None
    if root is not None:                    # a scene of a project: wipe the last one's context
        values = {**core_context.cleared(), **values}
    found = _pipeline_variables(root)
    values.update(found)
    colour = None
    if root is not None and found:          # not read (an error): colours are left alone
        from . import color

        colour = color.asked_by(found)
    for name in COLOUR_VARIABLES:           # never set without Houdini reading them again
        values.pop(name, None)
    load_hda_dirs(root)
    changed = []
    short = getattr(core_context, "SHORT_VARIABLES", ())
    for name, value in values.items():
        current = hou.getenv(name)
        # a short name ($ESC_SHOT…) is set even when empty: typed in a
        # path, it must read as nothing, not as an unknown variable
        if (current or "") != value or (current is None and name in short):
            hou.putenv(name, value)
            os.environ[name] = value
            changed.append(name)
    for name in changed:
        try:
            hou.hscript(f"varchange {name}")
        except Exception:
            pass
    return root, colour


COLOUR_VARIABLES = ("OCIO", "OCIO_ACTIVE_DISPLAYS", "OCIO_ACTIVE_VIEWS")   # = color.VARIABLES


def _colour_asked(root=None):
    """The colour variables of the project at *root* — else of the project
    Houdini is set on (``$ESCALE_PROJECT``: a Houdini started from ESCALE
    with no scene). None when there is no project to ask, and when its
    variables could not be read: Houdini's colours are then left alone."""
    import hou

    from . import color, library

    project = _project_at(root or hou.getenv(library.VARIABLE) or None)
    if project is None:
        return None
    found = _pipeline_variables(project.root)
    return color.asked_by(found) if found else None


def sync_colour(root=None, asked=None, force: bool = False) -> str:
    """Put Houdini on the colour configuration of the scene's project
    (``color.apply``): the three OpenColorIO variables, then Houdini reads
    its configuration again — only when it is on another one, or when
    *force* (the menu's *Reload Project Colours*). Outside any project
    Houdini is left as it is. Returns the line that was said."""
    try:
        from . import color

        if asked is None:
            asked = _colour_asked(root)
        if asked is None:
            return ""
        note = color.apply(asked, force=force, guard=_mark)
    except Exception as exc:
        note = f"colour configuration not set - {type(exc).__name__}: {exc}"
    if note:
        _state["said"].discard(note)            # each change is said, also back to an earlier one
        _say(note)
    return note


def colour_line() -> str:
    """For *Where am I?*: the configuration Houdini is on (``color.line``)."""
    try:
        import hou

        from . import color, library

        asked = _colour_asked(library.project_root_of(hou.hipFile.path()))
        return color.line(asked) if asked is not None else ""
    except Exception as exc:
        return f"  Colour      not read - {type(exc).__name__}: {exc}"


def _plugin_module(name: str):
    """A module of the plugin's own folder (two levels above ``python/``):
    it is not on Houdini's Python path, so it is loaded by its file."""
    from pathlib import Path

    known = f"escale_houdini_plugin_{name}"
    if known in sys.modules:
        return sys.modules[known]
    path = Path(__file__).resolve().parents[3] / f"{name}.py"
    spec = importlib.util.spec_from_file_location(known, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[known] = module                  # dataclasses look their module up there
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(known, None)
        raise
    return module


def _project_at(root):
    if root is None:
        return None
    try:
        from escale.core.project import Project
        return Project.load(root)
    except Exception:
        return None


def _pipeline_variables(root) -> dict:
    """The variables of ESCALE's Variables page for this scene's project —
    ``$ESCALE_FPS``…, and the ones the user created under their own name —
    so a scene opened by hand has them like one opened from ESCALE. Search
    paths are left alone here: Houdini read them when it started."""
    try:
        from escale.core import user_settings as core_user
        from escale.core import variables as core_variables

        export = getattr(core_variables, "environment", None)
        if not callable(export):
            return {}
        found = export(_project_at(root), core_user.load())
        lists = getattr(core_variables, "PATH_LISTS", {})
        return {name: value for name, value in found.items() if name not in lists}
    except Exception as exc:
        _say(f"variables not set - {type(exc).__name__}: {exc}")
        return {}


def load_hda_dirs(root=None) -> list:
    """Load the digital assets of the project's HDA folder and of the
    user's own HDA folders (ESCALE: Settings → User → Applications) — for a
    Houdini that was not started from ESCALE, or a project opened later.
    This session only, like the ESCALE nodes: nothing is written in
    Houdini's own files, and a file already loaded is left alone."""
    loaded = []
    try:
        import hou

        from escale.core import user_settings as core_user

        houdini_app = _plugin_module("houdini_app")

        folders = houdini_app.hda_dirs(_project_at(root), core_user.load())
        have = {str(name).replace("\\", "/") for name in hou.hda.loadedFiles()}
        for path in houdini_app.hda_files(folders):
            name = path.as_posix()
            if name in have:
                continue
            try:
                hou.hda.installFile(name, change_oplibraries_file=False)
                loaded.append(name)
            except Exception as exc:              # one bad file must not stop the others
                _say(f"HDA not loaded - {path.name}: {exc}")
    except Exception as exc:
        _say(f"HDA folders not read - {type(exc).__name__}: {exc}")
    return loaded


def state_file():
    """The note of the step in progress (see the module text)."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Local")
        folder = os.path.join(base, "ESCALE")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(
            os.path.expanduser("~"), ".cache")
        folder = os.path.join(base, "escale")
    return os.path.join(folder, "houdini", "startup.state")


def _mark(step: str) -> None:
    """Write down the step about to run ("" = all done: remove the note)."""
    path = state_file()
    try:
        if not step:
            if os.path.isfile(path):
                os.remove(path)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(step)
    except OSError:
        pass


def interrupted() -> str:
    """The step a previous start died in, or ""."""
    try:
        with open(state_file(), encoding="utf-8") as handle:
            return handle.read().strip() or "an unknown step"
    except OSError:
        return ""


def _build_later() -> None:
    """Build the nodes once Houdini's interface is up — never during
    start-up (creating a node type before the interface exists is what
    crashed Houdini 21 on the first try)."""
    def job():
        import hou
        if interrupted():
            return
        if hou.isUIAvailable() and hou.qt.mainWindow() is None:
            return                              # still no window: next start
        _mark("building the ESCALE nodes")
        try:
            load_nodes(may_build=True)
        except Exception as exc:
            _say(f"nodes not built - {type(exc).__name__}: {exc}")
        _mark("")

    import hou
    if hou.isUIAvailable():
        import hdefereval
        hdefereval.executeDeferred(job)         # one turn of the interface loop
    else:
        job()                                   # hython: nothing to wait for


def run(stage: str = "ready") -> None:
    """*stage* is the start-up file calling: ``pythonrc`` (very early),
    ``ready`` (everything loaded, no interface yet) or ``uiready`` (the
    interface is up — never called in hython)."""
    if os.environ.get("ESCALE_HOUDINI_OFF"):
        return
    died_in = interrupted()
    if died_in:
        _say(f"the last Houdini start stopped while {died_in}. ESCALE is off "
             f"in Houdini until this file is deleted: {state_file()}")
        return
    if not ensure_yaml():
        _say("PyYAML is missing from this Houdini - the ESCALE nodes are off. "
             "Switch the Houdini plugin off and on again in ESCALE.")
        return
    try:
        import hou
        _mark(f"loading the ESCALE nodes ({stage})")
        loaded = load_nodes(may_build=False)
        _mark("")
        # the build needs the interface: from uiready in Houdini, at once in hython
        if not loaded and (stage == "uiready"
                           or (stage == "ready" and not hou.isUIAvailable())):
            _build_later()
    except Exception as exc:
        _mark("")
        _say(f"nodes not loaded - {type(exc).__name__}: {exc}")
    if stage == "pythonrc":
        return                                  # too early for the scene
    try:
        import hou
        sync_project()
        if not _state["callback"]:
            hou.hipFile.addEventCallback(sync_project)
            _state["callback"] = True
    except Exception as exc:
        _say(f"$ESCALE_PROJECT not set - {type(exc).__name__}: {exc}")
