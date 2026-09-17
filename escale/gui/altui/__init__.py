"""altui — the Alternatives Productions 'Protocol' design kit for PySide apps."""
from .tokens import COLORS, FONTS, SIZES, qss

__all__ = ["COLORS", "FONTS", "SIZES", "qss",
           "apply", "eyebrow", "hr", "logo_label",
           "primary_button", "secondary_button"]

_LAZY = {
    "apply": "theme",
    "eyebrow": "widgets", "hr": "widgets", "logo_label": "widgets",
    "primary_button": "widgets", "secondary_button": "widgets",
}


def __getattr__(name):
    mod = _LAZY.get(name)
    if mod is None:
        raise AttributeError(f"module 'altui' has no attribute {name!r}")
    import importlib
    return getattr(importlib.import_module(f".{mod}", __name__), name)
