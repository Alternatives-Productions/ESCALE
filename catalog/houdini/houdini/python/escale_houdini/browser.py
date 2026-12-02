"""The ESCALE Browser window — pick what the Importer node reads.

Three columns, left to right: the asset or shot (searchable, grouped by
category or sequence), its products, the versions of the chosen product. The
first two lines of the versions column are the *rules* — follow the PUBLISH
tag, follow the latest — and each version under them pins that exact one.

Qt only: no Houdini call in this file, so it also opens outside Houdini (the
tests do that). Inside Houdini the Qt that Houdini ships is used — PySide6
or PySide2, whichever it has — which is why this window is written on its
own instead of reusing ESCALE's (ESCALE's needs ``qtpy``, Houdini has none).
"""

from __future__ import annotations

from pathlib import Path

try:                                    # Houdini's own Qt, whatever its version
    from hutil.Qt import QtCore, QtGui, QtWidgets
except ImportError:                     # outside Houdini
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
    except ImportError:
        from PySide2 import QtCore, QtGui, QtWidgets

from . import library

Qt = QtCore.Qt
_ROLE = Qt.UserRole

BG, PANEL, PANEL2, LINE = "#1C1D21", "#222327", "#292A2F", "#34363C"
INK, MUTE, FAINT, RED, RED_HOVER, OK = (
    "#ECEDEF", "#A2A5AC", "#6E7178", "#E0252C", "#E9424E", "#5CBF6E")

_STYLE = f"""
#escaleBrowser {{ background: {BG}; }}
#escaleBrowser QLabel {{ color: {MUTE}; background: transparent; }}
#escaleBrowser QLabel#title {{ color: {INK}; font-size: 15px; font-weight: 600; }}
#escaleBrowser QLabel#eyebrow {{ color: {RED}; font-size: 10px; font-weight: 600; }}
#escaleBrowser QLabel#head {{ color: {FAINT}; font-size: 10px; font-weight: 600; }}
#escaleBrowser QLabel#summary {{ color: {INK}; }}
#escaleBrowser QLabel#thumb {{ background: {PANEL}; border: 1px solid {LINE};
    border-radius: 6px; color: {FAINT}; }}
#escaleBrowser QLineEdit, #escaleBrowser QComboBox {{ background: {PANEL};
    border: 1px solid {LINE}; border-radius: 6px; padding: 5px 9px; color: {INK}; }}
#escaleBrowser QLineEdit:focus {{ border-color: {RED}; }}
#escaleBrowser QTreeWidget, #escaleBrowser QListWidget {{ background: {PANEL};
    border: 1px solid {LINE}; border-radius: 6px; color: {INK}; outline: 0; }}
#escaleBrowser QTreeWidget::item, #escaleBrowser QListWidget::item {{ padding: 4px 6px; }}
#escaleBrowser QTreeWidget::item:selected, #escaleBrowser QListWidget::item:selected {{
    background: rgba(224,37,44,0.22); color: {INK}; }}
#escaleBrowser QTreeWidget::branch {{ background: {PANEL}; }}
#escaleBrowser QPushButton {{ background: {PANEL2}; border: 1px solid {LINE};
    border-radius: 6px; padding: 6px 14px; color: {INK}; }}
#escaleBrowser QPushButton:hover {{ border-color: {FAINT}; }}
#escaleBrowser QPushButton:checked {{ background: {PANEL}; border-color: {RED}; }}
#escaleBrowser QPushButton#primary {{ background: {RED}; border-color: {RED};
    color: white; font-weight: 600; }}
#escaleBrowser QPushButton#primary:hover {{ background: {RED_HOVER}; }}
#escaleBrowser QPushButton#primary:disabled {{ background: rgba(224,37,44,0.3);
    border-color: transparent; color: rgba(255,255,255,0.45); }}
"""

_RULE_TEXT = {
    library.RULE_PUBLISH: "Follow the PUBLISH tag",
    library.RULE_LATEST: "Follow the latest version",
}
THUMB_W, THUMB_H = 240, 135


def _label(text: str, name: str = "") -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(text)
    if name:
        label.setObjectName(name)
    return label


class Browser(QtWidgets.QDialog):
    """``on_pick({"project", "entity", "product", "rule"})`` is called when
    the artist presses Import (or double-clicks a version)."""

    def __init__(self, project, extensions=None, on_pick=None, current=None,
                 title="ESCALE Browser", parent=None):
        super().__init__(parent)
        self.setObjectName("escaleBrowser")
        self.setWindowTitle(title)
        self.setWindowFlags(self.windowFlags() | Qt.Tool)
        self.setStyleSheet(_STYLE)
        self.resize(980, 560)
        self.project = project
        self.extensions = extensions
        self.on_pick = on_pick
        self.kind = "asset"
        self._entity = None
        self._products = []
        self._build()
        self._restore(current or {})

    # -- layout -----------------------------------------------------------

    def _build(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        top = QtWidgets.QHBoxLayout()
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(_label("ESCALE IMPORTER", "eyebrow"))
        self.title = _label("", "title")
        titles.addWidget(self.title)
        top.addLayout(titles)
        top.addStretch(1)
        self.projects = QtWidgets.QComboBox()
        self.projects.setMinimumWidth(180)
        self._fill_projects()
        self.projects.currentIndexChanged.connect(self._project_changed)
        top.addWidget(self.projects)
        self.kind_buttons = {}
        for kind, text in (("asset", "Assets"), ("shot", "Shots")):
            button = QtWidgets.QPushButton(text)
            button.setCheckable(True)
            button.setChecked(kind == self.kind)
            button.clicked.connect(lambda _=False, k=kind: self.set_kind(k))
            self.kind_buttons[kind] = button
            top.addWidget(button)
        root.addLayout(top)

        columns = QtWidgets.QHBoxLayout()
        columns.setSpacing(10)

        left = QtWidgets.QVBoxLayout()
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search...")
        self.search.textChanged.connect(self._fill_entities)
        left.addWidget(self.search)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.currentItemChanged.connect(lambda *_: self._entity_changed())
        left.addWidget(self.tree, 1)
        columns.addLayout(left, 4)

        middle = QtWidgets.QVBoxLayout()
        middle.addWidget(_label("PRODUCT", "head"))
        self.product_list = QtWidgets.QListWidget()
        self.product_list.currentRowChanged.connect(lambda *_: self._product_changed())
        middle.addWidget(self.product_list, 1)
        columns.addLayout(middle, 3)

        right = QtWidgets.QVBoxLayout()
        right.addWidget(_label("VERSION", "head"))
        self.version_list = QtWidgets.QListWidget()
        self.version_list.currentRowChanged.connect(lambda *_: self._version_changed())
        self.version_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.version_list.setTextElideMode(Qt.ElideRight)
        self.version_list.itemDoubleClicked.connect(lambda *_: self.accept_pick())
        right.addWidget(self.version_list, 1)
        columns.addLayout(right, 4)

        side = QtWidgets.QVBoxLayout()
        self.thumb = _label("no preview", "thumb")
        self.thumb.setFixedSize(THUMB_W, THUMB_H)
        self.thumb.setAlignment(Qt.AlignCenter)
        side.addWidget(self.thumb)
        self.details = _label("")
        self.details.setWordWrap(True)
        self.details.setFixedWidth(THUMB_W)
        self.details.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        side.addWidget(self.details, 1)
        columns.addLayout(side, 0)
        root.addLayout(columns, 1)

        bottom = QtWidgets.QHBoxLayout()
        self.summary = _label("Pick an asset, a product and a version", "summary")
        bottom.addWidget(self.summary, 1)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        self.ok = QtWidgets.QPushButton("Import")
        self.ok.setObjectName("primary")
        self.ok.setDefault(True)
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept_pick)
        bottom.addWidget(self.ok)
        root.addLayout(bottom)

    # -- project ------------------------------------------------------------

    def _fill_projects(self) -> None:
        self.projects.blockSignals(True)
        self.projects.clear()
        here = str(self.project.root)
        self.projects.addItem(self.project.name or Path(here).name, here)
        for name, path in library.recent_projects():
            if Path(path) != Path(here):
                self.projects.addItem(name, path)
        self.projects.blockSignals(False)
        self.projects.setVisible(self.projects.count() > 1)

    def _project_changed(self) -> None:
        path = self.projects.currentData()
        try:
            project = library.Project.load(path)
        except Exception:
            self.summary.setText(f"Not an ESCALE project any more: {path}")
            return
        self.project = project
        self._fill_entities()

    # -- column 1: assets / shots -------------------------------------------

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        for name, button in self.kind_buttons.items():
            button.setChecked(name == kind)
        self._fill_entities()

    def _fill_entities(self, *_args, select: str = "") -> None:
        self.title.setText(self.project.name or Path(str(self.project.root)).name)
        needle = self.search.text().strip().lower()
        keep = select or (library.entity_id(self._entity) if self._entity else "")
        self.tree.blockSignals(True)
        self.tree.clear()
        chosen = None
        folders: dict = {}
        for group, members in library.entities(self.project, self.kind):
            shown = [e for e in members
                     if not needle or needle in e.full_name.lower()
                     or needle in str(group).lower()]
            if not shown:
                continue
            parent = self._folder_item(str(group), len(shown), folders)
            for entity in shown:
                item = QtWidgets.QTreeWidgetItem([entity.full_name])
                item.setData(0, _ROLE, entity)
                parent.addChild(item)
                if library.entity_id(entity) == keep:
                    chosen = item
        self.tree.blockSignals(False)
        if self.tree.topLevelItemCount() == 0:
            empty = QtWidgets.QTreeWidgetItem(
                ["Nothing matches" if needle else f"No {self.kind} in this project"])
            empty.setFlags(Qt.NoItemFlags)
            self.tree.addTopLevelItem(empty)
        if chosen is not None:
            self.tree.setCurrentItem(chosen)
        self._entity_changed()

    def _folder_item(self, group: str, count: int, folders: dict):
        """The tree item of a group. A group that is a path
        (``LOOKDEV/Stylized``, the nested asset folders of a Prism project)
        is a folder inside a folder; *folders* remembers the ones made."""
        parent, path = None, ""
        parts = [p for p in group.split("/") if p] or [group or "Assets"]
        for i, part in enumerate(parts):
            path = f"{path}/{part}" if path else part
            item = folders.get(path)
            if item is None:
                last = i == len(parts) - 1
                item = QtWidgets.QTreeWidgetItem([f"{part}  ({count})" if last else part])
                item.setFlags(Qt.ItemIsEnabled)
                item.setForeground(0, QtGui.QBrush(QtGui.QColor(MUTE)))
                if parent is None:
                    self.tree.addTopLevelItem(item)
                else:
                    parent.addChild(item)
                item.setExpanded(True)
                folders[path] = item
            parent = item
        return parent

    def _entity_changed(self) -> None:
        item = self.tree.currentItem()
        entity = item.data(0, _ROLE) if item is not None else None
        self._entity = entity
        self._show_thumb(entity)
        self._fill_products()

    def _show_thumb(self, entity) -> None:
        pixmap = None
        if entity is not None:
            try:
                thumb = entity.thumbnail()
            except Exception:
                thumb = None
            if thumb is not None:
                pixmap = QtGui.QPixmap(str(thumb))
                if pixmap.isNull():
                    pixmap = None
        if pixmap is None:
            self.thumb.setPixmap(QtGui.QPixmap())
            self.thumb.setText("no preview")
            return
        self.thumb.setPixmap(pixmap.scaled(
            THUMB_W - 2, THUMB_H - 2, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    # -- column 2: products -------------------------------------------------

    def _fill_products(self, select: str = "") -> None:
        current = self.product_list.currentItem()
        keep = select or (current.text() if current is not None else "")
        self._products = []
        if self._entity is not None:
            try:
                self._products = library.products(self._entity, self.extensions)
            except Exception as exc:
                self.summary.setText(f"Cannot read the publishes: {exc}")
        self.product_list.blockSignals(True)
        self.product_list.clear()
        for name, _infos in self._products:
            self.product_list.addItem(name)
        if self._entity is not None and not self._products:
            item = QtWidgets.QListWidgetItem("No publish this node can read")
            item.setFlags(Qt.NoItemFlags)
            self.product_list.addItem(item)
        self.product_list.blockSignals(False)
        names = [name for name, _ in self._products]
        if names:
            self.product_list.setCurrentRow(names.index(keep) if keep in names else 0)
        self._product_changed()

    def _infos(self) -> list:
        row = self.product_list.currentRow()
        return self._products[row][1] if 0 <= row < len(self._products) else []

    # -- column 3: rules and versions ----------------------------------------

    def _product_changed(self, select: str = "") -> None:
        current = self.version_list.currentItem()
        keep = select or (current.data(_ROLE) if current is not None else "")
        infos = self._infos()
        self.version_list.blockSignals(True)
        self.version_list.clear()
        if infos:
            tagged = [p for p in infos if p.published]
            targets = {
                library.RULE_PUBLISH: (tagged[0].version.text if tagged
                                       else f"{infos[0].version.text}, no tag yet"),
                library.RULE_LATEST: infos[0].version.text,
            }
            for rule in library.RULES:
                item = QtWidgets.QListWidgetItem(f"{_RULE_TEXT[rule]}   ({targets[rule]})")
                item.setData(_ROLE, rule)
                self.version_list.addItem(item)
            for info in infos:
                text = info.version.text + ("  PUBLISH" if info.published else "")
                text += f"    {info.date:%Y-%m-%d}"
                if info.user:
                    text += f"    {info.user}"
                item = QtWidgets.QListWidgetItem(text)
                item.setData(_ROLE, info.version.text)
                if info.published:
                    item.setForeground(QtGui.QBrush(QtGui.QColor(OK)))
                self.version_list.addItem(item)
        self.version_list.blockSignals(False)
        if infos:
            rows = [self.version_list.item(i).data(_ROLE)
                    for i in range(self.version_list.count())]
            self.version_list.setCurrentRow(rows.index(keep) if keep in rows else 0)
        self._version_changed()

    def pick(self):
        """The current choice, or ``None`` while it is incomplete."""
        item = self.version_list.currentItem()
        product = self.product_list.currentItem()
        if self._entity is None or item is None or product is None or not self._infos():
            return None
        return {"project": self.project,
                "entity": library.entity_id(self._entity),
                "product": product.text(),
                "rule": item.data(_ROLE)}

    def _version_changed(self) -> None:
        pick = self.pick()
        self.ok.setEnabled(pick is not None)
        if pick is None:
            self.details.setText("")
            self.summary.setText("Pick an asset, a product and a version")
            return
        try:
            info, note = library.pick_publish(self._entity, pick["product"], pick["rule"])
            path = library.pick_file(info, self.extensions or
                                     library.SOP_EXTENSIONS + library.LOP_EXTENSIONS)
        except library.LibraryError as exc:
            self.ok.setEnabled(False)
            self.details.setText("")
            self.summary.setText(str(exc))
            return
        lines = [f"{info.version.text}" + ("  -  PUBLISH" if info.published else ""),
                 f"{info.date:%Y-%m-%d %H:%M}" + (f"  -  {info.user}" if info.user else "")]
        if info.comment:
            lines.append(info.comment)
        if note:
            lines.append(note)
        sequence = library.sequence_of(path, info.files)
        if sequence:
            lines.append(f"{sequence['count']} frames, "
                         f"{sequence['first']}-{sequence['last']}")
        self.details.setText("\n".join(lines))
        self.summary.setText(sequence["name"] if sequence else path.name)

    # -- in and out -----------------------------------------------------------

    def _restore(self, current: dict) -> None:
        """Reopen on what the node already reads."""
        ident = str(current.get("entity") or "")
        if ident:
            try:
                entity = library.entity_from_id(self.project, ident)
                self.kind = library.kind_of(entity)
                for name, button in self.kind_buttons.items():
                    button.setChecked(name == self.kind)
            except library.LibraryError:
                ident = ""
        self._fill_entities(select=ident)
        if ident and self._entity is not None:
            self._fill_products(select=str(current.get("product") or ""))
            self._product_changed(select=str(current.get("rule") or ""))

    def accept_pick(self) -> None:
        pick = self.pick()
        if pick is None or not self.ok.isEnabled():
            return
        self.accept()
        if self.on_pick is not None:
            self.on_pick(pick)
