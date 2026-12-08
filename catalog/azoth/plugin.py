"""AZOTH — an assistant inside Houdini.

A hooks-only plugin (no page in ESCALE): everything happens in Houdini.
Switching it **On** writes one small package file in Houdini's preferences
(``azoth_package.py``), which gives Houdini an **AZOTH** pane (*New Pane
Tab Type › ESCALE › AZOTH*); switching it **Off** removes that file. Restart Houdini to
see the change.

The assistant itself is the ``houdini/`` folder: plain Python that needs
neither ESCALE nor any install inside Houdini. Its settings — the model,
the keys, the documentation sites — are set in the AZOTH pane, and kept in
the user's own folder (``~/.config/escale/azoth``), never in a project.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path

from . import azoth_package

log = logging.getLogger(__name__)


def _settings_module():
    """AZOTH's own settings code, read from its Houdini folder (it is plain
    Python, so ESCALE can read it too)."""
    path = Path(__file__).resolve().parent / "houdini" / "python" / "escale_azoth" \
        / "settings.py"
    name = "escale_azoth_settings_for_escale"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def status(window) -> str:
    """Shown in the plugin popover under the plugin's name."""
    count = len(azoth_package.installed())
    where = (f"in {count} Houdini preference folder{'s' if count != 1 else ''}"
             if count else "no Houdini preference folder found")
    try:
        module = _settings_module()
        resolved = module.resolve(module.load())
        model = resolved["problem"] or f"{resolved['label']} · {resolved['model']}"
    except Exception:
        log.debug("azoth settings not read", exc_info=True)
        model = "settings not read"
    return f"AZOTH {where} · {model} · set it up from the AZOTH pane in Houdini"


def activate(window) -> None:
    """Give Houdini the AZOTH pane."""
    try:
        written = azoth_package.install()
        log.info("azoth package in %d Houdini preference folder(s)", len(written))
    except OSError as exc:
        log.warning("azoth package not installed: %s", exc)
    try:
        # THE PROTOCOL's default rules, as this ESCALE writes them: what AZOTH
        # falls back to when it cannot ask ESCALE for the project's own
        from . import protocol_note

        protocol_note.write()
    except Exception:
        log.debug("azoth: the PROTOCOL note was not refreshed", exc_info=True)


def deactivate(window) -> None:
    """Plugin switched off: take AZOTH back out of Houdini."""
    azoth_package.uninstall()
