"""Toolbar icons for the PDF editor (Segoe Fluent Icons / MDL2 glyphs, plus a few drawn ones)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap

from ..gui.icons import glyph_family

GLYPHS = {
    "select": "", "edit": "", "text": "", "image": "", "sign": "",
    "whiteout": "", "rect": "", "ellipse": "", "arrow": "", "ink": "",
    "highlight": "", "underline": "", "strikeout": "", "note": "", "link": "",
    "redact": "", "hand": "", "undo": "", "redo": "", "open": "", "save": "",
    "print": "", "search": "", "zoom_in": "", "zoom_out": "", "fit_page": "",
    "fit_width": "", "rotate_right": "", "rotate_left": "", "delete": "", "copy": "",
    "paste": "", "cut": "", "layers": "", "bold": "", "italic": "",
    "align_left": "", "align_center": "", "align_right": "", "page": "", "add": "",
    "pages": "", "more": "", "lock": "", "close": "", "chevron_down": "",
    "chevron_up": "", "settings": "", "check": "", "info": "", "folder": "",
    "export": "",
}
FALLBACK = {
    "select": "↖", "edit": "✎", "text": "T", "image": "▧", "sign": "✍",
    "whiteout": "□", "rect": "▭", "ellipse": "○", "arrow": "↗", "ink": "∿",
    "highlight": "▨", "underline": "U̲", "strikeout": "S̶", "note": "▤", "link": "∞",
    "redact": "■", "hand": "✋", "undo": "↶", "redo": "↷", "open": "↥", "save": "↓",
    "print": "▣", "search": "⌕", "zoom_in": "+", "zoom_out": "−", "fit_page": "↕",
    "fit_width": "↔", "rotate_right": "↻", "rotate_left": "↺", "delete": "×", "copy": "▥",
    "paste": "▣", "cut": "✂", "layers": "▱", "bold": "B", "italic": "I",
    "align_left": "≔", "align_center": "≡", "align_right": "≕", "page": "▯", "add": "+",
    "pages": "▦", "more": "…", "lock": "⚿", "close": "×", "chevron_down": "⌄",
    "chevron_up": "⌃", "settings": "⚙", "check": "✓", "info": "ⓘ", "folder": "▱", "export": "↗",
}
DRAWN = {"line"}


@lru_cache(maxsize=512)
def pixmap(name: str, color: str, size: int = 18, scale: float = 2.0) -> QPixmap:
    px = int(size * scale)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    if name == "line":
        pen = QPen(QColor(color), px * 0.09, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(px * 0.2, px * 0.8), QPointF(px * 0.8, px * 0.2))
    else:
        family = glyph_family()
        font = QFont(family) if family else QFont()
        font.setPixelSize(int(px * 0.78))
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(QRectF(0, 0, px, px), Qt.AlignCenter, (GLYPHS if family else FALLBACK).get(name, "?"))
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


def icon(name: str, color: str, size: int = 18) -> QIcon:
    ic = QIcon(pixmap(name, color, size))
    return ic


@lru_cache(maxsize=8)
def app_pixmap(size: int = 256) -> QPixmap:
    """Fallback PDF Editor icon (document with a pen) if the .ico asset is missing."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#DC2626"))
    p.drawRoundedRect(QRectF(size * 0.06, size * 0.06, size * 0.88, size * 0.88), size * 0.2, size * 0.2)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRectF(size * 0.26, size * 0.18, size * 0.42, size * 0.62), size * 0.04, size * 0.04)
    pen = QPen(QColor("#FCD34D"), size * 0.07, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(size * 0.48, size * 0.7), QPointF(size * 0.78, size * 0.36))
    p.end()
    return pm


def app_icon() -> QIcon:
    from ..core.paths import asset_path

    for name in ("pdf_editor.ico", "pdf_editor.png"):
        path = asset_path(name)
        if path.is_file():
            return QIcon(str(path))
    return QIcon(app_pixmap())
