"""Hand AZOTH to Houdini — one small *package* file. No Qt.

Houdini reads, when it starts, every ``.json`` file of the ``packages``
folder of its preferences (``~/houdini21.0/packages`` on Linux,
``Documents\\houdini21.0\\packages`` on Windows). Switching the AZOTH plugin
**On** writes ``escale_azoth.json`` there; switching it **Off** removes it.
Nothing else is ever written into Houdini's own folders.

The package file tells Houdini three things:

- ``ESCALE_AZOTH`` — this plugin's ``houdini/`` folder (the Python that
  runs inside Houdini);
- ``ESCALE_AZOTH_ESCALE`` — where ESCALE's own code is, so that AZOTH can
  ask it for the project's naming convention (it works without);
- one more folder on ``HOUDINI_PATH``: three generated files in ESCALE's
  cache — ``python_panels/azoth.pypanel`` (the AZOTH pane),
  ``PaneTabTypeMenu.xml``, which files that pane under an **ESCALE** group
  of any pane's *New Pane Tab Type* menu, and ``MainMenuCommon.xml``, which
  adds one line, **AZOTH**, to the **ESCALE** menu of the menu bar. AZOTH
  has no menu of its own there (it had one until plugin 0.4). The ESCALE
  menu is the Houdini plugin's: AZOTH names the same menu, so its line
  joins that menu when both plugins are on, and makes an ESCALE menu with
  that one line when AZOTH is on alone.

Both paths are written in full: Houdini silently drops a package path that
leans on a variable defined elsewhere.

This plugin does not need the Houdini plugin: it is downloaded on its own,
so it finds Houdini's preference folders by itself.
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

PACKAGE_NAME = "escale_azoth.json"
MARKER = "written by ESCALE (AZOTH plugin) - switch the plugin off to remove"
PANEL_FILE = "azoth.pypanel"
PANE_MENU_FILE = "PaneTabTypeMenu.xml"
MENU_FILE = "MainMenuCommon.xml"         # one line in the ESCALE menu of the menu bar
PANEL_NAME = "azoth"
PANE_GROUP = "escale_panes"              # the ESCALE group of New Pane Tab Type
# the ESCALE menu of the menu bar, as the Houdini plugin names it (the two
# plugins do not need each other: the same id and label are spelled here)
ESCALE_MENU = "escale_menu"
ESCALE_LABEL = "ESCALE"
_PREF_RE = re.compile(r"^houdini(\d+)\.(\d+)$")

# the few lines every door into AZOTH starts with: find its code
_FIND = '''\
import os, sys
_p = os.path.join(os.environ.get("ESCALE_AZOTH", ""), "python")
if os.environ.get("ESCALE_AZOTH") and _p not in sys.path:
    sys.path.append(_p)
'''

def panel_xml() -> str:
    """The Python Panel file: the AZOTH pane."""
    script = _FIND + '''
def onCreateInterface():
    from escale_azoth import panel
    return panel.create_panel()
'''
    return "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        f"<!-- {MARKER} -->",
        "<pythonPanelDocument>",
        f'  <interface name="{PANEL_NAME}" label="AZOTH" icon="MISC_python" help_url="">',
        "    <script><![CDATA[" + script + "]]></script>",
        '    <includeInPaneTabMenu menu_position="0" create_separator="false"/>',
        "  </interface>",
        "</pythonPanelDocument>", ""])


def pane_menu_xml() -> str:
    """The pane tab type menu: AZOTH inside an **ESCALE** group of *New Pane
    Tab Type* (the way other packages group their panes), instead of loose
    among Houdini's own. Houdini's documented way: a ``PaneTabTypeMenu.xml``
    on HOUDINI_PATH, the pane named ``pythonpanel::<interface name>``."""
    return "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        f"<!-- {MARKER} -->",
        "<menuDocument>", "  <menu>",
        f'    <subMenu id="{PANE_GROUP}">',
        "      <label>ESCALE</label>",
        f'      <actionItem id="pythonpanel::{PANEL_NAME}">',
        "        <label>AZOTH</label>",
        "      </actionItem>",
        "    </subMenu>",
        "  </menu>", "</menuDocument>", ""])


def menu_xml() -> str:
    """The menu file: one line, **AZOTH**, in the **ESCALE** menu of the menu
    bar — it opens the pane. Houdini's documented way to add to a menu that
    another file defines: name the same menu again and put the new line
    inside. The menu is described whole (label, place before Help), so the
    line also has a menu to sit in when the Houdini plugin is off."""
    script = _FIND + '''try:
    from escale_azoth import panel as _azoth_panel
    _azoth_panel.open_in_houdini()
except Exception as _exc:
    print("AZOTH: not available - %s: %s" % (type(_exc).__name__, _exc))
'''
    return "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        f"<!-- {MARKER} -->",
        "<mainMenu>", "  <menuBar>",
        f'    <subMenu id="{ESCALE_MENU}">',
        f"      <label>{ESCALE_LABEL}</label>",
        "      <insertBefore>help_menu</insertBefore>",
        '      <separatorItem id="escale_azoth_separator"/>',
        '      <scriptItem id="escale_azoth_open">',
        "        <label>AZOTH</label>",
        "        <scriptCode><![CDATA[",
        script.rstrip("\n"),
        "]]></scriptCode>",
        "      </scriptItem>",
        "    </subMenu>",
        "  </menuBar>", "</mainMenu>", ""])


def plugin_houdini_dir() -> Path:
    """This plugin's ``houdini/`` folder."""
    return Path(__file__).resolve().parent / "houdini"


def generated_dir() -> Path:
    """The generated HOUDINI_PATH folder (in ESCALE's cache)."""
    return user_cache_dir() / "azoth" / "hpath"


# -- Houdini's preference folders ---------------------------------------------

def prefs_parent() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        return home / "Documents"
    if sys.platform == "darwin":
        return home / "Library" / "Preferences" / "houdini"
    return home


def pref_dirs(parent: Path | None = None, env=None) -> list:
    """Every Houdini preference folder on this machine, and
    ``$HOUDINI_USER_PREF_DIR`` when it names one."""
    env = os.environ if env is None else env
    parent = prefs_parent() if parent is None else Path(parent)
    found: dict = {}
    if parent.is_dir():
        for child in sorted(parent.iterdir()):
            name = child.name if sys.platform != "darwin" else f"houdini{child.name}"
            if child.is_dir() and _PREF_RE.match(name):
                found[child] = True
    override = env.get("HOUDINI_USER_PREF_DIR", "")
    if override and "__HVER__" not in override:
        found[Path(override)] = True
    return list(found)


# -- the files ------------------------------------------------------------------

def _write(path: Path, text: str) -> None:
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def write_generated(folder: Path | None = None) -> Path:
    """(Re)write the pane and menu files; returns their folder."""
    folder = generated_dir() if folder is None else Path(folder)
    _write(folder / "python_panels" / PANEL_FILE, panel_xml())
    _write(folder / PANE_MENU_FILE, pane_menu_xml())
    # this folder is AZOTH's own: the menu file an older AZOTH left there
    # (a whole AZOTH menu in the menu bar, until plugin 0.4) is written over
    _write(folder / MENU_FILE, menu_xml())
    return folder


def escale_root() -> Path:
    """The folder that holds the ``escale`` package ESCALE is running from."""
    import escale

    return Path(escale.__file__).resolve().parent.parent


def package_data(houdini_dir: Path | None = None, generated: Path | None = None,
                 escale_dir: Path | None = None) -> dict:
    """What goes in ``escale_azoth.json``."""
    return {"_comment": MARKER, "env": [
        {"ESCALE_AZOTH": Path(houdini_dir or plugin_houdini_dir()).as_posix()},
        # where ESCALE's own code is: AZOTH asks it for the project's naming
        # convention when it can (escale_azoth/pipeline.py) - it works without
        {"ESCALE_AZOTH_ESCALE": Path(escale_dir or escale_root()).as_posix()},
        {"HOUDINI_PATH": {"value": Path(generated or generated_dir()).as_posix(),
                          "method": "append"}}]}


def is_ours(path: Path) -> bool:
    """True when a package file was written by this plugin (never touch another)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")).get("_comment") == MARKER
    except (OSError, ValueError, AttributeError):
        return False


def install(parent: Path | None = None, env=None, generated: Path | None = None,
            houdini_dir: Path | None = None) -> list:
    """Write the generated files and ``escale_azoth.json`` in every
    preference folder. Returns the package files now in place. A folder
    that cannot be written is logged and skipped; a file of that name that
    is not ours is left alone."""
    generated = write_generated(generated)
    text = json.dumps(package_data(houdini_dir, generated), indent=4) + "\n"
    written = []
    for pref in pref_dirs(parent, env):
        target = pref / "packages" / PACKAGE_NAME
        try:
            if target.is_file() and not is_ours(target):
                log.warning("not replacing %s: not written by ESCALE", target)
                continue
            _write(target, text)
            written.append(target)
        except OSError as exc:
            log.warning("azoth package not written in %s: %s", pref, exc)
    return written


def installed(parent: Path | None = None, env=None) -> list:
    return [pref / "packages" / PACKAGE_NAME for pref in pref_dirs(parent, env)
            if is_ours(pref / "packages" / PACKAGE_NAME)]


def uninstall(parent: Path | None = None, env=None) -> list:
    """Remove this plugin's package file from every preference folder."""
    removed = []
    for target in installed(parent, env):
        try:
            target.unlink()
            removed.append(target)
        except OSError as exc:
            log.warning("azoth package not removed %s: %s", target, exc)
    return removed
