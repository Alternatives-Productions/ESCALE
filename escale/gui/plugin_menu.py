"""The plugin popover — the sidebar's plug button.

A small panel listing every plugin ESCALE found, with its On/Off switch,
what it is doing right now (a plugin may expose ``status(window)``) and
two shortcuts: the Plugins section of Settings and the user's plugin
folder. Switching a plugin here applies immediately (saved to the user
settings and re-mounted), unlike Settings where changes wait for Save.
"""

from __future__ import annotations

import logging

from qtpy.QtCore import QPoint, Qt, QTimer
from qtpy.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from escale.core import plugins as core_plugins
from escale.gui import icons, theme
from escale.gui.dialogs import PillRow
from escale.gui.widgets import btn, clear_layout, hline, label

log = logging.getLogger(__name__)

WIDTH = 360


class PluginPopover(QFrame):
    """Popup anchored above the sidebar's plug button; closes on any click
    outside of it."""

    def __init__(self, window, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.win = window
        self.setObjectName("popover")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"#popover {{ background: {theme.PANEL}; border: 1px solid {theme.LINE2};"
            f"border-radius: 12px; }}")
        self.setFixedWidth(WIDTH)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(14, 12, 14, 12)
        self._lay.setSpacing(8)
        self.rebuild()

    def rebuild(self) -> None:
        clear_layout(self._lay)
        infos = core_plugins.discover()
        on_ids = {p.id for p in self.win.plugins}
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label("PLUGINS", "sec-title"))
        head.addStretch(1)
        head.addWidget(label(f"{len(on_ids)} on · {len(infos)} found", "faint small"))
        self._lay.addLayout(head)
        if not infos:
            self._lay.addWidget(label("No plugins found.", "dim"))
        for info in infos:
            self._lay.addWidget(self._row(info, info.id in on_ids))
        self._lay.addWidget(hline())
        foot = QHBoxLayout()
        foot.setSpacing(8)
        settings = btn("Plugin settings", "gear", sm=True)
        settings.clicked.connect(self._open_settings)
        foot.addWidget(settings)
        folder = btn("Open folder", "open", sm=True)
        folder.setToolTip("Your own plugins live here")
        folder.clicked.connect(self._open_folder)
        foot.addWidget(folder)
        foot.addStretch(1)
        self._lay.addLayout(foot)
        self.adjustSize()

    def _row(self, info, on: bool) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        ico = QLabel()
        ico.setFixedSize(28, 28)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setPixmap(icons.icon_pixmap(
            info.icon if info.icon in icons.names() else "cube",
            theme.RED if on else theme.FAINT, 15))
        ico.setStyleSheet(f"background: {theme.PANEL2}; border-radius: 8px;")
        lay.addWidget(ico)
        txt = QVBoxLayout()
        txt.setSpacing(1)
        name = label(info.name, "strong")
        if not on:
            name.setStyleSheet(f"color: {theme.MUTE};")
        txt.addWidget(name)
        error = info.error or self.win.plugin_errors.get(info.id, "")
        if error:
            sub = label(error, "small")
            sub.setStyleSheet(f"color: {theme.RED}; font-size: 11.5px;")
        else:
            text = self.win.plugin_status(info.id) if on else info.description
            sub = label(text or ("on" if on else "off"), "faint small")
        sub.setWordWrap(True)
        txt.addWidget(sub)
        lay.addLayout(txt, 1)
        if info.ok:
            toggle = PillRow([("on", "On", None), ("off", "Off", None)],
                             "on" if on else "off")
            toggle.changed.connect(
                lambda v, pid=info.id: self._toggle(pid, v == "on"))
            lay.addWidget(toggle)
        else:
            lay.addWidget(label("unavailable", "faint small"))
        return row

    # -- actions ------------------------------------------------------------

    def _toggle(self, plugin_id: str, on: bool) -> None:
        log.debug("popover: plugin %s -> %s", plugin_id, "on" if on else "off")
        self.win.toggle_plugin(plugin_id, on)
        # the pill that fired this is still in its own handler: rebuild later
        QTimer.singleShot(0, self.rebuild)

    def _open_settings(self) -> None:
        self.close()
        self.win.open_plugin_settings()

    def _open_folder(self) -> None:
        self.close()
        folder = core_plugins.user_dir()
        if core_plugins.ensure_user_dir() is None:
            self.win.toast(f"Cannot create {folder}")
            return
        self.win.open_path(str(folder))

    # -- placement -----------------------------------------------------------

    def pop_above(self, anchor: QWidget) -> None:
        """Show the popover with its bottom-left corner above *anchor*."""
        self.adjustSize()
        top_left = anchor.mapToGlobal(QPoint(0, 0))
        self.move(top_left.x() - WIDTH + anchor.width(),
                  top_left.y() - self.height() - 8)
        self.show()
