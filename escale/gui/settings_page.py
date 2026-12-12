"""Settings page — User (Profile / Applications / Preferences / Hotkeys) and
Project (General / Naming convention / Folder structure / Colour)."""

from __future__ import annotations

import re
from pathlib import Path

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.core import plugins as core_plugins
from escale.core import layout as core_layout
from escale.core import templates as core_templates
from escale.core import user_settings as core_user
from escale.core import variables as core_vars
from escale.gui import theme
from escale.gui.dialogs import PillRow, line_edit
from escale.gui.sidebar import NavItem
from escale.gui.layout_editor import LayoutEditor
from escale.gui.widgets import (
    Switch,
    edge,
    Avatar,
    btn,
    clear_layout,
    label,
    PathBar,
    page_scroll,
    swap_widget,
)

_SUBS = {
    "profile": "Profile", "apps": "Applications", "prefs": "Preferences",
    "hotkeys": "Hotkeys",
    "plugins": "Plugins",
    "general": "General", "naming": "Naming convention", "folders": "Folder structure",
    "color": "Colour",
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


NAV_W = 208            # the left column: its longest line fits beside the scroll bar too
NAV_KEEP = 28          # what stays in view above and below the chapter being read


class ChapterLink(QPushButton):
    """One chapter of the naming convention, listed under its line of the
    left column: click to go there; the one being read is lit."""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.on = None
        self.set_on(False)

    def set_on(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none;"
            f"border-left: 2px solid {theme.ACCENT if on else 'transparent'};"
            f"margin-left: 16px; padding: 3px 10px; text-align: left;"
            f"color: {theme.INK if on else theme.FAINT}; font-size: {theme.FS_SM}px;"
            f"font-weight: {700 if on else 400}; }}"
            f"QPushButton:hover {{ color: {theme.INK}; }}")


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
        self.convention = None               # the naming convention page, when shown
        self.color = None                    # the colour section, when shown
        self.chapter_links: dict = {}        # chapter id -> its line in the left column
        self._chapters_box = None
        self._lit = None                     # the chapter lit in the left column

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.search.hide()
        close = btn("Close")
        close.clicked.connect(self.closed.emit)
        self.pathbar.add_right(close)
        self.save_btn = btn("Save changes", "check", primary=True)
        self.save_btn.clicked.connect(self._save)
        self.pathbar.add_right(self.save_btn)
        lay.addWidget(self.pathbar)

        body = QHBoxLayout()
        body.setSpacing(0)
        nav_host = QWidget()
        nav_host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        edge(nav_host, "right")
        nav_host.setFixedWidth(NAV_W)
        host_lay = QVBoxLayout(nav_host)
        host_lay.setContentsMargins(0, 0, 1, 0)          # the hairline stays in sight
        # the column scrolls when the window is too short for it: with the
        # convention's chapters listed it is taller than a small window, and
        # a column that cannot scroll has its lines squeezed, cut in half
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        column = QWidget()
        self._nav = QVBoxLayout(column)
        self._nav.setContentsMargins(12, 14, 12, 14)
        self._nav.setSpacing(14)
        self.nav_scroll.setWidget(column)
        host_lay.addWidget(self.nav_scroll)
        body.addWidget(nav_host)
        self.scroll = page_scroll()
        self.scroll.verticalScrollBar().valueChanged.connect(self._spy)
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
            # which Houdini to start: Core, FX... (the Houdini plugin)
            "houdini_product": str(us.get("houdini_product", "") or "auto"),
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
        # the naming convention saves each change at once: nothing waits there
        # ...and so does the colour configuration
        self.save_btn.setVisible(not (self.cat == "project"
                                      and self.sub in ("naming", "color")))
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
        elif self.cat == "project" and self.sub == "naming":
            self._render_naming()
        elif self.cat == "project" and self.sub == "folders":
            self._render_folders()
        elif self.cat == "project" and self.sub == "color":
            self._render_color()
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
        self.chapter_links = {}
        self._chapters_box = None
        self._lit = None
        for cat, title, subs in (
                # plugins are not here: their one door is the plug button of
                # the left panel
                ("user", "USER", [("profile", "user"), ("apps", "cube"),
                                  ("prefs", "gear"), ("hotkeys", "keyboard")]),
                ("project", "PROJECT", [("general", "info"), ("naming", "tag"),
                                        ("folders", "folder"), ("color", "image")])):
            box = QVBoxLayout()
            box.setSpacing(2)
            box.addWidget(label(title, "sec-title"))
            for sub, icon_name in subs:
                item = NavItem(icon_name, _SUBS[sub])
                item.set_on(self.cat == cat and self.sub == sub)
                item.clicked.connect(
                    lambda _=False, c=cat, s=sub: self._go(c, s))
                box.addWidget(item)
                if sub == "naming" and self.cat == cat and self.sub == sub:
                    # the chapters of the convention come under its line
                    # (filled once the page is drawn: _render_chapters)
                    self._chapters_box = QVBoxLayout()
                    self._chapters_box.setContentsMargins(0, 2, 0, 6)
                    self._chapters_box.setSpacing(0)
                    box.addLayout(self._chapters_box)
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
        # it starts the name of every asset: locked once one exists
        locked = self.win.pvm.project.abbreviation_locked
        self._g_abbr.setEnabled(not locked)
        row.addWidget(_field("Abbreviation", self._g_abbr,
                             "in every asset's name: locked once an asset exists" if locked
                             else "3 caps or more"), 1)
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
        grid.addWidget(_field("Color space", color,
                              "the working space; the OCIO configuration is in Colour"), 1)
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

    def _wrap(self, lay) -> QWidget:
        host = QWidget()
        host.setLayout(lay)
        return host

    # -- project / folder structure --------------------------------------

    def _render_naming(self) -> None:
        """The project's naming convention: the rules it may change, each
        with its *Change…* (``gui/convention_section.py``). A change is
        saved at once — it does not wait for *Save changes*."""
        from escale.gui.convention_section import ConventionSection

        self.convention = ConventionSection(self.win, on_change=self._convention_changed)
        self._content.addWidget(self.convention)
        self._render_chapters()

    def _render_color(self) -> None:
        """The project's OpenColorIO configuration, and the display and view
        a software opens with (``gui/color_section.py``). Saved at once."""
        from escale.gui.color_section import ColorSection

        self.color = ColorSection(self.win)
        self._content.addWidget(self.color)

    def _render_chapters(self) -> None:
        """The convention's chapters, in the left column: always in view
        while the page scrolls, the one being read lit."""
        if self._chapters_box is None or self.convention is None:
            return
        starts = self.convention.parts()
        for anchor, title in self.convention.chapters():
            if anchor in starts or anchor == "changing":
                # the chapters are grouped by part: naming, statuses, folders
                self._chapters_box.addSpacing(6)
            if anchor in starts:
                group = label(starts[anchor].upper(), "faint small")
                group.setStyleSheet(
                    f"color: {theme.FAINT}; font-size: {theme.FS_XS}px; font-weight: 700;"
                    "letter-spacing: 1px; margin-left: 28px;")
                self._chapters_box.addWidget(group)
            link = ChapterLink(title)
            link.clicked.connect(lambda _=False, a=anchor: self.convention.jump(a))
            self.chapter_links[anchor] = link
            self._chapters_box.addWidget(link)
        self._spy()

    def _spy(self, value: int | None = None) -> None:
        """Light the chapter being read (called as the page scrolls)."""
        if not self.chapter_links or self.convention is None \
                or (self.cat, self.sub) != ("project", "naming"):
            return
        try:
            current = self.convention.current(value)
        except RuntimeError:                 # the page was just redrawn
            return
        for anchor, link in self.chapter_links.items():
            link.set_on(anchor == current)
        if current != self._lit:
            # the chapter being read stays in view in a column that scrolls —
            # only when it changes, so the column can still be scrolled by hand
            self._lit = current
            link = self.chapter_links.get(current)
            if link is not None:
                self.nav_scroll.ensureWidgetVisible(link, 0, NAV_KEEP)

    def _convention_changed(self) -> None:
        """Names changed: the lists that show them are read again."""
        self.begin()                    # the edit buffers follow the project
        self.saved.emit()

    def _render_folders(self) -> None:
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
        self._app_edits = {}             # "houdini" -> its field
        self._found_buttons = {}         # "houdini" -> its "Found…" button
        for key, name in (("houdini", "Houdini"), ("maya", "Maya"),
                          ("nuke", "Nuke"), ("resolve", "Resolve")):
            row = QHBoxLayout()
            row.setSpacing(8)
            edit = line_edit(text=self._user["dcc"].get(key, ""), mono=True)
            edit.textChanged.connect(
                lambda t, k=key: self._user["dcc"].update({k: t}))
            row.addWidget(edit, 1)
            hint = ""
            if key in self.win.app_finders:
                # a plugin looks for this software itself: say what it found
                found = self.win.found_applications(key)
                if found:
                    edit.setPlaceholderText(found[0][1])
                    hint = f"left blank: {found[0][0]}, found on this computer, is used"
                else:
                    hint = "none found on this computer — use Browse…"
                pick = btn("Found…", sm=True)
                pick.setEnabled(bool(found))
                pick.setToolTip("The installs found on this computer")
                pick.clicked.connect(
                    lambda _=False, e=edit, b=pick, f=found: self._pick_found(e, b, f))
                row.addWidget(pick)
                self._found_buttons[key] = pick
            self._app_edits[key] = edit
            browse = btn("Browse…", sm=True)
            browse.clicked.connect(lambda _=False, k=key, e=edit: self._browse(k, e))
            row.addWidget(browse)
            sec.addWidget(_field(name, self._wrap(row), hint))
            if key == "houdini":
                sec.addWidget(self._houdini_product())
        self._content.addLayout(sec)
        self._render_hda_dirs()

    def found_choices(self, found: list) -> list:
        """The lines of the *Found…* menu: ``(text, what goes in the field)``
        — the newest by itself first (the field left blank), then each
        install found."""
        return [("Always the newest found (leave blank)", "")] + [
            (f"{label}  ·  {path}", path) for label, path in found]

    def _pick_found(self, edit, button, found: list) -> None:
        """*Found…*: the installs a plugin found on this computer; the one
        chosen is written in the field (saved with *Save changes*)."""
        menu = QMenu(self)
        for text, value in self.found_choices(found):
            menu.addAction(text).triggered.connect(
                lambda _=False, v=value: edit.setText(v))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _houdini_product(self) -> QWidget:
        """Houdini: which one to start. Each product is its own program and
        takes its own license; *Automatic* lets Houdini choose."""
        known = dict(core_user.HOUDINI_PRODUCTS)
        value = str(self._user.get("houdini_product", "") or "auto").lower()
        pills = PillRow([(key, text, None) for key, text in core_user.HOUDINI_PRODUCTS],
                        value if value in known else "auto")
        pills.changed.connect(lambda v: self._user.update(houdini_product=v))
        self._houdini_pills = pills
        row = QHBoxLayout()
        row.addWidget(pills)
        row.addStretch(1)
        return _field("Houdini to start", self._wrap(row),
                      "the license it takes — Automatic lets Houdini choose")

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
        stay = Switch(bool(prefs.get("close_to_tray", False)))
        stay.changed.connect(lambda on: prefs.update(close_to_tray=bool(on)))
        stay_row = QHBoxLayout()
        stay_row.addWidget(stay)
        stay_row.addStretch(1)
        sec.addWidget(_field("Keep ESCALE running when I close its window",
                             self._wrap(stay_row),
                             "its icon stays in the system tray — right-click it to quit"))
        self._content.addLayout(sec)

        sec = _section("Studio")
        hint = label("The studio's naming convention is what new projects start with. "
                     "Put its file on a share and point every computer of the studio at "
                     "it: projects made anywhere get the same names. It is written from "
                     "Project → Naming convention → Make it the studio default.", "dim")
        hint.setWordWrap(True)
        sec.addWidget(hint)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.studio_file = line_edit("kept on this computer", mono=True,
                                     text=str(prefs.get("studio_convention_file", "") or ""))
        self.studio_file.textChanged.connect(
            lambda t: prefs.update(studio_convention_file=t.strip()))
        row.addWidget(self.studio_file, 1)
        browse = btn("Browse…", sm=True)
        browse.clicked.connect(lambda _=False, e=self.studio_file: self._browse_file(e))
        row.addWidget(browse)
        sec.addWidget(_field("Studio convention file", self._wrap(row),
                             "blank = this computer only"))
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

    def _browse_file(self, edit) -> None:
        """Pick the studio's convention file — one that exists, or the name
        of the one to write."""
        path, _kind = QFileDialog.getSaveFileName(
            self, "Studio convention file",
            edit.text() or str(Path.home() / "escale_convention.yaml"),
            "YAML (*.yaml *.yml)", options=QFileDialog.Option.DontConfirmOverwrite)
        if path:
            edit.setText(path)

    # ------------------------------------------------------------------

    def general_problem(self) -> str:
        """Why the General section cannot be saved as it stands ("" when it
        can): a name or an abbreviation left empty or written wrong, a
        number that is not one. Only what was changed is judged, so an
        older project with an unusual value still saves the rest."""
        g = self._general
        project = self.win.pvm.project
        if not str(g["name"]).strip():
            return "The project needs a name"
        abbr = str(g["abbr"]).strip().upper()
        if abbr != str(project.abbreviation or "").upper():
            if project.abbreviation_locked:
                return ("The abbreviation is in the name of every asset: it cannot "
                        "change once an asset exists")
            if not re.match(r"^[A-Z]{3,}$", abbr):
                return "The abbreviation is 3 capital letters or more"
        for key, what in (("w", "The width"), ("h", "The height"), ("start", "The start frame")):
            try:
                if int(str(g[key]).strip()) < (0 if key == "start" else 1):
                    raise ValueError
            except ValueError:
                return f"{what} must be a whole number"
        return ""

    def _save(self) -> None:
        problems = core_layout.validate(self._layout) if self._layout else []
        if problems:
            self.toast.emit("Folders: " + problems[0])
            return
        problem = self.general_problem()
        if problem:
            self.win.toast_error(problem)
            return
        self.win.save_settings(self._general, self._naming, self._user, self._layout)
        self.toast.emit("Settings saved")
        self.saved.emit()
