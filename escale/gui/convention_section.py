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

from qtpy.QtCore import QEvent, QPoint, QUrl, Qt
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                            QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from escale.core import convention as core_convention
from escale.core import convention_doc, convention_html
from escale.core.convention import Convention, ConventionError
from escale.gui import theme
from escale.gui.dialogs import Modal, PillRow, field, line_edit, mark_state
from escale.gui.widgets import Tag, breakable, btn, clear_layout, label

EDITABLE = ("names", "asset", "shot", "scene", "version", "export", "render")
_CODE = re.compile(r"`([^`]+)`")
_STRONG = re.compile(r"\*\*([^*]+)\*\*")
_EM = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_STATE_HUE = {"editable": "OK", "locked": "AMBER", "fixed": "FAINT", "reference": "BLUE"}
_WORDS = {
    "asset": "$PROJECT_ABBR   $CATEGORY   $NAME   [_$VARIANT]",
    "scene": "$ENTITY   $DEPT   $TASK",
    "export": "$ENTITY   $PRODUCT   $PROJECT_ABBR",
    "render": "[$PROJECT_ABBR_]   $ENTITY   $IDENTIFIER   $VERSION   [_$TYPE]",
}


LINE = 1.45                  # a line of text is this many times its size, at least
PROSE_W = 780                # a paragraph is not read comfortably wider than this
PROSE_LINE = 118             # the air between the lines of a paragraph, in percent
_PIECE = re.compile(r"([A-Za-z0-9#$<>]+|[^A-Za-z0-9#$<>]+)")


def _line(size: int) -> int:
    """The least height of one line of text of *size*: a label is never
    given less, whatever the layout around it is short of."""
    return int(round(size * LINE)) + 2


def _mono(text: str, size: int, color: str, weight: int = 600,
          fold: bool = False) -> QLabel:
    """A short name or code, in the monospace face. It can be selected and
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
    lab.setMinimumHeight(_line(size))
    return lab


class Name(QLabel):
    """A pattern or a file name on a row of its own. It never pushes the
    page wider than the window: while it fits it is plain text that can be
    selected and copied; when the row is too narrow it folds at its
    ``_ . -`` (and can no longer be selected — the fold uses invisible
    characters that must not end up in a copied name). With *tone*, the
    signs between the words are drawn quieter than the words."""

    def __init__(self, text: str, size: int, color: str, weight: int = 600,
                 tone: bool = False, parent=None):
        super().__init__(parent)
        self.plain, self._color, self._tone = str(text), color, tone
        self._folded = None
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setStyleSheet(f'font-family: "{theme.MONO}"; font-size: {size}px; '
                           f"font-weight: {weight}; color: {color};")
        self.setMinimumWidth(0)
        self.setMinimumHeight(_line(size))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._draw(False)

    def _markup(self, folded: bool) -> str:
        out = []
        for piece in _PIECE.findall(self.plain):
            word = bool(re.match(r"[A-Za-z0-9#$<>]", piece))
            shown = html.escape(breakable(piece) if folded and not word else piece)
            if self._tone and not word:
                out.append(f'<span style="color:{theme.FAINT}; font-weight:400;">{shown}</span>')
            else:
                out.append(shown)
        return "".join(out)

    def _draw(self, folded: bool) -> None:
        if folded == self._folded:
            return
        self._folded = folded
        self.setText(self._markup(folded))
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction if folded
            else Qt.TextInteractionFlag.TextSelectableByMouse)

    def resizeEvent(self, event) -> None:        # noqa: N802 - Qt's name
        super().resizeEvent(event)
        self.ensurePolished()
        self._draw(self.fontMetrics().horizontalAdvance(self.plain) > self.width())


def _rich(text: str) -> str:
    """The document's three marks (`code`, **strong**, *emphasis*) as the
    rich text a label draws; anything else is shown as typed."""
    out = html.escape(str(text), quote=False)
    out = _CODE.sub(lambda m: f"<span style=\"font-family:'{theme.MONO}'; "
                              f"color:{theme.INK};\">{m.group(1)}</span>", out)
    out = _STRONG.sub(lambda m: f'<b style="color:{theme.INK};">{m.group(1)}</b>', out)
    return _EM.sub(r"<i>\1</i>", out)


def _text(text: str, color: str | None = None, size: int | None = None,
          prose: bool = False) -> QLabel:
    """A paragraph of the convention: wraps, can be selected. *prose* keeps
    it to a width that reads comfortably, and airs its lines."""
    size = size or theme.FS_BASE
    body = _rich(text)
    if prose:
        body = f'<p style="line-height:{PROSE_LINE}%; margin:0;">{body}</p>'
    lab = QLabel(body)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setWordWrap(True)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lab.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    lab.setStyleSheet(f"color: {color or theme.SOFT}; font-size: {size}px;")
    lab.setMinimumHeight(_line(size))
    if prose:
        lab.setMaximumWidth(PROSE_W)
    return lab


def _card(name: str = "card", extra: str = "") -> tuple:
    card = QFrame()
    card.setObjectName(name)
    card.setStyleSheet(
        f"#{name} {{ background: {theme.PANEL}; border: 1px solid {theme.LINE};"
        f"border-radius: {theme.RADIUS_LG}px; {extra} }}")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(18, 14, 18, 16)
    lay.setSpacing(6)
    return card, lay


class ConventionSection(QWidget):
    """The page's content; rebuilt from the project after every change."""

    def __init__(self, window, on_change=None, parent=None):
        super().__init__(parent)
        self.win = window
        self.on_change = on_change or (lambda: None)
        self.buttons: dict = {}              # rule -> its Change button
        self.remove_buttons: dict = {}       # category code -> its remove button
        self.anchors: dict = {}              # chapter id -> the widget that opens it
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(14)
        self.build()

    @property
    def project(self):
        return self.win.pvm.project

    def resizeEvent(self, event) -> None:        # noqa: N802 - Qt's name
        """Keep the page as tall as its text needs at this width. Without
        it, a narrower window (more lines per paragraph) left the page too
        short and the tables paid for it: their rows were squeezed until
        the text was cut in half."""
        super().resizeEvent(event)
        self._fit_height()

    def event(self, event) -> bool:               # noqa: A003 - Qt's name
        """A line of the page changed after it was laid out (a long name
        that folds once its row has its width): the height the page needs
        changed with it. Worked out again here, or the rows of the card
        under it are squeezed until their second line is cut."""
        done = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            self._fit_height()
        return done

    def _needed_height(self) -> int:
        """The height the page needs at its width — counted the way the
        layout really lays its lines out. Qt's own total asks every line
        for its height at the page's full width; a paragraph kept to a
        readable width (`PROSE_W`) is narrower than that and takes more
        lines, so the total came out too short and the cards, which can
        shrink, paid the difference: their rows were cut."""
        lay = self._lay
        margins = lay.contentsMargins()
        width = self.width() - margins.left() - margins.right()
        total, lines = margins.top() + margins.bottom(), 0
        for index in range(lay.count()):
            item = lay.itemAt(index)
            if item.spacerItem() is not None:
                total += item.sizeHint().height()
                continue
            if item.isEmpty():
                continue
            if item.hasHeightForWidth():
                fits = max(item.minimumSize().width(),
                           min(width, item.maximumSize().width()))
                total += max(item.heightForWidth(fits), item.minimumSize().height())
            else:
                total += item.sizeHint().height()
            lines += 1
        total += lay.spacing() * max(0, lines - 1)
        return max(total, lay.totalHeightForWidth(self.width()))

    def _fit_height(self) -> None:
        if self._lay.hasHeightForWidth() and self.width() > 0:
            needed = self._needed_height()
            if needed != self.minimumHeight():
                self.setMinimumHeight(needed)

    # -- drawing ------------------------------------------------------------------

    def chapters(self) -> list:
        """``[(id, title)]`` — the places of the page, in order."""
        return ([("glance", "At a glance")]
                + [(c["id"], c["title"]) for c in self.doc["chapters"]]
                + [("changing", self.doc["editing"]["title"])])

    def parts(self) -> dict:
        """``{chapter id: part}`` for the first chapter of each part of THE
        PROTOCOL (naming, statuses, folders): where a list of the chapters
        starts a new group."""
        out, last = {}, None
        for chapter in self.doc["chapters"]:
            part = chapter.get("part")
            if part and part != last:
                out[chapter["id"]] = part
                last = part
        return out

    def build(self) -> None:
        doc = convention_doc.build(self.project)
        self.doc = doc
        self.anchors = {}
        self._lay.addWidget(self._header(doc))
        self._lay.addWidget(self._glance(doc))
        for number, chapter in enumerate(doc["chapters"], 1):
            self._lay.addWidget(self._chapter_head(chapter["id"], chapter["title"], number))
            for kind, value in chapter["blocks"]:
                widget = self._block(kind, value)
                if widget is not None:
                    self._lay.addWidget(widget)
        self._lay.addWidget(self._chapter_head("changing", doc["editing"]["title"]))
        self._lay.addWidget(self._changing(doc["editing"]))
        self._guard_lines()
        self._fit_height()

    def _guard_lines(self) -> None:
        """Every one-line label keeps the height of its line, whatever the
        layout around it is short of: a caption or a table head is never
        cut either."""
        for lab in self.findChildren(QLabel):
            if lab.minimumHeight() == 0 and not lab.wordWrap():
                lab.ensurePolished()
                lab.setMinimumHeight(lab.sizeHint().height())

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

    def _header(self, doc: dict) -> QWidget:
        """The top of the page: what this is, for which project, whether it
        was changed — and what can be done with the whole of it."""
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 6)
        lay.setSpacing(8)
        eyebrow = label(doc["eyebrow"].upper())
        eyebrow.setStyleSheet(f"color: {theme.ACCENT}; font-size: {theme.FS_XS}px; "
                              "font-weight: 700; letter-spacing: 2px;")
        lay.addWidget(eyebrow)
        title = label("Naming convention")
        title.setStyleSheet(f"font-size: {theme.FS_XL}px; font-weight: 700;")
        title.setMinimumHeight(_line(theme.FS_XL))
        lay.addWidget(title)
        lay.addWidget(_text(doc["lead"], theme.MUTE, theme.FS_BASE, prose=True))

        chips = QHBoxLayout()
        chips.setSpacing(6)
        if doc["project"]:
            chips.addWidget(Tag(doc["project"], theme.SOFT))
            chips.addWidget(Tag(doc["abbreviation"], theme.SOFT, mono=True))
        if doc["prism"]:
            chips.addWidget(Tag("PRISM'S NAMES", theme.BLUE))
        elif doc["protocol"]:
            chips.addWidget(Tag("UNCHANGED", theme.FAINT))
        else:
            chips.addWidget(Tag("CHANGED · " + ", ".join(doc["changed_titles"]), theme.AMBER))
        chips.addStretch(1)
        lay.addLayout(chips)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 8, 0, 0)
        actions.setSpacing(8)
        self.web = btn("Open as a web page", "open")
        self.web.setToolTip("The same page as one file, to send, share or print")
        self.web.clicked.connect(self.open_page)
        actions.addWidget(self.web)
        same = core_convention.is_studio_default(self.project, self.win.user_settings)
        self.studio = btn("Studio default" if same else "Make it the studio default")
        self.studio.setEnabled(not same and not doc["prism"])
        self.studio.setToolTip(
            "New projects already start with these names" if same
            else "New projects will start with this project's names")
        self.studio.clicked.connect(self.make_studio_default)
        actions.addWidget(self.studio)
        self.reset = btn("THE PROTOCOL's names", "refresh", ghost=True)
        self.reset.setToolTip("Put every rule that can still change back to THE PROTOCOL")
        self.reset.setVisible(any(r in doc["changed"] for r in EDITABLE) and not doc["prism"])
        self.reset.clicked.connect(self.reset_all)
        actions.addWidget(self.reset)
        self.rename = btn("Rename existing files…", ghost=True)
        self.rename.setToolTip("List the scene files and publishes that do not carry the "
                               "name the convention gives today, and rename them")
        self.rename.setEnabled(not doc["prism"])
        self.rename.clicked.connect(self.rename_existing)
        actions.addWidget(self.rename)
        actions.addStretch(1)
        lay.addLayout(actions)
        return host

    def _chapter_head(self, anchor: str, title: str, number: int = 0) -> QWidget:
        """A chapter opens on a band of its own colour: the eye finds the
        chapters before it reads them."""
        host = QWidget()
        outer = QVBoxLayout(host)
        outer.setContentsMargins(0, 20, 0, 2)
        band = QFrame()
        band.setObjectName("chapter")
        band.setStyleSheet(
            f"#chapter {{ background: {theme.PANEL2}; border: none;"
            f"border-left: 3px solid {theme.BLUE};"
            f"border-top-right-radius: {theme.RADIUS}px;"
            f"border-bottom-right-radius: {theme.RADIUS}px; }}")
        row = QHBoxLayout(band)
        row.setContentsMargins(14, 9, 14, 9)
        row.setSpacing(12)
        if number:
            row.addWidget(_mono(f"{number:02d}", theme.FS_MD, theme.BLUE, 600))
        name = label(title)
        name.setStyleSheet(f"font-size: {theme.FS_LG}px; font-weight: 700;")
        name.setMinimumHeight(_line(theme.FS_LG))
        row.addWidget(name)
        row.addStretch(1)
        outer.addWidget(band)
        self.anchors[anchor] = host
        return host

    def _glance(self, doc: dict) -> QFrame:
        """Every kind of name on one table — the part most people come for,
        so it is the one that stands out: a lit edge, larger patterns, and
        each line leads to its chapter."""
        card, lay = _card("glance", f"border: 1px solid {theme.LINE2}; "
                                    f"border-top: 2px solid {theme.ACCENT};")
        lay.setContentsMargins(0, 0, 0, 6)
        lay.setSpacing(0)
        self.anchors["glance"] = card
        self.glance_links = {}
        head = QWidget()
        head.setObjectName("glanceHead")
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setStyleSheet(f"#glanceHead {{ background: {theme.PANEL2}; }}")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(18, 12, 18, 12)
        hl.setSpacing(12)
        title = label("At a glance")
        title.setStyleSheet(f"font-size: {theme.FS_LG}px; font-weight: 700;")
        title.setMinimumHeight(_line(theme.FS_LG))
        hl.addWidget(title)
        hl.addWidget(label("every kind of name, its pattern and an example", "faint small"))
        hl.addStretch(1)
        lay.addWidget(head)
        for index, line in enumerate(doc["glance"]):
            if index:
                lay.addWidget(self._hairline())
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(18, 9, 18, 9)
            rl.setSpacing(18)
            link = QPushButton(line["thing"])
            link.setCursor(Qt.CursorShape.PointingHandCursor)
            link.setToolTip("Go to this chapter")
            link.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; text-align: left;"
                f"color: {theme.BLUE}; font-weight: 600; font-size: {theme.FS_BASE}px;"
                f"padding: 0; }} QPushButton:hover {{ color: {theme.INK}; }}")
            link.setMinimumHeight(_line(theme.FS_BASE))
            link.clicked.connect(lambda _=False, a=line["anchor"]: self.jump(a))
            self.glance_links[line["anchor"]] = link
            rl.addWidget(link, 3, Qt.AlignmentFlag.AlignTop)
            rl.addWidget(Name(line["pattern"], theme.FS_BASE, theme.INK, 600, tone=True), 7)
            rl.addWidget(Name(line["example"], theme.FS_MD, theme.MUTE, 400), 7)
            lay.addWidget(row)
        return card

    def _block(self, kind: str, value):
        """One block of a chapter (``core/convention_doc.py``) as a widget."""
        if kind == "p":
            return _text(value, prose=True)
        if kind == "note":
            return _text(value, theme.FAINT, theme.FS_SM, prose=True)
        if kind == "rule":
            return self._rule_card(value)
        if kind == "list":
            host = QWidget()
            lay = QVBoxLayout(host)
            lay.setContentsMargins(4, 0, 0, 0)
            lay.setSpacing(8)
            for item in value:
                row = QHBoxLayout()
                row.setSpacing(10)
                dot = label("•", "faint")
                dot.setFixedWidth(10)
                dot.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                row.addWidget(dot)
                row.addWidget(_text(item, prose=True), 1)
                row.addStretch(0)
                lay.addLayout(row)
            return host
        if kind == "examples":
            host = QWidget()
            lay = QVBoxLayout(host)
            lay.setContentsMargins(4, 0, 0, 0)
            lay.setSpacing(5)
            for name, what in value:
                lay.addWidget(Name(name, theme.FS_MD, theme.INK, 400))
                if what:
                    caption = label(what, "faint small")
                    caption.setContentsMargins(0, 0, 0, 4)
                    lay.addWidget(caption)
            return host
        if kind == "path":
            card, lay = _card()
            lay.addWidget(label("ON DISK", "sec-title"))
            lay.addWidget(Name(value, theme.FS_MD, theme.INK, 400, tone=True))
            return card
        if kind == "table":
            if value.get("caption") == "Categories":       # the one table that is edited
                return self._categories_card(value)
            return self._table(value)
        if kind == "tree":
            return self._tree(value)
        return None

    TREE_INDENT = 18                # one level of a folder tree, in pixels
    TREE_NAMES = 300                # the room the names take, before what they are

    def _tree(self, tree: dict) -> QFrame:
        """A folder tree: each folder or file on its line, pushed in by its
        depth, with what it is beside it."""
        card, lay = _card()
        lay.setSpacing(8)
        if tree.get("caption"):
            caption = label(tree["caption"])
            caption.setStyleSheet("font-weight: 700;")
            lay.addWidget(caption)
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(5)
        for row, (depth, name, what) in enumerate(tree["rows"]):
            host = QWidget()
            inner = QHBoxLayout(host)
            inner.setContentsMargins(self.TREE_INDENT * int(depth), 0, 0, 0)
            inner.setSpacing(0)
            inner.addWidget(Name(str(name), theme.FS_MD, theme.INK, 400))
            host.setFixedWidth(self.TREE_NAMES)
            grid.addWidget(host, row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(_text(str(what), theme.MUTE, theme.FS_SM), row, 1)
            grid.setRowMinimumHeight(row, _line(theme.FS_MD))
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        return card

    def _table(self, table: dict) -> QFrame:
        card, lay = _card()
        lay.setSpacing(8)
        if table.get("caption"):
            caption = label(table["caption"])
            caption.setStyleSheet("font-weight: 700;")
            lay.addWidget(caption)
        mono = set(table.get("mono") or ())
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(6)
        columns = len(table["head"])
        for column, text in enumerate(table["head"]):
            head = label(text.upper(), "sec-title")
            head.setStyleSheet(f"color: {theme.BLUE};")
            grid.addWidget(head, 0, column)
        grid.addWidget(self._hairline(), 1, 0, 1, columns)
        for row, cells in enumerate(table["rows"], 2):
            for column, cell in enumerate(cells):
                if column in mono:
                    widget = _mono(str(cell), theme.FS_MD, theme.INK, 400)
                else:
                    widget = _text(str(cell), theme.SOFT, theme.FS_MD)
                grid.addWidget(widget, row, column)
            grid.setRowMinimumHeight(row, _line(theme.FS_MD))    # a row is a line, at least
        grid.setColumnStretch(columns - 1, 1)
        lay.addLayout(grid)
        return card

    def _changing(self, editing: dict) -> QFrame:
        """The last chapter: what a change does — the same words as the
        warning shown before the first change."""
        card, lay = _card()
        lay.setSpacing(12)
        lay.addWidget(_text(editing["lead"], theme.INK, prose=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        for index, (title, text) in enumerate(editing.get("points") or []):
            box = QVBoxLayout()
            box.setSpacing(2)
            head = label(title)
            head.setStyleSheet("font-weight: 700;")
            head.setMinimumHeight(_line(theme.FS_BASE))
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

    # -- moving in the page ------------------------------------------------------------

    def _area(self):
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        return area if area is not None and area.widget() is not None else None

    def _top_of(self, anchor: str, area) -> int:
        return self.anchors[anchor].mapTo(area.widget(), QPoint(0, 0)).y()

    def jump(self, anchor: str) -> None:
        """Scroll to a chapter."""
        area = self._area()
        if anchor not in self.anchors or area is None:
            return
        area.verticalScrollBar().setValue(max(0, self._top_of(anchor, area) - 12))

    def current(self, value: int | None = None) -> str:
        """The chapter being read: the last one whose start is above the
        upper part of the view (the page's own list of chapters lights it)."""
        area = self._area()
        if area is None or not self.anchors:
            return "glance"
        bar = area.verticalScrollBar()
        value = bar.value() if value is None else value
        if value >= bar.maximum() > 0:
            return list(self.anchors)[-1]            # the end of the page: its last chapter
        found = "glance"
        for anchor in self.anchors:
            if self._top_of(anchor, area) <= value + 80:
                found = anchor
        return found

    def _rule_card(self, rule: dict) -> QFrame:
        card, lay = _card()
        top = QHBoxLayout()
        top.setSpacing(8)
        name = label(rule["title"].upper(), "sec-title")
        name.setStyleSheet(f"color: {theme.BLUE};")
        top.addWidget(name)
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
        lay.addWidget(Name(rule["pattern"], theme.FS_LG, theme.INK, 600, tone=True))
        example = QHBoxLayout()
        example.setSpacing(10)
        example.addWidget(label("e.g.", "faint small"), 0, Qt.AlignmentFlag.AlignTop)
        example.addWidget(Name(rule["example"], theme.FS_MD, theme.MUTE, 400), 1)
        lay.addLayout(example)
        if rule.get("words"):
            words = QGridLayout()
            words.setContentsMargins(0, 8, 0, 0)
            words.setHorizontalSpacing(18)
            words.setVerticalSpacing(4)
            for row, (word, meaning) in enumerate(rule["words"]):
                words.addWidget(_mono(word, theme.FS_MD, theme.SOFT, 400), row, 0)
                words.addWidget(_text(meaning, theme.MUTE, theme.FS_MD), row, 1)
                words.setRowMinimumHeight(row, _line(theme.FS_MD))
            words.setColumnStretch(1, 1)
            lay.addLayout(words)
        if rule["why"]:
            why = label(rule["why"], "faint small")
            why.setWordWrap(True)
            why.setMinimumHeight(_line(theme.FS_SM))
            lay.addWidget(why)
        return card

    def _categories_card(self, table: dict | None = None) -> QFrame:
        """The asset categories — the one table of the page that is edited
        here: *Add category…*, and a remove button on those no asset uses."""
        meaning = {row[0]: row[3] for row in (table or {}).get("rows", []) if len(row) > 3}
        card, lay = _card()
        top = QHBoxLayout()
        name = label("ASSET CATEGORIES", "sec-title")
        name.setStyleSheet(f"color: {theme.BLUE};")
        top.addWidget(name)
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

    def rename_existing(self) -> None:
        """Rename what already exists to the rules of today — after showing
        the list (``core/rename.py``). Never automatic: a renamed file is a
        changed path."""
        from escale.core import rename as core_rename

        items = core_rename.plan(self.project)
        if not items:
            self.win.toast_info("Every scene file and publish already carries the "
                                "convention's name")
            return
        dialog = RenameDialog(self.win, self.project, items)
        if not dialog.exec():
            return
        result = core_rename.apply(self.project, items)
        done, failed = len(result["renamed"]), len(result["failed"])
        if failed:
            first, why = result["failed"][0]
            self.win.toast_error(f"{done} renamed, {failed} could not be: "
                                 f"{first.old_name} ({why})")
        else:
            self.win.toast(f"{done} file{'s' if done != 1 else ''} renamed to the convention")
        self.on_change()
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


class RenameDialog(Modal):
    """Before existing files are renamed: every file with the name it has
    and the name it would get, what is left alone and why, and what a
    rename costs."""

    enter_accepts = False
    SHOWN = 120                    # lines listed; the rest is counted

    def __init__(self, parent, project, items: list):
        super().__init__(parent, "Rename existing files",
                         eyebrow=getattr(project, "name", ""), wide=True)
        self.todo = [item for item in items if not item.skip]
        self.left = [item for item in items if item.skip]
        count = len(self.todo)
        lead = _text(
            f"**{count} file{'s' if count != 1 else ''}** "
            f"{'does' if count == 1 else 'do'} not carry the name the convention gives "
            "today. Their versions, their notes and their place stay the same: only the "
            "name changes.", theme.INK)
        self.body.addWidget(lead)
        warn = _text(
            "A renamed file is a changed path: a scene that points at one of these "
            "publishes, or a package built from it, will not find it any more. Do it when "
            "nobody has these files open.", theme.AMBER, theme.FS_MD)
        self.body.addWidget(warn)

        holder = QWidget()
        rows = QVBoxLayout(holder)
        rows.setContentsMargins(0, 0, 8, 0)
        rows.setSpacing(8)
        self.rows = []
        for item in (self.todo + self.left)[:self.SHOWN]:
            box = QVBoxLayout()
            box.setSpacing(1)
            box.addWidget(label(f"{item.entity}  ·  {item.where}", "faint small"))
            # the name it has, then the name it gets, each on its own line:
            # two long names side by side fold in the middle of a word
            box.addWidget(Name(item.old_name, theme.FS_SM, theme.FAINT, 400))
            if item.skip:
                box.addWidget(label("left alone: " + item.skip, "faint small"))
            else:
                box.addWidget(Name("→  " + item.new_name, theme.FS_SM, theme.INK, 600))
            host = QWidget()
            host.setLayout(box)
            rows.addWidget(host)
            self.rows.append((item.old_name, "" if item.skip else item.new_name))
        more = len(items) - self.SHOWN
        if more > 0:
            rows.addWidget(label(f"+ {more} more", "faint small"))
        rows.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(holder)
        scroll.setFixedHeight(min(340, 62 * max(2, len(self.rows)) + 12))
        self.body.addWidget(scroll)
        if self.left:
            kept = len(self.left)
            self.body.addWidget(label(
                f"{kept} file{'s' if kept != 1 else ''} left alone (shown in grey, with "
                "the reason).", "faint small"))

        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        self.go = btn(f"Rename {count} file{'s' if count != 1 else ''}", accent=True)
        self.go.setEnabled(count > 0)
        self.go.clicked.connect(self.accept)
        self.foot.addWidget(self.go)


class EditRuleDialog(Modal):
    """Change one rule: its fields, the name it gives as you type, and why
    not when it would not work."""

    TITLES = {"names": "Names typed by people", "asset": "Asset name", "shot": "Shot name",
              "scene": "Scene file", "version": "Version", "export": "Exported file",
              "render": "Render"}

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
        elif rule == "version":
            digits = lambda options: [(str(n), str(n), None) for n in options]   # noqa: E731
            self._pills("major_digits", "Digits of the major (a new take)",
                        digits(core_convention.MAJOR_DIGITS), str(values["major_digits"]))
            self._pills("minor_digits", "Digits of the minor (the everyday save)",
                        digits(core_convention.MINOR_DIGITS), str(values["minor_digits"]))
            self._pills("counter_digits", "Digits of the render and media counter",
                        digits(core_convention.COUNTER_DIGITS), str(values["counter_digits"]))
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
            data[self.rule][key] = int(value) if value.isdigit() else value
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
                     "export": examples["export"], "render": examples["render"],
                     "version": f"{examples['version']}      publish  "
                                f"{sample.version_text(2, 3)}      render  "
                                f"{examples['counter']}"}[self.rule]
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
