"""'Combine PDFs' dialog: join several PDF files into one, in the order the user chooses."""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from ..core import engine
from ..core.errors import ConversionCancelled, ConversionError
from ..core.formats import detect_format, split_name
from ..core.options import Options
from ..core.paths import unique_path
from .icons import file_badge
from .theme import repolish

log = logging.getLogger("fileconverter")

PDF_FILTER = "PDF files (*.pdf);;All files (*.*)"
PATH_ROLE = Qt.UserRole
PASSWORD_ROLE = Qt.UserRole + 1
PAGES_ROLE = Qt.UserRole + 2


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return ""


class _MergeSignals(QObject):
    progress = Signal(float, str)
    finished = Signal(object)
    failed = Signal(str, str)
    cancelled = Signal()


class _MergeJob(QRunnable):
    def __init__(self, paths: list[Path], passwords: list[str | None], target: Path, bookmarks: bool, options: Options):
        super().__init__()
        self.setAutoDelete(False)
        self.paths, self.passwords, self.target, self.bookmarks, self.options = paths, passwords, target, bookmarks, options
        self.cancel_event = threading.Event()
        self.signals = _MergeSignals()
        self.done = threading.Event()
        self._last = 0.0

    def _progress(self, fraction: float | None, message: str | None) -> None:
        now = time.monotonic()
        if now - self._last >= 0.08 or (fraction or 0) >= 1:
            self._last = now
            self.signals.progress.emit(-1.0 if fraction is None else float(fraction), message or "")

    def run(self) -> None:
        try:
            result = engine.merge_pdfs(
                self.paths, output_path=self.target, options=self.options, progress=self._progress,
                cancel_event=self.cancel_event, passwords=self.passwords, bookmark_each_file=self.bookmarks,
            )
        except ConversionCancelled:
            self.signals.cancelled.emit()
        except ConversionError as exc:
            self.signals.failed.emit(str(exc), exc.details or traceback.format_exc())
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.signals.failed.emit(engine.friendly_error(exc), traceback.format_exc())
        else:
            self.signals.finished.emit(result)
        finally:
            self.done.set()


class PdfList(QListWidget):
    """The files to combine; rows can be dragged into a new order, and PDFs dropped in from Explorer."""

    files_dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setObjectName("MergeList")
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setIconSize(QSize(26, 32))
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            event.acceptProposedAction()
            if paths:
                self.files_dropped.emit(paths)
        else:
            super().dropEvent(event)


class CombinePdfDialog(QDialog):
    def __init__(self, parent=None, start_dir: str = "", paths: list[Path] | None = None, options: Options | None = None):
        super().__init__(parent)
        self.setWindowTitle("Combine PDFs")
        self.options = options or Options()
        self.last_dir = start_dir
        self.job: _MergeJob | None = None
        self.result_path: Path | None = None
        self._auto_target = True  # follow the first file until the user picks a name

        intro = QLabel(
            "Join several PDF files into one. They are combined from top to bottom: drag them, or use "
            "Move up and Move down, to change the order. Pages, links, comments, form fields and bookmarks are kept."
        )
        intro.setObjectName("FileMeta")
        intro.setWordWrap(True)

        self.list = PdfList()
        self.list.files_dropped.connect(self.add_paths)
        self.list.model().rowsMoved.connect(self._changed)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.empty = QLabel("No PDFs yet. Click “Add PDFs…” or drop PDF files here.")
        self.empty.setObjectName("FileMeta")
        self.empty.setAlignment(Qt.AlignCenter)

        self.add_btn = QPushButton("Add PDFs…")
        self.add_btn.clicked.connect(self.browse)
        self.up_btn = QPushButton("Move up")
        self.up_btn.clicked.connect(lambda: self.move_selected(-1))
        self.down_btn = QPushButton("Move down")
        self.down_btn.clicked.connect(lambda: self.move_selected(1))
        self.sort_btn = QPushButton("Sort by name")
        self.sort_btn.setToolTip("Put the files in alphabetical order of their names")
        self.sort_btn.clicked.connect(self.sort_by_name)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.clicked.connect(self.remove_selected)
        side = QVBoxLayout()
        side.setSpacing(8)
        for b in (self.add_btn, self.up_btn, self.down_btn, self.sort_btn, self.remove_btn):
            side.addWidget(b)
        side.addStretch(1)

        lists = QVBoxLayout()
        lists.setSpacing(4)
        lists.addWidget(self.list, 1)
        lists.addWidget(self.empty)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addLayout(lists, 1)
        body.addLayout(side)

        self.bookmarks = QCheckBox("Add a bookmark for each file")
        self.bookmarks.setChecked(True)
        self.bookmarks.setToolTip("The combined PDF gets a bookmark with each file's name at the start of that file")
        self.target_edit = QLineEdit()
        self.target_edit.setPlaceholderText("Where to save the combined PDF")
        self.target_edit.textEdited.connect(self._target_edited)
        browse_target = QPushButton("Browse…")
        browse_target.clicked.connect(self.browse_target)
        target_row = QHBoxLayout()
        target_row.setSpacing(8)
        target_row.addWidget(QLabel("Save as:"))
        target_row.addWidget(self.target_edit, 1)
        target_row.addWidget(browse_target)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        self.note = QLabel("")
        self.note.setObjectName("FileMeta")
        self.note.setWordWrap(True)
        self.open_btn = QPushButton("Open")
        self.open_btn.clicked.connect(self.open_result)
        self.folder_btn = QPushButton("Show in folder")
        self.folder_btn.clicked.connect(self.show_result)
        for b in (self.open_btn, self.folder_btn):
            b.hide()
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        self.combine_btn = QPushButton("Combine")
        self.combine_btn.setObjectName("Primary")
        self.combine_btn.setMinimumWidth(140)
        self.combine_btn.setCursor(Qt.PointingHandCursor)
        self.combine_btn.clicked.connect(self.combine_or_cancel)
        bottom = QHBoxLayout()
        bottom.addWidget(self.note, 1)
        bottom.addWidget(self.open_btn)
        bottom.addWidget(self.folder_btn)
        bottom.addWidget(self.close_btn)
        bottom.addWidget(self.combine_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)
        layout.addWidget(intro)
        layout.addLayout(body, 1)
        layout.addWidget(self.bookmarks)
        layout.addLayout(target_row)
        layout.addWidget(self.progress)
        layout.addLayout(bottom)
        self.resize(720, 520)

        if paths:
            self.add_paths([str(p) for p in paths])
        self._changed()

    # -- the list ------------------------------------------------------------------
    def paths(self) -> list[Path]:
        return [Path(self.list.item(i).data(PATH_ROLE)) for i in range(self.list.count())]

    def browse(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Choose the PDFs to combine", self.last_dir or str(Path.home()), PDF_FILTER)
        if files:
            self.last_dir = str(Path(files[0]).parent)
            self.add_paths(files)

    def ask_password(self, name: str, retry: bool) -> str | None:
        text = "Wrong password. Try again:" if retry else f"“{name}” is protected. Enter its password:"
        pw, ok = QInputDialog.getText(self, "Password required", text, QLineEdit.Password)
        return pw if ok else None

    def _unlock(self, path: Path) -> tuple[int, str | None] | None:
        """Ask for the password until it opens the file; None when the user gives up."""
        from ..converters.pdf import pdf_info

        retry = False
        while True:
            password = self.ask_password(path.name, retry)
            if password is None:
                return None
            pages, _protected = pdf_info(path, password)
            if pages >= 0:
                return pages, password
            retry = True

    def add_paths(self, paths: list[str]) -> None:
        from ..converters.pdf import pdf_info

        if self.job:
            return
        skipped: list[str] = []
        for raw in paths:
            path = Path(raw)
            if path.is_dir():
                children = sorted(p for p in path.iterdir() if p.is_file() and detect_format(p) == "pdf")
                self.add_paths([str(p) for p in children])
                continue
            if not path.is_file() or detect_format(path) != "pdf":
                skipped.append(f"{path.name} (not a PDF)")
                continue
            try:
                pages, protected = pdf_info(path)
            except ConversionError as exc:
                skipped.append(f"{path.name} ({exc})")
                continue
            password = None
            if protected and pages < 0:
                unlocked = self._unlock(path)
                if unlocked is None:
                    skipped.append(f"{path.name} (password-protected)")
                    continue
                pages, password = unlocked
            if pages == 0:
                skipped.append(f"{path.name} (no pages)")
                continue
            item = QListWidgetItem(file_badge("pdf", 32), "")
            item.setData(PATH_ROLE, str(path))
            item.setData(PASSWORD_ROLE, password)
            item.setData(PAGES_ROLE, pages)
            try:
                size = _human_size(path.stat().st_size)
            except OSError:
                size = ""
            details = " · ".join(x for x in (f"{pages} page{'s' if pages != 1 else ''}", size, "unlocked" if password else "") if x)
            item.setText(f"{path.name}\n{details}")
            item.setToolTip(str(path))
            self.list.addItem(item)
        self._changed()
        if skipped:
            shown = "\n".join(skipped[:12]) + (f"\n… and {len(skipped) - 12} more" if len(skipped) > 12 else "")
            QMessageBox.information(self, "Combine PDFs", f"These files were not added:\n\n{shown}")

    def move_selected(self, delta: int) -> None:
        rows = sorted({self.list.row(i) for i in self.list.selectedItems()}, reverse=delta > 0)
        if not rows or (delta < 0 and rows[0] == 0) or (delta > 0 and rows[0] == self.list.count() - 1):
            return
        for row in rows:
            item = self.list.takeItem(row)
            self.list.insertItem(row + delta, item)
            item.setSelected(True)
        self._changed()

    def sort_by_name(self) -> None:
        items = [self.list.takeItem(0) for _ in range(self.list.count())]
        items.sort(key=lambda it: Path(it.data(PATH_ROLE)).name.lower())
        for it in items:
            self.list.addItem(it)
        self._changed()

    def remove_selected(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
        self._changed()

    def _changed(self, *_args) -> None:
        n = self.list.count()
        self.list.setVisible(n > 0)
        self.empty.setVisible(n == 0)
        pages = sum(int(self.list.item(i).data(PAGES_ROLE) or 0) for i in range(n))
        if self._auto_target:
            self.target_edit.setText(self._default_target())
        if not self.job:
            self.combine_btn.setText(f"Combine {n} PDFs" if n >= 2 else "Combine")
            if n:
                self._set_note(f"{n} file{'s' if n != 1 else ''} · {pages} page{'s' if pages != 1 else ''} in total"
                               + ("" if n >= 2 else " · add at least one more PDF"))
            else:
                self._set_note("")
        self._update_buttons()

    def _update_buttons(self) -> None:
        idle = self.job is None
        n = self.list.count()
        selected = bool(self.list.selectedItems())
        self.combine_btn.setEnabled(not idle or n >= 2)
        for b in (self.up_btn, self.down_btn, self.remove_btn):
            b.setEnabled(idle and selected)
        self.sort_btn.setEnabled(idle and n >= 2)
        self.add_btn.setEnabled(idle)
        self.bookmarks.setEnabled(idle)
        self.target_edit.setEnabled(idle)
        self.list.setDragEnabled(idle)

    # -- where to save -------------------------------------------------------------
    def _default_target(self) -> str:
        paths = self.paths()
        if not paths:
            return ""
        first = paths[0]
        return str(unique_path(first.parent / f"{split_name(first)[0]}_combined.pdf"))

    def _target_edited(self, text: str) -> None:
        self._auto_target = not text.strip()

    def browse_target(self) -> None:
        start = self.target_edit.text().strip() or self.last_dir or str(Path.home())
        name, _ = QFileDialog.getSaveFileName(self, "Save the combined PDF as", start, "PDF files (*.pdf)")
        if name:
            if not name.lower().endswith(".pdf"):
                name += ".pdf"
            self.target_edit.setText(os.path.normpath(name))
            self._auto_target = False

    def _target(self) -> Path | None:
        text = self.target_edit.text().strip().strip('"')
        if not text:
            self.browse_target()
            text = self.target_edit.text().strip()
            if not text:
                return None
        target = Path(os.path.expandvars(os.path.expanduser(text)))
        if target.suffix.lower() != ".pdf":
            target = target.with_name(target.name + ".pdf")
        if not target.is_absolute():
            first = self.paths()[0]
            target = first.parent / target
        sources = {os.path.normcase(str(p.resolve())) for p in self.paths()}
        if target.exists() and os.path.normcase(str(target.resolve())) in sources:
            QMessageBox.warning(self, "Combine PDFs", "The combined PDF can't replace one of the files being combined. Choose another name.")
            return None
        if target.exists() and self._auto_target:
            target = unique_path(target)
        elif target.exists():
            answer = QMessageBox.question(self, "Combine PDFs", f"“{target.name}” already exists.\nReplace it?")
            if answer != QMessageBox.Yes:
                return None
        return target

    # -- combining -----------------------------------------------------------------
    def combine_or_cancel(self) -> None:
        if self.job:
            self.job.cancel_event.set()
            self._set_note("Cancelling…")
            return
        paths = self.paths()
        if len(paths) < 2:
            self._set_note("Add at least two PDFs to combine.", "failed")
            return
        missing = [p.name for p in paths if not p.is_file()]
        if missing:
            QMessageBox.warning(self, "Combine PDFs", f"This file is no longer there:\n{missing[0]}\n\nRemove it from the list and try again.")
            return
        target = self._target()
        if target is None:
            return
        passwords = [self.list.item(i).data(PASSWORD_ROLE) for i in range(self.list.count())]
        self.result_path = None
        for b in (self.open_btn, self.folder_btn):
            b.hide()
        self.job = _MergeJob(paths, passwords, target, self.bookmarks.isChecked(), self.options.copy())
        self.job.signals.progress.connect(self._job_progress)
        self.job.signals.finished.connect(self._job_finished)
        self.job.signals.failed.connect(self._job_failed)
        self.job.signals.cancelled.connect(self._job_cancelled)
        self.combine_btn.setText("Cancel")
        self.combine_btn.setObjectName("Danger")
        repolish(self.combine_btn)
        self.progress.setValue(0)
        self.progress.show()
        self._set_note("Combining…")
        self._update_buttons()
        QThreadPool.globalInstance().start(self.job)

    def _job_progress(self, fraction: float, message: str) -> None:
        if fraction >= 0:
            self.progress.setValue(int(fraction * 1000))
        if message and self.job and not self.job.cancel_event.is_set():
            self._set_note(message + "…" if not message.endswith("…") else message)

    def _job_ended(self) -> None:
        self.job = None
        self.progress.hide()
        self.combine_btn.setObjectName("Primary")
        repolish(self.combine_btn)
        self._changed()

    def _job_finished(self, result) -> None:
        self._job_ended()
        self.result_path = result.outputs[0]
        log.info("combined %d PDFs into %s", self.list.count(), self.result_path)
        text = f"Saved {self.result_path.name}"
        if result.warnings:
            text += "  ⚠ " + result.warnings[0]
        self._set_note(text, "done")
        for b in (self.open_btn, self.folder_btn):
            b.show()
        self._auto_target = True
        self.target_edit.setText(self._default_target())

    def _job_failed(self, message: str, details: str) -> None:
        self._job_ended()
        log.warning("combining PDFs failed: %s\n%s", message, details)
        self._set_note(message, "failed")

    def _job_cancelled(self) -> None:
        self._job_ended()
        self._set_note("Cancelled. Nothing was saved.")

    def _set_note(self, text: str, state: str = "") -> None:
        self.note.setText(text)
        self.note.setProperty("state", state)
        repolish(self.note)

    # -- results -------------------------------------------------------------------
    def open_result(self) -> None:
        if self.result_path and self.result_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.result_path)))

    def show_result(self) -> None:
        if not (self.result_path and self.result_path.exists()):
            return
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", str(self.result_path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.result_path.parent)))

    def done(self, result: int) -> None:
        if self.job:
            answer = QMessageBox.question(self, "Combine PDFs", "The PDFs are still being combined.\nStop and close?")
            if answer != QMessageBox.Yes:
                return
            self.job.cancel_event.set()
            self.job.done.wait(10)
        super().done(result)
