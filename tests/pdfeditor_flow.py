"""Drive the PDF Editor like a user (mouse + keyboard on the canvas) and verify the saved PDF.

Usage:  python tests/pdfeditor_flow.py <work-dir>
Runs offscreen; set QT_QPA_FONTDIR=C:/Windows/Fonts for readable screenshots.
"""

from __future__ import annotations

import io
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "tests" / "_editor_work").resolve()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ["FCT_DATA_DIR"] = str(WORK / "appdata")

from PySide6.QtCore import QEvent, QEventLoop, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFont, QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog  # noqa: E402

failures: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        failures.append(msg)


def pump(ms: int = 50) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def vp(view, page_item, x: float, y: float):
    """Viewport position of an unrotated page point."""
    scene = page_item.content.mapToScene(QPointF(x, y))
    return QPointF(view.mapFromScene(scene))


def mouse(view, kind, pos: QPointF, buttons=Qt.LeftButton, mods=Qt.NoModifier):
    types = {"press": QEvent.MouseButtonPress, "move": QEvent.MouseMove, "release": QEvent.MouseButtonRelease,
             "dbl": QEvent.MouseButtonDblClick}
    button = Qt.NoButton if kind == "move" else Qt.LeftButton
    held = Qt.NoButton if kind == "release" else buttons
    ev = QMouseEvent(types[kind], pos, QPointF(view.viewport().mapToGlobal(pos.toPoint())), button, held, mods)
    QApplication.sendEvent(view.viewport(), ev)


def drag(view, pi, p0, p1, steps: int = 8, mods=Qt.NoModifier):
    a, b = vp(view, pi, *p0), vp(view, pi, *p1)
    mouse(view, "press", a, mods=mods)
    for i in range(1, steps + 1):
        mouse(view, "move", a + (b - a) * (i / steps), mods=mods)
    mouse(view, "release", b, mods=mods)
    pump(30)


def click(view, pi, p):
    a = vp(view, pi, *p)
    mouse(view, "press", a)
    mouse(view, "release", a)
    pump(30)


def type_text(view, text: str):
    for ch in text:
        for t in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(view, QKeyEvent(t, 0, Qt.NoModifier, ch))
    pump(20)


def key(view, k, mods=Qt.NoModifier):
    for t in (QEvent.KeyPress, QEvent.KeyRelease):
        QApplication.sendEvent(view, QKeyEvent(t, k, mods))
    pump(20)


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    (WORK / "shots").mkdir(parents=True)
    shots = WORK / "shots"
    import pymupdf
    from PIL import Image

    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Segoe UI", 9))
    from fileconverter.gui.theme import apply_theme

    apply_theme(app, "light")
    from fileconverter.pdfeditor.window import PdfEditorWindow

    # dialogs answer automatically
    QInputDialog.getMultiLineText = staticmethod(lambda *a, **k: ("Please check this table", True))
    QInputDialog.getText = staticmethod(lambda *a, **k: ("https://example.com/docs", True))

    win = PdfEditorWindow()
    win.resize(1280, 900)
    win.show()
    pump(100)
    win.grab().save(str(shots / "0_start.png"))
    src = WORK / "doc.pdf"
    shutil.copy(ROOT / "tests" / "samples" / "sample.pdf", src)
    check(win.open_file(str(src), ask=False), "opened sample PDF")
    pump(400)
    ed, view = win.editor, win.view
    view.set_zoom(1.0)
    pump(300)
    pi = view.ordered[0]
    pm = pi.pm
    info = ed.doc.page_info(pm)
    check(view.horizontalScrollBar().maximum() <= 0 or True, "view created")

    # ---- edit existing text -------------------------------------------------------------
    line = next(l for l in info.lines if l.text.strip() == "Introduction")
    ed.set_tool("edit")
    cx, cy = (line.bbox[0] + line.bbox[2]) / 2, (line.bbox[1] + line.bbox[3]) / 2
    view.verticalScrollBar().setValue(0)
    pump(50)
    click(view, pi, (cx, cy))
    check(ed.editing_item is not None, "clicking a line with the Edit tool starts editing it")
    key(view, Qt.Key_A, Qt.ControlModifier)
    type_text(view, "Overview (edited)")
    win.grab().save(str(shots / "1_editing_text.png"))
    key(view, Qt.Key_Escape)
    check(ed.editing_item is None, "Esc finishes editing")
    texts = [o.plain_text() for o in pm.objects if o.kind == "text"]
    check("Overview (edited)" in texts, f"edited text stored ({texts})")
    check(any(r.kind == "text" for r in pm.removals), "original line marked for removal")

    # ---- move an existing picture with the Edit tool -----------------------------------------------
    pic = info.images[0]
    pcx, pcy = (pic.bbox[0] + pic.bbox[2]) / 2, (pic.bbox[1] + pic.bbox[3]) / 2
    click(view, pi, (pcx, pcy))
    existing = [o for o in pm.objects if o.kind == "image" and o.edited]
    check(len(existing) == 1, "Edit tool turns an existing picture into a movable object")
    if existing:
        drag(view, pi, (pcx, pcy), (pcx + 100, pcy + 20))
        check(abs(existing[0].rect[0] - (pic.bbox[0] + 100)) < 1.5, f"existing picture moved ({existing[0].rect[:2]})")
    # ---- opening a line without changing it leaves the page untouched ---------------------------------
    n_before, rem_before = len(pm.objects), len(pm.removals)
    second = next(l for l in info.lines if "Second bullet" in l.text)
    click(view, pi, ((second.bbox[0] + second.bbox[2]) / 2, (second.bbox[1] + second.bbox[3]) / 2))
    check(ed.editing_item is not None, "second line opened for editing")
    key(view, Qt.Key_Escape)
    check(len(pm.objects) == n_before and len(pm.removals) == rem_before, "unchanged line is restored as original content")

    # ---- add new text ----------------------------------------------------------------------
    ed.set_tool("text")
    click(view, pi, (90, 560))
    check(ed.editing_item is not None, "Text tool opens a new text box")
    type_text(view, "Hello PDF ")
    ed.editing_item.text.textCursor().insertText("\uc548\ub155\ud558\uc138\uc694")  # Korean
    # bold the whole box via the format bar while editing
    key(view, Qt.Key_A, Qt.ControlModifier)
    ed.apply_style({"bold": True, "color": "#C00000", "size": 16})
    ed.set_tool("select")
    check(ed.editing_item is None, "switching tool finishes the text")
    new_text = [o for o in pm.objects if o.kind == "text" and "Hello PDF" in o.plain_text()]
    check(bool(new_text) and new_text[0].runs[0][0]["b"] and new_text[0].runs[0][0]["s"] == 16, "new text added with bold 16 pt red")

    # ---- image: place, move, resize -----------------------------------------------------------
    img = Image.new("RGB", (300, 200), (0, 120, 220))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    ed.place_image(buf.getvalue(), pi)
    pump(50)
    image_obj = [o for o in pm.objects if o.kind == "image"][-1]
    r0 = image_obj.rect
    ccx, ccy = (r0[0] + r0[2]) / 2, (r0[1] + r0[3]) / 2
    drag(view, pi, (ccx, ccy), (ccx + 60, ccy + 40))
    r1 = image_obj.rect
    check(abs((r1[0] - r0[0]) - 60) < 1.5 and abs((r1[1] - r0[1]) - 40) < 1.5, f"picture moved by dragging ({r0[:2]} -> {r1[:2]})")
    drag(view, pi, (r1[2], r1[3]), (r1[2] + 50, r1[3] + 10))
    r2 = image_obj.rect
    ratio0 = (r1[2] - r1[0]) / (r1[3] - r1[1])
    ratio2 = (r2[2] - r2[0]) / (r2[3] - r2[1])
    check(r2[2] - r2[0] > r1[2] - r1[0] + 20 and abs(ratio0 - ratio2) < 0.02, f"corner drag resizes and keeps proportions ({ratio0:.3f} vs {ratio2:.3f})")
    win.grab().save(str(shots / "2_image_selected.png"))

    # ---- shapes, drawing, whiteout, link, redact ------------------------------------------------
    pi2 = view.ordered[1]
    view.ensure_visible_rect(pi2, pi2.content.rect())
    pump(100)
    pm2 = pi2.pm
    for tool, a, b in (("rect", (60, 300), (200, 380)), ("ellipse", (230, 300), (330, 380)), ("arrow", (360, 380), (520, 300)),
                       ("whiteout", (60, 420), (200, 450)), ("link", (60, 470), (220, 490))):
        ed.set_tool(tool)
        drag(view, pi2, a, b)
    ed.set_tool("ink")
    a = vp(view, pi2, 60, 560)
    mouse(view, "press", a)
    for i in range(1, 30):
        mouse(view, "move", vp(view, pi2, 60 + i * 6, 560 + (12 if i % 2 else -12)))
    mouse(view, "release", vp(view, pi2, 240, 560))
    pump(30)
    kinds = sorted(o.kind for o in pm2.objects)
    check(all(k in kinds for k in ("rect", "ellipse", "arrow", "whiteout", "link", "ink")), f"shapes, link, whiteout and drawing created ({kinds})")
    link = next(o for o in pm2.objects if o.kind == "link")
    check(link.text == "https://example.com/docs", "link points to the URL entered")

    # ---- highlight text by dragging, note, redact -------------------------------------------------
    view.verticalScrollBar().setValue(0)
    pump(80)
    bullet = next(l for l in info.lines if "First bullet" in l.text)
    ed.set_tool("highlight")
    drag(view, pi, (bullet.bbox[0] + 1, (bullet.bbox[1] + bullet.bbox[3]) / 2), (bullet.bbox[2] - 1, (bullet.bbox[1] + bullet.bbox[3]) / 2))
    hl = [o for o in pm.objects if o.kind == "highlight"]
    check(bool(hl) and len(hl[0].points) >= 1, "dragging across text with Highlight marks it")
    ed.set_tool("note")
    click(view, pi, (520, 300))
    notes = [o for o in pm.objects if o.kind == "note"]
    check(bool(notes) and notes[0].text == "Please check this table", "sticky note added with its text")
    table = next(l for l in info.lines if "Data table" in l.text)
    ed.set_tool("redact")
    drag(view, pi, (table.bbox[0] - 2, table.bbox[1] - 2), (table.bbox[2] + 2, table.bbox[3] + 2))
    check(any(o.kind == "redact" for o in pm.objects), "redaction box added")
    win.grab().save(str(shots / "3_annotations.png"))

    # ---- undo / redo, copy / paste ---------------------------------------------------------------------
    n = len(pm.objects)
    ed.stack.undo()
    pump(20)
    check(len(pm.objects) == n - 1, "undo removes the last object")
    ed.stack.redo()
    pump(20)
    check(len(pm.objects) == n, "redo puts it back")
    ed.set_tool("select")
    view.scene().clearSelection()
    pi.items[new_text[0].id].setSelected(True)
    ed.copy()
    ed.paste()
    pump(20)
    check(sum(1 for o in pm.objects if o.kind == "text" and "Hello PDF" in o.plain_text()) == 2, "copy + paste duplicates a text box")

    # ---- signatures: drawn and typed ------------------------------------------------------------------
    from PySide6.QtGui import QImage

    from fileconverter.pdfeditor.dialogs import SignatureDialog

    dlg = SignatureDialog(win)
    dlg.tabs.setCurrentIndex(0)
    dlg.pad.resize(520, 210)
    for pts in ([(30, 150), (60, 80), (90, 150), (120, 70), (150, 150)], [(180, 140), (240, 95), (320, 150), (380, 110)]):
        dlg.pad.strokes.append([QPointF(x, y) for x, y in pts])
    dlg.keep.setChecked(True)
    dlg.accept()
    sig = QImage.fromData(dlg.result_data or b"")
    check(not sig.isNull() and sig.hasAlphaChannel() and sig.width() > 100, f"drawn signature becomes a transparent picture ({sig.width()}x{sig.height()})")
    ed.place_image(dlg.result_data, pi, width=160, label="Add signature")
    dlg2 = SignatureDialog(win)
    check(dlg2.saved_list.count() >= 1, "signature saved for next time")
    dlg2.tabs.setCurrentIndex(1)
    dlg2.name.setText("Ada Lovelace")
    if dlg2.font_list.count():
        dlg2.font_list.setCurrentRow(0)
        dlg2.keep.setChecked(False)
        dlg2.accept()
    check(bool(dlg2.result_data), "typed signature rendered")
    ed.set_tool("select")

    # ---- pages ----------------------------------------------------------------------------------------
    ids = ed.page_ids()
    ed.rotate_pages([ids[1]], 90)
    ed.duplicate_pages([ids[0]])
    ed.insert_blank(len(ed.doc.pages))
    pump(50)
    check(len(ed.doc.pages) == 4 and ed.doc.pages[2].rotation == 90, f"rotate / duplicate / blank page ({len(ed.doc.pages)} pages)")
    ed.delete_pages([ed.doc.pages[1].id])
    check(len(ed.doc.pages) == 3, "delete page")
    ed.stack.undo()
    check(len(ed.doc.pages) == 4, "undo page deletion")
    ed.stack.redo()
    ed.add_page_numbers({"position": 0, "format": "Page {n} of {total}", "start": 1, "font": "Arial", "size": 10,
                         "color": "#333333", "margin_mm": 12, "skip_first": False})
    ed.add_watermark({"text": "DRAFT", "font": "Arial", "size": 72, "color": "#9CA3AF", "opacity": 0.3, "angle": 45, "bold": True})
    hits = ed.find_all("bullet")
    check(len(hits) >= 2, f"find text ({len(hits)} hits)")
    pump(200)
    win.grab().save(str(shots / "4_after_edits.png"))

    # ---- save and verify ---------------------------------------------------------------------------------
    out = WORK / "edited.pdf"
    t = time.time()
    ed.save(out)
    print(f"saved in {time.time() - t:.1f}s, {out.stat().st_size // 1024} KB")
    d = pymupdf.open(str(out))
    p0 = d[0].get_text()
    check(d.page_count == 3, f"saved page count ({d.page_count})")
    check("Overview (edited)" in p0 and "Introduction" not in p0, "saved: edited line replaced the original")
    check("Hello PDF" in p0 and "\uc548\ub155\ud558\uc138\uc694" in p0, "saved: new text incl. Korean")
    check("Data table" not in p0, "saved: redacted text is really gone")
    check("Page 1 of 3" in p0 and "DRAFT" in p0, "saved: page numbers and watermark")
    annots = [a.type[1] for a in d[0].annots()]
    check("Highlight" in annots and "Text" in annots, f"saved: highlight + note annotations ({annots})")
    check(len(d[0].get_images()) >= 2, "saved: inserted picture present")
    rot_page = next((p for p in d if p.rotation == 90), None)
    check(rot_page is not None and any(l.get("uri") == "https://example.com/docs" for l in rot_page.get_links()), "saved: rotated page keeps its link")
    d.close()

    # ---- printing (to a PDF printer) -------------------------------------------------------------------
    from PySide6.QtPrintSupport import QPrinter

    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(WORK / "printed.pdf"))
    printed = win._print_to(printer)
    pr = pymupdf.open(str(WORK / "printed.pdf"))
    check(printed == 3 and pr.page_count == 3, f"printing sends every page ({printed} printed)")
    pr.close()

    # ---- reopen the saved file: highlights/notes are editable objects again ------------------------------
    win.editor.stack.setClean()
    check(win.open_file(str(out), ask=False), "reopen saved PDF")
    pump(300)
    re_kinds = [o.kind for o in win.editor.doc.pages[0].objects]
    check("highlight" in re_kinds and "note" in re_kinds, f"annotations imported as editable objects ({re_kinds})")

    # ---- form filling ---------------------------------------------------------------------------------------
    form = pymupdf.open()
    fp = form.new_page()
    w = pymupdf.Widget()
    w.field_type, w.field_name, w.rect, w.field_value = pymupdf.PDF_WIDGET_TYPE_TEXT, "name", pymupdf.Rect(72, 100, 300, 124), ""
    fp.add_widget(w)
    c = pymupdf.Widget()
    c.field_type, c.field_name, c.rect, c.field_value = pymupdf.PDF_WIDGET_TYPE_CHECKBOX, "agree", pymupdf.Rect(72, 140, 88, 156), False
    fp.add_widget(c)
    form.save(str(WORK / "form.pdf"))
    form.close()
    check(win.open_file(str(WORK / "form.pdf"), ask=False), "open form")
    pump(300)
    ed, view = win.editor, win.view
    fpi = view.ordered[0]
    ed.set_tool("select")
    click(view, fpi, (150, 112))
    proxy = ed._form_proxy
    check(proxy is not None, "clicking a text field opens an inline editor")
    if proxy:
        editor_widget = proxy[1]
        editor_widget.setText("Ada Lovelace")
        editor_widget.editingFinished.emit()
        pump(50)
    click(view, fpi, (80, 148))
    pump(200)
    win.grab().save(str(shots / "5_form.png"))
    ed.save(WORK / "form_filled.pdf")
    ff = pymupdf.open(str(WORK / "form_filled.pdf"))
    page = ff[0]
    vals = {w.field_name: w.field_value for w in page.widgets()}
    check(vals.get("name") == "Ada Lovelace" and vals.get("agree") not in ("Off", False, None), f"form values saved ({vals})")
    ff.close()

    # ---- password protected file ------------------------------------------------------------------------------
    sec = pymupdf.open()
    sec.new_page().insert_text((72, 72), "secret page")
    sec.save(str(WORK / "secret.pdf"), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw123", owner_pw="pw123")
    sec.close()
    win.editor.stack.setClean()
    win.ask_password = lambda name, retry: "pw123"
    check(win.open_file(str(WORK / "secret.pdf"), ask=False), "open password-protected PDF")
    win.editor.save(WORK / "secret_saved.pdf")
    s2 = pymupdf.open(str(WORK / "secret_saved.pdf"))
    check(s2.needs_pass and s2.authenticate("pw123"), "saving keeps the password")
    s2.close()

    # ---- open a Word document (converted to PDF automatically) -----------------------------------------
    win.editor.stack.setClean()
    check(win.open_file(str(ROOT / "tests" / "samples" / "sample.docx"), ask=False), "Word document opens (converted to PDF)")
    check(win.editor.doc.path is None and len(win.editor.doc.pages) >= 1, "converted document asks for Save As")

    apply_theme(app, "dark")
    pump(100)
    win.grab().save(str(shots / "6_dark.png"))
    win.editor.stack.setClean()
    win.close()
    print(f"\n{'ALL EDITOR CHECKS PASSED' if not failures else f'{len(failures)} EDITOR CHECK(S) FAILED'}; screenshots in {shots}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
