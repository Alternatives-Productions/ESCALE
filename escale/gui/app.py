"""Application entry point: builds the QApplication and shows the main window."""

from __future__ import annotations

import sys
from pathlib import Path

from escale.gui import settings
from escale.gui.theme import register_fonts, stylesheet


def launch(project_path: str | None = None) -> int:
    """Launch the standalone ESCALE GUI. Returns the Qt exit code."""
    from qtpy.QtWidgets import QApplication

    app = QApplication.instance()
    owns_app = app is None
    if owns_app:
        app = QApplication(sys.argv)
    app.setApplicationName("ESCALE")
    app.setOrganizationName("ESCALE")
    register_fonts()
    app.setStyleSheet(stylesheet())

    # Import here so the module is usable for offscreen tests without a window.
    from escale.core import Project
    from escale.gui.main_window import MainWindow

    project = None
    candidate = project_path or settings.last_project()
    if candidate and Path(candidate).exists():
        try:
            project = Project.load(Path(candidate))
        except Exception:
            project = None

    window = MainWindow(project)
    window.show()

    if owns_app:
        run = getattr(app, "exec", None) or app.exec_
        return run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(launch())
