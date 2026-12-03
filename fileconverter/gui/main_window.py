"""Main application window."""

from __future__ import annotations

import logging
import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__
from ..core import engine
from ..core.formats import CATEGORIES, FORMATS, detect_format
from ..core.options import Options
from ..core.paths import log_dir, settings_file
from ..core.registry import REGISTRY
from .formats_dialog import FormatsDialog
from .icons import app_icon, glyph_icon
from .settings_dialog import SettingsDialog
from .theme import apply_theme, colors, repolish
from .ui_settings import UiSettings
from .widgets import DropZone, FileRow, FormatButton
from .worker import ConversionJob, JobSignals

log = logging.getLogger("fileconverter")

MAX_FILES_PER_ADD = 5000
SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}

DEFAULT_TARGETS = {
    "jpg": "pdf", "png": "jpg", "webp": "png", "gif": "mp4", "bmp": "png", "tiff": "pdf", "ico": "png",
    "heic": "jpg", "avif": "jpg", "svg": "png", "tga": "png", "ppm": "png", "jp2": "jpg", "psd": "png",
    "pcx": "png", "emf": "png", "wmf": "png",
    "pdf": "docx", "docx": "pdf", "doc": "docx", "odt": "docx", "rtf": "docx", "txt": "pdf", "md": "html",
    "html": "pdf", "xps": "pdf",
    "xlsx": "pdf", "xlsm": "xlsx", "xlsb": "xlsx", "xls": "xlsx", "ods": "xlsx", "csv": "xlsx", "tsv": "xlsx",
    "pptx": "pdf", "ppt": "pptx", "ppsx": "pptx", "odp": "pptx",
    "epub": "pdf", "mobi": "epub", "fb2": "epub", "cbz": "pdf",
    "json": "csv", "xml": "json", "yaml": "json",
    "mp3": "wav", "mp4": "mp3", "zip": "7z", "ttf": "woff2", "otf": "woff2", "woff": "ttf", "woff2": "ttf",
}


@dataclass
class FileItem:
    id: int
    path: Path
    src_fmt: str | None
    size: int
    outputs: list[str]
    row: FileRow
    result: object = None
    error: str = ""
    details: str = ""
    warnings: list[str] = field(default_factory=list)


class _ElidedLabel(QLabel):
    """A one-line label that ends in "…" when it is too narrow, instead of being cut off mid-word."""

    def __init__(self, text: str):
        super().__init__(text)
        self._full = text
        self.setToolTip(text)

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self._full) + 2, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        shown = self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.width())
        if shown != self.text():
            self.setText(shown)


class MainWindow(QMainWindow):
    def __init__(self, options: Options, ui: UiSettings):
        super().__init__()
        self.options = options
        self.ui = ui
        self.items: dict[int, FileItem] = {}
        self.order: list[int] = []
        self._next_item = 1
        self._next_job = 1
        self.jobs: dict[int, ConversionJob] = {}
        self.job_items: dict[int, list[int]] = {}
        self.job_progress: dict[int, float] = {}
        self.batch_total = 0
        self.batch_started = 0.0
        self.batch_outputs: list[Path] = []
        self.batch_failed = 0
        self.batch_cancelled = 0
        self.batch_item_ids: list[int] = []
        self.global_target: str | None = None
        self._last_dir = ""
        self._header_compact = False
        self._labelled_width: int | None = None

        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(ui.concurrency)
        self.signals = JobSignals()
        self.signals.started.connect(self._job_started)
        self.signals.progress.connect(self._job_progress)
        self.signals.finished.connect(self._job_finished)
        self.signals.failed.connect(self._job_failed)
        self.signals.cancelled.connect(self._job_cancelled)

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.setMinimumSize(760, 540)
        self._build()
        self._restore_geometry()
        self._update_visibility()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        central = QWidget()
        central.setObjectName("Central")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # header
        header = QFrame()
        header.setObjectName("Header")
        h = QHBoxLayout(header)
        self.header_layout = h
        h.setContentsMargins(20, 12, 14, 12)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(QSize(36, 36)))
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel(APP_NAME)
        title.setObjectName("AppTitle")
        self.title_label = title
        subtitle = _ElidedLabel("Convert images, documents, spreadsheets, audio, video and more — privately, on your PC")
        subtitle.setObjectName("AppSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        h.addWidget(logo)
        h.addSpacing(8)
        h.addLayout(titles)
        h.addStretch(1)
        self.idcard_btn = self._header_button("ID card", "idcard", "Put the front and back of an ID card on one page")
        self.idcard_btn.clicked.connect(self.show_idcard)
        self.pdfedit_btn = self._header_button("PDF Editor", "pdfedit", "Edit text, add pictures and signatures, annotate and organise the pages of a PDF")
        self.pdfedit_btn.clicked.connect(self.show_pdf_editor)
        self.mergepdf_btn = self._header_button("Combine PDFs", "combine", "Join several PDF files into one, in the order you choose")
        self.mergepdf_btn.clicked.connect(lambda: self.show_combine_pdfs())
        self.formats_btn = self._header_button("Formats", "list", "See every supported conversion")
        self.formats_btn.clicked.connect(self.show_formats)
        self.settings_btn = self._header_button("Settings", "settings", "Quality, page size, video and other options")
        self.settings_btn.clicked.connect(self.show_settings)
        self.more_btn = QToolButton()
        self.more_btn.setObjectName("Ghost")
        self.more_btn.setToolTip("More")
        self.more_btn.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.more_btn)
        menu.addAction("Open log folder", self.open_logs)
        menu.addAction("Open settings folder", lambda: self._open_path(settings_file().parent))
        menu.addSeparator()
        menu.addAction(f"About {APP_NAME}", self.show_about)
        self.more_btn.setMenu(menu)
        for w in (self.pdfedit_btn, self.mergepdf_btn, self.idcard_btn, self.formats_btn, self.settings_btn, self.more_btn):
            h.addWidget(w)
        root.addWidget(header)

        # body
        body = QWidget()
        b = QVBoxLayout(body)
        self.body_layout = b
        b.setContentsMargins(20, 16, 20, 12)
        b.setSpacing(12)
        self.drop_zone = DropZone()
        self.drop_zone.browse_files.connect(self.browse_files)
        self.drop_zone.browse_folder.connect(self.browse_folder)
        b.addWidget(self.drop_zone, 1)

        self.list_header = QWidget()
        lh = QHBoxLayout(self.list_header)
        lh.setContentsMargins(2, 0, 0, 0)
        self.count_label = QLabel("Files")
        self.count_label.setObjectName("SectionTitle")
        lh.addWidget(self.count_label)
        lh.addStretch(1)
        lh.addWidget(QLabel("Convert all to"))
        self.all_btn = FormatButton([], None, placeholder="Choose…")
        self.all_btn.setToolTip("Set the same target format for every file that supports it")
        self.all_btn.format_changed.connect(self.apply_target_to_all)
        lh.addWidget(self.all_btn)
        lh.addSpacing(6)
        self.clear_btn = QPushButton("Clear list")
        self.clear_btn.setObjectName("Ghost")
        self.clear_btn.clicked.connect(self.clear_list)
        lh.addWidget(self.clear_btn)
        b.addWidget(self.list_header)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("FileScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.list_body = QWidget()
        self.list_body.setObjectName("FileListBody")
        self.list_layout = QVBoxLayout(self.list_body)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.list_body)
        b.addWidget(self.scroll, 3)

        # output options
        self.options_bar = QWidget()
        ob = QHBoxLayout(self.options_bar)
        ob.setContentsMargins(2, 0, 0, 0)
        ob.setSpacing(10)
        ob.addWidget(QLabel("Save to:"))
        self.same_radio = QRadioButton("Same folder as each file")
        self.custom_radio = QRadioButton("Custom folder:")
        group = QButtonGroup(self)
        group.addButton(self.same_radio)
        group.addButton(self.custom_radio)
        self.dir_edit = QLineEdit(self.ui.custom_dir)
        self.dir_edit.setPlaceholderText("Choose an output folder…")
        self.dir_edit.setMinimumWidth(220)
        self.dir_edit.textEdited.connect(lambda _t: self.custom_radio.setChecked(True))
        self.dir_btn = QPushButton("Browse…")
        self.dir_btn.clicked.connect(self.browse_output_dir)
        (self.custom_radio if self.ui.output_mode == "custom" else self.same_radio).setChecked(True)
        ob.addWidget(self.same_radio)
        ob.addSpacing(6)
        ob.addWidget(self.custom_radio)
        ob.addWidget(self.dir_edit, 1)
        ob.addWidget(self.dir_btn)
        b.addWidget(self.options_bar)
        self.merge_check = QCheckBox("Combine all images into one PDF (in list order)")
        self.merge_check.setChecked(self.ui.merge_images)
        self.merge_check.setToolTip("When several images are set to PDF, put them all in a single PDF file")
        self.combine_hint = QPushButton("Combine the PDFs in this list into one PDF…")
        self.combine_hint.setObjectName("Ghost")
        self.combine_hint.setToolTip("Open Combine PDFs with these PDF files, in list order")
        self.combine_hint.setCursor(Qt.PointingHandCursor)
        self.combine_hint.clicked.connect(lambda: self.show_combine_pdfs())
        extras = QHBoxLayout()
        extras.setContentsMargins(0, 0, 0, 0)
        extras.addWidget(self.merge_check)
        extras.addStretch(1)
        extras.addWidget(self.combine_hint)
        b.addLayout(extras)
        root.addWidget(body, 1)

        # bottom bar
        bottom = QFrame()
        bottom.setObjectName("BottomBar")
        bb = QHBoxLayout(bottom)
        bb.setContentsMargins(20, 10, 20, 10)
        bb.setSpacing(12)
        status_col = QVBoxLayout()
        status_col.setSpacing(4)
        self.summary = QLabel("Add files to get started.")
        self.summary.setObjectName("Summary")
        self.overall = QProgressBar()
        self.overall.setTextVisible(False)
        self.overall.setRange(0, 1000)
        self.overall.setFixedHeight(6)
        self.overall.hide()
        status_col.addWidget(self.summary)
        status_col.addWidget(self.overall)
        bb.addLayout(status_col, 1)
        self.open_out_btn = QPushButton("Open output folder")
        self.open_out_btn.setObjectName("Ghost")
        self.open_out_btn.clicked.connect(self.open_batch_folder)
        self.open_out_btn.hide()
        bb.addWidget(self.open_out_btn)
        self.convert_btn = QPushButton("Convert")
        self.convert_btn.setObjectName("Primary")
        self.convert_btn.setMinimumWidth(150)
        self.convert_btn.setCursor(Qt.PointingHandCursor)
        self.convert_btn.clicked.connect(self.start_or_cancel)
        bb.addWidget(self.convert_btn)
        root.addWidget(bottom)
        self.setCentralWidget(central)

        QShortcut(QKeySequence.Open, self, self.browse_files)
        QShortcut(QKeySequence("Ctrl+Shift+O"), self, self.browse_folder)
        QShortcut(QKeySequence("Ctrl+Return"), self, self.start_or_cancel)
        QShortcut(QKeySequence("Escape"), self, self._escape)
        paste = QAction(self)
        paste.setShortcut(QKeySequence.Paste)
        paste.triggered.connect(self._paste_files)
        self.addAction(paste)
        self._refresh_icons()

    def _header_button(self, text: str, glyph: str, tip: str) -> QPushButton:
        btn = QPushButton(f" {text}")
        btn.setObjectName("Ghost")
        btn.setToolTip(tip)
        btn.setAccessibleName(text)
        btn.setProperty("label", text)
        btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)  # the subtitle gives way, not the labels
        btn.setProperty("glyph", glyph)
        btn.setCursor(Qt.PointingHandCursor)
        return btn

    def _header_buttons(self) -> tuple[QPushButton, ...]:
        return (self.pdfedit_btn, self.mergepdf_btn, self.idcard_btn, self.formats_btn, self.settings_btn)

    def _fit_header(self) -> None:
        """Show the header buttons as icons only (names in their tooltips) when the window is too narrow for their labels."""
        buttons = self._header_buttons()
        if self._labelled_width is None:
            if self._header_compact:
                return
            self._labelled_width = sum(b.sizeHint().width() for b in buttons) + self.more_btn.sizeHint().width()
        m = self.header_layout.contentsMargins()
        needed = (m.left() + m.right() + 44 + self.title_label.sizeHint().width() + 120
                  + self._labelled_width + self.header_layout.spacing() * (len(buttons) + 4))
        compact = self.width() < needed
        if compact != self._header_compact:
            self._header_compact = compact
            for b in buttons:
                b.setText("" if compact else f" {b.property('label')}")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_header()

    def _refresh_icons(self) -> None:
        c = colors()
        for btn in self._header_buttons():
            btn.setIcon(glyph_icon(btn.property("glyph"), c["text"], 15))
        self.more_btn.setIcon(glyph_icon("more", c["text"], 15))
        self.drop_zone.refresh_icons()
        self.all_btn.refresh()
        for item in self.items.values():
            item.row.refresh_icons()

    # ------------------------------------------------------------------ adding files
    def browse_files(self) -> None:
        start = self.ui.custom_dir if self.ui.custom_dir and Path(self.ui.custom_dir).is_dir() else str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files to convert", self._last_dir or start, "All files (*.*)")
        if files:
            self._last_dir = str(Path(files[0]).parent)
            self.add_paths(files)

    def browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add all files from a folder", self._last_dir or str(Path.home()))
        if folder:
            self._last_dir = folder
            self.add_paths([folder])

    def receive_files(self, files: list[str]) -> None:
        """Files sent by a second instance (Explorer context menu / Send to)."""
        log.info("received %d file(s) from another instance", len(files))
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        if files:
            self.add_paths(files)

    def _paste_files(self) -> None:
        mime = QApplication.clipboard().mimeData()
        if mime and mime.hasUrls():
            self.add_paths([u.toLocalFile() for u in mime.urls() if u.isLocalFile()])

    def _expand(self, paths: list[str]) -> list[Path]:
        out: list[Path] = []
        for raw in paths:
            if not raw:
                continue
            p = Path(raw)
            try:
                if p.is_dir():
                    for f in sorted(p.rglob("*")):
                        if len(out) >= MAX_FILES_PER_ADD:
                            break
                        if f.is_file() and not self._skip(f):
                            out.append(f)
                elif p.is_file() and not self._skip(p):
                    out.append(p)
            except OSError:
                log.warning("could not read %s", p, exc_info=True)
            if len(out) >= MAX_FILES_PER_ADD:
                break
        return out

    @staticmethod
    def _skip(p: Path) -> bool:
        name = p.name.lower()
        return name in SKIP_NAMES or name.startswith("~$") or name.startswith(".")

    def add_paths(self, paths: list[str]) -> None:
        files = self._expand(paths)
        known = {self._key(item.path) for item in self.items.values()}
        added = unsupported = dupes = 0
        self.list_body.setUpdatesEnabled(False)
        try:
            for path in files:
                key = self._key(path)
                if key in known:
                    dupes += 1
                    continue
                known.add(key)
                fmt = detect_format(path)
                outputs = engine.outputs_for(fmt, self.options) if fmt else []
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                target = self._default_target(fmt, outputs)
                item_id = self._next_item
                self._next_item += 1
                row = FileRow(item_id, path, fmt, size, outputs, target)
                row.remove_requested.connect(self.remove_item)
                row.target_changed.connect(self._row_target_changed)
                row.open_requested.connect(self.open_item)
                row.show_folder_requested.connect(self.show_item_in_folder)
                row.details_requested.connect(self.show_details)
                row.retry_requested.connect(self.retry_item)
                if size == 0 and outputs:
                    row.set_state("unsupported", "Empty file", row.base_meta + " · the file is empty", "failed")
                self.items[item_id] = FileItem(item_id, path, fmt, size, outputs, row)
                self.order.append(item_id)
                self.list_layout.insertWidget(self.list_layout.count() - 1, row)
                added += 1
                if not outputs:
                    unsupported += 1
        finally:
            self.list_body.setUpdatesEnabled(True)
        self._update_visibility()
        log.info("added %d file(s) (%d unsupported, %d duplicates)", added, unsupported, dupes)
        if added or dupes:
            parts = [f"Added {added} file{'s' if added != 1 else ''}"]
            if unsupported:
                parts.append(f"{unsupported} not supported")
            if dupes:
                parts.append(f"{dupes} already in the list")
            self._set_summary(" · ".join(parts) + ".")
        elif not files:
            self._set_summary("No files found.")
        if added:
            QTimer.singleShot(50, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))

    @staticmethod
    def _key(path: Path) -> str:
        try:
            return os.path.normcase(str(path.resolve()))
        except OSError:
            return os.path.normcase(str(path))

    def _default_target(self, fmt: str | None, outputs: list[str]) -> str | None:
        if not outputs:
            return None
        for candidate in (self.global_target, self.ui.last_targets.get(fmt or ""), DEFAULT_TARGETS.get(fmt or "")):
            if candidate and candidate in outputs:
                return candidate
        if fmt and FORMATS[fmt].category == "audio" and "mp3" in outputs:
            return "mp3"
        if fmt and FORMATS[fmt].category == "video" and "mp4" in outputs:
            return "mp4"
        if fmt and FORMATS[fmt].category == "archive" and "zip" in outputs:
            return "zip"
        return outputs[0]

    # ------------------------------------------------------------------ list management
    def _update_visibility(self) -> None:
        has_items = bool(self.items)
        self.drop_zone.set_compact(has_items)
        self.body_layout.setStretchFactor(self.drop_zone, 0 if has_items else 1)
        for w in (self.list_header, self.scroll, self.options_bar):
            w.setVisible(has_items)
        self.merge_check.setVisible(has_items and sum(1 for i in self.items.values() if i.src_fmt and FORMATS[i.src_fmt].category == "image") >= 2)
        self.combine_hint.setVisible(len(self._pdf_paths()) >= 2)
        n = len(self.items)
        self.count_label.setText(f"Files ({n})")
        union: list[str] = []
        seen = set()
        for item in self.items.values():
            for f in item.outputs:
                if f not in seen:
                    seen.add(f)
                    union.append(f)
        order = list(CATEGORIES)
        union.sort(key=lambda f: (order.index(FORMATS[f].category), f))
        self.all_btn.set_formats(union, self.global_target)
        self.convert_btn.setEnabled(bool(self.jobs) or any(i.row.state not in ("unsupported",) and i.row.target for i in self.items.values()))
        self.clear_btn.setEnabled(not self.jobs)
        if not has_items:
            self._set_summary("Add files to get started.")
            self.open_out_btn.hide()

    def remove_item(self, item_id: int) -> None:
        item = self.items.get(item_id)
        if not item or item.row.state in ("queued", "running"):
            return
        self.list_layout.removeWidget(item.row)
        item.row.deleteLater()
        del self.items[item_id]
        self.order.remove(item_id)
        self._update_visibility()

    def clear_list(self) -> None:
        if self.jobs:
            return
        for item_id in list(self.order):
            self.remove_item(item_id)
        self.global_target = None
        self._update_visibility()

    def apply_target_to_all(self, fmt: str) -> None:
        self.global_target = fmt
        applied = skipped = 0
        for item in self.items.values():
            if item.row.state in ("queued", "running"):
                continue
            if fmt in item.outputs:
                item.row.set_target(fmt)
                if item.row.state in ("done", "cancelled", "failed"):
                    item.row.set_state("ready")
                applied += 1
            elif item.outputs:
                skipped += 1
        label = FORMATS[fmt].display
        msg = f"Target set to {label} for {applied} file{'s' if applied != 1 else ''}."
        if skipped:
            msg += f" {skipped} file{'s' if skipped != 1 else ''} cannot be converted to {label} and kept their own choice."
        self._set_summary(msg)
        self._update_visibility()

    def _row_target_changed(self, item_id: int, fmt: str) -> None:
        item = self.items.get(item_id)
        if not item:
            return
        if item.src_fmt:
            self.ui.last_targets[item.src_fmt] = fmt
        if item.row.state in ("done", "failed", "cancelled"):
            item.row.set_state("ready")
        self._update_visibility()

    # ------------------------------------------------------------------ converting
    def start_or_cancel(self) -> None:
        if self.jobs:
            self.cancel_all()
        else:
            self.start()

    def _escape(self) -> None:
        if self.jobs:
            self.cancel_all()

    def _output_dir(self) -> Path | None | bool:
        """None = next to each source file; Path = custom folder; False = invalid (message shown)."""
        if not self.custom_radio.isChecked():
            return None
        text = self.dir_edit.text().strip().strip('"')
        if not text:
            self.browse_output_dir()
            text = self.dir_edit.text().strip()
            if not text:
                return False
        path = Path(os.path.expandvars(os.path.expanduser(text)))
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"The output folder cannot be created:\n{path}\n\n{exc}")
            return False
        if not os.access(path, os.W_OK):
            QMessageBox.warning(self, APP_NAME, f"You don't have permission to save files in:\n{path}")
            return False
        return path

    def start(self) -> None:
        todo = [self.items[i] for i in self.order if self.items[i].row.state in ("ready", "failed", "cancelled") and self.items[i].row.target]
        if not todo:
            done = [self.items[i] for i in self.order if self.items[i].row.state == "done"]
            if not done:
                self._set_summary("Nothing to convert. Add files and choose a target format.")
                return
            answer = QMessageBox.question(self, APP_NAME, "All files have already been converted.\nConvert them again?")
            if answer != QMessageBox.Yes:
                return
            todo = done
        out_dir = self._output_dir()
        if out_dir is False:
            return
        self.ui.output_mode = "custom" if self.custom_radio.isChecked() else "source"
        self.ui.custom_dir = self.dir_edit.text().strip()
        self.ui.merge_images = self.merge_check.isChecked()
        self.ui.save()

        groups: list[tuple[list[FileItem], bool]] = []
        merge_items = []
        if self.merge_check.isChecked() and self.merge_check.isVisible():
            merge_items = [it for it in todo if it.src_fmt and FORMATS[it.src_fmt].category == "image" and it.row.target == "pdf"]
            if len(merge_items) < 2:
                merge_items = []
        if merge_items:
            groups.append((merge_items, True))
        for it in todo:
            if it not in merge_items:
                groups.append(([it], False))

        self.batch_total = len(groups)
        self.batch_item_ids = [it.id for it in todo]
        self.batch_started = time.monotonic()
        self.batch_outputs = []
        self.batch_failed = 0
        self.batch_cancelled = 0
        self.job_progress.clear()
        self.open_out_btn.hide()
        for items, merge in groups:
            job_id = self._next_job
            self._next_job += 1
            first = items[0]
            job = ConversionJob(
                job_id, [it.path for it in items], first.row.target, out_dir if out_dir else None,
                self.options.copy(), self.signals, merge=merge, src_fmt=first.src_fmt,
            )
            job.setAutoDelete(False)
            self.jobs[job_id] = job
            self.job_items[job_id] = [it.id for it in items]
            self.job_progress[job_id] = 0.0
            for it in items:
                it.result, it.error, it.details, it.warnings = None, "", "", []
                it.row.set_state("queued", meta=it.row.base_meta + (" · combined PDF" if merge else ""))
            self.pool.start(job)
        self._set_running(True)
        self._update_overall()

    def cancel_all(self) -> None:
        for job in self.jobs.values():
            job.cancel()
        self.pool.clear()  # drop jobs that have not started yet
        for job_id in list(self.jobs):
            rows = [self.items[i].row for i in self.job_items.get(job_id, []) if i in self.items]
            if rows and all(r.state == "queued" for r in rows):
                self._job_cancelled(job_id)
        self._set_summary("Cancelling…")

    def _set_running(self, running: bool) -> None:
        if running:
            self.convert_btn.setText("Cancel")
            self.convert_btn.setObjectName("Danger")
            self.overall.show()
        else:
            self.convert_btn.setText("Convert")
            self.convert_btn.setObjectName("Primary")
            self.overall.hide()
        repolish(self.convert_btn)
        self.clear_btn.setEnabled(not running)
        self.settings_btn.setEnabled(not running)
        self.options_bar.setEnabled(not running)
        self.merge_check.setEnabled(not running)
        self.all_btn.setEnabled(not running)

    def _rows(self, job_id: int) -> list[FileItem]:
        return [self.items[i] for i in self.job_items.get(job_id, []) if i in self.items]

    def _job_started(self, job_id: int) -> None:
        for it in self._rows(job_id):
            it.row.set_state("running", "Starting…")

    def _job_progress(self, job_id: int, fraction: float, message: str) -> None:
        if job_id not in self.jobs:
            return
        if fraction >= 0:
            self.job_progress[job_id] = fraction
        for it in self._rows(job_id):
            it.row.set_progress(None if fraction < 0 else fraction, message)
        self._update_overall()

    def _job_finished(self, job_id: int, result) -> None:
        outputs = list(result.outputs)
        self.batch_outputs.extend(outputs)
        names = outputs[0].name if len(outputs) == 1 else f"{len(outputs)} files in “{outputs[0].parent.name}”"
        for it in self._rows(job_id):
            it.result = result
            it.warnings = list(result.warnings)
            meta = f"Saved: {names}"
            if result.warnings:
                meta += "  ⚠ " + result.warnings[0]
            it.row.set_state("done", "Done", meta, "done")
            tip = f"{result.route}\nSaved to: {result.location}"
            if result.warnings:
                tip += "\n\n" + "\n".join(result.warnings)
            it.row.meta.setToolTip(tip)
        self._finish_job(job_id)

    def _job_failed(self, job_id: int, message: str, details: str) -> None:
        self.batch_failed += 1
        for it in self._rows(job_id):
            it.error, it.details = message, details
            it.row.set_state("failed", "Failed", message, "failed")
            it.row.meta.setToolTip(message)
        self._finish_job(job_id)

    def _job_cancelled(self, job_id: int) -> None:
        if job_id not in self.jobs:
            return
        self.batch_cancelled += 1
        for it in self._rows(job_id):
            it.row.set_state("cancelled")
        self._finish_job(job_id)

    def _finish_job(self, job_id: int) -> None:
        self.jobs.pop(job_id, None)
        self.job_progress[job_id] = 1.0
        self._update_overall()
        if not self.jobs:
            self._batch_finished()

    def _update_overall(self) -> None:
        if not self.batch_total:
            return
        done = self.batch_total - len(self.jobs)
        total_progress = sum(min(1.0, v) for v in self.job_progress.values())
        self.overall.setValue(int(1000 * total_progress / self.batch_total))
        if self.jobs:
            self._set_summary(f"Converting… {done} of {self.batch_total} finished")

    def _batch_finished(self) -> None:
        self._set_running(False)
        elapsed = time.monotonic() - self.batch_started
        states = [self.items[i].row.state for i in self.batch_item_ids if i in self.items]
        ok, failed, cancelled = states.count("done"), states.count("failed"), states.count("cancelled")
        parts = []
        if ok:
            parts.append(f"✓ {ok} file{'s' if ok != 1 else ''} converted")
        if failed:
            parts.append(f"{failed} failed")
        if cancelled:
            parts.append(f"{cancelled} cancelled")
        text = " · ".join(parts) + f"  ({elapsed:.1f} s)"
        state = "failed" if failed and not ok else "done" if ok else ""
        self._set_summary(text, state)
        self.open_out_btn.setVisible(bool(self.batch_outputs))
        self._update_visibility()
        if self.batch_outputs and self.ui.open_folder_when_done:
            self.open_batch_folder()
        QApplication.alert(self, 3000)

    def _set_summary(self, text: str, state: str = "") -> None:
        self.summary.setText(text)
        self.summary.setProperty("state", state)
        repolish(self.summary)

    # ------------------------------------------------------------------ results
    def retry_item(self, item_id: int) -> None:
        item = self.items.get(item_id)
        if item and item.row.state not in ("queued", "running"):
            item.row.set_state("ready")
            self._update_visibility()
            if not self.jobs:
                self.start()

    def open_item(self, item_id: int) -> None:
        item = self.items.get(item_id)
        if item and item.result is not None:
            self._open_path(item.result.location)

    def show_item_in_folder(self, item_id: int) -> None:
        item = self.items.get(item_id)
        if item and item.result is not None:
            target = item.result.outputs[0]
            if os.name == "nt" and target.exists():
                subprocess.Popen(["explorer", "/select,", str(target)])
            else:
                self._open_path(target.parent)

    def open_batch_folder(self) -> None:
        if not self.batch_outputs:
            return
        folders = {p.parent for p in self.batch_outputs if p.exists()}
        if len(folders) == 1:
            folder = folders.pop()
            single_files = [p for p in self.batch_outputs if p.parent == folder]
            if os.name == "nt" and len(single_files) == 1:
                subprocess.Popen(["explorer", "/select,", str(single_files[0])])
                return
            self._open_path(folder)
        else:
            common = Path(os.path.commonpath([str(f) for f in folders])) if folders else None
            if common and common.exists():
                self._open_path(common)
            else:
                for f in list(folders)[:5]:
                    self._open_path(f)

    def _open_path(self, path: Path) -> None:
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.information(self, APP_NAME, f"Could not open:\n{path}")

    def show_details(self, item_id: int) -> None:
        item = self.items.get(item_id)
        if not item:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Conversion failed")
        target = FORMATS[item.row.target].display if item.row.target else "?"
        box.setText(f"<b>{item.path.name}</b> could not be converted to {target}.")
        box.setInformativeText(item.error + "\n\nTip: try another target format or check the settings. "
                               "Technical details are below and in the log file.")
        if item.details:
            box.setDetailedText(item.details)
        logs = box.addButton("Open log folder", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is logs:
            self.open_logs()

    def browse_output_dir(self) -> None:
        start = self.dir_edit.text().strip() or str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Choose where to save converted files", start)
        if folder:
            self.dir_edit.setText(os.path.normpath(folder))
            self.custom_radio.setChecked(True)

    # ------------------------------------------------------------------ dialogs
    def show_formats(self) -> None:
        FormatsDialog(self.options, self).exec()

    def show_pdf_editor(self, path: str | None = None) -> None:
        from .launcher import launch_pdf_editor

        if not launch_pdf_editor(path if isinstance(path, str) else None):
            QMessageBox.warning(
                self, APP_NAME,
                "The PDF Editor could not be started.\n\nTry reinstalling the program, "
                "or open File Conversion Tool PDF Editor from your application menu.",
            )

    def _pdf_paths(self) -> list[Path]:
        return [self.items[i].path for i in self.order if self.items[i].src_fmt == "pdf"]

    def show_combine_pdfs(self, paths: list[Path] | None = None) -> None:
        """Open Combine PDFs, starting with the PDFs in the list (in list order) unless ``paths`` is given."""
        from .combine_dialog import CombinePdfDialog

        start = paths if paths is not None else self._pdf_paths()
        folder = self._last_dir or (str(start[0].parent) if start else "")
        CombinePdfDialog(self, folder, start, self.options).exec()

    def show_idcard(self) -> None:
        from .idcard_dialog import IdCardDialog

        IdCardDialog(self, self._last_dir).exec()

    def show_settings(self) -> None:
        from ..converters.office import find_soffice, office_app_installed

        status = {
            "Microsoft Word": office_app_installed("word"),
            "Excel": office_app_installed("excel"),
            "PowerPoint": office_app_installed("powerpoint"),
            "LibreOffice": find_soffice() is not None,
        }
        dlg = SettingsDialog(self.options, self.ui, status, self)
        if dlg.exec():
            old_engine = self.options.office_engine
            self.options = dlg.result_options()
            dlg.apply_ui(self.ui)
            self.options.save(settings_file())
            self.ui.save()
            self.pool.setMaxThreadCount(self.ui.concurrency)
            apply_theme(QApplication.instance(), self.ui.theme)
            self._refresh_icons()
            if self.options.office_engine != old_engine:
                self._recompute_outputs()
            self._set_summary("Settings saved.")

    def _recompute_outputs(self) -> None:
        REGISTRY.refresh()
        for item in self.items.values():
            if not item.src_fmt:
                continue
            item.outputs = engine.outputs_for(item.src_fmt, self.options)
            current = item.row.target if item.row.target in item.outputs else self._default_target(item.src_fmt, item.outputs)
            item.row.format_btn.set_formats(item.outputs, current)
            if not item.outputs:
                item.row.set_state("unsupported", meta=item.row.base_meta + " · not available with the current settings")
            elif item.row.state == "unsupported":
                item.row.set_state("ready")
        self._update_visibility()

    def show_about(self) -> None:
        engine._ensure_converters_loaded()
        n_in = len(REGISTRY.all_input_formats())
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>Convert files between more than 80 formats entirely on your computer — "
            "nothing is uploaded to the internet.</p>"
            f"<p>{n_in} input formats: images, PDF, Word, Excel, PowerPoint, eBooks, data files, audio, video, archives and fonts.</p>"
            "<p>Built with Python, Qt (PySide6), Pillow, PyMuPDF, pdf2docx, FFmpeg, python-docx, openpyxl, "
            "fontTools and other open-source libraries. Microsoft Office or LibreOffice are used automatically when installed.</p>"
            f"<p>Logs: {log_dir()}</p>",
        )

    def open_logs(self) -> None:
        self._open_path(log_dir())

    # ------------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()
            self.drop_zone.set_dragging(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.drop_zone.set_dragging(False)

    def dropEvent(self, event):
        self.drop_zone.set_dragging(False)
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.add_paths(paths))

    # ------------------------------------------------------------------ window state
    def _restore_geometry(self) -> None:
        if self.ui.geometry:
            try:
                self.restoreGeometry(QByteArray.fromBase64(self.ui.geometry.encode("ascii")))
                return
            except Exception:
                pass
        self.resize(1040, 720)

    def closeEvent(self, event):
        if self.jobs:
            answer = QMessageBox.question(self, APP_NAME, "Conversions are still running.\nStop them and exit?")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.cancel_all()
            self.pool.waitForDone(8000)
        self.ui.geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        self.ui.output_mode = "custom" if self.custom_radio.isChecked() else "source"
        self.ui.custom_dir = self.dir_edit.text().strip()
        self.ui.merge_images = self.merge_check.isChecked()
        self.ui.save()
        event.accept()


__all__ = ["MainWindow"]
