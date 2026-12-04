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
    "#ECEDEF", "#A2A5AC", "#8E9199", "#E0252C", "#E9424E", "#7DB58B")

def ui_scale() -> float:
    """How much larger than one-to-one the window must be drawn. Houdini
    scales its own interface (a 4K screen, the *Global UI Scale* preference)
    and does **not** let Qt do it: a window sized in plain pixels comes out
    tiny there. Houdini's own factor is used when it can be asked, else the
    screen's; never less than 1."""
    factors = [1.0]
    try:
        import hou
        factors.append(float(hou.ui.globalScaleFactor()))
    except Exception:                   # outside Houdini, or no interface
        pass
    try:
        screen = QtWidgets.QApplication.primaryScreen()
        factors.append(float(screen.logicalDotsPerInch()) / 96.0)
    except Exception:
        pass
    return max(1.0, min(max(factors), 4.0))


def stylesheet(scale: float = 1.0) -> str:
    """The window's style, every size it names following *scale*. The plain
    text keeps the size of the application it opens in (Houdini's own)."""
    def px(n: int) -> int:
        return max(1, int(round(n * scale)))

    return f"""
#escaleBrowser {{ background: {BG}; }}
#escaleBrowser QLabel {{ color: {MUTE}; background: transparent; }}
#escaleBrowser QLabel#title {{ color: {INK}; font-size: {px(15)}px; font-weight: 600; }}
#escaleBrowser QLabel#eyebrow {{ color: {RED}; font-size: {px(10)}px; font-weight: 600; }}
#escaleBrowser QLabel#head {{ color: {FAINT}; font-size: {px(10)}px; font-weight: 600; }}
#escaleBrowser QLabel#summary {{ color: {INK}; }}
#escaleBrowser QLabel#thumb {{ background: {PANEL}; border: 1px solid {LINE};
    border-radius: {px(6)}px; color: {FAINT}; }}
#escaleBrowser QLineEdit, #escaleBrowser QComboBox {{ background: {PANEL};
    border: 1px solid {LINE}; border-radius: {px(6)}px; padding: {px(5)}px {px(9)}px; color: {INK}; }}
#escaleBrowser QLineEdit:focus {{ border-color: {RED}; }}
#escaleBrowser QTreeWidget, #escaleBrowser QListWidget {{ background: {PANEL};
    border: 1px solid {LINE}; border-radius: {px(6)}px; color: {INK}; outline: 0; }}
#escaleBrowser QTreeWidget::item, #escaleBrowser QListWidget::item {{ padding: {px(4)}px {px(6)}px; }}
#escaleBrowser QTreeWidget::item:selected, #escaleBrowser QListWidget::item:selected {{
    background: rgba(255,255,255,0.11); color: {INK}; }}
#escaleBrowser QTreeWidget::branch {{ background: {PANEL}; }}
#escaleBrowser QPushButton {{ background: {PANEL2}; border: 1px solid {LINE};
    border-radius: {px(6)}px; padding: {px(6)}px {px(14)}px; color: {INK}; }}
#escaleBrowser QPushButton:hover {{ border-color: {FAINT}; }}
#escaleBrowser QPushButton:checked {{ background: #34353B; border-color: {MUTE}; }}
#escaleBrowser QPushButton#primary {{ background: {RED}; border-color: {RED};
    color: white; font-weight: 600; }}
#escaleBrowser QPushButton#primary:hover {{ background: {RED_HOVER}; }}
#escaleBrowser QPushButton#primary:disabled {{ background: rgba(224,37,44,0.3);
    border-color: transparent; color: rgba(255,255,255,0.45); }}
"""


BASE_SIZE = (1100, 660)        # the window at scale 1, before the screen has its say
SCREEN_MIN = (0.58, 0.62)      # … never less than this share of the screen
SCREEN_MAX = (0.92, 0.90)      # … and never more


def window_size(scale: float, available=None) -> tuple[int, int]:
    """The size the window opens at: its base size at the interface's
    scale, at least a good half of the screen (so it is usable even when the
    scale could not be read), never larger than the screen."""
    w, h = BASE_SIZE[0] * scale, BASE_SIZE[1] * scale
    if available is not None and available[0] > 0 and available[1] > 0:
        w = min(max(w, available[0] * SCREEN_MIN[0]), available[0] * SCREEN_MAX[0])
        h = min(max(h, available[1] * SCREEN_MIN[1]), available[1] * SCREEN_MAX[1])
    return int(w), int(h)


_last_size = None              # what the artist resized it to, for the session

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
        self.scale = ui_scale()
        self.setStyleSheet(stylesheet(self.scale))
        self.setSizeGripEnabled(True)
        self._thumb_size = (self._px(THUMB_W), self._px(THUMB_H))
        self.project = project
        self.extensions = extensions
        self.on_pick = on_pick
        self.kind = "asset"
        self._entity = None
        self._products = []
        self._build()
        self._restore(current or {})
        self._place()

    # -- size ---------------------------------------------------------------

    def _px(self, n: int) -> int:
        return max(1, int(round(n * self.scale)))

    def _screen_rect(self):
        """The usable area of the screen the window opens on (the parent's)."""
        try:
            parent = self.parentWidget()
            screen = parent.screen() if parent is not None else None
            screen = screen or QtWidgets.QApplication.primaryScreen()
            return screen.availableGeometry()
        except Exception:
            return None

    def _place(self) -> None:
        """Open at a readable size, in the middle of the screen."""
        rect = self._screen_rect()
        available = (rect.width(), rect.height()) if rect is not None else None
        w, h = _last_size or window_size(self.scale, available)
        if available is not None:
            w, h = min(w, available[0]), min(h, available[1])
        self.setMinimumSize(min(self._px(760), w), min(self._px(460), h))
        self.resize(w, h)
        if rect is not None:
            self.move(rect.x() + (rect.width() - w) // 2, rect.y() + (rect.height() - h) // 2)

    def done(self, result) -> None:
        global _last_size
        _last_size = (self.width(), self.height())      # kept while Houdini runs
        super().done(result)

    # -- layout -----------------------------------------------------------

    def _build(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(self._px(16), self._px(14), self._px(16), self._px(14))
        root.setSpacing(self._px(10))

        top = QtWidgets.QHBoxLayout()
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(_label("ESCALE IMPORTER", "eyebrow"))
        self.title = _label("", "title")
        titles.addWidget(self.title)
        top.addLayout(titles)
        top.addStretch(1)
        self.projects = QtWidgets.QComboBox()
        self.projects.setMinimumWidth(self._px(180))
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
        columns.setSpacing(self._px(10))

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
        self.thumb.setFixedSize(*self._thumb_size)
        self.thumb.setAlignment(Qt.AlignCenter)
        side.addWidget(self.thumb)
        self.details = _label("")
        self.details.setWordWrap(True)
        self.details.setFixedWidth(self._thumb_size[0])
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
            self._thumb_size[0] - 2, self._thumb_size[1] - 2, Qt.KeepAspectRatio,
            Qt.SmoothTransformation))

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
