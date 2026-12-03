"""GUI entry point."""

from __future__ import annotations

import logging
import os
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .. import APP_ID, APP_NAME, __version__


def _fix_std_streams() -> None:
    """A windowed (no console) build has no stdout/stderr; give libraries somewhere to write."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def setup_logging() -> Path:
    from ..core.paths import log_dir

    path = log_dir() / "app.log"
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s"))
    # Our own messages at INFO, third-party libraries only from WARNING (pdf2docx is very chatty).
    handler.addFilter(lambda r: r.name.startswith("fileconverter") or r.levelno >= logging.WARNING)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    logging.getLogger("fileconverter").info("%s %s starting (Python %s)", APP_NAME, __version__, sys.version.split()[0])

    shown: set[tuple] = set()

    def excepthook(exc_type, exc, tb):
        logging.getLogger("fileconverter").critical("unhandled exception", exc_info=(exc_type, exc, tb))
        # One mistake can repeat many times (for example from a timer). Every occurrence is logged, but the
        # message box appears only once per distinct error so it can never bury the window in dialogs.
        where = traceback.extract_tb(tb)[-1] if tb else None
        key = (exc_type.__name__, str(exc), where.filename if where else "", where.lineno if where else 0)
        if key in shown:
            return
        shown.add(key)
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(None, APP_NAME, f"An unexpected error occurred:\n{exc}\n\nDetails were written to the log file.")
        except Exception:
            pass

    sys.excepthook = excepthook
    threading.excepthook = lambda args: logging.getLogger("fileconverter").error(
        "unhandled exception in thread %s", args.thread.name if args.thread else "?",
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )
    return path


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    _fix_std_streams()
    setup_logging()
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_ID}.App")
            # Lets the installer/uninstaller detect a running copy (Inno Setup "AppMutex").
            kernel32 = ctypes.windll.kernel32
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
            globals()["_app_mutex"] = kernel32.CreateMutexW(None, False, f"{APP_ID}Running")
        except Exception:
            pass

    screenshot = None
    if "--screenshot" in argv:  # hidden option used for automated visual checks
        i = argv.index("--screenshot")
        screenshot = argv[i + 1] if i + 1 < len(argv) else "screenshot.png"
        del argv[i : i + 2]
    files = [os.path.abspath(a) for a in argv if not a.startswith("--")]

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_ID)
    if sys.platform == "win32":
        app.setFont(QFont("Segoe UI", 9))
    elif sys.platform.startswith("linux"):
        app.setDesktopFileName("com.fileconversiontool.converter")

    from .icons import app_icon
    from .single_instance import SingleInstance

    app.setWindowIcon(app_icon())
    single = SingleInstance()
    if screenshot is None:
        if single.is_primary():
            single.listen()
        elif single.send(files):
            return 0

    from ..core.options import Options
    from ..core.paths import settings_file
    from .main_window import MainWindow
    from .theme import apply_theme
    from .ui_settings import UiSettings

    options = Options.load(settings_file())
    ui = UiSettings.load()
    if screenshot:
        ui.geometry = ""
    apply_theme(app, os.environ.get("FCT_THEME", ui.theme))
    window = MainWindow(options, ui)
    single.files_received.connect(window.receive_files)
    window.show()
    if files:
        QTimer.singleShot(0, lambda: window.add_paths(files))

    if screenshot:
        def grab():
            window.grab().save(screenshot)
            app.quit()

        QTimer.singleShot(int(os.environ.get("FCT_SCREENSHOT_DELAY", "1200")), grab)

    try:
        rc = app.exec()
    finally:
        try:
            from ..converters.office import shutdown_office

            shutdown_office()
        except Exception:
            logging.getLogger("fileconverter").debug("office shutdown failed", exc_info=True)
    return rc


def run() -> None:
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        logging.getLogger("fileconverter").critical("fatal error\n%s", traceback.format_exc())
        raise
