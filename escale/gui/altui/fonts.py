"""Register bundled fonts so the Protocol look is consistent across machines."""
from __future__ import annotations
import glob
import os
from ._qt import QtGui

_FONT_DIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")


def register_fonts() -> list[str]:
    """Register every .ttf/.otf in altui/assets/fonts with Qt.

    Returns the registered family names ([] if none / on failure). Missing
    fonts are non-fatal — the stylesheet falls back to Segoe UI.
    """
    families: list[str] = []
    paths = sorted(glob.glob(os.path.join(_FONT_DIR, "*.ttf")) +
                   glob.glob(os.path.join(_FONT_DIR, "*.otf")))
    for path in paths:
        fid = QtGui.QFontDatabase.addApplicationFont(path)
        if fid != -1:
            families.extend(QtGui.QFontDatabase.applicationFontFamilies(fid))
    return families
