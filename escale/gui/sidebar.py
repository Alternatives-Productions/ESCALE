"""Sidebar — project button, page nav, asset/shot folder trees, user row
(with the plug button that opens the plugin popover, and the settings gear)."""

from __future__ import annotations

from qtpy.QtCore import QSize, Qt, Signal
from qtpy.QtGui import QPixmap, QTransform
from qtpy.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.gui import icons, theme
from escale.gui.widgets import edge, Avatar, ElidedLabel, IconButton, clear_layout, label

# (page id, icon, label). Plugin pages slot in between HEAD and TAIL.
PAGES_HEAD = [
    ("production", "home", "Production"),
    ("export", "box", "Export"),
    ("media", "film", "Media"),
]
# The Protocol page is hidden for now (decided 2026-11-29): its code stays,
# turn this to True to bring its button and page back.
SHOW_PROTOCOL = False

PAGES_TAIL = ([("protocol", "book", "Protocol")] if SHOW_PROTOCOL else []) + [
    ("plugins", "plug", "Plugins"),
]


class NavItem(QPushButton):
    def __init__(self, icon_name: str, text: str, parent=None):
        super().__init__(text, parent)
        self._icon_name = icon_name
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_on(False)

    def set_on(self, on: bool) -> None:
        self.setIcon(icons.icon(self._icon_name, theme.ACCENT if on else theme.MUTE, 17))
        self.setIconSize(QSize(17, 17))
        self.setStyleSheet(
            f"QPushButton {{ background: {theme.SELECT if on else 'transparent'};"
            f"color: {theme.INK if on else theme.MUTE}; border: none; border-radius: 8px;"
            f"padding: 7px 10px; font-weight: 600; text-align: left; }}"
            f"QPushButton:hover {{ background: "
            f"{theme.SELECT if on else theme.HOVER}; color: {theme.INK}; }}"
        )


class FolderRow(QWidget):
    """Tree row (.frow): chevron, tinted icon, label, count."""

    clicked = Signal()
    toggled = Signal()
    menu_requested = Signal(object)      # right-click: the screen position

    def __init__(self, text: str, hue: str | None = None, count: int | None = None,
                 depth: int = 0, leaf: bool = False, open_: bool = False,
                 mono: bool = False, kind: str = "asset", parent=None):
        super().__init__(parent)
        self._leaf = leaf
        self._open = open_
        self._hue = hue
        self._kind = kind
        self._on = False
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(30)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10 + depth * 16, 0, 8, 0)
        lay.setSpacing(6)
        self._chev = QLabel()
        self._chev.setFixedSize(16, 16)
        self._chev.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._chev)
        self._ico = QLabel()
        self._ico.setFixedSize(16, 16)
        self._ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._ico)
        self._label = ElidedLabel(text)       # a long name shortens, the count stays in view
        if mono:
            self._label.setStyleSheet(
                f'font-family: "{theme.MONO}"; font-size: 12.5px;')
        else:
            self._label.setStyleSheet("font-size: 13px;")
        lay.addWidget(self._label, 1)
        if count is not None:
            lay.addWidget(label(str(count), "faint small"))
        self._sync()

    def set_on(self, on: bool) -> None:
        self._on = on
        self._sync()

    def set_open(self, open_: bool) -> None:
        self._open = open_
        self._sync()

    def _sync(self) -> None:
        if self._leaf:
            self._chev.clear()
            icon_name = {"shot": "clap", "note": "file"}.get(self._kind, "cube")
        else:
            chev = icons.icon_pixmap("chev", theme.FAINT, 12)
            if self._open:
                chev = chev.transformed(QTransform().rotate(90))
            self._chev.setPixmap(chev)
            icon_name = "folderOpen" if self._open else "folder"
        color = theme.ACCENT if self._on else (self._hue or theme.FAINT)   # the selection mark
        self._ico.setPixmap(icons.icon_pixmap(icon_name, color, 15))
        text_color = theme.INK if self._on else theme.MUTE
        bg = theme.SELECT if self._on else "transparent"
        self.setStyleSheet(
            f"FolderRow {{ background: {bg}; border-radius: 7px; }}"
            + ("" if self._on else f"FolderRow:hover {{ background: {theme.HOVER}; }}"))
        self._label.setStyleSheet(
            self._label.styleSheet().split("color:")[0]
            + f"color: {text_color};")

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        if event.button() == Qt.MouseButton.RightButton:
            try:
                pos = event.globalPosition().toPoint()
            except AttributeError:  # pragma: no cover - Qt5 bindings
                pos = event.globalPos()
            self.menu_requested.emit(pos)
            return
        if self._leaf:
            self.clicked.emit()
        else:
            self._open = not self._open
            self._sync()
            self.toggled.emit()


class SectionTitle(QWidget):
    toggled = Signal()

    def __init__(self, text: str, count: int, open_: bool = True, parent=None):
        super().__init__(parent)
        self._open = open_
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 10, 6, 6)
        lay.setSpacing(6)
        self._chev = QLabel()
        lay.addWidget(self._chev)
        lay.addWidget(label(text.upper(), "sec-title"))
        lay.addStretch(1)
        lay.addWidget(label(str(count), "faint small"))
        self._sync()

    def is_open(self) -> bool:
        return self._open

    def _sync(self) -> None:
        chev = icons.icon_pixmap("chev", theme.FAINT, 11)
        if self._open:
            chev = chev.transformed(QTransform().rotate(90))
        self._chev.setPixmap(chev)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        self._open = not self._open
        self._sync()
        self.toggled.emit()


class Sidebar(QWidget):
    """248px column: project, nav, trees, user + plug and settings buttons."""

    page_selected = Signal(str)
    entity_selected = Signal(object)
    folder_menu = Signal(str, object)    # right-click on an asset folder: its path, where
    new_project = Signal()
    settings_clicked = Signal()
    plugins_clicked = Signal()

    def __init__(self, pvm, user_login: str, parent=None):
        super().__init__(parent)
        self.pvm = pvm
        self.page = "production"
        self.selected = None
        self._open_cats = {c["code"]: c["code"] == "char" for c in pvm.categories}
        self._open_seqs: dict[str, bool] = {}
        self._sections = {"assets": True, "shots": True}

        self.setFixedWidth(theme.SIDEBAR_W)       # the main window's grip changes it
        self.setStyleSheet(f"Sidebar {{ background: {theme.SIDE}; }}")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # -- project button
        proj = QPushButton()
        proj.setMinimumHeight(56)
        proj.setCursor(Qt.CursorShape.PointingHandCursor)
        proj.clicked.connect(self.new_project.emit)
        proj.setStyleSheet(
            "QPushButton { background: transparent; border: none;"
            "border-radius: 10px; text-align: left; }"
            f"QPushButton:hover {{ background: {theme.HOVER}; }}")
        pl = QHBoxLayout(proj)
        pl.setContentsMargins(10, 8, 10, 8)
        pl.setSpacing(10)
        logo = QLabel()
        picture = pvm.project_image()         # a Prism project's project.jpg, when it has one
        pm = QPixmap(str(picture)) if picture else QPixmap()
        if pm.isNull():
            pm = QPixmap(str(theme.ASSETS_DIR / "logo.png"))
        if not pm.isNull():
            logo.setPixmap(pm.scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation))
        logo.setFixedSize(30, 30)
        pl.addWidget(logo)
        txt = QVBoxLayout()
        txt.setSpacing(0)
        name = label(pvm.name)
        name.setStyleSheet("font-weight: 800; font-size: 15px;")
        txt.addWidget(name)
        sub = ElidedLabel(pvm.subtitle(), "dim")
        proj.setToolTip(pvm.subtitle_full())
        sub.setStyleSheet(f"color: {theme.MUTE}; font-size: 11.5px;")
        txt.addWidget(sub)
        pl.addLayout(txt, 1)
        chev = QLabel()
        chev.setPixmap(icons.icon_pixmap("chev", theme.FAINT, 14)
                       .transformed(QTransform().rotate(90)))
        pl.addWidget(chev)
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(12, 12, 12, 6)
        wl.addWidget(proj)
        outer.addWidget(wrap)

        # -- page nav
        nav_wrap = QWidget()
        edge(nav_wrap, "bottom")
        self._nav = QVBoxLayout(nav_wrap)
        self._nav.setContentsMargins(12, 6, 12, 10)
        self._nav.setSpacing(2)
        self._nav_items: dict[str, NavItem] = {}
        self._plugin_pages: list[tuple[str, str, str]] = []
        self._build_nav()
        outer.addWidget(nav_wrap)

        # -- trees
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tree_host = QWidget()
        self._tree = QVBoxLayout(tree_host)
        self._tree.setContentsMargins(8, 0, 8, 12)
        self._tree.setSpacing(1)
        scroll.setWidget(tree_host)
        outer.addWidget(scroll, 1)

        # -- user row
        user_wrap = QWidget()
        edge(user_wrap, "top")
        ul = QHBoxLayout(user_wrap)
        ul.setContentsMargins(16, 12, 12, 12)
        ul.setSpacing(10)
        ul.addWidget(Avatar(user_login, 28))
        self._user_label = label(user_login)
        self._user_label.setStyleSheet("font-weight: 600; font-size: 13px;")
        ul.addWidget(self._user_label, 1)
        self.plug = IconButton("plug", 16)
        self.plug.setToolTip("Plugins — what is on, switch, open the plugin settings")
        self.plug.clicked.connect(self.plugins_clicked.emit)
        ul.addWidget(self.plug)
        self.gear = IconButton("gear", 16)
        self.gear.clicked.connect(self.settings_clicked.emit)
        ul.addWidget(self.gear)
        outer.addWidget(user_wrap)

        self.rebuild_tree()
        self.set_page("production")

    # -- nav ---------------------------------------------------------------

    def _build_nav(self) -> None:
        clear_layout(self._nav)
        self._nav_items = {}
        # Production / Export / Media are tabs in the top bar; this list is
        # the plugins' pages, then the plugin manager
        self._nav.addWidget(label("PLUGINS", "sec-title"))
        for pid, icon_name, text in self._plugin_pages + PAGES_TAIL:
            item = NavItem(icon_name, text)
            item.clicked.connect(lambda _=False, p=pid: self.page_selected.emit(p))
            self._nav_items[pid] = item
            self._nav.addWidget(item)

    def set_plugin_pages(self, pages: list[tuple[str, str, str]]) -> None:
        """Rebuild the nav with these (id, icon, label) plugin entries."""
        self._plugin_pages = list(pages)
        self._build_nav()
        self.set_page(self.page)

    # -- state -------------------------------------------------------------

    def set_page(self, page: str) -> None:
        self.page = page
        for pid, item in self._nav_items.items():
            item.set_on(pid == page)
        self.gear.set_on(page == "settings")

    def set_user(self, login: str) -> None:
        self._user_label.setText(login)

    def set_selected(self, entity_vm) -> None:
        self.selected = entity_vm
        if entity_vm is not None:
            if entity_vm.kind == "asset":
                path = ""                   # open every folder above the asset
                for part in str(getattr(entity_vm, "folder", entity_vm.category) or "").split("/"):
                    path = f"{path}/{part}" if path else part
                    self._open_cats[path] = True
            else:
                self._open_seqs[entity_vm.sequence] = True
        self.rebuild_tree()

    # -- tree --------------------------------------------------------------

    def rebuild_tree(self) -> None:
        clear_layout(self._tree)
        pvm = self.pvm
        sel_id = self.selected.id if self.selected else None

        sec = SectionTitle("Assets", len(pvm.assets), self._sections["assets"])
        sec.toggled.connect(lambda: self._toggle_section("assets"))
        self._tree.addWidget(sec)
        if self._sections["assets"]:
            self._add_asset_folder(pvm.asset_tree(), -1, sel_id)

        sec2 = SectionTitle("Shots", len(pvm.shots), self._sections["shots"])
        sec2.toggled.connect(lambda: self._toggle_section("shots"))
        self._tree.addWidget(sec2)
        if self._sections["shots"]:
            for seq in pvm.sequences:
                items = pvm.shots_in(seq["code"])
                open_ = self._open_seqs.get(seq["code"], False)
                row = FolderRow(seq["code"], hue=theme.SHOT_HUE, count=len(items),
                                open_=open_, mono=True)
                row.toggled.connect(lambda s=seq["code"]: self._toggle_seq(s))
                self._tree.addWidget(row)
                if open_ and seq["label"]:
                    hint = label(seq["label"], "faint small")
                    hint.setContentsMargins(48, 0, 8, 4)
                    self._tree.addWidget(hint)
                if open_:
                    for vm in items:
                        leaf = FolderRow(vm.name, depth=1, leaf=True, mono=True,
                                         kind="shot",
                                         hue=theme.SHOT_HUE if vm.id == sel_id else None)
                        leaf.set_on(vm.id == sel_id)
                        leaf.clicked.connect(
                            lambda v=vm: self.entity_selected.emit(v))
                        self._tree.addWidget(leaf)
        self._tree.addStretch(1)

    def _add_asset_folder(self, node: dict, depth: int, sel_id) -> None:
        """One folder of the asset tree (``ProjectVM.asset_tree``) and, when
        it is open, what it holds: its folders first, then its assets. The
        root (*depth* -1) has no row of its own."""
        open_ = True
        if depth >= 0:
            open_ = self._open_cats.get(node["path"], False)
            row = FolderRow(node["label"], hue=node["hue"], count=node["count"],
                            depth=depth, open_=open_)
            row.toggled.connect(lambda c=node["path"]: self._toggle_cat(c))
            row.menu_requested.connect(
                lambda pos, c=node["path"]: self.folder_menu.emit(c, pos))
            self._tree.addWidget(row)
        if not open_:
            return
        for child in node["folders"]:
            self._add_asset_folder(child, depth + 1, sel_id)
        for vm in node["assets"]:
            leaf = FolderRow(vm.name, depth=depth + 1, leaf=True, kind="asset",
                             hue=node["hue"] if vm.id == sel_id else None)
            leaf.set_on(vm.id == sel_id)
            leaf.clicked.connect(lambda v=vm: self.entity_selected.emit(v))
            self._tree.addWidget(leaf)

    def _toggle_section(self, key: str) -> None:
        self._sections[key] = not self._sections[key]
        self.rebuild_tree()

    def open_folder(self, path: str) -> None:
        """Open an asset folder and every folder above it (after one was
        made, so it is seen)."""
        walked = ""
        for part in [p for p in path.split("/") if p]:
            walked = f"{walked}/{part}" if walked else part
            self._open_cats[walked] = True
        self.rebuild_tree()

    def _toggle_cat(self, code: str) -> None:
        self._open_cats[code] = not self._open_cats.get(code, False)
        self.rebuild_tree()

    def _toggle_seq(self, code: str) -> None:
        self._open_seqs[code] = not self._open_seqs.get(code, False)
        self.rebuild_tree()
