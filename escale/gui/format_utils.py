"""Qt-free formatting + colour helpers (safe to import from the data layer)."""

from __future__ import annotations

from datetime import datetime

from escale.gui.theme import Palette


def _hex_to_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def blend(a: str, b: str, t: float) -> str:
    ra, ga, ba = _hex_to_rgb(a)
    rb, gb, bb = _hex_to_rgb(b)
    return f"#{round(ra+(rb-ra)*t):02X}{round(ga+(gb-ga)*t):02X}{round(ba+(bb-ba)*t):02X}"


def tint(hue: str, pct: int, base: str = Palette.PANEL2) -> str:
    return blend(base, hue, pct / 100.0)


def human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0:
            if unit == "B":
                return f"{int(num)} B"
            return f"{num:.0f} {unit}" if num >= 10 else f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def relative_time(dt) -> str:
    if not dt:
        return "—"
    try:
        s = (datetime.now() - dt).total_seconds()
    except Exception:
        return "—"
    if s < 60:
        return "now"
    if s < 3600:
        return f"{int(s // 60)}m"
    if s < 86400:
        return f"{int(s // 3600)}h"
    if s < 86400 * 30:
        return f"{int(s // 86400)}d"
    if s < 86400 * 365:
        return f"{int(s // (86400 * 30))}mo"
    return f"{int(s // (86400 * 365))}y"
