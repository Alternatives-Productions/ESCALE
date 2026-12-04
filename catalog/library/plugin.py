"""Library — the plugin's hooks into ESCALE.

One page, shown as a **tab of the top bar** (``tab: true`` in the manifest)
rather than in the plugins list. The rules are in ``library.py`` (no Qt),
the interface in ``page.py``.
"""

from __future__ import annotations


def create_page(window):
    from .page import LibraryPage

    page = LibraryPage(window)
    page.open_requested.connect(window.open_path)
    return page


def status(window) -> str:
    """Shown under the plugin's name in the plugins panel."""
    from . import library

    try:
        level = library.project_level(window.pvm.project)
        return f"{library.count(level)} resources in the project library · {level.root}"
    except Exception as exc:
        return f"Library: {exc}"
