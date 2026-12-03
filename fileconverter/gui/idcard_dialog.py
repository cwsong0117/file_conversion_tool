"""'ID card copy' dialog: front and back of an ID card on one page."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..converters.idcard import (
    WATERMARK_COLORS,
    WATERMARK_MAX_TEXT,
    WATERMARK_STRENGTHS,
    WATERMARK_SUGGESTIONS,
    CardSide,
    IdCardLayout,
    Quad,
    Watermark,
    apply_watermark,
    detect_card_quad,
    load_picture,
    make_watermark,
    render_page_image,
    rotate_card,
    save_page,
    scan_with_wia,
    straighten,
)
from ..core.errors import ConversionError
from ..core.paths import data_dir, unique_path
from .icons import glyph_icon
from .theme import colors, repolish

log = logging.getLogger("fileconverter")

PICTURE_FILTER = "Pictures and scans (*.jpg *.jpeg *.png *.heic *.heif *.webp *.bmp *.tif *.tiff *.avif *.pdf);;All files (*.*)"
PICTURE_EXTS = {".jpg", ".jpeg", ".jfif", ".png", ".heic", ".heif", ".webp", ".bmp", ".tif", ".tiff", ".avif", ".pdf", ".gif"}


def to_pixmap(img: Image.Image) -> QPixmap:
    rgba = img.convert("RGBA")
    qimg = QImage(rgba.tobytes("raw", "RGBA"), rgba.width, rgba.height, rgba.width * 4, QImage.Format_RGBA8888)
    return QPixmap.fromImage(qimg.copy())


class _Busy:
    def __enter__(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()

    def __exit__(self, *exc):
        QApplication.restoreOverrideCursor()
        return False


# ---------------------------------------------------------------------------
# corner editor
# ---------------------------------------------------------------------------
class QuadCanvas(QWidget):
    """Shows a picture with four draggable corner handles."""

    def __init__(self, image: Image.Image, quad: Quad, parent=None):
        super().__init__(parent)
        self.image = image
        self.pixmap = to_pixmap(image)
        self.quad = [QPointF(x, y) for x, y in quad]
        self.drag = -1
        self.setMinimumSize(640, 440)
        self.setMouseTracking(True)

    def _frame(self) -> tuple[float, float, float]:
        w, h = self.width() - 24, self.height() - 24
        scale = min(w / self.pixmap.width(), h / self.pixmap.height())
        ox = (self.width() - self.pixmap.width() * scale) / 2
        oy = (self.height() - self.pixmap.height() * scale) / 2
        return scale, ox, oy

    def _to_widget(self, p: QPointF) -> QPointF:
        s, ox, oy = self._frame()
        return QPointF(ox + p.x() * s, oy + p.y() * s)

    def _to_image(self, p: QPointF) -> QPointF:
        s, ox, oy = self._frame()
        x = min(max((p.x() - ox) / s, 0), self.pixmap.width() - 1)
        y = min(max((p.y() - oy) / s, 0), self.pixmap.height() - 1)
        return QPointF(x, y)

    def set_quad(self, quad: Quad) -> None:
        self.quad = [QPointF(x, y) for x, y in quad]
        self.update()

    def result(self) -> Quad:
        return [(p.x(), p.y()) for p in self.quad]

    def paintEvent(self, _event):
        c = colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        s, ox, oy = self._frame()
        target = QRectF(ox, oy, self.pixmap.width() * s, self.pixmap.height() * s)
        p.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))
        pts = [self._to_widget(q) for q in self.quad]
        shade = QPainterPath()
        shade.addRect(target)
        inner = QPainterPath()
        inner.moveTo(pts[0])
        for q in pts[1:]:
            inner.lineTo(q)
        inner.closeSubpath()
        p.fillPath(shade.subtracted(inner), QColor(0, 0, 0, 110))
        p.setPen(QPen(QColor(c["primary"]), 2.5))
        p.drawPath(inner)
        for i, q in enumerate(pts):
            p.setPen(QPen(QColor(c["primary"]), 2.5))
            p.setBrush(QColor("#FFFFFF") if i != self.drag else QColor(c["primary_soft"]))
            p.drawEllipse(q, 9, 9)
        p.end()

    def mousePressEvent(self, event):
        pos = event.position()
        best, dist = -1, 1e9
        for i, q in enumerate(self.quad):
            w = self._to_widget(q)
            d = (w.x() - pos.x()) ** 2 + (w.y() - pos.y()) ** 2
            if d < dist:
                best, dist = i, d
        if dist <= 26 ** 2:
            self.drag = best
            self.update()

    def mouseMoveEvent(self, event):
        if self.drag >= 0:
            self.quad[self.drag] = self._to_image(event.position())
            self.update()
        else:
            pos = event.position()
            near = any((self._to_widget(q).x() - pos.x()) ** 2 + (self._to_widget(q).y() - pos.y()) ** 2 <= 26 ** 2 for q in self.quad)
            self.setCursor(Qt.SizeAllCursor if near else Qt.ArrowCursor)

    def mouseReleaseEvent(self, _event):
        self.drag = -1
        self.update()


class CornerEditor(QDialog):
    def __init__(self, image: Image.Image, quad: Quad, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Adjust the card corners")
        self.image = image
        self.canvas = QuadCanvas(image, quad)
        hint = QLabel("Drag the four round handles onto the corners of the card.")
        hint.setObjectName("FileMeta")
        detect = QPushButton("Find card automatically")
        detect.clicked.connect(self._detect)
        whole = QPushButton("Use whole picture")
        whole.clicked.connect(lambda: self.canvas.set_quad(self._full()))
        ok = QPushButton("Apply")
        ok.setObjectName("Primary")
        ok.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(detect)
        row.addWidget(whole)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(ok)
        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addWidget(self.canvas, 1)
        layout.addLayout(row)
        self.resize(900, 680)

    def _full(self) -> Quad:
        w, h = self.image.size
        return [(0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1)]

    def _detect(self) -> None:
        with _Busy():
            quad = detect_card_quad(self.image)
        if quad:
            self.canvas.set_quad(quad)
        else:
            QMessageBox.information(self, "Adjust the card corners", "No card outline was found. Drag the corners by hand.")

    def quad(self) -> Quad:
        return self.canvas.result()


# ---------------------------------------------------------------------------
# watermark
# ---------------------------------------------------------------------------
@dataclass
class WatermarkPrefs:
    """What to print across the cards; remembered between sessions (idcard.json in the app data folder)."""

    enabled: bool = False
    text: str = WATERMARK_SUGGESTIONS[0]
    add_date: bool = True
    strength: str = "normal"
    color: str = "red"

    def spec(self) -> Watermark | None:
        return make_watermark(self.text, self.add_date, self.strength, self.color) if self.enabled else None

    def missing_text(self) -> bool:
        """Switched on, but there is nothing to print (no text and no date)."""
        return self.enabled and make_watermark(self.text, self.add_date, self.strength, self.color) is None

    @classmethod
    def load(cls) -> "WatermarkPrefs":
        base = cls()
        try:
            raw = json.loads((data_dir() / "idcard.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return base
        if not isinstance(raw, dict):
            return base
        known = asdict(base)
        prefs = cls(**{k: v for k, v in raw.items() if k in known and isinstance(v, type(known[k]))})
        prefs.text = prefs.text[:WATERMARK_MAX_TEXT]
        if prefs.strength not in WATERMARK_STRENGTHS:
            prefs.strength = "normal"
        if prefs.color not in WATERMARK_COLORS:
            prefs.color = "red"
        return prefs

    def save(self) -> None:
        path = data_dir() / "idcard.json"
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass


def _sample_card() -> Image.Image:
    """A generic card for the watermark preview while no picture has been added yet."""
    card = Image.new("RGB", (856, 540), (232, 240, 252))
    d = ImageDraw.Draw(card)
    d.rectangle([0, 0, 856, 90], fill=(40, 100, 175))
    d.rectangle([40, 130, 250, 420], fill=(170, 170, 175), outline=(80, 80, 80), width=3)
    d.ellipse([90, 170, 200, 290], fill=(220, 200, 180))
    for i in range(4):
        d.rectangle([290, 150 + i * 60, 640 - i * 45, 172 + i * 60], fill=(125, 135, 155))
    return card


class WatermarkDialog(QDialog):
    """Choose the watermark text, strength and color, with a live look at the result."""

    def __init__(self, prefs: WatermarkPrefs, sample: Image.Image | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Watermark")
        self.sample = (sample or _sample_card()).convert("RGB")
        self.sample.thumbnail((440, 280), Image.Resampling.LANCZOS)

        intro = QLabel(
            "Print a line of text across both card pictures, so this soft copy can't be reused for anything else. "
            "The text becomes part of the pictures, so it can't be switched off later by opening the PDF."
        )
        intro.setObjectName("FileMeta")
        intro.setWordWrap(True)

        self.text = QComboBox()
        self.text.setEditable(True)
        self.text.setInsertPolicy(QComboBox.NoInsert)
        self.text.addItems(list(WATERMARK_SUGGESTIONS))
        self.text.setCurrentText(prefs.text)
        self.text.lineEdit().setMaxLength(WATERMARK_MAX_TEXT)
        self.text.lineEdit().setPlaceholderText("Text to print, e.g. For rental application only")
        self.add_date = QCheckBox("Add today's date")
        self.add_date.setChecked(prefs.add_date)
        self.strength = QComboBox()
        for key, label in (("light", "Light"), ("normal", "Normal"), ("strong", "Strong")):
            self.strength.addItem(label, key)
        self.strength.setCurrentIndex(max(0, self.strength.findData(prefs.strength)))
        self.color = QComboBox()
        for key, label in (("red", "Red"), ("gray", "Gray"), ("blue", "Blue")):
            self.color.addItem(label, key)
        self.color.setCurrentIndex(max(0, self.color.findData(prefs.color)))

        self.preview = QLabel()
        self.preview.setObjectName("PagePreview")
        self.preview.setFixedSize(460, 300)
        self.preview.setAlignment(Qt.AlignCenter)
        self.warning = QLabel("")
        self.warning.setObjectName("FileMeta")
        self.warning.setWordWrap(True)
        self.ok = QPushButton("OK")
        self.ok.setObjectName("Primary")
        self.ok.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel("Text"), 0, 0)
        form.addWidget(self.text, 0, 1, 1, 3)
        form.addWidget(self.add_date, 1, 1, 1, 3)
        form.addWidget(QLabel("Strength"), 2, 0)
        form.addWidget(self.strength, 2, 1)
        form.addWidget(QLabel("Color"), 2, 2)
        form.addWidget(self.color, 2, 3)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.warning, 1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)
        layout.addWidget(intro)
        layout.addLayout(form)
        layout.addWidget(self.preview, 0, Qt.AlignHCenter)
        layout.addLayout(buttons)

        self.text.editTextChanged.connect(self._update)
        self.add_date.toggled.connect(self._update)
        self.strength.currentIndexChanged.connect(self._update)
        self.color.currentIndexChanged.connect(self._update)
        self._update()

    def result_prefs(self) -> WatermarkPrefs:
        return WatermarkPrefs(
            enabled=True,
            text=self.text.currentText(),
            add_date=self.add_date.isChecked(),
            strength=self.strength.currentData(),
            color=self.color.currentData(),
        )

    def _update(self, *_args) -> None:
        spec = self.result_prefs().spec()
        picture = self.sample
        if spec is not None:
            picture = apply_watermark(picture, spec, 0)
            self.warning.setText("")
        else:
            self.warning.setText("Type the text to print, or turn on the date.")
        self.ok.setEnabled(spec is not None)
        self.preview.setPixmap(to_pixmap(picture).scaled(self.preview.width() - 8, self.preview.height() - 8, Qt.KeepAspectRatio, Qt.SmoothTransformation))


# ---------------------------------------------------------------------------
# one side of the card
# ---------------------------------------------------------------------------
class CardSlot(QFrame):
    changed = Signal()

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("CardSlot")
        self.setProperty("dragging", False)
        self.setAcceptDrops(True)
        self.title = title
        self.side: CardSide | None = None
        self.auto_quad: Quad | None = None
        self.base: Image.Image | None = None   # straightened card before extra rotation
        self.card: Image.Image | None = None
        self.auto_crop = True
        self.watermark = None   # callable returning the Watermark to show on the picture (set by the dialog)

        heading = QLabel(title)
        heading.setObjectName("SectionTitle")
        self.status = QLabel("")
        self.status.setObjectName("SlotStatus")
        self.preview = QLabel("Drop a photo or scan here\nor use the buttons below")
        self.preview.setObjectName("CardPreview")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(336, 212)
        self.preview.setProperty("filled", False)

        self.choose_btn = self._button("Choose picture…", "folder", self.choose, primary=True)
        self.scan_btn = self._button("Scan…", "upload", self.scan)
        self.scan_btn.setToolTip("Scan the card with a flatbed scanner (Windows scan dialog)")
        self.left_btn = self._tool("refresh", "Rotate left", lambda: self.rotate(-90), mirror=True)
        self.right_btn = self._tool("refresh", "Rotate right", lambda: self.rotate(90))
        self.crop_btn = self._tool("open", "Adjust the card corners", self.adjust)
        self.clear_btn = self._tool("close", "Remove picture", self.clear)

        head = QHBoxLayout()
        head.addWidget(heading)
        head.addStretch(1)
        head.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        buttons.addWidget(self.choose_btn)
        if os.name == "nt":
            buttons.addWidget(self.scan_btn)
        else:
            self.scan_btn.hide()
        buttons.addStretch(1)
        for b in (self.left_btn, self.right_btn, self.crop_btn, self.clear_btn):
            buttons.addWidget(b)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        layout.addLayout(head)
        layout.addWidget(self.preview, 0, Qt.AlignHCenter)
        layout.addLayout(buttons)
        self._update_buttons()

    # -- widgets --------------------------------------------------------------
    def _button(self, text, glyph, slot, primary=False) -> QPushButton:
        b = QPushButton(" " + text)
        if primary:
            b.setObjectName("Primary")
            b.setStyleSheet("padding: 6px 14px; font-size: 13px;")
        b.setIcon(glyph_icon(glyph, colors()["primary_text"] if primary else colors()["text"], 13))
        b.clicked.connect(slot)
        return b

    def _tool(self, glyph, tip, slot, mirror=False) -> QToolButton:
        b = QToolButton()
        b.setObjectName("RowAction")
        icon = glyph_icon(glyph, colors()["text"], 16)
        if mirror:
            pm = icon.pixmap(32, 32).toImage().mirrored(True, False)
            from PySide6.QtGui import QIcon

            icon = QIcon(QPixmap.fromImage(pm))
        b.setIcon(icon)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        return b

    def _update_buttons(self) -> None:
        has = self.side is not None
        for b in (self.left_btn, self.right_btn, self.crop_btn, self.clear_btn):
            b.setEnabled(has)

    def _set_status(self, text: str, state: str) -> None:
        self.status.setText(text)
        self.status.setProperty("state", state)
        repolish(self.status)

    # -- loading --------------------------------------------------------------
    def choose(self) -> None:
        start = getattr(self.window(), "last_dir", "") or str(Path.home() / "Pictures")
        path, _ = QFileDialog.getOpenFileName(self, f"Choose the {self.title.lower()} of the card", start, PICTURE_FILTER)
        if path:
            self.window().last_dir = str(Path(path).parent)
            self.load_path(Path(path))

    def scan(self) -> None:
        target = Path(tempfile.gettempdir()) / f"fct_scan_{self.title.lower()}_{os.getpid()}.jpg"
        try:
            path = scan_with_wia(target)
        except ConversionError as exc:
            QMessageBox.information(self, "Scan", str(exc))
            return
        if path:
            self.load_path(path)

    def load_path(self, path: Path) -> None:
        try:
            with _Busy():
                image = load_picture(path)
                self.side = CardSide(path=path, image=image, auto_crop=self.auto_crop)
                self.auto_quad = detect_card_quad(image) if self.auto_crop else None
                self._rebuild()
        except ConversionError as exc:
            QMessageBox.warning(self, "ID card copy", f"{path.name}: {exc}")
        except Exception as exc:  # noqa: BLE001
            log.exception("could not load %s", path)
            QMessageBox.warning(self, "ID card copy", f"{path.name} could not be opened.\n{exc}")

    def _rebuild(self) -> None:
        if self.side is None:
            return
        image = self.side.source()
        quad = self.side.quad or (self.auto_quad if self.side.auto_crop else None)
        self.base = straighten(image, quad)
        self.card = rotate_card(self.base, self.side.rotation)
        if self.side.quad is not None:
            self._set_status("✓ Corners set by hand", "ok")
        elif quad is not None:
            self._set_status("✓ Card found and straightened", "ok")
        elif self.side.auto_crop:
            self._set_status("⚠ Card edges not found – adjust the corners", "warn")
        else:
            self._set_status("Whole picture used", "")
        self._show()
        self._update_buttons()
        self.changed.emit()

    def _show(self) -> None:
        if self.card is None:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Drop a photo or scan here\nor use the buttons below")
            self.preview.setProperty("filled", False)
        else:
            box = (self.preview.width() - 12, self.preview.height() - 12)
            shown = self.card
            mark = self.watermark() if self.watermark else None
            if mark is not None:   # show the picture the way it will be saved
                shown = self.card.convert("RGB")
                shown.thumbnail(box, Image.Resampling.LANCZOS)
                shown = apply_watermark(shown, mark, 0)
            pm = to_pixmap(shown).scaled(box[0], box[1], Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview.setPixmap(pm)
            self.preview.setProperty("filled", True)
        repolish(self.preview)

    def refresh(self) -> None:
        """Redraw the picture, e.g. after the watermark changed."""
        self._show()

    def rotate(self, delta: int) -> None:
        if self.side is None or self.base is None:
            return
        self.side.rotation = (self.side.rotation + delta) % 360
        self.card = rotate_card(self.base, self.side.rotation)
        self._show()
        self.changed.emit()

    def adjust(self) -> None:
        if self.side is None:
            return
        image = self.side.source()
        w, h = image.size
        quad = self.side.quad or self.auto_quad or [(0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1)]
        editor = CornerEditor(image, quad, self)
        if editor.exec():
            self.side.quad = editor.quad()
            with _Busy():
                self._rebuild()

    def clear(self) -> None:
        self.side = self.base = self.card = None
        self.auto_quad = None
        self._set_status("", "")
        self._show()
        self._update_buttons()
        self.changed.emit()

    def set_auto_crop(self, enabled: bool) -> None:
        self.auto_crop = enabled
        if self.side is not None and self.side.quad is None:
            with _Busy():
                self.side.auto_crop = enabled
                if enabled and self.auto_quad is None:
                    self.auto_quad = detect_card_quad(self.side.source())
                self._rebuild()

    # -- drag & drop ----------------------------------------------------------
    def _dropped_path(self, event) -> Path | None:
        if not event.mimeData().hasUrls():
            return None
        for url in event.mimeData().urls():
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in PICTURE_EXTS:
                return Path(url.toLocalFile())
        return None

    def dragEnterEvent(self, event):
        if self._dropped_path(event):
            event.acceptProposedAction()
            self.setProperty("dragging", True)
            repolish(self)

    def dragLeaveEvent(self, _event):
        self.setProperty("dragging", False)
        repolish(self)

    def dropEvent(self, event):
        self.setProperty("dragging", False)
        repolish(self)
        path = self._dropped_path(event)
        if path:
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.load_path(path))

    def mouseDoubleClickEvent(self, _event):
        if self.side is None:
            self.choose()


# ---------------------------------------------------------------------------
# dialog
# ---------------------------------------------------------------------------
class IdCardDialog(QDialog):
    def __init__(self, parent=None, start_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("ID card copy")
        self.last_dir = start_dir
        intro = QLabel(
            "Put the front and back of an ID card on one page, like a photocopy. Use photos from your "
            "phone or a scanner – the card is found, straightened and printed at its real size."
        )
        intro.setObjectName("FileMeta")
        intro.setWordWrap(True)

        self.wm = WatermarkPrefs.load()
        self.front = CardSlot("Front")
        self.back = CardSlot("Back")
        for slot in (self.front, self.back):
            slot.changed.connect(self.schedule_preview)
            slot.watermark = self.watermark_spec

        self.page_preview = QLabel()
        self.page_preview.setObjectName("PagePreview")
        self.page_preview.setFixedSize(300, 424)
        self.page_preview.setAlignment(Qt.AlignCenter)

        self.page_size = QComboBox()
        self.page_size.addItem("A4", "a4")
        self.page_size.addItem("US Letter", "letter")
        self.card_size = QComboBox()
        self.card_size.addItem("Actual size (85.6 × 54 mm)", "actual")
        self.card_size.addItem("Large (fills half the page)", "large")
        self.output = QComboBox()
        self.output.addItem("PDF document", "pdf")
        self.output.addItem("JPG picture", "jpg")
        self.output.addItem("PNG picture", "png")
        self.auto = QCheckBox("Find and straighten the card automatically")
        self.auto.setChecked(True)
        self.rounded = QCheckBox("Rounded card corners")
        self.rounded.setChecked(True)
        self.border = QCheckBox("Thin outline around the cards")
        self.border.setChecked(True)
        for w in (self.page_size, self.card_size, self.output):
            w.currentIndexChanged.connect(self.schedule_preview)
        for w in (self.rounded, self.border):
            w.toggled.connect(self.schedule_preview)
        self.auto.toggled.connect(self._toggle_auto)

        options = QGridLayout()
        options.setHorizontalSpacing(10)
        options.setVerticalSpacing(8)
        options.addWidget(QLabel("Page"), 0, 0)
        options.addWidget(self.page_size, 0, 1)
        options.addWidget(QLabel("Card size"), 1, 0)
        options.addWidget(self.card_size, 1, 1)
        options.addWidget(QLabel("Save as"), 2, 0)
        options.addWidget(self.output, 2, 1)
        options.addWidget(self.auto, 3, 0, 1, 2)
        options.addWidget(self.rounded, 4, 0, 1, 2)
        options.addWidget(self.border, 5, 0, 1, 2)

        right = QVBoxLayout()
        title = QLabel("Page preview")
        title.setObjectName("SectionTitle")
        right.addWidget(title)
        right.addWidget(self.page_preview, 0, Qt.AlignHCenter)
        right.addSpacing(6)
        right.addLayout(options)
        right.addStretch(1)

        self.wm_check = QCheckBox("Add a watermark")
        self.wm_check.setChecked(self.wm.enabled)
        self.wm_check.setToolTip("Print a line of text across both pictures, so this copy can't be reused for anything else")
        self.wm_check.toggled.connect(self._wm_toggled)
        self.wm_btn = QPushButton("Customize…")
        self.wm_btn.clicked.connect(self.edit_watermark)
        self.wm_summary = QLabel("")
        self.wm_summary.setObjectName("FileMeta")
        wm_row = QHBoxLayout()
        wm_row.setContentsMargins(4, 0, 4, 0)
        wm_row.setSpacing(10)
        wm_row.addWidget(self.wm_check)
        wm_row.addWidget(self.wm_btn)
        wm_row.addWidget(self.wm_summary, 1)

        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(self.front)
        left.addWidget(self.back)
        left.addLayout(wm_row)
        left.addStretch(1)

        body = QHBoxLayout()
        body.setSpacing(18)
        body.addLayout(left, 1)
        body.addLayout(right)

        self.note = QLabel("")
        self.note.setObjectName("FileMeta")
        self.save_btn = QPushButton("Save page…")
        self.save_btn.setObjectName("Primary")
        self.save_btn.clicked.connect(self.save)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self.note, 1)
        bottom.addWidget(close)
        bottom.addWidget(self.save_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)
        layout.addWidget(intro)
        layout.addLayout(body, 1)
        layout.addLayout(bottom)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.update_preview)
        self._wm_changed()
        self.update_preview()
        self.resize(940, 640)
        self.last_saved: Path | None = None

    # -- helpers ----------------------------------------------------------------
    def layout_options(self, dpi: int | None = None) -> IdCardLayout:
        return IdCardLayout(
            page_size=self.page_size.currentData(),
            card_size=self.card_size.currentData(),
            output=self.output.currentData(),
            rounded=self.rounded.isChecked(),
            border=self.border.isChecked(),
            dpi=dpi or 300,
            watermark=self.wm.spec(),
        )

    # -- watermark ----------------------------------------------------------------
    def watermark_spec(self) -> Watermark | None:
        return self.wm.spec()

    def _wm_toggled(self, on: bool) -> None:
        self.wm.enabled = on
        self._wm_changed()

    def _wm_changed(self) -> None:
        spec = self.wm.spec()
        if self.wm.missing_text():
            self.wm_summary.setText("Nothing to print – open Customize…")
        elif spec is not None:
            self.wm_summary.setText(QFontMetrics(self.wm_summary.font()).elidedText(f"“{spec.label}”", Qt.ElideRight, 330))
        else:
            self.wm_summary.setText("")
        for slot in (self.front, self.back):
            slot.refresh()
        self.schedule_preview()

    def edit_watermark(self) -> None:
        sample = next((s.card for s in (self.front, self.back) if s.card is not None), None)
        dialog = WatermarkDialog(self.wm, sample, self)
        if dialog.exec():
            self.wm = dialog.result_prefs()          # choosing the options switches the watermark on
            self.wm_check.blockSignals(True)
            self.wm_check.setChecked(True)
            self.wm_check.blockSignals(False)
            self._wm_changed()
            self.wm.save()

    def done(self, result: int) -> None:
        self.wm.save()
        super().done(result)

    def cards(self) -> tuple[Image.Image | None, Image.Image | None]:
        cards = [s.card for s in (self.front, self.back) if s.card is not None]
        if not cards:
            return None, None
        return cards[0], (cards[1] if len(cards) > 1 else None)

    def _toggle_auto(self, enabled: bool) -> None:
        for slot in (self.front, self.back):
            slot.set_auto_crop(enabled)

    def schedule_preview(self) -> None:
        self._timer.start(60)

    def update_preview(self) -> None:
        first, second = self.cards()
        missing = self.wm.missing_text()
        self.save_btn.setEnabled(first is not None and not missing)
        if first is None:
            page = Image.new("RGB", (210, 297), (255, 255, 255))
            pm = to_pixmap(page).scaled(self.page_preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.page_preview.setPixmap(pm)
            self.note.setText("Add a picture of the front (and back) of the card to begin.")
            return
        layout = self.layout_options()
        page = render_page_image(first, second, layout, dpi=96 if layout.watermark else 48)
        pm = to_pixmap(page).scaled(self.page_preview.width() - 2, self.page_preview.height() - 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.page_preview.setPixmap(pm)
        if missing:
            self.note.setText("The watermark has nothing to print – open Customize…, or switch it off.")
        else:
            self.note.setText("" if second is not None else "Only one side added – add the other side for a front-and-back copy.")

    # -- saving -------------------------------------------------------------------
    def default_path(self) -> Path:
        fmt = self.output.currentData()
        source = next((s.side.path for s in (self.front, self.back) if s.side and s.side.path and "fct_scan_" not in s.side.path.name), None)
        folder = source.parent if source else Path(self.last_dir or (Path.home() / "Documents"))
        return unique_path(folder / f"ID card copy.{fmt}")

    def save(self, path: Path | None = None) -> Path | None:
        first, second = self.cards()
        if first is None or self.wm.missing_text():   # never save an unmarked copy by mistake
            return None
        fmt = self.output.currentData()
        interactive = path is None
        if path is None:
            filters = {"pdf": "PDF document (*.pdf)", "jpg": "JPG picture (*.jpg)", "png": "PNG picture (*.png)"}
            chosen, _ = QFileDialog.getSaveFileName(self, "Save the ID card page", str(self.default_path()), filters[fmt])
            if not chosen:
                return None
            path = Path(chosen)
            if path.suffix.lower().lstrip(".") not in (fmt, "jpeg"):
                path = path.with_suffix(f".{fmt}")
        try:
            with _Busy():
                save_page(first, second, self.layout_options(), path)
        except Exception as exc:  # noqa: BLE001
            log.exception("saving ID card page failed")
            QMessageBox.warning(self, "ID card copy", f"The page could not be saved:\n{exc}")
            return None
        self.last_saved = path
        self.wm.save()
        log.info("ID card page saved to %s", path)
        if interactive:
            self._saved_message(path)
        return path

    def _saved_message(self, path: Path) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("ID card copy")
        box.setIcon(QMessageBox.Information)
        box.setText(f"Saved <b>{path.name}</b>")
        box.setInformativeText(str(path.parent))
        open_btn = box.addButton("Open", QMessageBox.AcceptRole)
        folder_btn = box.addButton("Show in folder", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        elif box.clickedButton() is folder_btn:
            subprocess.Popen(["explorer", "/select,", str(path)])


__all__ = ["IdCardDialog"]
