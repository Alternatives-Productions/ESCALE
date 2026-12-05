"""Protocol page — THE PROTOCOL reference (naming convention, statuses,
folder hierarchy) browsed like a small vault: chapters and notes in a tree
on the left, the note rendered on the right. Content comes from
:mod:`escale.core.protocol` (built-in notes, or the user's own folder)."""

from __future__ import annotations

import logging
from pathlib import Path

from qtpy.QtCore import Qt
from qtpy.QtGui import QFont
from qtpy.QtWidgets import (
    QHBoxLayout,
    QPlainTextEdit,
    QScrollArea,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from escale.core import protocol as core_protocol
from escale.gui import theme
from escale.gui.sidebar import FolderRow
from escale.gui.widgets import EmptyState, PathBar, btn, hline, label, swap_widget

log = logging.getLogger(__name__)


class ProtocolPage(QWidget):
    """Tree of chapters/notes | rendered Markdown."""

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.root: Path | None = None
        self.builtin = True
        self.tree: list = []
        self.current: Path | None = None
        self._open: set[str] = set()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.editing = False
        self.pathbar = PathBar()
        self.pathbar.search.hide()
        self.pathbar.jumped.connect(self._jump)
        folder_btn = btn("Open folder", "open")
        folder_btn.clicked.connect(
            lambda: self.win.open_path(str(self.root)) if self.root else None)
        self.pathbar.add_right(folder_btn)
        self._edit_btn = btn("Edit", "file")
        self._edit_btn.clicked.connect(self._begin_edit)
        self.pathbar.add_right(self._edit_btn)
        self._cancel_btn = btn("Cancel", ghost=True)
        self._cancel_btn.clicked.connect(self._cancel_edit)
        self.pathbar.add_right(self._cancel_btn)
        self._save_btn = btn("Save note", "check", primary=True)
        self._save_btn.clicked.connect(self._save_edit)
        self.pathbar.add_right(self._save_btn)
        lay.addWidget(self.pathbar)

        body = QHBoxLayout()
        body.setSpacing(0)
        nav_host = QWidget()
        nav_host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        nav_host.setObjectName("protoNav")
        nav_host.setStyleSheet(
            f"#protoNav {{ background: {theme.SIDE}; border-right: 1px solid {theme.LINE}; }}")
        nav_host.setFixedWidth(260)
        nav_lay = QVBoxLayout(nav_host)
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(0)
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        nav_lay.addWidget(self.nav_scroll, 1)
        self.source = label("", "faint small")
        self.source.setWordWrap(True)
        self.source.setContentsMargins(14, 8, 14, 12)
        nav_lay.addWidget(self.source)
        body.addWidget(nav_host)

        # right: header zone (chapter eyebrow + title) over the note / editor
        right = QWidget()
        right.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        right.setStyleSheet(f"background: {theme.BG};")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        head = QWidget()
        hl = QVBoxLayout(head)
        hl.setContentsMargins(38, 26, 38, 18)
        hl.setSpacing(6)
        self._eyebrow = label("", "insp-kind")
        self._eyebrow.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px; letter-spacing: 2px;'
            f"color: {theme.RED}; font-weight: 700;")
        hl.addWidget(self._eyebrow)
        self._title = label("")
        self._title.setStyleSheet(f"font-size: {theme.FS_XL}px; font-weight: 700;")
        self._title.setWordWrap(True)
        hl.addWidget(self._title)
        self._meta = label("", "faint small")
        hl.addWidget(self._meta)
        rl.addWidget(head)
        rl.addWidget(hline())

        self.stack = QStackedWidget()
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.view.setFrameShape(QTextBrowser.Shape.NoFrame)
        self.view.setStyleSheet(
            f"QTextBrowser {{ background: {theme.BG}; color: {theme.INK}; border: none;"
            f"padding: 18px 38px 40px 38px; font-size: {theme.FS_BASE}px; }}")
        self.view.document().setDefaultStyleSheet(_doc_css())
        self.stack.addWidget(self.view)
        self.editor = QPlainTextEdit()
        self.editor.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        mono = QFont(theme.MONO)
        mono.setPixelSize(theme.FS_MD)
        self.editor.setFont(mono)
        self.editor.setStyleSheet(
            f"QPlainTextEdit {{ background: {theme.PANEL}; color: {theme.INK};"
            f"border: none; padding: 18px 38px; selection-background-color: {theme.RED}; }}")
        self.editor.setTabStopDistance(28)
        self.stack.addWidget(self.editor)
        rl.addWidget(self.stack, 1)
        body.addWidget(right, 1)
        lay.addLayout(body, 1)
        self._sync_buttons()

    # -- rendering -----------------------------------------------------------

    def render(self) -> None:
        self.root, self.builtin = core_protocol.root(self.win.user_settings)
        self.tree = core_protocol.tree(self.root)
        all_notes = core_protocol.notes(self.root)
        if self.current is None or not any(n.path == self.current for n in all_notes):
            self.current = all_notes[0].path if all_notes else None
            if self.current is not None:
                for parent in self.current.parents:
                    self._open.add(str(parent))
        self._render_crumbs()
        self._render_tree()
        self._render_note()
        self.source.setText(
            "Built-in copy · point the tab at your own notes in Settings → "
            "Preferences → Protocol folder" if self.builtin
            else f"Your notes · {self.root}")

    def _render_crumbs(self) -> None:
        crumbs = [{"label": self.win.pvm.name, "icon": "home"},
                  {"label": "Protocol", "icon": "book"}]
        if self.current is not None and self.root is not None:
            rel = self.current.relative_to(self.root)
            for part in rel.parts[:-1]:
                crumbs.append({"label": core_protocol.split_title(part)[1], "icon": "folder"})
            crumbs.append({"label": core_protocol.split_title(self.current.stem)[1],
                           "icon": "file"})
        self.pathbar.set_crumbs(crumbs)

    def _jump(self, index: int) -> None:
        if index <= 1:
            self.current = None
            self.render()

    def _render_tree(self) -> None:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(8, 10, 8, 12)
        lay.setSpacing(1)
        if not self.tree:
            lay.addWidget(EmptyState("book", "No notes in this folder."))
        self._add_nodes(lay, self.tree, 0)
        lay.addStretch(1)
        swap_widget(self.nav_scroll, host)

    def _add_nodes(self, lay, nodes, depth: int) -> None:
        for node in nodes:
            if node.is_dir:
                open_ = node.id in self._open
                row = FolderRow(node.title, count=len(node.children), depth=depth,
                                open_=open_, hue=theme.FAINT)
                row.toggled.connect(lambda n=node: self._toggle(n))
                lay.addWidget(row)
                if open_:
                    self._add_nodes(lay, node.children, depth + 1)
            else:
                on = node.path == self.current
                row = FolderRow(node.title, depth=depth, leaf=True, kind="note",
                                hue=theme.RED if on else None)
                row.set_on(on)
                row.clicked.connect(lambda n=node: self._pick(n))
                lay.addWidget(row)

    def _toggle(self, node) -> None:
        if node.id in self._open:
            self._open.discard(node.id)
        else:
            self._open.add(node.id)
        self._render_tree()

    def _pick(self, node) -> None:
        if self.editing:
            self._cancel_edit()
        log.debug("protocol note -> %s", node.path)
        self.current = node.path
        self.render()

    def _render_note(self) -> None:
        if self.current is None or self.root is None:
            self._eyebrow.setText("THE PROTOCOL")
            self._title.setText("Pick a note")
            self._meta.setText("")
            self.view.setMarkdown("*Pick a note on the left.*")
            return
        try:
            text = core_protocol.read(self.current, self.root)
        except ValueError as exc:
            text = f"# Not available\n\n{exc}"
        chapter = core_protocol.split_title(self.current.parent.name)[1] \
            if self.current.parent != self.root else "THE PROTOCOL"
        title, body = _split_heading(text, core_protocol.split_title(self.current.stem)[1])
        self._eyebrow.setText(chapter.upper())
        self._title.setText(title)
        words = len(body.split())
        self._meta.setText(f"{self.current.name}  ·  ~{max(1, words // 180)} min read")
        self.view.setMarkdown(body)
        self.view.verticalScrollBar().setValue(0)

    # -- editing -------------------------------------------------------------

    def _sync_buttons(self) -> None:
        self._edit_btn.setVisible(not self.editing and self.current is not None)
        self._cancel_btn.setVisible(self.editing)
        self._save_btn.setVisible(self.editing)
        self.stack.setCurrentWidget(self.editor if self.editing else self.view)

    def _begin_edit(self) -> None:
        if self.current is None or self.root is None:
            return
        try:
            self.editor.setPlainText(core_protocol.raw(self.current, self.root))
        except (OSError, ValueError) as exc:
            self.win.toast(f"Cannot open the note: {exc}")
            return
        log.debug("protocol edit: %s", self.current)
        self.editing = True
        self._sync_buttons()
        self.editor.setFocus()

    def _cancel_edit(self) -> None:
        self.editing = False
        self._sync_buttons()

    def _save_edit(self) -> None:
        if self.current is None or self.root is None:
            return
        try:
            core_protocol.write(self.current, self.editor.toPlainText(), self.root)
        except (OSError, ValueError) as exc:
            log.warning("protocol note not saved: %s", exc)
            self.win.toast(f"Cannot save: {exc}")
            return
        self.editing = False
        self._sync_buttons()
        self.win.toast(f"Saved {self.current.name}")
        self.render()


def _split_heading(text: str, fallback: str) -> tuple[str, str]:
    """Take the first ``# Title`` line out of the note (the header zone shows
    it); returns (title, rest)."""
    lines = text.lstrip("\n").split("\n")
    if lines and lines[0].startswith("# "):
        return lines[0][2:].strip(), "\n".join(lines[1:]).lstrip("\n")
    return fallback, text


def _doc_css() -> str:
    """How a note reads: bold in red, roomy headings, tinted tables and code."""
    return (
        f"h1 {{ font-size: {theme.FS_XL}px; font-weight: 700; color: {theme.INK};"
        f"margin-top: 30px; margin-bottom: 14px; }}"
        f"h2 {{ font-size: {theme.FS_LG}px; font-weight: 700; color: {theme.INK};"
        f"margin-top: 34px; margin-bottom: 12px; }}"
        f"h3 {{ font-size: {theme.FS_MD}px; font-weight: 700; color: {theme.RED}; letter-spacing: 1px;"
        f"margin-top: 26px; margin-bottom: 8px; }}"
        f"p {{ color: {theme.INK}; line-height: 150%; margin-top: 8px; margin-bottom: 12px; }}"
        f"li {{ color: {theme.INK}; line-height: 150%; margin-bottom: 5px; }}"
        f"strong, b {{ color: {theme.RED}; font-weight: 700; }}"
        f"em {{ color: {theme.MUTE}; }}"
        f"code {{ font-family: '{theme.MONO}'; color: {theme.WARN}; background: {theme.PANEL}; }}"
        f"pre {{ font-family: '{theme.MONO}'; font-size: {theme.FS_MD}px; background: {theme.PANEL};"
        f"color: {theme.MUTE}; padding: 14px; margin-top: 12px; margin-bottom: 18px; }}"
        f"blockquote {{ background: {theme.PANEL}; color: {theme.MUTE}; padding: 10px 14px;"
        f"margin-top: 12px; margin-bottom: 12px; }}"
        f"table {{ border-collapse: collapse; margin-top: 10px; margin-bottom: 20px; }}"
        f"th {{ background: {theme.PANEL2}; color: {theme.RED}; font-size: {theme.FS_XS}px;"
        f"letter-spacing: 1px; padding: 7px 12px; border: 1px solid {theme.LINE}; }}"
        f"td {{ padding: 6px 12px; border: 1px solid {theme.LINE}; }}"
        f"a {{ color: {theme.SHOT_HUE}; }}"
        f"hr {{ color: {theme.LINE}; }}"
    )
