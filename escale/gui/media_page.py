"""Media page — per-department groups of renders / playblasts / movies / stills."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.gui import icons, theme
from escale.gui.browser import cap
from escale.gui.thumb import ThumbWidget
from escale.gui.widgets import (
    btn,
    ChipRow,
    clear_layout,
    ElidedLabel,
    EmptyState,
    FlowGridLayout,
    fmt_bytes,
    GroupHeader,
    KVRow,
    label,
    PathBar,
    rel_time,
    swap_widget,
    Tag,
    vstr,
)


def _frame_text(frames) -> str:
    if not frames:
        return ""
    a, b = frames
    return f"f{a}" if a == b else f"{a}–{b}"


class MediaCard(QFrame):
    clicked = Signal()
    played = Signal()

    def __init__(self, vm, item, selected: bool, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"MediaCard {{ background: {theme.PANEL};"
            f"border: {2 if selected else 1}px solid "
            f"{theme.RED if selected else theme.LINE}; border-radius: 12px; }}"
            + ("" if selected else
               f"MediaCard:hover {{ background: {theme.PANEL2}; }}"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        thumb_wrap = QWidget()
        tl = QVBoxLayout(thumb_wrap)
        tl.setContentsMargins(1, 1, 1, 0)
        thumb = ThumbWidget(vm.hue, 16 / 9,
                            image=item.path if item.type == "still" else None)
        thumb.set_radius(11)
        tl.addWidget(thumb)
        overlay = QHBoxLayout()
        overlay.setContentsMargins(8, 0, 8, 8)
        type_tag = QLabel(theme.TYPE_LABELS.get(item.type, item.type))
        type_tag.setStyleSheet(
            f"color: {theme.TYPE_COLORS.get(item.type, theme.MUTE)};"
            f"background: rgba(20,21,24,0.82); border-radius: 6px;"
            f"padding: 2px 8px; font-weight: 800; font-size: 10.5px;")
        overlay.addWidget(type_tag, 0, Qt.AlignmentFlag.AlignBottom)
        overlay.addStretch(1)
        if item.frames:
            frame_tag = QLabel(_frame_text(item.frames))
            frame_tag.setStyleSheet(
                f'color: white; background: rgba(20,21,24,0.7);'
                f'border-radius: 5px; padding: 1px 7px;'
                f'font-family: "{theme.MONO}"; font-size: 10.5px;')
            overlay.addWidget(frame_tag, 0, Qt.AlignmentFlag.AlignBottom)
        tl.addLayout(overlay)
        lay.addWidget(thumb_wrap)

        body = QVBoxLayout()
        body.setContentsMargins(12, 11, 12, 12)
        body.setSpacing(8)
        name = ElidedLabel(item.name)
        name.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: 12px; font-weight: 600;')
        body.addWidget(name)
        meta = QHBoxLayout()
        meta.setSpacing(7)
        meta.addWidget(Tag(item.dept, vm.hue))
        if item.version:
            meta.addWidget(label(vstr(item.version), "mono dim small"))
        meta.addStretch(1)
        meta.addWidget(label(fmt_bytes(item.size), "dim small"))
        body.addLayout(meta)
        lay.addLayout(body)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        self.clicked.emit()

    def mouseDoubleClickEvent(self, event) -> None:
        # no super(): QWidget's default re-sends the event as a press, which
        # would fire clicked (and a rebuild) a second time. Emit last.
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton:
            self.played.emit()


class MediaPage(QWidget):
    """Main column + media inspector."""

    open_requested = Signal(str)
    play_requested = Signal(object)

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.filter = "all"
        self.query = ""
        self.sel_id = None
        self._open_groups: dict[str, bool] = {}

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        main = QVBoxLayout()
        main.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.searched.connect(self._search)
        self._chips_host = QWidget()
        ch = QHBoxLayout(self._chips_host)
        ch.setContentsMargins(0, 0, 0, 0)
        self.pathbar.add_right(self._chips_host)
        main.addWidget(self.pathbar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        main.addWidget(self.scroll, 1)
        main_host = QWidget()
        main_host.setLayout(main)
        lay.addWidget(main_host, 1)

        self.insp = QWidget()
        self.insp.setFixedWidth(340)
        self.insp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.insp.setObjectName("insp")
        self.insp.setStyleSheet(f"#insp {{ background: {theme.PANEL}; }}")
        self._insp_lay = QVBoxLayout(self.insp)
        self._insp_lay.setContentsMargins(0, 0, 0, 0)
        self._insp_lay.setSpacing(0)
        wrap = QWidget()
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        line = QFrame()
        line.setFixedWidth(1)
        line.setStyleSheet(f"background: {theme.LINE};")
        wl.addWidget(line)
        wl.addWidget(self.insp)
        lay.addWidget(wrap)

    def reset(self) -> None:
        self.filter = "all"
        self.query = ""
        self.sel_id = None
        self._open_groups = {}

    def _search(self, text: str) -> None:
        self.query = text
        self.render_content()

    # ------------------------------------------------------------------

    def render(self) -> None:
        vm = self.win.entity
        crumbs = [{"label": self.win.pvm.name, "icon": "home"},
                  {"label": "Media", "icon": "film"}]
        if vm is not None:
            crumbs.append({"label": vm.full_name, "mono": True,
                           "icon": "cube" if vm.kind == "asset" else "clap"})
        self.pathbar.set_crumbs(crumbs)
        self.render_content()

    def render_content(self) -> None:
        vm = self.win.entity
        chips_lay = self._chips_host.layout()
        clear_layout(chips_lay)
        if vm is None:
            swap_widget(self.scroll, EmptyState(
                "film", "Choose an asset or shot to see its renders, "
                        "playblasts and movies."))
            self._render_insp(None, None)
            return

        media = vm.media
        counts = {t: sum(1 for m in media if m.type == t)
                  for t in ("render", "playblast", "mov", "still")}
        options = [("all", "All", len(media))] + [
            (t, theme.TYPE_LABELS[t] + "s", counts[t])
            for t in ("render", "playblast", "mov", "still") if counts[t]]
        chips = ChipRow(options, self.filter)
        chips.changed.connect(self._filter)
        chips_lay.addWidget(chips)

        shown = [m for m in media
                 if (self.filter == "all" or m.type == self.filter)
                 and (not self.query or self.query.lower() in m.name.lower())]
        cur = next((m for m in shown if id(m) == self.sel_id), None)
        if cur is None and shown:
            cur = shown[0]

        if not shown:
            swap_widget(self.scroll, EmptyState(
                "film", f"No media for this {vm.kind} yet. Render or playblast "
                        f"a version to see it here."))
            self._render_insp(vm, None)
            return

        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(4)
        dept_order = list(vm.dept_order) + ["media"]
        for dept in dept_order:
            items = [m for m in shown if m.dept == dept]
            if not items:
                continue
            open_ = self._open_groups.get(dept, True)
            head = GroupHeader(cap(dept), f"{len(items)} item{'s' if len(items) > 1 else ''}",
                               vm.hue, open_, flat=True)
            head.toggled.connect(lambda o, d=dept: self._toggle(d, o))
            lay.addWidget(head)
            if open_:
                grid_host = QWidget()
                grid = FlowGridLayout(230, 14)
                grid_host.setLayout(grid)
                for item in items:
                    card = MediaCard(vm, item, selected=cur is item)
                    card.clicked.connect(lambda m=item: self._select(m))
                    card.played.connect(lambda m=item: self.play_requested.emit(m))
                    grid.addWidget(card)
                lay.addWidget(grid_host)
                lay.addSpacing(14)
        lay.addStretch(1)
        swap_widget(self.scroll, host)
        self._render_insp(vm, cur)

    def _toggle(self, dept: str, open_: bool) -> None:
        self._open_groups[dept] = open_
        self.render_content()

    def _filter(self, value: str) -> None:
        self.filter = value
        self.render_content()

    def _select(self, item) -> None:
        self.sel_id = id(item)
        self.render_content()

    # ------------------------------------------------------------------

    def _render_insp(self, vm, item) -> None:
        clear_layout(self._insp_lay)
        if vm is None or item is None:
            self._insp_lay.addWidget(EmptyState(
                "film", "Media details appear here." if vm is None
                else "No media output yet."))
            return

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        thumb_wrap = QWidget()
        tl = QVBoxLayout(thumb_wrap)
        tl.setContentsMargins(16, 16, 16, 0)
        thumb = ThumbWidget(vm.hue, 16 / 9,
                            image=item.path if item.type == "still" else None,
                            big=True)
        thumb.set_radius(10)
        tl.addWidget(thumb)
        lay.addWidget(thumb_wrap)

        head = QVBoxLayout()
        head.setContentsMargins(18, 16, 18, 6)
        head.setSpacing(4)
        head.addWidget(label(theme.TYPE_LABELS.get(item.type, item.type).upper(),
                             "insp-kind"))
        t = label(item.name, "insp-title-mono")
        t.setWordWrap(True)
        head.addWidget(t)
        tags = QHBoxLayout()
        tags.setSpacing(8)
        tags.addWidget(Tag(item.dept, vm.hue))
        tags.addWidget(label(f"{rel_time(item.date)}", "dim small"))
        tags.addStretch(1)
        head.addLayout(tags)
        lay.addLayout(head)

        sec = QVBoxLayout()
        sec.setContentsMargins(18, 8, 18, 20)
        sec.setSpacing(2)
        if item.version:
            sec.addWidget(KVRow("Version", vstr(item.version), mono=True))
        if item.frames:
            sec.addWidget(KVRow("Frames", f"{item.frames[0]} – {item.frames[1]}",
                                mono=True))
        sec.addWidget(KVRow("Format", item.codec or "—", mono=True))
        if item.file_count > 1:
            sec.addWidget(KVRow("Files", item.file_count))
        sec.addWidget(KVRow("Size", fmt_bytes(item.size)))
        if item.aov:
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(6)
            for a in item.aov:
                chip = QLabel(a)
                chip.setStyleSheet(
                    f'font-family: "{theme.MONO}"; font-size: 11px;'
                    f"color: {theme.MUTE}; background: {theme.PANEL2};"
                    f"border-radius: 6px; padding: 3px 8px;")
                wl.addWidget(chip)
            wl.addStretch(1)
            sec.addWidget(KVRow("Passes", wrap))
        sec.addWidget(KVRow("Location", str(item.path.parent if item.path else ""),
                            mono=True, last=True))
        lay.addLayout(sec)
        lay.addStretch(1)
        scroll.setWidget(host)
        self._insp_lay.addWidget(scroll, 1)

        actions = QWidget()
        actions.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        actions.setStyleSheet(f"border-top: 1px solid {theme.LINE};")
        al = QHBoxLayout(actions)
        al.setContentsMargins(16, 12, 16, 12)
        al.setSpacing(8)
        folder = btn("Folder", "open")
        folder.clicked.connect(
            lambda: self.open_requested.emit(str(item.path.parent if item.path else "")))
        al.addWidget(folder, 10)
        play = btn("Play", "play", primary=True)
        play.clicked.connect(lambda: self.play_requested.emit(item))
        al.addWidget(play, 13)
        self._insp_lay.addWidget(actions)
