"""The Plugins page — ESCALE's plugin manager, like Prism's.

Every plugin as a card: its icon (a tile in the plugin's colour), name,
version, author, what it does, and what you can do with it:

- **Download** a plugin a source offers (it lands in your plugins folder,
  switched on);
- **Update** an installed one when a source has a newer version;
- **On / Off** to load it or not (DERIVE and Variables ship built in);
- **Uninstall** what you downloaded.

Filters on top (All · Installed · Updates · Available) and the path bar's
search narrow the cards. **Sources** edits where plugins come from (online
catalogs and folders, :mod:`escale.core.plugin_store`); reading them and
downloading run in the background, so a slow network never freezes the
window.
"""

from __future__ import annotations

import logging
import threading

from qtpy.QtCore import Qt, QTimer
from qtpy.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea,
                            QVBoxLayout, QWidget)

from escale.core import plugin_store as store
from escale.core import plugins as core_plugins
from escale.core import user_settings as core_user
from escale.core.exceptions import PluginError
from escale.gui import icons, theme
from escale.gui.dialogs import Modal, PillRow, line_edit
from escale.gui.widgets import ChipRow, ElidedLabel, FlowGridLayout, PathBar, btn, label, \
    swap_widget

log = logging.getLogger(__name__)

FILTERS = ("all", "installed", "updates", "available")
STATE_TAGS = {
    "builtin": ("BUILT IN", theme.MUTE),
    "installed": ("INSTALLED", theme.OK),
    "update": ("UPDATE", theme.WARN),
    "available": ("AVAILABLE", theme.FAINT),
}


def _badge(text: str, color: str) -> QLabel:
    b = QLabel(text)
    b.setStyleSheet(f"color: {color}; border: 1px solid {color}; border-radius: 5px;"
                    f"padding: 1px 7px; font-weight: 800; font-size: 10px; letter-spacing: 0.5px;")
    return b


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


class PluginsPage(QWidget):
    """The plugin manager. ``render()`` is called by the window."""

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.filter = "all"
        self.query = ""
        self.results: list | None = None          # SourceResult per source, None = not read
        self._reading: _Job | None = None
        self._jobs: dict[str, _Job] = {}           # plugin id -> running install
        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._poll)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.search.setPlaceholderText("Search plugins")
        self.pathbar.searched.connect(self._search)
        self.refresh_btn = btn("Refresh", "refresh")
        self.refresh_btn.setToolTip("Read the sources again")
        self.refresh_btn.clicked.connect(self.reload)
        self.pathbar.add_right(self.refresh_btn)
        sources = btn("Sources", "layers")
        sources.setToolTip("Where plugins are downloaded from")
        sources.clicked.connect(self.edit_sources)
        self.pathbar.add_right(sources)
        folder = btn("Open folder", "open")
        folder.setToolTip("Your plugins folder")
        folder.clicked.connect(self._open_folder)
        self.pathbar.add_right(folder)
        lay.addWidget(self.pathbar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)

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
            self.win.toast(f"{offer.name}: {text}")
            return
        core_plugins.set_enabled(self.win.user_settings, pid, True)
        core_user.save(self.win.user_settings)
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
            self.win.toast(f"{info.name}: {exc}")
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

    def _search(self, text: str) -> None:
        self.query = (text or "").strip().lower()
        self.render()

    def _set_filter(self, value: str) -> None:
        self.filter = value
        QTimer.singleShot(0, self.render)

    # -- drawing --------------------------------------------------------------------

    def render(self) -> None:
        self.pathbar.set_crumbs([{"label": "ESCALE", "icon": "home"},
                                 {"label": "Plugins", "icon": "plug"}])
        if self.results is None and self._reading is None:
            self.reload()                           # first visit: read the sources
            return
        rows = self.rows()
        counts = {"all": len(rows),
                  "installed": sum(r.installed is not None for r in rows),
                  "updates": sum(r.state == "update" for r in rows),
                  "available": sum(r.state == "available" for r in rows)}
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(28, 22, 28, 28)
        lay.setSpacing(16)

        head = QHBoxLayout()
        title = QVBoxLayout()
        title.setSpacing(3)
        t = label("Plugins")
        t.setStyleSheet("font-size: 22px; font-weight: 800;")
        title.addWidget(t)
        sub = label(f"{counts['installed']} installed · {counts['available']} available"
                    + (f" · {counts['updates']} update{'s' if counts['updates'] != 1 else ''}"
                       if counts["updates"] else ""), "dim")
        title.addWidget(sub)
        head.addLayout(title)
        head.addStretch(1)
        chips = ChipRow([("all", "All", counts["all"]),
                         ("installed", "Installed", counts["installed"]),
                         ("updates", "Updates", counts["updates"]),
                         ("available", "Available", counts["available"])], self.filter)
        chips.changed.connect(self._set_filter)
        head.addWidget(chips, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(head)
        lay.addWidget(self._sources_strip())

        shown = [r for r in rows if self._keep(r)]
        if not shown:
            empty = label(self._empty_text(), "dim")
            empty.setWordWrap(True)
            empty.setContentsMargins(0, 30, 0, 0)
            lay.addWidget(empty)
        else:
            grid_host = QWidget()
            grid = FlowGridLayout(min_width=330, gap=14)
            grid_host.setLayout(grid)
            for r in shown:
                grid.addWidget(self._card(r))
            lay.addWidget(grid_host)
        lay.addStretch(1)
        swap_widget(self.scroll, host)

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

    def _sources_strip(self) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(label("SOURCES", "sec-title"))
        if self._reading is not None:
            row.addWidget(label("reading…", "faint small"))
        locs = self.locations()
        results = {r.location: r for r in (self.results or [])}
        if not locs:
            row.addWidget(label("none — add one with Sources", "faint small"))
        for loc in locs:
            res = results.get(loc)
            if res is None:
                color, tip = theme.FAINT, "not read yet"
            elif res.error:
                color, tip = theme.RED_HOVER, f"{loc}\n{res.error}"
            else:
                n = len(res.offers)
                color, tip = theme.OK, f"{loc}\n{n} plugin{'s' if n != 1 else ''}"
            chip = QLabel()
            chip.setToolTip(tip)
            chip.setStyleSheet(f"color: {theme.MUTE}; background: {theme.PANEL2};"
                               f"border-radius: 7px; padding: 3px 9px; font-size: 11.5px;")
            chip.setText(f'<span style="color:{color};">●</span>&nbsp; '
                         f'{store.source_label(loc)}')
            row.addWidget(chip)
        row.addStretch(1)
        return box

    def _card(self, row) -> QWidget:
        info, offer = row.installed, row.offer
        src = info or offer
        state = row.state
        card = QFrame()
        card.setObjectName("plugCard")
        card.setStyleSheet(f"#plugCard {{ background: {theme.PANEL}; border: 1px solid "
                           f"{theme.LINE}; border-radius: 14px; }}"
                           f"#plugCard:hover {{ border-color: {theme.LINE2}; }}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(14)
        svg = ""
        if info is not None and info.icon_file is not None:
            svg = info.icon_file.read_text(encoding="utf-8", errors="replace")
        elif offer is not None:
            svg = offer.icon_svg or (offer.icon_file.read_text(encoding="utf-8", errors="replace")
                                     if offer.icon_file else "")
        enabled = info is not None and core_plugins.is_enabled(info, self.win.user_settings)
        tile = QLabel()
        tile.setFixedSize(52, 52)
        tile.setPixmap(icons.plugin_tile(src.icon, src.color, 52, svg,
                                         dim=info is not None and not enabled))
        top.addWidget(tile, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name = label(src.name)
        name.setStyleSheet("font-size: 15px; font-weight: 800;")
        name_row.addWidget(name)
        text, color = STATE_TAGS[state]
        if state == "update":
            text = f"UPDATE {offer.version}"
        name_row.addWidget(_badge(text, color))
        name_row.addStretch(1)
        names.addLayout(name_row)
        version = info.version if info is not None else offer.version
        meta = f"v{version}" + (f" · {src.author}" if src.author else "")
        names.addWidget(ElidedLabel(meta, "faint small"))
        top.addLayout(names, 1)
        if info is not None and info.ok:
            toggle = PillRow([("on", "On", None), ("off", "Off", None)],
                             "on" if enabled else "off")
            toggle.setToolTip("Load it (On) or not (Off)")
            toggle.changed.connect(lambda v, pid=row.id: self.toggle(pid, v == "on"))
            top.addWidget(toggle, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)

        if src.description:
            desc = label(src.description, "dim")
            desc.setWordWrap(True)
            lay.addWidget(desc)
        error = (info.error if info is not None else "") or \
            (self.win.plugin_errors.get(row.id, "") if info is not None else "")
        if error:
            err = label(error, "small")
            err.setWordWrap(True)
            err.setStyleSheet(f"color: {theme.RED_HOVER};")
            lay.addWidget(err)
        lay.addStretch(1)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        if info is not None and info.builtin:
            where = "built into ESCALE"
        elif info is not None and not info.removable:
            where = "from $ESCALE_PLUGIN_PATH"
        elif offer is not None:
            where = f"from {store.source_label(offer.source)}"
        else:
            where = "installed by hand"
        foot.addWidget(label(where, "faint small"))
        foot.addStretch(1)
        busy = row.id in self._jobs
        if info is not None and info.removable and not busy:
            rm = btn("Uninstall", "x", sm=True)
            rm.clicked.connect(lambda _=False, r=row: self.uninstall(r))
            foot.addWidget(rm)
        if busy:
            wait = btn("Downloading…", "download", sm=True)
            wait.setEnabled(False)
            foot.addWidget(wait)
        elif state in ("available", "update"):
            go = btn("Download" if state == "available" else f"Update to {offer.version}",
                     "download", accent=True)
            go.clicked.connect(lambda _=False, r=row: self.install(r))
            foot.addWidget(go)
        lay.addLayout(foot)
        card.setMinimumHeight(168)
        return card
