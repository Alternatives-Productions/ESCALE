"""ESCALE's icon in the system tray (beside the clock) and its launch menu.

While ESCALE runs, its icon sits in the system tray. A right-click on it
opens a short menu:

- **Open ESCALE** — bring the window back to the front (a click on the icon
  does the same);
- one line per **software** a plugin can start (*Houdini*, when the Houdini
  plugin is on): an empty session, started with the setup of the project
  that is open — its variables, its folders, the plugin's own tools. A
  plugin adds its line with ``window.register_launcher``;
- **Quit ESCALE**.

Closing the window quits ESCALE, as it always did — unless *Keep ESCALE
running when I close its window* is on (Settings → User → Preferences):
then the window is only put away, the icon stays, and *Quit ESCALE* is how
it is closed for good. ESCALE needs nothing running in the background (a
software started from it carries everything it needs): staying is only a
shortcut to this menu.

A desktop without a system tray gets no icon, and closing the window there
always quits: ESCALE never stays where it could not be found again.

The menu's lines are worked out by :func:`menu_entries` — plain data, no
Qt — so they can be checked without a desktop.
"""

from __future__ import annotations

import logging

from qtpy.QtCore import QObject
from qtpy.QtGui import QIcon
from qtpy.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from escale.gui import theme

log = logging.getLogger(__name__)

OPEN = "Open ESCALE"
QUIT = "Quit ESCALE"
NO_PROJECT = "Open a project to start a software with its setup"
NO_SOFTWARE = "No software to start — see the Plugins page"
STILL_RUNNING = ("ESCALE is still running. Right-click this icon to open it, "
                 "start a software, or quit.")


def menu_entries(window, open_window, quit_app) -> list:
    """The lines of the menu, top to bottom: ``(text, handler)`` — a handler
    of ``None`` is a greyed line that only says something — and ``None`` for
    a separator. *window* is the main window, or ``None`` when no project is
    open (the landing page)."""
    lines: list = [(OPEN, open_window), None]
    if window is None:
        lines.append((NO_PROJECT, None))
    else:
        found = window.launcher_entries()
        if not found:
            lines.append((NO_SOFTWARE, None))
        else:
            lines.append((f"Start for {window.pvm.project.name}", None))
        for label, detail, handler in found:
            text = f"{label}  ·  {detail}" if detail else label
            lines.append((text, lambda h=handler: window.run_launcher(h)))
    lines += [None, (QUIT, quit_app)]
    return lines


class Tray(QObject):
    """The icon and its menu. Made by the application (``gui/app.py``),
    which tells it what the window is (:meth:`set_window`)."""

    def __init__(self, open_window, quit_app, icon: QIcon | None = None, parent=None):
        super().__init__(parent)
        self._open = open_window
        self._quit = quit_app
        self._window = None
        self._told = False                   # "still running" is said once
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.refresh)
        self.icon = QSystemTrayIcon(icon or QIcon(str(theme.ASSETS_DIR / "logo.png")), self)
        self.icon.setToolTip("ESCALE")
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._clicked)
        self.refresh()

    # -- what it shows ---------------------------------------------------

    def set_window(self, window) -> None:
        """The main window changed (a project was opened, or closed)."""
        self._window = window
        if window is not None:
            window.launchers_changed.connect(self.refresh)
            window.said.connect(self._said)
        self.refresh()

    def entries(self) -> list:
        return menu_entries(self._window, self._open, self._quit)

    def refresh(self) -> None:
        """Write the menu again from what is true now."""
        self.menu.clear()
        try:
            lines = self.entries()
        except RuntimeError:                 # the window was deleted by Qt
            self._window = None
            lines = self.entries()
        for line in lines:
            if line is None:
                self.menu.addSeparator()
                continue
            text, handler = line
            action = self.menu.addAction(text)
            if handler is None:
                action.setEnabled(False)
            else:
                action.triggered.connect(lambda _=False, h=handler: h())

    # -- the icon -------------------------------------------------------------

    def available(self) -> bool:
        """True when this desktop has a system tray and the icon is in it."""
        return bool(QSystemTrayIcon.isSystemTrayAvailable() and self.icon.isVisible())

    def show(self) -> None:
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.icon.show()
        else:
            log.debug("no system tray on this desktop: no icon, no launch menu")

    def hide(self) -> None:
        self.icon.hide()                     # no ghost icon left when ESCALE quits

    def tell_still_running(self) -> None:
        """The window was put away: say once where ESCALE went."""
        if self._told:
            return
        self._told = True
        self.icon.showMessage("ESCALE", STILL_RUNNING,
                              QSystemTrayIcon.MessageIcon.Information, 6000)

    def _clicked(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self._open()

    def _said(self, message: str, kind: str) -> None:
        """A message of a window that is put away would be seen by no one:
        it is shown from the icon instead (a software that did not start)."""
        try:
            if self._window is None or self._window.isVisible():
                return
        except RuntimeError:
            return
        icon = (QSystemTrayIcon.MessageIcon.Warning if kind == "error"
                else QSystemTrayIcon.MessageIcon.Information)
        self.icon.showMessage("ESCALE", message, icon, 6000)


def keeps_running(settings: dict | None) -> bool:
    """The user's choice: does closing the window keep ESCALE running?"""
    prefs = (settings or {}).get("preferences")
    return bool(isinstance(prefs, dict) and prefs.get("close_to_tray", False))


def create(open_window, quit_app):
    """The tray of this application, shown — or ``None`` where the desktop
    has no system tray (or Qt cannot make one)."""
    try:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.debug("no system tray on this desktop")
            return None
        tray = Tray(open_window, quit_app, parent=QApplication.instance())
        tray.show()
        return tray
    except Exception:  # never a reason not to start
        log.debug("system tray not started", exc_info=True)
        return None
