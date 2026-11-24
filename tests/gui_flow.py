"""Drive the real main window: add files, choose targets, convert, cancel; save screenshots.

Usage:  python tests/gui_flow.py <work-dir>
Runs offscreen; set QT_QPA_FONTDIR=C:/Windows/Fonts for readable screenshots.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "tests" / "_gui_work").resolve()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ["FCT_DATA_DIR"] = str(WORK / "appdata")

from PySide6.QtCore import QEventLoop, QPoint, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from fileconverter.core.options import Options  # noqa: E402
from fileconverter.gui.main_window import MainWindow  # noqa: E402
from fileconverter.gui.theme import apply_theme  # noqa: E402
from fileconverter.gui.ui_settings import UiSettings  # noqa: E402
from fileconverter.gui.widgets import FormatPicker  # noqa: E402

SAMPLES = ROOT / "tests" / "samples"
SHOTS = WORK / "shots"
failures: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        failures.append(msg)


def pump(ms: int) -> None:
    """Run the real Qt event loop (unlike QTest.qWait it releases the GIL for worker threads)."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_idle(win: MainWindow, timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while win.jobs and time.monotonic() < deadline:
        pump(100)


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    (WORK / "in").mkdir(parents=True)
    SHOTS.mkdir(parents=True)
    out_dir = WORK / "out"
    rename = {"sample.jpg": "photo.jpg", "sample.png": "logo.png", "sample.docx": "report.docx", "sample.pdf": "manual.pdf",
              "sample.xlsx": "budget.xlsx", "sample.mp4": "clip.mp4", "sample.csv": "people.csv", "sample.md": "notes.md"}
    names = list(rename.values())
    for src, dst in rename.items():
        shutil.copy(SAMPLES / src, WORK / "in" / dst)

    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Segoe UI", 9))
    apply_theme(app, "light")
    ui = UiSettings()
    win = MainWindow(Options(), ui)
    win.resize(1040, 720)
    win.show()
    pump(200)

    # --- add files --------------------------------------------------------------
    win.add_paths([str(WORK / "in" / n) for n in names] + [str(WORK / "in" / "photo.jpg")])  # duplicate on purpose
    pump(200)
    check(len(win.items) == len(names), f"{len(names)} files added, duplicate ignored ({len(win.items)})")
    targets = {it.path.name: it.row.target for it in win.items.values()}
    print("default targets:", targets)
    check(targets["report.docx"] == "pdf" and targets["photo.jpg"] == "pdf", "sensible default targets")

    # choose targets per row
    by_name = {it.path.name: it for it in win.items.values()}
    by_name["logo.png"].row.format_btn._picked("pdf")
    by_name["manual.pdf"].row.format_btn._picked("png")
    by_name["clip.mp4"].row.format_btn._picked("gif")
    by_name["people.csv"].row.format_btn._picked("json")
    by_name["notes.md"].row.format_btn._picked("docx")
    win.merge_check.setChecked(True)
    win.custom_radio.setChecked(True)
    win.dir_edit.setText(str(out_dir))
    win.grab().save(str(SHOTS / "1_files.png"))

    # format picker popup
    picker = FormatPicker(by_name["report.docx"].outputs, "pdf", win)
    picker.resize(470, 330)
    picker.move(win.mapToGlobal(QPoint(420, 260)))
    picker.show()
    pump(150)
    picker.grab().save(str(SHOTS / "2_picker.png"))
    picker.close()

    # --- convert --------------------------------------------------------------------
    win.start()
    pump(700)
    win.grab().save(str(SHOTS / "3_running.png"))
    wait_idle(win)
    pump(200)
    win.grab().save(str(SHOTS / "4_done.png"))
    states = {it.path.name: it.row.state for it in win.items.values()}
    print("states:", states)
    check(all(s == "done" for s in states.values()), "all rows finished as Done")
    produced = sorted(p.relative_to(out_dir).as_posix() for p in out_dir.rglob("*") if p.is_file())
    print("outputs:", produced)
    check("photo_combined.pdf" in produced, "two images merged into one PDF")
    check("photo.pdf" not in produced and "logo.pdf" not in produced, "merge did not also create single PDFs")
    check(any(p.startswith("manual_png/") for p in produced), "multi-page PDF -> PNG pages in a sub-folder")
    for expected in ("clip.gif", "people.json", "notes.docx", "report.pdf", "budget.pdf"):
        check(expected in produced, f"{expected} created")
    import pymupdf

    with pymupdf.open(str(out_dir / "photo_combined.pdf")) as d:
        check(d.page_count == 2, f"combined PDF has 2 pages ({d.page_count})")

    # --- convert again keeps both files (no overwrite) ---------------------------------
    by_name["people.csv"].row.format_btn._picked("xlsx")
    win.start()
    wait_idle(win)
    check((out_dir / "people.xlsx").exists(), "second run converted the changed row")
    win.retry_item(by_name["notes.md"].id)
    wait_idle(win)
    check((out_dir / "notes (1).docx").exists(), "re-converting keeps the old file and adds ' (1)'")

    # --- cancel a long job -------------------------------------------------------------
    from fileconverter.converters.media import ffmpeg_exe

    long_video = WORK / "in" / "long.mkv"
    subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=size=1280x720:rate=30:duration=120", "-c:v", "libx264", "-preset", "ultrafast", str(long_video)], check=True)
    win.clear_list()
    win.add_paths([str(long_video)])
    item = next(iter(win.items.values()))
    item.row.format_btn._picked("webm")
    win.start()
    pump(2500)
    check(item.row.state == "running", f"long job is running ({item.row.state})")
    win.grab().save(str(SHOTS / "5_progress.png"))
    win.cancel_all()
    wait_idle(win, 30)
    check(item.row.state == "cancelled", f"long job cancelled ({item.row.state})")
    check(not (out_dir / "long.webm").exists(), "no partial output left after cancel")

    # --- dark theme screenshot ------------------------------------------------------------
    win.clear_list()
    win.add_paths([str(WORK / "in" / n) for n in names[:5]])
    apply_theme(app, "dark")
    win._refresh_icons()
    pump(200)
    win.grab().save(str(SHOTS / "6_dark.png"))

    # --- dialogs --------------------------------------------------------------------------
    from fileconverter.gui.formats_dialog import FormatsDialog
    from fileconverter.gui.settings_dialog import SettingsDialog

    apply_theme(app, "light")
    dlg = SettingsDialog(Options(), ui, {"Microsoft Word": True, "Excel": True, "PowerPoint": True, "LibreOffice": False}, win)
    dlg.show()
    pump(150)
    dlg.grab().save(str(SHOTS / "7_settings.png"))
    check(dlg.result_options().image_quality == 90, "settings dialog round-trips options")
    dlg.close()
    fd = FormatsDialog(Options(), win)
    fd.show()
    pump(150)
    fd.grab().save(str(SHOTS / "8_formats.png"))
    fd.search.setText("heic")
    visible = sum(1 for r in range(fd.table.rowCount()) if not fd.table.isRowHidden(r))
    check(0 < visible < fd.table.rowCount(), f"formats filter works ({visible} rows for 'heic')")
    fd.close()

    win.close()
    from fileconverter.converters.office import shutdown_office

    shutdown_office()
    print(f"\n{'ALL GUI CHECKS PASSED' if not failures else f'{len(failures)} GUI CHECK(S) FAILED'}; screenshots in {SHOTS}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
