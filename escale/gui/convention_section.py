"""Settings → Project → Naming convention — the whole convention, in place.

What is shown here is the convention itself, chapter by chapter, exactly
what the web page says (both are drawn from ``core/convention_doc.py``):
general rules, assets, shots, scene files, versions, publishes, textures,
materials, HDAs, renders, and what changing a rule does. Nothing is kept
behind a button: an artist who opens the page reads everything.

The rules a project may change carry their **Change…** button where they
are explained; the asset categories have *Add* and *remove* in the Assets
chapter. **Open as a web page** writes the same content as one HTML file
(``core/convention_html.py``) — to send, share or print, not to learn more.

Changing a name rule changes what ESCALE writes and reads, so the first
change of a session goes through :class:`ConventionWarning`: what will
happen, said plainly, before anything is touched. Each dialog checks what
is typed as it is typed (``convention.check``) and shows the name it would
give; *Save* stays grey while the pattern would not work.

All the rules are in ``core/convention.py`` — nothing here decides a name.
"""

from __future__ import annotations

import html
import re

from qtpy.QtCore import QPoint, QUrl, Qt
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea,
                            QVBoxLayout, QWidget)

from escale.core import convention as core_convention
from escale.core import convention_doc, convention_html
from escale.core.convention import Convention, ConventionError
from escale.gui import theme
from escale.gui.dialogs import Modal, PillRow, field, line_edit, mark_state
from escale.gui.widgets import Tag, breakable, btn, clear_layout, label

EDITABLE = ("names", "asset", "shot", "scene", "export")
_CODE = re.compile(r"`([^`]+)`")
_STRONG = re.compile(r"\*\*([^*]+)\*\*")
_EM = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_STATE_HUE = {"editable": "OK", "locked": "AMBER", "fixed": "FAINT", "reference": "BLUE"}
_WORDS = {
    "asset": "$PROJECT_ABBR   $CATEGORY   $NAME   [_$VARIANT]",
    "scene": "$ENTITY   $DEPT   $TASK",
    "export": "$ENTITY   $PRODUCT   $PROJECT_ABBR",
}


def _mono(text: str, size: int, color: str, weight: int = 600,
          fold: bool = False) -> QLabel:
    """A name or a pattern, in the monospace face. It can be selected and
    copied — except with *fold*, for a narrow column: the name then wraps
    at its ``_ . -`` (through invisible break points, which must not end up
    in a copied name)."""
    lab = QLabel(breakable(text) if fold else text)
    lab.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {size}px; '
                      f"font-weight: {weight}; color: {color};")
    if not fold:
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lab.setWordWrap(True)
    lab.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    return lab


def _rich(text: str) -> str:
    """The document's three marks (`code`, **strong**, *emphasis*) as the
    rich text a label draws; anything else is shown as typed."""
    out = html.escape(str(text), quote=False)
    out = _CODE.sub(lambda m: f"<span style=\"font-family:'{theme.MONO}'; "
                              f"color:{theme.INK};\">{m.group(1)}</span>", out)
    out = _STRONG.sub(lambda m: f'<b style="color:{theme.INK};">{m.group(1)}</b>', out)
    return _EM.sub(r"<i>\1</i>", out)


def _text(text: str, color: str | None = None, size: int | None = None) -> QLabel:
    """A paragraph of the convention: wraps, can be selected."""
    lab = QLabel(_rich(text))
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setWordWrap(True)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lab.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    lab.setStyleSheet(f"color: {color or theme.SOFT}; font-size: {size or theme.FS_BASE}px;")
    return lab


def _card() -> tuple:
    card = QFrame()
    card.setObjectName("card")
    card.setStyleSheet(
        f"#card {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
        f"border-radius: {theme.RADIUS_LG}px; }}")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(18, 14, 18, 16)
    lay.setSpacing(6)
    return card, lay


class ConventionSection(QWidget):
    """The section's content; rebuilt from the project after every change."""

    def __init__(self, window, on_change=None, parent=None):
        super().__init__(parent)
        self.win = window
        self.on_change = on_change or (lambda: None)
        self.buttons: dict = {}              # rule -> its Change button
        self.remove_buttons: dict = {}       # category code -> its remove button
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(14)
        self.build()

    @property
    def project(self):
        return self.win.pvm.project

    # -- drawing ------------------------------------------------------------------

    def build(self) -> None:
        doc = convention_doc.build(self.project)
        self.doc = doc
        head = QHBoxLayout()
        head.setSpacing(8)
        title = label("Naming convention")
        title.setStyleSheet(f"font-size: {theme.FS_BASE}px; font-weight: 700;")
        head.addWidget(title)
        if not doc["protocol"] and not doc["prism"]:
            head.addWidget(Tag("CHANGED", theme.AMBER))
        head.addStretch(1)
        self.web = btn("Open as a web page", sm=True, ghost=True)
        self.web.setToolTip("The whole convention of this project, to read, share or print")
        self.web.clicked.connect(self.open_page)
        head.addWidget(self.web)
        same = core_convention.is_studio_default(self.project, self.win.user_settings)
        self.studio = btn("Studio default" if same else "Make it the studio default",
                          sm=True, ghost=True)
        self.studio.setEnabled(not same and not doc["prism"])
        self.studio.setToolTip(
            "New projects already start with these names" if same
            else "New projects will start with this project's names")
        self.studio.clicked.connect(self.make_studio_default)
        head.addWidget(self.studio)
        self.reset = btn("THE PROTOCOL's names", "refresh", sm=True, ghost=True)
        self.reset.setToolTip("Put every rule that can still change back to THE PROTOCOL")
        self.reset.setVisible(any(r in doc["changed"] for r in EDITABLE) and not doc["prism"])
        self.reset.clicked.connect(self.reset_all)
        head.addWidget(self.reset)
        self._lay.addLayout(head)
        self._lay.addWidget(self._hairline())

        # the chapters, to jump to
        self.anchors = {}
        self.contents = PillRow(
            [("glance", "At a glance", None)]
            + [(c["id"], c["title"], None) for c in doc["chapters"]]
            + [("changing", "Changing it", None)], "glance", wrap=True, cell=140)
        self.contents.changed.connect(self.jump)
        self._lay.addWidget(self.contents)

        self._lay.addWidget(self._glance(doc))
        for number, chapter in enumerate(doc["chapters"], 1):
            self._lay.addWidget(self._chapter_head(chapter["id"], chapter["title"], number))
            for kind, value in chapter["blocks"]:
                widget = self._block(kind, value)
                if widget is not None:
                    self._lay.addWidget(widget)
        self._lay.addWidget(self._chapter_head("changing", doc["editing"]["title"]))
        self._lay.addWidget(self._changing(doc["editing"]))

    def rebuild(self) -> None:
        clear_layout(self._lay)
        self.buttons.clear()
        self.remove_buttons.clear()
        self.build()

    # -- the pieces of the page ------------------------------------------------------

    @staticmethod
    def _hairline() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.LINE};")
        return line

    def _chapter_head(self, anchor: str, title: str, number: int = 0) -> QWidget:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 22, 0, 0)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        if number:
            row.addWidget(_mono(f"{number:02d}", theme.FS_SM, theme.FAINT, 400))
        name = label(title)
        name.setStyleSheet(f"font-size: {theme.FS_LG}px; font-weight: 700;")
        row.addWidget(name)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self._hairline())
        self.anchors[anchor] = host
        return host

    def _glance(self, doc: dict) -> QFrame:
        """Every kind of name on one table: pattern and example."""
        card, lay = _card()
        self.anchors["glance"] = card
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(9)
        for column, text in enumerate(("THING", "PATTERN", "EXAMPLE")):
            grid.addWidget(label(text, "sec-title"), 0, column)
        for row, line in enumerate(doc["glance"], 1):
            thing = label(line["thing"])
            thing.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            thing.setStyleSheet(f"color: {theme.SOFT};")
            grid.addWidget(thing, row, 0)
            grid.addWidget(_mono(line["pattern"], theme.FS_MD, theme.INK, fold=True), row, 1)
            grid.addWidget(_mono(line["example"], theme.FS_MD, theme.MUTE, 400, fold=True),
                           row, 2)
        grid.setColumnStretch(1, 5)
        grid.setColumnStretch(2, 5)
        lay.addLayout(grid)
        return card

    def _block(self, kind: str, value):
        """One block of a chapter (``core/convention_doc.py``) as a widget."""
        if kind == "p":
            return _text(value)
        if kind == "note":
            return _text(value, theme.FAINT, theme.FS_SM)
        if kind == "rule":
            return self._rule_card(value)
        if kind == "list":
            host = QWidget()
            lay = QVBoxLayout(host)
            lay.setContentsMargins(4, 0, 0, 0)
            lay.setSpacing(7)
            for item in value:
                row = QHBoxLayout()
                row.setSpacing(10)
                dot = label("•", "faint")
                dot.setFixedWidth(10)
                row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
                row.addWidget(_text(item), 1)
                lay.addLayout(row)
            return host
        if kind == "examples":
            host = QWidget()
            lay = QVBoxLayout(host)
            lay.setContentsMargins(4, 0, 0, 0)
            lay.setSpacing(5)
            for name, what in value:
                row = QHBoxLayout()
                row.setSpacing(14)
                row.addWidget(_mono(name, theme.FS_MD, theme.INK, 400))
                if what:
                    row.addWidget(label(what, "faint small"))
                row.addStretch(1)
                lay.addLayout(row)
            return host
        if kind == "path":
            card, lay = _card()
            lay.addWidget(label("ON DISK", "sec-title"))
            lay.addWidget(_mono(value, theme.FS_MD, theme.INK, 400))
            return card
        if kind == "table":
            if value.get("caption") == "Categories":       # the one table that is edited
                return self._categories_card(value)
            return self._table(value)
        return None

    def _table(self, table: dict) -> QFrame:
        card, lay = _card()
        if table.get("caption"):
            lay.addWidget(label(table["caption"].upper(), "sec-title"))
        mono = set(table.get("mono") or ())
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(7)
        for column, text in enumerate(table["head"]):
            head = label(text.upper(), "sec-title")
            head.setStyleSheet(f"color: {theme.FAINT};")
            grid.addWidget(head, 0, column)
        for row, cells in enumerate(table["rows"], 1):
            for column, cell in enumerate(cells):
                if column in mono:
                    widget = _mono(str(cell), theme.FS_MD, theme.INK, 400)
                else:
                    widget = _text(str(cell), theme.SOFT, theme.FS_MD)
                grid.addWidget(widget, row, column)
        grid.setColumnStretch(len(table["head"]) - 1, 1)
        lay.addLayout(grid)
        return card

    def _changing(self, editing: dict) -> QFrame:
        """The last chapter: what a change does — the same words as the
        warning shown before the first change."""
        card, lay = _card()
        lay.setSpacing(12)
        lay.addWidget(_text(editing["lead"], theme.INK))
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        for index, (title, text) in enumerate(editing.get("points") or []):
            box = QVBoxLayout()
            box.setSpacing(2)
            head = label(title)
            head.setStyleSheet("font-weight: 700;")
            box.addWidget(head)
            box.addWidget(_text(text, theme.MUTE, theme.FS_MD))
            host = QWidget()
            host.setLayout(box)
            grid.addWidget(host, index // 2, index % 2, Qt.AlignmentFlag.AlignTop)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        if editing.get("points"):
            lay.addWidget(_text("Each rule that can change has its **Change…** button "
                                "above, where it is explained.", theme.FAINT, theme.FS_SM))
        return card

    def jump(self, anchor: str) -> None:
        """Scroll to a chapter."""
        target = self.anchors.get(anchor)
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if target is None or area is None or area.widget() is None:
            return
        top = target.mapTo(area.widget(), QPoint(0, 0)).y()
        area.verticalScrollBar().setValue(max(0, top - 12))

    def _rule_card(self, rule: dict) -> QFrame:
        card, lay = _card()
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(rule["title"].upper(), "sec-title"))
        top.addStretch(1)
        state = rule["state"]
        top.addWidget(Tag(convention_doc.STATE_TEXT[state].upper(),
                          getattr(theme, _STATE_HUE[state])))
        if rule["key"] in EDITABLE and state in ("editable", "locked"):
            change = btn("Change…", sm=True)
            change.setEnabled(state == "editable")
            change.clicked.connect(lambda _=False, k=rule["key"]: self.change(k))
            self.buttons[rule["key"]] = change
            top.addWidget(change)
        lay.addLayout(top)
        lay.addWidget(_mono(rule["pattern"], theme.FS_LG, theme.INK))
        lay.addWidget(_mono("e.g.  " + rule["example"], theme.FS_MD, theme.MUTE, 400))
        if rule.get("words"):
            words = QGridLayout()
            words.setContentsMargins(0, 8, 0, 0)
            words.setHorizontalSpacing(18)
            words.setVerticalSpacing(4)
            for row, (word, meaning) in enumerate(rule["words"]):
                words.addWidget(_mono(word, theme.FS_MD, theme.SOFT, 400), row, 0)
                words.addWidget(_text(meaning, theme.MUTE, theme.FS_MD), row, 1)
            words.setColumnStretch(1, 1)
            lay.addLayout(words)
        if rule["why"]:
            why = label(rule["why"], "faint small")
            why.setWordWrap(True)
            lay.addWidget(why)
        return card

    def _categories_card(self, table: dict | None = None) -> QFrame:
        """The asset categories — the one table of the page that is edited
        here: *Add category…*, and a remove button on those no asset uses."""
        meaning = {row[0]: row[3] for row in (table or {}).get("rows", []) if len(row) > 3}
        card, lay = _card()
        top = QHBoxLayout()
        top.addWidget(label("ASSET CATEGORIES", "sec-title"))
        top.addStretch(1)
        self.add = btn("Add category…", "plus", sm=True)
        self.add.setEnabled(not self.doc["prism"])
        self.add.clicked.connect(self.add_category)
        top.addWidget(self.add)
        lay.addLayout(top)
        folders = self.project.config.get("asset_category_folders", {}) or {}
        used = {}
        for asset in self.project.list_assets():
            used[asset.category] = used.get(asset.category, 0) + 1
        for code in self.project.convention.categories:
            row = QHBoxLayout()
            row.setSpacing(12)
            code_lab = _mono(code, theme.FS_MD, theme.INK)
            code_lab.setFixedWidth(70)
            row.addWidget(code_lab)
            folder_lab = _mono(str(folders.get(code, code)), theme.FS_MD, theme.MUTE, 400)
            folder_lab.setFixedWidth(130)
            row.addWidget(folder_lab)
            row.addWidget(_text(meaning.get(code, ""), theme.SOFT, theme.FS_MD), 1)
            count = used.get(code, 0)
            row.addWidget(label(f"{count} asset{'s' if count != 1 else ''}", "faint small"))
            remove = btn("", "x", sm=True, ghost=True)
            remove.setToolTip("A category in use stays" if count
                              else f"Remove the category {code}")
            remove.setEnabled(not count and not self.doc["prism"])
            remove.clicked.connect(lambda _=False, c=code: self.remove_category(c))
            self.remove_buttons[code] = remove
            row.addWidget(remove)
            lay.addLayout(row)
        return card

    # -- acting ---------------------------------------------------------------------

    def open_page(self) -> None:
        try:
            page = convention_html.write(self.project)
        except OSError as exc:
            self.win.toast_error(f"The page could not be written: {exc}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(page)))
        self.win.toast(f"Opened {page.name} in your browser")

    def _warned(self) -> bool:
        """The explanation, once per session and per project."""
        seen = getattr(self.win, "_convention_warned", set())
        key = str(self.project.root)
        if key in seen:
            return True
        if not ConventionWarning(self.win, self.project).exec():
            return False
        seen.add(key)
        self.win._convention_warned = seen
        return True

    def change(self, rule: str) -> None:
        if not self._warned():
            return
        dialog = EditRuleDialog(self.win, self.project, rule)
        if dialog.exec() and dialog.result_data is not None:
            self._save(dialog.result_data)

    def _save(self, data: dict) -> bool:
        try:
            changed = core_convention.save(self.project, data)
        except ConventionError as exc:
            self.win.toast_error(str(exc))
            return False
        if changed:
            self.win.toast("Naming convention changed: new names follow it from now on")
            self.on_change()
        self.rebuild()
        return True

    def reset_all(self) -> None:
        if not self._warned():
            return
        current = self.project.convention
        locked = core_convention.locks(self.project)
        data = {rule: (current.data[rule] if rule in locked else core_convention.DEFAULTS[rule])
                for rule in core_convention.RULES}
        self._save(data)

    def make_studio_default(self) -> None:
        """This project's names become what new projects start with."""
        settings = self.win.user_settings
        dialog = StudioDefaultDialog(self.win, self.project, settings)
        if not dialog.exec():
            return
        try:
            where = core_convention.save_studio_default(
                core_convention.snapshot(self.project), settings)
        except ConventionError as exc:
            self.win.toast_error(str(exc))
            return
        self.win.toast(f"New projects will start with these names · kept in {where}")
        self.rebuild()

    def add_category(self) -> None:
        if not self._warned():
            return
        dialog = AddCategoryDialog(self.win, self.project)
        if not dialog.exec() or dialog.result_data is None:
            return
        try:
            code = core_convention.add_category(self.project, **dialog.result_data)
        except ConventionError as exc:
            self.win.toast_error(str(exc))
            return
        self.win.toast(f"Category added · {code}")
        self.on_change()
        self.rebuild()

    def remove_category(self, code: str) -> None:
        try:
            core_convention.remove_category(self.project, code)
        except ConventionError as exc:
            self.win.toast_error(str(exc))
            return
        self.win.toast(f"Category removed · {code}")
        self.on_change()
        self.rebuild()


# -- dialogs ---------------------------------------------------------------------------

class ConventionWarning(Modal):
    """What changing a name rule does, said before anything is touched."""

    enter_accepts = False                # not something to approve by a stray Enter

    def __init__(self, parent, project):
        words = convention_doc.editing(bool(getattr(project, "is_prism", False)))
        super().__init__(parent, words["title"], eyebrow=getattr(project, "name", ""),
                         wide=True)
        lead = label(words["lead"])
        lead.setWordWrap(True)
        lead.setStyleSheet(f"font-size: {theme.FS_BASE}px;")
        self.body.addWidget(lead)
        for title, text in words["points"]:
            box = QVBoxLayout()
            box.setSpacing(2)
            head = label(title)
            head.setStyleSheet("font-weight: 700;")
            box.addWidget(head)
            body = label(text, "dim")
            body.setWordWrap(True)
            box.addWidget(body)
            host = QWidget()
            host.setLayout(box)
            self.body.addWidget(host)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.go = btn("I understand, change it", accent=True)
        self.go.clicked.connect(self.accept)
        self.foot.addWidget(self.go)


class StudioDefaultDialog(Modal):
    """Before a project's names become the studio's: what will be given to
    new projects, and where it is kept."""

    enter_accepts = False

    def __init__(self, parent, project, settings: dict):
        super().__init__(parent, "Make it the studio default",
                         eyebrow=getattr(project, "name", ""), wide=True)
        doc = convention_doc.build(project)
        protocol = doc["protocol"]
        lead = label(
            "New projects will start with THE PROTOCOL's own names again."
            if protocol else
            "New projects will start with the names of this project. Projects that "
            "already exist do not change.")
        lead.setWordWrap(True)
        self.body.addWidget(lead)
        if not protocol:
            for key in EDITABLE:
                rule = doc["rules"][key]
                row = QHBoxLayout()
                row.setSpacing(12)
                name = label(rule["title"], "dim")
                name.setFixedWidth(170)
                row.addWidget(name)
                row.addWidget(_mono(rule["pattern"], theme.FS_MD, theme.INK), 1)
                host = QWidget()
                host.setLayout(row)
                self.body.addWidget(host)
            cats = label("Categories   " + "  ".join(project.convention.categories), "dim")
            cats.setWordWrap(True)
            self.body.addWidget(cats)
        place = core_convention.studio_place(settings)
        shared = place != "this computer"
        self.where = label(
            f"Kept in {place}: every computer that points at this file follows."
            if shared else
            "Kept on this computer only. To share it with the studio, set a file in "
            "Settings → User → Preferences → Studio convention file first.", "faint small")
        self.where.setWordWrap(True)
        self.body.addWidget(self.where)
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.go = btn("Make it the default", accent=True)
        self.go.clicked.connect(self.accept)
        self.foot.addWidget(self.go)


class EditRuleDialog(Modal):
    """Change one rule: its fields, the name it gives as you type, and why
    not when it would not work."""

    TITLES = {"names": "Names typed by people", "asset": "Asset name", "shot": "Shot name",
              "scene": "Scene file", "export": "Exported file"}

    def __init__(self, parent, project, rule: str):
        super().__init__(parent, self.TITLES[rule], eyebrow="Naming convention", wide=True)
        self.project, self.rule = project, rule
        self.result_data = None
        self.conv = project.convention
        self.data = {r: dict(v) for r, v in self.conv.data.items()}
        self.edits: dict = {}
        self.pills: dict = {}
        values = self.data[rule]

        if rule == "names":
            self._pills("case", "Written as", [("camel", "camelCase", None),
                                               ("free", "Letters and digits", None)],
                        values["case"])
        elif rule == "shot":
            self._edit("sequence_prefix", "Sequence prefix", values["sequence_prefix"], "sq")
            self._edit("shot_prefix", "Shot prefix", values["shot_prefix"], "sh")
            self._pills("padding", "Digits", [(str(n), str(n), None) for n in (3, 4, 5)],
                        str(values["padding"]))
            self._pills("separator", "Between sequence and shot",
                        [("_", "_", None), ("-", "-", None)], values["separator"])
            self._edit("step", "Numbered by", str(values["step"]), "10")
        else:
            self._edit("template", "Pattern", values["template"],
                       core_convention.DEFAULTS[rule]["template"],
                       hint="words: " + _WORDS[rule])

        self.preview = _mono("", theme.FS_BASE, theme.INK)
        # always there, two lines tall: the dialog does not jump (nor cut the
        # words) when a problem shows up
        self.problem = label("", "small")
        self.problem.setWordWrap(True)
        self.problem.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.problem.setFixedHeight(theme.FS_SM * 3 + 4)
        self.problem.setStyleSheet(f"color: {theme.DANGER}; font-size: {theme.FS_SM}px;")
        self.body.addWidget(field("Gives", self.preview))
        self.body.addWidget(self.problem)

        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        back = btn("THE PROTOCOL's", ghost=True)
        back.setToolTip("Put this rule back to THE PROTOCOL's")
        back.clicked.connect(self._to_default)
        self.foot.addWidget(back)
        self.save = btn("Save", accent=True)
        self.save.clicked.connect(self._submit)
        self.foot.addWidget(self.save)
        self._sync()

    def _edit(self, key: str, title: str, text: str, placeholder: str, hint: str = "") -> None:
        edit = line_edit(placeholder, mono=True, text=text)
        edit.textChanged.connect(lambda _t: self._sync())
        self.edits[key] = edit
        self.body.addWidget(field(title, edit, hint))

    def _pills(self, key: str, title: str, options: list, value: str) -> None:
        pills = PillRow(options, value, mono=True)
        pills.changed.connect(lambda _v: self._sync())
        self.pills[key] = pills
        self.body.addWidget(field(title, pills))

    def candidate(self) -> dict:
        data = {r: dict(v) for r, v in self.data.items()}
        for key, edit in self.edits.items():
            text = edit.text().strip()
            if key in ("step",):
                data[self.rule][key] = int(text) if text.isdigit() else text
            else:
                data[self.rule][key] = text
        for key, pills in self.pills.items():
            value = pills.value()
            data[self.rule][key] = int(value) if key == "padding" else value
        return data

    def _sync(self) -> None:
        data = self.candidate()
        empty = "template" in self.edits and not self.edits["template"].text().strip()
        problems = core_convention.check(data, self.conv.categories,
                                         self.project.abbreviation).get(self.rule, [])
        if empty:
            problems = ["A pattern is needed"]
        ok = not problems
        for edit in self.edits.values():
            mark_state(edit, "" if ok else "error")
        self.problem.setText(problems[0] if problems else "")
        self.save.setEnabled(ok)
        if ok:
            sample = Convention(data, self.conv.categories, self.project.abbreviation)
            examples = sample.examples()
            shown = {"names": examples["asset"], "asset": examples["asset"],
                     "shot": examples["shot"], "scene": examples["scene"],
                     "export": examples["export"]}[self.rule]
            if self.rule == "asset" and "VARIANT" in sample.asset_template:
                shown += "      " + examples["variant"]
            self.preview.setText(shown)
        else:
            self.preview.setText("—")

    def _to_default(self) -> None:
        for key, value in core_convention.DEFAULTS[self.rule].items():
            if key in self.edits:
                self.edits[key].setText(str(value))
            elif key in self.pills:
                self.pills[key].set_value(str(value))
        self._sync()

    def _submit(self) -> None:
        if not self.save.isEnabled():
            return
        self.result_data = self.candidate()
        self.accept()


class AddCategoryDialog(Modal):
    """A new asset category: the code names carry, the folder its assets go in."""

    def __init__(self, parent, project):
        super().__init__(parent, "New asset category", eyebrow="Naming convention")
        self.project = project
        self.result_data = None
        self.code = line_edit("veh", mono=True)
        self.folder = line_edit("vehicle", mono=True)
        self.body.addWidget(field("Code", self.code, "what asset names carry"))
        self.body.addWidget(field("Folder", self.folder, "where its assets live"))
        self.preview = _mono("", theme.FS_BASE, theme.INK)
        self.body.addWidget(field("Gives", self.preview))
        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.save = btn("Add category", accent=True)
        self.save.clicked.connect(self._submit)
        self.foot.addWidget(self.save)
        self.code.textChanged.connect(lambda _t: self._sync())
        self.folder.textChanged.connect(lambda _t: self._sync())
        self.code.setFocus()
        self._sync()

    def _sync(self) -> None:
        code = self.code.text().strip()
        conv = self.project.convention
        ok = bool(core_convention._CATEGORY_RE.match(code)) and code not in conv.categories
        mark_state(self.code, "" if ok or not code else "error")
        self.save.setEnabled(ok)
        shown = "—"
        if ok:
            try:
                sample = Convention(conv.data, conv.categories + [code], conv.abbreviation)
                shown = sample.asset_name(code, "tank" if conv.case == "camel" else "Tank")
            except Exception:
                shown = "—"
        self.preview.setText(shown)

    def _submit(self) -> None:
        if not self.save.isEnabled():
            return
        self.result_data = {"code": self.code.text().strip(),
                            "folder": self.folder.text().strip()}
        self.accept()
