"""DERIVE's hooks into ESCALE: the page, and a status line for the plug
button.

The engine (graph, nodes, cooking, writing) is Qt-free and also runs from
the command line (``python -m escale.plugins.derive``); the page lives in
``gui/``. Without USD (``pip install usd-core``) the page explains what is
missing instead of failing.
"""

from __future__ import annotations

import importlib
from pathlib import Path


# DERIVE's own hotkeys, listed in Settings → User → Hotkeys and by F1
# (they work while the graph has the keyboard)
HOTKEYS = [
    ("Tab", "Search a node and add it under the mouse (right-click does the same)"),
    (("Delete", "Backspace"), "Remove the selected nodes and links"),
    ("F", "Frame the selected nodes — or the whole graph"),
    ("Ctrl+A", "Select every node"),
    (("Ctrl+Z", "Ctrl+Shift+Z"), "Undo / redo"),
    ("Mouse wheel", "Zoom"),
    (("Middle button", "Alt + drag"), "Move the view"),
    (("Up", "Down", "Enter", "Esc"), "In the node search: choose, add, close"),
]


def _module(name: str):
    """A DERIVE module, imported once. The built-in copy is the real package
    ``escale.plugins.derive`` (the one the command line and tests use, so
    there is a single node registry); a copy installed elsewhere loads as
    its own package."""
    try:
        import escale.plugins.derive as builtin
        if Path(builtin.__file__).parent.resolve() == Path(__file__).parent.resolve():
            return importlib.import_module(f"escale.plugins.derive.{name}")
    except ImportError:
        pass
    return importlib.import_module(f".{name}", __package__)


def _usd_version() -> str | None:
    try:
        from pxr import Usd
    except ImportError:
        return None
    _major, minor, patch = Usd.GetVersion()
    return f"{minor}.{patch:02d}"


def create_page(window):
    if _usd_version() is None:
        from escale.gui.plugin_page import PlaceholderPage
        return PlaceholderPage(
            window, "DERIVE", "node",
            "DERIVE needs USD, which is not installed in this Python. Install it "
            "with: pip install usd-core (the Windows build ships it), then restart.",
            ["Build asset, shot and sequence packages with nodes",
             "See the scene graph and layer stack they make",
             "Publish them for Houdini and Maya"])
    return _module("gui.page").DerivePage(window)


def status(window) -> str:
    version = _usd_version()
    if version is None:
        return "USD not installed (pip install usd-core)"
    return f"USD {version}"
