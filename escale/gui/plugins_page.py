"""The Plugins page — ESCALE's plugin store and manager.

Laid out like a store (Prism's Hub was the model): **cards** in the middle,
one per plugin, each a coloured banner with the plugin's icon, its name, two
lines of what it does and one control — a switch when it is installed, *Get*
when a source offers it, *Update* when a newer version is out. Cards are
grouped: *Updates*, *Installed*, *Available*.

Everything else lives in the **details panel** on the right, so the cards
stay calm: click a card for the whole description, version, author, where
it comes from, where it is on disk, and the actions (Download / Update,
switch on or off, Uninstall, Open folder). With nothing selected the panel
is the overview: the counts, and the **sources** — each with what it
offers, or in red why it could not be read.

Filters on top (All · Installed · Updates · Available) and the path bar's
search narrow the cards. **Sources** edits where plugins come from (online
catalogs and folders, :mod:`escale.core.plugin_store`); reading them and
downloading run in the background, so a slow network never freezes the
window.
"""

from __future__ import annotations

import logging
import threading

from qtpy.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from qtpy.QtGui import QColor, QDesktopServices, QLinearGradient, QPainter, QPainterPath
from qtpy.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea,
                            QSizePolicy, QVBoxLayout, QWidget)

from escale.core import plugin_store as store
from escale.core import plugins as core_plugins
from escale.core import user_settings as core_user
from escale.core.exceptions import PluginError
from escale.gui import icons, theme
from escale.gui.dialogs import Modal, line_edit
from escale.gui.widgets import (ChipRow, ClampLabel, ElidedLabel, FlowGridLayout,
                                IconButton, KVRow, ListKeys, PathBar, Switch, Tag, btn,
                                clear_layout, edge, label, page_scroll, right_panels,
                                swap_widget)

log = logging.getLogger(__name__)

FILTERS = ("all", "installed", "updates", "available")
STATE_TAGS = {
    "builtin": ("BUILT IN", theme.MUTE),
    "installed": ("INSTALLED", theme.OK),
    "update": ("UPDATE", theme.WARN),
    "available": ("AVAILABLE", theme.FAINT),
}
# the groups of the All view, in order: (key, title, the states it holds)
SECTIONS = (("updates", "Updates", ("update",)),
            ("installed", "Installed", ("installed", "builtin")),
            ("available", "Available", ("available",)))
CARD_MIN_W = 250
CARD_H = 204
BANNER_H = 82
NEUTRAL = "#5D6068"            # a plugin with no colour of its own


class Banner(QWidget):
    """The top of a plugin card: a wash of the plugin's colour, its icon
    tile on the left and the same glyph, large and faint, running off the
    right edge. Greyed when the plugin is switched off."""

    def __init__(self, icon_name: str, color: str, svg: str = "", dim: bool = False,
                 height: int = BANNER_H, radius: int = 11, tile: int = 44, parent=None):
        super().__init__(parent)
        self._icon = icon_name if icon_name in icons.names() else "plug"
        self._color = color or NEUTRAL
        self._svg, self._dim, self._radius, self._tile = svg, dim, radius, tile
        self.chip = ""                       # top right: UPDATE 0.4.2, OFF…
        self.chip_color = theme.WARN
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event) -> None:
        w, h = self.width(), self.height()
        if w <= 2 or h <= 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._radius
        path = QPainterPath()                # round on top, square where the text starts
        path.moveTo(0, h)
        path.lineTo(0, r)
        path.quadTo(0, 0, r, 0)
        path.lineTo(w - r, 0)
        path.quadTo(w, 0, w, r)
        path.lineTo(w, h)
        path.closeSubpath()
        p.setClipPath(path)
        strong, soft = (0.14, 0.05) if self._dim else (0.52, 0.16)
        wash = QLinearGradient(0, 0, w, h)
        wash.setColorAt(0, QColor(theme.mix(theme.PANEL2, self._color, strong)))
        wash.setColorAt(1, QColor(theme.mix(theme.PANEL2, self._color, soft)))
        p.fillRect(QRectF(0, 0, w, h), wash)
        big = int(h * 1.5)                   # the glyph again, as a watermark
        mark = icons.icon_pixmap(self._icon, "#FFFFFF", big, 1.2)
        p.setOpacity(0.05 if self._dim else 0.10)
        p.drawPixmap(QPointF(w - big * 0.82, (h - big) / 2 + h * 0.12), mark)
        p.setOpacity(1.0)
        t = self._tile
        tile = icons.plugin_tile(self._icon, self._color, t, self._svg, dim=self._dim)
        p.drawPixmap(QPointF(14, (h - t) / 2), tile)
        if self.chip:
            font = p.font()
            font.setPixelSize(theme.FS_XS)
            font.setBold(True)
            p.setFont(font)
            tw = p.fontMetrics().horizontalAdvance(self.chip) + 14
            box = QRectF(w - tw - 10, 10, tw, 18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(box, 9, 9)
            p.setPen(QColor(self.chip_color))
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), self.chip)
        p.end()


class PluginCard(QFrame):
    """One plugin in the store. A click anywhere but on its control selects
    it (``picked(id)``) — the details are in the panel on the right."""

    picked = Signal(str)

    def __init__(self, plugin_id: str, selected: bool, parent=None):
        super().__init__(parent)
        self.plugin_id = plugin_id
        self.control = None                  # the switch or the Get / Update button
        self.setObjectName("plugCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(CARD_H)
        border = theme.SELECT_LINE if selected else theme.LINE
        self.setStyleSheet(
            f"#plugCard {{ background: {theme.PANEL2 if selected else theme.PANEL};"
            f"border: 1px solid {border};"
            f"border-radius: {theme.RADIUS_LG}px; }}"
            + ("" if selected else f"#plugCard:hover {{ border-color: {theme.LINE2}; }}"))

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
                event.position().toPoint() if hasattr(event, "position") else event.pos()):
            pid = self.plugin_id             # the page rebuilds: tell it once we are out
            QTimer.singleShot(0, lambda: self.picked.emit(pid) if _alive(self) else None)


def _alive(widget) -> bool:
    try:
        widget.objectName()
        return True
    except RuntimeError:
        return False


class _Job:
    """A function run on a worker thread; the page polls :attr:`done`."""

    def __init__(self, fn):
        self.result, self.error, self.done = None, None, False

        def run():
            try:
                self.result = fn()
            except Exception as exc:          # reported on the page, never raised
                self.error = exc
            self.done = True

        threading.Thread(target=run, daemon=True).start()


class ConfirmDialog(Modal):
    enter_accepts = False        # removing something is never one stray Enter away

    def __init__(self, parent, title: str, text: str, action: str):
        super().__init__(parent, title, "PLUGINS")
        msg = label(text, "dim")
        msg.setWordWrap(True)
        self.body.addWidget(msg)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        go = btn(action, accent=True)
        go.clicked.connect(self.accept)
        self.foot.addWidget(go)


class SourcesDialog(Modal):
    """Edit the list of sources: online catalog addresses and folders."""

    def __init__(self, parent, locations: list[str]):
        super().__init__(parent, "Plugin sources", "PLUGINS", wide=True)
        self.locations: list[str] | None = None
        hint = label("Where the Plugins page finds plugins, read top to bottom: the "
                     "address of an online catalog (https://…/escale-plugins.yaml) or a "
                     "folder — a studio share holding plugin folders or a catalog. "
                     "A plugin is code: add only sources you trust.", "dim")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(6)
        self.body.addLayout(self._rows)
        self._edits = []
        for loc in locations:
            self._add_row(loc)
        add = QHBoxLayout()
        add.setSpacing(8)
        folder = btn("Add folder…", "folder", sm=True)
        folder.clicked.connect(self._add_folder)
        add.addWidget(folder)
        url = btn("Add address", "plus", sm=True)
        url.clicked.connect(lambda: self._add_row("https://"))
        add.addWidget(url)
        add.addStretch(1)
        reset = btn("Reset to default", ghost=True)
        reset.clicked.connect(self._reset)
        add.addWidget(reset)
        self.body.addLayout(add)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        save = btn("Save", accent=True)
        save.clicked.connect(self._save)
        self.foot.addWidget(save)

    def _add_row(self, text: str) -> None:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        edit = line_edit(mono=True, text=text)
        rl.addWidget(edit, 1)
        x = btn("", "x", ghost=True)
        x.setToolTip("Remove this source")
        x.clicked.connect(lambda _=False, r=row, e=edit: self._remove(r, e))
        rl.addWidget(x)
        self._edits.append(edit)
        self._rows.addWidget(row)

    def _remove(self, row, edit) -> None:
        self._edits.remove(edit)
        row.hide()
        row.deleteLater()

    def _add_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "A folder of plugins")
        if path:
            self._add_row(path)

    def _reset(self) -> None:
        for edit in list(self._edits):
            self._remove(edit.parentWidget(), edit)
        for loc in store.default_sources():
            self._add_row(loc)

    def _save(self) -> None:
        self.locations = [e.text().strip() for e in self._edits
                          if e.text().strip() and e.text().strip() != "https://"]
        self.accept()


class PluginsPage(ListKeys, QWidget):
    """The plugin store. ``render()`` is called by the window."""

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.filter = "all"
        self.query = ""
        self.sel: str | None = None                # the plugin shown in the details panel
        self.results: list | None = None          # SourceResult per source, None = not read
        self._reading: _Job | None = None
        self._jobs: dict[str, _Job] = {}           # plugin id -> running install
        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._poll)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        main = QWidget()
        lay = QVBoxLayout(main)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.search.setPlaceholderText("Search plugins")
        self.pathbar.searched.connect(self._search)
        self.refresh_btn = IconButton("refresh")
        self.refresh_btn.setToolTip("Read the sources again")
        self.refresh_btn.clicked.connect(lambda *_: self.reload())
        self.pathbar.add_right(self.refresh_btn)
        lay.addWidget(self.pathbar)
        self.keys_reset()                    # the cards, for the keyboard (ListKeys)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("ring", "off")      # the selected card shows the keyboard
        self.scroll = page_scroll()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # the page takes the keys
        lay.addWidget(self.scroll, 1)
        outer.addWidget(main, 1)

        wrap = QWidget()                            # the details panel, resizable like the others
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        self.insp = QWidget()
        wl.addWidget(right_panels().grip_for(self.insp))
        self.insp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.insp.setObjectName("insp")
        self.insp.setStyleSheet(f"#insp {{ background: {theme.PANEL}; }}")
        self._insp_lay = QVBoxLayout(self.insp)
        self._insp_lay.setContentsMargins(0, 0, 0, 0)
        self._insp_lay.setSpacing(0)
        wl.addWidget(self.insp)
        outer.addWidget(wrap)

    # -- data -------------------------------------------------------------------

    def locations(self) -> list[str]:
        return store.sources(self.win.user_settings)

    def reload(self) -> None:
        """Read every source again (in the background)."""
        if self._reading is not None and not self._reading.done:
            return
        locs = self.locations()
        self._reading = _Job(lambda: store.read_all(locs))
        self._timer.start()
        self.render()

    def on_refresh(self, current: bool) -> None:
        """The window's Refresh (F5): read the sources again — only when this
        page is the one in view (no network for a refresh made elsewhere)."""
        if current:
            self.reload()

    def _poll(self) -> None:
        changed = False
        if self._reading is not None and self._reading.done:
            self.results = self._reading.result or []
            if self._reading.error is not None:
                log.error("plugin sources: %s", self._reading.error)
            self._reading = None
            changed = True
        for pid, job in list(self._jobs.items()):
            if job.done:
                del self._jobs[pid]
                self._finished(pid, job)
                changed = True
        if self._reading is None and not self._jobs:
            self._timer.stop()
        if changed:
            self.render()

    def rows(self) -> list:
        installed = [p for p in core_plugins.discover()]
        return store.rows(installed, self.results or [])

    # -- actions ------------------------------------------------------------------

    def install(self, row) -> None:
        offer = row.offer
        if offer is None or row.id in self._jobs:
            return
        self._jobs[row.id] = _Job(lambda: store.install(offer))
        self._jobs[row.id].offer = offer
        self._timer.start()
        self.render()

    def _finished(self, pid: str, job) -> None:
        offer = job.offer
        if job.error is not None:
            text = str(job.error) if isinstance(job.error, PluginError) else \
                f"{type(job.error).__name__}: {job.error}"
            log.error("plugin %s: install failed: %s", pid, text)
            self.win.toast(f"{offer.name}: {text}", kind="error")
            return
        core_plugins.set_enabled(self.win.user_settings, pid, True)
        core_user.save(self.win.user_settings)
        core_plugins.forget_modules(pid)         # the new files, not the ones in memory
        self.win.mount_plugins()
        self.win.render()
        self.win.toast(f"{offer.name} {offer.version} installed")

    def uninstall(self, row) -> None:
        info = row.installed
        if info is None or not info.removable:
            return
        builtin_left = any(p.id == info.id for p in core_plugins.discover(
            [core_plugins.builtin_dir()]))
        text = (f"Remove {info.name} {info.version} from your plugins folder?"
                + (" The built-in version comes back." if builtin_left else
                   " You can download it again from its source."))
        if not ConfirmDialog(self.window(), f"Uninstall {info.name}", text, "Uninstall").exec():
            return
        try:
            store.uninstall(info)
        except (PluginError, OSError) as exc:
            self.win.toast(f"{info.name}: {exc}", kind="error")
            return
        self.win.mount_plugins()
        self.win.render()
        self.win.toast(f"{info.name} uninstalled")

    def toggle(self, plugin_id: str, on: bool) -> None:
        QTimer.singleShot(0, lambda: self.win.toggle_plugin(plugin_id, on))

    def edit_sources(self) -> None:
        dlg = SourcesDialog(self.window(), self.locations())
        if not dlg.exec() or dlg.locations is None:
            return
        self.win.user_settings[store.SETTING] = dlg.locations
        core_user.save(self.win.user_settings)
        self.reload()

    def _open_folder(self) -> None:
        folder = core_plugins.ensure_user_dir()
        if folder is None:
            self.win.toast(f"Cannot create {core_plugins.user_dir()}")
            return
        self.win.open_path(str(folder))

    def select(self, plugin_id: str | None) -> None:
        """Show a plugin in the details panel (the same one again, or None:
        back to the overview)."""
        self.sel = None if plugin_id == self.sel else plugin_id
        if self.results is None and self._reading is None:
            return                                   # not drawn yet: render() will
        self.render()

    def update_all(self) -> None:
        for row in self.rows():
            if row.state == "update":
                self.install(row)

    def _search(self, text: str) -> None:
        self.query = (text or "").strip().lower()
        self.render()

    def _set_filter(self, value: str) -> None:
        self.filter = value
        QTimer.singleShot(0, self.render)

    # -- drawing --------------------------------------------------------------------

    def render(self) -> None:
        self.pathbar.set_crumbs([{"label": "Plugins", "icon": "plug"}])
        if self.results is None and self._reading is None:
            self.reload()                           # first visit: read the sources
            return
        rows = self.rows()
        counts = self.counts(rows)
        self.keys_reset()
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(16)
        title = QVBoxLayout()
        title.setSpacing(4)
        t = label("Plugins")
        t.setStyleSheet(f"font-size: {theme.FS_XL}px; font-weight: 700;")
        title.addWidget(t)
        if self._reading is not None and self.results is None:
            said = "Reading the sources…"
        else:
            said = "Software bridges, tabs and pipeline tools. Switch them on and off at will."
        title.addWidget(ElidedLabel(said, "dim"))       # shortens: the page can be narrow
        head.addLayout(title, 1)
        chips = ChipRow([("all", "All", counts["all"]),
                         ("installed", "Installed", counts["installed"]),
                         ("updates", "Updates", counts["updates"]),
                         ("available", "Available", counts["available"])], self.filter)
        chips.changed.connect(self._set_filter)
        head.addWidget(chips, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(head)
        lay.addSpacing(22)
        news = self._app_news()
        if news is not None:
            lay.addWidget(news)
            lay.addSpacing(18)

        shown = [r for r in rows if self._keep(r)]
        if not shown:
            empty = label(self._empty_text(), "dim")
            empty.setWordWrap(True)
            empty.setContentsMargins(0, 20, 0, 0)
            lay.addWidget(empty)
        elif self.filter == "all" and not self.query:
            first = True
            for key, name, states in SECTIONS:
                members = [r for r in shown if r.state in states]
                if not members:
                    continue
                if not first:
                    lay.addSpacing(26)
                first = False
                lay.addLayout(self._section_head(key, name, len(members)))
                lay.addSpacing(12)
                lay.addWidget(self._grid(members, key))
        else:
            lay.addWidget(self._grid(shown))
        lay.addStretch(1)
        swap_widget(self.scroll, host, key="plugins")     # keeps its scroll when redrawn
        self.keys_show_selected(self.scroll)
        if self.sel is not None and self.sel not in {r.id for r in rows}:
            self.sel = None                         # uninstalled, or gone from the sources
        self._render_insp(rows, counts)

    def _app_news(self) -> QWidget | None:
        """A line at the top of the page when a newer ESCALE is published
        (a catalog names the version it came with), with the way to get it."""
        from escale import __version__
        found = store.find_updates([], self.results or [], __version__)
        if not found.app_version:
            return None
        box = QFrame()
        box.setObjectName("appNews")
        box.setStyleSheet(
            f"#appNews {{ background: {theme.PANEL}; border: 1px solid {theme.LINE2};"
            f"border-radius: {theme.RADIUS}px; }}")
        row = QHBoxLayout(box)
        row.setContentsMargins(14, 10, 10, 10)
        row.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.icon_pixmap("download", theme.MUTE, 16))
        row.addWidget(mark)
        row.addWidget(label(f"ESCALE {found.app_version} is available", "strong"))
        row.addWidget(label(f"you have {__version__}", "dim"))
        row.addStretch(1)
        get = btn("Release page", "open", sm=True)
        get.setToolTip(found.app_url)
        get.clicked.connect(lambda *_: QDesktopServices.openUrl(QUrl(found.app_url)))
        row.addWidget(get)
        return box

    def counts(self, rows=None) -> dict:
        rows = self.rows() if rows is None else rows
        return {"all": len(rows),
                "installed": sum(r.installed is not None for r in rows),
                "updates": sum(r.state == "update" for r in rows),
                "available": sum(r.state == "available" for r in rows)}

    def _section_head(self, key: str, name: str, count: int) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(label(name.upper(), "sec-title"))
        row.addWidget(label(str(count), "faint small"))
        row.addStretch(1)
        if key == "updates" and count > 1:
            every = btn("Update all", "download", sm=True)
            every.clicked.connect(lambda *_: self.update_all())
            row.addWidget(every)
        return row

    def _grid(self, rows, name: str = "all") -> QWidget:
        host = QWidget()
        grid = FlowGridLayout(min_width=CARD_MIN_W, gap=14)
        host.setLayout(grid)
        for r in rows:
            card = self._card(r)
            # the keyboard: the arrows move from card to card (and from one
            # section to the next), the details show in the panel
            self.key_row(card, lambda pid=r.id: self.show_details(pid), r.id == self.sel,
                         grid=name, cols=grid.columns)
            grid.addWidget(card)
        return host

    def show_details(self, plugin_id: str) -> None:
        """Select a plugin (never unselect: what the arrows do)."""
        self.sel = plugin_id
        self.render()

    def keyPressEvent(self, event) -> None:
        if self.keys_press(event):
            event.accept()
        else:
            super().keyPressEvent(event)

    def _keep(self, row) -> bool:
        state = row.state
        if self.filter == "installed" and row.installed is None:
            return False
        if self.filter == "updates" and state != "update":
            return False
        if self.filter == "available" and state != "available":
            return False
        if self.query:
            src = row.installed or row.offer
            hay = f"{row.name} {row.id} {getattr(src, 'description', '')} " \
                  f"{getattr(src, 'author', '')}".lower()
            return self.query in hay
        return True

    def _empty_text(self) -> str:
        if self.query:
            return f"No plugin matches “{self.query}”."
        return {"updates": "Everything is up to date.",
                "available": "Nothing new in your sources. Add one with Sources.",
                "installed": "No plugin installed."}.get(self.filter, "No plugin found.")

    # -- one plugin ---------------------------------------------------------------

    def _svg(self, row) -> str:
        info, offer = row.installed, row.offer
        try:
            if info is not None and info.icon_file is not None:
                return info.icon_file.read_text(encoding="utf-8", errors="replace")
            if offer is not None:
                return offer.icon_svg or (
                    offer.icon_file.read_text(encoding="utf-8", errors="replace")
                    if offer.icon_file else "")
        except OSError:
            pass
        return ""

    def _enabled(self, row) -> bool:
        info = row.installed
        return info is not None and core_plugins.is_enabled(info, self.win.user_settings)

    def _error(self, row) -> str:
        info = row.installed
        if info is None:
            return ""
        return info.error or self.win.plugin_errors.get(row.id, "")

    def _where(self, row) -> str:
        info, offer = row.installed, row.offer
        if info is not None and info.builtin:
            return "Built into ESCALE"
        if info is not None and not info.removable:
            return "$ESCALE_PLUGIN_PATH"
        if offer is not None:
            return store.source_label(offer.source)
        return "Installed by hand"

    def _control(self, row, small: bool = True) -> QWidget:
        """The one thing to do with a plugin from where it stands: wait,
        Get, Update, or switch it on and off."""
        info, offer, state = row.installed, row.offer, row.state
        if row.id in self._jobs:
            wait = btn("Downloading…", "download", sm=small)
            wait.setEnabled(False)
            return wait
        if state == "available":
            go = btn("Get" if small else "Download", "download", sm=small, primary=not small)
            go.setToolTip(f"Download {offer.name} {offer.version}")
            go.clicked.connect(lambda _=False, r=row: self.install(r))
            return go
        if state == "update":
            go = btn("Update" if small else f"Update to {offer.version}", "download",
                     sm=small, primary=not small)
            go.setToolTip(f"{info.version} → {offer.version}")
            go.clicked.connect(lambda _=False, r=row: self.install(r))
            return go
        if info is not None and info.ok:
            switch = Switch(self._enabled(row))
            switch.setToolTip("Loaded when on. Off keeps it installed, out of the way.")
            switch.changed.connect(lambda on, pid=row.id: self.toggle(pid, on))
            return switch
        return label("cannot load", "faint small")

    def _card(self, row) -> QWidget:
        info, offer = row.installed, row.offer
        src = info or offer
        state = row.state
        enabled = self._enabled(row)
        card = PluginCard(row.id, row.id == self.sel)
        card.picked.connect(self.select)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(1, 1, 1, 0)           # the banner runs to the card's border
        lay.setSpacing(0)
        banner = Banner(src.icon, src.color, self._svg(row),
                        dim=info is not None and not enabled)
        error = self._error(row)
        if error:
            banner.chip, banner.chip_color = "ERROR", theme.DANGER
        elif state == "update":
            banner.chip, banner.chip_color = f"UPDATE {offer.version}", theme.WARN
        elif info is not None and not enabled:
            banner.chip, banner.chip_color = "OFF", theme.MUTE
        lay.addWidget(banner)
        card.banner = banner

        body = QVBoxLayout()
        body.setContentsMargins(15, 12, 15, 13)
        body.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        name = ElidedLabel(src.name)
        name.setStyleSheet(f"font-size: {theme.FS_BASE}px; font-weight: 700;")
        top.addWidget(name, 1)
        version = info.version if info is not None else offer.version
        ver = label(f"v{version}", "faint small")
        ver.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px;')
        top.addWidget(ver)
        body.addLayout(top)
        body.addWidget(ClampLabel(src.description or "No description.", 2))
        body.addStretch(1)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        by = "Built in" if (info is not None and info.builtin) else (src.author or "")
        foot.addWidget(ElidedLabel(by, "faint small"), 1)
        card.control = self._control(row)
        foot.addWidget(card.control, 0, Qt.AlignmentFlag.AlignVCenter)
        body.addLayout(foot)
        lay.addLayout(body, 1)
        return card

    # -- the details panel ----------------------------------------------------------

    def _render_insp(self, rows, counts) -> None:
        clear_layout(self._insp_lay)
        row = next((r for r in rows if r.id == self.sel), None)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        host = QWidget()
        host.setObjectName("plugInspHost")
        host.setStyleSheet("#plugInspHost { background: transparent; }")
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        actions = QWidget()
        actions.setFixedHeight(theme.FOOTER_H)
        edge(actions, "top")
        al = QHBoxLayout(actions)
        al.setContentsMargins(theme.GUTTER - 2, 0, theme.GUTTER - 2, 0)
        al.setSpacing(theme.SPACE)
        if row is None:
            self._overview(lay, counts)
            edit = btn("Sources…", "layers")
            edit.clicked.connect(lambda *_: self.edit_sources())
            al.addWidget(edit)
            folder = btn("Open plugins folder", "folderOpen")
            folder.setToolTip("Where downloaded plugins live — a folder dropped there is a plugin")
            folder.clicked.connect(lambda *_: self._open_folder())
            al.addWidget(folder, 1)
        else:
            self._details(lay, row)
            info = row.installed
            if info is not None and info.removable and row.id not in self._jobs:
                rm = btn("Uninstall", "x")
                rm.clicked.connect(lambda _=False, r=row: self.uninstall(r))
                al.addWidget(rm)
            if info is not None:
                where = btn("Folder", "folderOpen")
                where.clicked.connect(lambda _=False, i=info: self.win.open_path(str(i.path)))
                al.addWidget(where)
            if row.state in ("available", "update") or row.id in self._jobs:
                al.addWidget(self._control(row, small=False), 1)
            else:
                al.addStretch(1)
        lay.addStretch(1)
        scroll.setWidget(host)
        self._insp_lay.addWidget(scroll, 1)
        self._insp_lay.addWidget(actions)

    def _overview(self, lay, counts) -> None:
        head = QVBoxLayout()
        head.setContentsMargins(18, 20, 18, 6)
        head.setSpacing(4)
        head.addWidget(label("PLUGINS", "insp-kind"))
        head.addWidget(label("Overview", "insp-title"))
        lay.addLayout(head)
        sec = QVBoxLayout()
        sec.setContentsMargins(18, 8, 18, 6)
        sec.setSpacing(0)
        sec.addWidget(KVRow("Installed", counts["installed"]))
        sec.addWidget(KVRow("Updates", counts["updates"] or "none"))
        sec.addWidget(KVRow("Available", counts["available"], last=True))
        lay.addLayout(sec)

        src = QVBoxLayout()
        src.setContentsMargins(18, 14, 18, 6)
        src.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("SOURCES", "insp-kind"))
        top.addStretch(1)
        if self._reading is not None:
            top.addWidget(label("reading…", "faint small"))
        src.addLayout(top)
        locs = self.locations()
        results = {r.location: r for r in (self.results or [])}
        if not locs:
            none = label("No source: nothing to download. Add one with Sources.", "dim small")
            none.setWordWrap(True)
            src.addWidget(none)
        for loc in locs:
            src.addWidget(self._source_line(loc, results.get(loc)))
        lay.addLayout(src)
        note = label("Select a plugin for its details. A plugin is code that runs inside "
                     "ESCALE: download only from sources you trust.", "dim small")
        note.setWordWrap(True)
        note.setContentsMargins(18, 12, 18, 18)
        lay.addWidget(note)

    def _source_line(self, loc: str, res) -> QWidget:
        """One source: a dot (green read, red not, grey not yet), its short
        name, and what it gave — in words, not hidden in a tooltip."""
        if res is None:
            color, said = theme.FAINT, "not read yet"
        elif res.error:
            color, said = theme.DANGER, str(res.error)
        else:
            n = len(res.offers)
            color, said = theme.OK, f"{n} plugin{'s' if n != 1 else ''}"
        box = QWidget()
        box.setToolTip(loc)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(9)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background: {color}; border-radius: 4px;")     # round: half of 8
        row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(ElidedLabel(store.source_label(loc)), 1)
        what = label(said, "small")
        what.setStyleSheet(f"color: {theme.DANGER if res is not None and res.error else theme.FAINT};")
        row.addWidget(what)
        return box

    def _details(self, lay, row) -> None:
        info, offer = row.installed, row.offer
        src = info or offer
        state = row.state
        enabled = self._enabled(row)
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(16, 16, 16, 0)
        banner = Banner(src.icon, src.color, self._svg(row),
                        dim=info is not None and not enabled, height=112, radius=10, tile=56)
        wl.addWidget(banner)
        lay.addWidget(wrap)

        head = QVBoxLayout()
        head.setContentsMargins(18, 14, 18, 4)
        head.setSpacing(5)
        kind = QHBoxLayout()
        kind.addWidget(label("PLUGIN", "insp-kind"))
        kind.addStretch(1)
        back = IconButton("x", 14)
        back.setToolTip("Back to the overview and the sources")
        back.clicked.connect(lambda *_: QTimer.singleShot(0, lambda: self.select(None)))
        kind.addWidget(back)
        head.addLayout(kind)
        title = label(src.name, "insp-title")
        title.setWordWrap(True)
        head.addWidget(title)
        tags = QHBoxLayout()
        tags.setSpacing(8)
        text, color = STATE_TAGS[state]
        if state == "update":
            text = f"UPDATE {offer.version}"
        tags.addWidget(Tag(text.lower(), color))
        if info is not None:
            tags.addWidget(Tag("on" if enabled else "off", theme.OK if enabled else theme.MUTE))
        tags.addStretch(1)
        head.addLayout(tags)
        lay.addLayout(head)

        body = QVBoxLayout()
        body.setContentsMargins(18, 10, 18, 4)
        body.setSpacing(10)
        if src.description:
            desc = label(src.description, "dim")
            desc.setWordWrap(True)
            body.addWidget(desc)
        error = self._error(row)
        if error:
            err = label(error, "small")
            err.setWordWrap(True)
            err.setStyleSheet(f"color: {theme.DANGER};")
            body.addWidget(err)
        lay.addLayout(body)

        sec = QVBoxLayout()
        sec.setContentsMargins(18, 8, 18, 20)
        sec.setSpacing(0)
        if info is not None and info.ok:
            sec.addWidget(KVRow("Enabled", self._control_row(row)))
        version = info.version if info is not None else offer.version
        sec.addWidget(KVRow("Version", version, mono=True))
        if state == "update":
            sec.addWidget(KVRow("Newer", offer.version, mono=True))
        if src.author:
            sec.addWidget(KVRow("Author", src.author))
        if info is not None:
            sec.addWidget(KVRow("Shows as", self._shows_as(info, enabled)))
        sec.addWidget(KVRow("Source", self._where(row), last=info is None))
        if info is not None:
            sec.addWidget(KVRow("Location", str(info.path), mono=True, last=True))
        lay.addLayout(sec)

    def _control_row(self, row) -> QWidget:
        box = QWidget()
        bl = QHBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(10)
        switch = Switch(self._enabled(row))
        switch.changed.connect(lambda on, pid=row.id: self.toggle(pid, on))
        bl.addWidget(switch)
        bl.addWidget(label("loaded" if self._enabled(row) else "installed, not loaded", "dim"))
        bl.addStretch(1)
        return box

    def _shows_as(self, info, enabled: bool) -> str:
        if not enabled:
            return "nothing while it is off"
        if info.id in self.win.pages:
            return "a tab on top" if info.extra.get("tab") else "a page in the left panel"
        return "no page — it adds to menus and file actions"
