"""Drive Combine PDFs (main window button and dialog) offscreen and save screenshots.

Usage:  python tests/gui_combine.py <work-dir>
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
WORK = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "tests" / "_gui_combine").resolve()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ["FCT_DATA_DIR"] = str(WORK / "appdata")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

failures: list[str] = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        failures.append(msg)


def pump(ms=150):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_for(cond, ms=15000):
    waited = 0
    while not cond() and waited < ms:
        pump(50)
        waited += 50
    return cond()


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    (WORK / "in").mkdir(parents=True)
    from test_pdfmerge import make_pdf, texts, toc

    import pymupdf

    a = make_pdf(WORK / "in" / "1 Cover letter.pdf", "Cover")
    b = make_pdf(WORK / "in" / "2 Report.pdf", "R1", "R2", "R3", toc=[[1, "Results", 2]])
    c = make_pdf(WORK / "in" / "3 Appendix.pdf", "Appendix", password="pw12")
    photo = ROOT / "tests" / "samples" / "sample.png"

    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Segoe UI", 9))
    from fileconverter.core.options import Options
    from fileconverter.gui import combine_dialog as cd
    from fileconverter.gui.main_window import MainWindow
    from fileconverter.gui.theme import apply_theme
    from fileconverter.gui.ui_settings import UiSettings

    apply_theme(app, "light")
    win = MainWindow(Options(), UiSettings())
    win.resize(1040, 720)
    win.show()
    pump()
    check(win.mergepdf_btn.isVisible() and win.mergepdf_btn.text().strip() == "Combine PDFs", "header has a Combine PDFs button")
    check(not win.combine_hint.isVisible(), "no list hint while the list is empty")
    win.add_paths([str(a), str(photo)])
    pump()
    check(not win.combine_hint.isVisible(), "no hint with only one PDF")
    win.add_paths([str(b)])
    pump()
    check(win.combine_hint.isVisible(), "hint appears with two PDFs in the list")
    win.grab().save(str(WORK / "1_main_window.png"))
    win.resize(760, 540)
    pump()
    win.grab().save(str(WORK / "1b_main_window_narrow.png"))
    check(win.width() <= 800, f"main window still fits its minimum width ({win.width()} px)")
    check(win.mergepdf_btn.text() == "" and win.mergepdf_btn.accessibleName() == "Combine PDFs", "narrow window: header buttons show icons only")
    check(win.title_label.width() >= win.title_label.sizeHint().width(), "narrow window: the title is not cut off")
    win.resize(1040, 720)
    pump()
    check(win.mergepdf_btn.text().strip() == "Combine PDFs", "wide window: header buttons have their labels again")
    check(all(b.width() >= b.sizeHint().width() for b in win._header_buttons()), "wide window: no header label is cut off")

    # the dialog starts with the list's PDFs; the protected one asks for its password
    answers = iter([None, "wrong", "pw12"])
    asked = []

    def fake_password(self, name, retry):
        asked.append((name, retry))
        return next(answers)

    cd.CombinePdfDialog.ask_password = fake_password
    shown = []
    QMessageBox.information = staticmethod(lambda *args, **kw: shown.append(args[2] if len(args) > 2 else ""))
    dlg = cd.CombinePdfDialog(win, str(WORK), win._pdf_paths(), win.options)
    dlg.show()
    pump()
    check(dlg.paths() == [a, b], "starts with the PDFs from the main list, in list order")
    check(dlg.target_edit.text().endswith("1 Cover letter_combined.pdf"), f"suggests a name next to the first file ({dlg.target_edit.text()})")
    dlg.add_paths([str(c)])                      # cancelled at the password prompt
    check(dlg.list.count() == 2 and shown and "password-protected" in shown[-1], "a protected PDF is not added without its password")
    dlg.add_paths([str(c), str(photo)])          # wrong, then right password; the picture is refused
    check(asked == [(c.name, False), (c.name, False), (c.name, True)], f"password asked again after a wrong one ({asked})")
    check(dlg.list.count() == 3 and "unlocked" in dlg.list.item(2).text(), "the protected PDF is added once unlocked")
    check("sample.png (not a PDF)" in shown[-1], "pictures are not added")
    check("5 pages in total" in dlg.note.text(), f"page total shown ({dlg.note.text()})")
    dlg.grab().save(str(WORK / "2_dialog.png"))

    dlg.list.setCurrentRow(2)
    dlg.move_selected(-1)
    dlg.move_selected(-1)
    dlg.move_selected(-1)                        # already at the top: nothing happens
    check([p.name for p in dlg.paths()] == ["3 Appendix.pdf", "1 Cover letter.pdf", "2 Report.pdf"], "Move up reorders")
    check(dlg.target_edit.text().endswith("3 Appendix_combined.pdf"), "the suggested name follows the new first file")
    dlg.sort_by_name()
    check([p.name for p in dlg.paths()] == ["1 Cover letter.pdf", "2 Report.pdf", "3 Appendix.pdf"], "Sort by name")
    dlg.list.setCurrentRow(0)
    dlg.move_selected(1)
    check([p.name for p in dlg.paths()] == ["2 Report.pdf", "1 Cover letter.pdf", "3 Appendix.pdf"], "Move down reorders")
    check(dlg.combine_btn.text() == "Combine 3 PDFs" and dlg.combine_btn.isEnabled(), "Combine button counts the files")

    dlg.combine_or_cancel()
    check(wait_for(lambda: dlg.job is None and dlg.result_path is not None), "combined in the background")
    out = dlg.result_path
    check(out == WORK / "in" / "2 Report_combined.pdf", f"saved next to the first file ({out})")
    check(texts(out) == ["R1", "R2", "R3", "Cover", "Appendix"], "pages in the chosen order")
    check(toc(out) == [[1, "2 Report", 1], [2, "Results", 2], [1, "1 Cover letter", 4], [1, "3 Appendix", 5]], f"a bookmark per file ({toc(out)})")
    with pymupdf.open(str(out)) as doc:
        check(not doc.needs_pass, "the combined PDF has no password")
    check(dlg.open_btn.isVisible() and dlg.folder_btn.isVisible() and "Saved" in dlg.note.text(), "Open / Show in folder offered")
    check(dlg.target_edit.text().endswith("2 Report_combined (1).pdf"), "next suggestion does not overwrite the result")
    dlg.grab().save(str(WORK / "3_done.png"))

    # a chosen name; no bookmarks; Remove
    dlg.bookmarks.setChecked(False)
    dlg.list.setCurrentRow(2)
    dlg.remove_selected()
    dlg.target_edit.setText(str(WORK / "out" / "Chosen name"))
    dlg._target_edited("x")
    dlg.combine_or_cancel()
    check(wait_for(lambda: dlg.job is None and dlg.result_path is not None and dlg.result_path.parent.name == "out"), "second combine finished")
    check(dlg.result_path == WORK / "out" / "Chosen name.pdf" and texts(dlg.result_path) == ["R1", "R2", "R3", "Cover"], "saved under the chosen name, without the removed file")
    check(toc(dlg.result_path) == [[1, "Results", 2]], "without file bookmarks only the files' own bookmarks remain")

    # a source deleted after it was added
    gone = make_pdf(WORK / "in" / "temporary.pdf", "T")
    dlg.add_paths([str(gone)])
    gone.unlink()
    warned = []
    QMessageBox.warning = staticmethod(lambda *args, **kw: warned.append(args[2]))
    dlg.combine_or_cancel()
    check(dlg.job is None and warned and "no longer there" in warned[-1], "a file deleted meanwhile is reported, nothing runs")

    apply_theme(app, "dark")
    pump()
    dlg.grab().save(str(WORK / "4_dark.png"))
    dlg.close()
    win.close()
    print("\n" + ("ALL COMBINE GUI CHECKS PASSED" if not failures else f"{len(failures)} CHECK(S) FAILED") + f"; screenshots in {WORK}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
