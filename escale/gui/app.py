"""Application entry: fonts, stylesheet, landing-first window flow.

The app always starts on the Landing page (create / browse / recent);
``--project PATH`` skips straight into that project. The project button
in the browser's sidebar leads back to the landing. ``-v`` / ``--verbose``
(or ``ESCALE_VERBOSE=1``) prints what the app does to the terminal.

On Windows the app tells the taskbar it is "ESCALE", not "Python"
(:func:`_windows_taskbar_identity`), so its windows group under the ESCALE
icon when started from ``ESCALE.exe`` (see ``tools/windows/``).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from escale import log as escale_log
from escale.core import osutil
from escale.core import plugins as core_plugins
from escale.core import user_settings as core_user
from escale.core.exceptions import ProjectNotFoundError
from escale.core.project import Project

log = logging.getLogger(__name__)

APP_USER_MODEL_ID = "ESCALE.PipelineManager"   # Windows taskbar grouping key


def _windows_taskbar_identity() -> None:
    """Give this process its own taskbar identity on Windows.

    Without it Windows groups ESCALE under ``pythonw.exe`` and shows the
    Python icon. Must run before the first window opens. Does nothing
    elsewhere, and never fails the launch.
    """
    if not osutil.is_windows():
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError) as exc:  # pragma: no cover - Windows only
        log.debug("taskbar identity not set: %s", exc)


class _AppFlow:
    """Keeps the landing and main windows alive and switches between them."""

    def __init__(self):
        self.landing = None
        self.window = None

    def show_landing(self) -> None:
        from escale.gui.landing import Landing

        log.debug("showing landing")
        self.landing = Landing()
        self.landing.project_opened.connect(self.open_project)
        self.landing.show()
        if self.window is not None:
            self.window.close()
            self.window = None

    def open_project(self, project) -> None:
        from escale.gui.main_window import MainWindow

        log.info("opening project %s [%s] at %s", project.name,
                 project.abbreviation, project.root)
        core_user.remember_project(project.name, project.abbreviation,
                                   project.root)
        self.window = MainWindow(project, core_user.load())
        self.window.home_requested.connect(self.show_landing)
        self.window.show()
        # a little message when a newer ESCALE or plugin is out (once per launch)
        from qtpy.QtCore import QTimer
        QTimer.singleShot(1500, self.window.check_updates)
        if self.landing is not None:
            self.landing.close()
            self.landing = None


def launch(project_path: str | None = None, verbose: bool | None = None) -> int:
    from qtpy.QtGui import QIcon
    from qtpy.QtWidgets import QApplication

    from escale.gui import theme

    if project_path is None and "--project" in sys.argv:
        idx = sys.argv.index("--project")
        if idx + 1 < len(sys.argv):
            project_path = sys.argv[idx + 1]
    if verbose is None and ("-v" in sys.argv or "--verbose" in sys.argv):
        verbose = True
    escale_log.setup(verbose)
    escale_log.install_qt_handler()
    log.debug("launch: project=%s argv=%s", project_path, sys.argv[1:])

    _windows_taskbar_identity()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("ESCALE")
    app.setWindowIcon(QIcon(str(theme.ASSETS_DIR / "logo.png")))
    settings = core_user.load()
    core_plugins.ensure_user_dir()   # ~/.config/escale/plugins + README
    base = float(settings.get("preferences", {}).get("text_size", 14.5))
    theme.apply(app, base)           # style, palette, fonts, stylesheet
    from escale.gui import keys, motion
    motion.set_enabled(bool(settings.get("preferences", {}).get("motion", True)))
    keys.install(app)                # the focus ring, Enter on the focused button

    flow = _AppFlow()
    project = None
    if project_path:
        try:
            project = Project.load(Path(project_path))
        except ProjectNotFoundError as exc:
            log.warning("--project %s: %s", project_path, exc)
            project = None
    if project is not None:
        flow.open_project(project)
    else:
        flow.show_landing()
        if project_path:
            from escale.core import prism

            if prism.locate(project_path) is not None:   # offer to adopt it
                flow.landing._open_root(str(project_path))
    return app.exec()
