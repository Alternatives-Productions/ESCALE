"""v02 "Browser" design tokens, fonts, and the application stylesheet.

Single source of truth for colors, hues, and type. All values come from the
v02 design handoff (`design_handoff_escale_v02`).
"""

from __future__ import annotations

import re
from pathlib import Path

from qtpy.QtGui import QColor, QFont, QFontDatabase, QPalette
from qtpy.QtWidgets import QProxyStyle, QStyle

ASSETS_DIR = Path(__file__).parent / "assets"

# ---------------------------------------------------------------------------
# Tokens (handoff: "Design tokens")
# ---------------------------------------------------------------------------

BG = "#1C1D21"
SIDE = "#171819"
PANEL = "#222327"
PANEL2 = "#292A2F"
HOVER = "rgba(255,255,255,0.045)"
LINE = "rgba(255,255,255,0.08)"
LINE2 = "rgba(255,255,255,0.14)"
INK = "#ECEDEF"
SOFT = "#C8CAD0"       # text on a chip: between the ink and the muted grey
MUTE = "#A2A5AC"
FAINT = "#8E9199"      # the quietest text — still 4.5:1 on every background

# -- colour has jobs, one each (the 2026-12-04 pass; see the vault's Design system).
#
# ACCENT   the brand. The ONE main action of a screen, the active tab's line,
#          the thin mark of a selected row. Nothing else.
# FOCUS    where the keyboard is: a ring in a lighter red, so it shows on the
#          red button too (gui/keys.py draws it).
# SELECT   what is selected: a neutral lift, never a red fill.
# DANGER   something went wrong, or will destroy something. Only that.
# the QUIET palette below — states and kinds (statuses, formats, categories):
#          low saturation, one lightness, so none shouts and all stay readable
#          as text (5:1 or more on the panels).
RED = "#E0252C"
RED_HOVER = "#E9424E"
RED_PRESSED = "#C21F26"
RED_SOFT = "rgba(224,37,44,0.16)"                # a drop zone's wash
ACCENT, ACCENT_HOVER = RED, RED_HOVER
SELECT = "rgba(255,255,255,0.075)"               # a selected row or card
SELECT_LINE = "rgba(255,255,255,0.30)"           # the border of a selected card
CHIP = "rgba(255,255,255,0.07)"                  # the ground of a tag or a pill
DANGER = "#F26A70"
FOCUS = "#FF7A80"

BLUE = "#86A3D6"
VIOLET = "#A99BD8"
AMBER = "#CFAE6B"
GREEN = "#7DB58B"
LIME = "#A9BE7B"
TEAL = "#74B5B8"
ROSE = "#D98287"
ON_GREEN = "#10241A"   # text on a green ground (PUBLISH, Set as publish)

OK = GREEN
OK_HOVER = "#8FC29B"
WARN = AMBER

SHOT_HUE = BLUE

# -- measures (px). One scale for the whole app: a page never invents its own.
GUTTER = 20            # left / right edge of every page, bar and panel
SPACE = 8              # the step between neighbouring controls

# three corner radii, no others. Something *round* (a pill, a dot, an avatar,
# a thin bar) is not on this scale: its radius is half its height.
RADIUS_SM = 6          # tags, chips, small controls, rows of a tree
RADIUS = 10            # buttons, inputs, menus, a card inside a panel
RADIUS_LG = 14         # cards, tables, dialogs

# six text sizes, no others (Qt draws whole pixels: the nominal 14.5 is 14).
FS_XS = 11             # tags, column heads, the smallest labels
FS_SM = 12             # hints, secondary lines, counts
FS_MD = 13             # file names, paths and versions (monospace), tree rows
FS_BASE = 14           # the text of the app: rows, buttons, fields, tabs
FS_LG = 17             # the title of a page, a panel, a dialog
FS_XL = 24             # the one large title of a full page
FS_DISPLAY = 53        # the landing page's wordmark, nowhere else
# two heavy weights: what is bundled (IBM Plex SemiBold and Bold)
W_MEDIUM = 600         # buttons, names, labels that matter
W_BOLD = 700           # titles, tags

CONTROL_H = 32         # buttons and inputs
TAG_H = 20             # every tag (LATEST and PUBLISH too)
PILL_H = 22            # status pills
FOOTER_H = 57          # the action bar at the bottom of a page or panel (32 + 2×12 + its line)
SIDEBAR_W = 248        # the left tree's starting width (drag its edge: 200 to 560)
SIDEBAR_MIN, SIDEBAR_MAX = 200, 560
INSPECTOR_W = 360      # every right-hand panel, to start with (drag its edge)
INSPECTOR_MIN, INSPECTOR_MAX = 300, 720
WINDOW_SIZE = (1500, 940)      # the main window, when the screen allows it
WINDOW_MIN = (1080, 640)
LANDING_SIZE = (1280, 800)
SCREEN_SHARE = 0.92    # a window never opens larger than this share of the screen

# THE PROTOCOL task statuses (keys from core/status.py). todo/omit are the
# quiet ones (muted text on the panel color, no tint).
STATUS_COLORS = {
    "todo": MUTE,
    "ready": BLUE,
    "wip": AMBER,
    "review": VIOLET,
    "retake": ROSE,
    "cbb": LIME,
    "done": GREEN,
    "omit": FAINT,
}
STATUS_QUIET = ("todo", "omit")
CATEGORY_HUES = {
    "char": AMBER,
    "prop": VIOLET,
    "env": GREEN,
    "clus": TEAL,
    "lib": "#9A9AA0",
}
_EXTRA_HUES = [AMBER, VIOLET, GREEN, TEAL, BLUE, LIME]

TYPE_COLORS = {"render": AMBER, "playblast": TEAL, "mov": VIOLET, "still": GREEN}
TYPE_LABELS = {"render": "Render", "playblast": "Playblast", "mov": "Movie", "still": "Still"}
FMT_COLORS = {
    "usd": BLUE, "abc": VIOLET, "exr": AMBER, "tex": GREEN,
    "mov": VIOLET, "ma": TEAL, "fbx": AMBER, "bgeo": VIOLET,
}
SCOPE_COLORS = {"project": BLUE, "context": AMBER, "derived": VIOLET, "user": GREEN}


def category_hue(code: str, index: int = 0) -> str:
    return CATEGORY_HUES.get(code, _EXTRA_HUES[index % len(_EXTRA_HUES)])


def hexa(color: str, alpha: float) -> str:
    """'#RRGGBB' -> 'rgba(r,g,b,a)' (accepts rgba() strings unchanged)."""
    if color.startswith("rgba"):
        return color
    m = color.lstrip("#")
    r, g, b = int(m[0:2], 16), int(m[2:4], 16), int(m[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def mix(color: str, other: str, t: float) -> str:
    """Blend two hex colors (t = share of *other*)."""
    a, b = color.lstrip("#"), other.lstrip("#")
    out = "".join(
        f"{round(int(a[i:i+2], 16) * (1 - t) + int(b[i:i+2], 16) * t):02x}"
        for i in (0, 2, 4)
    )
    return "#" + out


# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------

SANS = "IBM Plex Sans"
MONO = "IBM Plex Mono"


def register_fonts() -> tuple[str, str]:
    """Register the bundled fonts and resolve the sans/mono families.

    The canonical faces are IBM Plex Sans / IBM Plex Mono, bundled in
    ``assets/fonts`` under the SIL OFL 1.1 (license files ship alongside),
    so every install renders identically. System fonts are only fallbacks.
    """
    global SANS, MONO
    fonts_dir = ASSETS_DIR / "fonts"
    if fonts_dir.exists():
        for f in sorted(fonts_dir.rglob("*")):
            if f.suffix.lower() in (".ttf", ".otf"):
                QFontDatabase.addApplicationFont(str(f))

    available = set(QFontDatabase.families())

    def pick(candidates, fallback):
        for name in candidates:
            if name in available:
                return name
        return fallback

    SANS = pick(["IBM Plex Sans", "Inter", "DejaVu Sans"], "sans-serif")
    MONO = pick(
        ["IBM Plex Mono", "JetBrains Mono", "JetBrainsMono Nerd Font",
         "DejaVu Sans Mono"],
        "monospace",
    )
    return SANS, MONO


# ---------------------------------------------------------------------------
# Style: the same look on every system
# ---------------------------------------------------------------------------

class EscaleStyle(QProxyStyle):
    """Qt's *Fusion* style with ESCALE's layout rules.

    Without this, each system draws with its own style: on Windows the
    native one, with its own margins, spacing, scroll bars and focus marks —
    so the same code gave a different, looser layout there. Two rules:

    - a layout has **no margin** unless the code gives it one (Qt's default
      is 9 to 11 px depending on the system, and it leaked everywhere a
      layout forgot to say otherwise: labels indented from their field, bars
      that did not reach the window's edge);
    - the default gap between widgets is the same everywhere.
    """

    _MARGINS = None

    def __init__(self):
        super().__init__("Fusion")
        pm = QStyle.PixelMetric
        self._zero = {pm.PM_LayoutLeftMargin, pm.PM_LayoutTopMargin,
                      pm.PM_LayoutRightMargin, pm.PM_LayoutBottomMargin}
        self._gap = {pm.PM_LayoutHorizontalSpacing, pm.PM_LayoutVerticalSpacing}

    def pixelMetric(self, metric, option=None, widget=None):
        if metric in self._zero:
            return 0
        if metric in self._gap:
            return 6
        return super().pixelMetric(metric, option, widget)


def palette() -> QPalette:
    """The dark palette, for whatever Qt draws without the stylesheet
    (text cursors, native menus, item views, tooltips)."""
    pal = QPalette()
    role = QPalette.ColorRole
    for name, color in (
            ("Window", BG), ("Base", PANEL), ("AlternateBase", PANEL2),
            ("Button", PANEL2), ("ToolTipBase", PANEL2), ("Text", INK),
            ("WindowText", INK), ("ButtonText", INK), ("ToolTipText", INK),
            ("BrightText", "#FFFFFF"), ("Highlight", "#7A2A2E"),
            ("HighlightedText", "#FFFFFF"), ("PlaceholderText", FAINT),
            ("Link", "#7FA8F5")):
        if hasattr(role, name):
            pal.setColor(getattr(role, name), QColor(color))
    for name in ("Text", "WindowText", "ButtonText"):
        pal.setColor(QPalette.ColorGroup.Disabled, getattr(role, name), QColor(FAINT))
    return pal


_style = None        # kept alive: Qt does not always take ownership


_SCALE = {"FS_XS": 11, "FS_SM": 12, "FS_MD": 13, "FS_BASE": 14, "FS_LG": 17, "FS_XL": 24}


def set_text_size(base_px: float = 14.5) -> None:
    """The user's base text size (Settings → Preferences, 13 to 16): the
    whole scale grows or shrinks with it, each step staying a whole pixel.
    Called by `apply`, before any widget is built."""
    base = max(12, min(18, int(base_px)))          # 14.5, the default, is 14 on screen
    names = globals()
    for name, px in _SCALE.items():
        names[name] = max(9, round(px * base / 14))


def apply(app, base_px: float = 14.5) -> None:
    """Dress the application: style, palette, fonts, stylesheet. Every entry
    point (the app, the screenshot harness, the tests) calls this one
    function, so they all show the same thing."""
    global _style
    set_text_size(base_px)
    register_fonts()
    _style = EscaleStyle()
    app.setStyle(_style)
    app.setPalette(palette())
    font = QFont(SANS)
    font.setPixelSize(FS_BASE)
    font.setWeight(QFont.Weight.Medium)
    app.setFont(font)
    app.setStyleSheet(stylesheet(base_px))


# ---------------------------------------------------------------------------
# Stylesheet
# ---------------------------------------------------------------------------

def stylesheet(base_px: float = 14.5) -> str:
    """Build the application QSS from the tokens.

    Components style themselves through dynamic ``cls`` properties
    (``QLabel[cls="dim"]``…), mirroring the handoff's CSS class names.
    Text sizes come from the scale above (``FS_…``), not from *base_px*.
    """
    fs, fs_small, fs_mono, fs_sec, fs_title = FS_BASE, FS_SM, FS_MD, FS_XS, FS_LG
    return f"""
* {{ outline: none; }}
QWidget {{
    background: transparent;
    color: {INK};
    font-family: "{SANS}";
    font-size: {fs}px;
    font-weight: 400;
}}
QMainWindow, QDialog {{ background: {BG}; }}

/* -- text roles ---------------------------------------------------- */
QLabel[cls~="dim"] {{ color: {MUTE}; }}
QLabel[cls~="faint"] {{ color: {FAINT}; }}
QLabel[cls~="small"] {{ font-size: {fs_small}px; }}
QLabel[cls~="strong"] {{ font-weight: 700; }}
QLabel[cls~="mono"] {{ font-family: "{MONO}"; font-size: {fs_mono}px; }}
QLabel[cls~="sec-title"] {{
    color: {FAINT}; font-size: {fs_sec}px; font-weight: 700;
    letter-spacing: 1px;
}}
QLabel[cls~="lvl-title"] {{ font-size: {fs_title}px; font-weight: 700; }}
QLabel[cls~="lvl-sub"] {{ color: {MUTE}; font-size: {fs_small}px; }}
QLabel[cls~="tb-title"] {{ font-size: {fs_title}px; font-weight: 700; }}
QLabel[cls~="insp-kind"] {{
    color: {FAINT}; font-size: {fs_sec}px; font-weight: 700; letter-spacing: 1px;
}}
QLabel[cls~="insp-title"] {{ font-size: {fs_title}px; font-weight: 700; }}
QLabel[cls~="insp-title-mono"] {{ font-family: "{MONO}"; font-size: {fs}px; font-weight: 600; }}

/* -- buttons -------------------------------------------------------- */
QPushButton[cls~="btn2"] {{
    background: {PANEL2}; border: 1px solid {LINE}; border-radius: {RADIUS}px;
    padding: 0 13px; min-height: 32px; max-height: 32px;
    font-weight: 600; color: {INK};
}}
QPushButton[cls~="btn2"]:hover {{ background: #31323A; border-color: {LINE2}; }}
QPushButton[cls~="btn2"]:pressed {{ background: {PANEL}; }}
QPushButton[cls~="btn2"]:disabled {{ color: {FAINT}; }}
QPushButton[cls~="primary"] {{ background: {RED}; border-color: {RED}; color: white; }}
QPushButton[cls~="primary"]:hover {{ background: {RED_HOVER}; border-color: {RED_HOVER}; }}
QPushButton[cls~="primary"]:pressed {{ background: {RED_PRESSED}; border-color: {RED_PRESSED}; }}
QPushButton[cls~="primary"]:disabled {{ background: {hexa(RED, 0.35)}; border-color: transparent; color: rgba(255,255,255,0.45); }}
QPushButton[cls~="sm"] {{ min-height: 26px; max-height: 26px; padding: 0 10px; font-size: {fs_small}px; }}
QPushButton[cls~="ghost"] {{
    background: transparent; border: 1px solid {LINE2}; border-radius: {RADIUS}px;
    padding: 0 18px; min-height: {CONTROL_H}px; max-height: {CONTROL_H}px; font-weight: 700;
}}
QPushButton[cls~="ghost"]:hover {{ background: {PANEL2}; }}
QPushButton[cls~="ghost"]:pressed {{ background: {PANEL}; }}
QPushButton[cls~="ghost"][cls~="sm"], QPushButton[cls~="good"][cls~="sm"] {{
    min-height: 26px; max-height: 26px; padding: 0 10px; font-weight: 600;
    font-size: {fs_small}px;
}}
QPushButton[cls~="accent"] {{
    background: {RED}; border: 1px solid {RED}; border-radius: {RADIUS}px; color: white;
    padding: 0 18px; min-height: {CONTROL_H}px; max-height: {CONTROL_H}px; font-weight: 700;
}}
QPushButton[cls~="accent"]:hover {{ background: {RED_HOVER}; }}
QPushButton[cls~="accent"]:pressed {{ background: {RED_PRESSED}; border-color: {RED_PRESSED}; }}
QPushButton[cls~="accent"]:disabled {{ background: {hexa(RED, 0.4)}; border-color: transparent; color: rgba(255,255,255,0.5); }}
QPushButton[cls~="good"] {{
    background: {OK}; border: 1px solid {OK}; border-radius: {RADIUS}px; color: {ON_GREEN};
    padding: 0 18px; min-height: {CONTROL_H}px; max-height: {CONTROL_H}px; font-weight: 700;
}}
QPushButton[cls~="good"]:hover {{ background: {OK_HOVER}; }}
QPushButton[cls~="good"]:disabled {{ background: {hexa(OK, 0.4)}; border-color: transparent; color: rgba(16,36,26,0.6); }}

/* -- inputs ---------------------------------------------------------- */
QLineEdit {{
    background: {BG}; border: 1px solid {LINE2}; border-radius: {RADIUS}px;
    padding: 0 12px; min-height: {CONTROL_H - 2}px;
    color: {INK}; selection-background-color: {hexa(RED, 0.35)};
}}
QLineEdit:focus {{ border-color: {RED}; }}
QLineEdit[cls~="mono"] {{ font-family: "{MONO}"; font-size: {fs_mono}px; }}
QLineEdit[cls~="sm"] {{ padding: 0 9px; min-height: {CONTROL_H - 8}px; font-size: {fs_small}px; }}
QLineEdit[state="valid"] {{ border-color: rgba(92,191,110,0.55); }}
QLineEdit[state="invalid"] {{ border-color: rgba(224,37,44,0.6); }}
QLineEdit:disabled {{ color: {FAINT}; }}

/* -- scroll areas ----------------------------------------------------- */
QScrollArea {{ border: none; }}
QCheckBox {{ color: {MUTE}; font-weight: 600; spacing: 7px; }}
QCheckBox:hover {{ color: {INK}; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {LINE2}; border-radius: {RADIUS_SM - 2}px; background: {PANEL}; }}
QCheckBox::indicator:checked {{ background: {RED}; border-color: {RED}; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE2}; border-radius: {RADIUS}px; padding: 6px; }}
QMenu::item {{ color: {INK}; padding: 7px 26px 7px 12px; border-radius: {RADIUS_SM}px; font-weight: 600; }}
QMenu::item:selected {{ background: {HOVER}; }}
QMenu::item:disabled {{ color: {FAINT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 4px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3a3b41; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #3a3b41; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QToolTip {{
    background: {PANEL2}; color: {INK}; border: 1px solid {LINE2};
    padding: 4px 8px;
}}
"""
