"""Main window — sidebar | topbar | body (page + inspector), state, actions."""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import Qt, QUrl
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from escale.core import templates as core_templates
from escale.core import user_settings as core_user
from escale.core import versioning
from escale.core.publish import products_for as core_products_for
from escale.core.publish import publish as core_do_publish
from escale.core.entity import Asset, Shot
from escale.core.exceptions import EscaleError
from escale.core.project import Project
from escale.gui import theme
from escale.gui.browser import BrowserPage, cap
from escale.gui.dialogs import (
    CreateAssetDialog,
    CreateShotDialog,
    NewProjectDialog,
    SimplePrompt,
)
from escale.gui.export_page import ExportPage
from escale.gui.inspector import Inspector
from escale.gui.media_page import MediaPage
from escale.gui.settings_page import SettingsPage
from escale.gui.sidebar import Sidebar
from escale.gui.variables_page import VariablesPage
from escale.gui.viewmodel import ProjectVM
from escale.gui.widgets import EmptyState, PathBar, Toast, btn, hline, label, vstr

_TITLES = {
    "production": "Production", "media": "Media", "export": "Export",
    "macro": "Macro", "usd": "USD Layering", "variables": "Variables",
    "settings": "Settings",
}


class PlaceholderPage(QWidget):
    """Macro / USD Layering — centered blurb + 'Coming soon'."""

    def __init__(self, window, title: str, icon_name: str, blurb: str,
                 bullets: list[str], parent=None):
        super().__init__(parent)
        self.win = window
        self._title = title
        self._icon = icon_name
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        main = QVBoxLayout()
        main.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.search.hide()
        main.addWidget(self.pathbar)
        main.addWidget(EmptyState(icon_name, blurb, title=title,
                                  bullets=bullets, pill_text="Coming soon"), 1)
        host = QWidget()
        host.setLayout(main)
        lay.addWidget(host, 1)
        insp = QWidget()
        insp.setFixedWidth(340)
        insp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        insp.setObjectName("insp")
        insp.setStyleSheet(
            f"#insp {{ background: {theme.PANEL};"
            f"border-left: 1px solid {theme.LINE}; }}")
        il = QVBoxLayout(insp)
        il.addWidget(EmptyState(icon_name, f"{title} details will appear here."))
        lay.addWidget(insp)

    def render(self) -> None:
        self.pathbar.set_crumbs([
            {"label": self.win.pvm.name, "icon": "home"},
            {"label": self._title, "icon": self._icon},
        ])


class MainWindow(QMainWindow):
    def __init__(self, project, user_settings: dict, parent=None):
        super().__init__(parent)
        self.pvm = ProjectVM(project)
        self.user_settings = user_settings
        self.page = "production"
        self.entity = self.pvm.assets[0] if self.pvm.assets else (
            self.pvm.shots[0] if self.pvm.shots else None)
        self.nav: dict = {}
        self.sel: dict | None = None
        self.view = str(user_settings.get("preferences", {})
                        .get("default_view", "list"))
        self.setWindowTitle("ESCALE")
        self.resize(1500, 940)

        root = QWidget()
        root_lay = QHBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)
        self.setCentralWidget(root)

        self.sidebar = Sidebar(self.pvm, user_settings.get("login", ""))
        self.sidebar.page_selected.connect(self.set_page)
        self.sidebar.entity_selected.connect(self.select_entity)
        self.sidebar.new_project.connect(self.new_project)
        self.sidebar.settings_clicked.connect(lambda: self.set_page("settings"))
        root_lay.addWidget(self.sidebar)

        frame = QVBoxLayout()
        frame.setSpacing(0)
        topbar = QWidget()
        topbar.setFixedHeight(52)
        tb = QHBoxLayout(topbar)
        tb.setContentsMargins(20, 0, 9, 0)
        tb.setSpacing(8)
        self._title = label("Production", "tb-title")
        tb.addWidget(self._title)
        tb.addStretch(1)
        new_shot = btn("New shot", "plus")
        new_shot.clicked.connect(self.new_shot)
        tb.addWidget(new_shot)
        new_asset = btn("New asset", "plus")
        new_asset.clicked.connect(self.new_asset)
        tb.addWidget(new_asset)
        frame.addWidget(topbar)
        frame.addWidget(hline())

        self.stack = QStackedWidget()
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
        pl.addWidget(self.browser, 1)
        self.inspector = Inspector(self)
        self.inspector.file_picked.connect(self._pick_file)
        self.inspector.open_requested.connect(self.open_path)
        self.inspector.publish_requested.connect(self.publish)
        self.inspector.save_requested.connect(self.save_version)
        pl.addWidget(self.inspector)
        self.stack.addWidget(prod)

        self.media_page = MediaPage(self)
        self.media_page.open_requested.connect(self.open_path)
        self.media_page.play_requested.connect(self.play_media)
        self.stack.addWidget(self.media_page)

        self.export_page = ExportPage(self)
        self.export_page.open_requested.connect(self.open_path)
        self.export_page.import_requested.connect(self.import_product)
        self.stack.addWidget(self.export_page)

        self.macro_page = PlaceholderPage(
            self, "Macro", "macro",
            "Record and run repeatable pipeline actions — batch saves, "
            "publishes, renames — across many assets or shots at once.",
            ["Record a sequence of actions", "Run on a selection of entities",
             "Schedule or trigger from events"])
        self.stack.addWidget(self.macro_page)

        self.usd_page = PlaceholderPage(
            self, "USD Layering", "stack",
            "Inspect and arrange the USD layer stack for a shot or asset: "
            "which department publishes sit on top, what overrides what, "
            "and where a value comes from.",
            ["Layer stack per entity", "Opinion strength & overrides",
             "Compose a shot from department layers"])
        self.stack.addWidget(self.usd_page)

        self.variables_page = VariablesPage(self)
        self.variables_page.toast.connect(self.toast)
        self.stack.addWidget(self.variables_page)

        self.settings_page = SettingsPage(self)
        self.settings_page.toast.connect(self.toast)
        self.settings_page.closed.connect(lambda: self.set_page("production"))
        self.settings_page.saved.connect(self._settings_saved)
        self.stack.addWidget(self.settings_page)

        frame.addWidget(self.stack, 1)
        frame_host = QWidget()
        frame_host.setLayout(frame)
        root_lay.addWidget(frame_host, 1)

        self._toast = Toast(self)
        self.render()

    # -- state -----------------------------------------------------------

    _PAGE_INDEX = {"production": 0, "media": 1, "export": 2, "macro": 3,
                   "usd": 4, "variables": 5, "settings": 6}

    def toast(self, message: str) -> None:
        self._toast.show_message(message)

    def set_page(self, page: str) -> None:
        if page == "settings":
            self.settings_page.begin()
        self.page = page
        self.render()

    def select_entity(self, vm) -> None:
        self.entity = vm
        self.nav = {}
        self.sel = None
        self.media_page.reset()
        self.export_page.reset()
        if self.page in ("settings", "variables", "macro", "usd"):
            self.page = "production"
        self.render()

    def _set_sel(self, sel) -> None:
        self.sel = sel
        self.render()

    def _set_nav(self, nav: dict) -> None:
        self.nav = {k: v for k, v in nav.items() if v}
        self.sel = None
        self.render()

    def _set_view(self, view: str) -> None:
        self.view = view
        self.render()

    def _pick_file(self, version: int) -> None:
        dept = (self.sel or {}).get("dept") or self.nav.get("dept")
        task = (self.sel or {}).get("task") or self.nav.get("task")
        self.sel = {"type": "file", "dept": dept, "task": task, "version": version}
        self.render()

    def selected_file(self):
        sel = self.sel or {}
        if sel.get("type") != "file":
            return None
        versions = self.entity.versions_for(sel.get("dept"), sel.get("task")) \
            if self.entity else []
        return next((v for v in versions if v.version == sel.get("version")), None)

    def version_is_wip(self, vm, dept, task, version) -> bool:
        """Latest version of a task reads In progress unless its department
        is approved; older versions read Approved (they shipped)."""
        if version is None:
            return True
        versions = vm.versions_for(dept, task)
        latest = versions[-1].version if versions else None
        if version.version != latest:
            return False
        return vm.dept_status.get(dept, "empty") != "done"

    def render(self) -> None:
        self._title.setText(_TITLES.get(self.page, "ESCALE"))
        self.sidebar.set_page(self.page)
        self.sidebar.set_selected(self.entity)
        self.stack.setCurrentIndex(self._PAGE_INDEX[self.page])
        if self.page == "production":
            self.browser.render()
            self.inspector.render()
        elif self.page == "media":
            self.media_page.render()
        elif self.page == "export":
            self.export_page.render()
        elif self.page == "variables":
            self.variables_page.render()
        elif self.page == "settings":
            self.settings_page.render()
        elif self.page == "macro":
            self.macro_page.render()
        elif self.page == "usd":
            self.usd_page.render()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._toast.isVisible():
            self._toast.move((self.width() - self._toast.width()) // 2,
                             self.height() - self._toast.height() - 22)

    # -- actions -----------------------------------------------------------

    def open_path(self, path: str) -> None:
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def play_media(self, item) -> None:
        if item.path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.path)))

    def import_product(self, product, info) -> None:
        self.toast("Import lands with the DCC plugins — open the folder for now")

    def _ctx(self) -> tuple[str, str]:
        vm = self.entity
        dept = (self.sel or {}).get("dept") or self.nav.get("dept") or \
            (vm.dept_order[0] if vm and vm.dept_order else "main")
        task = (self.sel or {}).get("task") or self.nav.get("task") or "main"
        return dept, task

    def save_version(self) -> None:
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        dept, task = self._ctx()
        dlg = SimplePrompt(self, "Save version",
                           f"{vm.full_name} · {dept}/{task}",
                           "What changed in this version?", "Save next version")
        if not dlg.exec() or dlg.result_data is None:
            return
        try:
            path = versioning.save_version(
                vm.entity, dept, task, ".hip",
                comment=dlg.result_data["comment"],
                user=self.user_settings.get("login", ""))
        except EscaleError as exc:
            QMessageBox.warning(self, "Save version", str(exc))
            return
        vm.invalidate()
        version = versioning.get_latest_version(vm.entity, dept, task)
        self.toast(f"Saved {vstr(version, self.pvm.version_padding)} "
                   f"in {dept}/{task}")
        self.render()

    def publish(self) -> None:
        vm = self.entity
        if vm is None:
            self.toast("Pick an asset or shot first")
            return
        dept, task = self._ctx()
        products = list(core_products_for(vm.entity))
        dlg = SimplePrompt(self, "Publish", vm.full_name,
                           "Publish note (optional)", "Publish",
                           options=products, options_label="Product type")
        if not dlg.exec() or dlg.result_data is None:
            return
        ptype = dlg.result_data["value"]
        versions = vm.versions_for(dept, task)
        if not versions:
            QMessageBox.warning(
                self, "Publish",
                f"Nothing to publish: no versions in {dept}/{task} yet.")
            return
        try:
            info = core_do_publish(
                vm.entity, ptype, [versions[-1].path],
                comment=dlg.result_data["comment"],
                user=self.user_settings.get("login", ""))
        except EscaleError as exc:
            QMessageBox.warning(self, "Publish", str(exc))
            return
        vm.invalidate()
        self.toast(f"Published {ptype} {vstr(info.version)} → Export/{ptype}")
        self.render()

    def new_asset(self) -> None:
        dlg = CreateAssetDialog(self, self.pvm)
        if not dlg.exec() or dlg.result_data is None:
            return
        d = dlg.result_data
        variant = None
        if d["variant"]:
            variant = {"lod": int(d["variant"][0]), "geo": d["variant"][1:] or "A"}
        try:
            asset = Asset.create(self.pvm.project, d["category"], d["name"],
                                 variant=variant)
        except EscaleError as exc:
            QMessageBox.warning(self, "New asset", str(exc))
            return
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        vm = next((a for a in self.pvm.assets
                   if a.full_name == asset.full_name), None)
        self.toast(f"Created asset · {asset.full_name}")
        self.select_entity(vm)

    def new_shot(self) -> None:
        dlg = CreateShotDialog(self, self.pvm)
        if not dlg.exec() or dlg.result_data is None:
            return
        d = dlg.result_data
        try:
            shot = Shot.create(self.pvm.project, d["sequence"], d["shot"])
        except EscaleError as exc:
            QMessageBox.warning(self, "New shot", str(exc))
            return
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        vm = next((s for s in self.pvm.shots
                   if s.full_name == shot.full_name), None)
        self.toast(f"Created shot · {shot.full_name}")
        self.select_entity(vm)

    def new_project(self) -> None:
        default_root = str(Path(str(self.pvm.project.root)).parent)
        dlg = NewProjectDialog(self, default_root)
        if not dlg.exec() or dlg.result_data is None:
            return
        d = dlg.result_data
        root = Path(d["root"]) / d["name"]
        try:
            project = Project.create(root, d["name"], d["abbr"])
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "New project", str(exc))
            return
        core_user.update(last_project=str(root))
        self.pvm = ProjectVM(project)
        self.sidebar.pvm = self.pvm
        self.entity = None
        self.nav = {}
        self.sel = None
        self.toast(f"Scaffolded project · {d['name']} [{d['abbr']}]")
        self.sidebar.rebuild_tree()
        self.render()

    # -- settings / variables persistence -----------------------------------

    def save_settings(self, general: dict, naming: dict, user: dict) -> None:
        cfg = self.pvm.project.config
        cfg.setdefault("project", {})
        cfg["project"]["name"] = general["name"]
        cfg["project"]["abbreviation"] = general["abbr"].upper()
        self.pvm.project.name = general["name"]
        self.pvm.project.abbreviation = general["abbr"].upper()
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
        cfg["frame_padding"] = int(general["fpad"])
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
        self.user_settings.setdefault("preferences", {}).update(user["preferences"])
        core_user.save(self.user_settings)
        self.sidebar.set_user(self.user_settings.get("login", ""))

    def _settings_saved(self) -> None:
        self.pvm.reload()
        self.sidebar.pvm = self.pvm
        self.sidebar.rebuild_tree()
        self.render()

    _BUILTIN_TARGETS = {
        "PROJECT": ("project", "name"),
        "PROJECT_ABBR": ("project", "abbreviation"),
        "FPS": ("fps",),
        "COLORSPACE": ("colorspace",),
        "START_FRAME": ("start_frame",),
        "FRAME_PADDING": ("frame_padding",),
    }

    def save_variable(self, var, value: str, desc: str) -> None:
        cfg = self.pvm.project.config
        key = var.key
        if var.scope == "project":
            if key in self._BUILTIN_TARGETS:
                target = self._BUILTIN_TARGETS[key]
                if target[0] == "project":
                    cfg.setdefault("project", {})[target[1]] = value
                    setattr(self.pvm.project,
                            "name" if target[1] == "name" else "abbreviation", value)
                else:
                    coerced: object = value
                    try:
                        coerced = float(value) if "." in value else int(value)
                    except ValueError:
                        pass
                    cfg[target[0]] = coerced
            elif key in ("RES_W", "RES_H"):
                from escale.core.variables import project_resolution
                w, h = project_resolution(cfg)
                try:
                    if key == "RES_W":
                        w = int(value)
                    else:
                        h = int(value)
                except ValueError:
                    return
                cfg["resolution"] = [w, h]
            elif key == "VERSION_PADDING":
                try:
                    cfg.setdefault("versioning", {})["padding"] = int(value)
                except ValueError:
                    return
            elif key == "PROJECT_ROOT":
                return  # moving a project is not a variable edit
            else:
                cfg.setdefault("variables", {})[key] = {
                    "value": value, "desc": desc}
            self.pvm.project.save_config()
        elif var.scope == "user":
            if key == "USER":
                self.user_settings["login"] = value
                self.sidebar.set_user(value)
            elif key.endswith("_PATH"):
                dcc = key[:-5].lower()
                self.user_settings.setdefault("dcc", {})[dcc] = value
            else:
                self.user_settings.setdefault("variables", {})[key] = {
                    "value": value, "desc": desc}
            core_user.save(self.user_settings)

    def create_variable(self, key: str, value: str, desc: str, scope: str) -> None:
        if scope == "project":
            cfg = self.pvm.project.config
            cfg.setdefault("variables", {})[key] = {"value": value, "desc": desc}
            self.pvm.project.save_config()
        else:
            self.user_settings.setdefault("variables", {})[key] = {
                "value": value, "desc": desc}
            core_user.save(self.user_settings)
