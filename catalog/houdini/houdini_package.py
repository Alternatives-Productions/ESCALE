"""Hand the ESCALE nodes to Houdini — one small *package* file. No Qt.

Houdini reads, when it starts, every ``.json`` file of the ``packages``
folder of its preferences (``~/houdini21.0/packages`` on Linux,
``Documents\\houdini21.0\\packages`` on Windows). Switching the Houdini
plugin **On** writes ``escale.json`` there; switching it **Off** removes it.
Nothing else is ever written into Houdini's own folders.

The package file tells Houdini three things:

- ``ESCALE_ROOT``    — where ESCALE's code is (the folder holding ``escale/``),
- ``ESCALE_HOUDINI`` — this plugin's ``houdini/`` folder (the Python that
  runs inside Houdini),
- one more folder on ``HOUDINI_PATH``: a few generated start-up files in
  ESCALE's cache folder. Houdini only runs a start-up script from a folder
  named after its Python version (``python3.11libs``), so the same three
  lines are written once per Python version (``pythonrc.py``, ``ready.py``,
  ``uiready.py``) — that is what keeps the plugin
  independent of the Houdini version.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path

from escale.core.osutil import user_cache_dir

log = logging.getLogger(__name__)

PACKAGE_NAME = "escale.json"
MARKER = "written by ESCALE (Houdini plugin) - switch the plugin off to remove"
_PREF_RE = re.compile(r"^houdini(\d+)\.(\d+)$")
_PYTHONS = range(7, 21)                  # python3.7libs … python3.20libs
_STARTUP_FILES = ("pythonrc.py", "ready.py", "uiready.py")

_STUB = '''\
# {marker}
# Runs when Houdini starts ({name}): load the ESCALE nodes.
import os, sys
_h = os.environ.get("ESCALE_HOUDINI", "")
for _p in (os.path.join(_h, "python") if _h else "", os.environ.get("ESCALE_ROOT", "")):
    if _p and _p not in sys.path:
        sys.path.append(_p)
try:
    from escale_houdini import startup as _escale_startup
    _escale_startup.run("{stage}")
except Exception as _exc:
    print("ESCALE: Houdini start-up skipped - %s: %s" % (type(_exc).__name__, _exc))
'''


# -- the ESCALE menu of Houdini's menu bar ---------------------------------------
# Houdini adds to its main menu whatever MainMenuCommon.xml it finds on its
# path: the menu is there as soon as Houdini starts, with nothing to add by
# hand (a shelf would have to be put in a shelf set first).
MENU_FILE = "MainMenuCommon.xml"
MENU_LABEL = "ESCALE"
# (id, label, the action menu.run() gets) - None is a separator line
MENU_ITEMS = (
    ("escale_where", "Where am I?", "where"),
    None,
    ("escale_save_as", "Save As in ESCALE...", "save_as"),
    ("escale_minor", "Save Version - Minor Up", "minor"),
    ("escale_major", "Save Version - Major Up", "major"),
    None,
    ("escale_render_path", "Copy Render Output Path", "render_path"),
    None,
    ("escale_colours", "Reload Project Colours", "colours"),
)
_MENU_SCRIPT = '''\
import os, sys
_h = os.environ.get("ESCALE_HOUDINI", "")
for _p in (os.path.join(_h, "python") if _h else "", os.environ.get("ESCALE_ROOT", "")):
    if _p and _p not in sys.path:
        sys.path.append(_p)
try:
    from escale_houdini import menu as _escale_menu
    _escale_menu.run("{action}")
except Exception as _exc:
    print("ESCALE: menu not available - %s: %s" % (type(_exc).__name__, _exc))
'''


def menu_xml() -> str:
    """The menu file: one ESCALE menu before Help, one line per tool."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             f"<!-- {MARKER} -->",
             "<mainMenu>", "  <menuBar>",
             '    <subMenu id="escale_menu">',
             f"      <label>{MENU_LABEL}</label>",
             "      <insertBefore>help_menu</insertBefore>"]
    for item in MENU_ITEMS:
        if item is None:
            lines.append("      <separatorItem/>")
            continue
        ident, text, action = item
        lines += [f'      <scriptItem id="{ident}">',
                  f"        <label>{text}</label>",
                  "        <scriptCode><![CDATA[",
                  _MENU_SCRIPT.format(action=action).rstrip("\n"),
                  "]]></scriptCode>",
                  "      </scriptItem>"]
    lines += ["    </subMenu>", "  </menuBar>", "</mainMenu>", ""]
    return "\n".join(lines)


def plugin_houdini_dir() -> Path:
    """This plugin's ``houdini/`` folder."""
    return Path(__file__).resolve().parent / "houdini"


def escale_root() -> Path:
    """The folder that holds the ``escale`` package ESCALE is running from."""
    import escale
    return Path(escale.__file__).resolve().parent.parent


def startup_dir() -> Path:
    """The generated HOUDINI_PATH folder (in ESCALE's cache)."""
    return user_cache_dir() / "houdini" / "hpath"


# -- Houdini's preference folders ---------------------------------------------

def prefs_parent() -> Path:
    """Where Houdini keeps its ``houdiniX.Y`` preference folders."""
    home = Path.home()
    if sys.platform == "win32":
        return home / "Documents"
    if sys.platform == "darwin":
        return home / "Library" / "Preferences" / "houdini"
    return home


def _pref_name(version) -> str:
    major, minor = (tuple(version) + (0, 0))[:2]
    if sys.platform == "darwin":
        return f"{major}.{minor}"
    return f"houdini{major}.{minor}"


def pref_dirs(versions=(), parent: Path | None = None, env=None) -> list:
    """Every Houdini preference folder to serve: the ones on disk, the ones
    of the installs ESCALE found (*versions*, e.g. ``[(21, 0, 512)]`` — a
    Houdini never started yet has no folder), and ``$HOUDINI_USER_PREF_DIR``."""
    env = os.environ if env is None else env
    parent = prefs_parent() if parent is None else Path(parent)
    found: dict = {}
    if parent.is_dir():
        for child in sorted(parent.iterdir()):
            name = child.name if sys.platform != "darwin" else f"houdini{child.name}"
            if child.is_dir() and _PREF_RE.match(name):
                found[child] = True
    for version in versions:
        if version:
            found[parent / _pref_name(version)] = True
    override = env.get("HOUDINI_USER_PREF_DIR", "")
    if override and "__HVER__" not in override:
        found[Path(override)] = True
    return list(found)


# -- the package file ---------------------------------------------------------

def _posix(path) -> str:
    return Path(path).as_posix()         # Houdini wants forward slashes, on Windows too


def package_data(root: Path | None = None, houdini_dir: Path | None = None,
                 startup: Path | None = None) -> dict:
    """What goes in ``escale.json``."""
    env = [
        {"ESCALE_ROOT": _posix(root or escale_root())},
        {"ESCALE_HOUDINI": _posix(houdini_dir or plugin_houdini_dir())},
    ]
    yaml_dir = _yaml_dir()
    if yaml_dir:
        env.append({"ESCALE_YAML": yaml_dir})
    env.append({"HOUDINI_PATH": {"value": _posix(startup or startup_dir()),
                                 "method": "append"}})
    return {"_comment": MARKER, "env": env}


def _yaml_dir() -> str:
    """ESCALE's own PyYAML folder — the fallback when a Houdini has none."""
    try:
        import yaml
        return _posix(Path(yaml.__file__).resolve().parent)
    except Exception:
        return ""


def write_startup(folder: Path | None = None) -> Path:
    """(Re)write the start-up files Houdini runs; returns their folder."""
    folder = startup_dir() if folder is None else Path(folder)
    for minor in _PYTHONS:
        libs = folder / f"python3.{minor}libs"
        libs.mkdir(parents=True, exist_ok=True)
        for name in _STARTUP_FILES:
            text = _STUB.format(marker=MARKER, name=name, stage=Path(name).stem)
            target = libs / name
            if not target.is_file() or target.read_text(encoding="utf-8") != text:
                target.write_text(text, encoding="utf-8")
    menu = folder / MENU_FILE                    # the ESCALE menu of the menu bar
    text = menu_xml()
    if not menu.is_file() or menu.read_text(encoding="utf-8") != text:
        menu.write_text(text, encoding="utf-8")
    return folder


def startup_state() -> Path:
    """The note Houdini's start-up leaves when it dies inside ESCALE's code
    (``startup.py``): while it exists, ESCALE stays off in Houdini."""
    return user_cache_dir() / "houdini" / "startup.state"


def clear_startup_state() -> None:
    try:
        startup_state().unlink()
    except OSError:
        pass


def is_ours(path: Path) -> bool:
    """True when a package file was written by ESCALE (never touch another)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")).get("_comment") == MARKER
    except (OSError, ValueError, AttributeError):
        return False


def install(versions=(), parent: Path | None = None, env=None,
            startup: Path | None = None, **data) -> list:
    """Write the start-up files and ``escale.json`` in every preference
    folder. Returns the package files now in place. A folder that cannot be
    written is logged and skipped; a file of that name that is not ESCALE's
    is left alone."""
    startup = write_startup(startup)
    clear_startup_state()
    text = json.dumps(package_data(startup=startup, **data), indent=4) + "\n"
    written = []
    for pref in pref_dirs(versions, parent, env):
        target = pref / "packages" / PACKAGE_NAME
        try:
            if target.is_file() and not is_ours(target):
                log.warning("not replacing %s: not written by ESCALE", target)
                continue
            if not target.is_file() or target.read_text(encoding="utf-8") != text:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
                log.info("houdini package written: %s", target)
            written.append(target)
        except OSError as exc:
            log.warning("houdini package not written in %s: %s", pref, exc)
    return written


def installed(versions=(), parent: Path | None = None, env=None) -> list:
    """The ESCALE package files currently in place."""
    return [pref / "packages" / PACKAGE_NAME
            for pref in pref_dirs(versions, parent, env)
            if is_ours(pref / "packages" / PACKAGE_NAME)]


def uninstall(versions=(), parent: Path | None = None, env=None) -> list:
    """Remove ESCALE's package file from every preference folder."""
    removed = []
    for target in installed(versions, parent, env):
        try:
            target.unlink()
            removed.append(target)
            log.info("houdini package removed: %s", target)
        except OSError as exc:
            log.warning("houdini package not removed %s: %s", target, exc)
    return removed
