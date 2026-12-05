"""Line icons — the v02 icon set, rendered from inline SVG.

Each icon is the exact path data from the handoff's ``Ico`` component
(24x24 viewBox, 1.7 stroke, round caps/joins), colorized at render time.
"""

from __future__ import annotations

from qtpy.QtCore import QByteArray, QRectF, Qt
from qtpy.QtGui import QIcon, QPainter, QPixmap
from qtpy.QtSvg import QSvgRenderer

_PATHS = {
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>',
    "folderOpen": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v1H3V7z"/><path d="M3 10h18l-2 8H5z"/>',
    "chev": '<path d="M9 6l6 6-6 6"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.2-4.2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    "list": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "cube": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
    "clap": '<rect x="3" y="9" width="18" height="11" rx="2"/><path d="M3 9l2-5h14l2 5M8 4l3 5M13 4l3 5"/>',
    "film": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 4v16M16 4v16M3 9h5M16 9h5M3 15h5M16 15h5"/>',
    "box": '<path d="M12 16V4M8 8l4-4 4 4"/><path d="M5 16v3a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-3"/>',
    "save": '<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4M8 14h8v6H8z"/>',
    "open": '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 13v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5"/>',
    "play": '<path d="M8 5.5v13l11-6.5z"/>',
    "image": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10" r="1.5"/><path d="M21 16l-5-5-7 7"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M3 13l9 5 9-5"/>',
    "file": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14-4.5L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14 4.5L20 16"/><path d="M20 20v-4h-4"/>',
    "check": '<path d="M5 12l5 5L20 7"/>',
    "clock": '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    "download": '<path d="M12 4v11m0 0l-4-4m4 4l4-4"/><path d="M5 19h14"/>',
    "home": '<path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "var": '<path d="M4 6c3 0 3 12 8 12s5-12 8-12"/><path d="M4 18c3 0 3-12 8-12s5 12 8 12" opacity="0.45"/>',
    "macro": '<path d="M4 17l4-10 4 10"/><path d="M5.5 13.5h5"/><path d="M14 7h6M14 12h6M14 17h6"/>',
    "stack": '<rect x="3" y="14" width="18" height="5" rx="1.5"/><rect x="5" y="9.5" width="14" height="4" rx="1.5"/><rect x="7" y="5" width="10" height="3.5" rx="1.5"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a1 1 0 0 1 1-1h10"/>',
    "tag": '<path d="M3 12V4h8l9 9-8 8-9-9z"/><circle cx="7.5" cy="8.5" r="1.2"/>',
    "book": '<path d="M4 5a2 2 0 0 1 2-2h5v17H6a2 2 0 0 0-2 2V5z"/><path d="M20 5a2 2 0 0 0-2-2h-5v17h5a2 2 0 0 1 2 2V5z"/>',
    "plug": '<path d="M9 3v5M15 3v5"/><path d="M6 8h12v3a6 6 0 0 1-12 0V8z"/><path d="M12 17v4"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/>',
    "node": '<rect x="3" y="4" width="7" height="6" rx="1.5"/><rect x="14" y="14" width="7" height="6" rx="1.5"/><path d="M10 7h2a2 2 0 0 1 2 2v6a2 2 0 0 0 2 2"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H9a5 5 0 0 0 0 10h3"/>',
    "frame": '<path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4M9 20H5a1 1 0 0 1-1-1v-4"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "flame": '<path d="M12 21c-3.9 0-6.5-2.6-6.5-6.2 0-3.4 2.4-5.3 3.6-8.3.5 1.9 1.6 3 2.7 3.4-.2-2.8.9-5.6 3.2-7.4-.2 3 1.4 4.6 2.6 6.3 1 1.4 1.4 2.8 1.4 4.3C19 18.2 16.1 21 12 21z"/><path d="M12 21c-1.7 0-2.9-1.2-2.9-2.8 0-1.8 1.4-2.8 2.2-4.4.9 1.3 3.6 2.4 3.6 4.6 0 1.5-1.2 2.6-2.9 2.6z"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.4a2.5 2.5 0 1 1 3.6 2.3c-.8.4-1.2 1-1.2 1.9"/><path d="M12 16.8h.01"/>',
    "alert": '<path d="M12 4l9 15.5H3L12 4z"/><path d="M12 10v4.5M12 17.2h.01"/>',
    "keyboard": '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10h.01M11 10h.01M15 10h.01M7 14h10"/>',
    "dots": '<circle cx="6" cy="12" r="1.2" fill="currentColor"/><circle cx="12" cy="12" r="1.2" fill="currentColor"/><circle cx="18" cy="12" r="1.2" fill="currentColor"/>',
}

_CACHE: dict = {}


def names() -> list[str]:
    """Every icon name available (plugins pick one for their page)."""
    return list(_PATHS)


def icon_pixmap(name: str, color: str, size: int = 16,
                stroke: float = 1.7, dpr: float = 2.0) -> QPixmap:
    """Render icon *name* in *color* at *size* logical pixels."""
    key = (name, color, size, stroke, dpr)
    if key in _CACHE:
        return _CACHE[key]
    body = _PATHS.get(name, _PATHS["info"]).replace("currentColor", color)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size * dpr, size * dpr))
    painter.end()
    px.setDevicePixelRatio(dpr)
    _CACHE[key] = px
    return px


def icon(name: str, color: str, size: int = 16, stroke: float = 1.7) -> QIcon:
    return QIcon(icon_pixmap(name, color, size, stroke))


def svg_pixmap(svg: str, size: int, dpr: float = 2.0) -> QPixmap | None:
    """Render SVG markup (a plugin's own icon.svg) at *size*, or ``None``
    when Qt cannot read it."""
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        return None
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size * dpr, size * dpr))
    painter.end()
    px.setDevicePixelRatio(dpr)
    return px


def plugin_tile(icon_name: str, color: str, size: int = 52, svg: str = "",
                dim: bool = False, dpr: float = 2.0) -> QPixmap:
    """A plugin's icon on the Plugins page: a rounded tile in the plugin's
    colour with its glyph in white — or its own SVG on a dark tile."""
    from qtpy.QtGui import QColor

    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    base = QColor(color or "#5D6068")
    if dim:
        base.setAlphaF(0.35)
    custom = svg_pixmap(svg, int(size * 0.62), dpr) if svg else None
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#26272C") if custom is not None else base)
    s = size * dpr
    painter.drawRoundedRect(QRectF(0, 0, s, s), s * 0.27, s * 0.27)
    glyph = custom or icon_pixmap(icon_name if icon_name in _PATHS else "plug",
                                  "#FFFFFF", int(size * 0.5), 1.9, dpr)
    # both pixmaps are in device pixels here: draw by rect, not at the
    # glyph's own (logical) size
    g = glyph.width()
    off = (s - g) / 2
    painter.drawPixmap(QRectF(off, off, g, glyph.height()), glyph,
                       QRectF(0, 0, glyph.width(), glyph.height()))
    painter.end()
    px.setDevicePixelRatio(dpr)
    return px
