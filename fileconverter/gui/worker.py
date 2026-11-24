"""Background conversion jobs for the GUI (QThreadPool + signals)."""

from __future__ import annotations

import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal

from ..core import engine
from ..core.errors import ConversionCancelled, ConversionError
from ..core.options import Options


class JobSignals(QObject):
    started = Signal(int)
    progress = Signal(int, float, str)  # job id, fraction (-1 = unknown), message
    finished = Signal(int, object)      # job id, ConversionResult
    failed = Signal(int, str, str)      # job id, message, details
    cancelled = Signal(int)


class ConversionJob(QRunnable):
    """Runs one conversion (or one image->PDF merge) on a pool thread."""

    def __init__(
        self,
        job_id: int,
        inputs: list[Path],
        dst_fmt: str,
        output_dir: Path | None,
        options: Options,
        signals: JobSignals,
        merge: bool = False,
        src_fmt: str | None = None,
    ):
        super().__init__()
        self.setAutoDelete(True)
        self.job_id = job_id
        self.inputs = inputs
        self.dst_fmt = dst_fmt
        self.output_dir = output_dir
        self.options = options
        self.signals = signals
        self.merge = merge
        self.src_fmt = src_fmt
        self.cancel_event = threading.Event()
        self._last_emit = 0.0
        self._last_message = None

    def cancel(self) -> None:
        self.cancel_event.set()

    def _progress(self, fraction: float | None, message: str | None) -> None:
        now = time.monotonic()
        if message == self._last_message and now - self._last_emit < 0.1 and (fraction or 0) < 1:
            return  # throttle: at most ~10 updates per second
        self._last_emit = now
        self._last_message = message
        self.signals.progress.emit(self.job_id, -1.0 if fraction is None else float(fraction), message or "")

    def run(self) -> None:
        if self.cancel_event.is_set():
            self.signals.cancelled.emit(self.job_id)
            return
        self.signals.started.emit(self.job_id)
        try:
            if self.merge:
                result = engine.merge_images_to_pdf(
                    self.inputs, output_dir=self.output_dir, options=self.options,
                    progress=self._progress, cancel_event=self.cancel_event,
                )
            else:
                result = engine.convert_file(
                    self.inputs[0], self.dst_fmt, output_dir=self.output_dir, options=self.options,
                    progress=self._progress, cancel_event=self.cancel_event, src_fmt=self.src_fmt,
                )
        except ConversionCancelled:
            self.signals.cancelled.emit(self.job_id)
        except ConversionError as exc:
            self.signals.failed.emit(self.job_id, str(exc), exc.details or traceback.format_exc())
        except Exception as exc:  # noqa: BLE001 - report anything unexpected to the UI
            self.signals.failed.emit(self.job_id, engine.friendly_error(exc), traceback.format_exc())
        else:
            self.signals.finished.emit(self.job_id, result)
