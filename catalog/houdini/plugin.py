"""Houdini — create scenes as PROTOCOL versions, open them in Houdini.

A hooks-only plugin (no page in the sidebar). ``activate`` plugs two things
into the shell:

- an *opener* for ``.hip / .hipnc / .hiplc``, so double-clicking one
  anywhere in ESCALE launches Houdini instead of the system's program;
- a **Houdini** submenu in the right-click menu of the files level
  (Production → department → task): *Create empty scene…* and *Preset
  scenes ▸ <category> ▸ <scene>…*, listing the project's
  ``00_pipeline/presetScenes/``. Scenes are opened by double-click only;
- a **Houdini** line in ESCALE's launch menu (``register_launcher``): an
  empty Houdini started with the project's setup (``launch``).

Which Houdini is started — Core, FX, Indie, Apprentice, or whatever Houdini
picks by itself — is the user's choice in Settings → User → Applications
(``houdini_app.PRODUCTS``); it is used for a scene and for the launch menu.

Switching the plugin on also hands Houdini the **ESCALE nodes** (the ESCALE
Importer, in SOPs and in Solaris): ``activate`` writes one small package
file in Houdini's preferences (``houdini_package.py``), ``deactivate``
removes it. The code Houdini then runs is the ``houdini/`` folder.

``status(window)`` tells the plugin popover which Houdini is in use. All
Houdini logic is in ``houdini_app.py`` (no Qt); scenes are made by the
user's own ``hython`` and opened with their own ``houdini``, so any version
works. The install comes from Settings → User → Applications → Houdini, or
is found on disk ($HFS, /opt/hfs*, Program Files, /Applications).
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from escale.core import versioning
from escale.core.config import PRESET_SCENES_DIR
from escale.core.exceptions import EscaleError
from escale.gui.dialogs import SimplePrompt
from escale.gui.widgets import vstr

from . import houdini_app, houdini_package

log = logging.getLogger(__name__)

_NO_HOUDINI = "No Houdini found — set it in Settings → User → Applications"


def _failed(window, message: str) -> None:
    """Say that something did not work: a red message that stays, where
    ESCALE has one (an older ESCALE only knows the plain ``toast``)."""
    getattr(window, "toast_error", window.toast)(message)


def _installs(window) -> list:
    user_path = str(window.user_settings.get("dcc", {}).get("houdini", "") or "")
    return houdini_app.find_installs(user_path)


def _current(window):
    """The Houdini in use: the Settings path, else $HFS, else the newest found."""
    return houdini_app.pick(_installs(window))


def _product(window) -> str:
    """The Houdini to start (Core, FX…): Settings → User → Applications."""
    settings = getattr(window, "user_settings", None) or {}
    return houdini_app.product_id(settings.get(houdini_app.PRODUCT_SETTING))


def create_scene(window, dept: str, task: str, preset: Path | None = None) -> None:
    """Save a new scene as the next version of ``dept/task`` of the selected
    asset or shot: an empty one written by hython, or a copy of *preset*
    (a file from the project's ``presetScenes`` folder — no Houdini needed
    to copy it, only to open it)."""
    vm = window.entity
    inst = _current(window)
    if vm is None:
        window.toast("Pick an asset or shot first")
        return
    if preset is None and (inst is None or not inst.ok or not inst.hython):
        _failed(window, _NO_HOUDINI)
        return
    if preset is not None and not preset.is_file():
        _failed(window, f"Preset scene not found: {preset.name}")
        return
    nxt = {b: versioning.get_next_version(vm.entity, dept, task, b)
           for b in ("minor", "major")}
    where = inst.label if inst is not None else "Houdini"
    title = f"New scene from {preset.stem}" if preset is not None else "New Houdini scene"
    dlg = SimplePrompt(window, title,
                       f"{vm.full_name} · {dept}/{task} · {where}",
                       "What is this scene for?",
                       "Create scene",
                       options=["minor", "major"], options_label="Step",
                       option_text={"minor": "Minor", "major": "Major"},
                       option_hints={b: vstr(v) for b, v in nxt.items()})
    if preset is not None:
        dlg.comment.setText(f"from preset {preset.stem}")
    if not dlg.exec() or dlg.result_data is None:
        log.debug("new houdini scene cancelled")
        return
    tmp = None
    try:
        if preset is None:
            tmp = houdini_app.new_scene_in_temp(inst)
        source = preset if preset is not None else tmp
        path = versioning.save_version(
            vm.entity, dept, task, source.suffix, source_path=source,
            comment=dlg.result_data["comment"],
            user=window.user_settings.get("login", ""),
            bump=dlg.result_data["value"] or "minor")
    except (RuntimeError, EscaleError, OSError) as exc:
        log.warning("houdini scene not created: %s", exc)
        _failed(window, f"Houdini: {exc}")
        return
    finally:
        if tmp is not None:
            shutil.rmtree(tmp.parent, ignore_errors=True)
    vm.invalidate()
    window.toast(f"Created {path.name}")
    window.render()


def presets_root(window) -> Path:
    """``<project>/<pipeline folder>/presetScenes`` — the folder the
    right-click submenu lists (see ``houdini_app.list_presets``)."""
    return window.pvm.project.pipeline_dir / PRESET_SCENES_DIR


def preset_items(window, dept: str, task: str) -> list:
    """The entries of the *Preset scenes* submenu (``register_file_menu``):
    one submenu per category folder, one entry per scene at its root;
    scenes sitting directly in ``presetScenes/`` come first. Empty → one
    greyed-out line saying where to put presets."""
    root = presets_root(window)
    found = houdini_app.list_presets(root)
    if not found:
        rel = root.relative_to(window.pvm.project.root)
        return [(f"No preset scene in {rel}", None)]

    def entry(scene: Path):
        return (f"{scene.stem}…",
                lambda d, t, s=scene: create_scene(window, d, t, preset=s))

    items: list = []
    for category, scenes in found:
        entries = [entry(s) for s in scenes]
        if category:
            items.append((category, entries))
        else:
            items.extend(entries)
            items.append(None)
    if items and items[-1] is None:
        items.pop()
    return items


def _scene_env(window, path) -> dict:
    """The environment of the Houdini being opened. Three things, each
    added to what the machine already has:

    - the **variables** of the Variables page (``core/variables.py``): the
      pipeline's own as ``$ESCALE_FPS``, ``$ESCALE_RES_W``…, the ones the
      user created under their own name (``$STUDIO_LUTS``);
    - the scene's **context** (``ESCALE_PROJECT``, ``ESCALE_ENTITY``,
      ``ESCALE_DEPARTMENT``, ``ESCALE_TASK``… — ``core/context.py``), read
      from where the scene is. The ESCALE nodes use it to import and write
      at the right place;
    - the **HDA folders**: the project's ``<pipeline>/HDA`` and the user's
      own (Settings → User → Applications), added to Houdini's search path."""
    import os

    from escale.core import context as core_context
    from escale.core import variables as core_variables

    try:
        project = window.pvm.project
    except AttributeError:
        project = None
    settings = getattr(window, "user_settings", None) or {}
    env: dict = {}
    export = getattr(core_variables, "environment", None)      # ESCALE 0.2.1 and later
    if callable(export):
        try:
            env.update(export(project, settings))
        except Exception:
            log.debug("variables not exported", exc_info=True)
    try:
        env.update(core_context.environment(path, project))
    except Exception:
        log.debug("no context for %s", path, exc_info=True)
    folders = houdini_app.hda_dirs(project, settings)
    if folders:
        current = env.get(houdini_app.OTL_SCAN) or os.environ.get(houdini_app.OTL_SCAN, "")
        env[houdini_app.OTL_SCAN] = houdini_app.otl_scan_path(folders, current)
        log.debug("HDA folders added: %s", ", ".join(str(f) for f in folders))
    return env


def open_in_houdini(window, path) -> bool:
    """The opener registered for .hip files: launch the chosen Houdini."""
    inst = _current(window)
    if inst is None or not inst.ok:
        _failed(window, _NO_HOUDINI)
        return False
    try:
        houdini_app.open_scene(inst, path, env=_scene_env(window, path),
                               product=_product(window))
    except RuntimeError as exc:
        _failed(window, f"Houdini: {exc}")
        return False
    window.toast(f"Opening in {_started(window, inst)}…")
    return True


def _started(window, inst) -> str:
    """``Houdini 21.0.512``, with the product when one was chosen."""
    product = _product(window)
    if product == houdini_app.AUTO:
        return inst.label
    return f"{inst.label} ({houdini_app.product_label(product)})"


def launch(window) -> bool:
    """Start Houdini with no scene, set up for the project that is open:
    its variables, its HDA folders, the product chosen in Settings. This is
    the *Houdini* line of ESCALE's launch menu."""
    inst = _current(window)
    if inst is None or not inst.ok:
        _failed(window, _NO_HOUDINI)
        return False
    try:
        root = window.pvm.project.root
    except AttributeError:
        root = None
    try:
        houdini_app.start(inst, env=_scene_env(window, None),
                          product=_product(window), cwd=root)
    except RuntimeError as exc:
        _failed(window, f"Houdini: {exc}")
        return False
    window.toast(f"Starting {_started(window, inst)}…")
    return True


def found_installs() -> list:
    """``[(label, folder)]`` — every Houdini found on this computer by
    itself (``$HFS``, then the usual places, newest first): what is used
    when the Houdini field of Settings is left blank comes first."""
    return [(inst.label + (" ($HFS)" if inst.source == "env" else ""), str(inst.root))
            for inst in houdini_app.find_installs("") if inst.ok]


def launcher_detail(window) -> str:
    """What the launch menu writes beside *Houdini*: the version, the product."""
    inst = _current(window)
    if inst is None or not inst.ok:
        return "not found"
    version = ".".join(str(n) for n in inst.version)
    product = _product(window)
    if product == houdini_app.AUTO:
        return version
    return f"{version} · {houdini_app.product_label(product).replace('Houdini ', '')}".strip(" ·")


# -- shell hooks -----------------------------------------------------------

def status(window) -> str:
    """Shown in the plugin popover under the plugin's name."""
    inst = _current(window)
    if inst is None:
        return "No Houdini found — set it in Settings → User → Applications"
    where = {"setting": "from Settings", "env": "from $HFS"}.get(inst.source, "found")
    if not inst.ok:
        return f"{inst.label} ({where}) — no houdini executable in {inst.root}"
    nodes = len(houdini_package.installed(_versions(window)))
    product = _product(window)
    if product != houdini_app.AUTO:
        where += f", starts as {houdini_app.product_label(product)}"
        if inst.launcher(product) is None:
            where += " — not in this install"
    return (f"{inst.label} ({where}) · {inst.root} · ESCALE nodes "
            + (f"in {nodes} Houdini preference folder{'s' if nodes != 1 else ''}"
               if nodes else "not installed"))


def _versions(window) -> list:
    return [inst.version for inst in _installs(window)]


def install_nodes(window) -> list:
    """Write the package file that gives Houdini the ESCALE nodes."""
    try:
        return houdini_package.install(_versions(window))
    except OSError as exc:
        log.warning("houdini package not installed: %s", exc)
        return []


def deactivate(window) -> None:
    """Plugin switched off: take the ESCALE nodes back out of Houdini."""
    houdini_package.uninstall(_versions(window))


def activate(window) -> None:
    """Claim the Houdini file types, add the files-level menu entries and
    give Houdini the ESCALE nodes."""
    install_nodes(window)
    window.register_opener(houdini_app.SCENE_EXTENSIONS,
                           lambda path: open_in_houdini(window, path), "Houdini")
    window.register_file_action(
        "Create empty scene…",
        lambda dept, task: create_scene(window, dept, task),
        group="Houdini")
    window.register_file_menu(
        "Preset scenes",
        lambda dept, task: preset_items(window, dept, task),
        group="Houdini")
    # ESCALE's launch menu (its icon in the system tray): an older ESCALE has none
    register = getattr(window, "register_launcher", None)
    if callable(register):
        register("Houdini", lambda: launch(window),
                 detail=lambda: launcher_detail(window))
    # Settings → User → Applications shows the Houdinis found on this computer
    register = getattr(window, "register_app_finder", None)
    if callable(register):
        register("houdini", found_installs)
