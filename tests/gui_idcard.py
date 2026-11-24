"""Drive the ID card dialog offscreen and save screenshots.  Usage: python tests/gui_idcard.py <work-dir>"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
WORK = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "tests" / "_gui_idcard").resolve()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ["FCT_DATA_DIR"] = str(WORK / "appdata")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

failures: list[str] = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        failures.append(msg)


def pump(ms=150):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    from test_idcard import draw_card, photo_of

    front = WORK / "front photo.jpg"
    back = WORK / "back photo.jpg"
    photo_of(draw_card("front"), [(520, 330), (1480, 410), (1430, 1020), (470, 950)], seed=1).save(front, quality=90)
    photo_of(draw_card("back"), [(640, 420), (1520, 300), (1590, 860), (700, 990)], seed=2).save(back, quality=90)

    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Segoe UI", 9))
    from fileconverter.gui.idcard_dialog import CornerEditor, IdCardDialog
    from fileconverter.gui.theme import apply_theme

    apply_theme(app, "light")
    dlg = IdCardDialog(None, str(WORK))
    dlg.show()
    pump()
    dlg.grab().save(str(WORK / "1_empty.png"))
    check(not dlg.save_btn.isEnabled(), "save disabled until a picture is added")

    dlg.front.load_path(front)
    dlg.back.load_path(back)
    pump(300)
    dlg.grab().save(str(WORK / "2_loaded.png"))
    check(dlg.front.card is not None and dlg.back.card is not None, "both sides loaded")
    check("found" in dlg.front.status.text() and "found" in dlg.back.status.text(), f"cards detected ({dlg.front.status.text()!r})")
    check(dlg.front.card.width > dlg.front.card.height, "card straightened to landscape")

    dlg.back.rotate(180)
    dlg.back.rotate(180)
    editor = CornerEditor(dlg.front.side.source(), dlg.front.auto_quad, dlg)
    editor.show()
    pump()
    editor.grab().save(str(WORK / "3_corners.png"))
    editor.close()

    out = dlg.save(WORK / "out" / "ID card copy.pdf")
    check(out is not None and out.exists(), "PDF saved")
    import pymupdf

    with pymupdf.open(str(out)) as doc:
        check(doc.page_count == 1 and len(doc[0].get_image_info()) == 2, "PDF has one page with two card pictures")

    dlg.output.setCurrentIndex(dlg.output.findData("jpg"))
    dlg.page_size.setCurrentIndex(dlg.page_size.findData("letter"))
    dlg.card_size.setCurrentIndex(dlg.card_size.findData("large"))
    pump(200)
    dlg.grab().save(str(WORK / "4_large_letter.png"))
    out = dlg.save(WORK / "out" / "ID card copy.jpg")
    from PIL import Image

    with Image.open(out) as im:
        check(im.size == (2550, 3300), f"JPG letter page at 300 dpi ({im.size})")

    dlg.auto.setChecked(False)
    pump()
    check("Whole picture" in dlg.front.status.text(), "auto-crop can be switched off")
    dlg.auto.setChecked(True)
    dlg.back.clear()
    pump()
    check(dlg.back.card is None and dlg.save_btn.isEnabled(), "back removed, front-only page still possible")

    apply_theme(app, "dark")
    dlg.front.load_path(front)
    dlg.back.load_path(back)
    pump(300)
    dlg.grab().save(str(WORK / "5_dark.png"))
    dlg.close()
    print("\n" + ("ALL ID CARD GUI CHECKS PASSED" if not failures else f"{len(failures)} CHECK(S) FAILED") + f"; screenshots in {WORK}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
