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

    # ---- watermark -----------------------------------------------------------------------------
    import numpy as np
    from test_idcard import _assert_marked_only_on_cards, _card_boxes

    from fileconverter.gui import idcard_dialog as dlgmod

    apply_theme(app, "light")
    dlg.output.setCurrentIndex(dlg.output.findData("pdf"))
    dlg.page_size.setCurrentIndex(dlg.page_size.findData("a4"))
    dlg.card_size.setCurrentIndex(dlg.card_size.findData("actual"))
    pump(300)
    check(not dlg.wm_check.isChecked() and dlg.wm.spec() is None, "watermark is off by default")
    plain_pdf = dlg.save(WORK / "out" / "plain.pdf")
    off_look = dlg.front.preview.pixmap().toImage().copy()
    dlg.wm_check.setChecked(True)
    pump(300)
    spec = dlg.wm.spec()
    check(spec is not None and spec.label.startswith("For verification only · "), f"switching it on uses the default text ({spec and spec.label!r})")
    check(dlg.wm_summary.text().startswith("“For verification only"), f"the summary shows the text ({dlg.wm_summary.text()!r})")
    check(dlg.front.preview.pixmap().toImage() != off_look, "the card slot shows the picture with the watermark")
    dlg.grab().save(str(WORK / "6_watermark_on.png"))
    marked_pdf = dlg.save(WORK / "out" / "marked.pdf")

    def shot(path):
        with pymupdf.open(str(path)) as doc:
            pix = doc[0].get_pixmap(dpi=72)
            return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy()

    try:
        _assert_marked_only_on_cards(shot(plain_pdf), shot(marked_pdf), _card_boxes(dlg.front.card, dlg.back.card, dlg.layout_options(), 72))
        check(True, "saved PDF carries the mark on both cards and not on the blank page")
    except AssertionError as exc:
        check(False, f"saved PDF watermark: {exc}")

    pop = dlgmod.WatermarkDialog(dlg.wm, dlg.front.card, dlg)
    pop.show()
    pump(250)
    pop.grab().save(str(WORK / "7_watermark_dialog.png"))
    pop.text.setCurrentText("For rental at Maple Court only")
    pop.add_date.setChecked(False)
    pop.strength.setCurrentIndex(pop.strength.findData("strong"))
    pop.color.setCurrentIndex(pop.color.findData("blue"))
    pump(200)
    got = pop.result_prefs()
    check((got.text, got.add_date, got.strength, got.color) == ("For rental at Maple Court only", False, "strong", "blue") and pop.ok.isEnabled(),
          "the popup reports the chosen options")
    pop.grab().save(str(WORK / "8_watermark_dialog_blue.png"))
    pop.text.setCurrentText("")
    pump(150)
    check(not pop.ok.isEnabled() and "Type the text" in pop.warning.text(), "the popup refuses an empty watermark")
    pop.close()

    original_exec = dlgmod.WatermarkDialog.exec

    def accept_blue(self):
        self.text.setCurrentText("For Maple Court tenancy only")
        self.add_date.setChecked(False)
        self.strength.setCurrentIndex(self.strength.findData("strong"))
        self.color.setCurrentIndex(self.color.findData("blue"))
        return 1

    dlgmod.WatermarkDialog.exec = accept_blue
    dlg.wm_check.setChecked(False)
    pump(150)
    dlg.edit_watermark()
    pump(300)
    dlgmod.WatermarkDialog.exec = original_exec
    check(dlg.wm_check.isChecked() and dlg.wm.spec() is not None and dlg.wm.spec().label == "For Maple Court tenancy only"
          and (dlg.wm.strength, dlg.wm.color) == ("strong", "blue"), "Customize… applies the choices and switches the watermark on")
    dlg.grab().save(str(WORK / "9_watermark_blue.png"))

    dlg.wm.text, dlg.wm.add_date = "", False
    dlg._wm_changed()
    pump(250)
    refused = WORK / "out" / "refused.pdf"
    check(not dlg.save_btn.isEnabled() and "nothing to print" in dlg.note.text() and dlg.save(refused) is None and not refused.exists(),
          "nothing to print: Save is locked and no unmarked copy is written")
    dlg.grab().save(str(WORK / "10_watermark_empty.png"))

    dlg.wm.text, dlg.wm.add_date = "For Maple Court tenancy only", True
    dlg._wm_changed()
    dlg.close()                                                   # remembers the choices
    again = dlgmod.IdCardDialog(None, str(WORK))
    check(again.wm.enabled and again.wm_check.isChecked() and again.wm.text == "For Maple Court tenancy only" and again.wm.color == "blue",
          "the watermark choices are remembered next time")
    again.close()
    (Path(os.environ["FCT_DATA_DIR"]) / "idcard.json").write_text("{not json", encoding="utf-8")
    check(dlgmod.WatermarkPrefs.load() == dlgmod.WatermarkPrefs(), "a damaged settings file falls back to the defaults")
    dlg.close()
    print("\n" + ("ALL ID CARD GUI CHECKS PASSED" if not failures else f"{len(failures)} CHECK(S) FAILED") + f"; screenshots in {WORK}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
