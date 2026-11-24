"""Built-in self-check: ``PDFEditor.exe --selftest <folder>``.

Edits and saves PDFs through the real editor code (text, Korean text, pictures, shapes, page
operations, page numbers, watermark, printing, exporting to Word / Excel / CSV / PowerPoint / text /
pictures, opening Word / Excel / CSV files) and re-reads the results with an independent reader. build.ps1 runs it against the packaged program to prove that it
works end to end; the report is written to ``<folder>/selftest.txt``.
"""

from __future__ import annotations

import io
import sys
import traceback
from pathlib import Path


def run(window, out_dir: Path) -> int:
    """Run the checks against an open PdfEditorWindow. Returns 0 when everything passed."""
    import pymupdf
    from PIL import Image
    from PySide6.QtCore import QEventLoop, QPointF, QTimer
    from PySide6.QtPrintSupport import QPrinter
    from PySide6.QtWidgets import QMessageBox

    from . import textlayout as tl
    from .model import EditObject, Removal
    from .pdfdoc import removal_rect_for_line

    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / "selftest.txt"
    lines: list[str] = []
    failures: list[str] = []
    problems: list[str] = []
    previous_hook = sys.excepthook
    sys.excepthook = lambda kind, value, tb: problems.append("".join(traceback.format_exception(kind, value, tb)))

    def wait(ms: int) -> None:
        """Let the interface run (timers, painting) for a while, like a person looking at the screen."""
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def pdf_text(win) -> str:
        doc = pymupdf.open("pdf", win.editor.flattened_bytes())
        try:
            return "\n".join(page.get_text() for page in doc)
        finally:
            doc.close()

    def check(ok: bool, msg: str) -> None:
        lines.append(("PASS " if ok else "FAIL ") + msg)
        if not ok:
            failures.append(msg)
        report.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def blocked(*args, **_kwargs):
        check(False, f"unexpected dialog: {' | '.join(str(a) for a in args[1:3])}")
        return QMessageBox.Ok

    for name in ("warning", "information", "critical", "question"):
        setattr(QMessageBox, name, staticmethod(blocked))

    try:
        src = out_dir / "selftest_in.pdf"
        d = pymupdf.open()
        page = d.new_page()
        page.insert_text((72, 100), "Hello frozen world", fontsize=16)
        page.insert_text((72, 140), "Second line of text", fontsize=12)
        d.save(str(src))
        d.close()

        check(window.open_file(str(src), ask=False), "PDF opens in the editor")
        ed = window.editor
        pm = ed.doc.pages[0]

        # edit an existing line (same path the Edit tool uses)
        line = next(item for item in ed.doc.page_info(pm).lines if "Hello" in item.text)
        obj = tl.object_from_line(line)
        obj.runs[0][0]["t"] = "Hello edited world"
        ed.add_objects(pm, [obj], [Removal("text", removal_rect_for_line(line), owner=obj.id)], "Edit text")
        # new text (with Korean), a picture and a rectangle
        ed.add_objects(pm, [tl.new_text_object(72, 220, "Arial", 18, "#C00000", True, False, False, 0,
                                               text="New text 안녕하세요")], text="Add text")
        buf = io.BytesIO()
        Image.new("RGB", (160, 100), (0, 120, 220)).save(buf, "PNG")
        key = ed.doc.add_image(buf.getvalue())
        ed.add_objects(pm, [EditObject(kind="image", rect=(300, 200, 460, 300), image_key=key)], text="Add picture")
        ed.add_objects(pm, [EditObject(kind="rect", rect=(72, 300, 200, 360), color="#2563EB", width=2.0)], text="Add rectangle")
        ed.duplicate_pages([pm.id])
        ed.add_page_numbers({"position": 0, "format": "Page {n} of {total}", "start": 1, "font": "Arial", "size": 10,
                             "color": "#333333", "margin_mm": 12, "skip_first": False})
        ed.add_watermark({"text": "DRAFT", "font": "Arial", "size": 72, "color": "#9CA3AF", "opacity": 0.3,
                          "angle": 45, "bold": True})

        out_pdf = out_dir / "selftest_out.pdf"
        ed.save(out_pdf)
        result = pymupdf.open(str(out_pdf))
        text = result[0].get_text()
        check(result.page_count == 2, f"saved page count ({result.page_count})")
        check("Hello edited world" in text and "Hello frozen world" not in text, "edited line replaced the original")
        check("Second line of text" in text, "untouched text is still there")
        check("안녕하세요" in text, "Korean text saved")
        check(len(result[0].get_images()) == 1, "inserted picture saved")
        check("Page 1 of 2" in text and "DRAFT" in text, "page number and watermark saved")
        check(len(result[0].get_drawings()) >= 1, "rectangle saved")
        result.close()

        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(str(out_dir / "selftest_print.pdf"))
        printed = window._print_to(printer)
        check(printed == 2, f"printing sends every page ({printed})")

        # export to other file types (Word, Excel, CSV, PowerPoint, text, pictures): the converter engine inside the
        # program does the work, and the files are read back with independent readers (zip / Pillow / text)
        import re
        import zipfile

        from . import filetypes

        export_dir = out_dir / "export"

        def export(key: str, **options) -> Path:
            dest = export_dir / f"selftest.{key}"
            ok = window.export_to(dest, key, filetypes.export_options(**options), announce=False)
            check(ok and dest.is_file(), f"export as {key.upper()}")
            return dest

        def zip_text(path: Path, member: str) -> str:
            with zipfile.ZipFile(path) as z:
                return re.sub(r"<[^>]+>", "", z.read(member).decode("utf-8", "replace"))

        check("edited world" in zip_text(export("docx"), "word/document.xml"), "Word file has the edited text")
        check("edited" in zip_text(export("xlsx"), "xl/worksheets/sheet1.xml"), "Excel file has the edited text")
        check("edited" in export("csv").read_text(encoding="utf-8-sig", errors="replace"), "CSV file has the edited text")
        with zipfile.ZipFile(export("pptx")) as z:
            slides = [n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
        check(len(slides) == 2, f"PowerPoint file has one slide per page ({len(slides)})")
        second = export("txt", pages="2").read_text(encoding="utf-8", errors="replace")
        check("Page 2 of 2" in second and "Page 1 of 2" not in second, "page range: only page 2 exported")
        with Image.open(export("png", pages="1", dpi=72)) as exported_png:
            check(exported_png.size[0] > 400, f"PNG picture of page 1 ({exported_png.size[0]} px wide)")

        # edit a line the way a person does: keep the text box open (the format bar follows the cursor on a
        # timer) and use every format control
        page_item = window.view.ordered[0]
        line2 = next(item for item in ed.doc.page_info(pm).lines if "Second line" in item.text)
        middle = QPointF((line2.bbox[0] + line2.bbox[2]) / 2, (line2.bbox[1] + line2.bbox[3]) / 2)
        ed.set_tool("edit")
        ed.edit_existing_line(page_item, line2, page_item.content.mapToScene(middle))
        check(ed.editing_item is not None, "a text line opens for editing")
        wait(900)
        bar = window.prop_bar
        bar.italic.click()
        bar.bold.click()
        bar.underline.click()
        bar.size.setValue(20.0)
        bar.font.setCurrentText("Arial")
        bar.text_color.color_changed.emit("#FF0000")
        bar.align_buttons["center"].click()
        wait(700)
        ed.finish_text_edit()
        check(not problems, "no errors while a text box stays open and the format bar is used"
              + (": " + problems[0].strip().splitlines()[-1] if problems else ""))
        ed.set_tool("select")

        # CSV and Excel files are converted to PDF when opened, too
        import openpyxl

        csv_file = out_dir / "selftest_data.csv"
        csv_file.write_text("Name,City\nAlice,Seoul\nBob,Busan\n", encoding="utf-8-sig")
        check(window.open_file(str(csv_file), ask=False), "CSV file opens (converted to PDF)")
        check("Alice" in pdf_text(window) and "Busan" in pdf_text(window), "converted CSV has its cells")
        sheet = openpyxl.Workbook()
        sheet.active.append(["Item", "Cost"])
        sheet.active.append(["Notebook", 12])
        excel_file = out_dir / "selftest_sheet.xlsx"
        sheet.save(str(excel_file))
        check(window.open_file(str(excel_file), ask=False), "Excel file opens (converted to PDF)")
        check("Notebook" in pdf_text(window), "converted Excel file has its cells")

        # a Word document is converted to PDF when opened
        import docx

        word = out_dir / "selftest_word.docx"
        document = docx.Document()
        document.add_paragraph("Word document opened in the PDF Editor")
        document.save(str(word))
        ed.stack.setClean()
        check(window.open_file(str(word), ask=False), "Word document opens (converted to PDF)")
        converted = pymupdf.open("pdf", window.editor.flattened_bytes())
        check("Word document opened" in converted[0].get_text(), "converted document has its text")
        converted.close()
        window.editor.stack.setClean()
    except Exception:  # noqa: BLE001
        check(False, "unexpected error:\n" + traceback.format_exc())
    finally:
        sys.excepthook = previous_hook
    check(not problems, f"no unhandled exceptions in the interface ({len(problems)})")

    lines.append("SELFTEST OK" if not failures else f"SELFTEST FAILED ({len(failures)})")
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failures else 0
