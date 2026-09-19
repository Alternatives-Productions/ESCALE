"""Application entry: fonts, stylesheet, project resolution, main window."""

from __future__ import annotations

import sys
from pathlib import Path

from escale.core import user_settings as core_user
from escale.core.exceptions import ProjectNotFoundError
from escale.core.project import Project


def _resolve_project(explicit: str | None, settings: dict):
    """Project from --project, else the last one opened; None if neither."""
    candidates = []
    if explicit:
        candidates.append(explicit)
    last = settings.get("last_project", "")
    if last:
        candidates.append(last)
    for candidate in candidates:
        try:
            return Project.load(Path(candidate))
        except ProjectNotFoundError:
            continue
    return None


def launch(project_path: str | None = None) -> int:
    from qtpy.QtGui import QFont
    from qtpy.QtWidgets import QApplication, QMessageBox

    from escale.gui import theme
    from escale.gui.dialogs import NewProjectDialog
    from escale.gui.main_window import MainWindow

    if project_path is None:
        args = [a for a in sys.argv[1:] if not a.startswith("-")]
        if "--project" in sys.argv:
            idx = sys.argv.index("--project")
            if idx + 1 < len(sys.argv):
                project_path = sys.argv[idx + 1]
        elif args:
            project_path = args[0]

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("ESCALE")
    theme.register_fonts()
    settings = core_user.load()
    base = float(settings.get("preferences", {}).get("text_size", 14.5))
    font = QFont(theme.SANS)
    font.setPixelSize(round(base))
    font.setWeight(QFont.Weight.Medium)
    app.setFont(font)
    app.setStyleSheet(theme.stylesheet(base))

    project = _resolve_project(project_path, settings)
    if project is None:
        dlg = NewProjectDialog(None, str(Path.home()))
        if not dlg.exec() or dlg.result_data is None:
            return 1
        d = dlg.result_data
        try:
            project = Project.create(Path(d["root"]) / d["name"],
                                     d["name"], d["abbr"])
        except OSError as exc:
            QMessageBox.critical(None, "ESCALE", f"Could not create project: {exc}")
            return 1

    core_user.update(last_project=str(project.root))
    window = MainWindow(project, core_user.load())
    window.show()
    return app.exec()
