"""Settings page — User (Profile / Applications / Preferences / Plugins) and
Project (General / Folder structure with naming templates)."""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.core import plugins as core_plugins
from escale.core import layout as core_layout
from escale.core import templates as core_templates
from escale.core import variables as core_vars
from escale.gui import icons, theme
from escale.gui.dialogs import PillRow, line_edit
from escale.gui.sidebar import NavItem
from escale.gui.layout_editor import LayoutEditor
from escale.gui.widgets import (
    Switch,
    edge,
    ElidedLabel,
    Avatar,
    btn,
    clear_layout,
    label,
    PathBar,
    swap_widget,
)

_SUBS = {
    "profile": "Profile", "apps": "Applications", "prefs": "Preferences",
    "hotkeys": "Hotkeys",
    "plugins": "Plugins",
    "general": "General", "folders": "Folder structure",
}


def _section(title: str) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(14)
    head = label(title)
    head.setStyleSheet(
        f"font-size: {theme.FS_BASE}px; font-weight: 700; padding-bottom: 8px;"
        f"border-bottom: 1px solid {theme.LINE};")
    lay.addWidget(head)
    return lay


def _field(text: str, widget: QWidget, hint: str = "") -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(7)
    row = QHBoxLayout()
    row.setSpacing(8)
    lab = label(text)
    lab.setStyleSheet(f"color: {theme.MUTE}; font-weight: 600;")
    lab.setFixedHeight(20)               # the same with or without a hint beside it
    row.addWidget(lab)
    if hint:
        hint_lab = label(hint, "faint small")
        hint_lab.setFixedHeight(20)
        row.addWidget(hint_lab)
    row.addStretch(1)
    lay.addLayout(row)
    lay.addWidget(widget)
    return box


class SettingsPage(QWidget):
    """Full-width settings (no inspector)."""

    toast = Signal(str)
    closed = Signal()
    saved = Signal()

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.cat = "project"
        self.sub = "general"
        self._general: dict = {}
        self._naming: dict = {}
        self._user: dict = {}
        self._layout: dict = {}
        self._layout_editor = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.search.hide()
        close = btn("Close")
        close.clicked.connect(self.closed.emit)
        self.pathbar.add_right(close)
        save = btn("Save changes", "check", primary=True)
        save.clicked.connect(self._save)
        self.pathbar.add_right(save)
        lay.addWidget(self.pathbar)

        body = QHBoxLayout()
        body.setSpacing(0)
        nav_host = QWidget()
        nav_host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        edge(nav_host, "right")
        nav_host.setFixedWidth(200)
        self._nav = QVBoxLayout(nav_host)
        self._nav.setContentsMargins(12, 14, 12, 14)
        self._nav.setSpacing(14)
        body.addWidget(nav_host)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body.addWidget(self.scroll, 1)
        lay.addLayout(body, 1)

    # ------------------------------------------------------------------

    def begin(self) -> None:
        """(Re)load edit buffers from the project + user settings."""
        cfg = self.win.pvm.project.config
        w, h = core_vars.project_resolution(cfg)
        self._general = {
            "name": self.win.pvm.name,
            "abbr": self.win.pvm.abbr,
            "root": str(self.win.pvm.project.root),
            "fps": str(cfg.get("fps", 24)),
            "w": str(w), "h": str(h),
            "color": str(cfg.get("colorspace", "ACEScg")),
            "vpad": int(cfg.get("versioning", {}).get("padding", 4)),
            "fpad": int(cfg.get("frame_padding", 4)),
            "start": str(cfg.get("start_frame", 1001)),
        }
        self._naming = {
            k: dict(v) for k, v in
            core_templates.get_templates(self.win.pvm.project).items()
        }
        self._layout = core_layout.layout_of(self.win.pvm.project.config)
        self._layout_editor = None
        us = self.win.user_settings
        self._plugins = core_plugins.discover()
        self._user = {
            "display_name": us.get("display_name", ""),
            "login": us.get("login", ""),
            "email": us.get("email", ""),
            "role": us.get("role", ""),
            "dcc": dict(us.get("dcc", {})),
            # the user's own HDA folders, added to Houdini's (the Houdini plugin)
            "houdini_hda_dirs": [str(p) for p in (us.get("houdini_hda_dirs") or [])
                                 if str(p).strip()],
            "preferences": dict(us.get("preferences", {})),
            # every discovered plugin resolved to its current switch, so a
            # save writes explicit values and a broken manifest keeps its state
            "plugins": {p.id: core_plugins.is_enabled(p, us) for p in self._plugins},
        }

    def render(self) -> None:
        self.pathbar.set_crumbs([
            {"label": "User" if self.cat == "user" else "Project"},
            {"label": _SUBS[self.sub]},
        ])
        self._render_nav()
        host = QWidget()
        outer = QVBoxLayout(host)
        outer.setContentsMargins(28, 22, 28, 40)
        outer.setSpacing(28)
        content = QWidget()
        content.setMaximumWidth(860)
        self._content = QVBoxLayout(content)
        self._content.setContentsMargins(0, 0, 0, 0)
        self._content.setSpacing(28)
        outer.addWidget(content)
        outer.addStretch(1)
        if self.cat == "project" and self.sub == "general":
            self._render_general()
        elif self.cat == "project" and self.sub == "folders":
            self._render_folders()
        elif self.sub == "profile":
            self._render_profile()
        elif self.sub == "apps":
            self._render_apps()
        elif self.sub == "hotkeys":
            self._render_hotkeys()
        else:
            self._render_prefs()
        swap_widget(self.scroll, host, key=(self.cat, self.sub))

    def _render_nav(self) -> None:
        clear_layout(self._nav)
        for cat, title, subs in (
                # plugins are not here: their one door is the plug button of
                # the left panel
                ("user", "USER", [("profile", "user"), ("apps", "cube"),
                                  ("prefs", "gear"), ("hotkeys", "keyboard")]),
                ("project", "PROJECT", [("general", "info"), ("folders", "folder")])):
            box = QVBoxLayout()
            box.setSpacing(2)
            box.addWidget(label(title, "sec-title"))
            for sub, icon_name in subs:
                item = NavItem(icon_name, _SUBS[sub])
                item.set_on(self.cat == cat and self.sub == sub)
                item.clicked.connect(
                    lambda _=False, c=cat, s=sub: self._go(c, s))
                box.addWidget(item)
            self._nav.addLayout(box)
        self._nav.addStretch(1)

    def _go(self, cat: str, sub: str) -> None:
        self.cat, self.sub = cat, sub
        self.render()

    def show_section(self, cat: str, sub: str) -> None:
        """Jump to one section."""
        self._go(cat, sub)

    def note_plugin_switch(self, plugin_id: str, on: bool) -> None:
        """Keep the edit buffer in step with a switch flipped outside this
        page, so a later Save does not write the old state back."""
        if self._user:
            self._user.setdefault("plugins", {})[plugin_id] = bool(on)

    # -- project / general ---------------------------------------------

    def _render_general(self) -> None:
        g = self._general

        sec = _section("Identity")
        row = QHBoxLayout()
        row.setSpacing(16)
        self._g_name = line_edit(text=g["name"])
        self._g_name.textChanged.connect(lambda t: g.update(name=t))
        row.addWidget(_field("Project name", self._g_name), 1)
        self._g_abbr = line_edit(text=g["abbr"], mono=True)
        self._g_abbr.textChanged.connect(lambda t: g.update(abbr=t.upper()))
        row.addWidget(_field("Abbreviation", self._g_abbr, "3 caps or more"), 1)
        sec.addLayout(row)
        root_row = QHBoxLayout()
        root_row.setSpacing(8)
        self._g_root = line_edit(text=g["root"], mono=True)
        self._g_root.setEnabled(False)
        root_row.addWidget(self._g_root, 1)
        sec.addWidget(_field("Root folder", self._wrap(root_row),
                             "moving a project is a filesystem operation"))
        self._content.addLayout(sec)

        sec = _section("Image")
        grid = QHBoxLayout()
        grid.setSpacing(16)
        res = QHBoxLayout()
        res.setSpacing(8)
        self._g_w = line_edit(text=g["w"], mono=True)
        self._g_w.textChanged.connect(lambda t: g.update(w=t))
        res.addWidget(self._g_w)
        res.addWidget(label("×", "dim"))
        self._g_h = line_edit(text=g["h"], mono=True)
        self._g_h.textChanged.connect(lambda t: g.update(h=t))
        res.addWidget(self._g_h)
        grid.addWidget(_field("Resolution", self._wrap(res), "width × height"), 1)
        fps = PillRow([(f, f, None) for f in ("23.976", "24", "25", "30", "60")],
                      g["fps"], mono=True)
        fps.changed.connect(lambda v: g.update(fps=v))
        grid.addWidget(_field("Frame rate", fps), 1)
        color = PillRow([(c, c, None) for c in
                         ("ACEScg", "ACES2065-1", "sRGB", "Rec.709")], g["color"])
        color.changed.connect(lambda v: g.update(color=v))
        grid.addWidget(_field("Color space", color), 1)
        sec.addLayout(grid)
        self._content.addLayout(sec)

        sec = _section("Numbering")
        grid = QHBoxLayout()
        grid.setSpacing(16)
        self._vpad_field = QWidget()
        self._vpad_lay = QVBoxLayout(self._vpad_field)
        self._vpad_lay.setContentsMargins(0, 0, 0, 0)
        vpad = PillRow([(str(n), str(n), None) for n in (2, 3, 4, 5)],
                       str(g["vpad"]), mono=True)
        vpad.changed.connect(lambda v: self._set_pad("vpad", v))
        self._vpad_hint = label("", "faint small")
        grid.addWidget(self._pad_box("Version padding", vpad, self._vpad_hint), 1)
        fpad = PillRow([(str(n), str(n), None) for n in (3, 4, 5, 6)],
                       str(g["fpad"]), mono=True)
        fpad.changed.connect(lambda v: self._set_pad("fpad", v))
        self._fpad_hint = label("", "faint small")
        grid.addWidget(self._pad_box("Frame padding", fpad, self._fpad_hint), 1)
        start = line_edit(text=g["start"], mono=True)
        start.textChanged.connect(lambda t: g.update(start=t))
        grid.addWidget(_field("Start frame", start), 1)
        sec.addLayout(grid)
        self._sync_pad_hints()
        self._content.addLayout(sec)

    def _pad_box(self, text: str, pills: QWidget, hint: QLabel) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        row = QHBoxLayout()
        row.setSpacing(8)
        lab = label(text)
        lab.setStyleSheet(f"color: {theme.MUTE}; font-weight: 600;")
        row.addWidget(lab)
        row.addWidget(hint)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(pills)
        return box

    def _set_pad(self, key: str, value: str) -> None:
        self._general[key] = int(value)
        self._sync_pad_hints()

    def _sync_pad_hints(self) -> None:
        g = self._general
        self._vpad_hint.setText(f"v{12:0{g['vpad']}d} · old-style files only (work files and publishes are v01.001)")
        self._fpad_hint.setText(f"frame.{1:0{g['fpad']}d}.exr")

    def _wrap(self, lay) -> QWidget:
        host = QWidget()
        host.setLayout(lay)
        return host

    # -- project / folder structure --------------------------------------

    def _render_folders(self) -> None:
        sec = _section("Naming conventions")
        blurb = label(
            "Every automatic name is built from a template. Use variables like "
            "$ENTITY, $DEPT, $VERSION — see the Variables page. Optional parts "
            "go in [brackets].", "dim")
        blurb.setWordWrap(True)
        sec.addWidget(blurb)

        table = QFrame()
        table.setObjectName("card")
        table.setStyleSheet(
            f"#card {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
            f"border-radius: {theme.RADIUS_LG}px; }}")
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        head = QWidget()
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setFixedHeight(38)
        head.setStyleSheet(
            f"background: {theme.PANEL2}; border-bottom: 1px solid {theme.LINE};"
            f"border-top-left-radius: {theme.RADIUS_LG}px; border-top-right-radius: {theme.RADIUS_LG}px;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(12)
        applies = label("APPLIES TO", "sec-title")
        applies.setFixedWidth(150)
        hl.addWidget(applies)
        hl.addWidget(label("TEMPLATE", "sec-title"), 15)
        hl.addWidget(label("EXAMPLE", "sec-title"), 12)
        tl.addWidget(head)

        self._tpl_examples: dict[str, QLabel] = {}
        for key, spec in self._naming.items():
            row = QWidget()
            row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            edge(row, "bottom")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(16, 8, 16, 8)
            rl.setSpacing(12)
            name_wrap = QHBoxLayout()
            name_wrap.setSpacing(10)
            ico = QLabel()
            icon_name = ("folder" if "Folder" in key
                         else "tag" if "Name" in key else "file")
            ico.setPixmap(icons.icon_pixmap(icon_name, theme.FAINT, 15))
            ico.setFixedSize(16, 16)
            name_wrap.addWidget(ico)
            name_wrap.addWidget(label(spec["label"]))
            name_wrap.addStretch(1)              # the name starts beside its icon
            name_host = QWidget()
            name_host.setLayout(name_wrap)
            name_host.setFixedWidth(150)
            rl.addWidget(name_host)
            edit = line_edit(text=spec["template"], mono=True)
            edit.setProperty("cls", "mono sm")
            edit.textChanged.connect(
                lambda t, k=key: self._tpl_changed(k, t))
            rl.addWidget(edit, 15)
            example = ElidedLabel("", "faint small")   # takes its column, never pushes it
            example.setStyleSheet(
                f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px; color: {theme.FAINT};')
            self._tpl_examples[key] = example
            rl.addWidget(example, 12)
            tl.addWidget(row)
            self._sync_example(key)
        sec.addWidget(table)
        self._content.addLayout(sec)

        sec = _section("Folders")
        blurb = label(
            "The project's folders. Blue-tagged ones are the folders ESCALE relies "
            "on: rename them freely, they cannot be removed. On Save, a renamed "
            "folder is renamed on disk (inside every asset and shot too), a new "
            "folder is created everywhere it belongs, and a removed folder is "
            "deleted only if it is empty — otherwise it is kept and you are told.",
            "dim")
        blurb.setWordWrap(True)
        sec.addWidget(blurb)
        head = QHBoxLayout()
        head.addStretch(1)
        reset = btn("PROTOCOL layout", "refresh", sm=True, ghost=True)
        reset.clicked.connect(lambda *_: self._layout_editor.set_layout(
            core_layout.default_layout()))
        head.addWidget(reset)
        mine = btn("My default layout", sm=True, ghost=True)
        mine.setToolTip("The layout saved from the New Project dialog")
        mine.setEnabled(bool(self.win.user_settings.get("layout")))
        mine.clicked.connect(lambda *_: self._layout_editor.set_layout(
            self.win.user_settings.get("layout") or core_layout.default_layout()))
        head.addWidget(mine)
        sec.addLayout(head)
        self._layout_editor = LayoutEditor(self._layout, project_name=self.win.pvm.name)
        self._layout_editor.changed.connect(self._layout_changed)
        sec.addWidget(self._layout_editor)
        self._layout_problems = label("", "small")
        self._layout_problems.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
        self._layout_problems.setWordWrap(True)
        self._layout_problems.hide()
        sec.addWidget(self._layout_problems)
        self._content.addLayout(sec)

    def _layout_changed(self) -> None:
        self._layout = self._layout_editor.current()
        problems = self._layout_editor.problems()
        self._layout_problems.setText(" · ".join(problems))
        self._layout_problems.setVisible(bool(problems))

    def _tpl_changed(self, key: str, text: str) -> None:
        self._naming[key]["template"] = text
        self._sync_example(key)

    def _sync_example(self, key: str) -> None:
        try:
            example = core_templates.example_for(
                self.win.pvm.project, key,
                template=self._naming[key]["template"],
                user_settings=self.win.user_settings)
        except Exception:
            example = "—"
        self._tpl_examples[key].setText(example)

    # -- user sections -----------------------------------------------------

    def _render_profile(self) -> None:
        u = self._user
        sec = _section("Profile")
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(Avatar(u["login"] or "?", 56))
        txt = QVBoxLayout()
        txt.setSpacing(2)
        txt.addWidget(label(u["display_name"] or u["login"], "strong"))
        txt.addWidget(label(u["email"] or "—", "dim"))
        row.addLayout(txt)
        row.addStretch(1)
        sec.addWidget(self._wrap(row))
        grid = QHBoxLayout()
        grid.setSpacing(16)
        name = line_edit(text=u["display_name"])
        name.textChanged.connect(lambda t: u.update(display_name=t))
        grid.addWidget(_field("Display name", name), 1)
        login = line_edit(text=u["login"], mono=True)
        login.textChanged.connect(lambda t: u.update(login=t))
        grid.addWidget(_field("Login", login, "used in file metadata"), 1)
        sec.addLayout(grid)
        grid = QHBoxLayout()
        grid.setSpacing(16)
        email = line_edit(text=u["email"])
        email.textChanged.connect(lambda t: u.update(email=t))
        grid.addWidget(_field("Email", email), 1)
        role = line_edit(text=u["role"])
        role.textChanged.connect(lambda t: u.update(role=t))
        grid.addWidget(_field("Role", role), 1)
        sec.addLayout(grid)
        self._content.addLayout(sec)

    def _render_apps(self) -> None:
        sec = _section("Applications")
        sec.addWidget(label("Where each DCC lives on this machine.", "dim"))
        for key, name in (("houdini", "Houdini"), ("maya", "Maya"),
                          ("nuke", "Nuke"), ("resolve", "Resolve")):
            row = QHBoxLayout()
            row.setSpacing(8)
            edit = line_edit(text=self._user["dcc"].get(key, ""), mono=True)
            edit.textChanged.connect(
                lambda t, k=key: self._user["dcc"].update({k: t}))
            row.addWidget(edit, 1)
            browse = btn("Browse…", sm=True)
            browse.clicked.connect(lambda _=False, k=key, e=edit: self._browse(k, e))
            row.addWidget(browse)
            sec.addWidget(_field(name, self._wrap(row)))
        self._content.addLayout(sec)
        self._render_hda_dirs()

    def _render_hda_dirs(self) -> None:
        """Houdini: the user's own HDA folders. They are **added** to what
        Houdini already loads — its own folders, its preferences, the
        project's ``<pipeline>/HDA`` — never put in their place."""
        dirs = self._user.setdefault("houdini_hda_dirs", [])
        sec = _section("Houdini — your HDA folders")
        hint = label(
            "Folders holding your own digital assets (.hda). They are added to what "
            "Houdini already loads — its own, and the project's HDA folder — "
            "nothing is replaced. Used by the next Houdini started from ESCALE.", "dim")
        hint.setWordWrap(True)
        sec.addWidget(hint)
        for index, folder in enumerate(dirs):
            row = QHBoxLayout()
            row.setSpacing(8)
            edit = line_edit(text=folder, mono=True)
            edit.textChanged.connect(lambda t, i=index: dirs.__setitem__(i, t.strip()))
            row.addWidget(edit, 1)
            if not Path(folder).expanduser().is_dir():
                gone = label("not found", "small")
                gone.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
                row.addWidget(gone)
            drop = btn("Remove", "x", sm=True)
            drop.clicked.connect(lambda _=False, i=index: self._remove_hda_dir(i))
            row.addWidget(drop)
            sec.addWidget(self._wrap(row))
        add = btn("Add a folder…", "plus")
        add.clicked.connect(lambda *_: self._add_hda_dir())
        sec.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)
        self._content.addLayout(sec)

    def _add_hda_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "A folder of Houdini digital assets",
                                                str(Path.home()))
        if path and path not in self._user["houdini_hda_dirs"]:
            self._user["houdini_hda_dirs"].append(path)
            self.render()

    def _remove_hda_dir(self, index: int) -> None:
        dirs = self._user["houdini_hda_dirs"]
        if 0 <= index < len(dirs):
            del dirs[index]
            self.render()

    def _browse(self, key: str, edit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Locate executable")
        if path:
            edit.setText(path)

    def _render_prefs(self) -> None:
        prefs = self._user["preferences"]
        sec = _section("Preferences")
        view = PillRow([("list", "List", None), ("grid", "Grid", None)],
                       str(prefs.get("default_view", "list")))
        view.changed.connect(lambda v: prefs.update(default_view=v))
        sec.addWidget(_field("Default view for scene files", view))
        after = PillRow([("stay", "Stay in ESCALE", None),
                         ("open", "Open in DCC", None)],
                        str(prefs.get("open_after_save", "stay")))
        after.changed.connect(lambda v: prefs.update(open_after_save=v))
        sec.addWidget(_field("Open after saving a version", after))
        size = PillRow([(s, f"{s}px", None) for s in ("13", "14", "15", "16")],
                       str(int(float(prefs.get("text_size", 14.5)))), mono=True)
        size.changed.connect(lambda v: prefs.update(text_size=float(v)))
        sec.addWidget(_field("Base text size", size, "applies on restart"))
        moves = Switch(bool(prefs.get("motion", True)))
        moves.changed.connect(lambda on: prefs.update(motion=bool(on)))
        moves_row = QHBoxLayout()
        moves_row.addWidget(moves)
        moves_row.addStretch(1)
        sec.addWidget(_field("Animations", self._wrap(moves_row),
                             "fades between pages, the selection line, the refresh sweep"))
        news = Switch(bool(prefs.get("update_notice", True)))
        news.changed.connect(lambda on: prefs.update(update_notice=bool(on)))
        news_row = QHBoxLayout()
        news_row.addWidget(news)
        news_row.addStretch(1)
        sec.addWidget(_field("Tell me about updates at start", self._wrap(news_row),
                             "a newer ESCALE, or a newer version of a plugin that is on"))
        self._content.addLayout(sec)

        sec = _section("Protocol tab")
        hint = label("A folder of Markdown notes (your vault's conventions) to show "
                     "on the Protocol tab instead of the built-in copy. Sub-folders "
                     "are chapters; a leading number orders them.", "dim")
        hint.setWordWrap(True)
        sec.addWidget(hint)
        row = QHBoxLayout()
        row.setSpacing(8)
        folder = line_edit("built-in notes", mono=True,
                           text=str(prefs.get("protocol_dir", "") or ""))
        folder.textChanged.connect(lambda t: prefs.update(protocol_dir=t.strip()))
        row.addWidget(folder, 1)
        browse = btn("Browse…", sm=True)
        browse.clicked.connect(lambda _=False, e=folder: self._browse_dir(e))
        row.addWidget(browse)
        sec.addWidget(_field("Protocol folder", self._wrap(row), "blank = built-in"))
        self._content.addLayout(sec)

    def _render_hotkeys(self) -> None:
        """Every hotkey of ESCALE, by where it works — and those of the
        plugins that are on. The list is `keys.hotkeys`; F1 shows the same."""
        from escale.gui import keys

        sec = _section("Hotkeys")
        hint = label("Every hotkey, by where it works. Press F1 anywhere for this list. "
                     "They cannot be changed yet.", "dim")
        hint.setWordWrap(True)
        sec.addWidget(hint)
        keys.hotkey_rows(sec, self.win)
        self._content.addLayout(sec)

    def _browse_dir(self, edit) -> None:
        path = QFileDialog.getExistingDirectory(self, "Protocol notes folder",
                                                edit.text() or str(Path.home()))
        if path:
            edit.setText(path)

    # ------------------------------------------------------------------

    def _save(self) -> None:
        problems = core_layout.validate(self._layout) if self._layout else []
        if problems:
            self.toast.emit("Folders: " + problems[0])
            return
        self.win.save_settings(self._general, self._naming, self._user, self._layout)
        self.toast.emit("Settings saved")
        self.saved.emit()
