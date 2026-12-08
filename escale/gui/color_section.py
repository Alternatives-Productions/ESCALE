"""Settings › Project › Colour — the project's OpenColorIO configuration.

One list to choose from (``core/color.py``): each software's own default,
the configurations built into OpenColorIO, the ones kept in the project,
or a file of your choice. Under it, the display and the view a software
opens with — offered as pills when the configuration is a file ESCALE can
read, typed by hand when it is a built-in one.

A choice is **saved at once** (there is no *Save changes* here) and is
what every software started from ESCALE receives from then on. Nothing is
changed in a software that is already open: it reads the configuration
when it starts.
"""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from escale.core import color as core_color
from escale.gui import theme
from escale.gui.dialogs import PillRow, line_edit
from escale.gui.widgets import breakable, btn, label

CONFIG_DEFAULT = ""                  # "the configuration's own" display / view
PILLS_MAX = 7                        # more displays or views than this: typed instead


def _section(title: str) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(12)
    head = label(title)
    head.setStyleSheet(
        f"font-size: {theme.FS_BASE}px; font-weight: 700; padding-bottom: 8px;"
        f"border-bottom: 1px solid {theme.LINE};")
    lay.addWidget(head)
    return lay


def _note(text: str, color: str | None = None) -> QLabel:
    lab = label(text, "small")
    lab.setWordWrap(True)
    lab.setStyleSheet(f"color: {color or theme.FAINT}; font-size: {theme.FS_SM}px;")
    return lab


class ChoiceRow(QFrame):
    """One configuration of the list: its name, what it is. The chosen one
    carries the accent on its left edge."""

    clicked = Signal()

    def __init__(self, choice, selected: bool, parent=None):
        super().__init__(parent)
        self.choice = choice
        self.selected = selected
        self.setObjectName("colorChoice")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        edge_color = theme.ACCENT if selected else "transparent"
        self.setStyleSheet(
            f"#colorChoice {{ background: {theme.PANEL2 if selected else theme.PANEL};"
            f"border: 1px solid {theme.SELECT_LINE if selected else theme.LINE};"
            f"border-left: 3px solid {edge_color}; border-radius: {theme.RADIUS}px; }}"
            + ("" if selected else
               f"#colorChoice:hover {{ border-color: {theme.LINE2}; "
               f"background: {theme.PANEL2}; }}"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 9, 14, 10)
        lay.setSpacing(3)
        name = label(choice.label)
        name.setStyleSheet(f"font-weight: {700 if selected else 600};"
                           f"color: {theme.INK if selected else theme.SOFT};")
        lay.addWidget(name)
        if choice.note:
            lay.addWidget(_note(breakable(choice.note)))

    def mousePressEvent(self, event) -> None:      # noqa: N802 - Qt's name
        super().mousePressEvent(event)
        # emit last: the handler rebuilds the section and deletes this row
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class ColorSection(QWidget):
    """The colour configuration of the open project, chosen and saved."""

    def __init__(self, window, on_change=None, parent=None):
        super().__init__(parent)
        self.win = window
        self.on_change = on_change or (lambda: None)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(26)
        self.rows: dict = {}
        self.build()

    @property
    def project(self):
        return self.win.pvm.project

    # -- drawing ------------------------------------------------------------------

    def rebuild(self) -> None:
        from escale.gui.widgets import clear_layout

        clear_layout(self._lay)
        self.rows = {}
        self.build()

    def build(self) -> None:
        project = self.project
        now = core_color.resolve(project)
        self.now = now

        sec = _section("Colour configuration (OpenColorIO)")
        lead = label("One configuration for the whole project: every software started from "
                     "ESCALE opens with it, so colours are shown and converted the same "
                     "way everywhere. A software that is already open keeps its own until "
                     "it is started again.", "dim")
        lead.setWordWrap(True)
        sec.addWidget(lead)
        self.current = label("")
        self.current.setWordWrap(True)
        self.current.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.current.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_SM}px; color: {theme.SOFT};')
        self.current.setText(
            breakable(now["ocio"]) if now["ocio"]
            else "Nothing is sent: each software keeps its own default.")
        sec.addWidget(self._field("Current", self.current))
        if now["problem"]:
            self.problem = _note(now["problem"], theme.DANGER)
            sec.addWidget(self.problem)

        for choice in core_color.choices(project):
            row = ChoiceRow(choice, choice.id == now["id"])
            row.clicked.connect(lambda c=choice: self.choose(c.id))
            self.rows[choice.id] = row
            sec.addWidget(row)
        line = QHBoxLayout()
        line.setSpacing(10)
        self.browse = btn("A file of your choice…", "open")
        self.browse.setToolTip("Pick a .ocio file. Kept in the project's OCIO folder, it is "
                               "listed above and travels with the project.")
        self.browse.clicked.connect(self.pick_file)
        line.addWidget(self.browse)
        folder = core_color.project_dir(project)
        if folder is not None:
            where = _note(f"A .ocio file put in {folder.relative_to(project.root).as_posix()}/ "
                          "is listed here by itself.")
            line.addWidget(where, 1)
        else:
            line.addStretch(1)
        sec.addLayout(line)
        self._lay.addLayout(sec)

        if now["ocio"]:
            self._lay.addLayout(self._display_section(now))
        self._lay.addStretch(1)

    def _field(self, text: str, widget: QWidget, hint: str = "") -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(8)
        lab = label(text)
        lab.setStyleSheet(f"color: {theme.MUTE}; font-weight: 600;")
        row.addWidget(lab)
        if hint:
            row.addWidget(label(hint, "faint small"))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(widget)
        return box

    def _display_section(self, now: dict) -> QVBoxLayout:
        sec = _section("Display and view")
        config = core_color.config_of(self.project)
        self.config = config
        if config is not None and config.working_space:
            ours = str(self.project.config.get("colorspace", "") or "")
            text = f"Working space of this configuration: {config.working_space}."
            differs = ours and ours.lower() != config.working_space.lower()
            if differs:
                text += (f" The project's colour space in General is {ours}: the two "
                         "should agree.")
            self.working = _note(text, theme.AMBER if differs else None)
            sec.addWidget(self.working)
        displays = list(config.displays) if config is not None else []
        if config is not None and 0 < len(displays) <= PILLS_MAX:
            options = [(CONFIG_DEFAULT, "The configuration's own", None)] + [
                (d, d, None) for d in displays]
            self.display = PillRow(options, now["display"] if now["display"] in displays
                                   else CONFIG_DEFAULT, wrap=True, cell=190)
            self.display.changed.connect(lambda value: self.set_display(value))
            sec.addWidget(self._field("Display", self.display,
                                      "the screen a software opens with"))
            views = config.views(now["display"] or (displays[0] if displays else ""))
            if 0 < len(views) <= PILLS_MAX:
                options = [(CONFIG_DEFAULT, "The configuration's own", None)] + [
                    (v, v, None) for v in views]
                self.view = PillRow(options, now["view"] if now["view"] in views
                                    else CONFIG_DEFAULT, wrap=True, cell=190)
                self.view.changed.connect(lambda value: self.set_view(value))
                sec.addWidget(self._field("View", self.view, "the look it is shown through"))
                sec.addWidget(_note("The one chosen is put first: the software opens with "
                                    "it, the others stay in its menus."))
                return sec
        # a built-in configuration (no file to read), or too many to show as pills
        self.display = line_edit(text=now["display"], placeholder="the configuration's own")
        self.display.editingFinished.connect(
            lambda: self.set_display(self.display.text().strip()))
        sec.addWidget(self._field("Display", self.display, "written exactly as in the software"))
        self.view = line_edit(text=now["view"], placeholder="the configuration's own")
        self.view.editingFinished.connect(lambda: self.set_view(self.view.text().strip()))
        sec.addWidget(self._field("View", self.view, "written exactly as in the software"))
        if config is None:
            sec.addWidget(_note(
                "This configuration is built into the softwares: ESCALE cannot read its "
                "displays, so they are typed. A display or a view typed here becomes the "
                "only one the software offers: leave them empty to keep them all."))
        return sec

    # -- choosing ------------------------------------------------------------------

    def _apply(self, ident: str, display: str, view: str, said: str) -> None:
        try:
            core_color.set_choice(self.project, ident, display, view)
        except OSError as exc:
            self.win.toast_error(f"The colour configuration was not saved: {exc}")
            return
        self.win.toast(said, kind="ok")
        self.on_change()
        self.rebuild()

    def choose(self, ident: str) -> None:
        """Pick a configuration. Its display and view start again from the
        configuration's own (those of another one would not exist in it)."""
        if ident == self.now["id"]:
            return
        name = next((c.label for c in core_color.choices(self.project) if c.id == ident), ident)
        self._apply(ident, "", "", f"Colour: {name}")

    def set_display(self, display: str) -> None:
        if display == self.now["display"]:
            return
        self._apply(self.now["id"], display, "", "Display saved")

    def set_view(self, view: str) -> None:
        if view == self.now["view"]:
            return
        self._apply(self.now["id"], self.now["display"], view, "View saved")

    def pick_file(self) -> None:
        start = core_color.project_dir(self.project)
        path, _kind = QFileDialog.getOpenFileName(
            self, "OpenColorIO configuration",
            str(start if start is not None and start.is_dir() else Path.home()),
            "OpenColorIO configuration (*.ocio)")
        if path:
            self.use_file(path)

    def use_file(self, path) -> None:
        """Choose a ``.ocio`` file (what *A file of your choice…* does)."""
        if core_color.read_config(path) is None:
            self.win.toast_error("That file is not a configuration ESCALE can read "
                                 "(an OpenColorIO .ocio file is expected)")
            return
        self._apply(core_color.file_id(self.project, path), "", "",
                    f"Colour: {Path(path).name}")
