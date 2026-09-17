"""PySide2-then-PySide6 import shim. Import Qt from here so apps work under
Houdini (PySide2) and standalone (PySide6)."""
try:
    from PySide2 import QtWidgets, QtCore, QtGui, QtSvg  # noqa: F401
    EXEC = "exec_"
except ImportError:  # pragma: no cover
    from PySide6 import QtWidgets, QtCore, QtGui, QtSvg  # noqa: F401
    EXEC = "exec"
