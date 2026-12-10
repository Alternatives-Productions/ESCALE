"""The AZOTH panel — the chat, beside the nodes.

From top to bottom: a bar (which model, *Ask first* / *Act*, new chat,
settings), the conversation, a line saying what is selected, and the box
to write in. While AZOTH works, each thing it reads shows as a small line;
each change it wants shows as a card with *Apply* and *Skip*.

Qt only, and Houdini's own Qt (PySide6 or PySide2, whichever it ships):
which is why the panel is written on its own and borrows nothing from
ESCALE's interface. It also opens outside Houdini — the tests do that.

Two threads, never mixed up: the model is called from a worker thread, so
Houdini never freezes while it thinks; everything that touches Houdini or
the interface is handed back to Houdini's own thread through the
:class:`Bridge`.
"""

from __future__ import annotations

import threading

try:                                    # Houdini's own Qt, whatever its version
    from hutil.Qt import QtCore, QtGui, QtWidgets
except ImportError:                     # outside Houdini
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
    except ImportError:
        from PySide2 import QtCore, QtGui, QtWidgets

from . import NAME, VERSION, app, providers
from . import memory as memory_mod
from . import settings as settings_mod

Qt = QtCore.Qt

BG, PANEL, PANEL2, LINE = "#1C1D21", "#222327", "#292A2F", "#34363C"
INK, MUTE, FAINT, RED, RED_HOVER, OK = (
    "#ECEDEF", "#A2A5AC", "#8E9199", "#E0252C", "#E9424E", "#7DB58B")
MAIN_WAIT = 900.0            # seconds a worker waits for Houdini's thread

# what a tool is doing, in a few words: (text, the argument it is about)
_DOING = {
    "houdini_scene_info": ("Reading the scene", ""),
    "houdini_selection": ("Reading the selection", ""),
    "houdini_network": ("Reading the network", "path"),
    "houdini_node_info": ("Reading", "path"),
    "houdini_upstream": ("Following what is above", "path"),
    "houdini_cook_errors": ("Looking for errors in", "path"),
    "houdini_geometry": ("Reading the output of", "path"),
    "houdini_node_types": ("Searching operators:", "search"),
    "houdini_help": ("Manual:", "topic"),
    "docs_search": ("Documents:", "query"),
    "docs_read": ("Reading document", "doc"),
    "web_fetch": ("Web page:", "url"),
    "memory": ("Memory:", "action"),
    "houdini_set_parms": ("Setting parameters on", "path"),
    "houdini_create_node": ("Creating a node in", "parent"),
    "houdini_connect": ("Wiring", "path"),
    "houdini_set_flags": ("Setting flags on", "path"),
    "houdini_build": ("Building:", "title"),
    "houdini_run_python": ("Python:", "title"),
    "escale_convention": ("Reading the project's rules", "chapter"),
    "escale_check_name": ("Checking the name", "name"),
}


def doing(name: str, args: dict) -> str:
    text, key = _DOING.get(name, (name, ""))
    about = str((args or {}).get(key, "")) if key else ""
    return f"{text} {about}".strip()


def ui_scale() -> float:
    """How much larger than one-to-one to draw. Houdini scales its own
    interface (a 4K screen, the *Global UI Scale* preference) and does not
    let Qt do it: sizes written in plain pixels would come out tiny."""
    factors = [1.0]
    try:
        import hou

        factors.append(float(hou.ui.globalScaleFactor()))
    except Exception:
        pass
    return max(1.0, min(max(factors), 4.0))


def stylesheet(scale: float = 1.0) -> str:
    def px(n: int) -> int:
        return max(1, int(round(n * scale)))

    return f"""
    #azoth, #azothSettings {{ background: {BG}; color: {INK}; }}
    #azoth QLabel, #azothSettings QLabel {{ color: {INK}; background: transparent; }}
    #bar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
    #azoth QLabel#title {{ font-weight: 700; letter-spacing: 1px; }}
    #azoth QLabel#chip, #azoth QLabel#hint, #azoth QLabel#tool,
    #azoth QLabel#cardFrom, #azoth QLabel#skipped {{ color: {FAINT}; }}
    #azoth QLabel#note, #azoth QLabel#cardLines {{ color: {MUTE}; }}
    #azoth QLabel#error, #azoth QLabel#toolFailed {{ color: {RED_HOVER}; }}
    #azoth QLabel#done {{ color: {OK}; }}
    #user {{ background: {PANEL2}; border-radius: {px(8)}px; padding: {px(8)}px {px(10)}px; }}
    #assistant {{ padding: {px(2)}px {px(2)}px; }}
    #card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: {px(8)}px; }}
    #azoth QLabel#cardTitle {{ font-weight: 700; }}
    #azoth QLabel#cardLines, #code {{ font-family: monospace; }}
    #azothSettings QLabel#hint {{ color: {FAINT}; }}
    #azoth QScrollBar:vertical, #azothSettings QScrollBar:vertical {{
        background: {BG}; width: {px(10)}px; margin: 0; border: none; }}
    #azoth QScrollBar::handle:vertical, #azothSettings QScrollBar::handle:vertical {{
        background: {LINE}; border-radius: {px(5)}px; min-height: {px(28)}px; }}
    #azoth QScrollBar::add-line:vertical, #azoth QScrollBar::sub-line:vertical,
    #azothSettings QScrollBar::add-line:vertical,
    #azothSettings QScrollBar::sub-line:vertical {{ height: 0; }}
    #azoth QScrollBar::add-page:vertical, #azoth QScrollBar::sub-page:vertical {{
        background: {BG}; }}
    #azoth QScrollArea, #azothSettings QScrollArea {{ border: none; background: {BG}; }}
    #transcript {{ background: {BG}; }}
    #azoth QPlainTextEdit, #azoth QLineEdit, #azoth QComboBox,
    #azothSettings QPlainTextEdit, #azothSettings QLineEdit,
    #azothSettings QComboBox, #azothSettings QSpinBox {{
        background: {PANEL}; color: {INK}; border: 1px solid {LINE};
        border-radius: {px(6)}px; padding: {px(5)}px {px(7)}px;
        selection-background-color: {LINE}; }}
    #azoth QPushButton, #azoth QToolButton, #azothSettings QPushButton {{
        background: {PANEL2}; color: {INK}; border: 1px solid {LINE};
        border-radius: {px(6)}px; padding: {px(5)}px {px(11)}px; }}
    #azoth QPushButton:hover, #azoth QToolButton:hover, #azothSettings QPushButton:hover {{
        border-color: {FAINT}; }}
    #azoth QPushButton:disabled, #azothSettings QPushButton:disabled {{ color: {FAINT}; }}
    #azoth QPushButton#primary, #azothSettings QPushButton#primary {{
        background: {RED}; border-color: {RED}; color: white; font-weight: 600; }}
    #azoth QPushButton#primary:hover, #azothSettings QPushButton#primary:hover {{
        background: {RED_HOVER}; }}
    #azoth QPushButton#seg {{ border-radius: 0; padding: {px(5)}px {px(9)}px; color: {MUTE}; }}
    #azoth QPushButton#seg:checked {{ background: {LINE}; color: {INK}; }}
    #azoth QPushButton#stop {{ border: 1px solid {RED}; color: {INK}; font-weight: 600; }}
    #azoth QPushButton#stop:hover {{ background: {RED}; color: white; }}
    #azoth QPushButton#model {{ text-align: left; padding-right: {px(22)}px; }}
    #azothSettings QTabWidget::pane {{ border: 1px solid {LINE}; border-radius: {px(6)}px; }}
    #azothSettings QTabBar::tab {{ background: {BG}; color: {MUTE};
        padding: {px(6)}px {px(12)}px; border: none; }}
    #azothSettings QTabBar::tab:selected {{ color: {INK}; border-bottom: 2px solid {RED}; }}
    #azothSettings QCheckBox {{ color: {INK}; }}
    """


def _exec(obj):
    """``exec`` is ``exec_`` on the older Qt."""
    return (getattr(obj, "exec", None) or obj.exec_)()


# -- between the worker and Houdini's thread --------------------------------------

class Bridge(QtCore.QObject):
    """Carries things from the worker thread to the interface's thread:
    a function to run there, an event to show, a change to ask about.

    Both signals are connected to methods of this object only — an object
    that lives on the interface's thread — so whatever thread speaks, the
    listeners (the panels) are always called on the interface's thread."""

    _call = QtCore.Signal(object)
    _event = QtCore.Signal(str, object)

    def __init__(self):
        super().__init__()
        self.log: list = []                  # what was shown, to redraw a re-opened panel
        self.listeners: list = []            # callables (kind, data), the open panels
        self._call.connect(self._run)
        self._event.connect(self._deliver)

    def _run(self, box) -> None:
        try:
            box["value"] = box["fn"]()
        except Exception as exc:
            box["error"] = exc
        box["done"].set()

    def _deliver(self, kind: str, data) -> None:
        if kind != "delta":                  # the pieces of an answer are not kept:
            self.log.append((kind, data))    # the whole text follows them
        for listener in list(self.listeners):
            try:
                listener(kind, data)
            except RuntimeError:             # a panel closed and deleted by Qt
                if listener in self.listeners:
                    self.listeners.remove(listener)

    def run_main(self, fn):
        """Run *fn* on the interface's thread and wait for what it returns."""
        if QtCore.QThread.currentThread() == self.thread():
            return fn()
        box = {"fn": fn, "done": threading.Event()}
        self._call.emit(box)
        if not box["done"].wait(MAIN_WAIT):
            raise TimeoutError("Houdini did not answer in time (is it busy cooking?)")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def emit_event(self, kind: str, **data) -> None:
        self._event.emit(kind, data)

    def present(self, proposal) -> None:
        """A change to approve: shown as a card by every open panel."""
        self._event.emit("proposal", proposal)


_bridge = None


def wire(session, bridge_: Bridge) -> None:
    """Plug a session into a bridge: Houdini calls, events and changes to
    approve all go through it from now on."""
    session.ctx.run_main = bridge_.run_main
    session.forward = bridge_.emit_event         # the session keeps each line, then shows it

    def present(proposal) -> None:               # a change card: kept in the chat too
        session.record("proposal", proposal)
        bridge_.present(proposal)

    session.gate.present = present


def bridge() -> Bridge:
    """The one bridge of this Houdini, plugged into its one session."""
    global _bridge
    if _bridge is None:
        _bridge = Bridge()
        wire(app.session(), _bridge)
    return _bridge


# -- small widgets --------------------------------------------------------------------

def _label(text: str, name: str = "", wrap: bool = True, markdown: bool = False):
    label = QtWidgets.QLabel()
    if markdown and hasattr(Qt, "MarkdownText"):
        label.setTextFormat(Qt.MarkdownText)
        label.setOpenExternalLinks(True)
    else:
        label.setTextFormat(Qt.PlainText)
    label.setText(text)
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
    if wrap:                                 # takes the width it is given, then wraps
        label.setMinimumWidth(0)
        label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Minimum)
    if name:
        label.setObjectName(name)
    return label


class _Input(QtWidgets.QPlainTextEdit):
    """Enter sends, Shift+Enter makes a new line."""

    send = QtCore.Signal()

    stop = QtCore.Signal()

    def keyPressEvent(self, event):          # noqa: N802 - Qt's name
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) \
                and not event.modifiers() & Qt.ShiftModifier:
            self.send.emit()
            return
        if event.key() == Qt.Key_Escape:     # Esc stops the answer being written
            self.stop.emit()
            return
        super().keyPressEvent(event)


class Card(QtWidgets.QFrame):
    """One change, waiting for *Apply* or *Skip*."""

    def __init__(self, proposal, gate, scale: float = 1.0):
        super().__init__()
        self.setObjectName("card")
        self.proposal, self.gate = proposal, gate
        px = lambda n: max(1, int(round(n * scale)))            # noqa: E731
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(px(12), px(10), px(12), px(10))
        box.setSpacing(px(6))
        box.addWidget(_label(proposal.title, "cardTitle"))
        if proposal.source == "mcp":
            box.addWidget(_label("asked by an outside application (MCP door)", "cardFrom"))
        if proposal.lines:
            box.addWidget(_label("\n".join(proposal.lines), "cardLines"))
        if proposal.code:
            code = QtWidgets.QPlainTextEdit(proposal.code)
            code.setObjectName("code")
            code.setReadOnly(True)
            code.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
            lines = min(14, proposal.code.count("\n") + 2)
            code.setFixedHeight(px(18) * lines + px(14))
            box.addWidget(code)
        self.row = QtWidgets.QHBoxLayout()
        self.row.setSpacing(px(8))
        self.apply = QtWidgets.QPushButton("Apply")
        self.apply.setObjectName("primary")
        self.skip = QtWidgets.QPushButton("Skip")
        self.state = _label("", "done", wrap=False)
        self.row.addWidget(self.apply)
        self.row.addWidget(self.skip)
        self.row.addWidget(self.state)
        self.row.addStretch(1)
        box.addLayout(self.row)
        self.apply.clicked.connect(lambda: self.answer(True))
        self.skip.clicked.connect(lambda: self.answer(False))
        if proposal.approved is not None:        # redrawn after the answer was given
            self._show(bool(proposal.approved))

    def answer(self, approved: bool) -> None:
        self.gate.resolve(self.proposal.id, approved)
        self.proposal.approved = approved
        self._show(approved)

    def _show(self, approved: bool) -> None:
        self.apply.hide()
        self.skip.hide()
        self.state.setObjectName("done" if approved else "skipped")
        self.state.setText("Applied" if approved else "Skipped")
        restyle(self.state)


def chat_label(row: dict) -> str:
    """A chat in the Chats menu: when it was last used, then how it began."""
    from datetime import datetime

    when = ""
    try:
        stamp = datetime.fromisoformat(row.get("updated") or row.get("created") or "")
        when = stamp.strftime("%H:%M") if stamp.date() == datetime.now().date() \
            else stamp.strftime("%d %b")
    except ValueError:
        pass
    return f"{when}   {row.get('title') or 'chat'}".strip()


def restyle(widget) -> None:
    """Draw *widget* again with the look of its new name (a stylesheet picks
    a look by name: ``#error``, ``#stop``…). Done by handing the widget its
    own stylesheet again — never through ``widget.style()``: inside Houdini
    that is Houdini's own style object, and Python can be left holding one
    that Houdini has already thrown away ("Internal C++ object
    (QProxyStyle) already deleted" — the settings window could not open)."""
    try:
        widget.setStyleSheet(widget.styleSheet())
    except RuntimeError:                     # the widget itself is gone
        pass


def top_window(widget=None):
    """Houdini's main window, to hang a window of ours on (outside Houdini:
    the window *widget* is in)."""
    try:
        import hou

        found = hou.qt.mainWindow()
        if found is not None:
            return found
    except Exception:
        pass
    return widget.window() if widget is not None else None


def key_hint(saved: str, preset: dict, env=None) -> str:
    """What the key field says when it is empty. A saved key is never put
    back in the field: only its last four characters are told."""
    import os

    env = os.environ if env is None else env
    if not preset.get("needs_key"):
        return "not needed"
    if saved:
        return f"saved (ends with {saved[-4:]}) - type a new one to replace it"
    if preset.get("key_env") and env.get(preset["key_env"]):
        return f"taken from ${preset['key_env']}"
    return "paste the key here"


KEY_SAFE = ("The key is kept in a file only you can read, in your own settings folder - "
            "never in a scene or a project - and is sent to that service only.")


class SetupCard(QtWidgets.QFrame):
    """The first thing a new artist sees: choose a service, paste its key,
    *Save and test*. Three fields at most, in the pane itself."""

    tested = QtCore.Signal(str, object, str)       # service, the models it offers, problem

    def __init__(self, panel):
        super().__init__()
        self.setObjectName("card")
        self.panel, self.session = panel, panel.session
        px = panel._px
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(px(12), px(10), px(12), px(12))
        box.setSpacing(px(8))
        box.addWidget(_label("Choose the model AZOTH talks to", "cardTitle"))
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(px(10))
        grid.setVerticalSpacing(px(7))
        grid.setColumnStretch(1, 1)
        self.service = QtWidgets.QComboBox()
        for pid in settings_mod.ORDER:
            self.service.addItem(settings_mod.PRESETS[pid]["label"], pid)
        self.product_label = QtWidgets.QLabel("Product id")
        self.product = QtWidgets.QLineEdit()
        self.key_label = QtWidgets.QLabel("API key")
        self.key = QtWidgets.QLineEdit()
        self.key.setEchoMode(QtWidgets.QLineEdit.Password)
        for row, (name, field) in enumerate((
                (QtWidgets.QLabel("Service"), self.service),
                (self.product_label, self.product), (self.key_label, self.key))):
            grid.addWidget(name, row, 0)
            grid.addWidget(field, row, 1)
        box.addLayout(grid)
        self.safe = _label(KEY_SAFE, "cardFrom")
        box.addWidget(self.safe)
        line = QtWidgets.QHBoxLayout()
        line.setSpacing(px(8))
        self.go = QtWidgets.QPushButton("Save and test")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.save_and_test)
        self.more = QtWidgets.QPushButton("All settings")
        self.more.clicked.connect(panel.open_settings)
        self.state = _label("", "note")
        line.addWidget(self.go)
        line.addWidget(self.more)
        line.addWidget(self.state, 1)
        box.addLayout(line)
        self.service.currentIndexChanged.connect(self._sync)
        self.key.returnPressed.connect(self.save_and_test)
        self.tested.connect(self._tested)
        self.choose(self.session.settings.get("provider", "claude"))

    def choose(self, provider: str) -> None:
        if provider in settings_mod.ORDER:
            self.service.setCurrentIndex(settings_mod.ORDER.index(provider))
        self._sync()

    def current(self) -> str:
        return settings_mod.ORDER[max(0, self.service.currentIndex())]

    def _sync(self, *_args) -> None:
        pid = self.current()
        preset = settings_mod.PRESETS[pid]
        mine = self.session.settings.get("providers", {}).get(pid, {})
        infomaniak = "{product_id}" in preset["base_url"]
        self.product.setVisible(infomaniak)
        self.product_label.setVisible(infomaniak)
        self.product.setText(mine.get("product_id", ""))
        self.key.clear()
        self.key.setEnabled(bool(preset["needs_key"]))
        self.key.setPlaceholderText(key_hint(mine.get("api_key", ""), preset))
        local = settings_mod._is_local(mine.get("base_url") or preset["base_url"])
        self.safe.setText(
            "A model on this machine: nothing AZOTH reads leaves it, and no key is needed."
            if local else KEY_SAFE + f" What AZOTH reads in the scene is sent to "
                                     f"{preset['label']} too.")
        self.state.setText("")

    def save_and_test(self) -> None:
        pid = self.current()
        mine = self.session.settings.setdefault("providers", {}).setdefault(pid, {})
        typed = self.key.text().strip()
        if typed:
            mine["api_key"] = typed
        if self.product.isVisible():
            mine["product_id"] = self.product.text().strip()
        self.key.clear()                         # the key does not stay on screen
        self.session.settings["provider"] = pid
        try:
            self.session.save()
        except OSError as exc:
            self.state.setText(f"Not saved: {exc}")
            return
        self.session.model_changed()
        self.panel.refresh_bar()
        resolved = self.session.resolved()
        self.key.setPlaceholderText(
            key_hint(mine.get("api_key", ""), settings_mod.PRESETS[pid]))
        if resolved["problem"]:
            self.state.setText(resolved["problem"])
            return
        self.go.setEnabled(False)
        self.state.setText("Asking the service...")
        transport = self.session.transport

        def work():
            try:
                names, problem = providers.list_models(resolved, transport), ""
            except Exception as exc:
                names, problem = [], str(exc)
            try:
                self.tested.emit(pid, names, problem)
            except RuntimeError:             # the card was closed while the service answered
                pass

        threading.Thread(target=work, daemon=True, name="azoth-setup").start()

    def _tested(self, pid: str, names, problem: str) -> None:
        self.go.setEnabled(True)
        if problem:
            self.state.setText(problem)
            return
        label = settings_mod.PRESETS[pid]["label"]
        self.panel.bridge.emit_event(
            "note", text=f"{label} answers ({len(names)} models). Ask away.")
        self.panel.offer_setup()                 # a model is reachable: the form goes


# -- the panel ---------------------------------------------------------------------------

class AzothPanel(QtWidgets.QWidget):
    def __init__(self, parent=None, session=None, bridge_=None):
        super().__init__(parent)
        # the look is hung on a frame INSIDE this widget (`self.body`, named
        # "azoth"), not on the widget itself: Houdini takes the widget a
        # Python Panel returns and may rename it, and every rule written
        # "#azoth ..." then stopped applying (grey native buttons, a model
        # button three letters wide)
        self.setObjectName("azothRoot")
        self.bridge = bridge_ or bridge()
        self.session = session or app.session()
        self.scale = ui_scale()
        self.setStyleSheet(stylesheet(self.scale))
        self.busy = False
        self._working = None
        self._writing = None                  # the label of the answer being written
        self._written = ""
        self._build()
        for kind, data in list(self.bridge.log):     # a panel opened again: redraw
            self._show(kind, data)
        self.bridge.listeners.append(self._show)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh_chip)
        self.timer.start(1500)
        self.refresh_bar()
        self.refresh_chip()
        self._settings = None
        self._setup = None
        self.offer_setup()

    def _px(self, n: int) -> int:
        return max(1, int(round(n * self.scale)))

    # -- building ---------------------------------------------------------------------

    def _build(self) -> None:
        px = self._px
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.body = QtWidgets.QFrame()           # what the stylesheet calls "#azoth"
        self.body.setObjectName("azoth")
        self.body.setAttribute(Qt.WA_StyledBackground, True)
        outer.addWidget(self.body)
        root = QtWidgets.QVBoxLayout(self.body)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QtWidgets.QFrame()
        bar.setObjectName("bar")
        row = QtWidgets.QHBoxLayout(bar)
        row.setContentsMargins(px(12), px(8), px(12), px(8))
        row.setSpacing(px(8))
        row.addWidget(_label(NAME, "title", wrap=False))
        # a plain button with a menu: in Houdini a tool button is drawn at an
        # icon's width, and the model's name was cut to three letters
        self.model_btn = QtWidgets.QPushButton()
        self.model_btn.setObjectName("model")
        self.model_btn.setToolTip("The model AZOTH talks to - click to choose another")
        self.model_menu = QtWidgets.QMenu(self.model_btn)
        self.model_btn.setMenu(self.model_menu)
        row.addWidget(self.model_btn)
        row.addStretch(1)
        self.ask_btn = QtWidgets.QPushButton("Ask first")
        self.act_btn = QtWidgets.QPushButton("Act")
        for button, tip in ((self.ask_btn, "Each change waits for Apply"),
                            (self.act_btn, "Changes are applied at once (one undo step each)")):
            button.setObjectName("seg")
            button.setCheckable(True)
            button.setToolTip(tip)
        seg = QtWidgets.QHBoxLayout()
        seg.setSpacing(0)
        seg.addWidget(self.ask_btn)
        seg.addWidget(self.act_btn)
        row.addLayout(seg)
        self.ask_btn.clicked.connect(lambda: self.set_mode("ask"))
        self.act_btn.clicked.connect(lambda: self.set_mode("act"))
        self.chats_btn = QtWidgets.QPushButton("Chats")
        self.chats_btn.setObjectName("model")
        self.chats_btn.setToolTip("Take up an earlier chat again")
        self.chats_menu = QtWidgets.QMenu(self.chats_btn)
        self.chats_menu.aboutToShow.connect(self.fill_chats)
        self.chats_btn.setMenu(self.chats_menu)
        row.addWidget(self.chats_btn)
        self.new_btn = QtWidgets.QPushButton("New")
        self.new_btn.setToolTip("Start a new chat (this one is kept, the memory too)")
        self.new_btn.clicked.connect(self.new_chat)
        row.addWidget(self.new_btn)
        self.settings_btn = QtWidgets.QPushButton("Settings")
        self.settings_btn.clicked.connect(self.open_settings)
        row.addWidget(self.settings_btn)
        root.addWidget(bar)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QtWidgets.QWidget()
        holder.setObjectName("transcript")
        self.lines = QtWidgets.QVBoxLayout(holder)
        self.lines.setContentsMargins(px(14), px(12), px(14), px(12))
        self.lines.setSpacing(px(10))
        self.lines.addStretch(1)
        self.scroll.setWidget(holder)
        root.addWidget(self.scroll, 1)
        self.empty = _label(
            "Select nodes and ask - what does this do, why is it red, "
            "what is feeding this node.", "hint")
        self._add(self.empty)

        foot = QtWidgets.QVBoxLayout()
        foot.setContentsMargins(px(12), px(6), px(12), px(12))
        foot.setSpacing(px(6))
        self.chip = _label("", "chip", wrap=False)
        self.chip.setMinimumWidth(0)
        self.chip.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Minimum)
        foot.addWidget(self.chip)
        line = QtWidgets.QHBoxLayout()
        line.setSpacing(px(8))
        self.input = _Input()
        self.input.setPlaceholderText("Ask AZOTH...   (Enter sends, Shift+Enter: new line)")
        self.input.setFixedHeight(px(64))
        self.input.send.connect(self.send)
        self.input.stop.connect(self.stop_answer)
        line.addWidget(self.input, 1)
        self.send_btn = QtWidgets.QPushButton("Send")
        self.send_btn.setObjectName("primary")
        self.send_btn.setFixedHeight(px(64))
        self.send_btn.clicked.connect(self.send_or_stop)
        line.addWidget(self.send_btn)
        foot.addLayout(line)
        root.addLayout(foot)

    def _add(self, widget) -> None:
        last = self.lines.count() - 1            # the stretch that keeps lines at the top
        if self._working is not None and widget is not self._working:
            last -= 1                            # "AZOTH is working..." stays under it
        self.lines.insertWidget(max(0, last), widget)
        QtCore.QTimer.singleShot(0, self._to_bottom)

    def _to_bottom(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    # -- showing what happens -------------------------------------------------------------

    def _show(self, kind: str, data) -> None:
        if self.empty is not None and kind != "done":
            self.empty.hide()
        if kind == "user":
            self._add(_label(data["text"], "user"))
        elif kind == "delta":
            # the answer as it is being written: one label that grows
            if self._writing is None:
                self._writing = _label("", "assistant")
                self._written = ""
                self._add(self._writing)
            self._written += str(data.get("text") or "")
            self._writing.setText(self._written)
            QtCore.QTimer.singleShot(0, self._to_bottom)
        elif kind == "text":
            # the whole text: it takes the place of the pieces shown so far
            if self._writing is not None:
                self._writing.hide()
                self._writing.deleteLater()
                self._writing = None
            self._add(_label(data["text"], "assistant", markdown=True))
        elif kind == "note":
            self._add(_label(data["text"], "note"))
        elif kind == "error":
            self._add(_label(data["text"], "error"))
        elif kind == "tool_start":
            self._add(_label("-  " + doing(data.get("name", ""), data.get("args") or {}),
                             "tool"))
        elif kind == "tool_end":
            if data.get("failed"):
                self._add(_label("   did not work: " + str(data.get("answer", ""))[:300],
                                 "toolFailed"))
        elif kind == "proposal":
            self._add(Card(data, self.session.gate, self.scale))
        elif kind == "change":
            # a change card of a chat taken up again: what it was, how it ended
            ended = {True: "applied", False: "skipped"}.get(data.get("approved"), "not answered")
            self._add(_label(f"Change ({ended}): {data.get('title', '')}", "tool"))
        elif kind == "cleared":
            self._clear()
        elif kind == "done":
            if self._writing is not None:     # an answer cut before its whole text came
                self._writing = None
            self.set_busy(False)

    def _clear(self) -> None:
        while self.lines.count() > 1:
            item = self.lines.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.empty = None
        self._writing = None

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.send_btn.setText("Stop" if busy else "Send")
        self.send_btn.setToolTip("Cut the answer now (Esc)" if busy else "Send (Enter)")
        self.send_btn.setObjectName("stop" if busy else "primary")
        restyle(self.send_btn)
        for widget in (self.new_btn, self.settings_btn, self.model_btn, self.chats_btn):
            widget.setEnabled(not busy)
        if busy and self._working is None:
            self._working = _label("AZOTH is working...", "note")
            self._add(self._working)
        elif not busy and self._working is not None:
            self._working.hide()
            self._working.deleteLater()
            self._working = None

    # -- the bar ----------------------------------------------------------------------------

    def refresh_bar(self) -> None:
        resolved = self.session.resolved()
        text = resolved["label"] + (f"  ·  {resolved['model']}" if resolved["model"] else "")
        self.model_btn.setText(text)
        # never narrower than its words (plus the menu arrow and the padding)
        self.model_btn.setMinimumWidth(
            self.model_btn.fontMetrics().horizontalAdvance(text) + self._px(44))
        self.model_menu.clear()
        current = self.session.settings.get("provider")
        for pid in settings_mod.ORDER:
            other = settings_mod.resolve(self.session.settings, pid)
            label = settings_mod.PRESETS[pid]["label"]
            if other["model"]:
                label += f"  ·  {other['model']}"
            if other["problem"]:
                label += "   (to set up)"
            action = self.model_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(pid == current)
            action.triggered.connect(lambda _=False, p=pid: self.pick_provider(p))
        mode = self.session.settings.get("mode", "ask")
        self.ask_btn.setChecked(mode != "act")
        self.act_btn.setChecked(mode == "act")

    def pick_provider(self, provider: str) -> None:
        self.session.set_provider(provider)
        self.refresh_bar()
        resolved = self.session.resolved()
        self.offer_setup()
        if resolved["problem"]:
            card = getattr(self, "_setup", None)
            if card is not None:
                card.choose(provider)
        else:
            self.bridge.emit_event(
                "note", text=f"Now talking to {resolved['label']} ({resolved['model']}).")

    def set_mode(self, mode: str) -> None:
        self.session.set_mode(mode)
        self.refresh_bar()

    def refresh_chip(self) -> None:
        if not self.isVisible() and self.chip.text():
            return
        text = "Not in Houdini"
        try:
            import hou

            nodes = hou.selectedNodes()
            if not nodes:
                text = "Nothing selected"
            elif len(nodes) == 1:
                text = "Selected: " + nodes[0].path()
            else:
                text = f"{len(nodes)} nodes selected in {nodes[0].parent().path()}"
        except Exception:
            pass
        if text != self.chip.text():
            self.chip.setText(text)

    # -- talking ----------------------------------------------------------------------------

    def send_or_stop(self) -> None:
        if self.busy:
            self.stop_answer()
        else:
            self.send()

    def stop_answer(self) -> None:
        """The Stop button (and Esc): cut the answer being written, now."""
        if not self.busy:
            return
        self.session.agent.stop()
        self.send_btn.setEnabled(False)
        QtCore.QTimer.singleShot(1500, lambda: self.send_btn.setEnabled(True))

    def send(self, text: str | None = None) -> None:
        if self.busy:
            return
        text = (text if text is not None else self.input.toPlainText()).strip()
        if not text:
            return
        self.input.clear()
        self.bridge.emit_event("user", text=text)
        self.set_busy(True)
        threading.Thread(target=self._work, args=(text,), daemon=True,
                         name="azoth-worker").start()

    def _work(self, text: str) -> None:
        """On the worker thread: the whole exchange with the model."""
        try:
            self.session.ask(text)               # asked, and the chat written to its file
        except providers.ProviderError as exc:
            self.bridge.emit_event("error", text=str(exc))
        except Exception as exc:                 # said in the panel, never thrown at Houdini
            self.bridge.emit_event("error", text=f"{type(exc).__name__}: {exc}")
        finally:
            self.bridge.emit_event("done")

    def new_chat(self) -> None:
        self.session.new_chat()
        del self.bridge.log[:]
        self.bridge.emit_event("cleared")
        del self.bridge.log[:]

    # -- earlier chats ------------------------------------------------------------------

    CHATS_SHOWN = 14                         # recent chats listed; the rest are in the folder

    def fill_chats(self) -> None:
        """The Chats menu, filled when it opens: the recent ones, then
        those packed away, then the folder."""
        menu = self.chats_menu
        menu.clear()
        try:
            rows = self.session.chats.rows()
        except Exception:
            rows = []
        current = self.session.chat.get("id")
        recent = [r for r in rows if not r["archived"]]
        packed = [r for r in rows if r["archived"]]
        if not rows:
            menu.addAction("No earlier chat yet").setEnabled(False)
        for row in recent[:self.CHATS_SHOWN]:
            action = menu.addAction(chat_label(row))
            action.setCheckable(True)
            action.setChecked(row["id"] == current)
            action.triggered.connect(lambda _=False, w=row["where"]: self.resume_chat(w))
        if packed:
            sub = menu.addMenu(f"Packed away ({len(packed)})")
            for row in packed[:40]:
                sub.addAction(chat_label(row)).triggered.connect(
                    lambda _=False, w=row["where"]: self.resume_chat(w))
        menu.addSeparator()
        menu.addAction("Open the chats folder").triggered.connect(self.open_chats_folder)
        if not self.session.keeps_chats():
            menu.addAction("Chats are not kept (see Settings, Memory)").setEnabled(False)

    def resume_chat(self, where: str) -> None:
        """Take up an earlier chat: its lines come back in the pane, and
        AZOTH goes on from the words of it."""
        if self.busy:
            return
        try:
            events = self.session.resume(where)
        except Exception as exc:
            self._show("error", {"text": f"That chat could not be opened - "
                                         f"{type(exc).__name__}: {exc}"})
            return
        del self.bridge.log[:]
        self._clear()
        for kind, data in events:
            self.bridge.log.append((kind, data))
            self._show(kind, data)
        self.bridge.emit_event(
            "note", text="This chat is taken up again. AZOTH has what was said, not what "
                         "its tools had read then: it will look at the scene again.")

    def open_chats_folder(self) -> None:
        folder = self.session.chats.folder
        try:
            folder.mkdir(parents=True, exist_ok=True)
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))
        except Exception as exc:
            self._show("error", {"text": f"The chats folder could not be opened: {exc}"})

    def open_settings(self) -> None:
        """Open the settings as a window of Houdini's own (not a child of
        this pane, where a dialog can open out of sight). Whatever goes
        wrong is written in the pane: a button that does nothing tells
        nobody anything."""
        try:
            old = getattr(self, "_settings", None)
            if old is not None:
                try:
                    old.show()
                    old.raise_()
                    old.activateWindow()
                    return
                except RuntimeError:             # closed and deleted since
                    self._settings = None
            dialog = SettingsDialog(self.session, top_window(self))
            dialog.finished.connect(self._settings_closed)
            self._settings = dialog
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()
        except Exception as exc:
            import traceback

            traceback.print_exc()
            self._settings = None
            self._show("error", {"text": "The settings window could not open - "
                                         f"{type(exc).__name__}: {exc}"})

    def _settings_closed(self, *_args) -> None:
        dialog, self._settings = getattr(self, "_settings", None), None
        if dialog is not None:
            dialog.deleteLater()
        self.refresh_bar()
        self.offer_setup()

    # -- first time: the key, right here ----------------------------------------------------

    def offer_setup(self) -> None:
        """No model can be reached yet (no key): show the small form that
        sets one up, in the pane itself. Taken away once a model answers."""
        problem = self.session.resolved()["problem"]
        card = getattr(self, "_setup", None)
        if card is not None:
            try:
                if not problem:
                    card.hide()
                    card.deleteLater()
                    self._setup = None
                return
            except RuntimeError:
                self._setup = None
        if problem and getattr(self, "_setup", None) is None:
            if self.empty is not None:
                self.empty.hide()
            self._setup = SetupCard(self)
            self._add(self._setup)


# -- settings --------------------------------------------------------------------------------

class _Rows:
    """A page of settings: a name on the left, its field on the right, one
    row after the other. (Written by hand on a plain grid: Qt's own form
    layout, holding wrapped texts, corrupted memory when the window was
    thrown away.)"""

    def __init__(self, page, px):
        self.grid = QtWidgets.QGridLayout(page)
        self.grid.setContentsMargins(px(14), px(14), px(14), px(14))
        self.grid.setHorizontalSpacing(px(12))
        self.grid.setVerticalSpacing(px(9))
        self.grid.setColumnStretch(1, 1)
        self.row = 0
        self.filler = QtWidgets.QWidget()
        self.grid.addWidget(self.filler, 999, 0, 1, 2)
        self.grid.setRowStretch(999, 1)

    def _put(self, item, column: int, span: int = 1) -> None:
        if isinstance(item, QtWidgets.QLayout):
            self.grid.addLayout(item, self.row, column, 1, span)
        else:
            self.grid.addWidget(item, self.row, column, 1, span)

    def addRow(self, name, field=None) -> None:          # noqa: N802 - as Qt's form
        if field is None:                    # one thing across the whole width
            self._put(name, 0, 2)
        else:
            if isinstance(name, str):
                name = QtWidgets.QLabel(name) if name else None
            if name is not None:
                self.grid.addWidget(name, self.row, 0, Qt.AlignTop | Qt.AlignLeft)
            self._put(field, 1)
        self.row += 1


class SettingsDialog(QtWidgets.QDialog):
    models_ready = QtCore.Signal(object, str)

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.setObjectName("azothSettings")
        self.setWindowTitle(f"{NAME} {VERSION} - settings")
        self.session = session
        self.scale = ui_scale()
        self.setStyleSheet(stylesheet(self.scale))
        self.work = {pid: dict(session.settings.get("providers", {}).get(pid, {}))
                     for pid in settings_mod.ORDER}
        self.current = session.settings.get("provider", "claude")
        self.typed_keys: dict = {}               # service -> the key typed in this window
        px = lambda n: max(1, int(round(n * self.scale)))       # noqa: E731
        self.resize(px(580), px(620))
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(px(14), px(14), px(14), px(14))
        root.setSpacing(px(10))
        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self._model_tab(px), "Model")
        tabs.addTab(self._docs_tab(px), "Documentation")
        tabs.addTab(self._memory_tab(px), "Memory")
        tabs.addTab(self._door_tab(px), "Outside applications")
        root.addWidget(tabs, 1)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QtWidgets.QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(save)
        root.addLayout(row)
        self.models_ready.connect(self._models_listed)
        self._load_provider()

    def _form(self, px):
        page = QtWidgets.QWidget()
        form = _Rows(page, px)
        return page, form

    def _model_tab(self, px):
        page, form = self._form(px)
        self.provider = QtWidgets.QComboBox()
        for pid in settings_mod.ORDER:
            self.provider.addItem(settings_mod.PRESETS[pid]["label"], pid)
        self.provider.setCurrentIndex(settings_mod.ORDER.index(self.current))
        self.provider.currentIndexChanged.connect(self._provider_changed)
        form.addRow("Service", self.provider)
        self.address = QtWidgets.QLineEdit()
        form.addRow("Address", self.address)
        self.product = QtWidgets.QLineEdit()
        self.product_label = QtWidgets.QLabel("Product id")
        form.addRow(self.product_label, self.product)
        self.key = QtWidgets.QLineEdit()
        self.key.setEchoMode(QtWidgets.QLineEdit.Password)
        form.addRow("API key", self.key)
        line = QtWidgets.QHBoxLayout()
        self.model = QtWidgets.QComboBox()
        self.model.setEditable(True)
        self.list_btn = QtWidgets.QPushButton("List models")
        self.list_btn.clicked.connect(self._list_models)
        line.addWidget(self.model, 1)
        line.addWidget(self.list_btn)
        form.addRow("Model", line)
        self.model_hint = _label("", "hint")
        form.addRow("", self.model_hint)
        self.privacy = _label("", "hint")
        form.addRow("", self.privacy)
        self.forget = QtWidgets.QPushButton("Forget this key")
        self.forget.setToolTip("Remove the saved key of this service from this machine")
        self.forget.clicked.connect(self._forget_key)
        form.addRow("", self.forget)
        form.addRow("", _label(KEY_SAFE, "hint"))
        return page

    def _forget_key(self) -> None:
        self.work[self.current]["api_key"] = ""
        self.typed_keys[self.current] = ""
        self.key.clear()
        self._load_provider()

    def _docs_tab(self, px):
        page, form = self._form(px)
        web = self.session.settings.get("web", {})
        self.fetch = QtWidgets.QCheckBox("AZOTH may read pages of these documentation sites")
        self.fetch.setChecked(bool(web.get("fetch", True)))
        form.addRow(self.fetch)
        self.sites = QtWidgets.QPlainTextEdit("\n".join(web.get("sites") or []))
        self.sites.setFixedHeight(px(96))
        form.addRow("Sites", self.sites)
        self.search = QtWidgets.QCheckBox("Let the model search the web by itself (Claude)")
        self.search.setChecked(bool(web.get("model_search", True)))
        form.addRow(self.search)
        self.folders = QtWidgets.QPlainTextEdit(
            "\n".join(self.session.settings.get("docs_dirs") or []))
        self.folders.setFixedHeight(px(80))
        self.folders.setPlaceholderText("One folder of notes per line (Markdown or text)")
        form.addRow("Your notes", self.folders)
        add = QtWidgets.QPushButton("Add a folder...")
        add.clicked.connect(self._add_folder)
        form.addRow("", add)
        form.addRow("", _label("Houdini's own help is always read from this machine.", "hint"))
        return page

    def _memory_tab(self, px):
        page, form = self._form(px)
        memory = self.session.settings.get("memory", {})
        self.approve = QtWidgets.QCheckBox("Ask me before AZOTH changes its memory")
        self.approve.setChecked(bool(memory.get("approve", True)))
        form.addRow(self.approve)
        form.addRow(_label(
            "AZOTH keeps two small notebooks between sessions. Write in them yourself, or "
            "let AZOTH note things as you work. A change here applies from the next chat.",
            "hint"))
        self.notebooks, self.counts = {}, {}
        # the notebook of the project the open scene is in, when it is in one
        try:
            from . import pipeline, scene

            self.session.memory.project_folder = pipeline.notes_folder(scene.pipeline_place())
        except Exception:                    # no Houdini here: as it was when the chat began
            pass
        targets = ("user", "memory") + (
            (memory_mod.PROJECT,) if self.session.memory.has_project() else ())
        for target in targets:
            box = QtWidgets.QPlainTextEdit(self.session.memory.text(target))
            box.setPlaceholderText(memory_mod.hint(target))
            box.setFixedHeight(px(104 if len(targets) > 2 else 118))
            count = _label("", "hint")
            box.textChanged.connect(lambda t=target: self._count(t))
            self.notebooks[target], self.counts[target] = box, count
            form.addRow(memory_mod.ASK[target], box)
            form.addRow("", count)
            self._count(target)
        if self.session.memory.has_project():
            form.addRow("", _label(
                "This project's notes are kept with the project ("
                + str(self.session.memory.project_folder) + ") and read by everyone who "
                "works on it. Your own two notebooks follow you: AZOTH refuses to write a "
                "file path or this project's names in them.", "hint"))
        # the starting set: the one shipped, or a private folder of the studio's own
        start = QtWidgets.QHBoxLayout()
        self.starter = QtWidgets.QLineEdit(str(memory.get("starter", "") or ""))
        self.starter.setPlaceholderText("the one shipped with AZOTH")
        pick = QtWidgets.QPushButton("Browse...")
        pick.clicked.connect(self._pick_starter)
        self.again = QtWidgets.QPushButton("Give it again")
        self.again.setToolTip("Add to your notebooks the starting notes that are missing "
                              "(for trying a starting set while writing it). Nothing is removed.")
        self.again.clicked.connect(self.give_again)
        start.addWidget(self.starter, 1)
        start.addWidget(pick)
        start.addWidget(self.again)
        form.addRow("Starting set", start)
        form.addRow("", _label(
            "What a new artist's notebooks begin with. A folder of your own (holding USER.md "
            "and MEMORY.md) takes the place of the one shipped with AZOTH, and is never "
            "published with it.", "hint"))
        line = QtWidgets.QHBoxLayout()
        folder = QtWidgets.QPushButton("Open the memory folder")
        folder.clicked.connect(self._open_memory)
        line.addWidget(folder)
        self.bring = QtWidgets.QPushButton("Bring in notes from another machine...")
        self.bring.setToolTip("Choose a copy of the other machine's memory folder: you pick "
                              "which of its notes to keep. Nothing of yours is replaced.")
        self.bring.clicked.connect(self._bring_in)
        line.addWidget(self.bring)
        line.addStretch(1)
        form.addRow("", line)
        kept = self.session.settings.get("chats") or {}
        self.keep_chats = QtWidgets.QCheckBox(
            "Keep my chats on this machine, to take one up again")
        self.keep_chats.setChecked(kept.get("keep", True) is not False)
        form.addRow(self.keep_chats)
        form.addRow("", _label(
            f"One small file per chat, in your own settings folder (never in a scene or a "
            f"project). A chat left alone for {int(kept.get('archive_days') or 14)} days is "
            "packed into a zip; it can still be taken up again.", "hint"))
        return page

    def _pick_starter(self) -> None:
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "A folder holding your own USER.md and MEMORY.md", self.starter.text())
        if folder:
            self.starter.setText(folder)

    def give_again(self) -> list:
        """Give the starting set anew: its notes that are missing from the
        notebooks are added, nothing is removed."""
        memory = self.session.memory
        draft = {"memory": {"starter": self.starter.text().strip()}}
        source = memory_mod.starter_dir(draft)
        for target, box in self.notebooks.items():       # what is typed here is kept first
            if target != memory_mod.PROJECT and memory.size(box.toPlainText()) <= \
                    memory.limits[target]:
                try:
                    memory.set_text(target, box.toPlainText())
                except (memory_mod.MemoryProblem, OSError):
                    pass
        added = memory.start(source, again=True)
        for target, box in self.notebooks.items():
            if target != memory_mod.PROJECT:
                box.setPlainText(memory.text(target))
        private = source != memory_mod.shipped_starter()
        self.counts["user"].setText(
            f"{len(added)} starting note(s) added, from "
            + ("your own starting set" if private else "the set shipped with AZOTH")
            + ("" if private or not self.starter.text().strip()
               else " (your folder was not found)") + ".")
        return added

    def _bring_in(self) -> None:
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "The memory folder of the other machine (it holds MEMORY.md and USER.md)")
        if folder:
            self.bring_in(folder)

    def bring_in(self, folder, choose=None) -> dict | None:
        """Take notes from another machine's notebooks: each one is shown,
        the artist keeps what they want, nothing here is replaced. *choose*
        stands in for the window (tests)."""
        memory = self.session.memory
        # what is typed here and not saved yet stays: the boxes are read first
        for target, box in self.notebooks.items():
            if target != memory_mod.PROJECT and memory.size(box.toPlainText()) <= \
                    memory.limits[target]:
                try:
                    memory.set_text(target, box.toPlainText())
                except (memory_mod.MemoryProblem, OSError):
                    pass
        found = memory.incoming(folder)
        if not found:
            QtWidgets.QMessageBox.information(
                self, NAME, "Nothing new there: every note of that folder is already here "
                            "(or it holds no MEMORY.md / USER.md).")
            return None
        if choose is None:
            dialog = MergeDialog(found, self)
            if not _exec(dialog):
                return None
            kept = dialog.kept()
        else:
            kept = choose(found)
        result = memory.take(kept)
        for target, box in self.notebooks.items():
            if target != memory_mod.PROJECT:
                box.setPlainText(memory.text(target))
        if result["left"]:
            QtWidgets.QMessageBox.warning(
                self, NAME, f"{len(result['added'])} note(s) brought in. "
                            f"{len(result['left'])} did not fit: the notebook is full. "
                            "Shorten or merge notes, then bring them in again.")
        return result

    def _count(self, target: str) -> None:
        """How full a notebook is, as it is typed."""
        memory = self.session.memory
        size, limit = memory.size(self.notebooks[target].toPlainText()), memory.limits[target]
        label = self.counts[target]
        label.setText(f"{size} / {limit} characters" + ("  -  too long" if size > limit else ""))
        label.setObjectName("error" if size > limit else "hint")
        restyle(label)

    def _door_tab(self, px):
        page, form = self._form(px)
        form.addRow(_label(
            "Another application on this machine (Claude Code, for one) can use AZOTH's "
            "tools on this Houdini through the MCP door. A change it asks for still "
            "waits for Apply here, unless AZOTH is on Act.", "hint"))
        self.port = QtWidgets.QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(self.session.settings.get("mcp", {}).get("port") or 8910))
        form.addRow("Port", self.port)
        self.door_btn = QtWidgets.QPushButton("")
        self.door_btn.clicked.connect(self._toggle_door)
        self.door_state = _label("", "hint")
        form.addRow(self.door_btn, self.door_state)
        self.command = QtWidgets.QLineEdit()
        self.command.setReadOnly(True)
        copy = QtWidgets.QPushButton("Copy")
        copy.clicked.connect(
            lambda: QtWidgets.QApplication.clipboard().setText(self.command.text()))
        line = QtWidgets.QHBoxLayout()
        line.addWidget(self.command, 1)
        line.addWidget(copy)
        form.addRow("To connect", line)
        self._door_changed()
        return page

    # -- the model tab ------------------------------------------------------------------

    def _keep_provider(self) -> None:
        mine = self.work[self.current]
        mine["base_url"] = self.address.text().strip()
        mine["product_id"] = self.product.text().strip()
        typed = self.key.text().strip()
        self.typed_keys[self.current] = typed
        if typed:                                # empty = keep the key that is saved
            mine["api_key"] = typed
        mine["model"] = self.model.currentText().strip()

    def _provider_changed(self) -> None:
        self._keep_provider()
        self.current = self.provider.currentData()
        self._load_provider()

    def _load_provider(self) -> None:
        import os

        preset = settings_mod.PRESETS[self.current]
        mine = self.work[self.current]
        self.address.setText(mine.get("base_url", ""))
        self.address.setPlaceholderText(preset["base_url"] or "https://.../v1")
        infomaniak = "{product_id}" in preset["base_url"]
        self.product.setVisible(infomaniak)
        self.product_label.setVisible(infomaniak)
        self.product.setText(mine.get("product_id", ""))
        # a saved key is never put back in the field (not even hidden): the
        # field is for a new one; `typed_keys` keeps what was typed this time
        self.key.setText(self.typed_keys.get(self.current, ""))
        self.key.setPlaceholderText(key_hint(mine.get("api_key", ""), preset))
        self.model.clear()
        self.model.addItems(preset["models"])
        self.model.setEditText(mine.get("model") or preset["model"])
        self.model_hint.setText("")
        self.forget.setVisible(bool(mine.get("api_key")))
        local = settings_mod._is_local(mine.get("base_url") or preset["base_url"])
        self.privacy.setText(
            "This address is this machine: nothing AZOTH reads leaves it." if local else
            f"What AZOTH reads in the scene is sent to {preset['label']}. For work under "
            "NDA, use a model on this machine (Local).")

    def _draft(self) -> dict:
        self._keep_provider()
        draft = dict(self.session.settings)
        draft["providers"] = self.work
        return draft

    def _list_models(self) -> None:
        resolved = settings_mod.resolve(self._draft(), self.current)
        self.list_btn.setEnabled(False)
        self.model_hint.setText("Asking the service...")

        def work():
            try:
                names, problem = providers.list_models(resolved), ""
            except Exception as exc:
                names, problem = [], str(exc)
            try:
                self.models_ready.emit(names, problem)
            except RuntimeError:             # the window was closed while the service answered
                pass

        threading.Thread(target=work, daemon=True, name="azoth-models").start()

    def _models_listed(self, names, problem: str) -> None:
        self.list_btn.setEnabled(True)
        if problem:
            self.model_hint.setText(problem)
            return
        keep = self.model.currentText()
        self.model.clear()
        self.model.addItems(list(names))
        self.model.setEditText(keep or (names[0] if names else ""))
        self.model_hint.setText(f"{len(names)} models offered.")

    # -- the other tabs -----------------------------------------------------------------

    def _add_folder(self) -> None:
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "A folder of notes")
        if folder:
            text = self.folders.toPlainText().strip()
            self.folders.setPlainText((text + "\n" if text else "") + folder)

    def _open_memory(self) -> None:
        folder = self.session.memory.folder
        folder.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))

    def _toggle_door(self) -> None:
        if self.session.door is not None:
            self.session.stop_door()
        else:
            self.session.settings.setdefault("mcp", {})["port"] = self.port.value()
            try:
                self.session.start_door()
            except OSError as exc:
                self.door_state.setText(f"Could not open port {self.port.value()}: {exc}")
                return
        self._door_changed()

    def _door_changed(self) -> None:
        door = self.session.door
        self.door_btn.setText("Close the door" if door else "Open the door")
        self.port.setEnabled(door is None)
        if door is None:
            self.door_state.setText("Closed.")
            self.command.setText("")
        else:
            self.door_state.setText(f"Open on this machine only - {door.url}")
            self.command.setText(door.command())

    def accept(self) -> None:
        # the notebooks first: one that is too long keeps the window open
        try:
            for target, box in self.notebooks.items():
                if self.session.memory.size(box.toPlainText()) > \
                        self.session.memory.limits[target]:
                    raise memory_mod.MemoryProblem(
                        f"{memory_mod.ASK[target]} is too long: shorten or merge notes.")
            for target, box in self.notebooks.items():
                self.session.memory.set_text(target, box.toPlainText())
        except memory_mod.MemoryProblem as exc:
            QtWidgets.QMessageBox.warning(self, NAME, str(exc))
            return
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, NAME, f"The notebooks were not saved: {exc}")
            return
        self._keep_provider()
        s = self.session.settings
        before = (s.get("provider"), dict(s.get("providers", {}).get(s.get("provider"), {})))
        s["providers"] = self.work
        s["provider"] = self.current
        s["web"] = {"fetch": self.fetch.isChecked(),
                    "sites": [line.strip() for line in self.sites.toPlainText().splitlines()
                              if line.strip()],
                    "model_search": self.search.isChecked()}
        s["docs_dirs"] = [line.strip() for line in self.folders.toPlainText().splitlines()
                          if line.strip()]
        s.setdefault("memory", {})["approve"] = self.approve.isChecked()
        s["memory"]["starter"] = self.starter.text().strip()
        s.setdefault("chats", {})["keep"] = self.keep_chats.isChecked()
        s.setdefault("mcp", {})["port"] = self.port.value()
        try:
            self.session.save()
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, NAME, f"The settings were not saved: {exc}")
        after = (s.get("provider"), dict(s.get("providers", {}).get(s.get("provider"), {})))
        if after != before:
            self.session.model_changed()
        super().accept()


class MergeDialog(QtWidgets.QDialog):
    """Notes found on another machine: each one with a tick, to keep or
    not. Nothing of this machine is replaced."""

    def __init__(self, found, parent=None):
        super().__init__(parent)
        self.setObjectName("azothSettings")
        self.setWindowTitle(f"{NAME} - notes from another machine")
        scale = ui_scale()
        self.setStyleSheet(stylesheet(scale))
        px = lambda n: max(1, int(round(n * scale)))            # noqa: E731
        self.resize(px(560), px(460))
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(px(14), px(14), px(14), px(14))
        root.setSpacing(px(8))
        count = len(found)
        root.addWidget(_label(
            f"{count} note{'s' if count != 1 else ''} of that machine "
            f"{'are' if count != 1 else 'is'} not here. Tick the ones to keep. Nothing of "
            "this machine is replaced.", "hint"))
        holder = QtWidgets.QWidget()
        rows = QtWidgets.QVBoxLayout(holder)
        rows.setContentsMargins(0, 0, px(6), 0)
        rows.setSpacing(px(8))
        self.ticks = []
        for target, entry in found:
            tick = QtWidgets.QCheckBox(f"{memory_mod.ASK[target]}:  {entry}")
            tick.setChecked(True)
            tick.setToolTip(entry)
            rows.addWidget(tick)
            self.ticks.append((tick, target, entry))
        rows.addStretch(1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        root.addWidget(scroll, 1)
        line = QtWidgets.QHBoxLayout()
        line.addStretch(1)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        keep = QtWidgets.QPushButton("Keep the ticked notes")
        keep.setObjectName("primary")
        keep.clicked.connect(self.accept)
        line.addWidget(cancel)
        line.addWidget(keep)
        root.addLayout(line)

    def kept(self) -> list:
        return [(target, entry) for tick, target, entry in self.ticks if tick.isChecked()]


# -- the doors into Houdini ------------------------------------------------------------------

_windows: dict = {}


def create_panel(parent=None) -> AzothPanel:
    """What Houdini's Python Panel calls to get the interface."""
    panel = AzothPanel(parent)
    _windows["last"] = panel
    return panel


def show_window() -> AzothPanel:
    """AZOTH as a plain floating window of Houdini (the fallback when the
    Python Panel cannot be made)."""
    old = _windows.get("panel")
    if old is not None:
        try:
            old.show()
            old.raise_()
            return old
        except RuntimeError:                     # deleted with its window
            pass
    parent = None
    try:
        import hou

        parent = hou.qt.mainWindow()
    except Exception:
        pass
    panel = AzothPanel(parent)
    panel.setWindowFlags(Qt.Window)
    panel.setWindowTitle(NAME)
    scale = panel.scale
    panel.resize(int(460 * scale), int(680 * scale))
    _windows["panel"] = panel
    panel.show()
    panel.raise_()
    return panel


def open_in_houdini(prompt: str = ""):
    """The menu's door: AZOTH as a floating pane (dockable), else as a plain
    window. *prompt* is sent at once when given."""
    panel, made = None, False
    try:
        import hou

        interface = hou.pypanel.interfaceByName("azoth")
        if interface is not None:
            _windows.pop("last", None)
            tab = hou.ui.curDesktop().createFloatingPaneTab(hou.paneTabType.PythonPanel)
            tab.setActiveInterface(interface)
            made = True
            try:
                tab.showToolbar(False)
            except Exception:
                pass
            panel = _windows.get("last")         # the one Houdini just asked for
    except Exception:
        made = False
    if not made:
        panel = show_window()
    if prompt and isinstance(panel, AzothPanel):
        QtCore.QTimer.singleShot(200, lambda: panel.send(prompt))
    return panel
