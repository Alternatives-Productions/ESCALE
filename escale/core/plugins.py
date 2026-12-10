"""Plugin discovery — which page plugins exist, and which are switched on.

A *plugin* is a folder holding two files:

- ``plugin.yaml`` — the manifest: id, name, icon, description, version…
- ``plugin.py``   — the code, exposing ``create_page(window)`` (a page in
  the sidebar) and/or ``activate(window)`` (hooks into the shell: file
  openers, context-menu actions…). A plugin may have either or both; the
  Houdini plugin, for instance, has no page at all.

Folders are looked up in three places, later ones overriding earlier ones
when two plugins share an ``id``:

1. the built-in package ``escale/plugins/`` (ships with ESCALE),
2. the user folder ``~/.config/escale/plugins/`` (see
   :func:`escale.core.user_settings.plugins_dir`),
3. every directory listed in ``$ESCALE_PLUGIN_PATH`` (``os.pathsep``-separated).

This module never imports Qt and never runs plugin code by itself: reading
manifests is safe, and a disabled plugin is simply never loaded. The GUI
calls :func:`load_module` only for the plugins the user switched on.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import yaml

from escale.core import user_settings
from escale.core.exceptions import PluginError

MANIFEST = "plugin.yaml"
ENTRY = "plugin.py"
README = "README.md"
ICON_FILE = "icon.svg"       # optional: a plugin's own icon (else ``icon:`` names a built-in glyph)
ENV_PATH = "ESCALE_PLUGIN_PATH"

_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
log = logging.getLogger(__name__)


@dataclass
class PluginInfo:
    """One discovered plugin (its manifest, not its code)."""

    id: str
    name: str
    path: Path
    icon: str = "cube"
    color: str = ""          # the icon tile's colour on the Plugins page (#RRGGBB)
    description: str = ""
    version: str = "0.1.0"
    author: str = ""
    order: int = 100
    default_enabled: bool = True
    builtin: bool = False
    error: str = ""          # manifest problem — the plugin can't be loaded
    extra: dict = field(default_factory=dict)   # any other manifest keys

    @property
    def ok(self) -> bool:
        return not self.error

    @property
    def icon_file(self) -> Path | None:
        """The plugin's own ``icon.svg``, when it ships one."""
        f = self.path / ICON_FILE
        return f if f.is_file() else None

    @property
    def removable(self) -> bool:
        """Installed in the user's plugins folder (by the Plugins page or by
        hand): it can be uninstalled. Built-ins and $ESCALE_PLUGIN_PATH
        plugins cannot."""
        try:
            self.path.resolve().relative_to(user_dir().resolve())
            return True
        except (ValueError, OSError):
            return False


# -- where to look --------------------------------------------------------

def builtin_dir() -> Path:
    """The plugins that ship inside the ESCALE package."""
    return Path(__file__).resolve().parent.parent / "plugins"


def user_dir() -> Path:
    """The current user's own plugins folder."""
    return user_settings.plugins_dir()


def search_dirs() -> list[Path]:
    """Every folder scanned for plugins, lowest priority first."""
    dirs = [builtin_dir(), user_dir()]
    extra = os.environ.get(ENV_PATH, "")
    for raw in extra.split(os.pathsep):
        raw = raw.strip()
        if raw:
            dirs.append(Path(raw).expanduser())
    return dirs


def ensure_user_dir() -> Path | None:
    """Create the user plugins folder (with the how-to README) if missing.

    Returns the folder, or ``None`` when it cannot be created — the app
    keeps working with the built-in plugins only.
    """
    target = user_dir()
    try:
        target.mkdir(parents=True, exist_ok=True)
        readme = target / README
        source = builtin_dir() / README
        if not readme.exists() and source.exists():
            shutil.copyfile(source, readme)
        return target
    except OSError:
        return None


# -- manifests ------------------------------------------------------------

def read_manifest(folder: Path, builtin: bool = False) -> PluginInfo:
    """Read ``folder/plugin.yaml`` into a :class:`PluginInfo`.

    Never raises: a broken manifest yields an info whose ``error`` says
    what is wrong, so the settings page can show it.
    """
    fallback_id = re.sub(r"[^a-z0-9_]", "_", folder.name.lower()) or "plugin"
    info = PluginInfo(id=fallback_id, name=folder.name, path=folder, builtin=builtin)
    manifest = folder / MANIFEST
    try:
        with open(manifest, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except FileNotFoundError:
        info.error = f"missing {MANIFEST}"
        return info
    except (OSError, yaml.YAMLError) as exc:
        info.error = f"unreadable {MANIFEST}: {exc}"
        return info
    if not isinstance(data, dict):
        info.error = f"{MANIFEST} must be a mapping (key: value lines)"
        return info

    pid = str(data.get("id", fallback_id)).strip()
    if not _ID_RE.match(pid):
        info.error = (f"id {pid!r} is invalid — lowercase letters, digits and "
                      f"underscores, starting with a letter")
        return info
    info.id = pid
    info.name = str(data.get("name", folder.name)).strip() or folder.name
    info.icon = str(data.get("icon", info.icon)).strip() or info.icon
    color = str(data.get("color", "") or "").strip()
    info.color = color if re.match(r"^#[0-9A-Fa-f]{6}$", color) else ""
    info.description = str(data.get("description", "")).strip()
    info.version = str(data.get("version", info.version)).strip()
    info.author = str(data.get("author", "")).strip()
    try:
        info.order = int(data.get("order", info.order))
    except (TypeError, ValueError):
        info.order = 100
    info.default_enabled = bool(data.get("enabled", True))
    known = {"id", "name", "icon", "color", "description", "version", "author",
             "order", "enabled"}
    info.extra = {k: v for k, v in data.items() if k not in known}
    if not (folder / ENTRY).exists():
        info.error = f"missing {ENTRY}"
    return info


def discover(dirs: list[Path] | None = None) -> list[PluginInfo]:
    """Scan the search folders; return plugins sorted by (order, name).

    A plugin found later (user folder, then ``$ESCALE_PLUGIN_PATH``) replaces
    an earlier one with the same id, so a user can override a built-in.
    """
    dirs = search_dirs() if dirs is None else list(dirs)
    builtin = builtin_dir()
    found: dict[str, PluginInfo] = {}
    for base in dirs:
        try:
            children = sorted(p for p in base.iterdir() if p.is_dir())
        except OSError:
            continue
        for child in children:
            if child.name.startswith((".", "_")):
                continue
            if not (child / MANIFEST).exists() and not (child / ENTRY).exists():
                continue   # just a folder, not a plugin
            info = read_manifest(child, builtin=(base == builtin))
            if info.id in found:
                log.debug("plugin %s at %s overrides %s", info.id, child,
                          found[info.id].path)
            if info.error:
                log.warning("plugin %s (%s): %s", info.id, child, info.error)
            found[info.id] = info
    plugins = sorted(found.values(), key=lambda i: (i.order, i.name.lower(), i.id))
    log.debug("plugins found: %s", ", ".join(p.id for p in plugins) or "none")
    return plugins


# -- on / off -------------------------------------------------------------

def is_enabled(info: PluginInfo, settings: dict | None = None) -> bool:
    """The user's switch for this plugin, falling back to the manifest default."""
    settings = user_settings.load() if settings is None else settings
    switches = settings.get("plugins") or {}
    if info.id in switches:
        return bool(switches[info.id])
    return info.default_enabled


def enabled(plugins: list[PluginInfo] | None = None,
            settings: dict | None = None) -> list[PluginInfo]:
    """The loadable plugins the user has switched on, in display order."""
    plugins = discover() if plugins is None else plugins
    settings = user_settings.load() if settings is None else settings
    return [p for p in plugins if p.ok and is_enabled(p, settings)]


def set_enabled(settings: dict, plugin_id: str, on: bool) -> dict:
    """Flip one switch in a settings dict (caller saves)."""
    settings.setdefault("plugins", {})[plugin_id] = bool(on)
    return settings


# -- loading --------------------------------------------------------------

def forget_modules(plugin_id: str) -> None:
    """Drop what Python kept of a plugin's own files (``from . import
    helper``), so the next `load_module` reads them from disk again. Called
    after a plugin is installed or updated: without it ``plugin.py`` was the
    new one and its helpers the old ones until ESCALE was restarted — an
    updated AZOTH went on writing the old Houdini files."""
    prefix = f"escale_plugin_{plugin_id}."
    for name in [n for n in sys.modules if n.startswith(prefix)]:
        sys.modules.pop(name, None)


def load_module(info: PluginInfo) -> ModuleType:
    """Import ``plugin.py`` for *info* and check it exposes ``create_page``
    and/or ``activate``.

    Raises :class:`PluginError` with a readable message on any failure.
    """
    if info.error:
        raise PluginError(f"{info.name}: {info.error}")
    entry = info.path / ENTRY
    module_name = f"escale_plugin_{info.id}"
    try:
        # loaded as a package rooted at the plugin folder, so plugin.py can
        # ``from . import helper`` any sibling module it ships with
        spec = importlib.util.spec_from_file_location(
            module_name, entry, submodule_search_locations=[str(info.path)])
        if spec is None or spec.loader is None:
            raise PluginError(f"{info.name}: cannot import {entry}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
    except PluginError:
        raise
    except Exception as exc:  # a plugin's bug must never take the app down
        sys.modules.pop(module_name, None)
        raise PluginError(f"{info.name}: {type(exc).__name__}: {exc}") from exc
    has_page = callable(getattr(module, "create_page", None))
    has_hook = callable(getattr(module, "activate", None))
    if not (has_page or has_hook):
        raise PluginError(f"{info.name}: {ENTRY} has neither create_page(window) "
                          f"nor activate(window)")
    log.debug("plugin %s loaded from %s", info.id, entry)
    return module
