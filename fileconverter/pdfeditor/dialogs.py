"""Dialogs: signature, page numbers, watermark, password, document properties."""

from __future__ import annotations

import io
import time
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.paths import data_dir
from .panels import ColorButton

SCRIPT_FONTS = ["Segoe Script", "Ink Free", "Lucida Handwriting", "Brush Script MT", "Freestyle Script", "Mistral",
                "Segoe Print", "Gabriola", "Kristen ITC", "Bradley Hand ITC", "Edwardian Script ITC", "Vladimir Script",
                "Dancing Script", "Caveat", "Comic Neue", "URW Chancery L", "Z003"]
SIGNATURE_COLORS = {"Black": "#111111", "Blue": "#1D3E9E", "Red": "#B91C1C"}


def qimage_png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def trim_transparent(img: QImage, margin: int = 6) -> QImage:
    """Crop an ARGB image to its visible content."""
    w, h = img.width(), img.height()
    xs, ys = [], []
    step = 2
    for y in range(0, h, step):
        for x in range(0, w, step):
            if img.pixelColor(x, y).alpha() > 10:
                xs.append(x)
                ys.append(y)
    if not xs:
        return img
    x0, x1 = max(0, min(xs) - margin), min(w, max(xs) + margin)
    y0, y1 = max(0, min(ys) - margin), min(h, max(ys) + margin)
    return img.copy(x0, y0, x1 - x0, y1 - y0)


class SignaturePad(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(520, 210)
        self.setCursor(Qt.CrossCursor)
        self.strokes: list[list[QPointF]] = []
        self.color = QColor("#111111")

    def clear(self) -> None:
        self.strokes = []
        self.update()
        self.changed.emit()

    def is_empty(self) -> bool:
        return not any(len(s) > 1 for s in self.strokes)

    def _path(self, stroke, scale: float = 1.0) -> QPainterPath:
        pts = [QPointF(p.x() * scale, p.y() * scale) for p in stroke]
        path = QPainterPath(pts[0])
        if len(pts) < 3:
            for p in pts[1:]:
                path.lineTo(p)
            return path
        for i in range(1, len(pts) - 1):
            mid = (pts[i] + pts[i + 1]) / 2
            path.quadTo(pts[i], mid)
        path.lineTo(pts[-1])
        return path

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#FFFFFF"))
        p.setPen(QPen(QColor("#CBD5E1"), 1, Qt.DashLine))
        y = self.height() * 0.72
        p.drawLine(QPointF(24, y), QPointF(self.width() - 24, y))
        if self.is_empty():
            p.setPen(QColor("#94A3B8"))
            p.drawText(self.rect().adjusted(0, 0, 0, -int(self.height() * 0.35)), Qt.AlignCenter, "Draw your signature here")
        p.setPen(QPen(self.color, 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for s in self.strokes:
            if len(s) > 1:
                p.drawPath(self._path(s))
        p.setPen(QPen(QColor("#CBD5E1")))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def mousePressEvent(self, e) -> None:
        self.strokes.append([e.position()])
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self.strokes and e.buttons() & Qt.LeftButton:
            self.strokes[-1].append(e.position())
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        self.changed.emit()

    def to_png(self, color: str) -> bytes:
        scale = 3
        img = QImage(self.width() * scale, self.height() * scale, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(color), 2.6 * scale, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for s in self.strokes:
            if len(s) > 1:
                p.drawPath(self._path(s, scale))
        p.end()
        return qimage_png(trim_transparent(img, 12))


def render_typed_signature(name: str, family: str, color: str) -> bytes:
    font = QFont(family)
    font.setPixelSize(110)
    probe = QImage(10, 10, QImage.Format_ARGB32_Premultiplied)
    p = QPainter(probe)
    p.setFont(font)
    rect = p.fontMetrics().boundingRect(name)
    p.end()
    w, h = rect.width() + 80, rect.height() + 80
    img = QImage(max(w, 40), max(h, 40), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, img.width(), img.height()), Qt.AlignCenter, name)
    p.end()
    return qimage_png(trim_transparent(img, 10))


def remove_white_background(data: bytes, threshold: int = 225) -> bytes:
    from PIL import Image, ImageOps

    from ..converters.image import ensure_plugins

    ensure_plugins()
    im = Image.open(io.BytesIO(data))
    im = (ImageOps.exif_transpose(im) or im).convert("RGBA")
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            light = min(r, g, b)
            if light >= threshold:
                px[x, y] = (r, g, b, 0)
            elif light >= threshold - 40:
                px[x, y] = (r, g, b, int(a * (threshold - light) / 40))
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


class SignatureDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add signature")
        self.setMinimumWidth(620)
        self.result_data: bytes | None = None
        self.store = data_dir() / "signatures"
        self.store.mkdir(parents=True, exist_ok=True)
        self._upload_data: bytes | None = None

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Ink colour:"))
        self.color_group = QButtonGroup(self)
        for i, (label, value) in enumerate(SIGNATURE_COLORS.items()):
            rb = QRadioButton(label)
            rb.setProperty("ink", value)
            rb.setChecked(i == 0)
            self.color_group.addButton(rb)
            color_row.addWidget(rb)
            rb.toggled.connect(self._color_changed)
        color_row.addStretch(1)

        self.tabs = QTabWidget()
        draw = QWidget()
        dl = QVBoxLayout(draw)
        self.pad = SignaturePad()
        clear = QPushButton("Clear")
        clear.clicked.connect(self.pad.clear)
        dl.addWidget(self.pad, 1)
        dl.addWidget(clear, 0, Qt.AlignRight)
        self.tabs.addTab(draw, "Draw")

        typed = QWidget()
        tl_ = QVBoxLayout(typed)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Type your name")
        self.name.textChanged.connect(self._refresh_fonts)
        self.font_list = QListWidget()
        self.font_list.setIconSize(QSize(420, 56))
        families = set(QFontDatabase.families())
        self.script_fonts = [f for f in SCRIPT_FONTS if f in families] or [QFont().defaultFamily()]
        tl_.addWidget(self.name)
        tl_.addWidget(self.font_list, 1)
        self.tabs.addTab(typed, "Type")

        upload = QWidget()
        ul = QVBoxLayout(upload)
        pick = QPushButton("Choose a picture of your signature…")
        pick.clicked.connect(self._choose_file)
        self.remove_bg = QCheckBox("Remove white background")
        self.remove_bg.setChecked(True)
        self.remove_bg.toggled.connect(self._show_upload)
        self.preview = QLabel("No picture chosen")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(160)
        self.preview.setStyleSheet("background: #FFFFFF; border: 1px solid #CBD5E1;")
        ul.addWidget(pick)
        ul.addWidget(self.remove_bg)
        ul.addWidget(self.preview, 1)
        self.tabs.addTab(upload, "Upload")

        saved = QWidget()
        sl = QVBoxLayout(saved)
        self.saved_list = QListWidget()
        self.saved_list.setIconSize(QSize(260, 70))
        self.saved_list.itemDoubleClicked.connect(lambda _i: self.accept())
        del_btn = QPushButton("Delete selected")
        del_btn.clicked.connect(self._delete_saved)
        sl.addWidget(self.saved_list, 1)
        sl.addWidget(del_btn, 0, Qt.AlignRight)
        self.tabs.addTab(saved, "Saved")

        self.keep = QCheckBox("Save this signature for next time")
        self.keep.setChecked(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Place signature")
        buttons.button(QDialogButtonBox.Ok).setObjectName("Primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(color_row)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.keep)
        lay.addWidget(buttons)
        self._load_saved()
        if self.saved_list.count():
            self.tabs.setCurrentIndex(3)
        self._refresh_fonts()

    def ink(self) -> str:
        b = self.color_group.checkedButton()
        return b.property("ink") if b else "#111111"

    def _color_changed(self) -> None:
        self.pad.color = QColor(self.ink())
        self.pad.update()
        self._refresh_fonts()

    def _refresh_fonts(self) -> None:
        name = self.name.text().strip() or "Your Name"
        current = self.font_list.currentRow()
        self.font_list.clear()
        for fam in self.script_fonts:
            data = render_typed_signature(name, fam, self.ink())
            img = QImage.fromData(data)
            pm = QPixmap.fromImage(img.scaled(420, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            item = QListWidgetItem(QIcon(pm), "")
            item.setToolTip(fam)
            item.setData(Qt.UserRole, fam)
            self.font_list.addItem(item)
        self.font_list.setCurrentRow(max(0, current))

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Signature picture", str(Path.home()),
                                              "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.heic *.tif *.tiff)")
        if path:
            self._upload_data = Path(path).read_bytes()
            self._show_upload()

    def _upload_result(self) -> bytes | None:
        if not self._upload_data:
            return None
        if self.remove_bg.isChecked():
            try:
                return remove_white_background(self._upload_data)
            except Exception:
                return self._upload_data
        from .editor import normalise_image

        return normalise_image(self._upload_data)

    def _show_upload(self) -> None:
        data = self._upload_result()
        if data:
            img = QImage.fromData(data)
            self.preview.setPixmap(QPixmap.fromImage(img.scaled(520, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation)))

    def _load_saved(self) -> None:
        self.saved_list.clear()
        for f in sorted(self.store.glob("*.png"), reverse=True):
            img = QImage(str(f))
            if img.isNull():
                continue
            item = QListWidgetItem(QIcon(QPixmap.fromImage(img.scaled(260, 70, Qt.KeepAspectRatio, Qt.SmoothTransformation))), "")
            item.setData(Qt.UserRole, str(f))
            self.saved_list.addItem(item)
        if self.saved_list.count():
            self.saved_list.setCurrentRow(0)

    def _delete_saved(self) -> None:
        item = self.saved_list.currentItem()
        if item is not None:
            try:
                Path(item.data(Qt.UserRole)).unlink()
            except OSError:
                pass
            self._load_saved()

    def accept(self) -> None:
        tab = self.tabs.currentIndex()
        data = None
        if tab == 0:
            if self.pad.is_empty():
                QMessageBox.information(self, "Signature", "Please draw your signature first.")
                return
            data = self.pad.to_png(self.ink())
        elif tab == 1:
            item = self.font_list.currentItem()
            if not self.name.text().strip() or item is None:
                QMessageBox.information(self, "Signature", "Please type your name and choose a style.")
                return
            data = render_typed_signature(self.name.text().strip(), item.data(Qt.UserRole), self.ink())
        elif tab == 2:
            data = self._upload_result()
            if not data:
                QMessageBox.information(self, "Signature", "Please choose a picture first.")
                return
        else:
            item = self.saved_list.currentItem()
            if item is None:
                QMessageBox.information(self, "Signature", "There are no saved signatures yet.")
                return
            data = Path(item.data(Qt.UserRole)).read_bytes()
        if tab != 3 and self.keep.isChecked():
            saved = sorted(self.store.glob("*.png"))
            for old in saved[:-7]:
                try:
                    old.unlink()
                except OSError:
                    pass
            (self.store / f"signature_{int(time.time() * 1000)}.png").write_bytes(data)
        self.result_data = data
        super().accept()


class PageNumbersDialog(QDialog):
    FORMATS = ["{n}", "Page {n}", "Page {n} of {total}", "{n} / {total}", "- {n} -"]
    POSITIONS = ["Bottom centre", "Bottom right", "Bottom left", "Top centre", "Top right", "Top left"]

    def __init__(self, page_count: int, families: list[str], default_font: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add page numbers")
        form = QFormLayout()
        self.position = QComboBox()
        self.position.addItems(self.POSITIONS)
        self.fmt = QComboBox()
        self.fmt.addItems([f.replace("{n}", "1").replace("{total}", str(page_count)) for f in self.FORMATS])
        self.start = QSpinBox()
        self.start.setRange(0, 100000)
        self.start.setValue(1)
        self.font = QComboBox()
        self.font.addItems(families)
        self.font.setCurrentText(default_font)
        self.size = QDoubleSpinBox()
        self.size.setRange(5, 72)
        self.size.setValue(10)
        self.size.setSuffix(" pt")
        self.color = ColorButton("Colour")
        self.color.set_color("#333333")
        self.margin = QSpinBox()
        self.margin.setRange(2, 80)
        self.margin.setValue(12)
        self.margin.setSuffix(" mm")
        self.skip_first = QCheckBox("Don't number the first page (cover)")
        form.addRow("Position", self.position)
        form.addRow("Format", self.fmt)
        form.addRow("Start at", self.start)
        form.addRow("Font", self.font)
        form.addRow("Size", self.size)
        form.addRow("Colour", self.color)
        form.addRow("Distance from edge", self.margin)
        form.addRow("", self.skip_first)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(QLabel("The numbers are added as text boxes you can still move, change or delete."))
        lay.addWidget(buttons)

    def settings(self) -> dict:
        return {"position": self.position.currentIndex(), "format": self.FORMATS[self.fmt.currentIndex()],
                "start": self.start.value(), "font": self.font.currentText(), "size": self.size.value(),
                "color": self.color.color() or "#333333", "margin_mm": self.margin.value(), "skip_first": self.skip_first.isChecked()}


class WatermarkDialog(QDialog):
    def __init__(self, families: list[str], default_font: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add watermark")
        form = QFormLayout()
        self.text = QLineEdit("CONFIDENTIAL")
        self.font = QComboBox()
        self.font.addItems(families)
        self.font.setCurrentText(default_font)
        self.size = QDoubleSpinBox()
        self.size.setRange(8, 400)
        self.size.setValue(64)
        self.size.setSuffix(" pt")
        self.color = ColorButton("Colour")
        self.color.set_color("#9CA3AF")
        self.opacity = QSpinBox()
        self.opacity.setRange(5, 100)
        self.opacity.setValue(35)
        self.opacity.setSuffix(" %")
        self.angle = QComboBox()
        self.angle.addItems(["Diagonal (45°)", "Horizontal", "Vertical (90°)"])
        self.bold = QCheckBox("Bold")
        self.bold.setChecked(True)
        form.addRow("Text", self.text)
        form.addRow("Font", self.font)
        form.addRow("Size", self.size)
        form.addRow("Colour", self.color)
        form.addRow("Opacity", self.opacity)
        form.addRow("Angle", self.angle)
        form.addRow("", self.bold)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(QLabel("The watermark is added to every page as a text box you can still move or delete."))
        lay.addWidget(buttons)

    def settings(self) -> dict:
        return {"text": self.text.text().strip(), "font": self.font.currentText(), "size": self.size.value(),
                "color": self.color.color() or "#9CA3AF", "opacity": self.opacity.value() / 100.0,
                "angle": [45, 0, 90][self.angle.currentIndex()], "bold": self.bold.isChecked()}


class PasswordDialog(QDialog):
    def __init__(self, protected: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Password protection")
        self.remove = False
        form = QFormLayout()
        self.pw1 = QLineEdit()
        self.pw1.setEchoMode(QLineEdit.Password)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.Password)
        form.addRow("Password to open the PDF", self.pw1)
        form.addRow("Repeat password", self.pw2)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        if protected:
            rm = buttons.addButton("Remove password", QDialogButtonBox.DestructiveRole)
            rm.clicked.connect(self._remove)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("The password is applied when you save (AES-256 encryption)."))
        lay.addLayout(form)
        lay.addWidget(buttons)

    def _remove(self) -> None:
        self.remove = True
        self.accept()

    def _ok(self) -> None:
        if not self.pw1.text():
            QMessageBox.information(self, "Password", "Please enter a password.")
            return
        if self.pw1.text() != self.pw2.text():
            QMessageBox.warning(self, "Password", "The two passwords are different.")
            return
        self.accept()

    def password(self) -> str:
        return self.pw1.text()


class PropertiesDialog(QDialog):
    FIELDS = (("title", "Title"), ("author", "Author"), ("subject", "Subject"), ("keywords", "Keywords"))

    def __init__(self, meta: dict, info: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Document properties")
        form = QFormLayout()
        self.edits = {}
        for key, label in self.FIELDS:
            e = QLineEdit(meta.get(key, "") or "")
            self.edits[key] = e
            form.addRow(label, e)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        note = QLabel(info)
        note.setObjectName("FileMeta")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addWidget(buttons)

    def values(self) -> dict:
        return {k: e.text().strip() for k, e in self.edits.items()}


class ExportDialog(QDialog):
    """Pick the file type to export the edited document to, and which pages."""

    DPI_CHOICES = ((72, "72 dpi (small)"), (96, "96 dpi (screen)"), (150, "150 dpi (standard)"), (200, "200 dpi"),
                   (300, "300 dpi (print)"), (600, "600 dpi (very large)"))
    DELIMITERS = ((",", "Comma ( , )"), (";", "Semicolon ( ; )"), ("\t", "Tab"))
    TABLES = ((True, "All tables (one file per table)"), (False, "First table only"))

    def __init__(self, formats, selected_key: str | None, page_count: int, current_page: int, dpi: int = 150, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export as another file type")
        self.setMinimumWidth(500)
        self.page_count = max(1, page_count)
        self.current_page = max(1, min(current_page, self.page_count))
        self.formats = list(formats)

        self.type_box = QComboBox()
        group = None
        for f in self.formats:
            if f.group != group:
                group = f.group
                self.type_box.addItem(group)
                heading = self.type_box.model().item(self.type_box.count() - 1)
                heading.setFlags(Qt.NoItemFlags)  # a heading, not something to choose
                font = heading.font()
                font.setBold(True)
                heading.setFont(font)
            self.type_box.addItem("    " + f.title, f.key)
        first_choice = next((i for i in range(self.type_box.count()) if self.type_box.itemData(i)), 0)
        self.type_box.setCurrentIndex(next((i for i in range(self.type_box.count())
                                            if selected_key and self.type_box.itemData(i) == selected_key), first_choice))
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setObjectName("FileMeta")

        self.all_pages = QRadioButton(f"All pages ({self.page_count})")
        self.this_page = QRadioButton(f"Current page ({self.current_page})")
        self.some_pages = QRadioButton("Pages:")
        self.all_pages.setChecked(True)
        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("for example 1-3, 5")
        self.range_edit.setEnabled(False)
        self.range_error = QLabel("")
        self.range_error.setStyleSheet("color: #B91C1C;")
        pages_row = QHBoxLayout()
        pages_row.addWidget(self.some_pages)
        pages_row.addWidget(self.range_edit, 1)
        pages_box = QVBoxLayout()
        pages_box.setSpacing(4)
        for w in (self.all_pages, self.this_page):
            pages_box.addWidget(w)
        pages_box.addLayout(pages_row)
        pages_box.addWidget(self.range_error)

        self.dpi = QComboBox()
        for value, label in self.DPI_CHOICES:
            self.dpi.addItem(label, value)
        self.dpi.setCurrentIndex(max(0, next((i for i, (v, _l) in enumerate(self.DPI_CHOICES) if v == dpi), 2)))
        self.delimiter = QComboBox()
        for value, label in self.DELIMITERS:
            self.delimiter.addItem(label, value)
        self.tables = QComboBox()
        for value, label in self.TABLES:
            self.tables.addItem(label, value)

        self.form = QFormLayout()
        self.form.addRow("Save as type", self.type_box)
        self.form.addRow("", self.hint)
        self.form.addRow("Pages", pages_box)
        self.form.addRow("Resolution", self.dpi)
        self.form.addRow("Column separator", self.delimiter)
        self.form.addRow("Tables", self.tables)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok_button = self.buttons.button(QDialogButtonBox.Ok)
        self.ok_button.setText("Export…")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(self.form)
        lay.addWidget(QLabel("Your changes are included. The document itself is not changed."))
        lay.addWidget(self.buttons)

        self.type_box.currentIndexChanged.connect(self._type_changed)
        self.some_pages.toggled.connect(self._pages_mode_changed)
        self.range_edit.textChanged.connect(self._validate)
        self._type_changed()

    def current_format(self):
        key = self.type_box.currentData()
        return next((f for f in self.formats if f.key == key), None)

    def _type_changed(self) -> None:
        fmt = self.current_format()
        self.hint.setText(fmt.hint if fmt else "")
        for widget, visible in ((self.dpi, bool(fmt and fmt.uses_dpi)), (self.delimiter, bool(fmt and fmt.key == "csv")),
                                (self.tables, bool(fmt and fmt.key == "csv"))):
            widget.setVisible(visible)
            self.form.labelForField(widget).setVisible(visible)
        self.adjustSize()

    def _pages_mode_changed(self, on: bool) -> None:
        self.range_edit.setEnabled(on)
        if on:
            self.range_edit.setFocus()
        self._validate()

    def _page_text(self) -> str | None:
        """The page range to use ("" = all), or None while the typed range is not valid."""
        from .filetypes import clean_page_range

        if self.this_page.isChecked():
            return str(self.current_page)
        if self.some_pages.isChecked():
            text = clean_page_range(self.range_edit.text(), self.page_count)
            return None if text in (None, "") else text
        return ""

    def _validate(self) -> None:
        ok = self._page_text() is not None
        self.ok_button.setEnabled(ok)
        typed = bool(self.range_edit.text().strip())
        self.range_error.setText("" if ok or not typed else f"Enter pages like 1-3, 5 (this document has {self.page_count}).")

    def accept(self) -> None:
        if self.current_format() is not None and self._page_text() is not None:
            super().accept()

    def choice(self) -> dict:
        return {"format": self.current_format(), "pages": self._page_text() or "", "dpi": self.dpi.currentData(),
                "delimiter": self.delimiter.currentData(), "all_tables": self.tables.currentData()}
