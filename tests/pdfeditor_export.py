"""File types of the PDF Editor: opening Word / Excel / CSV / PowerPoint ... and exporting to them.

Usage:  python tests/pdfeditor_export.py <work-dir>
Runs the real editor window offscreen. Every result is re-read with an independent library
(python-docx, openpyxl, csv, python-pptx, Pillow, zipfile, PyMuPDF), never with the code that wrote it.
"""

from __future__ import annotations

import csv
import os
import shutil
import sys
import time
import traceback
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "tests" / "_export_work").resolve()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ["FCT_DATA_DIR"] = str(WORK / "appdata")

sys.path.insert(0, str(ROOT / "tests"))
from PySide6.QtCore import QEventLoop, QPointF, QTimer  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMenu, QMessageBox  # noqa: E402

failures: list[str] = []
problems: list[str] = []          # unhandled exceptions raised anywhere in the interface
dialogs: list[str] = []           # message boxes the code under test tried to show
announcements: list[dict] = []    # the "Exported to ..." boxes


def check(cond: bool, msg: str) -> None:
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        failures.append(msg)


def pump(ms: int = 50) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def pdf_text(window) -> str:
    import pymupdf

    doc = pymupdf.open("pdf", window.editor.flattened_bytes())
    try:
        return "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()


def make_report_pdf(path: Path) -> None:
    """Two pages: a headline, a drawn 4x3 table and, on page 2, a second small table."""
    import pymupdf

    d = pymupdf.open()
    page = d.new_page()
    page.insert_text((72, 80), "Quarterly report", fontsize=20)
    page.insert_text((72, 110), "Prepared for the board of directors", fontsize=11)
    rows = [("Region", "Q1", "Q2"), ("North", "120", "135"), ("South", "98", "110"), ("West", "75", "80")]
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            x, y = 72 + c * 120, 160 + r * 24
            page.draw_rect(pymupdf.Rect(x, y - 15, x + 120, y + 9), color=(0, 0, 0), width=0.7)
            page.insert_text((x + 6, y), cell, fontsize=11)
    page2 = d.new_page()
    page2.insert_text((72, 100), "Second page text", fontsize=14)
    rows2 = [("Item", "Cost"), ("Pens", "12"), ("Ink", "40")]
    for r, row in enumerate(rows2):
        for c, cell in enumerate(row):
            x, y = 72 + c * 120, 160 + r * 24
            page2.draw_rect(pymupdf.Rect(x, y - 15, x + 120, y + 9), color=(0, 0, 0), width=0.7)
            page2.insert_text((x + 6, y), cell, fontsize=11)
    d.save(str(path))
    d.close()


def make_fixtures(folder: Path) -> dict[str, tuple[Path, list[str]]]:
    """One small file per input type, with the strings that must show up after opening it."""
    import docx
    import openpyxl
    from pptx import Presentation

    folder.mkdir(parents=True, exist_ok=True)
    out: dict[str, tuple[Path, list[str]]] = {}

    d = docx.Document()
    d.add_heading("Annual Budget", 1)
    d.add_paragraph("Prepared by the finance team")
    t = d.add_table(rows=3, cols=3)
    t.style = "Table Grid"
    for r in range(3):
        for c in range(3):
            t.cell(r, c).text = f"cell{r}{c}"
    d.save(str(folder / "budget.docx"))
    out["docx"] = (folder / "budget.docx", ["Annual Budget", "Prepared by the finance team", "cell11"])

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Scores"
    ws.append(["Name", "Score"])
    ws.append(["Alice", 90])
    ws.append(["Bob", 85])
    wb.save(str(folder / "scores.xlsx"))
    out["xlsx"] = (folder / "scores.xlsx", ["Alice", "Bob", "85"])

    (folder / "people.csv").write_text("Name,City\nAlice,Seoul\n김민준,부산\n", encoding="utf-8-sig")
    out["csv"] = (folder / "people.csv", ["Alice", "Seoul", "김민준"])
    (folder / "people.tsv").write_text("Name\tCity\nCarol\tBusan\n", encoding="utf-8")
    out["tsv"] = (folder / "people.tsv", ["Carol", "Busan"])

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Launch Plan"
    prs.save(str(folder / "deck.pptx"))
    out["pptx"] = (folder / "deck.pptx", ["Launch Plan"])

    (folder / "notes.txt").write_text("Plain notes about the trip\nSecond note\n", encoding="utf-8")
    out["txt"] = (folder / "notes.txt", ["Plain notes about the trip", "Second note"])
    (folder / "readme.md").write_text("# Project Readme\n\nSome **bold** words.\n", encoding="utf-8")
    out["md"] = (folder / "readme.md", ["Project Readme", "bold"])
    (folder / "page.html").write_text("<html><body><h1>Web Heading</h1><p>Paragraph text</p></body></html>", encoding="utf-8")
    out["html"] = (folder / "page.html", ["Web Heading", "Paragraph text"])
    (folder / "data.json").write_text('{"alpha": 1, "beta": "two"}', encoding="utf-8")
    out["json"] = (folder / "data.json", ["alpha", "beta"])
    return out


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    (WORK / "shots").mkdir(parents=True)
    import pymupdf
    from PIL import Image

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except Exception:  # noqa: BLE001
        pass

    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Segoe UI", 9))
    from fileconverter.gui.theme import apply_theme

    apply_theme(app, "light")
    sys.excepthook = lambda kind, value, tb: problems.append("".join(traceback.format_exception(kind, value, tb)))

    import pdfeditor_flow as T  # mouse / keyboard helpers (same offscreen environment)
    from fileconverter.pdfeditor import filetypes
    from fileconverter.pdfeditor import textlayout as tl
    from fileconverter.pdfeditor.dialogs import ExportDialog
    from fileconverter.pdfeditor.window import PdfEditorWindow

    # ---------------------------------------------------------------- pure helpers
    cpr = filetypes.clean_page_range
    for text, pages, want in [("", 10, ""), ("1-3, 5", 10, "1-3,5"), ("5", 10, "5"), ("2-", 10, "2-10"), ("-3", 10, "1-3"),
                              (" 2 - 4 ", 10, "2-4"), ("1-99", 10, "1-10"), ("3-3", 10, "3"), ("0", 10, None), ("3-1", 10, None),
                              ("abc", 10, None), ("5 7", 10, None), ("11", 10, None), (",,", 10, None), ("1,,2", 10, None), ("-", 10, None)]:
        check(cpr(text, pages) == want, f"page range {text!r} -> {want!r}")

    formats = {f.key: f for f in filetypes.export_formats()}
    for key in ("docx", "xlsx", "csv", "pptx", "txt", "html", "md", "rtf", "odt", "epub", "png", "jpg", "tiff", "webp", "gif", "bmp", "svg"):
        check(key in formats, f"export type offered: {key}")
    fp = filetypes.format_for_path
    check(fp("x.docx").key == "docx" and fp("x.DOCX").key == "docx", "typed .docx -> Word")
    check(fp("x.pdf", "Word document (*.docx)").key == "docx", "selected Word type decides even if the name still ends in .pdf")
    check(fp("x.pdf", "PDF files (*.pdf)") is None and fp("x.pdf") is None, "PDF filter / no filter + .pdf -> PDF")
    check(fp("x.xlsx", "PDF files (*.pdf)").key == "xlsx", "typed .xlsx beats the default PDF filter")
    check(fp("x", filetypes.file_filter(formats["csv"])).key == "csv", "no extension -> the selected filter decides")
    check(fp("x.jpeg").key == "jpg" and fp("x.htm").key == "html" and fp("x.tif").key == "tiff", "extension aliases are understood")
    check(fp("x.weird") is None and fp("x") is None, "unknown type -> PDF")
    we = filetypes.with_extension
    check(we("a/report", formats["docx"]).name == "report.docx", "extension added")
    check(we("a/report.docx", formats["docx"]).name == "report.docx", "extension not doubled")
    check(we("a/report.v2", formats["docx"]).name == "report.v2.docx", "other dots kept")
    check(we("a/budget.pdf", formats["docx"]).name == "budget.docx", "a leftover .pdf is replaced")
    check(we("a/pic.jpeg", formats["jpg"]).name == "pic.jpeg", "alias extension kept")
    flt = filetypes.open_filter()
    for ext in ("pdf", "docx", "doc", "xlsx", "xls", "csv", "tsv", "pptx", "ppt", "txt", "md", "html", "json", "png", "jpg", "epub"):
        check(f"*.{ext}" in flt, f"Open dialog lists *.{ext}")
    check(flt.startswith("All supported files") and flt.endswith("All files (*.*)"), "Open dialog: all supported files first, all files last")

    # ---------------------------------------------------------------- the window, with its message boxes recorded
    def record(kind):
        def fn(parent, title, text, *a, **k):
            dialogs.append(f"{kind}: {text}")
            return QMessageBox.Ok
        return staticmethod(fn)

    for kind in ("warning", "information", "critical", "question"):
        setattr(QMessageBox, kind, record(kind))

    def fake_exec(self):
        announcements.append({"text": self.text(), "info": self.informativeText(), "buttons": [b.text() for b in self.buttons()]})
        return 0

    QMessageBox.exec = fake_exec
    opened_urls: list[str] = []
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl = staticmethod(lambda url: opened_urls.append(url.toLocalFile()) or True)

    win = PdfEditorWindow()
    win.resize(1280, 900)
    win.show()
    pump(100)
    shots = WORK / "shots"
    win.grab().save(str(shots / "0_start.png"))
    check(not win.export_btn.isEnabled() and not win.export_menu.menuAction().isEnabled(), "Export is disabled until a document is open")

    # ---------------------------------------------------------------- opening other file types
    fixtures = make_fixtures(WORK / "inputs")
    for kind, (path, needles) in fixtures.items():
        t0 = time.time()
        ok = win.open_file(str(path), ask=False)
        text = pdf_text(win) if ok and win.editor else ""
        missing = [n for n in needles if n not in text]
        check(ok and not missing, f"open {path.name} as PDF ({time.time() - t0:.1f}s)" + (f" — missing {missing}" if missing else ""))
        if win.editor:
            win.editor.stack.setClean()

    # ---------------------------------------------------------------- export every type
    src = WORK / "report.pdf"
    make_report_pdf(src)
    check(win.open_file(str(src), ask=False), "report PDF opens")
    ed = win.editor
    pm = ed.doc.pages[0]
    ed.add_objects(pm, [tl.new_text_object(72, 300, "Arial", 14, "#C00000", False, False, False, 0, text="Added in the editor")],
                   text="Add text")
    out = WORK / "out"
    opts = filetypes.export_options(dpi=100)

    def export(key: str, name: str | None = None, options=None) -> Path:
        dest = out / (name or f"report.{formats[key].ext}")
        t0 = time.time()
        ok = win.export_to(dest, key, options or opts, announce=False)
        check(ok, f"export {key} ({time.time() - t0:.1f}s)")
        return dest

    d = export("docx")
    import docx

    document = docx.Document(str(d))
    body = "\n".join(p.text for p in document.paragraphs) + "\n" + "\n".join(c.text for t in document.tables for r in t.rows for c in r.cells)
    check("Quarterly report" in body and "Added in the editor" in body, "docx: text of the page and the added text")
    check("North" in body and "Region" in body, "docx: table content")

    d = export("doc")
    check(d.read_bytes()[:8] == bytes.fromhex("D0CF11E0A1B11AE1"), "doc: a real Word 97-2003 file")
    d = export("odt")
    with zipfile.ZipFile(d) as z:
        check("Quarterly report" in z.read("content.xml").decode("utf-8", "replace"), "odt: text inside content.xml")
    d = export("rtf")
    raw = d.read_bytes()
    check(raw.startswith(b"{\\rtf") and b"Quarterly" in raw, "rtf: RTF header and text")
    d = export("txt")
    txt = d.read_text(encoding="utf-8", errors="replace")
    check("Quarterly report" in txt and "Second page text" in txt and "Added in the editor" in txt, "txt: text of both pages and the added text")
    d = export("html")
    check("Quarterly report" in d.read_text(encoding="utf-8", errors="replace"), "html: text")
    d = export("md")
    check("Quarterly report" in d.read_text(encoding="utf-8", errors="replace"), "md: text")
    d = export("epub")
    with zipfile.ZipFile(d) as z:
        joined = " ".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith((".xhtml", ".html")))
    check("Quarterly" in joined, "epub: text in the e-book pages")
    d = export("xps")
    xps = pymupdf.open(str(d))
    check(xps.page_count >= 1 and "Quarterly" in xps[0].get_text(), "xps: opens, has the text")
    xps.close()

    d = export("xlsx")
    import openpyxl

    wb = openpyxl.load_workbook(str(d))
    sheet = wb[wb.sheetnames[0]]
    first_col = [sheet.cell(r, 1).value for r in range(1, sheet.max_row + 1)]
    check(wb.sheetnames[:2] == ["Page 1", "Page 2"] and first_col[:2] == ["Region", "North"], f"xlsx: one sheet per table {wb.sheetnames}")
    check(sheet["B2"].value == 120 and sheet["C4"].value == 80, "xlsx: numbers are real numbers")
    wb.close()
    d = export("csv", "tables.csv")
    folder = out / "tables_csv"
    csv_files = sorted(folder.glob("*.csv"))
    check(len(csv_files) == 2 and not d.exists(), f"csv: two tables -> a folder with two files ({[f.name for f in csv_files]})")
    with open(csv_files[0], newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    check(rows[0] == ["Region", "Q1", "Q2"] and rows[1] == ["North", "120", "135"], "csv: the first table, comma separated")
    d = export("csv", "firsttable.csv", filetypes.export_options(all_tables=False, delimiter=";"))
    with open(d, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh, delimiter=";"))
    check(rows[0] == ["Region", "Q1", "Q2"], "csv: first table only, semicolon separated")
    check(not list(out.glob("firsttable_csv*")), "csv: one table -> a single file, no folder")

    d = export("pptx")
    from pptx import Presentation

    check(len(Presentation(str(d)).slides) == 2, "pptx: one slide per page")

    for key in ("png", "jpg", "webp", "gif", "bmp", "heic", "avif"):
        d = export(key, f"pics_{key}.{formats[key].ext}")
        folder = out / f"pics_{key}_{formats[key].ext}"
        files = sorted(folder.glob("*.*"))
        sizes = []
        for f in files:
            with Image.open(f) as im:
                sizes.append(im.size)
        check(len(files) == 2 and all(abs(s[0] - 827) <= 2 for s in sizes), f"{key}: one picture per page at 100 dpi {sizes[:1]}")
    d = export("tiff", "pics.tiff")
    with Image.open(d) as im:
        check(getattr(im, "n_frames", 1) == 2, "tiff: one file with two frames")
    export("svg", "pics.svg")
    svgs = sorted((out / "pics_svg").glob("*.svg"))
    import xml.etree.ElementTree as ET

    check(len(svgs) == 2 and all(ET.parse(f).getroot().tag.endswith("svg") for f in svgs), "svg: two valid drawings")

    # ---------------------------------------------------------------- options
    d = export("png", "one.png", filetypes.export_options(pages="2", dpi=200))
    with Image.open(d) as im:
        check(abs(im.size[0] - 1654) <= 2, f"png: a single page goes to exactly the chosen file, 200 dpi {im.size}")
    d = export("txt", "page2.txt", filetypes.export_options(pages="2"))
    t2 = d.read_text(encoding="utf-8", errors="replace")
    check("Second page text" in t2 and "Quarterly report" not in t2, "pages option: only page 2")
    d = export("txt", "page1.txt", filetypes.export_options(pages="1"))
    t1 = d.read_text(encoding="utf-8", errors="replace")
    check("Quarterly report" in t1 and "Second page text" not in t1, "pages option: only page 1")

    # exporting again replaces a single file, a second batch of pictures never overwrites the first
    before = (out / "page1.txt").stat().st_mtime_ns
    ed.add_objects(pm, [tl.new_text_object(72, 340, "Arial", 14, "#0000C0", False, False, False, 0, text="Second edit")], text="Add text")
    export("txt", "page1.txt", filetypes.export_options(pages="1"))
    again = (out / "page1.txt").read_text(encoding="utf-8", errors="replace")
    check("Second edit" in again and (out / "page1.txt").stat().st_mtime_ns != before, "exporting again replaces the file with the new state")
    check(not list(out.glob("*.part")), "no half-written .part files left")
    export("png", "pics_png.png")
    check((out / "pics_png_png (1)").is_dir() and len(list((out / "pics_png_png").glob("*.png"))) == 2, "second picture export gets its own folder")

    # the open document is untouched by exporting
    check(not ed.stack.isClean() and ed.doc.path is not None and ed.doc.path == src, "exporting does not change or save the document")
    check(not any(p.name.startswith("pdfedit_export_") for p in Path(os.environ.get("TEMP", ".")).glob("pdfedit_export_*")),
          "temporary export folders are cleaned up")

    # exporting while a text box is still open takes the text typed so far along
    page_item = win.view.ordered[0]
    line = next(item for item in ed.doc.page_info(pm).lines if "Prepared" in item.text)
    middle = QPointF((line.bbox[0] + line.bbox[2]) / 2, (line.bbox[1] + line.bbox[3]) / 2)
    ed.set_tool("edit")
    ed.edit_existing_line(page_item, line, page_item.content.mapToScene(middle))
    check(ed.editing_item is not None, "a text line is open for editing")
    T.type_text(win.view, "LIVE")
    pump(300)
    live = out / "live.txt"
    check(win.export_to(live, "txt", opts, announce=False), "export while a text box is open")
    check("LIVE" in live.read_text(encoding="utf-8", errors="replace"), "the text typed so far is in the export")
    ed.finish_text_edit()
    ed.set_tool("select")

    # ---------------------------------------------------------------- failures are reported, not raised
    dialogs.clear()
    blocked = out / "blocked.docx"
    blocked.mkdir()
    check(not win.export_to(blocked, "docx", opts, announce=False) and dialogs and dialogs[0].startswith("warning"),
          "destination that cannot be replaced -> a warning, no crash")
    check(not list(out.glob("*.part")) and not list(blocked.iterdir()), "failed export leaves nothing behind")
    dialogs.clear()
    locked = out / "locked.txt"
    locked.write_text("old", encoding="utf-8")
    with open(locked, "r+b"):  # a program that has the file open
        refused = not win.export_to(locked, "txt", opts, announce=False)
    check(refused and bool(dialogs) and "Access denied" in dialogs[0], "file open elsewhere -> friendly warning")
    check(locked.read_text(encoding="utf-8") == "old" and not list(out.glob("*.part")), "the old file is untouched")
    dialogs.clear()

    # a job that fails, and one that is cancelled
    from fileconverter.core.errors import ConversionCancelled

    def failing(report, cancel):
        raise ValueError("boom")

    def cancelled(report, cancel):
        raise ConversionCancelled()

    check(win._run_job("x", failing, "It failed.") is None and dialogs and "boom" in dialogs[0], "failing job -> message with the reason")
    dialogs.clear()
    check(win._run_job("x", cancelled, "It failed.") is None and not dialogs, "cancelled job -> silent")
    check(win._run_job("x", lambda report, cancel: (report(0.5, "half"), 42)[1], "no") == 42 and not win._busy, "job result returned, busy flag cleared")
    win._busy = True
    check(not win.export_to(out / "busy.txt", "txt", opts, announce=False) and not win.open_file(str(src), ask=False), "busy: no second job starts")
    win._busy = False

    # ---------------------------------------------------------------- the dialog
    dlg = ExportDialog(filetypes.export_formats(), "csv", page_count=12, current_page=5, dpi=300)
    check(dlg.current_format().key == "csv" and not dlg.delimiter.isHidden() and not dlg.tables.isHidden() and dlg.dpi.isHidden(),
          "dialog: CSV shows separator and table options, no picture quality")
    dlg.type_box.setCurrentIndex(dlg.type_box.findData("png"))
    check(not dlg.dpi.isHidden() and dlg.delimiter.isHidden() and dlg.dpi.currentData() == 300, "dialog: pictures show the quality, remembered 300 dpi")
    dlg.type_box.setCurrentIndex(dlg.type_box.findData("docx"))
    check(dlg.dpi.isHidden() and dlg.delimiter.isHidden() and dlg.hint.text() != "", "dialog: Word shows neither, shows a description")
    headings = [dlg.type_box.itemText(i) for i in range(dlg.type_box.count()) if not dlg.type_box.itemData(i)]
    check(headings == ["Documents", "Spreadsheets", "Presentations", "Pictures"], f"dialog: grouped list {headings}")
    check(dlg.choice()["pages"] == "" and dlg.ok_button.isEnabled(), "dialog: all pages by default")
    dlg.this_page.setChecked(True)
    check(dlg.choice()["pages"] == "5", "dialog: current page")
    dlg.some_pages.setChecked(True)
    check(not dlg.ok_button.isEnabled(), "dialog: empty custom range blocks Export")
    dlg.range_edit.setText("2-4, 9")
    check(dlg.ok_button.isEnabled() and dlg.choice()["pages"] == "2-4,9" and dlg.range_error.text() == "", "dialog: valid custom range")
    dlg.range_edit.setText("30")
    check(not dlg.ok_button.isEnabled() and "12" in dlg.range_error.text(), "dialog: page beyond the end is explained")
    dlg.accept()
    check(dlg.result() != QDialog.Accepted, "dialog: Enter on an invalid range does not close it")
    dlg.show()
    pump(100)
    dlg.type_box.setCurrentIndex(dlg.type_box.findData("jpg"))
    pump(50)
    dlg.grab().save(str(shots / "export_dialog.png"))
    dlg.close()

    # ---------------------------------------------------------------- menus, toolbar, Save As
    menu = QMenu()
    win._fill_export_menu(menu)
    top_titles = [a.text() for a in menu.actions() if not a.isSeparator() and not a.menu()]
    picture_menu = next(a.menu() for a in menu.actions() if a.menu())
    check("Word document (.docx)" in top_titles and "Excel workbook (.xlsx)" in top_titles
          and any("CSV" in t for t in top_titles) and any("PowerPoint" in t for t in top_titles), "Export menu lists Word, Excel, CSV, PowerPoint")
    check(len(picture_menu.actions()) == sum(1 for f in formats.values() if f.is_picture), "Export menu: pictures in a submenu")
    win.export_menu.aboutToShow.emit()
    win.export_btn.menu().aboutToShow.emit()
    check("Word document (.docx)" in [a.text() for a in win.export_menu.actions()]
          and "Excel workbook (.xlsx)" in [a.text() for a in win.export_btn.menu().actions()],
          "File menu and toolbar arrow fill their lists of types when opened")
    check(win.export_btn.isEnabled() and win.export_menu.menuAction().isEnabled() and win.a_export.isEnabled(), "Export enabled with a document")
    check(win.a_export.shortcut().toString() == "Ctrl+Shift+E", "Export shortcut Ctrl+Shift+E")

    chosen = {}

    def fake_dialog_exec(self):
        chosen["key"] = self.current_format().key
        chosen["pages"] = self.choice()["pages"]
        return QDialog.Accepted

    ExportDialog.exec = fake_dialog_exec
    saved_to = {}
    save_calls: list[tuple] = []

    def fake_save_name(*a, **k):
        save_calls.append(a)
        return (saved_to["next"], "") if "next" in saved_to else ("", "")

    QFileDialog.getSaveFileName = staticmethod(fake_save_name)
    for action in menu.actions():
        if action.text() == "Word document (.docx)":
            saved_to["next"] = str(out / "from_menu")
            announcements.clear()
            action.trigger()
            pump(50)
    check(chosen.get("key") == "docx" and (out / "from_menu.docx").is_file(), "Export menu entry -> dialog preselects Word -> file saved with .docx added")
    last = announcements[-1] if announcements else {}
    check(last.get("text", "").startswith("Exported to:") and set(last.get("buttons", [])) == {"Open", "Show in folder", "Close"},
          f"result box: Exported to ... with Open / Show in folder / Close {last.get('buttons')} {last.get('text', '')[:30]!r}")
    announcements.clear()
    saved_to["next"] = str(out / "pics_from_dialog.png")
    win.export_dialog("png")
    check(announcements and "Exported 2 files to the folder" in announcements[-1]["text"], "several pictures: reported as a folder")
    # clicking the buttons of the result box
    announcements.clear()
    saved_to["next"] = str(out / "click.txt")
    orig = fake_exec

    def clicking(self, which="Open"):
        for b in self.buttons():
            if b.text() == which:
                b.click()
        announcements.append({"text": self.text(), "info": self.informativeText(), "buttons": [b.text() for b in self.buttons()]})
        return 0

    QMessageBox.exec = lambda self: clicking(self, "Open")
    opened_urls.clear()
    win.export_dialog("txt")
    check([Path(u) for u in opened_urls] == [out / "click.txt"], "result box: Open opens the file")
    QMessageBox.exec = orig

    # Save As: other types export a copy, PDF still saves
    ExportDialog.exec = lambda self: QDialog.Accepted
    clean_before = ed.stack.isClean()
    saved_to["next"] = str(out / "saveas_word.docx")
    check(win.save_as() is False and (out / "saveas_word.docx").is_file(), "Save As -> Word document exports a copy")
    save_filters = save_calls[-1][3]
    check(save_filters.startswith("PDF files (*.pdf);;") and "Word document (*.docx)" in save_filters
          and "Excel workbook (*.xlsx)" in save_filters and "CSV (comma-separated values) (*.csv)" in save_filters,
          "Save As lists PDF first, then Word, Excel, CSV and the other types")
    check(ed.stack.isClean() == clean_before and ed.doc.path == src, "Save As to another type leaves the PDF and its changes alone")
    saved_to["next"] = str(out / "saveas_excel.xlsx")
    win.save_as()
    check((out / "saveas_excel.xlsx").is_file(), "Save As -> typed .xlsx exports Excel")
    saved_to["next"] = str(out / "saveas_pdf.pdf")
    check(win.save_as() is True and pymupdf.open(str(out / "saveas_pdf.pdf")).page_count == 2, "Save As -> PDF still saves the PDF")
    saved_to["next"] = str(out / "saveas_noext")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (saved_to["next"], filetypes.file_filter(formats["csv"])))
    win.save_as()
    check(any((out / n).exists() for n in ("saveas_noext.csv", "saveas_noext_csv")), "Save As: no extension -> the selected type decides")
    saved_to["next"] = str(out / "saveas_pdfname.pdf")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (saved_to["next"], filetypes.file_filter(formats["docx"])))
    check(win.save_as() is False and (out / "saveas_pdfname.docx").is_file() and not (out / "saveas_pdfname.pdf").exists(),
          "Save As: Word chosen in the list while the name still ends in .pdf -> a .docx, not a PDF")
    win.grab().save(str(shots / "1_report_open.png"))

    # the Open dialog groups the file types, and a CSV picked there opens
    open_calls: list[tuple] = []
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (open_calls.append(a) or str(fixtures["csv"][0]), ""))
    win.editor.stack.setClean()
    win.open_dialog()
    open_filters = open_calls[-1][3] if open_calls else ""
    check("Excel spreadsheets and CSV files (" in open_filters and "Word, text and web documents (" in open_filters
          and "PowerPoint presentations (" in open_filters, "Open dialog: file types grouped")
    check("Alice" in pdf_text(win), "Open dialog -> CSV opened in the editor")

    # ---------------------------------------------------------------- round trip: edit -> export Word -> open it again
    check(win.open_file(str(out / "report.docx"), ask=False), "exported Word file opens in the editor again")
    again = pdf_text(win)
    check("Quarterly report" in again and "Added in the editor" in again, "round trip: the edited text survived PDF -> Word -> PDF")
    win.editor.stack.setClean()

    check(not problems, "no unhandled exceptions anywhere" + (": " + problems[0].strip().splitlines()[-1] if problems else ""))
    win.editor.stack.setClean()
    win.close()
    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    for f in failures:
        print("  -", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())  # a normal exit lets the Office helper process shut down cleanly (os._exit would orphan it)
