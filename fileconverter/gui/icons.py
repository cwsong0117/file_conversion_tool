"""Icons drawn at runtime: file-type badges and Windows symbol-font glyphs (no image assets needed)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPainterPath, QPixmap

from ..core.formats import FORMATS
from ..core.paths import asset_path

# Segoe Fluent Icons (Windows 11) / Segoe MDL2 Assets (Windows 10) share these code points.
GLYPHS = {
    "add": "",
    "close": "",
    "settings": "",
    "folder": "",
    "folder_open": "",
    "upload": "",
    "info": "",
    "list": "",
    "check": "",
    "error": "",
    "warning": "",
    "chevron_down": "",
    "arrow": "",
    "refresh": "",
    "delete": "",
    "file": "",
    "more": "",
    "open": "",
    "idcard": "",
    "pdfedit": "\ue70f",
    "combine": "\ue81e",
}


@lru_cache(maxsize=1)
def glyph_family() -> str | None:
    families = set(QFontDatabase.families())
    for name in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if name in families:
            return name
    return None


_FALLBACK = {"add": "+", "close": "✕", "settings": "⚙", "folder": "\U0001F4C1", "folder_open": "\U0001F4C2",
             "upload": "⇪", "info": "i", "list": "☰", "check": "✓", "error": "!", "warning": "!",
             "chevron_down": "▾", "arrow": "→", "refresh": "↻", "delete": "✕", "file": "\U0001F4C4",
             "more": "…", "open": "↗", "idcard": "▭", "pdfedit": "✎",
             "combine": "\u2295"}


def glyph_icon(name: str, color: str, size: int = 16) -> QIcon:
    return QIcon(glyph_pixmap(name, color, size))


@lru_cache(maxsize=256)
def glyph_pixmap(name: str, color: str, size: int = 16, scale: float = 2.0) -> QPixmap:
    px = int(size * scale)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    family = glyph_family()
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)
    painter.setPen(QColor(color))
    if family:
        font = QFont(family)
        font.setPixelSize(int(px * 0.78))
        text = GLYPHS.get(name, "?")
    else:
        font = QFont("Segoe UI Symbol")
        font.setPixelSize(int(px * 0.8))
        text = _FALLBACK.get(name, "?")
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, px, px), Qt.AlignCenter, text)
    painter.end()
    pm.setDevicePixelRatio(scale)
    return pm


def _ext_label(fmt_key: str) -> str:
    label = fmt_key.upper()
    if fmt_key.startswith("tar."):
        label = fmt_key.split(".", 1)[1].upper()
    return label[:5]


@lru_cache(maxsize=512)
def file_badge(fmt_key: str | None, size: int = 40, scale: float = 2.0) -> QPixmap:
    """A document-shaped badge with a coloured label showing the file extension."""
    w = int(size * 0.82 * scale)
    h = int(size * scale)
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    fmt = FORMATS.get(fmt_key or "")
    color = QColor(fmt.badge_color if fmt else "#94A3B8")
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    fold = w * 0.30
    r = w * 0.10
    body = QPainterPath()
    body.moveTo(r, 0)
    body.lineTo(w - fold, 0)
    body.lineTo(w, fold)
    body.lineTo(w, h - r)
    body.quadTo(w, h, w - r, h)
    body.lineTo(r, h)
    body.quadTo(0, h, 0, h - r)
    body.lineTo(0, r)
    body.quadTo(0, 0, r, 0)
    light = QColor(color)
    light.setAlpha(38)
    p.fillPath(body, QColor("#FFFFFF"))
    p.fillPath(body, light)
    p.setPen(Qt.NoPen)
    corner = QPainterPath()
    corner.moveTo(w - fold, 0)
    corner.lineTo(w - fold, fold * 0.75)
    corner.quadTo(w - fold, fold, w - fold * 0.75, fold)
    corner.lineTo(w, fold)
    corner.closeSubpath()
    fold_color = QColor(color)
    fold_color.setAlpha(110)
    p.fillPath(corner, fold_color)
    band = QRectF(0, h * 0.52, w, h * 0.30)
    p.setBrush(color)
    p.drawRoundedRect(band.adjusted(w * 0.06, 0, -w * 0.06, 0), r * 0.8, r * 0.8)
    label = _ext_label(fmt_key or "?") if fmt else "?"
    font = QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(int(band.height() * (0.62 if len(label) <= 3 else 0.50 if len(label) == 4 else 0.42)))
    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(band, Qt.AlignCenter, label)
    outline = QColor(color)
    outline.setAlpha(90)
    p.setPen(outline)
    p.setBrush(Qt.NoBrush)
    p.drawPath(body)
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


def app_icon() -> QIcon:
    for name in ("app.ico", "app.png"):
        path = asset_path(name)
        if path.is_file():
            return QIcon(str(path))
    return QIcon(draw_app_pixmap(256))


def draw_app_pixmap(size: int = 256) -> QPixmap:
    """Fallback app icon if the asset files are missing."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#4F46E5"))
    p.drawRoundedRect(QRectF(size * 0.06, size * 0.06, size * 0.88, size * 0.88), size * 0.2, size * 0.2)
    p.setPen(QColor("#FFFFFF"))
    font = QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(int(size * 0.42))
    p.setFont(font)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, "⇄")
    p.end()
    return pm


__all__ = ["glyph_icon", "glyph_pixmap", "file_badge", "app_icon", "QPointF"]
