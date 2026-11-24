"""Robustness sweep for the PDF Editor: anything that raises an unhandled exception fails the test.

The main flow test (pdfeditor_flow.py) checks what the editor *produces*. This one checks that the
interface survives real use: text boxes kept open long enough for the format bar's timer to tick, every
format control, hovering over the page with every tool, and triggering every menu / toolbar action
(dialogs are answered automatically).

Usage:  python tests/pdfeditor_sweep.py <work-dir>
"""

from __future__ import annotations

import itertools
import shutil
import sys
import threading
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "tests" / "_sweep_work").resolve()
sys.argv = [sys.argv[0], str(WORK)]  # the helper module reads argv[1] as well

import tests.pdfeditor_flow as T  # noqa: E402  (offscreen environment + mouse/keyboard helpers)
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QColorDialog, QDialog, QDialogButtonBox, QFileDialog, QInputDialog, QLineEdit, QMenu, QMessageBox,
    QToolButton,
)

errors: list[str] = []
KEEP: list = []  # keeps Python-created Qt objects alive until the process ends
messages: list[str] = []
current = {"what": "start-up"}


def record(exc_type, exc, tb) -> None:
    text = f"[{current['what']}] " + "".join(traceback.format_exception(exc_type, exc, tb))
    errors.append(text)
    print("UNHANDLED EXCEPTION " + text, flush=True)


def install_stubs() -> None:
    """Answer every dialog automatically (and remember the messages that would have been shown)."""
    from PySide6.QtPrintSupport import QPrintDialog

    from fileconverter.pdfeditor.dialogs import PasswordDialog, SignatureDialog

    def fake_exec(self):
        if isinstance(self, PasswordDialog):
            self.pw1.setText("sweep-pw")
            self.pw2.setText("sweep-pw")
        if isinstance(self, SignatureDialog):
            self.tabs.setCurrentIndex(0)
            self.pad.resize(520, 210)
            self.pad.strokes.append([QPointF(30, 150), QPointF(90, 70), QPointF(150, 150), QPointF(220, 80)])
        box = self.findChild(QDialogButtonBox)
        ok = box.button(QDialogButtonBox.Ok) if box is not None else None
        if ok is not None:
            ok.click()
        else:
            self.accept()
        return int(self.result())

    QDialog.exec = fake_exec
    QPrintDialog.exec = lambda self: 0
    QMessageBox.exec = lambda self: int(QMessageBox.Ok)

    def remember(kind, result):
        def show(parent=None, title="", text="", *a, **k):
            messages.append(f"{kind}: {title} | {text}")
            return result
        return staticmethod(show)

    QMessageBox.warning = remember("warning", QMessageBox.Ok)
    QMessageBox.information = remember("information", QMessageBox.Ok)
    QMessageBox.critical = remember("critical", QMessageBox.Ok)
    QMessageBox.question = remember("question", QMessageBox.Yes)
    QMessageBox.about = remember("about", None)
    QMessageBox.aboutQt = staticmethod(lambda *a, **k: None)

    samples = ROOT / "tests" / "samples"
    counter = itertools.count(1)

    def open_name(parent=None, caption="", *a, **k):
        cap = (caption or "").lower()
        picture = any(w in cap for w in ("picture", "image", "signature"))
        return str(samples / ("sample.png" if picture else "sample.pdf")), ""

    def save_name(parent=None, caption="", directory="", *a, **k):
        return str(WORK / f"sweep_{next(counter)}.pdf"), ""

    QFileDialog.getOpenFileName = staticmethod(open_name)
    QFileDialog.getSaveFileName = staticmethod(save_name)
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
    QInputDialog.getText = staticmethod(lambda *a, **k: ("https://example.com/sweep", True))
    QInputDialog.getMultiLineText = staticmethod(lambda *a, **k: ("Sweep note", True))
    QInputDialog.getInt = staticmethod(lambda *a, **k: (1, True))

    class StubMenu(QMenu):  # QMenu.exec is overloaded and cannot be patched on the class itself
        def exec(self, *args, **kwargs):
            return None

    import fileconverter.pdfeditor.editor as editor_module
    import fileconverter.pdfeditor.panels as panels_module
    import fileconverter.pdfeditor.window as window_module

    for module in (editor_module, panels_module, window_module):
        module.QMenu = StubMenu
    QColorDialog.getColor = staticmethod(lambda *a, **k: QColor("#FF0000"))
    QDesktopServices.openUrl = staticmethod(lambda url: True)


def center(line) -> tuple[float, float]:
    return (line.bbox[0] + line.bbox[2]) / 2, (line.bbox[1] + line.bbox[3]) / 2


def center_of(obj) -> tuple[float, float]:
    return (obj.rect[0] + obj.rect[2]) / 2, (obj.rect[1] + obj.rect[3]) / 2


def hover(view, pi, p) -> None:
    T.mouse(view, "move", T.vp(view, pi, *p), buttons=Qt.NoButton)


def main() -> int:
    import faulthandler

    faulthandler.dump_traceback_later(300, exit=True)  # watchdog: print where it is stuck instead of hanging
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Segoe UI", 9))
    from fileconverter.gui.theme import apply_theme

    apply_theme(app, "light")
    sys.excepthook = record
    threading.excepthook = lambda args: record(args.exc_type, args.exc_value, args.exc_traceback)
    install_stubs()
    from fileconverter.pdfeditor.window import PdfEditorWindow

    win = PdfEditorWindow()
    win.resize(1280, 900)
    win.show()
    T.pump(150)
    shutil.copy(ROOT / "tests" / "samples" / "sample.pdf", WORK / "doc.pdf")
    T.check(win.open_file(str(WORK / "doc.pdf"), ask=False), "sample PDF opened")
    T.pump(400)
    ed, view, bar = win.editor, win.view, win.prop_bar
    view.set_zoom(1.0)
    T.pump(300)
    view.verticalScrollBar().setValue(0)
    pi = view.ordered[0]
    pm = pi.pm
    info = ed.doc.page_info(pm)

    # ---- a text box kept open: the format bar follows the cursor (timer driven) -------------------------
    current["what"] = "long text edit"
    heading = next(l for l in info.lines if l.text.strip() == "Introduction")
    ed.set_tool("edit")
    T.click(view, pi, center(heading))
    item = ed.editing_item
    T.check(item is not None, "clicking the heading opens it for editing")
    T.pump(900)  # several ticks of the 250 ms cursor timer
    run = item.obj.runs[0][0]
    T.check(bar.bold.isChecked() == bool(run["b"]), f"format bar shows bold={run['b']} for the heading")
    T.check(bar.font.currentText().lower() == run["f"].lower(), f"format bar shows the font ({bar.font.currentText()} / {run['f']})")
    T.check(abs(bar.size.value() - run["s"]) < 0.6, f"format bar shows the size ({bar.size.value()} / {run['s']})")
    T.check(bar.text_color.color().upper() == run["c"].upper() if callable(getattr(bar.text_color, "color", None))
            else True, "format bar shows the text colour")

    # ---- every format control while editing -----------------------------------------------------------------
    current["what"] = "format controls"
    T.key(view, Qt.Key_A, Qt.ControlModifier)
    bar.italic.click()
    bar.underline.click()
    bar.strike.click()
    bar.bold.click()
    bar.size.setValue(20.0)
    bar.font.setCurrentText("Arial")
    bar.text_color.color_changed.emit("#FF0000")
    bar.align_buttons["center"].click()
    T.pump(700)
    T.key(view, Qt.Key_Escape)
    obj = next(o for o in pm.objects if o.kind == "text" and o.edited)
    runs = [r for para in obj.runs for r in para if r["t"].strip()]
    T.check(runs and all(r["i"] and r["u"] and r["k"] and abs(r["s"] - 20) < 0.01 and r["f"] == "Arial" and r["c"].upper() == "#FF0000"
                         for r in runs) and obj.align == "center",
            f"all format changes applied to the text ({runs[:1]})")
    T.check(runs and all(r["b"] != bool(run["b"]) for r in runs), "bold was toggled")

    # ---- the format bar follows the cursor inside mixed formatting --------------------------------------------
    current["what"] = "cursor sync"
    mixed = next(l for l in info.lines if l.text.startswith("This paragraph has bold"))
    T.click(view, pi, center(mixed))
    item = ed.editing_item
    plain = item.text.toPlainText()
    for word, want_bold in (("bold", True), ("paragraph", False), ("italic", None)):
        cur = item.text.textCursor()
        cur.setPosition(plain.index(word) + 2)
        item.text.setTextCursor(cur)
        T.pump(600)
        if want_bold is not None:
            T.check(bar.bold.isChecked() == want_bold, f"cursor in '{word}': bold button is {want_bold}")
        else:
            T.check(bar.italic.isChecked(), f"cursor in '{word}': italic button is checked")
    T.key(view, Qt.Key_Escape)
    T.check(ed.editing_item is None, "editing session ended")

    # ---- hover with every tool, then a click and a drag with each ---------------------------------------------
    current["what"] = "hover/tools"
    view.verticalScrollBar().setValue(0)
    T.pump(50)
    points = [(x, y) for y in (60, 100, 145, 200, 260, 300, 380, 440, 520, 650) for x in (60, 120, 200, 330, 480, 580)]
    for name in list(win.tool_actions):
        current["what"] = f"tool {name}"
        ed.set_tool(name)
        for p in points:
            hover(view, pi, p)
        T.pump(30)
        T.click(view, pi, (330, 600))
        T.pump(30)
        if ed.editing_item is not None:
            T.key(view, Qt.Key_Escape)
        T.drag(view, pi, (120, 560), (260, 620))
        T.key(view, Qt.Key_Escape)
    T.check(not errors, f"no exception while hovering / clicking with {len(win.tool_actions)} tools")

    # ---- keyboard on a selected object ---------------------------------------------------------------------------
    current["what"] = "keyboard"
    ed.set_tool("rect")
    T.drag(view, pi, (60, 600), (160, 660))
    ed.set_tool("select")
    for k, mods in ((Qt.Key_Left, Qt.NoModifier), (Qt.Key_Right, Qt.ShiftModifier), (Qt.Key_Up, Qt.NoModifier),
                    (Qt.Key_Down, Qt.ShiftModifier), (Qt.Key_PageDown, Qt.NoModifier), (Qt.Key_PageUp, Qt.NoModifier),
                    (Qt.Key_Home, Qt.NoModifier), (Qt.Key_End, Qt.NoModifier), (Qt.Key_Delete, Qt.NoModifier),
                    (Qt.Key_Escape, Qt.NoModifier)):
        T.key(view, k, mods)

    # ---- find bar ---------------------------------------------------------------------------------------------------
    current["what"] = "find"
    win.show_find()
    T.pump(50)
    line = win.find_bar.findChild(QLineEdit)
    if line is not None:
        line.setText("bullet")
        line.returnPressed.emit()
        T.pump(100)
        for b in win.find_bar.findChildren(QToolButton):
            b.click()
            T.pump(30)

    # ---- property bar for shapes, pictures and text that is only selected ---------------------------------------
    current["what"] = "property bar"
    import io

    from PIL import Image

    view.verticalScrollBar().setValue(0)
    ed.set_tool("rect")
    T.drag(view, pi, (60, 600), (200, 680))
    rect_id = next(o for o in reversed(pm.objects) if o.kind == "rect").id
    T.pump(60)
    bar.width.setValue(6.0)
    bar.fill_color.color_changed.emit("#00FF00")
    bar.stroke_color.color_changed.emit("#0000FF")
    bar.opacity.setValue(50)
    T.pump(60)
    rect = pm.find(rect_id)
    T.check(abs(rect.width - 6.0) < 0.01 and (rect.fill or "").upper() == "#00FF00" and rect.color.upper() == "#0000FF"
            and abs(rect.opacity - 0.5) < 0.01, f"shape properties changed from the bar (width {rect.width}, fill {rect.fill}, line {rect.color})")
    ed.set_tool("select")
    T.click(view, pi, (130, 640))  # select it again, then open its properties by double-clicking
    T.mouse(view, "dbl", T.vp(view, pi, 130, 640))
    T.mouse(view, "release", T.vp(view, pi, 130, 640))
    T.pump(60)

    buf = io.BytesIO()
    Image.new("RGB", (120, 80), (200, 30, 30)).save(buf, "PNG")
    ed.place_image(buf.getvalue(), pi)
    T.pump(60)
    pic_id = next(o for o in reversed(pm.objects) if o.kind == "image").id
    before = pm.find(pic_id).rotation
    bar.rot_left.click()
    T.pump(40)
    T.check(abs((pm.find(pic_id).rotation - before) % 360 - 90) < 0.01, "picture rotated from the bar")
    bar.aspect.click()
    bar.front.click()
    bar.back.click()
    bar.delete.click()
    T.pump(40)
    T.check(pm.find(pic_id) is None, "picture deleted from the bar")

    heading_obj = next(o for o in pm.objects if o.kind == "text" and o.edited)
    view.scene().clearSelection()
    pi.items[heading_obj.id].setSelected(True)
    T.pump(80)
    was_italic = heading_obj.runs[0][0]["i"]
    bar.italic.click()
    bar.size.setValue(18.0)
    T.pump(60)
    after = pm.find(heading_obj.id)
    T.check(after.runs[0][0]["i"] != was_italic and abs(after.runs[0][0]["s"] - 18) < 0.01,
            "font changes from the bar apply to a selected (not edited) text box")
    T.mouse(view, "dbl", T.vp(view, pi, *center_of(after)))  # double-click re-opens it for typing
    T.mouse(view, "release", T.vp(view, pi, *center_of(after)))
    T.pump(400)
    T.key(view, Qt.Key_Escape)

    # ---- dragging across text with the Select tool (copy / highlight menu), wheel and window resizing -----------------
    current["what"] = "select + wheel + resize"
    ed.set_tool("select")
    bullet = next(l for l in info.lines if "First bullet" in l.text)
    T.drag(view, pi, (bullet.bbox[0] + 1, center(bullet)[1]), (bullet.bbox[2] - 1, center(bullet)[1]))
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QWheelEvent

    vp_pos = QPointF(view.viewport().width() / 2, view.viewport().height() / 2)
    for mods in (Qt.NoModifier, Qt.ControlModifier):
        for dy in (120, -120, 120):
            QApplication.sendEvent(view.viewport(), QWheelEvent(
                vp_pos, QPointF(view.viewport().mapToGlobal(vp_pos.toPoint())), QPoint(0, 0), QPoint(0, dy),
                Qt.NoButton, mods, Qt.NoScrollPhase, False))
            T.pump(20)
    win.resize(900, 640)
    T.pump(150)
    win.resize(1280, 900)
    T.pump(150)

    # ---- drag and drop a picture onto the page -------------------------------------------------------------------------
    current["what"] = "drag and drop"
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent

    view.verticalScrollBar().setValue(0)
    T.pump(60)
    n_images = sum(1 for o in pm.objects if o.kind == "image")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(ROOT / "tests" / "samples" / "sample.png"))])
    KEEP.append(mime)
    drop_at = QPointF(T.vp(view, pi, 300, 300))
    enter = QDragEnterEvent(drop_at.toPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(view.viewport(), enter)  # Qt needs the drag to enter before it accepts the drop
    T.check(enter.isAccepted(), "the page accepts dragged files")
    QApplication.sendEvent(view.viewport(), QDropEvent(drop_at, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    T.pump(150)
    T.check(sum(1 for o in pm.objects if o.kind == "image") == n_images + 1, "a picture dropped on the page is added")

    # ---- clipboard actions with something selected --------------------------------------------------------------------
    current["what"] = "clipboard actions"
    ed.set_tool("rect")
    T.drag(view, pi, (60, 700), (180, 760))
    ed.set_tool("select")
    for act in (win.a_copy, win.a_paste, win.a_dup, win.a_front, win.a_back, win.a_cut, win.a_undo, win.a_redo, win.a_delete):
        if act.isEnabled():
            act.trigger()
            T.pump(40)

    # ---- every menu / toolbar action ---------------------------------------------------------------------------------
    skip_words = ("exit", "close", "open", "print", "recent")
    seen: set[int] = set()
    triggered, skipped = [], []
    for act in win.findChildren(QAction):
        label = act.text().replace("&", "").strip()
        if not label or act.menu() is not None or id(act) in seen:
            continue
        seen.add(id(act))
        if any(w in label.lower() for w in skip_words) or not act.isEnabled():
            skipped.append(label)
            continue
        current["what"] = f"action '{label}'"
        act.trigger()
        T.pump(40)
        triggered.append(label)
    print(f"actions triggered ({len(triggered)}): {', '.join(triggered)}")
    print(f"actions skipped ({len(skipped)}): {', '.join(skipped)}")
    T.check(len(triggered) >= 40, f"a broad set of actions was exercised ({len(triggered)})")

    current["what"] = "idle"
    T.pump(1200)
    T.check(not errors, f"no unhandled exception anywhere ({len(errors)})")
    bad = [m for m in messages if any(w in m.lower() for w in ("failed", "could not", "unexpected", "error"))]
    T.check(not bad, f"no failure message boxes ({bad[:3]})")
    print("message boxes shown:", *messages, sep="\n  ")
    win.editor.stack.setClean()
    win.close()
    print("\nSWEEP PASSED" if not T.failures and not errors else f"\nSWEEP FAILED ({len(T.failures)} checks, {len(errors)} exceptions)")
    return 1 if (T.failures or errors) else 0


if __name__ == "__main__":
    sys.exit(main())
