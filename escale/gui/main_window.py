"""ESCALE main window — design_handoff v01 (page-based: Production / Media / Export)."""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import Qt, QUrl
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import (
    QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMessageBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from escale.core import Project, is_asset, products_for, publish, save_version
from escale.core.exceptions import OpenPipelineError
from escale.gui import settings
from escale.gui.chrome import StatusBar, Toolbar
from escale.gui.dialogs.create_asset import CreateAssetDialog
from escale.gui.dialogs.create_shot import CreateShotDialog
from escale.gui.dialogs.new_project import NewProjectDialog
from escale.gui.production_page import ProductionPage
from escale.gui.sidebar_nav import Sidebar
from escale.gui.theme import Palette
from escale.gui.ui_helpers import eyebrow


class _Placeholder(QWidget):
    """Styled stand-in for the Media / Export pages (v02)."""

    def __init__(self, title: str, blurb: str):
        super().__init__()
        self.setStyleSheet(f"background: {Palette.BG};")
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 20)
        head = QHBoxLayout()
        head.addWidget(eyebrow(title))
        head.addStretch(1)
        v.addLayout(head)
        v.addStretch(1)
        box = QVBoxLayout()
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark = QLabel()
        mark.setFixedSize(50, 50)
        mark.setStyleSheet(f"border: 1px dashed {Palette.HAIR2}; border-radius: 13px;")
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        msg = QLabel(blurb)
        msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        msg.setWordWrap(True)
        msg.setStyleSheet(f"color: {Palette.FAINT}; font-size: 13px;")
        box.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addSpacing(14)
        box.addWidget(msg)
        v.addLayout(box)
        v.addStretch(2)


class MainWindow(QMainWindow):
    def __init__(self, project: Project | None = None):
        super().__init__()
        self.project = None
        self.selected = None
        self.setWindowTitle("ESCALE")
        self.resize(1480, 900)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.toolbar = Toolbar()
        root.addWidget(self.toolbar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.sidebar = Sidebar()
        self.stack = QStackedWidget()
        self.production = ProductionPage()
        self.media = _Placeholder("Media · renders & 2D outputs",
                                  "The Media page (render / playblast / movie gallery)\narrives next. Select an entity — its media will appear here.")
        self.export = _Placeholder("Export · published products",
                                  "The Export page (published USD / ABC / EXR / TEX / MOV\nproducts) arrives next.")
        self.stack.addWidget(self.production)
        self.stack.addWidget(self.media)
        self.stack.addWidget(self.export)
        body.addWidget(self.sidebar)
        body.addWidget(self.stack, 1)
        bodyw = QWidget()
        bodyw.setLayout(body)
        root.addWidget(bodyw, 1)

        self.status = StatusBar()
        root.addWidget(self.status)
        self.setCentralWidget(central)

        # wiring
        self.toolbar.pageChanged.connect(self._on_page)
        self.toolbar.newAsset.connect(self.create_asset)
        self.toolbar.newShot.connect(self.create_shot)
        self.toolbar.openProject.connect(self.open_project_dialog)
        self.toolbar.refresh.connect(self.refresh)
        self.sidebar.entitySelected.connect(self.select_entity)
        self.production.saveVersionRequested.connect(self._save_version)
        self.production.openPath.connect(self._open_path)
        self.production.publishRequested.connect(self._publish)

        if project is not None:
            self.set_project(project)

    # ---- pages ----
    def _on_page(self, pid):
        self.stack.setCurrentIndex({"production": 0, "media": 1, "export": 2}.get(pid, 0))

    # ---- project ----
    def set_project(self, project):
        self.project = project
        self.setWindowTitle(f"ESCALE — {project.name}  [{project.abbreviation}]")
        self.toolbar.set_project(project)
        self.sidebar.set_project(project)
        self._update_status()
        settings.set_last_project(str(project.root))
        settings.add_recent_project(str(project.root))
        # auto-select first entity
        assets = project.list_assets()
        shots = project.list_shots()
        first = assets[0] if assets else (shots[0] if shots else None)
        if first:
            self.select_entity(first)
        else:
            self.production.show_entity(None)

    def open_project(self, root):
        try:
            project = Project.load(Path(root))
        except OpenPipelineError as exc:
            QMessageBox.warning(self, "Open Project", f"Could not open project:\n{exc}")
            return
        self.set_project(project)

    def open_project_dialog(self):
        start = settings.last_project() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Open ESCALE project", start)
        if chosen:
            self.open_project(chosen)

    # ---- selection ----
    def select_entity(self, entity):
        self.selected = entity
        self.sidebar.set_selected(entity)
        self.production.show_entity(entity)

    def refresh(self):
        if not self.project:
            return
        self.sidebar.set_project(self.project)
        if self.selected:
            self.sidebar.set_selected(self.selected)
            self.production.refresh()
        self._update_status()

    # ---- create ----
    def create_asset(self):
        if not self._require():
            return
        dlg = CreateAssetDialog(self.project, self)
        if dlg.exec() and dlg.asset:
            self.refresh()
            self.select_entity(dlg.asset)

    def create_shot(self):
        if not self._require():
            return
        dlg = CreateShotDialog(self.project, self)
        if dlg.exec() and dlg.shot:
            self.refresh()
            self.select_entity(dlg.shot)

    # ---- actions ----
    def _save_version(self, entity, dept, task):
        if not (entity and dept and task):
            return
        comment, ok = QInputDialog.getText(self, "Save Version",
                                           f"Comment for the next version of\n{entity.full_name} · {dept}/{task}:")
        if not ok:
            return
        try:
            path = save_version(entity, dept, task, ".hip", comment=comment, user=settings.user_name())
        except OpenPipelineError as exc:
            QMessageBox.warning(self, "Save Version", str(exc))
            return
        self.production.refresh()
        self.status.set_project(self.project, *self._counts(), settings.user_name())

    def _publish(self, entity, dept, task):
        if not entity:
            return
        products = products_for(entity)
        keys = list(products.keys())
        choice, ok = QInputDialog.getItem(self, "Publish", "Product type:", keys, 0, False)
        if not ok or not choice:
            return
        files, _ = QFileDialog.getOpenFileNames(self, f"Files to publish as {choice}", str(entity.path))
        if not files:
            return
        comment, _ = QInputDialog.getText(self, "Publish", "Comment (optional):")
        try:
            info = publish(entity, choice, [Path(f) for f in files], comment=comment or "")
        except OpenPipelineError as exc:
            QMessageBox.warning(self, "Publish", str(exc))
            return
        QMessageBox.information(self, "Publish", f"Published {choice} v{info.version:04d}\n→ {info.path}")

    def _open_path(self, path):
        if not path:
            return
        p = Path(path)
        if not p.exists():
            QMessageBox.information(self, "Open", f"Path does not exist yet:\n{p}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    # ---- helpers ----
    def _counts(self):
        if not self.project:
            return 0, 0
        return len(self.project.list_assets()), len(self.project.list_shots())

    def _update_status(self):
        self.status.set_project(self.project, *self._counts(), settings.user_name())

    def _require(self):
        if self.project is None:
            QMessageBox.information(self, "No project", "Open or create a project first.")
            return False
        return True
