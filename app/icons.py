"""TGDrop v1.2.0 crisp vector icon system.

Lucide-style geometric outlines (``viewBox="0 0 24 24"``, ``stroke-width``
``1.6``, round caps/joins, ``fill="none"``) rendered via QtSvg with a
DPR-aware in-memory cache so icons stay razor-sharp on Retina / 4K displays
and never re-parse SVG during hover or repaint. Zero emojis.
"""

from __future__ import annotations

import html
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtGui import QIcon, QPixmap

# Refined geometric TGDrop brand mark (SVG Tiny 1.2 safe for QtSvg):
# Electric azure gradient squircle with subtle inner highlight and a sculpted
# high-speed twin-chevron drop + catch-tray glyph. No third-party branding.
APP_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="tgdrop_bg_dark" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#3B82F6"/>
      <stop offset="100%" stop-color="#1D4ED8"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="56" height="56" rx="16" fill="url(#tgdrop_bg_dark)"/>
  <rect x="4.75" y="4.75" width="54.5" height="54.5" rx="15.25" fill="none" stroke="#FFFFFF" stroke-opacity="0.22" stroke-width="1.5"/>
  <path d="M24 20.5 L32 28.5 L40 20.5" fill="none" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M32 16 V37.5" fill="none" stroke="#FFFFFF" stroke-width="4.2" stroke-linecap="round"/>
  <path d="M22.5 29.5 L32 39 L41.5 29.5" fill="none" stroke="#FFFFFF" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M18.5 44.5 C21 48 25.5 49 32 49 C38.5 49 43 48 45.5 44.5" fill="none" stroke="#FFFFFF" stroke-width="4.0" stroke-linecap="round"/>
</svg>"""

_LIGHT_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="tgdrop_bg_light" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#2563EB"/>
      <stop offset="100%" stop-color="#1E40AF"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="56" height="56" rx="16" fill="url(#tgdrop_bg_light)"/>
  <rect x="4.75" y="4.75" width="54.5" height="54.5" rx="15.25" fill="none" stroke="#FFFFFF" stroke-opacity="0.26" stroke-width="1.5"/>
  <path d="M24 20.5 L32 28.5 L40 20.5" fill="none" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M32 16 V37.5" fill="none" stroke="#FFFFFF" stroke-width="4.2" stroke-linecap="round"/>
  <path d="M22.5 29.5 L32 39 L41.5 29.5" fill="none" stroke="#FFFFFF" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M18.5 44.5 C21 48 25.5 49 32 49 C38.5 49 43 48 45.5 44.5" fill="none" stroke="#FFFFFF" stroke-width="4.0" stroke-linecap="round"/>
</svg>"""


def _svg(body: str, stroke_width: float = 1.6) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{{color}}" stroke-width="{stroke_width}" '
        'stroke-linecap="round" stroke-linejoin="round">' + body + "</svg>"
    )


# ---------------------------------------------------------------------------
# Canonical Lucide-style icon set (24x24 outlines)
# ---------------------------------------------------------------------------
SVG_ICONS: dict[str, str] = {
    # App / navigation
    "sun": _svg('<circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.2M12 19.3v2.2M4.3 4.3l1.6 1.6M18.1 18.1l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.3 19.7l1.6-1.6M18.1 5.9l1.6-1.6"/>'),
    "moon": _svg('<path d="M20.6 13.6A8.4 8.4 0 0 1 10.4 3.4a8.4 8.4 0 1 0 10.2 10.2z"/>'),
    "link": _svg('<path d="M10.2 13.2a4.4 4.4 0 0 0 6.3.2l2.6-2.6a4.4 4.4 0 0 0-6.2-6.2l-1.5 1.4"/><path d="M13.8 10.8a4.4 4.4 0 0 0-6.3-.2l-2.6 2.6a4.4 4.4 0 0 0 6.2 6.2l1.4-1.4"/>'),
    "download": _svg('<path d="M20.5 15v3.5a1.8 1.8 0 0 1-1.8 1.8H5.3a1.8 1.8 0 0 1-1.8-1.8V15"/><path d="M7.2 10.4 12 15.2l4.8-4.8"/><path d="M12 15.2V3.7"/>'),
    "settings": _svg('<circle cx="12" cy="12" r="3.2"/><path d="M19.2 14.8a1.7 1.7 0 0 0 .34 1.87l.06.06a2.05 2.05 0 1 1-2.9 2.9l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56v.17a2.05 2.05 0 1 1-4.1 0v-.09a1.7 1.7 0 0 0-1.11-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06a2.05 2.05 0 1 1-2.9-2.9l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03h-.17a2.05 2.05 0 1 1 0-4.1h.09a1.7 1.7 0 0 0 1.56-1.11 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2.05 2.05 0 1 1 2.9-2.9l.06.06a1.7 1.7 0 0 0 1.87.34h.08a1.7 1.7 0 0 0 1.03-1.56v-.17a2.05 2.05 0 1 1 4.1 0v.09a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06a2.05 2.05 0 1 1 2.9 2.9l-.06.06a1.7 1.7 0 0 0-.34 1.87v.08a1.7 1.7 0 0 0 1.56 1.03h.17a2.05 2.05 0 1 1 0 4.1h-.09a1.7 1.7 0 0 0-1.56 1.03z"/>'),
    "sliders": _svg('<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1.5" y1="14" x2="6.5" y2="14"/><line x1="9.5" y1="8" x2="14.5" y2="8"/><line x1="17.5" y1="16" x2="22.5" y2="16"/>'),
    "clock": _svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 1.9"/>'),
    # Clipboard / edit
    "clipboard": _svg('<rect x="8" y="2.8" width="8" height="4" rx="1.2"/><path d="M16 4.8h1.8a1.8 1.8 0 0 1 1.8 1.8v13a1.8 1.8 0 0 1-1.8 1.8H6.2a1.8 1.8 0 0 1-1.8-1.8v-13a1.8 1.8 0 0 1 1.8-1.8H8"/>'),
    "paste": _svg('<rect x="8" y="2.8" width="8" height="4" rx="1.2"/><path d="M16 4.8h1.8a1.8 1.8 0 0 1 1.8 1.8v13a1.8 1.8 0 0 1-1.8 1.8H6.2a1.8 1.8 0 0 1-1.8-1.8v-13a1.8 1.8 0 0 1 1.8-1.8H8"/>'),
    "copy": _svg('<rect x="9" y="9" width="12.2" height="12.2" rx="2.2"/><path d="M5.2 15H4.4A2.2 2.2 0 0 1 2.2 12.8V4.4A2.2 2.2 0 0 1 4.4 2.2h8.4A2.2 2.2 0 0 1 15 4.4v.8"/>'),
    "check": _svg('<path d="M20 6.5 9.2 17.3 4 12.1"/>', stroke_width=2.0),
    "x": _svg('<path d="M18 6 6 18M6 6l12 12"/>', stroke_width=1.9),
    "close": _svg('<path d="M18 6 6 18M6 6l12 12"/>', stroke_width=1.9),
    # Actions
    "play": _svg('<path d="M7 4.8 19 12 7 19.2z"/>'),
    "pause": _svg('<rect x="6.2" y="4.6" width="3.8" height="14.8" rx="1.1"/><rect x="14" y="4.6" width="3.8" height="14.8" rx="1.1"/>'),
    "play_circle": _svg('<circle cx="12" cy="12" r="9"/><path d="M10.2 8.6 15.6 12l-5.4 3.4z"/>'),
    "refresh": _svg('<path d="M20.8 4.2v5h-5"/><path d="M20.3 9.2a8.2 8.2 0 1 0 .6 4.6"/>'),
    "folder": _svg('<path d="M21.5 18.5a1.8 1.8 0 0 1-1.8 1.8H4.3a1.8 1.8 0 0 1-1.8-1.8v-13a1.8 1.8 0 0 1 1.8-1.8h4.6l2 2.8h8.8a1.8 1.8 0 0 1 1.8 1.8z"/>'),
    "external": _svg('<path d="M18 13.2v5.3a1.8 1.8 0 0 1-1.8 1.8H5.5a1.8 1.8 0 0 1-1.8-1.8V7.8A1.8 1.8 0 0 1 5.5 6h5.3"/><path d="M14.8 2.8H21v6.2"/><path d="M10.2 13.8 21 3"/>'),
    "external-link": _svg('<path d="M18 13.2v5.3a1.8 1.8 0 0 1-1.8 1.8H5.5a1.8 1.8 0 0 1-1.8-1.8V7.8A1.8 1.8 0 0 1 5.5 6h5.3"/><path d="M14.8 2.8H21v6.2"/><path d="M10.2 13.8 21 3"/>'),
    "trash": _svg('<path d="M3.5 6.2h17"/><path d="M18.6 6.2 17.7 19a1.9 1.9 0 0 1-1.9 1.8H8.2a1.9 1.9 0 0 1-1.9-1.8L5.4 6.2"/><path d="M9.8 10.4v6.2M14.2 10.4v6.2"/><path d="M9.2 6.2V4.4a1.6 1.6 0 0 1 1.6-1.6h2.4a1.6 1.6 0 0 1 1.6 1.6v1.8"/>'),
    "eye": _svg('<path d="M2.2 12S5.8 5.4 12 5.4 21.8 12 21.8 12 18.2 18.6 12 18.6 2.2 12 2.2 12z"/><circle cx="12" cy="12" r="2.9"/>'),
    "eye-off": _svg('<path d="M17.6 17.4A9.8 9.8 0 0 1 12 18.6C5.8 18.6 2.2 12 2.2 12a17.4 17.4 0 0 1 4.6-5.4"/><path d="M9.8 5.7A9.8 9.8 0 0 1 12 5.4c6.2 0 9.8 6.6 9.8 6.6a17.5 17.5 0 0 1-2.1 3"/><path d="M9.9 9.9a2.9 2.9 0 0 0 4.1 4.1"/><path d="M2.2 2.2l19.6 19.6"/>'),
    # Media types
    "file-text": _svg('<path d="M14 2.5H6.4A1.9 1.9 0 0 0 4.5 4.4v15.2a1.9 1.9 0 0 0 1.9 1.9h11.2a1.9 1.9 0 0 0 1.9-1.9V6z"/><path d="M14 2.5V6h3.5"/><path d="M8.6 13h6.8M8.6 16.6h6.8M8.6 9.4H11"/>'),
    "save": _svg('<path d="M14 2.5H6.4A1.9 1.9 0 0 0 4.5 4.4v15.2a1.9 1.9 0 0 0 1.9 1.9h11.2a1.9 1.9 0 0 0 1.9-1.9V6z"/><path d="M14 2.5V6h3.5"/><path d="M8.6 13h6.8M8.6 16.6h6.8M8.6 9.4H11"/>'),
    "image": _svg('<rect x="3" y="3" width="18" height="18" rx="2.4"/><circle cx="8.6" cy="8.6" r="1.7"/><path d="m21 15.4-4.6-4.6L5.2 21"/>'),
    "photo": _svg('<rect x="3" y="3" width="18" height="18" rx="2.4"/><circle cx="8.6" cy="8.6" r="1.7"/><path d="m21 15.4-4.6-4.6L5.2 21"/>'),
    "video": _svg('<path d="m22.2 7.4-5.8 3.3 5.8 3.3z"/><rect x="1.8" y="5.6" width="13.6" height="12.8" rx="2.2"/>'),
    "music": _svg('<path d="M9 18.4V5.6l12-2v12.8"/><circle cx="6" cy="18.4" r="3"/><circle cx="18" cy="16.4" r="3"/>'),
    "audio": _svg('<path d="M9 18.4V5.6l12-2v12.8"/><circle cx="6" cy="18.4" r="3"/><circle cx="18" cy="16.4" r="3"/>'),
    "archive": _svg('<rect x="2.5" y="4" width="19" height="4.6" rx="1.2"/><path d="M4.4 8.6v10.2a1.8 1.8 0 0 0 1.8 1.8h11.6a1.8 1.8 0 0 0 1.8-1.8V8.6"/><path d="M10 13h4"/>'),
    "file": _svg('<path d="M14 2.5H6.4A1.9 1.9 0 0 0 4.5 4.4v15.2a1.9 1.9 0 0 0 1.9 1.9h11.2a1.9 1.9 0 0 0 1.9-1.9V6z"/><path d="M14 2.5V6h3.5"/>'),
    "document": _svg('<path d="M14 2.5H6.4A1.9 1.9 0 0 0 4.5 4.4v15.2a1.9 1.9 0 0 0 1.9 1.9h11.2a1.9 1.9 0 0 0 1.9-1.9V6z"/><path d="M14 2.5V6h3.5"/><path d="M8.6 13h6.8M8.6 16.6h6.8"/>'),
    "sticker": _svg('<path d="M15.2 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8.8z"/><path d="M15.2 3v5.8H21"/>'),
    # Meta / UI
    "shield": _svg('<path d="M12 21.6s7.8-3.7 7.8-9.6V5l-7.8-3-7.8 3v7c0 5.9 7.8 9.6 7.8 9.6z"/>'),
    "globe": _svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a14.5 14.5 0 0 1 3.8 9 14.5 14.5 0 0 1-3.8 9 14.5 14.5 0 0 1-3.8-9A14.5 14.5 0 0 1 12 3z"/>'),
    "key": _svg('<circle cx="7.5" cy="15.6" r="4.6"/><path d="m10.8 12.3 8.6-8.6M15.8 7.2l3 3M18.4 4.6l1.9 1.9"/>'),
    "chevron-right": _svg('<path d="m9.2 5.6 6.4 6.4-6.4 6.4"/>'),
    "chevron-left": _svg('<path d="M14.8 5.6 8.4 12l6.4 6.4"/>'),
    "chevron_down": _svg('<path d="m5.6 9.2 6.4 6.4 6.4-6.4"/>'),
    "arrow-right": _svg('<path d="M4.5 12h15"/><path d="m13.2 5.6 6.4 6.4-6.4 6.4"/>'),
    "arrow-up": _svg('<path d="M12 19.5v-15"/><path d="m5.6 10.8 6.4-6.4 6.4 6.4"/>'),
    "layers": _svg('<path d="m12 2.6 9.5 5-9.5 5-9.5-5z"/><path d="m2.5 12.4 9.5 5 9.5-5"/><path d="m2.5 17 9.5 5 9.5-5"/>'),
    "more-horizontal": _svg('<circle cx="5" cy="12" r="1.15" fill="{color}" stroke="none"/><circle cx="12" cy="12" r="1.15" fill="{color}" stroke="none"/><circle cx="19" cy="12" r="1.15" fill="{color}" stroke="none"/>'),
    "info": _svg('<circle cx="12" cy="12" r="9"/><path d="M12 16.4v-5"/><path d="M12 8.1h.01"/>'),
    "alert": _svg('<circle cx="12" cy="12" r="9"/><path d="M12 7.6V13"/><path d="M12 16.4h.01"/>'),
    "alert-circle": _svg('<circle cx="12" cy="12" r="9"/><path d="M12 7.6V13"/><path d="M12 16.4h.01"/>'),
    "log-out": _svg('<path d="M9 21H5.8A1.8 1.8 0 0 1 4 19.2V4.8A1.8 1.8 0 0 1 5.8 3H9"/><path d="m15.6 16.4 4.4-4.4-4.4-4.4"/><path d="M20 12H9.5"/>'),
    "logout": _svg('<path d="M9 21H5.8A1.8 1.8 0 0 1 4 19.2V4.8A1.8 1.8 0 0 1 5.8 3H9"/><path d="m15.6 16.4 4.4-4.4-4.4-4.4"/><path d="M20 12H9.5"/>'),
    "wifi": _svg('<path d="M2.4 9.3a14 14 0 0 1 19.2 0"/><path d="M5.6 12.7a9.6 9.6 0 0 1 12.8 0"/><path d="M8.8 15.9a5.2 5.2 0 0 1 6.4 0"/><path d="M12 19.2h.01"/>'),
    "zap": _svg('<path d="M13.2 2.4 4 13.6h6.2L10.8 21.6 20 10.4h-6.2z"/>'),
    "terminal": _svg('<path d="m4.5 17 5.4-5-5.4-5"/><path d="M12.5 19h7"/>'),
    "search": _svg('<circle cx="11" cy="11" r="7.4"/><path d="m20.6 20.6-4.2-4.2"/>'),
    "sparkles": _svg('<path d="M12 3.2 13.9 8.5 19.2 10.4 13.9 12.3 12 17.6 10.1 12.3 4.8 10.4 10.1 8.5z"/><path d="M18.6 16.2l.9 2.3 2.3.9-2.3.9-.9 2.3-.9-2.3-2.3-.9 2.3-.9z"/>'),
}

_MEDIA_ICON_MAP: dict[str, str] = {
    "video": "video",
    "video_note": "video",
    "animation": "video",
    "photo": "image",
    "audio": "music",
    "voice": "music",
    "sticker": "sticker",
    "document": "file-text",
    "text": "file-text",
}


def media_type_icon_name(media_type: str) -> str:
    """Map normalized media_type strings to an icon key."""
    return _MEDIA_ICON_MAP.get((media_type or "").lower(), "file-text")


def _screen_dpr() -> float:
    """Return a crisp device pixel ratio capped for low-RAM efficiency."""
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance()
    if app is not None and app.primaryScreen() is not None:
        return max(1.5, min(3.0, float(app.primaryScreen().devicePixelRatio())))
    return 2.0


def render_svg_pixmap(svg_xml: str, size: int = 20, dpr: float | None = None) -> "QPixmap":
    """Render an SVG string into a crisp high-DPI QPixmap at logical size."""
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer

    ratio = _screen_dpr() if dpr is None else max(1.0, float(dpr))
    pixel_dim = max(1, int(round(size * ratio)))

    renderer = QSvgRenderer(QByteArray(svg_xml.encode("utf-8")))
    px = QPixmap(pixel_dim, pixel_dim)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    px.setDevicePixelRatio(ratio)
    return px


@lru_cache(maxsize=64)
def render_avatar_pixmap(
    initial: str,
    bg_color: str = "#2563EB",
    size: int = 34,
    fg_color: str = "#FFFFFF",
) -> "QPixmap":
    """Render a crisp circular user-initial avatar badge with guaranteed contrast."""
    ch = html.escape((initial or "U").strip()[:1].upper() or "U")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
        f'<circle cx="20" cy="20" r="19" fill="{bg_color}"/>'
        f'<text x="20" y="25.5" text-anchor="middle" fill="{fg_color}" '
        'font-family="Segoe UI, SF Pro Text, Inter, sans-serif" font-size="16" '
        f'font-weight="700">{ch}</text></svg>'
    )
    return render_svg_pixmap(svg, size=size)


def logo_svg_for_theme(theme_name: str) -> str:
    """Return the TGDrop brand logo SVG suited to the active theme."""
    return _LIGHT_LOGO_SVG if theme_name == "light" else APP_LOGO_SVG


@lru_cache(maxsize=512)
def _render_icon_pixmap(name: str, color: str, size: int, dpr_key: float) -> "QPixmap":
    template = SVG_ICONS.get(name, SVG_ICONS["file-text"])
    svg_xml = template.format(color=color)
    return render_svg_pixmap(svg_xml, size=size, dpr=dpr_key)


def _current_dpr_key() -> float:
    return round(_screen_dpr(), 2)


def get_icon(name: str, color: str = "#F4F4F5", size: int = 20) -> "QIcon":
    """Return a cached, DPR-aware QIcon rendered from the inline SVG library."""
    from PySide6.QtGui import QIcon

    key_dpr = _current_dpr_key()
    pixmap = _render_icon_pixmap(name, color, size, key_dpr)
    icon = QIcon(pixmap)
    if key_dpr < 2.0:
        icon.addPixmap(_render_icon_pixmap(name, color, size, 2.0))
    return icon


def clear_icon_cache() -> None:
    """Clear the in-memory icon pixmap cache (used by tests and DPR changes)."""
    _render_icon_pixmap.cache_clear()
    render_avatar_pixmap.cache_clear()
    get_app_logo_pixmap.cache_clear()
    get_app_icon.cache_clear()


@lru_cache(maxsize=32)
def get_app_logo_pixmap(size: int = 36, theme_name: str = "dark") -> "QPixmap":
    """Return the TGDrop geometric logo mark rendered as a crisp QPixmap."""
    return render_svg_pixmap(logo_svg_for_theme(theme_name), size=size)


@lru_cache(maxsize=8)
def get_app_icon(size: int = 64) -> "QIcon":
    """Return the TGDrop application QIcon."""
    from PySide6.QtGui import QIcon

    return QIcon(render_svg_pixmap(APP_LOGO_SVG, size=size))
