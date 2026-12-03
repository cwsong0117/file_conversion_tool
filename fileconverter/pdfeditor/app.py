"""PDF Editor entry point."""

from __future__ import annotations

import logging
import os
import sys
import traceback

from . import APP_NAME


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    from ..gui.app import _fix_std_streams, setup_logging

    _fix_std_streams()
    setup_logging()
    log = logging.getLogger("fileconverter")
    log.info("%s starting", APP_NAME)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FileConversionTool.PDFEditor")
            kernel32 = ctypes.windll.kernel32
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
            globals()["_app_mutex"] = kernel32.CreateMutexW(None, False, "FileConversionToolPDFEditorRunning")
        except Exception:
            pass

    screenshot = None
    if "--screenshot" in argv:  # hidden option used for automated visual checks
        i = argv.index("--screenshot")
        screenshot = argv[i + 1] if i + 1 < len(argv) else "pdfeditor.png"
        del argv[i: i + 2]
    selftest = None
    if "--selftest" in argv:  # hidden option: edit + save a PDF with the real code and report to <folder>/selftest.txt
        i = argv.index("--selftest")
        selftest = argv[i + 1] if i + 1 < len(argv) else "pdfeditor_selftest"
        del argv[i: i + 2]
    files = [os.path.abspath(a) for a in argv if not a.startswith("--")]

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("FileConversionTool")
    if sys.platform == "win32":
        app.setFont(QFont("Segoe UI", 9))
    elif sys.platform.startswith("linux"):
        app.setDesktopFileName("com.fileconversiontool.pdfeditor")

    from ..gui.theme import apply_theme
    from ..gui.ui_settings import UiSettings
    from .converters_bridge import ensure_pymupdf_configured
    from .icons import app_icon
    from .window import PdfEditorWindow

    ensure_pymupdf_configured()
    app.setWindowIcon(app_icon())
    apply_theme(app, os.environ.get("FCT_THEME", UiSettings.load().theme))
    window = PdfEditorWindow()
    window.show()
    if files:
        QTimer.singleShot(0, lambda: window.open_file(files[0], ask=False))

    if selftest:
        def check_everything():
            from pathlib import Path

            from .selftest import run as run_selftest

            app.exit(run_selftest(window, Path(selftest).resolve()))

        QTimer.singleShot(400, check_everything)

    if screenshot:
        def grab():
            window.grab().save(screenshot)
            if window.editor is not None:
                window.editor.stack.setClean()
            app.quit()

        QTimer.singleShot(int(os.environ.get("FCT_SCREENSHOT_DELAY", "1800")), grab)

    try:
        return app.exec()
    finally:
        try:
            from ..converters.office import shutdown_office

            shutdown_office()
        except Exception:
            pass


def run() -> None:
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        logging.getLogger("fileconverter").critical("fatal error\n%s", traceback.format_exc())
        raise
