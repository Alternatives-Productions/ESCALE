"""What the **ESCALE** menu of Houdini's menu bar does. Runs inside Houdini.

- **Where am I?** opens a window saying where the open scene is — project,
  asset or shot, department, task, version: its "oz" — or that it is not
  set in a project. The same lines go to Houdini's console.
- **Save As in ESCALE...** saves the open scene, wherever it comes from, as
  a version of an asset's or a shot's task picked in a window.
- **Save Version - Minor Up / Major Up** saves the open scene as the next
  version of the task it is already in.
- **Copy Render Output Path** asks which identifier (beauty, char01…) and
  copies where the next render of the scene's asset or shot goes, named by
  the project's naming convention — to paste in a render node's output.
- **Reload Project Colours** puts Houdini on the project's colour
  configuration again (``color.py``) — after the choice was changed in
  ESCALE while Houdini was open, or after the OCIO Editor changed it here.

Houdini writes the scene itself, at the place ESCALE names; ESCALE then
notes who, when and why — the same note a version saved from ESCALE gets.
All the rules are in ``library.py`` (no Houdini there).
"""

from __future__ import annotations

from pathlib import Path

import hou

from . import library

TITLE = "ESCALE"
_windows = {}                  # keeps the Save As window alive


def _say(text: str) -> None:
    """Write in Houdini's console (the log window) and on the status line."""
    print(text)
    try:
        if hou.isUIAvailable():
            hou.ui.setStatusMessage(text.splitlines()[0])
    except Exception:
        pass


def _message(text: str, error: bool = False) -> None:
    print(f"ESCALE: {text}")
    if hou.isUIAvailable():
        hou.ui.displayMessage(
            text, title=TITLE,
            severity=hou.severityType.Error if error else hou.severityType.Message)


def scene_path() -> str:
    """The open scene's file, ``""`` for a scene never saved."""
    try:
        if hou.hipFile.isNewFile():
            return ""
    except Exception:
        pass
    return hou.hipFile.path()


def scene_extension() -> str:
    """The extension this Houdini's license saves scenes with."""
    try:
        category = hou.licenseCategory()
        if category == hou.licenseCategoryType.Indie:
            return ".hiplc"
        if category != hou.licenseCategoryType.Commercial:
            return ".hipnc"                      # Apprentice, Education
    except Exception:
        suffix = Path(hou.hipFile.path()).suffix.lower()
        if suffix in library.SCENE_EXTENSIONS:
            return suffix
    return ".hip"


def _user() -> str:
    try:
        from escale.core import user_settings
        return str(user_settings.load().get("login", "") or "")
    except Exception:
        return ""


# -- Where am I? ---------------------------------------------------------------

def where() -> list:
    """Say the open scene's context in a window — and in Houdini's console,
    which nobody sees when Houdini was started from ESCALE and not from a
    terminal: printing alone looked like a menu line that does nothing."""
    lines = library.where_lines(scene_path())
    if not scene_path():
        lines = ["ESCALE - this scene has never been saved. " + library.NOT_SET]
    from . import startup

    lines = lines + [text for text in (startup.colour_line(), library.versions_line()) if text]
    _say("\n".join(lines))
    if hou.isUIAvailable():
        hou.ui.displayMessage(library.where_message(lines), title=TITLE)
    return lines


# -- colours -------------------------------------------------------------------------

def reload_colours() -> str:
    """Put Houdini on the colour configuration of the scene's project now
    (of the project Houdini was started for, when the scene is in none)."""
    from . import startup

    note = startup.sync_colour(library.project_root_of(scene_path()), force=True)
    if not note:
        _say("ESCALE - no project here: Houdini's colours are left as they are")
        return ""
    try:
        if hou.isUIAvailable():
            hou.ui.setStatusMessage(f"ESCALE - {note}")
    except Exception:
        pass
    return note


# -- saving ------------------------------------------------------------------------

def _save(entity, department: str, task: str, step: str, comment: str) -> dict | None:
    """Save the open scene as the next version of a task: Houdini writes the
    file where ESCALE says, ESCALE notes it, the scene's context follows."""
    plan = library.plan_scene(entity, department, task, scene_extension(), step)
    target = Path(plan["path"])
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        hou.hipFile.save(file_name=target.as_posix())
    except (hou.Error, OSError) as exc:
        raise library.LibraryError(f"Houdini could not save the scene: {exc}") from exc
    saved = Path(hou.hipFile.path())             # the license may have changed the extension
    library.record_scene(entity, department, task, plan["version"], comment, _user())
    try:                                         # the scene moved: so did its context
        from . import startup
        startup.sync_project()
    except Exception:
        pass
    result = {"path": saved, "version": plan["version"].text, "entity": entity,
              "department": department, "task": task}
    _say(f"ESCALE - saved {entity.full_name} / {department} / {task} / "
         f"{result['version']}\n  {saved.as_posix()}")
    return result


def save_as() -> None:
    """Open the window to pick where the scene goes, then save it there."""
    try:
        project = library.find_project(scene_path())
        if project is None:
            raise library.LibraryError(
                "No ESCALE project found. Open a project in ESCALE once, then try again.")
    except library.LibraryError as exc:
        _message(str(exc), error=True)
        return
    here = library.where(scene_path())
    current = {}
    if here["set"] and here["project"] is not None \
            and Path(here["project"].root) == Path(project.root):
        current = {"entity": library.entity_id(here["entity"]),
                   "department": here["department"], "task": here["task"]}
    from . import place

    def picked(pick: dict) -> None:
        try:
            _save(pick["entity"], pick["department"], pick["task"], pick["step"],
                  pick["comment"])
        except library.LibraryError as exc:
            _message(str(exc), error=True)

    window = place.PlacePicker(project, extension=scene_extension(), on_pick=picked,
                               current=current, parent=hou.qt.mainWindow())
    old = _windows.pop("save_as", None)
    if old is not None:
        try:
            old.close()
        except Exception:
            pass
    _windows["save_as"] = window
    window.show()
    window.raise_()


def version_up(step: str = "minor") -> dict | None:
    """Save the open scene as the next minor (or major) version of the task
    it is in. A scene that is in no task is sent to Save As."""
    here = library.where(scene_path())
    if not (here["set"] and here["department"] and here["task"]):
        _message("This scene is not in a task of an asset or a shot yet.\n\n"
                 "Use ESCALE > Save As in ESCALE... once: version up then works from there.",
                 error=True)
        return None
    entity, department, task = here["entity"], here["department"], here["task"]
    try:
        plan = library.plan_scene(entity, department, task, scene_extension(), step)
        comment = ""
        if hou.isUIAvailable():
            what = "Major up - a new take" if step == "major" else "Minor up"
            button, comment = hou.ui.readInput(
                f"{what}: {plan['name']}\n\nComment (optional):",
                buttons=("Save", "Cancel"), default_choice=0, close_choice=1, title=TITLE)
            if button != 0:
                return None
        return _save(entity, department, task, step, comment.strip())
    except library.LibraryError as exc:
        _message(str(exc), error=True)
        return None


def render_path() -> str:
    """Ask the identifier, then copy the path of the next render of the
    scene's asset or shot — folder and file name, by the project's naming
    convention, with ``$F4`` for the frame. Returns the path (``""`` when
    cancelled)."""
    here = library.where(scene_path())
    if not here["set"]:
        _message("This scene is not in an asset or a shot yet.\n\n"
                 "Use ESCALE > Save As in ESCALE... once: the render path then follows.",
                 error=True)
        return ""
    entity = here["entity"]
    try:
        names = library.render_identifiers(entity)
        identifier = names[0] if names else "beauty"
        if hou.isUIAvailable() and names:
            picked = hou.ui.selectFromList(
                names, default_choices=(0,), exclusive=True, title=TITLE,
                message=f"Render of {entity.full_name}: which identifier?",
                column_header="Identifier")
            if not picked:
                return ""
            identifier = names[picked[0]]
        out = library.render_output(entity, identifier)
    except library.LibraryError as exc:
        _message(str(exc), error=True)
        return ""
    path = Path(out["path"]).as_posix()
    try:
        if hou.isUIAvailable():
            hou.ui.copyTextToClipboard(path)
    except Exception:
        pass
    _say(f"ESCALE - render output copied ({identifier}, next version "
         f"{Path(out['folder']).name})\n  {path}")
    return path


def run(action: str) -> None:
    """The one door the menu file calls: ``where`` · ``save_as`` · ``minor``
    · ``major`` · ``render_path`` · ``colours``. Nothing here may raise into
    Houdini's menu."""
    try:
        if action == "where":
            where()
        elif action == "save_as":
            save_as()
        elif action in ("minor", "major"):
            version_up(action)
        elif action == "render_path":
            render_path()
        elif action == "colours":
            reload_colours()
        else:
            _message(f"Unknown ESCALE menu action: {action}", error=True)
    except Exception as exc:                     # said, never thrown at the artist
        _message(f"{type(exc).__name__}: {exc}", error=True)
