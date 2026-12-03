"""Light and dark colour themes (Qt palette + style sheet)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication

LIGHT = {
    "bg": "#F3F5FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "hover": "#F1F4F9",
    "border": "#E2E7EF",
    "border_strong": "#C9D1DE",
    "text": "#0F172A",
    "muted": "#64748B",
    "primary": "#4F46E5",
    "primary_hover": "#4338CA",
    "primary_pressed": "#3730A3",
    "primary_soft": "#EEF2FF",
    "primary_text": "#FFFFFF",
    "success": "#15803D",
    "success_soft": "#DCFCE7",
    "danger": "#DC2626",
    "danger_hover": "#B91C1C",
    "danger_soft": "#FEE2E2",
    "warning": "#B45309",
    "warning_soft": "#FEF3C7",
    "info": "#0369A1",
    "info_soft": "#E0F2FE",
    "scroll": "#CBD2DD",
}

DARK = {
    "bg": "#0E1116",
    "surface": "#171B22",
    "surface_alt": "#1C212A",
    "hover": "#222833",
    "border": "#2A313C",
    "border_strong": "#3B4452",
    "text": "#E7EAF0",
    "muted": "#98A2B3",
    "primary": "#6366F1",
    "primary_hover": "#7477F4",
    "primary_pressed": "#5458E2",
    "primary_soft": "#252A4D",
    "primary_text": "#FFFFFF",
    "success": "#4ADE80",
    "success_soft": "#12301F",
    "danger": "#F87171",
    "danger_hover": "#EF4444",
    "danger_soft": "#3B1818",
    "warning": "#FBBF24",
    "warning_soft": "#3A2E10",
    "info": "#38BDF8",
    "info_soft": "#0F2A3A",
    "scroll": "#3B4452",
}

_current: dict[str, str] = dict(LIGHT)


def colors() -> dict[str, str]:
    return _current


def system_prefers_dark() -> bool:
    try:
        hints = QApplication.styleHints()
        return hints.colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


QSS = """
{font_rule}
QWidget {{ color: {text}; }}
QMainWindow, QDialog {{ background: {bg}; }}
QWidget#Central {{ background: {bg}; }}
QToolTip {{ background: {surface}; color: {text}; border: 1px solid {border_strong}; padding: 5px 7px; border-radius: 6px; }}

/* header */
QFrame#Header {{ background: {surface}; border-bottom: 1px solid {border}; }}
QLabel#AppTitle {{ font-size: 17px; font-weight: 600; }}
QLabel#AppSubtitle {{ color: {muted}; font-size: 12px; }}

/* buttons */
QPushButton {{
    background: {surface}; border: 1px solid {border_strong}; border-radius: 8px;
    padding: 7px 14px; font-size: 13px;
}}
QPushButton:hover {{ background: {hover}; }}
QPushButton:pressed {{ background: {border}; }}
QPushButton:disabled {{ color: {muted}; background: {surface_alt}; border-color: {border}; }}
QPushButton#Primary {{
    background: {primary}; color: {primary_text}; border: 1px solid {primary};
    font-weight: 600; font-size: 14px; padding: 9px 26px; border-radius: 9px;
}}
QPushButton#Primary:hover {{ background: {primary_hover}; border-color: {primary_hover}; }}
QPushButton#Primary:pressed {{ background: {primary_pressed}; }}
QPushButton#Primary:disabled {{ background: {border_strong}; border-color: {border_strong}; color: {surface}; }}
QPushButton#Danger {{
    background: {danger}; color: #FFFFFF; border: 1px solid {danger};
    font-weight: 600; font-size: 14px; padding: 9px 26px; border-radius: 9px;
}}
QPushButton#Danger:hover {{ background: {danger_hover}; }}
QPushButton#Ghost, QToolButton#Ghost {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 6px 10px; }}
QPushButton#Ghost:hover, QToolButton#Ghost:hover {{ background: {hover}; border-color: {border}; }}
QToolButton#Ghost::menu-indicator {{ image: none; width: 0; }}
QToolButton#RowAction {{ background: transparent; border: none; border-radius: 6px; padding: 4px; }}
QToolButton#RowAction:hover {{ background: {hover}; }}
QPushButton#FormatButton {{
    background: {primary_soft}; color: {primary}; border: 1px solid transparent; border-radius: 8px;
    padding: 6px 10px; font-weight: 600; font-size: 13px; min-width: 84px; text-align: left;
}}
QPushButton#FormatButton:hover {{ border-color: {primary}; }}
QPushButton#FormatButton:disabled {{ background: {surface_alt}; color: {muted}; }}
QPushButton#FormatChip {{
    background: {surface}; border: 1px solid {border}; border-radius: 7px; padding: 6px 2px;
    font-weight: 600; font-size: 12px; min-width: 58px;
}}
QPushButton#FormatChip:hover {{ border-color: {primary}; color: {primary}; background: {primary_soft}; }}
QPushButton#FormatChip[current="true"] {{ background: {primary}; color: {primary_text}; border-color: {primary}; }}
QPushButton#LinkButton {{ background: transparent; border: none; color: {primary}; padding: 0; font-weight: 600; }}
QPushButton#LinkButton:hover {{ text-decoration: underline; }}

/* drop zone */
QFrame#DropZone {{ background: {surface}; border: 2px dashed {border_strong}; border-radius: 14px; }}
QFrame#DropZone[dragging="true"] {{ background: {primary_soft}; border-color: {primary}; }}
QFrame#DropZone:hover {{ border-color: {primary}; }}
QLabel#DropTitle {{ font-size: 18px; font-weight: 600; }}
QLabel#DropHint {{ color: {muted}; font-size: 12px; }}

/* file list */
QLabel#SectionTitle {{ font-size: 14px; font-weight: 600; }}
QScrollArea#FileScroll {{ background: transparent; border: none; }}
QWidget#FileListBody {{ background: transparent; }}
QFrame#FileRow {{ background: {surface}; border: 1px solid {border}; border-radius: 10px; }}
QFrame#FileRow:hover {{ border-color: {border_strong}; }}
QFrame#FileRow[selected="true"] {{ border-color: {primary}; }}
QLabel#FileName {{ font-size: 13px; font-weight: 600; }}
QLabel#FileMeta {{ color: {muted}; font-size: 12px; }}
QLabel#FileMeta[state="failed"] {{ color: {danger}; }}
QLabel#FileMeta[state="done"] {{ color: {success}; }}
QLabel#Arrow {{ color: {muted}; font-size: 16px; }}
QLabel#Status {{ border-radius: 9px; padding: 3px 10px; font-size: 12px; font-weight: 600; background: {surface_alt}; color: {muted}; }}
QLabel#Status[state="queued"] {{ background: {info_soft}; color: {info}; }}
QLabel#Status[state="running"] {{ background: {primary_soft}; color: {primary}; }}
QLabel#Status[state="done"] {{ background: {success_soft}; color: {success}; }}
QLabel#Status[state="failed"] {{ background: {danger_soft}; color: {danger}; }}
QLabel#Status[state="cancelled"] {{ background: {warning_soft}; color: {warning}; }}
QLabel#Status[state="unsupported"] {{ background: {danger_soft}; color: {danger}; }}

QProgressBar {{ background: {border}; border: none; border-radius: 3px; height: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {primary}; border-radius: 3px; }}
QProgressBar#RowProgress {{ max-height: 4px; min-height: 4px; border-radius: 2px; }}
QProgressBar#RowProgress::chunk {{ border-radius: 2px; }}

/* bottom bar */
QFrame#BottomBar {{ background: {surface}; border-top: 1px solid {border}; }}
QLabel#Summary {{ color: {muted}; font-size: 12px; }}
QLabel#Summary[state="done"] {{ color: {success}; font-weight: 600; }}
QLabel#Summary[state="failed"] {{ color: {danger}; font-weight: 600; }}

/* inputs */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {surface}; border: 1px solid {border_strong}; border-radius: 7px; padding: 5px 8px; min-height: 20px;
    selection-background-color: {primary}; selection-color: {primary_text};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {primary}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {muted}; background: {surface_alt}; }}
QComboBox {{ padding-right: 26px; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({img_arrow_down}); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{ background: {surface}; border: 1px solid {border_strong}; selection-background-color: {primary_soft}; selection-color: {text}; outline: none; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 26px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right; width: 22px; border: none;
    border-left: 1px solid {border}; border-top-right-radius: 7px; background: {surface_alt};
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right; width: 22px; border: none;
    border-left: 1px solid {border}; border-bottom-right-radius: 7px; background: {surface_alt};
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: {hover}; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({img_arrow_up}); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({img_arrow_down}); width: 9px; height: 9px; }}
QCheckBox, QRadioButton {{ spacing: 7px; font-size: 13px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 18px; height: 18px; }}
QCheckBox::indicator:unchecked {{ image: url({img_check_off}); }}
QCheckBox::indicator:checked {{ image: url({img_check_on}); }}
QRadioButton::indicator:unchecked {{ image: url({img_radio_off}); }}
QRadioButton::indicator:checked {{ image: url({img_radio_on}); }}
QSlider::groove:horizontal {{ height: 4px; background: {border}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {primary}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QSlider::sub-page:horizontal {{ background: {primary}; border-radius: 2px; }}

QTabWidget::pane {{ border: 1px solid {border}; border-radius: 10px; background: {surface}; top: -1px; }}
QTabBar::tab {{ background: transparent; border: none; padding: 8px 14px; color: {muted}; font-weight: 600; }}
QTabBar::tab:selected {{ color: {primary}; border-bottom: 2px solid {primary}; }}
QTabBar::tab:hover {{ color: {text}; }}
QGroupBox {{ border: 1px solid {border}; border-radius: 10px; margin-top: 14px; padding: 12px 10px 8px 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {muted}; }}

/* ID card dialog */
QFrame#CardSlot {{ background: {surface}; border: 1px solid {border}; border-radius: 12px; }}
QFrame#CardSlot[dragging="true"] {{ background: {primary_soft}; border: 2px dashed {primary}; }}
QLabel#CardPreview {{ background: {surface_alt}; border: 2px dashed {border_strong}; border-radius: 10px; color: {muted}; font-size: 12px; }}
QLabel#CardPreview[filled="true"] {{ background: {surface}; border: 1px solid {border}; }}
QLabel#PagePreview {{ background: #FFFFFF; border: 1px solid {border_strong}; }}
QLabel#SlotStatus {{ color: {muted}; font-size: 12px; }}
QLabel#SlotStatus[state="ok"] {{ color: {success}; }}
QLabel#SlotStatus[state="warn"] {{ color: {warning}; }}

/* format picker popup */
QFrame#FormatPicker {{ background: {surface}; border: 1px solid {border_strong}; border-radius: 12px; }}
QListWidget#CategoryList {{ background: transparent; border: none; outline: none; font-size: 13px; }}
QListWidget#CategoryList::item {{ padding: 7px 10px; border-radius: 7px; margin: 1px 0; }}
QListWidget#CategoryList::item:selected {{ background: {primary_soft}; color: {primary}; font-weight: 600; }}
QListWidget#CategoryList::item:hover:!selected {{ background: {hover}; }}
QWidget#ChipArea {{ background: transparent; }}

/* combine PDFs */
QListWidget#MergeList {{ background: {surface}; border: 1px solid {border}; border-radius: 10px; outline: none; padding: 4px; }}
QListWidget#MergeList::item {{ padding: 6px 8px; border-radius: 7px; margin: 1px 0; }}
QListWidget#MergeList::item:selected {{ background: {primary_soft}; color: {text}; }}
QListWidget#MergeList::item:hover:!selected {{ background: {hover}; }}
QLabel#PickerEmpty {{ color: {muted}; }}

QTableWidget {{ background: {surface}; border: 1px solid {border}; border-radius: 10px; gridline-color: {border}; selection-background-color: {primary_soft}; selection-color: {text}; }}
QHeaderView::section {{ background: {surface_alt}; border: none; border-bottom: 1px solid {border}; padding: 6px; font-weight: 600; color: {muted}; }}
QTextEdit, QPlainTextEdit {{ background: {surface}; border: 1px solid {border}; border-radius: 8px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {scroll}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {scroll}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QMenu {{ background: {surface}; border: 1px solid {border_strong}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 5px; }}
QMenu::item:selected {{ background: {primary_soft}; color: {text}; }}
QMenu::separator {{ height: 1px; background: {border}; margin: 4px 6px; }}
QStatusBar {{ background: {surface}; color: {muted}; }}
"""


_image_dir: list[Path] = []


def _indicator_images(c: dict[str, str], tag: str) -> dict[str, str]:
    """Draw check box / radio / arrow images in the theme colours (style sheets need image files)."""
    if not _image_dir:
        import atexit
        import shutil

        _image_dir.append(Path(tempfile.mkdtemp(prefix="fct_theme_")))
        atexit.register(shutil.rmtree, str(_image_dir[0]), True)
    folder = _image_dir[0]
    size = 36
    paths: dict[str, str] = {}

    def make(name: str, draw) -> None:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        draw(p)
        p.end()
        path = folder / f"{tag}_{name}.png"
        pm.save(str(path))
        paths[f"img_{name}"] = path.as_posix()

    def box(p, fill, border):
        p.setPen(QPen(QColor(border), 2.4))
        p.setBrush(QColor(fill))
        p.drawRoundedRect(QRectF(3, 3, size - 6, size - 6), 7, 7)

    def check_on(p):
        box(p, c["primary"], c["primary"])
        pen = QPen(QColor(c["primary_text"]), 4.2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        path = QPainterPath(QPointF(10, 18.5))
        path.lineTo(15.5, 24)
        path.lineTo(26, 12.5)
        p.drawPath(path)

    def radio_off(p):
        p.setPen(QPen(QColor(c["border_strong"]), 2.4))
        p.setBrush(QColor(c["surface"]))
        p.drawEllipse(QRectF(3, 3, size - 6, size - 6))

    def radio_on(p):
        p.setPen(QPen(QColor(c["primary"]), 2.4))
        p.setBrush(QColor(c["surface"]))
        p.drawEllipse(QRectF(3, 3, size - 6, size - 6))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["primary"]))
        p.drawEllipse(QRectF(10, 10, size - 20, size - 20))

    def chevron(points):
        def draw(p):
            pen = QPen(QColor(c["muted"]), 4)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            path = QPainterPath(QPointF(*points[0]))
            for pt in points[1:]:
                path.lineTo(*pt)
            p.drawPath(path)
        return draw

    make("check_off", lambda p: box(p, c["surface"], c["border_strong"]))
    make("check_on", check_on)
    make("radio_off", radio_off)
    make("radio_on", radio_on)
    make("arrow_down", chevron([(8, 13), (18, 23), (28, 13)]))
    make("arrow_up", chevron([(8, 23), (18, 13), (28, 23)]))
    return paths


def apply_theme(app: QApplication, mode: str = "system") -> str:
    """Apply 'light', 'dark' or 'system'. Returns the effective mode."""
    dark = mode == "dark" or (mode == "system" and system_prefers_dark())
    palette_colors = DARK if dark else LIGHT
    _current.clear()
    _current.update(palette_colors)
    c = palette_colors
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(c["bg"]))
    pal.setColor(QPalette.WindowText, QColor(c["text"]))
    pal.setColor(QPalette.Base, QColor(c["surface"]))
    pal.setColor(QPalette.AlternateBase, QColor(c["surface_alt"]))
    pal.setColor(QPalette.Text, QColor(c["text"]))
    pal.setColor(QPalette.Button, QColor(c["surface"]))
    pal.setColor(QPalette.ButtonText, QColor(c["text"]))
    pal.setColor(QPalette.Highlight, QColor(c["primary"]))
    pal.setColor(QPalette.HighlightedText, QColor(c["primary_text"]))
    pal.setColor(QPalette.ToolTipBase, QColor(c["surface"]))
    pal.setColor(QPalette.ToolTipText, QColor(c["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(c["muted"]))
    pal.setColor(QPalette.Link, QColor(c["primary"]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c["muted"]))
    app.setPalette(pal)
    images = _indicator_images(c, "dark" if dark else "light")
    font_rule = '* { font-family: "Segoe UI", "Segoe UI Variable", Arial; }' if sys.platform == "win32" else ""
    app.setStyleSheet(QSS.format(font_rule=font_rule, **c, **images))
    return "dark" if dark else "light"


def repolish(widget) -> None:
    """Re-apply the style sheet after a dynamic property changed."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()
