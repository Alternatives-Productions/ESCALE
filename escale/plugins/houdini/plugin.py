"""Houdini — create scenes as PROTOCOL versions, open them in Houdini.

A hooks-only plugin (no page in the sidebar). ``activate`` plugs two things
into the shell:

- an *opener* for ``.hip / .hipnc / .hiplc``, so double-clicking one
  anywhere in ESCALE launches Houdini instead of the system's program;
- a **Houdini** submenu in the right-click menu of the files level
  (Production → department → task): *Create empty scene…* and *Create empty
  scene & open…*.

``status(window)`` tells the plugin popover which Houdini is in use. All
Houdini logic is in ``houdini_app.py`` (no Qt); scenes are made by the
user's own ``hython`` and opened with their own ``houdini``, so any version
works. The install comes from Settings → User → Applications → Houdini, or
is found on disk ($HFS, /opt/hfs*, Program Files, /Applications).
"""

from __future__ import annotations

import logging
import shutil

from escale.core import versioning
from escale.core.exceptions import EscaleError
from escale.gui.dialogs import SimplePrompt
from escale.gui.widgets import vstr

from . import houdini_app

log = logging.getLogger(__name__)

_NO_HOUDINI = "No Houdini found — set it in Settings → User → Applications"


def _installs(window) -> list:
    user_path = str(window.user_settings.get("dcc", {}).get("houdini", "") or "")
    return houdini_app.find_installs(user_path)


def _current(window):
    """The Houdini in use: the Settings path, else $HFS, else the newest found."""
    return houdini_app.pick(_installs(window))


def create_scene(window, dept: str, task: str, open_after: bool = False) -> None:
    """Write an empty scene with hython and save it as the next version of
    ``dept/task`` of the selected asset or shot."""
    vm = window.entity
    inst = _current(window)
    if vm is None:
        window.toast("Pick an asset or shot first")
        return
    if inst is None or not inst.ok or not inst.hython:
        window.toast(_NO_HOUDINI)
        return
    nxt = {b: versioning.get_next_version(vm.entity, dept, task, b)
           for b in ("patch", "minor", "major")}
    dlg = SimplePrompt(window, "New Houdini scene",
                       f"{vm.full_name} · {dept}/{task} · {inst.label}",
                       "What is this scene for?",
                       "Create & open" if open_after else "Create scene",
                       options=["patch", "minor", "major"], options_label="Step",
                       option_text={"patch": "Iteration", "minor": "Minor",
                                    "major": "Major"},
                       option_hints={b: vstr(v) for b, v in nxt.items()})
    if not dlg.exec() or dlg.result_data is None:
        log.debug("new houdini scene cancelled")
        return
    try:
        tmp = houdini_app.new_scene_in_temp(inst)
        path = versioning.save_version(
            vm.entity, dept, task, tmp.suffix, source_path=tmp,
            comment=dlg.result_data["comment"],
            user=window.user_settings.get("login", ""),
            bump=dlg.result_data["value"] or "patch")
        shutil.rmtree(tmp.parent, ignore_errors=True)
    except (RuntimeError, EscaleError, OSError) as exc:
        log.warning("houdini scene not created: %s", exc)
        window.toast(f"Houdini: {exc}")
        return
    vm.invalidate()
    window.toast(f"Created {path.name}")
    if open_after:
        open_in_houdini(window, path)
    window.render()


def open_in_houdini(window, path) -> bool:
    """The opener registered for .hip files: launch the chosen Houdini."""
    inst = _current(window)
    if inst is None or not inst.ok:
        window.toast(_NO_HOUDINI)
        return False
    try:
        houdini_app.open_scene(inst, path)
    except RuntimeError as exc:
        window.toast(f"Houdini: {exc}")
        return False
    window.toast(f"Opening in {inst.label}…")
    return True


# -- shell hooks -----------------------------------------------------------

def status(window) -> str:
    """Shown in the plugin popover under the plugin's name."""
    inst = _current(window)
    if inst is None:
        return "No Houdini found — set it in Settings → User → Applications"
    where = {"setting": "from Settings", "env": "from $HFS"}.get(inst.source, "found")
    if not inst.ok:
        return f"{inst.label} ({where}) — no houdini executable in {inst.root}"
    return f"{inst.label} ({where}) · {inst.root}"


def activate(window) -> None:
    """Claim the Houdini file types and add the files-level menu entries."""
    window.register_opener(houdini_app.SCENE_EXTENSIONS,
                           lambda path: open_in_houdini(window, path), "Houdini")
    window.register_file_action(
        "Create empty scene…",
        lambda dept, task: create_scene(window, dept, task, open_after=False),
        group="Houdini")
    window.register_file_action(
        "Create empty scene & open…",
        lambda dept, task: create_scene(window, dept, task, open_after=True),
        group="Houdini")
