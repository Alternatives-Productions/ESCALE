"""Landing page — the first screen: create a project, browse one, or jump
back into a recent one. Background video (``assets/media/intro.mp4``,
machine-local, never committed) with a generative fallback backdrop.

The video is NOT shown through a ``QVideoWidget``: that widget is a native
window container, and Qt stacks those above every sibling widget no matter
the z-order — the cards and buttons ended up hidden behind the footage.
Instead frames are pulled from a ``QVideoSink`` and painted in
``paintEvent`` like any other backdrop, so the shade and the content stay
on top.
"""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import QPointF, QRectF, QSize, Qt, QUrl, Signal
from qtpy.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient
from qtpy.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import escale
from escale.core import layout as core_layout
from escale.core import prism as core_prism
from escale.core import user_settings as core_user
from escale.core.exceptions import EscaleError, ProjectNotFoundError
from escale.core.config import Config
from escale.core.project import Project
from escale.gui import icons, theme
from escale.gui.dialogs import Modal, NewProjectDialog, PillRow, field, line_edit
from escale.gui.widgets import btn, label, fit_to_screen

BG = "#0B0B0F"
CARD_BG = "rgba(16,16,20,0.62)"
CARD_BG_HOVER = "rgba(24,24,30,0.78)"

INTRO_VIDEO = theme.ASSETS_DIR / "media" / "intro.mp4"


class OptCard(QPushButton):
    """Landing action card: icon block top, title + subtitle bottom."""

    def __init__(self, icon_name: str, title: str, sub: str,
                 primary: bool = False, parent=None):
        super().__init__(parent)
        self._primary = primary
        self.setFixedSize(248, 160)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        ico = QLabel()
        ico.setFixedSize(38, 38)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setPixmap(icons.icon_pixmap(icon_name, "#FFFFFF" if primary else theme.INK, 18, 1.9))
        ico.setStyleSheet(
            f"background: rgba(255,255,255,{0.16 if primary else 0.06});"
            f"border: 1px solid rgba(255,255,255,{0.22 if primary else 0.10});"
            f"border-radius: {theme.RADIUS}px;")
        lay.addWidget(ico)
        lay.addStretch(1)
        t = label(title)
        t.setStyleSheet(f"font-weight: 700; font-size: {theme.FS_BASE}px; background: transparent;")
        lay.addWidget(t)
        s = label(sub)
        s.setWordWrap(True)
        s.setStyleSheet(
            f"color: {'rgba(255,255,255,0.78)' if primary else theme.MUTE};"
            f"font-size: {theme.FS_MD}px; background: transparent;")
        lay.addWidget(s)
        if primary:
            self.setStyleSheet(
                "OptCard { background: rgba(224,37,44,0.85);"
                f"border: 1px solid rgba(224,37,44,0.9); border-radius: {theme.RADIUS_LG}px;"
                "text-align: left; }"
                "OptCard:hover { background: rgba(224,37,44,0.95); }")
        else:
            self.setStyleSheet(
                f"OptCard {{ background: {CARD_BG};"
                f"border: 1px solid {theme.LINE}; border-radius: {theme.RADIUS_LG}px;"
                f"text-align: left; }}"
                f"OptCard:hover {{ background: {CARD_BG_HOVER};"
                f"border-color: {theme.LINE2}; }}")


class LandingSettingsDialog(Modal):
    """User settings reachable before any project is open."""

    def __init__(self, parent):
        super().__init__(parent, "Settings", "User", wide=True)
        self.settings = core_user.load()
        s = self.settings

        row = QHBoxLayout()
        row.setSpacing(14)
        self._name = line_edit(text=s.get("display_name", ""))
        row.addWidget(field("Display name", self._name), 1)
        self._login = line_edit(text=s.get("login", ""), mono=True)
        row.addWidget(field("Login", self._login, "used in file metadata"), 1)
        host = QWidget()
        host.setLayout(row)
        self.body.addWidget(host)

        self._dcc = {}
        for key, name in (("houdini", "Houdini"), ("maya", "Maya"),
                          ("nuke", "Nuke"), ("resolve", "Resolve")):
            edit = line_edit(text=s.get("dcc", {}).get(key, ""), mono=True)
            self._dcc[key] = edit
            self.body.addWidget(field(name, edit))

        prefs = s.get("preferences", {})
        self._size = PillRow([(x, f"{x}px", None) for x in ("13", "14", "15", "16")],
                             str(int(float(prefs.get("text_size", 14.5)))), mono=True)
        self.body.addWidget(field("Base text size", self._size, "applies on restart"))

        cancel = btn("Cancel", ghost=True)
        cancel.clicked.connect(self.reject)
        self.foot.addWidget(cancel)
        save = btn("Save", accent=True)
        save.clicked.connect(self._save)
        self.foot.addWidget(save)

    def _save(self) -> None:
        s = self.settings
        s["display_name"] = self._name.text()
        s["login"] = self._login.text()
        s.setdefault("dcc", {}).update(
            {k: e.text() for k, e in self._dcc.items()})
        s.setdefault("preferences", {})["text_size"] = float(self._size.value())
        core_user.save(s)
        self.accept()


class Landing(QWidget):
    """Full-window start screen."""

    project_opened = Signal(object)   # Project

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ESCALE")
        self.setMinimumSize(760, 560)
        fit_to_screen(self, *theme.LANDING_SIZE)
        self.setStyleSheet(f"background: {BG};")

        self._video = None      # QVideoSink while footage is active
        self._player = None
        self._frame = None      # latest decoded frame as a QImage
        if INTRO_VIDEO.exists():
            self._setup_video()

        # overlay: shade + grain over the video, transparent to the mouse
        self._overlay = _Shade(self)
        self._overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        # content
        self._content = QWidget(self)
        self._content.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(self._content)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        center = QVBoxLayout()
        center.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center.setSpacing(0)

        title = QLabel("ESCALE")
        font = title.font()
        font.setFamily(theme.SANS)
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 19)
        title.setFont(font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # font-size/weight via QSS (it outranks setFont); letter-spacing has
        # no QSS property, so it survives on the widget font above
        title.setStyleSheet(
            f"color: {theme.INK}; background: transparent;"
            f"font-size: {theme.FS_DISPLAY}px; font-weight: 700; margin-left: 19px;")
        center.addWidget(title)

        tag = QLabel("PIPELINE · USD-FIRST · PROTOCOL NAMING")
        tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tag.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px; letter-spacing: 3px;'
            f"color: {theme.MUTE}; background: transparent; margin-top: 12px;")
        center.addWidget(tag)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        cards.setAlignment(Qt.AlignmentFlag.AlignCenter)
        create = OptCard("plus", "Create a new project",
                         "Scaffold a fresh project structure", primary=True)
        create.clicked.connect(self._create)
        cards.addWidget(create)
        browse = OptCard("folderOpen", "Browse projects",
                         "Open one from disk or the share")
        browse.clicked.connect(self._browse)
        cards.addWidget(browse)
        center.addSpacing(40)
        center.addLayout(cards)

        self._recent_row = QHBoxLayout()
        self._recent_row.setSpacing(8)
        self._recent_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center.addSpacing(18)
        center.addLayout(self._recent_row)
        self._fill_recents()

        outer.addLayout(center, 1)

        foot = QHBoxLayout()
        foot.setContentsMargins(18, 0, 18, 14)
        settings = QPushButton("  Settings")
        settings.setIcon(icons.icon("gear", theme.MUTE, 16))
        settings.setIconSize(QSize(16, 16))
        settings.setCursor(Qt.CursorShape.PointingHandCursor)
        settings.setStyleSheet(
            f"QPushButton {{ color: {theme.MUTE}; background: rgba(16,16,20,0.55);"
            f"border: 1px solid {theme.LINE}; border-radius: {theme.RADIUS}px;"
            f"padding: 7px 12px 7px 9px; font-weight: 600; font-size: {theme.FS_MD}px; }}"
            f"QPushButton:hover {{ color: {theme.INK}; border-color: {theme.LINE2}; }}")
        settings.clicked.connect(self._settings)
        foot.addWidget(settings)
        foot.addStretch(1)
        credit = QLabel("MADE BY THOMAS SPONY — ALTE AND AZOTH "
                        "FOR ALTERNATIVES PRODUCTIONS")
        credit.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px; letter-spacing: 1.5px;'
            f"color: {theme.FAINT}; background: transparent;")
        foot.addWidget(credit)
        foot.addStretch(1)
        build = QLabel(f"BUILD {escale.__version__}")
        build.setStyleSheet(
            f'font-family: "{theme.MONO}"; font-size: {theme.FS_XS}px; letter-spacing: 1.5px;'
            f"color: {theme.MUTE}; background: transparent;")
        foot.addWidget(build)
        outer.addLayout(foot)

    # -- video / backdrop ---------------------------------------------------

    def _setup_video(self) -> None:
        try:
            from qtpy.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
        except ImportError:
            return
        self._video = QVideoSink(self)
        self._video.videoFrameChanged.connect(self._on_frame)
        self._player = QMediaPlayer(self)
        audio = QAudioOutput(self)
        audio.setMuted(True)
        self._audio = audio
        self._player.setAudioOutput(audio)
        self._player.setVideoSink(self._video)
        self._player.setSource(QUrl.fromLocalFile(str(INTRO_VIDEO)))
        try:
            self._player.setLoops(QMediaPlayer.Loops.Infinite)
        except AttributeError:  # older Qt bindings
            self._player.mediaStatusChanged.connect(self._loop)
        self._player.play()

    def _loop(self, status) -> None:
        from qtpy.QtMultimedia import QMediaPlayer
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._player.setPosition(0)
            self._player.play()

    def _on_frame(self, frame) -> None:
        if not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        self._frame = image
        self.update()

    def resizeEvent(self, event) -> None:
        rect = self.rect()
        self._overlay.setGeometry(rect)
        self._content.setGeometry(rect)
        super().resizeEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(BG))
        if self._video is not None and self._frame is not None:
            # cover the window, keep aspect (KeepAspectRatioByExpanding)
            img = self._frame
            scale = max(w / img.width(), h / img.height())
            dw, dh = img.width() * scale, img.height() * scale
            target = QRectF((w - dw) / 2, (h - dh) / 2, dw, dh)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(target, img)
        elif self._video is None:
            # generative backdrop when there is no video
            glow = QRadialGradient(QPointF(w * 0.5, h * 0.42), max(w, h) * 0.55)
            c = QColor(theme.RED)
            c.setAlphaF(0.12)
            glow.setColorAt(0, c)
            glow.setColorAt(1, QColor(0, 0, 0, 0))
            p.fillRect(self.rect(), glow)
            p.setPen(QPen(QColor(255, 255, 255, 7), 1))
            for x in range(0, w, 44):
                p.drawLine(x, 0, x, h)
            for y in range(0, h, 44):
                p.drawLine(0, y, w, y)
        p.end()

    # -- recents / actions ----------------------------------------------------

    def _fill_recents(self) -> None:
        from escale.gui.widgets import clear_layout
        clear_layout(self._recent_row)
        recents = [r for r in core_user.load().get("recent_projects", [])
                   if isinstance(r, dict) and Path(str(r.get("root", ""))).exists()]
        if not recents:
            return
        lab = QLabel("Recent")
        lab.setStyleSheet(
            f"color: {theme.MUTE}; font-size: {theme.FS_MD}px; background: transparent;")
        self._recent_row.addWidget(lab)
        for r in recents[:3]:
            b = QPushButton(f'  {r.get("name", "?")}')
            chip = QLabel(str(r.get("abbr", "")))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ color: {theme.MUTE}; background: rgba(16,16,20,0.55);"
                f"border: 1px solid {theme.LINE}; border-radius: {theme.RADIUS}px;"
                f"padding: 5px 10px; font-weight: 600; font-size: {theme.FS_MD}px; }}"
                f"QPushButton:hover {{ color: {theme.INK}; border-color: {theme.LINE2}; }}")
            # abbr chip drawn as rich text is not supported in QPushButton;
            # prefix the mono abbreviation instead
            b.setText(f'{r.get("abbr", "")} · {r.get("name", "?")}')
            b.clicked.connect(lambda _=False, root=r.get("root"): self._open_root(root))
            self._recent_row.addWidget(b)

    def _adopt_prism(self, root: str):
        """*root* is a Prism project ESCALE never opened: say what would be
        added (one file) and, on Yes, adopt it. Returns the project or None."""
        try:
            found = core_prism.describe(root)
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Open project", str(exc))
            return None
        target = f"{found['folders']['pipeline']}/project_config.yaml"
        answer = QMessageBox.question(
            self, "Prism project",
            f"\"{found['name']}\" is a Prism project "
            f"({found['assets']} assets, {found['shots']} shots found).\n\n"
            f"To open it, ESCALE adds one file: {target}\n"
            "Nothing of Prism's is moved, renamed or edited, and Prism keeps "
            "working on the project. ESCALE then reads and saves with Prism's "
            "own names.\n\nAdd the file and open the project?")
        if answer != QMessageBox.StandardButton.Yes:
            return None
        try:
            return core_prism.adopt(root)
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Open project", str(exc))
            return None

    def _open_prism(self, picked: str):
        """*picked* is not an ESCALE project: open it as a Prism project
        (adopting it on the first time), or say that it is neither. The
        pipeline folder of a project may be picked instead of the project."""
        try:
            root = core_prism.locate(picked)
            if root is None:
                QMessageBox.warning(
                    self, "Open project",
                    f"No project found in {picked}\n\n"
                    "ESCALE looked for its own project_config.yaml and for a "
                    "Prism project (pipeline.json, pipeline.yml or pipeline.ini "
                    "in the project's pipeline folder) and found neither.\n"
                    "Pick the project's top folder.")
                return None
            if core_prism.is_prism_project(root):
                return self._adopt_prism(str(root))
            return Project.load(root)                  # adopted earlier
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Open project", str(exc))
            return None

    def _open_root(self, root: str) -> None:
        try:
            project = Project.load(Path(root))
        except ProjectNotFoundError:
            project = self._open_prism(root)
            if project is None:
                return
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "Open project", str(exc))
            return
        core_user.remember_project(project.name, project.abbreviation, project.root)
        self._stop_video()
        self.project_opened.emit(project)

    def _browse(self) -> None:
        start = str(Path.home())
        recents = core_user.load().get("recent_projects", [])
        if recents:
            start = str(Path(str(recents[0].get("root", start))).parent)
        path = QFileDialog.getExistingDirectory(self, "Open project folder", start)
        if path:
            self._open_root(path)

    def _create(self) -> None:
        recents = core_user.load().get("recent_projects", [])
        default_root = str(Path(str(recents[0]["root"])).parent) if recents \
            else str(Path.home())
        from escale.core import convention as core_convention

        settings = core_user.load()
        my_layout = settings.get("layout") or None
        studio = core_convention.studio_default(settings)
        dlg = NewProjectDialog(self, default_root, layout=my_layout,
                               studio_names=bool(studio))
        if not dlg.exec() or dlg.result_data is None:
            return
        d = dlg.result_data
        cfg = core_layout.with_layout(Config.get_default_config(), d["layout"])
        if studio and d.get("names") == "studio":
            core_convention.new_project_config(cfg, studio)
        try:
            project = Project.create(Path(d["root"]) / d["name"],
                                     d["name"], d["abbr"], config=cfg)
        except (EscaleError, OSError) as exc:
            QMessageBox.warning(self, "New project", str(exc))
            return
        core_user.remember_project(project.name, project.abbreviation, project.root)
        self._stop_video()
        self.project_opened.emit(project)

    def _settings(self) -> None:
        LandingSettingsDialog(self).exec()

    def _stop_video(self) -> None:
        if self._player is not None:
            self._player.stop()


class _Shade(QWidget):
    """Darkening gradient + scanline grain over the backdrop."""

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        w, h = self.width(), self.height()
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.0, QColor(11, 11, 15, 140))
        grad.setColorAt(0.4, QColor(11, 11, 15, 90))
        grad.setColorAt(1.0, QColor(11, 11, 15, 209))
        p.fillRect(self.rect(), grad)
        vig = QRadialGradient(QPointF(w * 0.5, h * 0.45), max(w, h) * 0.62)
        vig.setColorAt(0, QColor(11, 11, 15, 38))
        vig.setColorAt(1, QColor(11, 11, 15, 140))
        p.fillRect(self.rect(), vig)
        p.setPen(QPen(QColor(255, 255, 255, 13), 1))
        for y in range(0, h, 3):
            p.drawLine(0, y, w, y)
        p.end()
