"""Converter implementations. Call register_all() to add them to the global registry."""

from __future__ import annotations

import importlib
import logging
import threading

from ..core.registry import REGISTRY

log = logging.getLogger("fileconverter")

_CONVERTERS = [
    ("image", "ImageConverter"),
    ("pdf", "PdfConverter"),
    ("document", "DocumentConverter"),
    ("data", "DataConverter"),
    ("ebook", "EbookConverter"),
    ("media", "MediaConverter"),
    ("archive", "ArchiveConverter"),
    ("font", "FontConverter"),
    ("office", "MSOfficeConverter"),
    ("office", "LibreOfficeConverter"),
]
_lock = threading.Lock()
_done = False


def configure_pymupdf() -> None:
    """Use PyMuPDF's classic table/text detection.

    PyMuPDF 2.x can route table detection through an optional ONNX layout model. The
    classic detector is faster and gave more accurate cell text in our tests, and leaving
    the model out keeps the installer ~100 MB smaller.
    """
    import os

    os.environ.setdefault("PYMUPDF_SUGGEST_LAYOUT_ANALYZER", "0")
    try:
        import pymupdf

        pymupdf._layout_enabled = False
    except Exception:
        log.warning("PyMuPDF is not available", exc_info=True)


def register_all() -> None:
    """Register every converter once (thread-safe, idempotent)."""
    global _done
    with _lock:
        if _done:
            return
        configure_pymupdf()
        for module_name, class_name in _CONVERTERS:
            try:
                module = importlib.import_module(f"{__name__}.{module_name}")
                REGISTRY.register(getattr(module, class_name)())
            except Exception:  # keep the app usable if one backend is broken
                log.exception("could not register converter %s.%s", module_name, class_name)
        _done = True
