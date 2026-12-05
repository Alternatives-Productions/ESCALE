"""Sidebar — the project button, the asset and shot trees (what is used all
day, so they come first), the plugins as a small foldable group under them
(its plug button is the one door to plugin management), and the user row
with the settings gear."""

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
from escale.gui.widgets import (Avatar, ElidedLabel, HoverMore, IconButton, clear_layout,
                                edge, label)

# (page id, icon, label). Plugin pages slot in between HEAD and TAIL.
PAGES_HEAD = [
    ("production", "home", "Production"),
    ("export", "box", "Export"),
    ("media", "film", "Media"),
]
# The Protocol page is hidden for now (decided 2026-11-29): its code stays,
# turn this to True to bring its button and page back.
SHOW_PROTOCOL = False

PAGES_TAIL = [("protocol", "book", "Protocol")] if SHOW_PROTOCOL else []


class NavItem(QPushButton):
    def __init__(self, icon_name: str, text: str, parent=None):
        super().__init__(text, parent)
        self._icon_name = icon_name
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_on(False)

    def set_on(self, on: bool) -> None:
        self.setIcon(icons.icon(self._icon_name, theme.ACCENT if on else theme.MUTE, 15))
        self.setIconSize(QSize(15, 15))
        self.setStyleSheet(
            f"QPushButton {{ background: {theme.SELECT if on else 'transparent'};"
            f"color: {theme.INK if on else theme.MUTE}; border: none;"
            f"border-radius: {theme.RADIUS_SM}px; padding: 5px 10px; font-weight: 600;"
            f"font-size: {theme.FS_MD}px; text-align: left; }}"
            f"QPushButton:hover {{ background: "
            f"{theme.SELECT if on else theme.HOVER}; color: {theme.INK}; }}"
        )


class FolderRow(HoverMore, QWidget):
    """Tree row (.frow): chevron, tinted icon, label, count — and, for a
    folder that has a menu (*menu*), the "…" that opens it."""

    clicked = Signal()
    toggled = Signal()
    menu_requested = Signal(object)      # right-click: the screen position

    def __init__(self, text: str, hue: str | None = None, count: int | None = None,
                 depth: int = 0, leaf: bool = False, open_: bool = False,
                 mono: bool = False, kind: str = "asset", parent=None, menu: bool = False):
        super().__init__(parent)
        self._leaf = leaf
        self._open = open_
        self._hue = hue
        self._kind = kind
        self._on = False
        self._cursor = False          # the keyboard is on this row
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(30)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10 + depth * 16, 0, 2 if menu else 8, 0)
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
                f'font-family: "{theme.MONO}"; font-size: {theme.FS_MD}px;')
        else:
            self._label.setStyleSheet(f"font-size: {theme.FS_MD}px;")
        lay.addWidget(self._label, 1)
        if count is not None:
            lay.addWidget(label(str(count), "faint small"))
        if menu:
            self.add_more(lay, "New sub-folder, new asset here, open folder")
        self._sync()

    def set_on(self, on: bool) -> None:
        self._on = on
        self._sync()

    def set_cursor(self, on: bool) -> None:
        if on != self._cursor:
            self._cursor = on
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
        bg = theme.SELECT if self._on else (theme.HOVER if self._cursor else "transparent")
        ring = f"border: 1px solid {theme.FOCUS};" if self._cursor else "border: none;"
        self.setStyleSheet(
            f"FolderRow {{ background: {bg}; border-radius: {theme.RADIUS_SM}px; {ring} }}"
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
        self.activate()

    def activate(self) -> None:
        """What a click does: pick the asset or shot, or fold the folder."""
        if self._leaf:
            self.clicked.emit()
        else:
            self._open = not self._open
            self._sync()
            self.toggled.emit()


class _TreeHost(QWidget):
    """The inside of the tree's scroll area: it takes the keyboard for the
    whole tree (the rows are rebuilt on every change and cannot keep it)."""

    def __init__(self, sidebar):
        super().__init__()
        self._sidebar = sidebar
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("ring", "off")      # the row under the keyboard shows it

    def keyPressEvent(self, event) -> None:
        if not self._sidebar.tree_key(event):
            super().keyPressEvent(event)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self._sidebar.show_cursor(True)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._sidebar.show_cursor(False)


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


class _PluginsHead(QWidget):
    """The head of the plugins group: a click folds or unfolds the list of
    plugin pages; the plug button at its end opens plugin management."""

    toggled = Signal(bool)

    def __init__(self, open_: bool = True, parent=None):
        super().__init__(parent)
        self._open = bool(open_)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Show or hide the plugin pages")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 0, 2)
        lay.setSpacing(6)
        self._chev = QLabel()
        lay.addWidget(self._chev)
        lay.addWidget(label("PLUGINS", "sec-title"))
        self._count = label("", "faint small")
        lay.addWidget(self._count)
        lay.addStretch(1)
        self.plug = IconButton("plug", 15)
        lay.addWidget(self.plug)
        self._sync()

    def is_open(self) -> bool:
        return self._open

    def set_count(self, n: int) -> None:
        self._count.setText(str(n) if n else "")

    def _sync(self) -> None:
        chev = icons.icon_pixmap("chev", theme.FAINT, 11)
        if self._open:
            chev = chev.transformed(QTransform().rotate(90))
        self._chev.setPixmap(chev)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._open = not self._open
            self._sync()
            self.toggled.emit(self._open)


class Sidebar(QWidget):
    """248px column: project, trees, the plugins group, user + settings."""

    page_selected = Signal(str)
    layout_changed = Signal(str, object)  # something to remember ("plugins_open", bool)
    entity_selected = Signal(object)
    folder_menu = Signal(str, object)    # right-click on an asset folder: its path, where
    new_project = Signal()
    settings_clicked = Signal()
    plugins_clicked = Signal()

    def __init__(self, pvm, user_login: str, parent=None, plugins_open: bool = True):
        super().__init__(parent)
        self.pvm = pvm
        self.page = "production"
        self.selected = None
        self.plugins_open = bool(plugins_open)
        self._rows: list[tuple] = []          # (key, row widget) in the order drawn
        self._cursor_key: str | None = None   # the row the keyboard is on
        self._cursor_shown = False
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
            f"border-radius: {theme.RADIUS}px; text-align: left; }}"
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
        name.setStyleSheet(f"font-weight: 700; font-size: {theme.FS_BASE}px;")
        txt.addWidget(name)
        sub = ElidedLabel(pvm.subtitle(), "dim")
        proj.setToolTip(pvm.subtitle_full())
        sub.setStyleSheet(f"color: {theme.MUTE}; font-size: {theme.FS_SM}px;")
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

        # -- trees: what is used all day comes first
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll = scroll
        tree_host = self.tree_host = _TreeHost(self)
        self._tree = QVBoxLayout(tree_host)
        self._tree.setContentsMargins(8, 0, 8, 12)
        self._tree.setSpacing(1)
        scroll.setWidget(tree_host)
        outer.addWidget(scroll, 1)

        # -- plugins: a small group under the tree, folded with one click.
        # Its plug button is the one door to plugin management.
        nav_wrap = QWidget()
        edge(nav_wrap, "top")
        nav_outer = QVBoxLayout(nav_wrap)
        nav_outer.setContentsMargins(8, 4, 8, 6)
        nav_outer.setSpacing(0)
        self._plugins_head = _PluginsHead(self.plugins_open)
        self._plugins_head.toggled.connect(self._toggle_plugins)
        self.plug = self._plugins_head.plug
        self.plug.setToolTip("Plugins — switch them on or off, download, update")
        self.plug.clicked.connect(self.plugins_clicked.emit)
        nav_outer.addWidget(self._plugins_head)
        nav_body = self._nav_body = QWidget()
        self._nav = QVBoxLayout(nav_body)
        self._nav.setContentsMargins(4, 0, 4, 2)
        self._nav.setSpacing(1)
        nav_outer.addWidget(nav_body)
        self._nav_items: dict[str, NavItem] = {}
        self._plugin_pages: list[tuple[str, str, str]] = []
        self._build_nav()
        outer.addWidget(nav_wrap)

        # -- user row
        user_wrap = QWidget()
        edge(user_wrap, "top")
        ul = QHBoxLayout(user_wrap)
        ul.setContentsMargins(16, 12, 12, 12)
        ul.setSpacing(10)
        ul.addWidget(Avatar(user_login, 28))
        self._user_label = label(user_login)
        self._user_label.setStyleSheet(f"font-weight: 600; font-size: {theme.FS_MD}px;")
        ul.addWidget(self._user_label, 1)
        self.gear = IconButton("gear", 16)
        self.gear.setToolTip("Settings (Ctrl+,)")
        self.gear.clicked.connect(self.settings_clicked.emit)
        ul.addWidget(self.gear)
        outer.addWidget(user_wrap)

        self.rebuild_tree()
        self.set_page("production")

    # -- nav ---------------------------------------------------------------

    def _build_nav(self) -> None:
        clear_layout(self._nav)
        self._nav_items = {}
        # Production / Export / Media are tabs in the top bar; this group is
        # the plugins' own pages
        pages = self._plugin_pages + PAGES_TAIL
        for pid, icon_name, text in pages:
            item = NavItem(icon_name, text)
            item.clicked.connect(lambda _=False, p=pid: self.page_selected.emit(p))
            self._nav_items[pid] = item
            self._nav.addWidget(item)
        self._plugins_head.set_count(len(pages))
        self._nav_body.setVisible(self.plugins_open and bool(pages))

    def _toggle_plugins(self, open_: bool) -> None:
        self.plugins_open = bool(open_)
        self._nav_body.setVisible(self.plugins_open and bool(self._nav_items))
        self.layout_changed.emit("plugins_open", self.plugins_open)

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
        self.plug.set_on(page == "plugins")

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
        self._rows = []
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
                self._rows.append((f"seq:{seq['code']}", row))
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
                        self._rows.append((f"ent:{vm.id}", leaf))
        self._tree.addStretch(1)
        self._paint_cursor()

    # -- keyboard: Up / Down along the rows, Right / Left to unfold / fold,
    # Enter to pick. The cursor moves without selecting — picking an asset
    # re-reads its folders, too slow to do on every arrow.

    def show_cursor(self, on: bool) -> None:
        self._cursor_shown = bool(on)
        if on and self._cursor_key is None:
            self._cursor_key = (f"ent:{self.selected.id}" if self.selected is not None
                                else (self._rows[0][0] if self._rows else None))
        self._paint_cursor()

    def _paint_cursor(self) -> None:
        keys = [k for k, _row in self._rows]
        if self._cursor_key not in keys:
            self._cursor_key = None if not self._cursor_shown else (keys[0] if keys else None)
        for key, row in self._rows:
            try:
                row.set_cursor(self._cursor_shown and key == self._cursor_key)
            except RuntimeError:
                pass

    def cursor_row(self):
        return next((row for key, row in self._rows if key == self._cursor_key), None)

    def tree_key(self, event) -> bool:
        """A key pressed in the tree; True when it was used."""
        key = event.key()
        keys = [k for k, _row in self._rows]
        if not keys:
            return False
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            at = keys.index(self._cursor_key) if self._cursor_key in keys else -1
            step = 1 if key == Qt.Key.Key_Down else -1
            self._cursor_key = keys[max(0, min(len(keys) - 1, at + step))] if at >= 0 else keys[0]
            self._cursor_shown = True
            self._paint_cursor()
            row = self.cursor_row()
            if row is not None:
                self._scroll.ensureWidgetVisible(row, 0, 30)
            return True
        row = self.cursor_row()
        if row is None:
            return False
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            row.activate()
            return True
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Left) and not row._leaf:
            if row._open != (key == Qt.Key.Key_Right):
                row.activate()
            return True
        if key in (Qt.Key.Key_Menu,) and row._more is not None:
            row._more.click()
            return True
        return False

    def _add_asset_folder(self, node: dict, depth: int, sel_id) -> None:
        """One folder of the asset tree (``ProjectVM.asset_tree``) and, when
        it is open, what it holds: its folders first, then its assets. The
        root (*depth* -1) has no row of its own."""
        open_ = True
        if depth >= 0:
            open_ = self._open_cats.get(node["path"], False)
            row = FolderRow(node["label"], hue=node["hue"], count=node["count"],
                            depth=depth, open_=open_, menu=True)
            row.toggled.connect(lambda c=node["path"]: self._toggle_cat(c))
            row.menu_requested.connect(
                lambda pos, c=node["path"]: self.folder_menu.emit(c, pos))
            self._tree.addWidget(row)
            self._rows.append((f"cat:{node['path']}", row))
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
            self._rows.append((f"ent:{vm.id}", leaf))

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
