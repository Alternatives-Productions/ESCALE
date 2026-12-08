"""Inspector — right panel with Details / Activity for the current selection."""

from __future__ import annotations

from qtpy.QtCore import Qt, Signal
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from escale.core import filetypes
from escale.gui import theme
from escale.gui.browser import cap
from escale.gui.thumb import ThumbWidget, readable
from escale.gui.widgets import (
    breakable,
    edge,
    Avatar,
    btn,
    EmptyState,
    fmt_bytes,
    hline,
    KVRow,
    label,
    LatestTag,
    PathLine,
    exact_time,
    when_label,
    Pill,
    StatusPill,
    ProgressSegments,
    rel_time,
    set_cls,
    swap_widget,
    Tag,
    vstr,
)


class TimelineEntry(QWidget):
    clicked = Signal()

    def __init__(self, version, pad: int, latest: bool, wip: bool,
                 selected: bool, first: bool, last: bool, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"TimelineEntry {{ background: {theme.SELECT if selected else 'transparent'};"
            f"border-radius: {theme.RADIUS}px; }}"
            + ("" if selected else
               f"TimelineEntry:hover {{ background: {theme.HOVER}; }}"))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(10)

        rail = QWidget()
        rail.setFixedWidth(20)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        top_line = QFrame()
        top_line.setFixedSize(2, 13)
        top_line.setStyleSheet(
            f"background: {'transparent' if first else theme.LINE};")
        rl.addWidget(top_line, 0, Qt.AlignmentFlag.AlignHCenter)
        dot = QFrame()
        dot.setFixedSize(10, 10)
        dot.setStyleSheet(
            f"background: {theme.WARN if wip else theme.OK};"
            f"border: 2px solid {theme.PANEL}; border-radius: 5px;")      # round: half of 10
        rl.addWidget(dot, 0, Qt.AlignmentFlag.AlignHCenter)
        bottom_line = QFrame()
        bottom_line.setFixedWidth(2)
        bottom_line.setStyleSheet(
            f"background: {'transparent' if last else theme.LINE};")
        rl.addWidget(bottom_line, 1, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(rail)

        body = QVBoxLayout()
        body.setContentsMargins(0, 8, 0, 14)
        body.setSpacing(5)
        top = QHBoxLayout()
        top.setSpacing(7)
        top.addWidget(Avatar(version.user or "?", 20))
        top.addWidget(label(version.user or "—", "strong small"))
        top.addWidget(label("saved", "dim small"))
        top.addWidget(label(vstr(version.version, pad), "mono small"))
        if latest:
            top.addWidget(LatestTag())
        top.addStretch(1)
        body.addLayout(top)
        if version.comment:
            msg = label(version.comment, "small")
            msg.setWordWrap(True)
            body.addWidget(msg)
        meta = label(f"{rel_time(version.date)} · {fmt_bytes(version.size)}", "dim small")
        meta.setToolTip(exact_time(version.date))
        body.addWidget(meta)
        lay.addLayout(body, 1)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        # emit last: the handler may rebuild the view and delete us
        self.clicked.emit()


class Inspector(QWidget):
    """340px right panel (.insp)."""

    # a version is a Version (major, minor), not a whole number: sent as it is
    file_picked = Signal(object)
    open_requested = Signal(str)
    publish_requested = Signal()
    save_requested = Signal()

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.tab = "details"
        self.setFixedWidth(theme.INSPECTOR_W)      # the shared grip changes it
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"Inspector {{ background: {theme.PANEL}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)

        actions = QWidget()
        actions.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        edge(actions, "top")
        actions.setFixedHeight(theme.FOOTER_H)     # level with the page's own footer
        al = QHBoxLayout(actions)
        al.setContentsMargins(theme.GUTTER - 2, 0, theme.GUTTER - 2, 0)
        al.setSpacing(theme.SPACE)
        self._open_btn = btn("Open", "open")
        self._open_btn.setToolTip("Open the selected file — or the folder of what is selected")
        self._open_btn.clicked.connect(self._open)
        al.addWidget(self._open_btn)
        pub = btn("Publish", "box")
        pub.setToolTip("Publish the latest version of this task to the Export tab")
        pub.clicked.connect(self.publish_requested.emit)
        al.addWidget(pub)
        save = btn("Save version", "save", primary=True)
        save.setToolTip("Save the next version of this task (Ctrl+S)")
        save.clicked.connect(self.save_requested.emit)
        al.addWidget(save, 1)                 # the main action takes what is left
        lay.addWidget(actions)

    # ------------------------------------------------------------------

    def _open(self) -> None:
        win = self.win
        file = win.selected_file()
        self.open_requested.emit(str(file.path if file else
                                     (win.entity.path if win.entity else "")))

    def render(self) -> None:
        win = self.win
        if win.entity is None:
            swap_widget(self.scroll, EmptyState(
                "info", "Select something to see its details."), key=None)
            return

        vm = win.entity
        sel = win.sel or {}
        dept = sel.get("dept") or win.nav.get("dept")
        task = sel.get("task") or win.nav.get("task")
        versions = vm.versions_for(dept, task)
        file = win.selected_file()
        pad = win.pvm.version_padding

        if file is not None:
            title = file.filename
            kind = "Scene file"
        elif sel.get("type") == "task" or task:
            title = task
            kind = "Task"
        elif sel.get("type") == "dept" or dept:
            title = cap(dept)
            kind = "Department"
        else:
            title = vm.full_name
            kind = "Asset" if vm.kind == "asset" else "Shot"
        mono_title = file is not None or kind == "Task"

        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # a picture only when there is a real one (the scene's preview, the
        # asset's thumbnail): a generated placeholder took 185 px to say nothing
        picture = (vm.file_preview(file.path) if file is not None else None) \
            or vm.thumbnail_image()
        if not readable(picture):
            picture = None
        if picture is not None:
            thumb_wrap = QWidget()
            tl = QVBoxLayout(thumb_wrap)
            tl.setContentsMargins(16, 16, 16, 0)
            thumb = ThumbWidget(vm.hue, 16 / 9, image=picture, big=True)
            thumb.set_radius(theme.RADIUS)
            tl.addWidget(thumb)
            lay.addWidget(thumb_wrap)

        head = QVBoxLayout()
        head.setContentsMargins(18, 16 if picture is not None else 22, 18, 6)
        head.setSpacing(4)
        head.addWidget(label(kind.upper(), "insp-kind"))
        t = label(breakable(title) if mono_title else title,
                  "insp-title-mono" if mono_title else "insp-title")
        t.setWordWrap(True)
        t.setToolTip(title)
        head.addWidget(t)
        tags = QHBoxLayout()
        tags.setSpacing(8)
        tags.addWidget(Tag(vm.sub if vm.kind == "asset" else vm.sequence, vm.hue,
                           mono=vm.kind == "shot"))
        tags.addWidget(self._status_pill(vm, sel, dept, task, file))
        tags.addStretch(1)
        head.addLayout(tags)
        lay.addLayout(head)

        # tabs
        tabs = QWidget()
        tabs_l = QHBoxLayout(tabs)
        tabs_l.setContentsMargins(18, 8, 18, 0)
        tabs_l.setSpacing(4)
        for tid, text in (("details", "Details"),
                          ("activity", f"Activity  {len(versions) or ''}".rstrip())):
            b = QPushButton(text)
            on = self.tab == tid
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none;"
                f"border-bottom: 2px solid {theme.ACCENT if on else 'transparent'};"
                f"color: {theme.INK if on else theme.MUTE}; font-weight: 600;"
                f"padding: 9px 10px; }}"
                f"QPushButton:hover {{ color: {theme.INK}; }}")
            b.clicked.connect(lambda _=False, i=tid: self._set_tab(i))
            tabs_l.addWidget(b)
        tabs_l.addStretch(1)
        lay.addWidget(tabs)
        lay.addWidget(hline())

        sec = QVBoxLayout()
        sec.setContentsMargins(18, 14, 18, 20)
        sec.setSpacing(2)
        if self.tab == "details":
            self._details(sec, vm, sel, dept, task, file, pad)
        else:
            self._activity(sec, vm, dept, task, versions, file, pad)
        lay.addLayout(sec)
        lay.addStretch(1)
        # the same subject redrawn keeps its scroll; another one starts at the top
        subject = (vm.id, dept, task, sel.get("filename") or sel.get("version"), self.tab)
        swap_widget(self.scroll, host, key=subject)

    # ------------------------------------------------------------------

    def _set_tab(self, tab: str) -> None:
        self.tab = tab
        self.render()

    def _status_pill(self, vm, sel, dept, task, file) -> Pill:
        win = self.win
        if dept and (task or sel.get("type") == "dept" or not task):
            # a file has no status of its own: its task's pill is shown
            pill = StatusPill(vm.status_of(dept, task))
            pill.menu_requested.connect(
                lambda pos: win.browser.status_menu_at(pos, vm, dept, task))
            return pill
        last = vm.latest_version()
        if last is None:
            return Pill("Todo", "todo")
        wip = win.version_is_wip(vm, dept, task, last)
        return Pill("In progress" if wip else "Approved", "warn" if wip else "ok")

    def _details(self, sec, vm, sel, dept, task, file, pad) -> None:
        if file is not None:
            kind = filetypes.detect(file.path)
            sec.addWidget(KVRow("Type", f"{kind.label}  ·  {kind.extension}" if kind.extension
                                else kind.label))
            sec.addWidget(KVRow("Version", vstr(file.version, pad) if file.version is not None
                                else "—", mono=True))
            if not getattr(file, "conforms", True):
                warn = label("Name outside the naming convention — listed, not versioned", "small")
                warn.setStyleSheet(f"color: {theme.WARN}; font-size: {theme.FS_SM}px;")
                warn.setWordWrap(True)
                sec.addWidget(KVRow("Naming", warn))
            sec.addWidget(KVRow("Comment", file.comment or "—"))
            userw = QWidget()
            ul = QHBoxLayout(userw)
            ul.setContentsMargins(0, 0, 0, 0)
            ul.setSpacing(8)
            ul.addWidget(Avatar(file.user or "?", 18))
            ul.addWidget(label(file.user or "—"))
            ul.addStretch(1)
            sec.addWidget(KVRow("Saved by", userw))
            when = when_label(file.date, "")
            sec.addWidget(KVRow("Date", when))
            sec.addWidget(KVRow("Size", fmt_bytes(file.size)))
            sec.addWidget(KVRow("Department", cap(dept)))
            sec.addWidget(KVRow("Task", task, mono=True))
            sec.addWidget(KVRow("Location", PathLine(file.path.parent), last=True,
                                stacked=True))
            return

        prog_wrap = QVBoxLayout()
        prog_wrap.setSpacing(10)
        prog_head = QHBoxLayout()
        prog_head.addWidget(label("Completion", "strong"))
        prog_head.addStretch(1)
        c = vm.completion
        prog_head.addWidget(label(f"{c['done']}/{c['total']} approved", "dim small"))
        prog_wrap.addLayout(prog_head)
        prog_wrap.addWidget(ProgressSegments(vm.dept_status, c["pct"]))
        sec.addLayout(prog_wrap)
        sec.addSpacing(10)
        sec.addWidget(hline())

        sec.addWidget(KVRow("Name", vm.full_name, mono=True))
        if vm.kind == "asset":
            sec.addWidget(KVRow("Type", vm.sub))
        else:
            seq_label = next((s["label"] for s in self.win.pvm.sequences
                              if s["code"] == vm.sequence), "")
            sec.addWidget(KVRow("Type", seq_label or vm.sequence))
            if vm.frames:
                start = int(self.win.pvm.project.config.get("start_frame", 1001))
                sec.addWidget(KVRow(
                    "Frame range",
                    f"{start} – {start + int(vm.frames)}  ({vm.frames} f)", mono=True))
        sec.addWidget(KVRow("Versions", vm.total_versions))
        last = vm.latest_version()
        sec.addWidget(KVRow(
            "Last update",
            f"{rel_time(last.date)} by {last.user}" if last and last.user
            else (rel_time(last.date) if last else "—")))
        if dept:
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(8)
            wl.addWidget(label(cap(dept)))
            pill = StatusPill(vm.status_of(dept))
            pill.menu_requested.connect(
                lambda pos: self.win.browser.status_menu_at(pos, vm, dept))
            wl.addWidget(pill)
            wl.addStretch(1)
            sec.addWidget(KVRow("Department", wrap))
        if task:
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(8)
            name = label(task)
            set_cls(name, "mono")
            wl.addWidget(name)
            pill = StatusPill(vm.status_of(dept, task))
            pill.menu_requested.connect(
                lambda pos: self.win.browser.status_menu_at(pos, vm, dept, task))
            wl.addWidget(pill)
            wl.addStretch(1)
            sec.addWidget(KVRow("Task", wrap))
        where = vm.path
        if dept:                       # the folder of what is selected, not only the asset's
            try:
                where = (vm.entity.scenefiles_path(dept, task) if task
                         else vm.entity.department_path(dept))
            except Exception:          # a layout this entity does not have: stay on the asset
                where = vm.path
        sec.addWidget(KVRow("Location", PathLine(where), last=True, stacked=True))

    def _activity(self, sec, vm, dept, task, versions, file, pad) -> None:
        if not versions:
            sec.addWidget(label(
                "Open a task to see who saved what, and when.", "dim small"))
            return
        ordered = list(reversed(versions))
        for i, v in enumerate(ordered):
            wip = self.win.version_is_wip(vm, dept, task, v)
            entry = TimelineEntry(
                v, pad, latest=i == 0, wip=wip,
                selected=bool(file and file.version == v.version),
                first=i == 0, last=i == len(ordered) - 1)
            entry.clicked.connect(
                lambda ver=v.version: self.file_picked.emit(ver))
            sec.addWidget(entry)
