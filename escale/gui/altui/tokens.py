"""Design tokens for the altui 'Protocol' kit (pure — no Qt)."""
from __future__ import annotations

COLORS = {
    "deep": "#04050A", "bg": "#0B0E15", "bg2": "#11151F",
    "ink": "#EDEDEA", "mute": "#8A8A86", "faint": "#5C5C58",
    "red": "#E0252C", "red_hi": "#F0343B", "blue": "#2D5BFF",
    "hair": "rgba(237,237,234,0.10)", "hairS": "rgba(237,237,234,0.18)",
}

FONTS = {"body": "Satoshi", "display": "Orbitron", "fallback": "Segoe UI"}

SIZES = {
    "body": 13, "eyebrow": 10, "eyebrow_spacing": 3,
    "radius": 8, "radius_lg": 10, "radius_sm": 3,
    "pad_input": "7px 9px", "pad_btn": "8px 14px", "pad_go": "14px",
}


def qss() -> str:
    """Return the full Qt stylesheet, built from the tokens above."""
    c = COLORS
    return f"""
QWidget {{ background:{c['bg']}; color:{c['ink']}; font-family:'{FONTS['body']}','{FONTS['fallback']}',sans-serif; font-size:{SIZES['body']}px; }}
QLineEdit, QComboBox, QListWidget {{ background:{c['deep']}; border:1px solid {c['hair']}; border-radius:{SIZES['radius']}px; padding:{SIZES['pad_input']}; }}
QListWidget::item {{ padding:5px 2px; }}
QListWidget::item:selected {{ background:transparent; color:{c['ink']}; }}
QPushButton#browse {{ background:{c['bg2']}; border:1px solid {c['hairS']}; border-radius:{SIZES['radius']}px; padding:{SIZES['pad_btn']}; color:{c['ink']}; }}
QPushButton#browse:hover {{ background:#171c28; }}
QPushButton#go {{ background:{c['red']}; color:#FFFFFF; border:none; border-radius:{SIZES['radius_lg']}px; padding:{SIZES['pad_go']}; font-weight:700; letter-spacing:3px; }}
QPushButton#go:hover {{ background:{c['red_hi']}; }}
QPushButton#go:disabled {{ background:{c['bg2']}; color:{c['faint']}; }}
QProgressBar {{ background:{c['bg2']}; border:none; border-radius:{SIZES['radius_sm']}px; max-height:6px; }}
QProgressBar::chunk {{ background:{c['blue']}; border-radius:{SIZES['radius_sm']}px; }}
QCheckBox::indicator {{ width:15px; height:15px; border-radius:4px; border:1px solid {c['hairS']}; background:{c['deep']}; }}
QCheckBox::indicator:checked {{ background:{c['red']}; border-color:{c['red']}; }}
QComboBox::drop-down {{ border:none; }}
"""
