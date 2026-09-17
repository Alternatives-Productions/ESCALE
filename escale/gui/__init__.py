"""ESCALE standalone GUI (PySide6/PySide2 via qtpy).

``launch`` is exposed lazily so importing lightweight submodules (e.g. viewmodel,
theme) does not pull in Qt.
"""

__all__ = ["launch"]


def __getattr__(name):
    if name == "launch":
        from escale.gui.app import launch
        return launch
    raise AttributeError(f"module 'escale.gui' has no attribute {name!r}")
