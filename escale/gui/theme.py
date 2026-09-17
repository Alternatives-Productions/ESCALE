"""ESCALE theme — design_handoff v01 ("Operator / Comfortable").

Dark near-black surfaces, single red accent, Space Grotesk display + Geist /
Geist Mono. All widgets read from ``Palette`` and ``category_color()`` so the
whole app re-skins from this one module.
"""

from __future__ import annotations

import glob
import os


class Palette:
    # --- core surfaces (v01 tokens) ---
    BG = "#06070B"
    PANEL = "#0A0C12"
    PANEL2 = "#0D0F17"
    CARD = "#0F1320"
    ELEV = "#161A26"
    INPUT = "#07080E"
    HOVER = "#12141C"

    HAIR = "#1B1D22"        # solid approx of rgba(236,236,234,.075)
    HAIR2 = "#292B30"       # solid approx of rgba(236,236,234,.14)

    INK = "#ECECEA"
    MUTE = "#8C8D94"
    FAINT = "#585A63"

    RED = "#E0252C"
    RED_HI = "#F0343B"
    RED_DIM = "#2A1219"     # solid approx of rgba(224,37,44,.14) over panel
    OK = "#45B662"
    WARN = "#D6A53C"

    CATEGORY = {
        "char": "#D6A53C", "prop": "#A371F7", "env": "#3FB950",
        "clus": "#39C5CF", "lib": "#9A9AA0", "shot": "#2D6BFF",
    }
    FORMAT = {
        "usd": "#2D6BFF", "abc": "#A371F7", "exr": "#D6A53C",
        "tex": "#3FB950", "mov": "#E0252C",
    }

    DISPLAY = "'Space Grotesk', 'Geist', 'DejaVu Sans', sans-serif"
    BODY = "'Geist', 'Inter', 'Segoe UI', 'DejaVu Sans', sans-serif"
    MONO = "'Geist Mono', 'JetBrains Mono', 'Consolas', 'DejaVu Sans Mono', monospace"

    # --- backward-compatible aliases (older widgets/dialogs) ---
    BG_WINDOW = BG
    BG_PANEL = PANEL
    BG_ELEVATED = ELEV
    BG_CARD = CARD
    BG_INPUT = INPUT
    BG_HOVER = HOVER
    BG_SELECTED = RED_DIM
    BORDER = HAIR
    BORDER_STRONG = HAIR2
    TEXT = INK
    TEXT_DIM = MUTE
    TEXT_FAINT = FAINT
    ACCENT = RED
    ACCENT_HOVER = RED_HI
    ACCENT_PRESSED = "#B81E24"
    ERROR = RED_HI


def category_color(code: str) -> str:
    return Palette.CATEGORY.get(code, Palette.RED)


def format_color(fmt: str) -> str:
    return Palette.FORMAT.get(fmt.lower(), Palette.MUTE)


def register_fonts():
    """Register bundled + dropped-in fonts. No-op before a QApplication exists."""
    try:
        from qtpy.QtGui import QFontDatabase, QGuiApplication
        if QGuiApplication.instance() is None:
            return []
        families = []
        dirs = [
            os.path.join(os.path.dirname(__file__), "assets", "fonts"),
            os.path.join(os.path.dirname(__file__), "altui", "assets", "fonts"),
        ]
        for d in dirs:
            for path in sorted(glob.glob(os.path.join(d, "*.ttf")) + glob.glob(os.path.join(d, "*.otf"))):
                fid = QFontDatabase.addApplicationFont(path)
                if fid != -1:
                    families.extend(QFontDatabase.applicationFontFamilies(fid))
        return families
    except Exception:
        return []


def stylesheet() -> str:
    p = Palette
    return f"""
* {{ color: {p.INK}; font-family: {p.BODY}; font-size: 13px; outline: 0; }}
QWidget {{ background: {p.BG}; }}
QMainWindow, QDialog {{ background: {p.BG}; }}

QLabel[role="eyebrow"] {{ font-family: {p.MONO}; font-size: 10px; font-weight: 600;
    color: {p.FAINT}; }}
QLabel[role="display"] {{ font-family: {p.DISPLAY}; font-weight: 600; color: {p.INK}; }}
QLabel[role="dim"] {{ color: {p.MUTE}; }}
QLabel[role="faint"] {{ color: {p.FAINT}; }}
QLabel[role="mono"] {{ font-family: {p.MONO}; color: {p.MUTE}; }}

/* default + variant buttons */
QPushButton {{ background: {p.ELEV}; color: {p.INK}; border: 1px solid {p.HAIR2};
    border-radius: 9px; padding: 8px 14px; font-weight: 600; }}
QPushButton:hover {{ background: #1b2030; border-color: {p.HAIR2}; }}
QPushButton:pressed {{ background: {p.PANEL2}; }}
QPushButton:disabled {{ color: {p.FAINT}; background: {p.PANEL}; border-color: {p.HAIR}; }}
QPushButton[variant="accent"] {{ background: {p.RED}; border: 1px solid {p.RED}; color: white;
    font-weight: 700; }}
QPushButton[variant="accent"]:hover {{ background: {p.RED_HI}; border-color: {p.RED_HI}; }}
QPushButton[variant="accent"]:pressed {{ background: {p.ACCENT_PRESSED}; }}
QPushButton[variant="accent"]:disabled {{ background: {p.ELEV}; border-color: {p.HAIR}; color: {p.FAINT}; }}
QPushButton[variant="ghost"] {{ background: transparent; border: 1px solid {p.HAIR2}; }}
QPushButton[variant="ghost"]:hover {{ background: {p.PANEL2}; }}

/* legacy accent flag still used by create dialogs */
QPushButton[accent="true"] {{ background: {p.RED}; border: 1px solid {p.RED}; color: white; font-weight: 700; }}
QPushButton[accent="true"]:hover {{ background: {p.RED_HI}; border-color: {p.RED_HI}; }}
QPushButton[accent="true"]:disabled {{ background: {p.ELEV}; border-color: {p.HAIR}; color: {p.FAINT}; }}

/* inputs */
QLineEdit, QComboBox, QSpinBox {{ background: {p.INPUT}; border: 1px solid {p.HAIR2};
    border-radius: 9px; padding: 8px 10px; color: {p.INK}; selection-background-color: {p.RED}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {p.RED}; }}
QLineEdit[invalid="true"] {{ border-color: {p.RED_HI}; }}
QLineEdit[valid="true"] {{ border-color: {p.OK}; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QComboBox::down-arrow {{ width: 0; height: 0; border-left: 5px solid transparent;
    border-right: 5px solid transparent; border-top: 6px solid {p.MUTE}; margin-right: 8px; }}
QComboBox QAbstractItemView {{ background: {p.ELEV}; border: 1px solid {p.HAIR2};
    border-radius: 9px; selection-background-color: {p.RED}; padding: 4px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; background: {p.ELEV}; border-left: 1px solid {p.HAIR}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {p.HAIR2}; background: {p.INPUT}; }}
QCheckBox::indicator:checked {{ background: {p.RED}; border-color: {p.RED}; }}

/* menus */
QMenuBar {{ background: {p.PANEL}; border-bottom: 1px solid {p.HAIR}; padding: 2px; }}
QMenuBar::item {{ background: transparent; padding: 5px 10px; border-radius: 5px; }}
QMenuBar::item:selected {{ background: {p.HOVER}; }}
QMenu {{ background: {p.ELEV}; border: 1px solid {p.HAIR2}; border-radius: 9px; padding: 5px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: {p.RED}; color: white; }}
QMenu::separator {{ height: 1px; background: {p.HAIR}; margin: 5px 8px; }}

/* tables (scene files) */
QTableWidget, QTableView {{ background: {p.BG}; border: 0; gridline-color: transparent;
    selection-background-color: {p.RED_DIM}; selection-color: {p.INK}; }}
QHeaderView::section {{ background: {p.BG}; color: {p.FAINT}; padding: 8px 10px; border: 0;
    border-bottom: 1px solid {p.HAIR}; font-family: {p.MONO}; font-size: 10px; font-weight: 600; }}

/* scrollbars */
QScrollArea {{ border: 0; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #20242e; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #2c313d; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #20242e; border-radius: 5px; min-width: 30px; }}

QToolTip {{ background: {p.ELEV}; color: {p.INK}; border: 1px solid {p.HAIR2}; border-radius: 6px; padding: 5px 8px; }}
QSplitter::handle {{ background: {p.HAIR}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
"""
