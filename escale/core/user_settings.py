"""Per-user settings — profile, DCC paths, preferences.

Stored outside any project, per machine/user:

- Linux/macOS: ``$XDG_CONFIG_HOME/escale/settings.yaml`` (default ``~/.config``)
- Windows:     ``%APPDATA%/ESCALE/settings.yaml``
- Override:    ``$ESCALE_USER_CONFIG`` (full path to the YAML file)
"""

from __future__ import annotations

import copy
import getpass
import logging
import os
import sys
from pathlib import Path

import yaml

_FILENAME = "settings.yaml"
log = logging.getLogger(__name__)

# Which Houdini is started (``houdini_product``): each one is its own
# program in Houdini's folder and takes its own kind of license. The Houdini
# plugin knows the program behind each (its ``houdini_app.PRODUCTS``).
HOUDINI_PRODUCTS = (
    ("auto", "Automatic"),
    ("core", "Core"),
    ("fx", "FX"),
    ("indie", "Indie"),
    ("apprentice", "Apprentice"),
)


def defaults() -> dict:
    """Fresh default user settings."""
    try:
        login = getpass.getuser()
    except Exception:  # pragma: no cover - exotic environments
        login = "user"
    return {
        "display_name": "",
        "login": login,
        "email": "",
        "role": "",
        "dcc": {"houdini": "", "maya": "", "nuke": "", "resolve": ""},
        "houdini_product": "auto",         # auto | core | fx | indie | apprentice
        "preferences": {
            "default_view": "list",        # list | grid
            "open_after_save": "stay",     # stay | open
            "text_size": 14.5,             # px, 13-16
            # closing the window: False = ESCALE quits; True = it stays in
            # the system tray (its icon's menu: open, start a software, quit)
            "close_to_tray": False,
            # a file on a share holding the studio's naming convention, the one
            # new projects start with; blank = kept on this computer
            "studio_convention_file": "",
        },
        "variables": {},
        "layout": {},            # my default folder layout for new projects; {} = THE PROTOCOL's
        "plugins": {},           # {plugin id: True/False}; missing = plugin default
        "last_project": "",
        "recent_projects": [],   # [{name, abbr, root}], newest first
    }


def settings_path() -> Path:
    """Where the user settings file lives on this machine."""
    override = os.environ.get("ESCALE_USER_CONFIG")
    if override:
        return Path(override)
    if sys.platform == "win32":  # pragma: no cover - not exercised on CI
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "ESCALE" / _FILENAME
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "escale" / _FILENAME


def plugins_dir() -> Path:
    """Where this user's own plugins live: a ``plugins/`` folder next to the
    settings file (``~/.config/escale/plugins`` on Linux)."""
    return settings_path().parent / "plugins"


def _merge(base: dict, extra: dict) -> dict:
    """Recursively merge *extra* over *base* (dicts only)."""
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load() -> dict:
    """Load user settings, merged over defaults. Missing/broken file -> defaults."""
    path = settings_path()
    base = defaults()
    if not path.exists():
        return base
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except Exception:
        return base
    if not isinstance(data, dict):
        return base
    return _merge(base, data)


def save(settings: dict) -> Path | None:
    """Write *settings* to disk. Returns the path, or None if unwritable."""
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            yaml.dump(settings, f, default_flow_style=False, sort_keys=False,
                      allow_unicode=True)
        log.debug("user settings saved to %s", path)
        return path
    except OSError as exc:
        log.warning("cannot write user settings %s: %s", path, exc)
        return None


def update(**changes) -> dict:
    """Load, apply top-level *changes*, save, and return the result."""
    settings = _merge(load(), copy.deepcopy(changes))
    save(settings)
    return settings


def remember_project(name: str, abbr: str, root, limit: int = 5) -> dict:
    """Record a project at the top of the recent list (deduped by root)."""
    settings = load()
    root = str(root)
    recents = [r for r in settings.get("recent_projects", [])
               if isinstance(r, dict) and str(r.get("root")) != root]
    recents.insert(0, {"name": name, "abbr": abbr, "root": root})
    settings["recent_projects"] = recents[:limit]
    settings["last_project"] = root
    save(settings)
    return settings
