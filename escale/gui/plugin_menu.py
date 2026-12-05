"""The plugin panel — the plug button of the left panel's PLUGINS group:
the one door to plugin management (quick switches here, *All plugins* for
the page that downloads and updates).

A small floating panel listing every plugin ESCALE found, with its On/Off
switch, what it is doing right now (a plugin may expose ``status(window)``)
and two shortcuts: the Plugins section of Settings and the user's plugin
folder. Switching a plugin here applies immediately (saved to the user
settings and re-mounted), unlike Settings where changes wait for Save.

It opens above the plug button and stays open while you work. Drag it by
its header, resize it from the bottom-right corner; where you leave it is
remembered (user settings, ``ui.plugin_panel``). Double-click the header to
send it back to its default place. The plug button, the cross or Esc close it.
"""

from __future__ import annotations

import logging

from qtpy.QtCore import QPoint, QRect, Qt, QTimer
from qtpy.QtGui import QGuiApplication
from qtpy.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea, QSizeGrip,
                            QVBoxLayout, QWidget)

from escale.core import plugins as core_plugins
from escale.core import user_settings as core_user
from escale.gui import icons, theme
from escale.gui.widgets import IconButton, Switch, btn, hline, label, swap_widget

log = logging.getLogger(__name__)

WIDTH = 360
MIN_W, MIN_H = 300, 170
SETTINGS_KEY = "plugin_panel"          # under user_settings["ui"]: [x, y, w, h]


class _Handle(QWidget):
    """The panel's header: drag to move the panel, double-click to reset."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self._grab: QPoint | None = None
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip("Drag to move · double-click to put it back")

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.panel.user_placed = True
        handle = self.panel.windowHandle()
        # the window manager moves it (Wayland allows nothing else); else by hand
        if handle is not None and handle.startSystemMove():
            self._grab = None
        else:
            self._grab = event.globalPosition().toPoint() - self.panel.frameGeometry().topLeft()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._grab is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.panel.move(event.globalPosition().toPoint() - self._grab)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._grab = None
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        # no super(): it would re-send a press (see the Qt pitfalls note)
        event.accept()
        QTimer.singleShot(0, self.panel.reset_place)


class _Grip(QSizeGrip):
    """The resize corner; marks the panel as placed by the user."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.setFixedSize(16, 16)
        self.setToolTip("Drag to resize")

    def mousePressEvent(self, event) -> None:
        self.panel.user_placed = True
        super().mousePressEvent(event)


class PluginPopover(QWidget):
    """Floating panel anchored above the sidebar's plug button."""

    def __init__(self, window, parent=None):
        super().__init__(parent or window,
                         Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.win = window
        self.user_placed = False
        self._anchor: QWidget | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMinimumSize(MIN_W, MIN_H)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("popover")
        card.setStyleSheet(
            f"#popover {{ background: {theme.PANEL}; border: 1px solid {theme.LINE2};"
            f"border-radius: {theme.RADIUS_LG}px; }}")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 8, 8, 6)
        lay.setSpacing(8)

        self.handle = _Handle(self)
        hl = QHBoxLayout(self.handle)
        hl.setContentsMargins(0, 2, 0, 2)
        hl.setSpacing(8)
        grip_ico = QLabel()
        grip_ico.setPixmap(icons.icon_pixmap("dots", theme.FAINT, 14))
        hl.addWidget(grip_ico)
        hl.addWidget(label("PLUGINS", "sec-title"))
        hl.addStretch(1)
        self.count = label("", "faint small")
        hl.addWidget(self.count)
        close = IconButton("x", 13)
        close.setToolTip("Close (Esc)")
        close.clicked.connect(self.close)
        hl.addWidget(close)
        lay.addWidget(self.handle)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)
        lay.addWidget(hline())

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(8)
        settings = btn("All plugins", "plug", sm=True)
        settings.setToolTip("The Plugins page: download, update, switch")
        settings.clicked.connect(self._open_settings)
        foot.addWidget(settings)
        folder = btn("Open folder", "open", sm=True)
        folder.setToolTip("Your own plugins live here")
        folder.clicked.connect(self._open_folder)
        foot.addWidget(folder)
        foot.addStretch(1)
        foot.addWidget(_Grip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        lay.addLayout(foot)
        self.rebuild()

    # -- content ---------------------------------------------------------------

    def rebuild(self) -> None:
        infos = core_plugins.discover()
        on_ids = {p.id for p in self.win.plugins}
        self.count.setText(f"{len(on_ids)} on · {len(infos)} found")
        host = QWidget()
        rows = QVBoxLayout(host)
        rows.setContentsMargins(0, 0, 6, 0)
        rows.setSpacing(8)
        if not infos:
            rows.addWidget(label("No plugins found.", "dim"))
        for info in infos:
            rows.addWidget(self._row(info, info.id in on_ids))
        rows.addStretch(1)
        self._rows = rows
        swap_widget(self.scroll, host)
        if not self.user_placed:
            self._place()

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
            theme.INK if on else theme.FAINT, 15))
        ico.setStyleSheet(f"background: {theme.PANEL2}; border-radius: {theme.RADIUS}px;")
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
            sub.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
        else:
            text = self.win.plugin_status(info.id) if on else info.description
            sub = label(text or ("on" if on else "off"), "faint small")
        sub.setWordWrap(True)
        txt.addWidget(sub)
        lay.addLayout(txt, 1)
        if info.ok:
            toggle = Switch(on)                      # as on the Plugins page
            toggle.setToolTip("Switch this plugin on or off — applies at once")
            toggle.changed.connect(lambda state, pid=info.id: self._toggle(pid, state))
            lay.addWidget(toggle)
        else:
            lay.addWidget(label("unavailable", "faint small"))
        return row

    # -- actions ------------------------------------------------------------

    def _toggle(self, plugin_id: str, on: bool) -> None:
        log.debug("plugin panel: %s -> %s", plugin_id, "on" if on else "off")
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

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self._remember()
        super().closeEvent(event)

    # -- placement -----------------------------------------------------------

    def pop_above(self, anchor: QWidget) -> None:
        """Show the panel where the user left it, else above *anchor*."""
        self._anchor = anchor
        saved = self._saved_rect()
        if saved is not None:
            self.user_placed = True
            self.setGeometry(saved)
        else:
            self._place()
        self.show()
        self.raise_()
        self.activateWindow()

    def reset_place(self) -> None:
        """Back to the default place and size; forget the saved one."""
        self.user_placed = False
        ui = self.win.user_settings.get("ui")
        if isinstance(ui, dict) and ui.pop(SETTINGS_KEY, None) is not None:
            core_user.save(self.win.user_settings)
        self._place()

    def _natural_height(self) -> int:
        rows = self._rows
        w = WIDTH - 40
        body = rows.heightForWidth(w) if rows.hasHeightForWidth() else -1
        if body < 0:
            body = rows.sizeHint().height()
        chrome = self.handle.sizeHint().height() + 32 + 8 * 3 + 14
        return body + chrome

    def _screen_area(self) -> QRect | None:
        screen = (self._anchor.screen() if self._anchor is not None else None) \
            or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else None

    def _place(self) -> None:
        """Above the plug button, starting at its left edge (the button sits
        near the window's left side), kept inside the screen."""
        anchor = self._anchor
        if anchor is None:
            return
        area = self._screen_area()
        h = self._natural_height()
        if area is not None:
            h = min(h, area.height() - 16)
        self.resize(WIDTH, max(MIN_H, h))
        top_left = anchor.mapToGlobal(QPoint(0, 0))
        x = top_left.x() - 6
        y = top_left.y() - self.height() - 8
        if area is not None:
            x = max(area.left() + 8, min(x, area.right() - self.width() - 8))
            if y < area.top() + 8:          # no room above: open below the button
                y = top_left.y() + anchor.height() + 8
            y = max(area.top() + 8, min(y, area.bottom() - self.height() - 8))
        self.move(x, y)

    def _saved_rect(self) -> QRect | None:
        ui = self.win.user_settings.get("ui")
        raw = ui.get(SETTINGS_KEY) if isinstance(ui, dict) else None
        try:
            x, y, w, h = (int(v) for v in raw)
        except (TypeError, ValueError):
            return None
        rect = QRect(x, y, max(MIN_W, w), max(MIN_H, h))
        # only where a screen still shows it (a monitor may be gone)
        for screen in QGuiApplication.screens():
            if screen.availableGeometry().intersected(rect).width() >= 80:
                return rect
        return None

    def _remember(self) -> None:
        if not self.user_placed:
            return
        g = self.geometry()
        value = [g.x(), g.y(), g.width(), g.height()]
        ui = self.win.user_settings.setdefault("ui", {})
        if not isinstance(ui, dict):
            ui = self.win.user_settings["ui"] = {}
        if ui.get(SETTINGS_KEY) != value:
            ui[SETTINGS_KEY] = value
            core_user.save(self.win.user_settings)
