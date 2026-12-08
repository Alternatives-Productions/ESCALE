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
- one more folder on ``HOUDINI_PATH``: two generated files in ESCALE's
  cache — ``python_panels/azoth.pypanel`` (the AZOTH pane, found in any
  pane's *New Pane Tab Type* menu) and ``MainMenuCommon.xml`` (an **AZOTH**
  menu in Houdini's menu bar).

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
MENU_FILE = "MainMenuCommon.xml"
_PREF_RE = re.compile(r"^houdini(\d+)\.(\d+)$")

# the few lines every door into AZOTH starts with: find its code
_FIND = '''\
import os, sys
_p = os.path.join(os.environ.get("ESCALE_AZOTH", ""), "python")
if os.environ.get("ESCALE_AZOTH") and _p not in sys.path:
    sys.path.append(_p)
'''

# (id, label, the words sent at once - "" just opens the pane)
MENU_ITEMS = (
    ("azoth_open", "Open AZOTH", ""),
    None,
    ("azoth_explain", "Explain the Selection",
     "Explain what the selected nodes do, and how they fit in what feeds them."),
    ("azoth_errors", "Why Is This Failing?",
     "Find the errors and warnings around the selection and explain what causes them."),
)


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
        '  <interface name="azoth" label="AZOTH" icon="MISC_python" help_url="">',
        "    <script><![CDATA[" + script + "]]></script>",
        '    <includeInPaneTabMenu menu_position="0" create_separator="false"/>',
        "  </interface>",
        "</pythonPanelDocument>", ""])


def _menu_script(prompt: str) -> str:
    return _FIND + f'''try:
    from escale_azoth import panel as _azoth_panel
    _azoth_panel.open_in_houdini({prompt!r})
except Exception as _exc:
    print("AZOTH: not available - %s: %s" % (type(_exc).__name__, _exc))
'''


def menu_xml() -> str:
    """The menu file: one AZOTH menu before Help."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             f"<!-- {MARKER} -->",
             "<mainMenu>", "  <menuBar>",
             '    <subMenu id="azoth_menu">',
             "      <label>AZOTH</label>",
             "      <insertBefore>help_menu</insertBefore>"]
    for item in MENU_ITEMS:
        if item is None:
            lines.append("      <separatorItem/>")
            continue
        ident, text, prompt = item
        lines += [f'      <scriptItem id="{ident}">',
                  f"        <label>{text}</label>",
                  "        <scriptCode><![CDATA[",
                  _menu_script(prompt).rstrip("\n"),
                  "]]></scriptCode>",
                  "      </scriptItem>"]
    lines += ["    </subMenu>", "  </menuBar>", "</mainMenu>", ""]
    return "\n".join(lines)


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
