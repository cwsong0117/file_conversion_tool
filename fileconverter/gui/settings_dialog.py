"""Settings dialog: interface preferences and every conversion option."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.options import Options
from .ui_settings import UiSettings


def _combo(items: list[tuple[str, object]], current) -> QComboBox:
    box = QComboBox()
    for label, value in items:
        box.addItem(label, value)
    idx = next((i for i, (_l, v) in enumerate(items) if v == current), 0)
    box.setCurrentIndex(idx)
    return box


def _form() -> tuple[QWidget, QFormLayout]:
    page = QWidget()
    form = QFormLayout(page)
    form.setContentsMargins(18, 16, 18, 16)
    form.setHorizontalSpacing(18)
    form.setVerticalSpacing(11)
    form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
    return page, form


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FileMeta")
    label.setWordWrap(True)
    return label


class SettingsDialog(QDialog):
    def __init__(self, options: Options, ui: UiSettings, office_status: dict[str, bool], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(560)
        self._opts = options.copy()
        self._ui = ui
        o = self._opts

        tabs = QTabWidget()
        tabs.setDocumentMode(False)

        # ---- general ----------------------------------------------------------
        page, f = _form()
        self.theme = _combo([("Follow Windows", "system"), ("Light", "light"), ("Dark", "dark")], ui.theme)
        f.addRow("Theme", self.theme)
        self.concurrency = QSpinBox()
        self.concurrency.setRange(1, 8)
        self.concurrency.setValue(ui.concurrency)
        f.addRow("Files converted at once", self.concurrency)
        self.overwrite = _combo([("Keep both (add a number to the new file)", False), ("Replace the existing file", True)], o.overwrite)
        f.addRow("If the output file exists", self.overwrite)
        self.open_folder = QCheckBox("Open the output folder when all conversions finish")
        self.open_folder.setChecked(ui.open_folder_when_done)
        f.addRow("", self.open_folder)
        engines = [("Automatic (best available)", "auto"), ("Prefer Microsoft Office", "office"),
                   ("Prefer LibreOffice", "libreoffice"), ("Built-in only (no Office programs)", "builtin")]
        self.engine = _combo(engines, o.office_engine)
        f.addRow("Office documents engine", self.engine)
        status = "  •  ".join(
            f"{name}: {'found' if ok else 'not found'}" for name, ok in office_status.items()
        )
        f.addRow("", _note(status + "\nMicrosoft Office or LibreOffice give the most faithful Word/Excel/PowerPoint conversions."))
        self.timeout = QSpinBox()
        self.timeout.setRange(30, 7200)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(o.office_timeout)
        f.addRow("Office time limit per file", self.timeout)
        tabs.addTab(page, "General")

        # ---- images -----------------------------------------------------------
        page, f = _form()
        quality_row = QHBoxLayout()
        self.quality = QSlider(Qt.Horizontal)
        self.quality.setRange(1, 100)
        self.quality.setValue(o.image_quality)
        self.quality_label = QLabel(str(o.image_quality))
        self.quality_label.setMinimumWidth(28)
        self.quality.valueChanged.connect(lambda v: self.quality_label.setText(str(v)))
        quality_row.addWidget(self.quality, 1)
        quality_row.addWidget(self.quality_label)
        f.addRow("Quality (JPG, WebP, AVIF, HEIC)", quality_row)
        self.resize_mode = _combo([("Keep original size", "none"), ("Scale by percentage", "percent"),
                                   ("Fit within width × height", "fit"), ("Exact width × height", "exact")], o.image_resize_mode)
        f.addRow("Resize", self.resize_mode)
        self.percent = QSpinBox()
        self.percent.setRange(1, 1000)
        self.percent.setSuffix(" %")
        self.percent.setValue(o.image_resize_percent)
        f.addRow("Percentage", self.percent)
        size_row = QHBoxLayout()
        self.width = QSpinBox()
        self.width.setRange(1, 30000)
        self.width.setValue(o.image_width)
        self.width.setSuffix(" px")
        self.height = QSpinBox()
        self.height.setRange(1, 30000)
        self.height.setValue(o.image_height)
        self.height.setSuffix(" px")
        size_row.addWidget(self.width)
        size_row.addWidget(QLabel("×"))
        size_row.addWidget(self.height)
        size_row.addStretch(1)
        f.addRow("Width × height", size_row)
        self.resize_mode.currentIndexChanged.connect(self._update_resize_fields)
        bg_row = QHBoxLayout()
        self.bg_btn = QPushButton()
        self.bg_btn.setFixedWidth(110)
        self.bg_btn.clicked.connect(self._pick_color)
        self._bg = o.image_background
        self._update_bg_button()
        bg_row.addWidget(self.bg_btn)
        bg_row.addWidget(_note("used when transparent images are saved as JPG/BMP"))
        bg_row.addStretch(1)
        f.addRow("Background colour", bg_row)
        self.metadata = QCheckBox("Keep photo information (EXIF, colour profile)")
        self.metadata.setChecked(o.image_keep_metadata)
        f.addRow("", self.metadata)
        self.svg_scale = QDoubleSpinBox()
        self.svg_scale.setRange(0.1, 10)
        self.svg_scale.setSingleStep(0.5)
        self.svg_scale.setSuffix(" ×")
        self.svg_scale.setValue(o.svg_scale)
        f.addRow("SVG rendering scale", self.svg_scale)
        tabs.addTab(page, "Images")
        self._update_resize_fields()

        # ---- PDF ---------------------------------------------------------------
        page, f = _form()
        f.addRow(_note("Images → PDF"))
        self.page_size = _combo([("Fit to each image", "fit"), ("A4", "a4"), ("US Letter", "letter"), ("US Legal", "legal"),
                                 ("A3", "a3"), ("A5", "a5")], o.pdf_page_size)
        f.addRow("Page size", self.page_size)
        self.orientation = _combo([("Automatic (match image)", "auto"), ("Portrait", "portrait"), ("Landscape", "landscape")], o.pdf_orientation)
        f.addRow("Orientation", self.orientation)
        self.margin = QSpinBox()
        self.margin.setRange(0, 100)
        self.margin.setSuffix(" mm")
        self.margin.setValue(o.pdf_margin_mm)
        f.addRow("Margin", self.margin)
        f.addRow(_note("PDF → images, Word, Excel, PowerPoint, text"))
        self.dpi = _combo([("72 DPI (small)", 72), ("96 DPI", 96), ("150 DPI (recommended)", 150), ("200 DPI", 200),
                           ("300 DPI (print)", 300), ("600 DPI (very large)", 600)], o.pdf_render_dpi)
        if self.dpi.findData(o.pdf_render_dpi) < 0:
            self.dpi.addItem(f"{o.pdf_render_dpi} DPI", o.pdf_render_dpi)
            self.dpi.setCurrentIndex(self.dpi.count() - 1)
        f.addRow("Image resolution", self.dpi)
        self.page_range = QLineEdit(o.pdf_page_range)
        self.page_range.setPlaceholderText("All pages   (e.g. 1-3, 5, 8-)")
        f.addRow("Pages to convert", self.page_range)
        tabs.addTab(page, "PDF")

        # ---- documents -------------------------------------------------------------
        page, f = _form()
        f.addRow(_note("Used by the built-in renderer (Text, Markdown, HTML, eBooks → PDF)."))
        self.doc_page = _combo([("A4", "a4"), ("US Letter", "letter"), ("US Legal", "legal"), ("A3", "a3"), ("A5", "a5")], o.doc_page_size)
        f.addRow("Page size", self.doc_page)
        self.font_size = QSpinBox()
        self.font_size.setRange(6, 40)
        self.font_size.setSuffix(" pt")
        self.font_size.setValue(o.doc_font_size)
        f.addRow("Base font size", self.font_size)
        f.addRow(_note("Spreadsheets and data"))
        self.delimiter = _combo([("Comma  ,", ","), ("Semicolon  ;", ";"), ("Tab", "\t"), ("Pipe  |", "|")], o.csv_delimiter)
        f.addRow("CSV separator", self.delimiter)
        self.bom = QCheckBox("Write UTF-8 BOM (lets Excel show accents correctly)")
        self.bom.setChecked(o.csv_bom)
        f.addRow("", self.bom)
        self.sheets = _combo([("All sheets (one CSV file per sheet)", "all"), ("First sheet only", "first")], o.sheets_mode)
        f.addRow("Workbooks with several sheets", self.sheets)
        tabs.addTab(page, "Documents && Data")

        # ---- audio -------------------------------------------------------------
        page, f = _form()
        self.bitrate = _combo([(f"{b} kbps" + (" (recommended)" if b == 192 else ""), b) for b in (64, 96, 128, 160, 192, 256, 320)], o.audio_bitrate)
        f.addRow("Bitrate (MP3, AAC, OGG…)", self.bitrate)
        self.sample_rate = _combo([("Keep original", 0), ("22,050 Hz", 22050), ("44,100 Hz (CD)", 44100), ("48,000 Hz", 48000)], o.audio_sample_rate)
        f.addRow("Sample rate", self.sample_rate)
        self.channels = _combo([("Keep original", 0), ("Mono", 1), ("Stereo", 2)], o.audio_channels)
        f.addRow("Channels", self.channels)
        tabs.addTab(page, "Audio")

        # ---- video -------------------------------------------------------------
        page, f = _form()
        self.resolution = _combo([("Keep original", 0), ("2160p (4K)", 2160), ("1440p", 1440), ("1080p (Full HD)", 1080),
                                  ("720p (HD)", 720), ("480p", 480), ("360p", 360)], o.video_resolution)
        f.addRow("Resolution (max height)", self.resolution)
        self.vquality = _combo([("High (larger file)", "high"), ("Medium (recommended)", "medium"), ("Low (smallest file)", "low")], o.video_quality)
        f.addRow("Quality", self.vquality)
        self.fps = _combo([("Keep original", 0), ("24 fps", 24), ("25 fps", 25), ("30 fps", 30), ("60 fps", 60)], o.video_fps)
        f.addRow("Frame rate", self.fps)
        self.remove_audio = QCheckBox("Remove the sound track")
        self.remove_audio.setChecked(o.video_remove_audio)
        f.addRow("", self.remove_audio)
        self.smart_copy = QCheckBox("Smart copy: change the container without re-encoding when possible (fast, no quality loss)")
        self.smart_copy.setChecked(o.video_smart_copy)
        f.addRow("", self.smart_copy)
        f.addRow(_note("Video → animated GIF"))
        self.gif_fps = QSpinBox()
        self.gif_fps.setRange(1, 50)
        self.gif_fps.setSuffix(" fps")
        self.gif_fps.setValue(o.gif_fps)
        f.addRow("GIF frame rate", self.gif_fps)
        self.gif_width = QSpinBox()
        self.gif_width.setRange(16, 4096)
        self.gif_width.setSuffix(" px")
        self.gif_width.setValue(o.gif_width)
        f.addRow("GIF max width", self.gif_width)
        tabs.addTab(page, "Video")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore_defaults)
        buttons.button(QDialogButtonBox.Ok).setObjectName("Primary")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.addWidget(tabs)
        layout.addWidget(buttons)
        self._restore = False

    # ---- helpers -----------------------------------------------------------------
    def _update_resize_fields(self) -> None:
        mode = self.resize_mode.currentData()
        self.percent.setEnabled(mode == "percent")
        self.width.setEnabled(mode in ("fit", "exact"))
        self.height.setEnabled(mode in ("fit", "exact"))

    def _update_bg_button(self) -> None:
        color = QColor(self._bg)
        text = "#000000" if color.lightness() > 140 else "#FFFFFF"
        self.bg_btn.setText(self._bg.upper())
        self.bg_btn.setStyleSheet(f"background: {self._bg}; color: {text}; border: 1px solid #94A3B8; border-radius: 7px;")

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(self._bg), self, "Background colour")
        if color.isValid():
            self._bg = color.name()
            self._update_bg_button()

    def _restore_defaults(self) -> None:
        self._restore = True
        self.accept()

    # ---- results -----------------------------------------------------------------
    def result_options(self) -> Options:
        if self._restore:
            return Options()
        o = self._opts
        o.overwrite = bool(self.overwrite.currentData())
        o.office_engine = self.engine.currentData()
        o.office_timeout = self.timeout.value()
        o.image_quality = self.quality.value()
        o.image_resize_mode = self.resize_mode.currentData()
        o.image_resize_percent = self.percent.value()
        o.image_width = self.width.value()
        o.image_height = self.height.value()
        o.image_background = self._bg
        o.image_keep_metadata = self.metadata.isChecked()
        o.svg_scale = self.svg_scale.value()
        o.pdf_page_size = self.page_size.currentData()
        o.pdf_orientation = self.orientation.currentData()
        o.pdf_margin_mm = self.margin.value()
        o.pdf_render_dpi = int(self.dpi.currentData())
        o.pdf_page_range = self.page_range.text().strip()
        o.doc_page_size = self.doc_page.currentData()
        o.doc_font_size = self.font_size.value()
        o.csv_delimiter = self.delimiter.currentData()
        o.csv_bom = self.bom.isChecked()
        o.sheets_mode = self.sheets.currentData()
        o.audio_bitrate = int(self.bitrate.currentData())
        o.audio_sample_rate = int(self.sample_rate.currentData())
        o.audio_channels = int(self.channels.currentData())
        o.video_resolution = int(self.resolution.currentData())
        o.video_quality = self.vquality.currentData()
        o.video_fps = int(self.fps.currentData())
        o.video_remove_audio = self.remove_audio.isChecked()
        o.video_smart_copy = self.smart_copy.isChecked()
        o.gif_fps = self.gif_fps.value()
        o.gif_width = self.gif_width.value()
        o.validate()
        return o

    def apply_ui(self, ui: UiSettings) -> None:
        if self._restore:
            defaults = UiSettings()
            ui.theme, ui.concurrency, ui.open_folder_when_done = defaults.theme, defaults.concurrency, defaults.open_folder_when_done
            return
        ui.theme = self.theme.currentData()
        ui.concurrency = self.concurrency.value()
        ui.open_folder_when_done = self.open_folder.isChecked()
