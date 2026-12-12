"""Main window — sidebar | topbar | body (page + inspector), state, actions.

Pages live in ``self.pages`` (id -> widget) on a stacked widget. The core
pages are fixed; plugin pages (see :mod:`escale.core.plugins`) are mounted
between Export and Protocol and re-mounted whenever Settings are saved or a
switch is flipped in the plugin popover. A plugin may also have no page and
only hook into the shell (``register_opener``, ``register_file_action``,
``register_launcher`` — a software to start from ESCALE's launch menu, see
:mod:`escale.gui.tray`).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from qtpy.QtCore import Qt, QTimer, QUrl, Signal
from qtpy.QtGui import QDesktopServices, QKeySequence, QShortcut
from qtpy.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from escale.core import layout as core_layout
from escale.core import media as core_media
from escale.core import plugin_store as core_store
from escale.core import plugins as core_plugins
from escale.core import status as core_status
from escale.core import templates as core_templates
from escale.core import user_settings as core_user
from escale.core import textures as core_textures
from escale.core import versioning
from escale.core.publish import add_product_type as core_add_product_type
from escale.core.publish import create_product as core_create_product
from escale.core.publish import next_version as core_next_publish
from escale.core.publish import product_ext as core_product_ext
from escale.core.publish import product_names as core_product_names
from escale.core.publish import products_for as core_products_for
from escale.core.publish import publish as core_do_publish
from escale.core.publish import published_names as core_published_names
from escale.core.publish import set_published as core_set_published
from escale.core.publish import suggest_products as core_suggest_products
from escale.core.entity import DEFAULT_TASK, Asset, Shot
from escale.core.exceptions import EscaleError, PluginError
from escale.gui.browser import BrowserPage, cap
from escale.gui.dialogs import (
    CreateAssetDialog,
    CreateShotDialog,
    NewDepartmentDialog,
    NewIdentifierDialog,
    NewProductDialog,
    NewTaskDialog,
    PublishFilesDialog,
    PublishMediaDialog,
    SimplePrompt,
)
from escale.gui.export_page import ExportPage
from escale.gui.inspector import Inspector
from escale.gui.media_page import MediaPage
from escale.gui.plugin_menu import PluginPopover
from escale.gui.plugins_page import PluginsPage
from escale.gui.settings_page import SettingsPage
from escale.gui.sidebar import Sidebar
from escale.gui.viewmodel import ProjectVM, product_format
from escale.gui import keys, motion, theme
from escale.gui.widgets import (FoldButton, IconButton, PanelGrip, Toast, TopTabs, btn,
                                fit_to_screen, hline, label, new_right_panels, restore_geometry,
                                right_panels, saved_geometry, vstr)

log = logging.getLogger(__name__)

_TITLES = {
    "production": "Production", "export": "Export", "media": "Media",
    "plugins": "Plugins", "settings": "Settings",
}

# what a message that says nothing of its kind most likely is: a failure must
# never look like a success, even coming from a plugin written before toasts
# had kinds (see MainWindow.toast)
_FAILED = re.compile(
    r"\b(fail(ed|s|ure)?|cannot|can't|could not|couldn't|unable|not found|not reachable|"
    r"error|refused|denied|invalid|crash(ed)?)\b", re.IGNORECASE)
_REMARK = re.compile(r"^(pick |choose |drop |nothing |import lands)", re.IGNORECASE)
_PAGE_ICONS = {"settings": "gear", "plugins": "plug"}

_updates_told = False       # the update message is shown once per launch

# pages that keep showing when the selected entity changes
_ENTITY_PAGES = ("production", "export", "media")
# the core pages shown as tabs of the top bar; a plugin whose manifest says
# ``tab: true`` adds its page after them (the Library does)
CORE_TABS = [("production", "home", "Production"), ("export", "box", "Export"),
             ("media", "film", "Media")]


class MainWindow(QMainWindow):
    home_requested = Signal()   # back to the landing page
    launchers_changed = Signal()        # the softwares of the launch menu changed
    said = Signal(str, str)             # a message was shown: (text, ok | info | error)

    def __init__(self, project, user_settings: dict, parent=None):
        super().__init__(parent)
        self.pvm = ProjectVM(project)
        self.user_settings = user_settings
        from escale.gui import viewmodel as _viewmodel

        _viewmodel.CURRENT_USER = str(user_settings.get("login", "") or "")
        self.page = "production"
        self.entity = self.pvm.assets[0] if self.pvm.assets else (
            self.pvm.shots[0] if self.pvm.shots else None)
        self.nav: dict = {}
        self.sel: dict | None = None
        self.view = str(user_settings.get("preferences", {})
                        .get("default_view", "list"))
        self.setWindowTitle("ESCALE")
        self.setMinimumSize(*theme.WINDOW_MIN)
        ui = user_settings.get("ui") if isinstance(user_settings.get("ui"), dict) else {}
        if not restore_geometry(self, ui.get("main_window")):
            fit_to_screen(self, *theme.WINDOW_SIZE)

        root = QWidget()
        root_lay = QHBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)
        self.setCentralWidget(root)

        keys.install()                      # the focus ring of the whole app
        self._view_key = None               # (page, entity, level): a change of it fades
        self.sidebar = Sidebar(self.pvm, user_settings.get("login", ""),
                               plugins_open=bool(ui.get("plugins_open", True)))
        self.sidebar.layout_changed.connect(self._remember_ui)
        self.sidebar.page_selected.connect(self.set_page)
        self.sidebar.entity_selected.connect(self.select_entity)
        self.sidebar.folder_menu.connect(self._asset_folder_menu)
        self.sidebar.new_project.connect(self.home_requested.emit)
        self.sidebar.settings_clicked.connect(lambda: self.set_page("settings"))
        self.sidebar.plugins_clicked.connect(self.show_plugin_menu)
        root_lay.addWidget(self.sidebar)
        try:
            side_w = int(ui.get("sidebar_w") or theme.SIDEBAR_W)
        except (TypeError, ValueError):
            side_w = theme.SIDEBAR_W
        side_w = max(theme.SIDEBAR_MIN, min(theme.SIDEBAR_MAX, side_w))
        self.sidebar.setFixedWidth(side_w)
        grip = PanelGrip(side_w, theme.SIDEBAR_MIN, theme.SIDEBAR_MAX, theme.SIDEBAR_W,
                         theme.SIDE)
        grip.resized.connect(self.sidebar.setFixedWidth)
        grip.released.connect(self._remember_sidebar)
        root_lay.addWidget(grip)

        frame = QVBoxLayout()
        frame.setContentsMargins(0, 0, 0, 0)     # bars and panels reach the edges
        frame.setSpacing(0)
        topbar = QWidget()
        topbar.setFixedHeight(52)
        tb = QHBoxLayout(topbar)
        tb.setContentsMargins(theme.GUTTER, 0, theme.GUTTER, 0)
        tb.setSpacing(8)
        # the main pages are tabs, as in Prism's Project Browser. A page that
        # is not one of them (Settings, Plugins, a plugin's page of the left
        # panel) shows as one more, passing, tab while it is open — one tab is
        # always lit (TopTabs.set_extra)
        self._tabs = TopTabs(CORE_TABS, "production")
        self._tab_ids = {t[0] for t in CORE_TABS}
        self._tabs.changed.connect(self.set_page)
        tb.addWidget(self._tabs)
        tb.addStretch(1)
        # one Refresh for every tab and every plugin page (also F5) — by its
        # name, in a frame: as a faint icon among two others it was not found.
        # Short of room, the bar takes the name back (FoldButton)
        self.refresh_btn = FoldButton("Refresh", "refresh")
        self.refresh_btn.setToolTip(
            "Refresh (F5) — read the project from disk again. Use it when a file or "
            "folder added outside ESCALE, or on a slow share, is not showing yet.")
        self.refresh_btn.clicked.connect(lambda *_: self.refresh())
        tb.addWidget(self.refresh_btn)
        # the naming convention, one click away for everyone (it is a page
        # of Settings, where few artists would look for it)
        self.naming_btn = IconButton("book")
        self.naming_btn.setToolTip(
            "Naming convention — how everything is named, tracked and filed in this "
            "project")
        self.naming_btn.clicked.connect(lambda *_: self.show_naming())
        tb.addWidget(self.naming_btn)
        self.help_btn = IconButton("keyboard")
        self.help_btn.setToolTip("Keyboard shortcuts (F1)")
        self.help_btn.clicked.connect(lambda *_: self.show_shortcuts())
        tb.addWidget(self.help_btn)
        tb.addSpacing(4)
        new_shot = btn("New shot", "plus")
        new_shot.clicked.connect(self.new_shot)
        tb.addWidget(new_shot)
        new_asset = btn("New asset", "plus")
        new_asset.clicked.connect(self.new_asset)
        tb.addWidget(new_asset)
        self._new_buttons = (new_shot, new_asset, self.refresh_btn)   # hidden on Settings
        self._frame_top = topbar
        frame.addWidget(topbar)
        frame.addWidget(hline())

        # one width for every right-hand panel, remembered between sessions
        panels = new_right_panels()
        try:
            panels.width = max(theme.INSPECTOR_MIN, min(
                theme.INSPECTOR_MAX, int(ui.get("inspector_w") or theme.INSPECTOR_W)))
        except (TypeError, ValueError):
            panels.width = theme.INSPECTOR_W
        panels.saved.connect(lambda w: self._remember_ui("inspector_w", w))

        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self.plugins: list = []                 # PluginInfo, enabled + mounted
        self.plugin_modules: dict = {}           # id -> the loaded plugin module
        self.plugin_errors: dict[str, str] = {}  # id -> why it failed to load
        self.openers: dict[str, tuple] = {}     # ".hip" -> (callable, label)
        self.file_actions: list[tuple] = []     # (group, label, handler(dept, task))
        self.file_menus: list[tuple] = []       # (group, label, provider(dept, task) -> entries)
        self.launchers: list[tuple] = []        # (label, handler(), detail() or None)
        self.app_finders: dict = {}             # "houdini" -> finder() -> [(label, path)]
        # set by the application: answers True when closing the window only
        # puts it away (ESCALE stays in the system tray) - see gui/tray.py
        self.keep_on_close = None
        self._plugin_popover = None
        # production = browser + inspector side by side
        prod = QWidget()
        pl = QHBoxLayout(prod)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        self.browser = BrowserPage(self)
        self.browser.selection_changed.connect(self._set_sel)
        self.browser.nav_changed.connect(self._set_nav)
        self.browser.save_requested.connect(self.save_version)
        self.browser.open_requested.connect(self.open_path)
        self.browser.view_changed.connect(self._set_view)
        self.browser.task_add_requested.connect(self.add_task)
        self.browser.dept_add_requested.connect(self.add_department)
        self.browser.status_change_requested.connect(self.set_status)
        self.browser.file_action_requested.connect(self.run_file_action)
        self._bind_keys()
        pl.addWidget(self.browser, 1)
        self.inspector = Inspector(self)
        self.inspector.file_picked.connect(self._pick_file)
        self.inspector.open_requested.connect(self.open_path)
        self.inspector.publish_requested.connect(self.publish)
        self.inspector.save_requested.connect(self.save_version)
        pl.addWidget(right_panels().grip_for(self.inspector))   # drag to resize
        pl.addWidget(self.inspector)
        self._add_page("production", prod)

        self.export_page = ExportPage(self)
        self.export_page.open_requested.connect(self.open_path)
        self.export_page.product_create_requested.connect(self.create_product)
        self.export_page.product_custom_requested.connect(self.create_custom_product)
        self.export_page.publish_requested.connect(self.publish)
        self.export_page.published_requested.connect(self.set_published)
        self.export_page.files_dropped.connect(self.publish_files)
        self._add_page("export", self.export_page)

        self.media_page = MediaPage(self)
        self.media_page.open_requested.connect(self.open_path)
        self.media_page.play_requested.connect(self.play_media)
        self.media_page.identifier_create_requested.connect(self.create_identifier)
        self.media_page.identifier_custom_requested.connect(self.create_custom_identifier)
        self.media_page.publish_requested.connect(self.publish_media)
        self.media_page.files_dropped.connect(self.publish_media_files)
        self._add_page("media", self.media_page)

        self.plugins_page = PluginsPage(self)
        self._add_page("plugins", self.plugins_page)

        self.settings_page = SettingsPage(self)
        self.settings_page.toast.connect(self.toast)
        self.settings_page.closed.connect(lambda: self.set_page("production"))
        self.settings_page.saved.connect(self._settings_saved)
        self._add_page("settings", self.settings_page)

        self.mount_plugins()

        frame.addWidget(self.stack, 1)
        frame_host = QWidget()
        frame_host.setLayout(frame)
        root_lay.addWidget(frame_host, 1)

        self._toast = Toast(self)
        self.render()

    # -- what is new ---------------------------------------------------------

    def check_updates(self, force: bool = False) -> None:
        """A little message at start when a newer ESCALE is published, or a
        newer version of a plugin that is switched on. The sources are read
        on a worker thread — the window never waits for the network — and
        nothing is said when offline or up to date. Once per launch (*force*
        asks again); Settings → Preferences switches it off."""
        global _updates_told
        prefs = self.user_settings.get("preferences", {})
        if not isinstance(prefs, dict):
            prefs = {}
        if (_updates_told and not force) or not prefs.get("update_notice", True):
            return
        _updates_told = True
        from escale.gui.plugins_page import _Job
        locations = core_store.sources(self.user_settings)
        self._update_job = _Job(lambda: core_store.read_all(locations))
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(400)
        self._update_timer.timeout.connect(self._updates_read)
        self._update_timer.start()

    def _updates_read(self) -> None:
        job = getattr(self, "_update_job", None)
        if job is None or not job.done:
            return
        self._update_timer.stop()
        self._update_job = None
        self.show_updates(job.result or [])

    def show_updates(self, results) -> None:
        """Say what *results* (the sources, read) publish that is newer."""
        from escale import __version__
        page = self.plugins_page
        if page.results is None and getattr(page, "_reading", None) is None:
            page.results = list(results)          # the Plugins page need not read them again
        found = core_store.find_updates(core_plugins.discover(), results, __version__,
                                        using={p.id for p in self.plugins})
        self.updates = found
        if not found:
            log.debug("updates: nothing newer")
            return
        log.info("updates: %s", found.message())
        self.toast(found.message(), kind="info", action=("Show", self.open_updates))

    def open_updates(self) -> None:
        """The message's button: the Plugins page on its updates (a newer
        ESCALE is announced at its top), or the release page when the only
        news is ESCALE itself."""
        found = getattr(self, "updates", None)
        if found is not None and found.app_version and not found.plugins:
            QDesktopServices.openUrl(QUrl(found.app_url or core_store.RELEASES_URL))
            return
        self.plugins_page.filter = "updates" if found is not None and found.plugins else "all"
        self.set_page("plugins")

    # -- keyboard ----------------------------------------------------------

    def _bind_keys(self) -> None:
        """The shortcuts of the main window. The list shown by F1 is
        `keys.SHORTCUTS`: keep the two in step. (The arrows, Enter and
        Backspace of a list belong to the page that has the keyboard.)"""
        def bind(sequence: str, handler) -> None:
            QShortcut(QKeySequence(sequence), self).activated.connect(handler)

        bind("F5", self.refresh)
        bind("F1", self.show_shortcuts)
        bind("Ctrl+K", self.focus_search)
        bind("/", self.focus_search)            # not while typing: a field keeps its keys
        bind("Ctrl+S", self._key_save)
        bind("Ctrl+,", lambda: self.set_page("settings"))
        bind("Alt+Down", lambda: self.step_entity(1))
        bind("Alt+Up", lambda: self.step_entity(-1))
        bind("Esc", self._key_escape)
        for n in range(1, 10):
            bind(f"Ctrl+{n}", lambda n=n: self._key_tab(n))

    def show_shortcuts(self) -> None:
        keys.shortcuts_dialog(self).exec()

    def search_box(self):
        """The search field of the page that is open, or None."""
        page = self.browser if self.page == "production" else self.pages.get(self.page)
        bar = getattr(page, "pathbar", None)
        return getattr(bar, "search", None) or getattr(page, "search", None)

    def focus_search(self) -> None:
        box = self.search_box()
        if box is not None and box.isVisibleTo(self):
            box.setFocus(Qt.FocusReason.ShortcutFocusReason)
            box.selectAll()

    def _key_save(self) -> None:
        if self.page == "production":
            self.save_version()

    def _key_tab(self, n: int) -> None:
        tabs = self._tabs.options()
        if 1 <= n <= len(tabs):
            self.set_page(tabs[n - 1])

    def _key_escape(self) -> None:
        """Esc: out of the search field, out of Settings / Plugins, or up one
        folder level on the Production page."""
        box = self.search_box()
        if box is not None and box.hasFocus():
            box.clear()
            page = self.browser if self.page == "production" else self.pages.get(self.page)
            (page or self).setFocus(Qt.FocusReason.ShortcutFocusReason)
        elif self.page in ("settings", "plugins"):
            self.set_page("production")
        elif self.page == "production":
            self.browser.go_up()

    def step_entity(self, step: int) -> None:
        """Alt+Down / Alt+Up: the next / previous asset or shot, in the
        order of the left panel."""
        order = self.pvm.assets + self.pvm.shots
        if not order:
            return
        ids = [e.id for e in order]
        at = ids.index(self.entity.id) if self.entity is not None and self.entity.id in ids else -1
        self.select_entity(order[max(0, min(len(order) - 1, at + step))] if at >= 0 else order[0])

    def _remember_sidebar(self, width: int) -> None:
        """The folder panel was resized: keep its width for the next start."""
        self._remember_ui("sidebar_w", width)

    def _remember_ui(self, key: str, value) -> None:
        """Keep a layout choice (a panel width…) in the user settings."""
        ui = self.user_settings.get("ui")
        if not isinstance(ui, dict):
            ui = self.user_settings["ui"] = {}
        if ui.get(key) != value:
            ui[key] = value
            try:
                core_user.save(self.user_settings)
            except OSError:
                log.debug("%s not saved", key, exc_info=True)

    def closeEvent(self, event) -> None:
        """Remember where the window is, for the next start."""
        try:
            ui = self.user_settings.get("ui")
            if not isinstance(ui, dict):
                ui = self.user_settings["ui"] = {}
            where = saved_geometry(self)
            if ui.get("main_window") != where:
                ui["main_window"] = where
                core_user.save(self.user_settings)
        except Exception:
            log.debug("window geometry not saved", exc_info=True)
        keep = self.keep_on_close
        if callable(keep) and keep():
            # "Keep ESCALE running": the window is put away, not closed
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)

    # -- pages / plugins ---------------------------------------------------

    def _add_page(self, page_id: str, widget: QWidget) -> None:
        self.pages[page_id] = widget
        self.stack.addWidget(widget)

    def mount_plugins(self) -> None:
        """(Re)build the plugin pages and hooks from the user's switches.

        Disabled or broken plugins get nothing; a plugin whose code fails is
        recorded in ``plugin_errors`` (shown in Settings and the popover) and
        skipped, so one bad plugin never blocks the window. A plugin without
        ``create_page`` gets no sidebar entry — only its ``activate`` hooks.
        A plugin that was on and no longer is gets its optional
        ``deactivate(window)`` called, to undo what it did outside ESCALE.
        """
        for info in self.plugins:
            widget = self.pages.pop(info.id, None)
            if widget is not None:
                self.stack.removeWidget(widget)
                widget.deleteLater()
        previous = dict(getattr(self, "plugin_modules", {}))
        self.plugins = []
        self.plugin_modules = {}
        self.plugin_errors = {}
        self.openers = {}
        self.file_actions = []
        self.file_menus = []
        self.launchers = []
        self.app_finders = {}
        mounted = []
        tabs = []                # plugin pages shown as top tabs (manifest: ``tab: true``)
        for info in core_plugins.enabled(settings=self.user_settings):
            try:
                module = core_plugins.load_module(info)
                page = None
                if callable(getattr(module, "create_page", None)):
                    page = module.create_page(self)
                    if not callable(getattr(page, "render", None)):
                        raise PluginError(f"{info.name}: page has no render() method")
                if callable(getattr(module, "activate", None)):
                    module.activate(self)
            except PluginError as exc:
                log.error("plugin %s not mounted: %s", info.id, exc)
                self.plugin_errors[info.id] = str(exc)
                continue
            except Exception as exc:  # a plugin's bug must never take the app down
                log.exception("plugin %s crashed while mounting", info.id)
                self.plugin_errors[info.id] = (
                    f"{info.name}: {type(exc).__name__}: {exc}")
                continue
            if page is not None:
                self._add_page(info.id, page)
                (tabs if info.extra.get("tab") else mounted).append(
                    (info.id, info.icon, info.name))
            self.plugins.append(info)
            self.plugin_modules[info.id] = module
        for plugin_id, module in previous.items():
            # switched off just now: let it undo what activate() did outside ESCALE
            if plugin_id not in self.plugin_modules and callable(
                    getattr(module, "deactivate", None)):
                try:
                    module.deactivate(self)
                except Exception:
                    log.exception("plugin %s crashed while switching off", plugin_id)
        log.info("plugins on: %s (pages: %s)",
                 ", ".join(p.id for p in self.plugins) or "none",
                 ", ".join(m[0] for m in mounted) or "none")
        self.sidebar.set_plugin_pages(mounted)
        self._tabs.set_options(CORE_TABS + tabs)
        self._tab_ids = {t[0] for t in CORE_TABS + tabs}
        if self.page not in self.pages:
            self.page = "production"
        self.launchers_changed.emit()

    def register_launcher(self, label: str, handler, detail=None) -> None:
        """Add a software to ESCALE's launch menu (the menu of its icon
        in the system tray): ``handler()`` starts it with the setup of the
        project that is open — no scene. *detail*, optional, is a callable
        giving the few words written beside the name (``21.0.512 · Core``)."""
        self.launchers = [entry for entry in self.launchers if entry[0] != label]
        self.launchers.append((label, handler, detail))
        log.debug("launcher %s", label)

    def register_app_finder(self, key: str, finder) -> None:
        """Let a plugin say where its software is installed on this computer
        (Settings → User → Applications shows it): ``finder()`` returns
        ``[(label, path)]``, the one used when the field is left blank first.
        *key* is the application's name in the settings (``houdini``)."""
        self.app_finders[str(key)] = finder
        log.debug("application finder for %s", key)

    def found_applications(self, key: str) -> list:
        """``[(label, path)]`` — the installs of *key* a plugin found on this
        computer; empty when no plugin looks for it, or when it fails."""
        finder = self.app_finders.get(key)
        if not callable(finder):
            return []
        try:
            return [(str(label), str(path)) for label, path in (finder() or [])]
        except Exception:  # a plugin's bug must never take the app down
            log.debug("application finder %s failed", key, exc_info=True)
            return []

    def launcher_entries(self) -> list:
        """``[(label, detail, handler)]`` for the launch menu, in the order
        the plugins gave them. A *detail* that fails is left empty."""
        out = []
        for label, handler, detail in self.launchers:
            words = ""
            if callable(detail):
                try:
                    words = str(detail() or "")
                except Exception:  # a plugin's bug must never take the app down
                    log.debug("launcher %s: no detail", label, exc_info=True)
            out.append((label, words, handler))
        return out

    def run_launcher(self, handler) -> None:
        try:
            handler()
        except Exception:  # a plugin's bug must never take the app down
            log.exception("launcher failed")
            self.toast_error("This software could not be started — see the terminal log (-v)")

    def register_opener(self, extensions, handler, label: str = "") -> None:
        """Let a plugin open some file types itself (``handler(path) -> bool``;
        False = fall back to the system). Extensions are matched lowercase."""
        for ext in extensions:
            self.openers[str(ext).lower()] = (handler, label)
        log.debug("opener %s for %s", label or handler, ", ".join(extensions))

    def register_file_action(self, label: str, handler, group: str = "") -> None:
        """Add an entry to the right-click menu of the files level (the task
        folder in Production): ``handler(dept, task)``. Entries sharing a
        *group* sit in a submenu named after it (e.g. Houdini ▸ Create…)."""
        self.file_actions.append((group, label, handler))
        log.debug("file action %s%s", f"{group} > " if group else "", label)

    def register_file_menu(self, label: str, provider, group: str = "") -> None:
        """Add a submenu to the files-level right-click menu whose entries are
        computed when the menu opens: ``provider(dept, task)`` returns a list
        of ``(label, handler)`` — ``handler(dept, task)``, or ``None`` for a
        greyed-out line — ``(label, [entries])`` for a nested submenu, and
        ``None`` for a separator (e.g. Houdini ▸ Preset scenes ▸ OSM ▸ …)."""
        self.file_menus.append((group, label, provider))
        log.debug("file menu %s%s", f"{group} > " if group else "", label)

    def file_menu_entries(self, provider, dept: str, task: str) -> list:
        """A plugin's dynamic entries for ``dept/task``; a failing provider
        yields an empty menu, never an exception in the menu handler."""
        try:
            return list(provider(dept, task) or [])
        except Exception:  # a plugin's bug must never take the app down
            log.exception("file menu failed on %s/%s", dept, task)
            return []

    def run_file_action(self, handler, dept: str, task: str) -> None:
        try:
            handler(dept, task)
        except Exception:  # a plugin's bug must never take the app down
            log.exception("file action failed on %s/%s", dept, task)
            self.toast_error("This action failed — see the terminal log (-v)")

    def plugin_status(self, plugin_id: str) -> str:
        """One line from a mounted plugin's optional ``status(window)``."""
        module = self.plugin_modules.get(plugin_id)
        fn = getattr(module, "status", None)
        if not callable(fn):
            return ""
        try:
            return str(fn(self) or "")
        except Exception as exc:
            log.warning("plugin %s status() failed: %s", plugin_id, exc)
            return ""

    def toggle_plugin(self, plugin_id: str, on: bool) -> None:
        """Flip one switch now: saved, re-mounted, shown."""
        core_plugins.set_enabled(self.user_settings, plugin_id, on)
        core_user.save(self.user_settings)
        self.settings_page.note_plugin_switch(plugin_id, on)
        log.info("plugin %s switched %s", plugin_id, "on" if on else "off")
        self.mount_plugins()
        self.render()
        name = next((p.name for p in core_plugins.discover() if p.id == plugin_id),
                    plugin_id)
        self.toast(f"{name}: {'on' if on else 'off'}")

    def show_plugin_menu(self) -> None:
        """The plug button: open the plugin panel, or close it when open."""
        panel = self._plugin_popover
        if panel is not None:
            try:
                if panel.isVisible():
                    panel.close()
                    self._plugin_popover = None
                    return
            except RuntimeError:           # closed earlier: deleted by Qt
                pass
        log.debug("plugin panel")
        self._plugin_popover = PluginPopover(self)
        self._plugin_popover.pop_above(self.sidebar.plug)

    def open_plugin_settings(self) -> None:
        """The plugin manager: the Plugins page (download, update, switch)."""
        self.set_page("plugins")

    def page_title(self, page: str) -> str:
        for info in self.plugins:
            if info.id == page:
                return info.name
        return _TITLES.get(page, "ESCALE")

    # -- state -----------------------------------------------------------

    def toast(self, message: str, kind: str | None = None, action: tuple | None = None) -> None:
        """Say something at the bottom of the window. *kind*: ``ok`` (done),
        ``info`` (a remark), ``error`` (it did not work — stays until
        closed). Left out, it is read from the words, so a plugin that only
        knows ``toast(message)`` still gets a red mark on "… failed".
        *action*: ``("Undo", callable)`` — one button on the message."""
        if kind is None:
            kind = ("error" if _FAILED.search(message) else
                    "info" if _REMARK.search(message) else "ok")
        if kind == "error":
            log.warning("shown to the user: %s", message)
        self._toast.show_message(message, kind=kind, action=action)
        self.said.emit(str(message), kind)

    def toast_error(self, message: str) -> None:
        """It did not work: a red message that stays until it is closed."""
        self.toast(message, kind="error")

    def toast_info(self, message: str) -> None:
        self.toast(message, kind="info")

    def show_naming(self) -> None:
        """Open the project's naming convention (Settings → Project)."""
        self.set_page("settings")
        self.settings_page.show_section("project", "naming")

    def set_page(self, page: str) -> None:
        log.debug("page -> %s", page)
        if page == "settings":
            self.settings_page.begin()
        self.page = page
        self.render()

    def refresh(self) -> None:
        """Re-read the project from disk and redraw where the user is: the
        Refresh button of the top bar / F5, on every tab and plugin page.
        Everything is re-listed (assets, shots, the selected entity's folders
        and files); the selection, the level and the page stay put. A page
        that keeps something of its own between redraws (pictures, what the
        plugin sources offer) drops it in ``on_refresh(current)``."""
        log.info("refresh: re-reading %s", self.pvm.project.root)
        current = self.entity.id if self.entity is not None else None
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        self.sidebar.rebuild_tree()
        if current is not None:
            self.entity = next((e for e in self.pvm.assets + self.pvm.shots
                                if e.id == current), None)
            if self.entity is None:          # gone from disk meanwhile
                self.nav, self.sel = {}, None
        for name, page in list(self.pages.items()):
            hook = getattr(page, "on_refresh", None)
            if callable(hook):
                try:
                    hook(name == self.page)
                except Exception:            # a plugin page must not break Refresh
                    log.exception("refresh: page %s", name)
        self.render()
        motion.sweep(self.stack)             # the red line of a re-read
        self.toast("Refreshed")

    def select_entity(self, vm) -> None:
        log.debug("entity -> %s", vm.full_name if vm else None)
        self.entity = vm
        if vm is not None:
            vm.invalidate()   # pick up folders created outside ESCALE
        self.nav = {}
        self.sel = None
        self.media_page.reset()
        self.export_page.reset()
        # a plugin page can follow the selection too (DERIVE opens the
        # selected entity's graph) by setting ``follows_entity = True``
        page = self.pages.get(self.page)
        if self.page not in _ENTITY_PAGES and not getattr(page, "follows_entity", False):
            self.page = "production"
        self.render()

    def _set_sel(self, sel) -> None:
        log.debug("select %s", sel)
        if sel != self.sel:
            motion.arm("trace")              # the new row draws its mark
        self.sel = sel
        self.render()

    def _set_nav(self, nav: dict) -> None:
        log.debug("nav -> %s", nav)
        self.nav = {k: v for k, v in nav.items() if v}
        self.sel = None
        if self.entity is not None:
            self.entity.invalidate()   # every dive re-reads the folders
        self.render()

    def _set_view(self, view: str) -> None:
        self.view = view
        self.render()

    def _pick_file(self, version) -> None:
        dept = (self.sel or {}).get("dept") or self.nav.get("dept")
        task = (self.sel or {}).get("task") or self.nav.get("task")
        self.sel = {"type": "file", "dept": dept, "task": task, "version": version}
        self.render()

    def selected_file(self):
        sel = self.sel or {}
        if sel.get("type") != "file":
            return None
        if self.entity is None:
            return None
        if sel.get("filename"):    # any file, PROTOCOL-named or not
            files = self.entity.files_for(sel.get("dept"), sel.get("task"))
            return next((f for f in files if f.filename == sel["filename"]), None)
        versions = self.entity.versions_for(sel.get("dept"), sel.get("task"))
        return next((v for v in versions if v.version == sel.get("version")), None)

    def version_is_wip(self, vm, dept, task, version) -> bool:
        """Latest version of a task reads In progress unless its department
        is approved (Done / Could Be Better); older versions read Approved
        (they shipped)."""
        if version is None:
            return True
        versions = vm.versions_for(dept, task)
        latest = versions[-1].version if versions else None
        if version.version != latest:
            return False
        return vm.status_of(dept, task) not in core_status.APPROVED

    def _page_tab(self, page: str) -> tuple:
        """(id, icon, name) of *page* as the passing tab of the top bar."""
        icon = next((i.icon for i in self.plugins if i.id == page), _PAGE_ICONS.get(page, "cube"))
        return (page, icon, self.page_title(page))

    def _tell_adopted(self) -> None:
        """Say which loose scene files were just renamed by the rule
        (`viewmodel.ADOPTED`, filled while a task is read)."""
        from escale.gui import viewmodel

        if not viewmodel.ADOPTED:
            return
        found = list(viewmodel.ADOPTED)
        del viewmodel.ADOPTED[:]
        _entity, dept, task, old, new = found[0]
        if len(found) == 1:
            self.toast_info(f"Renamed by the rule in {dept}/{task}: {old} → {new}")
        else:
            self.toast_info(f"{len(found)} loose scene files renamed by the rule "
                            f"({old} → {new}, …)")

    def render(self) -> None:
        QTimer.singleShot(0, self._tell_adopted)
        if self.page not in self.pages:
            self.page = "production"
        # another page, another asset, another folder level: what was there
        # fades into what is there now (a selection alone does not fade)
        level = (tuple(sorted(self.nav.items())), self.view) if self.page == "production" else ()
        view = (self.page, self.entity.id if self.entity is not None else None, level)
        if view != self._view_key:
            if self._view_key is not None:
                motion.crossfade(self.stack)
            self._view_key = view
        core_page = self.page in self._tab_ids        # a tab says where we are
        self._tabs.set_extra(None if core_page else self._page_tab(self.page))
        self._tabs.set_value(self.page)
        for b in self._new_buttons:
            b.setVisible(self.page != "settings")
        self.sidebar.set_page(self.page)
        self.sidebar.set_selected(self.entity)
        self.stack.setCurrentWidget(self.pages[self.page])
        if self.page == "production":
            self.browser.render()
            self.inspector.render()
        else:
            self.pages[self.page].render()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._toast.isVisible():
            self._toast.place()

    # -- actions -----------------------------------------------------------

    def open_path(self, path: str) -> None:
        if not path:
            return
        opener = self.openers.get(Path(path).suffix.lower())
        if opener is not None and Path(path).is_file():
            handler, plugin_label = opener
            log.debug("open with %s: %s", plugin_label or "plugin", path)
            try:
                if handler(path):
                    return
            except Exception:  # a plugin's bug must never take the app down
                log.exception("opener %s failed on %s", plugin_label, path)
        log.debug("open in system: %s", path)
        self._hand_over_environment(path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _hand_over_environment(self, path: str) -> None:
        """Give the software the system is about to start on *path* the
        project's variables ($ESC_PROJECT, $ESC_ASSET or $ESC_SHOT, $OCIO,
        the Variables page — `core.context.software_environment`). A
        software with no plugin of its own is started by the system: it
        inherits ESCALE's own environment, so that is where they are put.
        Only for a file of a studio software; a software already running
        keeps the environment it was started with."""
        import os

        from escale.core import context as core_context
        from escale.core import filetypes

        try:
            if not Path(path).is_file() or not filetypes.detect(path).known:
                return
            env = core_context.software_environment(
                path, self.pvm.project, self.user_settings)
        except Exception:      # a variable must never keep a file from opening
            log.debug("no environment for %s", path, exc_info=True)
            return
        for name, value in env.items():
            if value == "":
                os.environ.pop(name, None)       # Windows cannot hold an empty one
            else:
                os.environ[name] = str(value)

    def play_media(self, target) -> None:
        """Open a media file in the system player — a Path, or a MediaItem
        (its first real file: a sequence's first frame)."""
        path = target if isinstance(target, (str, Path)) else (
            getattr(target, "first", None) or getattr(target, "path", None))
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # -- media: identifiers + versions (renders/<identifier>/v0003/) --------

    def create_identifier(self, name: str) -> None:
        """Media page → New identifier → a catalog one: make its (empty)
        folder so it shows as a group before the first version."""
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        try:
            core_media.create_identifier(vm.entity, name)
        except EscaleError as exc:
            log.warning("create identifier failed: %s", exc)
            self.toast_error(str(exc))
            return
        vm.invalidate()
        self.media_page.sel_name = name
        self.media_page.sel_version = None
        self.media_page.open_group(name)
        self.toast(f"Created identifier · {name}")
        self.render()

    def create_custom_identifier(self):
        """Media page → New identifier → Custom… (or the Publish media
        dialog's *New identifier…*): an identifier of the studio's own, saved in
        the project for every asset and shot, then its folder here. Returns
        the name, or None."""
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return None
        dlg = NewIdentifierDialog(self, vm.full_name, core_media.identifier_names(vm.entity))
        if not dlg.exec() or dlg.result_data is None:
            return None
        name = dlg.result_data["name"]
        try:
            core_media.add_identifier(self.pvm.project, name)
            if not (vm.entity.renders_path() / name).exists():
                core_media.create_identifier(vm.entity, name)
        except EscaleError as exc:
            log.warning("custom identifier failed: %s", exc)
            QMessageBox.warning(self, "New identifier", str(exc))
            return None
        vm.invalidate()
        self.media_page.sel_name = name
        self.media_page.sel_version = None
        self.media_page.open_group(name)
        self.toast(f"Created identifier · {name} (whole project)")
        self.render()
        return name

    def publish_media(self, identifier=None) -> None:
        """Media page → *Publish to X…*: pick the files, then the usual
        Publish media dialog with X chosen."""
        if self.entity is None:
            self.toast("Pick an asset or shot first")
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, f"Publish media to {identifier or 'an identifier'}", str(Path.home()))
        if paths:
            self.publish_media_files(paths, identifier if isinstance(identifier, str) else None)

    def publish_media_files(self, paths, identifier=None) -> None:
        """Files or folders dropped on the Media page: ask which identifier
        (the line they landed on is preselected) and copy them into its next
        ``v####`` folder. *New identifier…* chains into
        `create_custom_identifier` and comes back with it chosen."""
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        items = [Path(p) for p in paths if Path(p).exists()]
        if not items:
            return
        while True:
            catalog = core_media.identifier_catalog(vm.entity.project)
            names = core_media.identifier_names(vm.entity)
            groups: dict[str, list] = {}
            for n in names:
                groups.setdefault(catalog.get(n, "On disk"), []).append(n)
            ordered = [(f, groups[f]) for f in ("Review", "2D", "3D", "Custom", "On disk")
                       if f in groups]
            have = {i.name for i in vm.identifiers}
            selected = identifier if identifier in names else (
                next((n for n in names if n in have), None) or ordered[0][1][0])
            nexts = {n: core_media.counter_text(
                vm.entity, core_media.next_media_version(vm.entity, n)) for n in names}
            dlg = PublishMediaDialog(
                self, vm.full_name, [p.name + ("/" if p.is_dir() else "") for p in items],
                ordered, selected, nexts)
            if not dlg.exec() or dlg.result_data is None:
                return
            if dlg.result_data.get("new_identifier"):
                identifier = self.create_custom_identifier()
                if identifier is None:
                    return
                continue
            break
        ident = dlg.result_data["value"]
        try:
            version = core_media.publish_media(
                vm.entity, ident, items, comment=dlg.result_data["comment"],
                user=self.user_settings.get("login", ""))
        except EscaleError as exc:
            log.warning("media publish failed: %s", exc)
            QMessageBox.warning(self, "Publish media", str(exc))
            return
        vm.invalidate()
        self.media_page.sel_name = ident
        self.media_page.sel_version = version.version
        self.media_page.open_group(ident)
        motion.arm("pulse")
        self.toast(f"Published {ident} {version.text} · {len(items)} "
                   f"item{'s' if len(items) != 1 else ''} → renders/{ident}")
        self.render()

    def set_published(self, product, info, published: bool, undo: bool = True) -> None:
        """Export page (version menu, or the inspector's bottom-right
        button): tag *info* PUBLISH — the version in a shot package or the
        final USD package — or take the tag off. The message offers *Undo*
        (not after an undo: *undo* False)."""
        vm = self.entity
        if vm is None:
            return
        try:
            user = self.user_settings.get("login", "")
            if getattr(product, "textures", False):
                # a texture set: tagged where it is, in the textures folder
                core_textures.set_published(vm.entity, info.version, published, user=user)
            else:
                core_set_published(vm.entity, product.name, info.version, published,
                                   user=user)
        except EscaleError as exc:
            log.warning("set published failed: %s", exc)
            QMessageBox.warning(self, "Publish tag", str(exc))
            return
        vm.invalidate()
        self.export_page.sel_name = product.name
        self.export_page.sel_version = info.version
        self.export_page.open_group(product.name)
        back = (("Undo", lambda: self.set_published(product, info, not published, undo=False))
                if undo else None)
        self.toast(f"{product.name} {getattr(info, 'name', '') or vstr(info.version)} · "
                   f"{'PUBLISH tag set' if published else 'PUBLISH tag removed'}",
                   kind="ok", action=back)
        self.render()

    def _ctx(self) -> tuple[str, str]:
        vm = self.entity
        dept = (self.sel or {}).get("dept") or self.nav.get("dept") or \
            (vm.dept_order[0] if vm and vm.dept_order else DEFAULT_TASK)
        task = (self.sel or {}).get("task") or self.nav.get("task") or DEFAULT_TASK
        return dept, task

    def set_status(self, dept: str, task, status, undo: bool = True) -> None:
        """Force a department's status, or one task's own (``task`` given);
        ``None`` = back to automatic / same as the department. The message
        offers *Undo*: back to what was set by hand before, or to automatic
        (not after an undo: *undo* False)."""
        vm = self.entity
        if vm is None:
            return
        where = f"{dept}/{task}" if task else dept
        # what was forced by hand before (None = it was following the rules)
        before = (vm.task_overrides.get(dept, {}).get(task) if task
                  else vm.dept_overrides.get(dept))
        back = None
        if undo and before != status:
            back = ("Undo", lambda: self.set_status(dept, task, before, undo=False))
        try:
            if task:
                core_status.set_task_status(vm.entity, dept, task, status)
            else:
                core_status.set_dept_status(vm.entity, dept, status)
        except (ValueError, OSError) as exc:
            log.warning("set status of %s failed: %s", where, exc)
            QMessageBox.warning(self, "Status", str(exc))
            return
        vm.invalidate()
        if status is None:
            label = core_status.STATUS_LABELS[vm.status_of(dept, task)][0]
            log.info("status of %s/%s back to inherited (%s)", vm.full_name, where, label)
            self.toast(f"{where}: {'same as department' if task else 'automatic'} · {label}",
                       kind="ok", action=back)
        else:
            label = core_status.STATUS_LABELS[status][0]
            log.info("status of %s/%s forced to %s", vm.full_name, where, status)
            self.toast(f"{cap(where)} changed to {label}", kind="ok", action=back)
        self.render()

    def add_department(self) -> None:
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        log.debug("new department dialog for %s (existing: %s)", vm.full_name,
                  ", ".join(vm.dept_order) or "none")
        dlg = NewDepartmentDialog(self, vm.full_name, vm.kind, list(vm.dept_order),
                                  planned=list(vm.dept_planned))
        if not dlg.exec() or dlg.result_data is None:
            log.debug("new department cancelled")
            return
        dept = dlg.result_data["department"]
        try:
            vm.entity.create_department(dept)
        except (EscaleError, OSError) as exc:
            log.warning("new department failed: %s", exc)
            QMessageBox.warning(self, "New department", str(exc))
            return
        if dlg.result_data["scope"] == "project":
            try:
                self.pvm.project.add_department(vm.kind, dept)
            except OSError as exc:
                log.warning("cannot save project config: %s", exc)
                QMessageBox.warning(self, "New department",
                                    f"Created on {vm.full_name}, but the project "
                                    f"config could not be saved: {exc}")
            self.pvm.reload()            # it is in the plan of every entity now
            self.sidebar.pvm = self.pvm
            self.entity = next((e for e in self.pvm.assets + self.pvm.shots
                                if e.id == vm.id), vm)
            self.toast(f"Created department · {dept} (added to the plan of all {vm.kind}s)")
        else:
            vm.invalidate()
            self.toast(f"Created department · {dept}")
        self.nav = {}
        self.sel = {"type": "dept", "dept": dept}
        motion.arm("pulse")                  # the new line glows, then cools
        self.render()

    def add_task(self, dept: str) -> None:
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        existing = list(vm.depts.get(dept, {}))
        log.debug("new task dialog for %s/%s (existing: %s)", vm.full_name, dept,
                  ", ".join(existing) or "none")
        dlg = NewTaskDialog(self, vm.full_name, dept, existing, default=DEFAULT_TASK,
                            convention=None if self.pvm.project.is_prism
                            else self.pvm.project.convention)
        if not dlg.exec() or dlg.result_data is None:
            log.debug("new task cancelled")
            return
        task = dlg.result_data["task"]
        try:
            vm.entity.create_task(dept, task)
        except (EscaleError, OSError) as exc:
            log.warning("new task failed: %s", exc)
            QMessageBox.warning(self, "New task", str(exc))
            return
        vm.invalidate()
        self.toast(f"Created task · {dept}/{task}")
        self.sel = {"type": "task", "dept": dept, "task": task}
        self.browser.reveal_dept(dept)       # the new task is seen where it was added
        motion.arm("pulse")
        self.render()

    def save_version(self) -> None:
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        dept, task = self._ctx()
        latest = versioning.get_latest_version(vm.entity, dept, task)
        nxt = {b: versioning.get_next_version(vm.entity, dept, task, b)
               for b in ("minor", "major")}
        dlg = SimplePrompt(self, "Save version",
                           f"{vm.full_name} · {dept}/{task}"
                           + (f" · latest {vstr(latest)}" if latest else ""),
                           "What changed in this version?", "Save next version",
                           options=["minor", "major"], options_label="Step",
                           option_text={"minor": "Minor", "major": "Major"},
                           option_hints={
                               b: f"{vstr(v)}  ·  " + {
                                   "minor": "everyday save",
                                   "major": "a new take"}[b]
                               for b, v in nxt.items()})
        if not dlg.exec() or dlg.result_data is None:
            return
        try:
            path = versioning.save_version(
                vm.entity, dept, task, ".hip",
                comment=dlg.result_data["comment"],
                user=self.user_settings.get("login", ""),
                bump=dlg.result_data["value"] or "minor")
        except EscaleError as exc:
            log.warning("save version failed: %s", exc)
            QMessageBox.warning(self, "Save version", str(exc))
            return
        vm.invalidate()
        version = versioning.get_latest_version(vm.entity, dept, task)
        self.toast(f"Saved {vstr(version)} in {dept}/{task}")
        if self.browser.shows_task(dept, task):
            # its files are in view (the files level, or the task unfolded in
            # place): the new version is selected, and glows
            self.sel = {"type": "file", "dept": dept, "task": task, "version": version,
                        "filename": Path(path).name}
            self.browser.reveal_file(dept, task, Path(path))
            motion.arm("pulse")
        self.render()
        prefs = self.user_settings.get("preferences", {})
        if isinstance(prefs, dict) and prefs.get("open_after_save") == "open":
            self.open_path(str(path))         # Settings > Preferences: open it in its software

    def publish(self, product=None) -> None:
        """Publish the current latest scene file into ``export/<product>/``
        — the same dialog as dropped files (`publish_files`). *product* (a
        str) preselects the product type — the Export page's *Publish to
        X…*; a button's ``clicked(bool)`` lands here too, hence the type
        check."""
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        dept, task = self._ctx()
        versions = vm.versions_for(dept, task)
        if not versions:
            QMessageBox.warning(
                self, "Publish",
                f"Nothing to publish: no versions in {dept}/{task} yet.")
            return
        self.publish_files([versions[-1].path],
                           product if isinstance(product, str) else None)

    def publish_files(self, paths, product=None) -> None:
        """The Publish dialog for *paths* (the latest scene file, or files
        dropped on the Export page): ask which product they are (matching
        formats first; *product* — the line they landed on — wins) and
        whether this is a **minor** publish (files added to the current
        major folder, ``v02.004``) or a **major** one (a new ``v03/`` folder,
        back to ``.001``), then copy them in as ``name_v004.ext``. *New
        product type…* in the dialog runs `create_custom_product` and comes
        back with the new type selected."""
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        files = [Path(p) for p in paths if Path(p).is_file()]
        if not files:
            self.toast("Drop files, not folders")
            return
        table = core_products_for(vm.entity)
        while True:
            products = core_suggest_products(vm.entity, files)
            if isinstance(product, str) and product in products:
                products = [product] + [p for p in products if p != product]
            hints = {p: (core_product_ext(p, table.get(p)) or "?") + " · " +
                     (str(table[p].get("dept") or "?") if p in table else "folder on disk")
                     for p in products}
            nexts = {p: {b: core_next_publish(vm.entity, p, b)
                         for b in PublishFilesDialog.STEPS} for p in products}
            formats = {p: product_format(p, table, []) for p in products}
            dlg = PublishFilesDialog(
                self, vm.full_name, [f.name for f in files], products, hints, nexts,
                formats, names=lambda p, step, n=nexts: core_published_names(
                    vm.entity, p, files, n[p][step].minor))
            if not dlg.exec() or dlg.result_data is None:
                return
            if dlg.result_data.get("new_product"):
                product = self.create_custom_product()
                if product is None:
                    return
                continue
            break
        ptype = dlg.result_data["value"]
        try:
            info = core_do_publish(
                vm.entity, ptype, files,
                comment=dlg.result_data["comment"],
                user=self.user_settings.get("login", ""),
                bump=dlg.result_data.get("bump") or "minor")
        except EscaleError as exc:
            log.warning("publish failed: %s", exc)
            QMessageBox.warning(self, "Publish", str(exc))
            return
        vm.invalidate()
        self.export_page.sel_name = ptype
        self.export_page.sel_version = info.version
        self.export_page.open_group(ptype)
        motion.arm("pulse")
        n = len(info.files)
        self.toast(f"Published {ptype} {vstr(info.version)} · "
                   f"{n} file{'s' if n != 1 else ''} → export/{ptype}")
        self.render()

    def create_product(self, product_type: str) -> None:
        """Export page → New product → a catalog type: make its (empty)
        folder so it shows as a group before the first publish."""
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        try:
            core_create_product(vm.entity, product_type)
        except EscaleError as exc:
            log.warning("create product failed: %s", exc)
            self.toast_error(str(exc))
            return
        vm.invalidate()
        self.export_page.sel_name = product_type
        self.export_page.sel_version = None
        self.export_page.open_group(product_type)
        self.toast(f"Created product · {product_type}")
        self.render()

    def create_custom_product(self):
        """Export page → New product → Custom…: a product type of the studio's
        own, saved in the project config for every {asset|shot}, then its
        folder on this entity. Returns the new name, or None."""
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return None
        existing = core_product_names(vm.entity)
        depts = (self.pvm.project.asset_departments if vm.kind == "asset"
                 else self.pvm.project.shot_departments)
        dlg = NewProductDialog(self, vm.full_name, vm.kind, existing, list(depts))
        if not dlg.exec() or dlg.result_data is None:
            return None
        d = dlg.result_data
        try:
            core_add_product_type(self.pvm.project, vm.kind, d["name"], d["dept"])
            core_create_product(vm.entity, d["name"])
        except EscaleError as exc:
            log.warning("custom product failed: %s", exc)
            QMessageBox.warning(self, "New product type", str(exc))
            return None
        vm.invalidate()
        self.export_page.sel_name = d["name"]
        self.export_page.sel_version = None
        self.export_page.open_group(d["name"])
        self.toast(f"Created product type · {d['name']} (every {vm.kind})")
        self.render()
        return d["name"]

    def _new_prism_entity(self, kind: str, folder: str = "") -> None:
        """New asset / shot in a Prism project: names are free, so one line
        is asked — ``Props/Weapons/axe`` (folders then the asset) or
        ``sq02/sh010`` (sequence then the shot)."""
        asset = kind == "asset"
        dlg = SimplePrompt(
            self, "New asset" if asset else "New shot",
            f"{self.pvm.name} · Prism project",
            "Props/Weapons/axe" if asset else "sq02/sh010", "Create",
            field_label="Folders / name" if asset else "Sequence / shot",
            field_hint="as in Prism")
        if folder:
            dlg.comment.setText(folder + "/")
        if not dlg.exec() or dlg.result_data is None:
            return
        parts = [p.strip() for p in dlg.result_data["comment"].replace("\\", "/").split("/")
                 if p.strip()]
        try:
            if not parts or (not asset and len(parts) != 2):
                raise EscaleError("Type Props/axe for an asset, sq02/sh010 for a shot")
            entity = (Asset.create(self.pvm.project, "/".join(parts[:-1]), parts[-1])
                      if asset else Shot.create(self.pvm.project, parts[0], parts[1]))
        except EscaleError as exc:
            log.warning("new %s failed: %s", kind, exc)
            QMessageBox.warning(self, dlg.windowTitle() or "New", str(exc))
            return
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        pool = self.pvm.assets if asset else self.pvm.shots
        vm = next((e for e in pool if e.path == entity.path), None)
        self.toast(f"Created {kind} · {entity.full_name}")
        self.select_entity(vm)

    def _asset_folder_menu(self, folder: str, pos) -> None:
        """Right-click on a folder of the sidebar's asset tree."""
        menu = QMenu(self)
        menu.setCursor(Qt.CursorShape.PointingHandCursor)
        menu.addAction("New sub-folder…", lambda: self.new_asset_folder(folder))
        menu.addAction("New asset here…", lambda: self.new_asset(folder))
        menu.addSeparator()
        menu.addAction("Open folder", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.pvm.project.asset_folder_path(folder)))))
        menu.exec(pos)

    def new_asset_folder(self, parent: str) -> None:
        """Make an empty folder inside *parent* (a place of the asset tree:
        ``char``, ``char/crowd``) — to file assets in later."""
        label_ = " ▸ ".join([self.pvm.category_label(parent.split("/")[0]),
                              *parent.split("/")[1:]])
        dlg = SimplePrompt(self, "New sub-folder", f"in {label_}", "crowd", "Create folder",
                           field_label="Folder name", field_hint="letters, digits, - and _")
        if not dlg.exec() or dlg.result_data is None:
            return
        name = dlg.result_data["comment"].strip()
        path = f"{parent}/{name}" if parent else name
        try:
            self.pvm.project.create_asset_folder(path)
        except (EscaleError, OSError) as exc:
            log.warning("new asset folder failed: %s", exc)
            QMessageBox.warning(self, "New sub-folder", str(exc))
            return
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        self.sidebar.open_folder(path)
        self.toast(f"Created folder · {path}")

    def new_asset(self, folder: str = "") -> None:
        folder = folder if isinstance(folder, str) else ""     # a button passes a bool
        if self.pvm.project.is_prism:
            return self._new_prism_entity("asset", folder)
        dlg = CreateAssetDialog(self, self.pvm, folder)
        if not dlg.exec() or dlg.result_data is None:
            return
        d = dlg.result_data
        variant = None
        if d["variant"]:
            variant = {"lod": int(d["variant"][0]), "geo": d["variant"][1:] or "A"}
        try:
            asset = Asset.create(self.pvm.project, d["category"], d["name"],
                                 variant=variant, subfolder=d.get("subfolder", ""))
        except EscaleError as exc:
            log.warning("new asset failed: %s", exc)
            QMessageBox.warning(self, "New asset", str(exc))
            return
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        vm = next((a for a in self.pvm.assets
                   if a.full_name == asset.full_name), None)
        self.toast(f"Created asset · {asset.full_name}")
        self.select_entity(vm)

    def new_shot(self) -> None:
        if self.pvm.project.is_prism:
            return self._new_prism_entity("shot")
        dlg = CreateShotDialog(self, self.pvm)
        if not dlg.exec() or dlg.result_data is None:
            return
        d = dlg.result_data
        try:
            shot = Shot.create(self.pvm.project, d["sequence"], d["shot"])
        except EscaleError as exc:
            log.warning("new shot failed: %s", exc)
            QMessageBox.warning(self, "New shot", str(exc))
            return
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        vm = next((s for s in self.pvm.shots
                   if s.full_name == shot.full_name), None)
        self.toast(f"Created shot · {shot.full_name}")
        self.select_entity(vm)

    # -- settings / variables persistence (Variables is a plugin; it calls
    # save_variable / create_variable through the window) ---------------------

    def save_settings(self, general: dict, naming: dict, user: dict,
                      layout: dict | None = None) -> None:
        log.info("saving settings (project + user)")
        if layout:
            self.apply_layout(layout)
        cfg = self.pvm.project.config
        cfg.setdefault("project", {})
        # the page refuses these before it gets here (general_problem); this
        # is the last guard: never an empty name, never an abbreviation that
        # would orphan the assets already made
        name = str(general["name"]).strip() or self.pvm.project.name
        abbr = str(general["abbr"]).strip().upper()
        if not abbr or self.pvm.project.abbreviation_locked:
            abbr = self.pvm.project.abbreviation
        cfg["project"]["name"] = name
        cfg["project"]["abbreviation"] = abbr
        self.pvm.project.name = name
        self.pvm.project.abbreviation = abbr
        try:
            cfg["fps"] = float(general["fps"]) if "." in general["fps"] \
                else int(general["fps"])
        except ValueError:
            pass
        try:
            cfg["resolution"] = [int(general["w"]), int(general["h"])]
        except ValueError:
            pass
        cfg["colorspace"] = general["color"]
        cfg.setdefault("versioning", {})["padding"] = int(general["vpad"])
        try:
            cfg["start_frame"] = int(general["start"])
        except ValueError:
            pass
        for key, spec in naming.items():
            core_templates.set_template(self.pvm.project, key, spec["template"])
        self.pvm.project.save_config()

        self.user_settings.update({
            "display_name": user["display_name"],
            "login": user["login"],
            "email": user["email"],
            "role": user["role"],
        })
        self.user_settings.setdefault("dcc", {}).update(user["dcc"])
        # the user's own HDA folders (the Houdini plugin adds them to Houdini's)
        self.user_settings["houdini_hda_dirs"] = [
            str(p).strip() for p in user.get("houdini_hda_dirs", []) if str(p).strip()]
        # which Houdini to start: Core, FX... (the Houdini plugin reads it)
        product = str(user.get("houdini_product", "") or "auto").strip().lower()
        self.user_settings["houdini_product"] = product if product in dict(
            core_user.HOUDINI_PRODUCTS) else "auto"
        was_view = str(self.user_settings.get("preferences", {}).get("default_view", "list"))
        self.user_settings.setdefault("preferences", {}).update(user["preferences"])
        self.user_settings["plugins"] = {
            k: bool(v) for k, v in user.get("plugins", {}).items()}
        core_user.save(self.user_settings)
        # the Animations switch applies at once
        motion.set_enabled(bool(self.user_settings["preferences"].get("motion", True)))
        self._use_login(self.user_settings.get("login", ""))
        # ...and so does the default view, when it was changed
        view = str(self.user_settings["preferences"].get("default_view", "list"))
        if view != was_view and view in ("list", "grid"):
            self.view = view
        self.launchers_changed.emit()        # the launch menu names the Houdini chosen

    def _use_login(self, login: str) -> None:
        """The artist's login changed: the left panel shows it, and "mine"
        (whose work in progress a file is) is judged with it from now on."""
        from escale.gui import viewmodel as _viewmodel

        _viewmodel.CURRENT_USER = str(login or "")
        self.sidebar.set_user(login)

    def apply_layout(self, layout: dict) -> None:
        """Rename / add / remove the project's folders on disk to match
        *layout*; what could not be done is reported and kept as it was."""
        project = self.pvm.project
        if layout == core_layout.layout_of(project.config):
            return
        try:
            report = core_layout.apply(project, layout)
        except (ValueError, OSError) as exc:
            log.warning("layout not applied: %s", exc)
            QMessageBox.warning(self, "Folders", str(exc))
            return
        if report:
            log.warning("layout applied with %d problem(s): %s", len(report), report)
            QMessageBox.information(
                self, "Folders",
                "Applied, except:\n\n" + "\n".join(f"- {line}" for line in report))
        else:
            log.info("layout applied")

    def _settings_saved(self) -> None:
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        self.sidebar.rebuild_tree()
        self.mount_plugins()
        self.render()

    _BUILTIN_TARGETS = {
        "PROJECT": ("project", "name"),
        "PROJECT_ABBR": ("project", "abbreviation"),
        "FPS": ("fps",),
        "COLORSPACE": ("colorspace",),
        "START_FRAME": ("start_frame",),
    }

    def save_variable(self, var, value: str, desc: str) -> None:
        """Keep a variable edited on the Variables page. A value that cannot
        be kept (an empty project name, a frame rate that is not a number, an
        abbreviation the assets already carry) raises :class:`EscaleError`
        with the reason — nothing is saved then."""
        cfg = self.pvm.project.config
        key = var.key
        if var.scope == "project":
            if key in self._BUILTIN_TARGETS:
                target = self._BUILTIN_TARGETS[key]
                if target[0] == "project":
                    value = str(value).strip()
                    if target[1] == "abbreviation":
                        value = value.upper()
                        if value != self.pvm.project.abbreviation:
                            if self.pvm.project.abbreviation_locked:
                                raise EscaleError(
                                    "The abbreviation is in the name of every asset: it "
                                    "cannot change once an asset exists")
                            if not re.match(r"^[A-Z]{3,}$", value):
                                raise EscaleError(
                                    "The abbreviation is 3 capital letters or more")
                    elif not value:
                        raise EscaleError("The project needs a name")
                    cfg.setdefault("project", {})[target[1]] = value
                    setattr(self.pvm.project,
                            "name" if target[1] == "name" else "abbreviation", value)
                elif key in self._NUMBERS:
                    cfg[target[0]] = self._number(key, value, whole=key != "FPS")
                else:
                    cfg[target[0]] = str(value).strip()
            elif key in ("RES_W", "RES_H"):
                from escale.core.variables import project_resolution
                w, h = project_resolution(cfg)
                if key == "RES_W":
                    w = self._number(key, value, least=1)
                else:
                    h = self._number(key, value, least=1)
                cfg["resolution"] = [w, h]
            elif key == "VERSION_PADDING":
                cfg.setdefault("versioning", {})["padding"] = self._number(key, value, least=1)
            elif key == "PROJECT_ROOT":
                raise EscaleError("Moving a project is done in the file manager, not here")
            else:
                cfg.setdefault("variables", {})[key] = {
                    "value": value, "desc": desc}
            self.pvm.project.save_config()
        elif var.scope == "user":
            if key == "USER":
                self.user_settings["login"] = value
                self._use_login(value)
            elif not getattr(var, "custom", False) and key in self._APP_PATHS:
                # where a software lives on this machine (Settings > Applications)
                self.user_settings.setdefault("dcc", {})[self._APP_PATHS[key]] = value
            else:
                self.user_settings.setdefault("variables", {})[key] = {
                    "value": value, "desc": desc}
            core_user.save(self.user_settings)

    # the built-in variables that are numbers
    _NUMBERS = ("FPS", "START_FRAME")
    # the built-in user variables that are a software's place on this machine;
    # a variable the artist CREATED under any name (HDA_PATH,
    # HOUDINI_OTLSCAN_PATH…) is theirs, and is kept as a variable
    _APP_PATHS = {"HOUDINI_PATH": "houdini", "MAYA_PATH": "maya", "NUKE_PATH": "nuke",
                  "RESOLVE_PATH": "resolve"}

    @staticmethod
    def _number(key: str, value, whole: bool = True, least: float = 0):
        """*value* as the number the variable *key* must be."""
        text = str(value).strip()
        try:
            number = int(text) if whole or "." not in text else float(text)
        except ValueError:
            raise EscaleError(f"${key} must be a {'whole ' if whole else ''}number") from None
        if number < least or (key == "FPS" and number <= 0):
            raise EscaleError(f"${key} is too small")
        return number

    def create_variable(self, key: str, value: str, desc: str, scope: str) -> None:
        if scope == "project":
            cfg = self.pvm.project.config
            cfg.setdefault("variables", {})[key] = {"value": value, "desc": desc}
            self.pvm.project.save_config()
        else:
            self.user_settings.setdefault("variables", {})[key] = {
                "value": value, "desc": desc}
            core_user.save(self.user_settings)
