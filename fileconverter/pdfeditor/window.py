"""PDF Editor main window."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QByteArray, QEventLoop, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QImage, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.paths import data_dir, log_dir
from ..gui.theme import colors
from . import APP_NAME, filetypes
from .canvas import EditorView
from .dialogs import ExportDialog, PageNumbersDialog, PasswordDialog, PropertiesDialog, SignatureDialog, WatermarkDialog
from .editor import IMAGE_EXTS, Editor
from .fonts import font_index
from .icons import app_icon, icon
from .panels import FindBar, PagesPanel, PropertyBar
from .pdfdoc import EditorDocument, PasswordRequired

log = logging.getLogger("fileconverter")

PYMUPDF_EXTS = {".pdf", ".xps", ".oxps", ".epub", ".mobi", ".fb2", ".cbz", ".svg", ".png", ".jpg", ".jpeg", ".bmp",
                ".gif", ".tif", ".tiff", ".pnm", ".jxr", ".jpx", ".jp2"}
ZOOMS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0]


class EditorSettings:
    def __init__(self) -> None:
        self.path = data_dir() / "pdfeditor.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value) -> None:
        self.data[key] = value
        try:
            self.path.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        except OSError:
            pass

    def add_recent(self, path: str) -> None:
        recent = [p for p in self.data.get("recent", []) if os.path.normcase(p) != os.path.normcase(path)]
        self.set("recent", [path] + recent[:9])


class PdfEditorWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = EditorSettings()
        self.editor: Editor | None = None
        self.view: EditorView | None = None
        self._busy = False  # true while a conversion runs on a worker thread
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.setMinimumSize(900, 600)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.start_page = self._build_start_page()
        self.stack.addWidget(self.start_page)
        self.doc_actions: list[QAction] = []
        self.edit_shortcut_actions: list[QAction] = []
        self._build_actions()
        self._build_menus()
        self._build_toolbars()
        self.status_hint = QLabel("")
        self.status_page = QLabel("")
        self.status_zoom = QLabel("")
        self.statusBar().addWidget(self.status_hint, 1)
        self.statusBar().addPermanentWidget(self.status_page)
        self.statusBar().addPermanentWidget(self.status_zoom)
        self._update_enabled()
        self._update_title()
        geo = self.settings.get("geometry")
        if geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))
            except Exception:
                self.resize(1280, 860)
        else:
            self.resize(1280, 860)

    # ================================================================== building
    def _act(self, text, slot, shortcut=None, glyph=None, tip=None, doc=True, checkable=False) -> QAction:
        a = QAction(text, self)
        if glyph:
            a.setIcon(icon(glyph, colors()["text"], 18))
        if shortcut:
            a.setShortcuts([QKeySequence(s) for s in shortcut] if isinstance(shortcut, (list, tuple)) else [QKeySequence(shortcut)])
        if tip:
            a.setToolTip(tip)
        a.setCheckable(checkable)
        if slot is not None:
            a.triggered.connect(slot)
        if doc:
            self.doc_actions.append(a)
        self.addAction(a)
        return a

    def _build_actions(self) -> None:
        A = self._act
        self.a_open = A("&Open…", self.open_dialog, QKeySequence.Open, "open",
                        "Open a PDF, or a Word, Excel, CSV, PowerPoint, text or picture file", doc=False)
        self.a_save = A("&Save", self.save, QKeySequence.Save, "save", "Save (Ctrl+S)")
        self.a_save_as = A("Save &As…", self.save_as, "Ctrl+Shift+S", None)
        self.a_export = A("&Export…", lambda: self.export_dialog(), "Ctrl+Shift+E", "export",
                          "Export as Word, Excel, CSV, PowerPoint, text or pictures (Ctrl+Shift+E)")
        self.a_print = A("&Print…", self.print_doc, QKeySequence.Print, "print", "Print (Ctrl+P)")
        self.a_props = A("Document &properties…", self.document_properties)
        self.a_protect = A("Password &protection…", self.protect, glyph="lock")
        self.a_close = A("&Close document", self.close_document, "Ctrl+W")
        self.a_exit = A("E&xit", self.close, None, doc=False)
        self.a_undo = A("&Undo", lambda: self.editor and self.editor.stack.undo(), QKeySequence.Undo, "undo", "Undo (Ctrl+Z)")
        self.a_redo = A("&Redo", lambda: self.editor and self.editor.stack.redo(), ["Ctrl+Y", "Ctrl+Shift+Z"], "redo", "Redo (Ctrl+Y)")
        self.a_cut = A("Cu&t", lambda: self.editor and self.editor.copy(cut=True), QKeySequence.Cut, "cut")
        self.a_copy = A("&Copy", lambda: self.editor and self.editor.copy(), QKeySequence.Copy, "copy")
        self.a_paste = A("&Paste", lambda: self.editor and self.editor.paste(), QKeySequence.Paste, "paste")
        self.a_dup = A("D&uplicate", lambda: self.editor and self.editor.duplicate(), "Ctrl+D")
        self.a_delete = A("&Delete", lambda: self.editor and self.editor.delete_selected(), QKeySequence.Delete, "delete")
        self.a_select_all = A("Select &all on page", lambda: self.editor and self.editor.select_all(), QKeySequence.SelectAll)
        self.a_find = A("&Find…", self.show_find, QKeySequence.Find, "search", "Find text (Ctrl+F)")
        self.a_front = A("Bring to &front", lambda: self.editor and self.editor.arrange(True), "Ctrl+]")
        self.a_back = A("Send to &back", lambda: self.editor and self.editor.arrange(False), "Ctrl+[")
        self.edit_shortcut_actions = [self.a_undo, self.a_redo, self.a_cut, self.a_copy, self.a_paste, self.a_dup,
                                      self.a_delete, self.a_select_all]
        self.a_bold = A("Bold", lambda: self._toggle_format("bold"), QKeySequence.Bold)
        self.a_italic = A("Italic", lambda: self._toggle_format("italic"), QKeySequence.Italic)
        self.a_underline = A("Underline", lambda: self._toggle_format("underline"), QKeySequence.Underline)
        self.a_image = A("&Picture…", self.insert_image, None, "image", "Add a picture")
        self.a_sign = A("&Signature…", self.insert_signature, None, "sign", "Add your signature")
        self.a_page_numbers = A("Page &numbers…", self.page_numbers)
        self.a_watermark = A("&Watermark…", self.watermark)
        self.a_blank = A("&Blank page", lambda: self.editor and self.editor.insert_blank(self._current_index() + 1), None, "page")
        self.a_insert_file = A("Pages from &file…", self.insert_file, None, "add")
        self.a_rot_l = A("Rotate page &left", lambda: self._rotate(-90), None, "rotate_left", "Rotate selected pages left")
        self.a_rot_r = A("Rotate page &right", lambda: self._rotate(90), None, "rotate_right", "Rotate selected pages right")
        self.a_del_page = A("&Delete page", self.delete_pages, None, "delete", "Delete selected pages")
        self.a_dup_page = A("D&uplicate page", lambda: self.editor and self.editor.duplicate_pages(self._selected_pages()), None, "copy")
        self.a_up = A("Move page &up", lambda: self.editor and self.editor.move_pages(self._selected_pages(), -1), None, "chevron_up")
        self.a_down = A("Move page dow&n", lambda: self.editor and self.editor.move_pages(self._selected_pages(), 1), None, "chevron_down")
        self.a_extract = A("&Extract pages…", self.extract_pages)
        self.a_zoom_in = A("Zoom &in", lambda: self.view and self.view.zoom_by(1.2), [QKeySequence.ZoomIn, "Ctrl+="], "zoom_in", "Zoom in")
        self.a_zoom_out = A("Zoom &out", lambda: self.view and self.view.zoom_by(1 / 1.2), QKeySequence.ZoomOut, "zoom_out", "Zoom out")
        self.a_actual = A("&Actual size", lambda: self.view and self.view.set_zoom(1.0), "Ctrl+1")
        self.a_fit_w = A("Fit &width", lambda: self.view and self.view.fit("width"), "Ctrl+0", "fit_width", "Fit width")
        self.a_fit_p = A("Fit &page", lambda: self.view and self.view.fit("page"), "Ctrl+2", "fit_page", "Fit page")
        self.a_panel = A("Pages &panel", self._toggle_panel, "F4", checkable=True)
        self.a_panel.setChecked(True)
        self.a_marks = A("Show edit &marks", self._toggle_marks, checkable=True)
        self.a_marks.setChecked(True)
        self.a_about = A("&About", self.about, doc=False)
        self.a_logs = A("Open &log folder", lambda: QDesktopServices.openUrl(log_dir().as_uri()), doc=False)

        self.tool_group = QActionGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_actions: dict[str, QAction] = {}
        tools = [
            ("select", "Select", "select", "V", "Select, move and resize (V). Drag across text to copy or highlight it."),
            ("edit", "Edit", "edit", "E", "Edit existing text and pictures (E)"),
            ("text", "Text", "text", "T", "Add text (T)"),
            ("whiteout", "Whiteout", "whiteout", "W", "Cover content with a white box (W)"),
            ("rect", "Rectangle", "rect", "R", "Draw a rectangle (R)"),
            ("ellipse", "Ellipse", "ellipse", "O", "Draw an ellipse (O)"),
            ("line", "Line", "line", "L", "Draw a line (L)"),
            ("arrow", "Arrow", "arrow", "A", "Draw an arrow (A)"),
            ("ink", "Draw", "ink", "P", "Draw freehand (P)"),
            ("highlight", "Highlight", "highlight", "H", "Highlight text (H)"),
            ("underline", "Underline", "underline", "U", "Underline text (U)"),
            ("strikeout", "Strikethrough", "strikeout", "K", "Strike through text (K)"),
            ("note", "Note", "note", "N", "Add a sticky note (N)"),
            ("link", "Link", "link", None, "Add a link to a web page or another page"),
            ("redact", "Redact", "redact", None, "Permanently remove sensitive content"),
            ("hand", "Hand", "hand", "Space", "Scroll by dragging"),
        ]
        self.tool_shortcut_actions = []
        for name, label, glyph, key, tip in tools:
            a = QAction(icon(glyph, colors()["text"], 20), label, self)
            a.setCheckable(True)
            a.setToolTip(tip)
            a.triggered.connect(lambda _c=False, n=name: self.set_tool(n))
            if key:
                a.setShortcut(QKeySequence(key))
                self.tool_shortcut_actions.append(a)
            self.tool_group.addAction(a)
            self.tool_actions[name] = a
            self.doc_actions.append(a)
            self.addAction(a)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        f = mb.addMenu("&File")
        f.addAction(self.a_open)
        self.recent_menu = f.addMenu("Open &recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        f.addSeparator()
        for a in (self.a_save, self.a_save_as, self.a_export):
            f.addAction(a)
        self.export_menu = f.addMenu("Export a&s")
        self.export_menu.aboutToShow.connect(lambda: self._fill_export_menu(self.export_menu))
        self.doc_actions.append(self.export_menu.menuAction())
        f.addSeparator()
        f.addAction(self.a_print)
        f.addSeparator()
        for a in (self.a_props, self.a_protect):
            f.addAction(a)
        f.addSeparator()
        f.addAction(self.a_close)
        f.addAction(self.a_exit)
        e = mb.addMenu("&Edit")
        for a in (self.a_undo, self.a_redo, None, self.a_cut, self.a_copy, self.a_paste, self.a_dup, self.a_delete,
                  None, self.a_select_all, self.a_find, None, self.a_front, self.a_back):
            e.addSeparator() if a is None else e.addAction(a)
        ins = mb.addMenu("&Insert")
        ins.addAction(self.tool_actions["text"])
        for a in (self.a_image, self.a_sign):
            ins.addAction(a)
        ins.addSeparator()
        for n in ("rect", "ellipse", "line", "arrow", "ink", "whiteout", "note", "link"):
            ins.addAction(self.tool_actions[n])
        ins.addSeparator()
        for a in (self.a_page_numbers, self.a_watermark, None, self.a_blank, self.a_insert_file):
            ins.addSeparator() if a is None else ins.addAction(a)
        t = mb.addMenu("&Tools")
        for n in ("select", "edit", "text", "highlight", "underline", "strikeout", "redact", "hand"):
            t.addAction(self.tool_actions[n])
        v = mb.addMenu("&View")
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_actual, self.a_fit_w, self.a_fit_p, None, self.a_panel, self.a_marks):
            v.addSeparator() if a is None else v.addAction(a)
        p = mb.addMenu("&Pages")
        for a in (self.a_rot_l, self.a_rot_r, None, self.a_dup_page, self.a_del_page, None, self.a_up, self.a_down,
                  None, self.a_blank, self.a_insert_file, self.a_extract):
            p.addSeparator() if a is None else p.addAction(a)
        h = mb.addMenu("&Help")
        h.addAction(self.a_logs)
        h.addAction(self.a_about)

    def _build_toolbars(self) -> None:
        top = QToolBar("File")
        top.setMovable(False)
        top.setIconSize(QSize(18, 18))
        top.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        for a in (self.a_open, self.a_save, self.a_print):
            top.addAction(a)
        self.export_btn = QToolButton()
        self.export_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.export_btn.setPopupMode(QToolButton.MenuButtonPopup)
        self.export_btn.setDefaultAction(self.a_export)
        self.export_btn.setIconSize(QSize(18, 18))
        quick_export = QMenu(self.export_btn)
        quick_export.aboutToShow.connect(lambda: self._fill_export_menu(quick_export))
        self.export_btn.setMenu(quick_export)
        top.addWidget(self.export_btn)
        top.addSeparator()
        top.setToolButtonStyle(Qt.ToolButtonIconOnly)
        for a in (self.a_undo, self.a_redo):
            top.addAction(a)
        top.addSeparator()
        top.addAction(self.a_zoom_out)
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setMinimumWidth(96)
        self.zoom_box.addItems([f"{int(z * 100)}%" for z in ZOOMS] + ["Fit width", "Fit page"])
        self.zoom_box.activated.connect(self._zoom_chosen)
        self.zoom_box.lineEdit().returnPressed.connect(lambda: self._zoom_chosen(-1))
        self.a_zoom_box = top.addWidget(self.zoom_box)
        top.addAction(self.a_zoom_in)
        top.addAction(self.a_fit_w)
        top.addSeparator()
        self.page_box = QLineEdit()
        self.page_box.setFixedWidth(46)
        self.page_box.setAlignment(Qt.AlignCenter)
        self.page_box.returnPressed.connect(self._page_entered)
        self.page_total = QLabel(" / 0 ")
        top.addWidget(QLabel(" Page "))
        self.a_page_box = top.addWidget(self.page_box)
        top.addWidget(self.page_total)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        top.addWidget(spacer)
        top.addAction(self.a_find)
        self.addToolBar(Qt.TopToolBarArea, top)
        self.addToolBarBreak()

        tools = QToolBar("Tools")
        tools.setObjectName("ToolsBar")
        tools.setMovable(False)
        tools.setIconSize(QSize(20, 20))
        tools.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        tools.addAction(self.tool_actions["select"])
        tools.addAction(self.tool_actions["edit"])
        tools.addAction(self.tool_actions["text"])
        tools.addAction(self.a_image)
        tools.addAction(self.a_sign)
        tools.addAction(self.tool_actions["whiteout"])
        self.shapes_btn = self._menu_tool_button(["rect", "ellipse", "line", "arrow"], "Shapes")
        tools.addWidget(self.shapes_btn)
        tools.addAction(self.tool_actions["ink"])
        self.markup_btn = self._menu_tool_button(["highlight", "underline", "strikeout"], "Annotate")
        tools.addWidget(self.markup_btn)
        tools.addAction(self.tool_actions["note"])
        tools.addAction(self.tool_actions["link"])
        tools.addAction(self.tool_actions["redact"])
        self.pages_btn = QToolButton()
        self.pages_btn.setText("Pages")
        self.pages_btn.setIcon(icon("pages", colors()["text"], 20))
        self.pages_btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.pages_btn.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.pages_btn)
        for a in (self.a_rot_l, self.a_rot_r, self.a_dup_page, self.a_del_page, None, self.a_blank, self.a_insert_file,
                  self.a_extract, None, self.a_page_numbers, self.a_watermark):
            menu.addSeparator() if a is None else menu.addAction(a)
        self.pages_btn.setMenu(menu)
        tools.addWidget(self.pages_btn)
        self.addToolBar(Qt.TopToolBarArea, tools)
        self.tools_bar = tools
        self.addToolBarBreak()
        self.prop_bar_holder = None

    def _menu_tool_button(self, names: list[str], label: str) -> QToolButton:
        b = QToolButton()
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setPopupMode(QToolButton.MenuButtonPopup)
        menu = QMenu(b)
        for n in names:
            menu.addAction(self.tool_actions[n])
        b.setMenu(menu)
        b.setDefaultAction(self.tool_actions[names[0]])
        b.setProperty("names", names)
        b.setProperty("label", label)
        return b

    def _build_start_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Central")
        outer = QVBoxLayout(page)
        outer.addStretch(1)
        card = QFrame()
        card.setObjectName("DropZone")
        card.setMaximumWidth(720)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(40, 34, 40, 30)
        lay.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(QSize(64, 64)))
        logo.setAlignment(Qt.AlignCenter)
        title = QLabel(APP_NAME)
        title.setObjectName("DropTitle")
        title.setAlignment(Qt.AlignCenter)
        sub = QLabel("Edit text, add pictures and signatures, fill forms, highlight, comment and organise pages.\n"
                     "Open PDF, Word, Excel, CSV, PowerPoint, text, web and picture files — and export your work\n"
                     "as PDF, Word, Excel, CSV, PowerPoint, text or pictures.")
        sub.setObjectName("DropHint")
        sub.setAlignment(Qt.AlignCenter)
        open_btn = QPushButton("  Open a file")
        open_btn.setObjectName("Primary")
        open_btn.setIcon(icon("open", "#FFFFFF", 16))
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(self.open_dialog)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(open_btn)
        row.addStretch(1)
        drop = QLabel("or drag a file onto this window")
        drop.setObjectName("DropHint")
        drop.setAlignment(Qt.AlignCenter)
        self.recent_list = QListWidget()
        self.recent_list.setMaximumHeight(170)
        self.recent_list.itemActivated.connect(lambda it: self.open_file(it.data(Qt.UserRole)))
        self.recent_list.itemClicked.connect(lambda it: self.open_file(it.data(Qt.UserRole)))
        self.recent_label = QLabel("Recent files")
        self.recent_label.setObjectName("SectionTitle")
        for w in (logo, title, sub):
            lay.addWidget(w)
        lay.addSpacing(8)
        lay.addLayout(row)
        lay.addWidget(drop)
        lay.addSpacing(10)
        lay.addWidget(self.recent_label)
        lay.addWidget(self.recent_list)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(card, 4)
        h.addStretch(1)
        outer.addLayout(h)
        outer.addStretch(2)
        self._fill_recent_list()
        return page

    def _fill_recent_list(self) -> None:
        self.recent_list.clear()
        recent = [p for p in self.settings.get("recent", []) if Path(p).exists()]
        for p in recent:
            item = QListWidgetItem(icon("page", colors()["muted"], 16), f"{Path(p).name}    —  {Path(p).parent}")
            item.setData(Qt.UserRole, p)
            self.recent_list.addItem(item)
        self.recent_list.setVisible(bool(recent))
        self.recent_label.setVisible(bool(recent))

    def _fill_recent(self) -> None:
        self.recent_menu.clear()
        recent = [p for p in self.settings.get("recent", []) if Path(p).exists()]
        for p in recent:
            self.recent_menu.addAction(Path(p).name, lambda path=p: self.open_file(path)).setToolTip(p)
        if not recent:
            a = self.recent_menu.addAction("(no recent files)")
            a.setEnabled(False)

    # ================================================================== document lifecycle
    def ask_password(self, name: str, retry: bool) -> str | None:
        text = ("Wrong password. Try again:" if retry else f"“{name}” is protected. Enter its password:")
        pw, ok = QInputDialog.getText(self, "Password required", text, QLineEdit.Password)
        return pw if ok else None

    def open_dialog(self) -> None:
        if self._busy or not self.maybe_save():
            return
        start = self.settings.get("last_dir") or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open", start, filetypes.open_filter())
        if path:
            self.open_file(path, ask=False)

    def open_file(self, path: str, ask: bool = True) -> bool:
        path = str(path)
        if self._busy or (ask and not self.maybe_save()):
            return False
        p = Path(path)
        if not p.is_file():
            QMessageBox.warning(self, APP_NAME, f"File not found:\n{path}")
            return False
        self.settings.set("last_dir", str(p.parent))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if p.suffix.lower() in PYMUPDF_EXTS:
                doc = EditorDocument.open(p, self.ask_password)
            else:
                data = self._convert_to_pdf(p)
                if data is None:
                    return False
                doc = EditorDocument.from_bytes(data, p.stem + ".pdf", None, self.ask_password)
                doc.display_name = p.stem + ".pdf"
        except PasswordRequired:
            return False
        except Exception as exc:
            log.exception("could not open %s", path)
            QMessageBox.warning(self, APP_NAME, f"This file could not be opened.\n\n{exc}")
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self.set_document(doc)
        if doc.path:
            self.settings.add_recent(str(doc.path))
        elif p.suffix.lower() != ".pdf":
            self.status(f"“{p.name}” was converted to PDF. Use Save As to keep it.")
        return True

    def _run_job(self, label: str, job, failure: str):
        """Run ``job(progress, cancel_event)`` on a worker thread behind a cancellable progress box.

        Returns what the job returned, or None when it failed (the user was told why) or was cancelled.
        """
        from ..core import engine
        from ..core.errors import ConversionCancelled

        result: dict = {}
        state = {"fraction": 0.0, "text": label}
        cancel = threading.Event()

        def report(fraction, message):  # called on the worker thread: only store, the GUI thread shows it
            if fraction is not None:
                state["fraction"] = float(fraction)
            if message:
                state["text"] = str(message)

        def work():
            try:
                result["value"] = job(report, cancel)
            except BaseException as exc:  # noqa: BLE001
                result["error"] = exc

        progress = QProgressDialog(label, "Cancel", 0, 1000, self)
        progress.setWindowTitle(APP_NAME)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(300)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        finished = []

        def user_cancelled():
            if not finished:  # closing the box ourselves also emits "canceled": that is not the user's doing
                cancel.set()

        progress.canceled.connect(user_cancelled)
        loop = QEventLoop()
        worker = threading.Thread(target=work, daemon=True)
        poll = QTimer()  # wakes the loop from the GUI thread; timers never fire in plain Python threads
        poll.setInterval(40)

        def tick():
            if not worker.is_alive():
                loop.quit()
            elif not cancel.is_set():
                progress.setLabelText(f"{label}\n{state['text']}" if state["text"] != label else label)
                progress.setValue(min(999, int(state["fraction"] * 1000)))

        poll.timeout.connect(tick)
        had_cursor = QApplication.overrideCursor() is not None
        if had_cursor:
            QApplication.restoreOverrideCursor()  # a busy cursor over the Cancel button would be misleading
        self._busy = True
        try:
            worker.start()
            poll.start()
            loop.exec()
        finally:
            poll.stop()
            finished.append(True)
            progress.close()
            progress.deleteLater()
            self._busy = False
            if had_cursor:
                QApplication.setOverrideCursor(Qt.WaitCursor)
        if "error" in result:
            exc = result["error"]
            if not isinstance(exc, ConversionCancelled) and not cancel.is_set():
                log.warning("%s %s", failure, exc, exc_info=exc)
                QMessageBox.warning(self, APP_NAME, f"{failure}\n\n{engine.friendly_error(exc)}")
            return None
        return result.get("value")

    def _convert_to_pdf(self, path: Path) -> bytes | None:
        """Convert Word/Excel/CSV/PowerPoint/... to PDF with the File Conversion Tool engine."""
        from ..core import engine
        from ..core.formats import detect_format

        fmt = detect_format(path)
        if not fmt or "pdf" not in engine.outputs_for(fmt):
            QMessageBox.warning(self, APP_NAME, f"“{path.name}” can't be opened as a PDF.")
            return None
        tmp = Path(tempfile.mkdtemp(prefix="pdfedit_conv_"))
        try:
            res = self._run_job(
                f"Converting “{path.name}” to PDF…",
                lambda report, cancel: engine.convert_file(path, "pdf", output_dir=tmp, progress=report, cancel_event=cancel),
                "Converting to PDF failed:")
            return res.outputs[0].read_bytes() if res is not None else None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def set_document(self, doc: EditorDocument) -> None:
        old = self.stack.currentWidget() if self.stack.currentWidget() is not self.start_page else None
        if self.editor is not None:
            self.editor.finish_text_edit()
            self._dispose_editor()
        self.editor = Editor(doc, self)
        self.editor.parent_widget = self
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.prop_bar = PropertyBar(self.editor, page)
        self.find_bar = FindBar(self.editor, page)
        self.find_bar.hide()
        self.view = EditorView(self.editor)
        self.pages_panel = PagesPanel(self.editor)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.pages_panel)
        split.addWidget(self.view)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        split.setSizes([self.pages_panel.minimumWidth(), 4000])
        lay.addWidget(self.prop_bar)
        lay.addWidget(self.find_bar)
        lay.addWidget(split, 1)
        self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        if old is not None:
            self.stack.removeWidget(old)
            old.deleteLater()
        self.editor.attach(self.view)
        self.pages_panel.setVisible(self.a_panel.isChecked())
        self.pages_panel.rebuild()
        self.editor.document_changed.connect(self._document_structure_changed)
        self.editor.stack.cleanChanged.connect(self._stack_changed)
        self.editor.stack.indexChanged.connect(self._stack_changed)
        self.editor.status_message.connect(self.status)
        self.editor.tool_changed.connect(self._tool_changed)
        self.editor.text_editing_changed.connect(self._text_editing)
        self.editor.open_requested.connect(self._open_requested)
        self.editor.selection_changed.connect(self._update_enabled)
        self.view.zoom_changed.connect(self._zoom_changed)
        self.view.current_page_changed.connect(self._page_changed)
        self.pages_panel.page_activated.connect(self.view.go_to_page)
        self.pages_panel.context_requested.connect(self._pages_menu)
        self._update_enabled()
        self._update_title()
        self._tool_changed("select")
        QTimer.singleShot(0, lambda: (self.view.fit("width"), self.view.setFocus(), self._page_changed(0)))

    def _dispose_editor(self) -> None:
        old = self.editor
        if old is None:
            return
        old.blockSignals(True)
        old.stack.blockSignals(True)
        try:
            old.stack.cleanChanged.disconnect(self._stack_changed)
            old.stack.indexChanged.disconnect(self._stack_changed)
        except (RuntimeError, TypeError):
            pass
        old.deleteLater()

    def _stack_changed(self, *_args) -> None:
        self._update_title()
        self._update_enabled()
        self._refresh_thumb_current()

    def close_document(self) -> None:
        if not self.maybe_save():
            return
        if self.editor is not None:
            self._dispose_editor()
            cur = self.stack.currentWidget()
            self.stack.setCurrentWidget(self.start_page)
            if cur is not self.start_page:
                self.stack.removeWidget(cur)
                cur.deleteLater()
        self.editor = None
        self.view = None
        self._fill_recent_list()
        self._update_enabled()
        self._update_title()

    def maybe_save(self) -> bool:
        if self.editor is None:
            return True
        self.editor.finish_text_edit()
        if self.editor.stack.isClean():
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(APP_NAME)
        box.setText(f"Save the changes to “{self.editor.doc.display_name}”?")
        box.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Save)
        answer = box.exec()
        if answer == QMessageBox.Save:
            return self.save()
        return answer == QMessageBox.Discard

    def _open_requested(self, path: str) -> None:
        if Path(path).suffix.lower() == ".pdf" and self.editor is not None:
            box = QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText(f"What do you want to do with “{Path(path).name}”?")
            insert = box.addButton("Insert its pages", QMessageBox.AcceptRole)
            open_b = box.addButton("Open it", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is insert:
                self._insert_path(Path(path), self._current_index() + 1)
            elif box.clickedButton() is open_b:
                self.open_file(path)
            return
        self.open_file(path)

    # ================================================================== saving / printing
    def save(self) -> bool:
        if self.editor is None:
            return False
        if self.editor.doc.path is None:
            return self.save_as()
        return self._save_to(self.editor.doc.path)

    def save_as(self) -> bool:
        """Save the PDF under a new name. Choosing another file type (Word, Excel, CSV, ...) exports a copy instead."""
        if self.editor is None or self._busy:
            return False
        doc = self.editor.doc
        base = doc.path or Path(self.settings.get("last_dir") or Path.home()) / doc.display_name
        pdf_filter = "PDF files (*.pdf)"
        filters = [pdf_filter] + [filetypes.file_filter(f) for f in filetypes.export_formats()]
        path, chosen = QFileDialog.getSaveFileName(self, "Save as", str(Path(base).with_suffix(".pdf")), ";;".join(filters), pdf_filter)
        if not path:
            return False
        fmt = filetypes.format_for_path(path, chosen)
        if fmt is None:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            return self._save_to(Path(path))
        # another file type: write a converted copy; the open document stays a PDF with its changes
        self.export_to(filetypes.with_extension(path, fmt), fmt.key, filetypes.export_options(dpi=self.settings.get("export_dpi", 150)))
        return False

    def _save_to(self, path: Path) -> bool:
        progress = QProgressDialog("Saving…", None, 0, max(1, len(self.editor.doc.pages)), self)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(400)

        def step(i, total):
            progress.setValue(i)
            QApplication.processEvents()

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.editor.save(path, step)
        except PermissionError:
            QMessageBox.warning(self, APP_NAME, f"Could not save to\n{path}\n\nThe file may be open in another program. Close it there, or use Save As.")
            return False
        except Exception as exc:
            log.exception("save failed")
            QMessageBox.warning(self, APP_NAME, f"Saving failed:\n{exc}")
            return False
        finally:
            QApplication.restoreOverrideCursor()
            progress.close()
        self.settings.add_recent(str(path))
        self.settings.set("last_dir", str(Path(path).parent))
        self._update_title()
        self.status(f"Saved to {path}")
        return True

    def print_doc(self) -> None:
        if self.editor is None:
            return
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter

        printer = QPrinter(QPrinter.HighResolution)
        printer.setDocName(self.editor.doc.display_name)
        dlg = QPrintDialog(printer, self)
        dlg.setMinMax(1, len(self.editor.doc.pages))
        if dlg.exec() != QPrintDialog.Accepted:
            return
        first = last = None
        if printer.printRange() == QPrinter.PageRange:
            first, last = printer.fromPage(), printer.toPage()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._print_to(printer, first, last)
            self.status("Sent to the printer.")
        except Exception as exc:
            log.exception("printing failed")
            QMessageBox.warning(self, APP_NAME, f"Printing failed:\n{exc}")
        finally:
            QApplication.restoreOverrideCursor()

    def _print_to(self, printer, first: int | None = None, last: int | None = None) -> int:
        """Print the edited document (all changes applied) to a QPrinter. Returns the pages printed."""
        import pymupdf

        doc = pymupdf.open("pdf", self.editor.flattened_bytes())
        first = max(1, first or 1)
        last = min(doc.page_count, last or doc.page_count)
        painter = QPainter(printer)
        dpi = min(300, max(96, printer.resolution()))
        count = 0
        try:
            for n in range(first - 1, last):
                if count:
                    printer.newPage()
                pix = doc[n].get_pixmap(dpi=dpi, alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
                target = painter.viewport()
                size = img.size()
                size.scale(target.size(), Qt.KeepAspectRatio)
                painter.drawImage((target.width() - size.width()) // 2, (target.height() - size.height()) // 2,
                                  img.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                count += 1
        finally:
            painter.end()
            doc.close()
        return count

    # ================================================================== exporting
    def _fill_export_menu(self, menu: QMenu) -> None:
        """List the file types the document can be exported to (asked from the converter, so only what works here)."""
        menu.clear()
        formats = filetypes.export_formats()
        if not formats:
            menu.addAction("(no export types available)").setEnabled(False)
            return
        group, pictures = None, None
        for fmt in formats:
            if group is not None and fmt.group != group:
                menu.addSeparator()
            group = fmt.group
            target = menu
            if fmt.is_picture:
                if pictures is None:
                    pictures = menu.addMenu("Pictures (one per page)")
                target = pictures
            target.addAction(fmt.title, lambda _checked=False, key=fmt.key: self.export_dialog(key))

    def export_dialog(self, fmt_key: str | None = None) -> bool:
        """Ask for the file type, the pages and the file name, then export the edited document."""
        if self.editor is None or self._busy:
            return False
        self.editor.finish_text_edit()
        formats = filetypes.export_formats()
        if not formats:
            QMessageBox.warning(self, APP_NAME, "No export types are available on this PC.")
            return False
        wanted = fmt_key if isinstance(fmt_key, str) else self.settings.get("export_format")
        dlg = ExportDialog(formats, wanted, len(self.editor.doc.pages), self._current_index() + 1,
                           self.settings.get("export_dpi", 150), self)
        accepted = dlg.exec()
        choice = dlg.choice() if accepted else None
        dlg.deleteLater()
        if not choice:
            return False
        fmt = choice["format"]
        doc = self.editor.doc
        folder = doc.path.parent if doc.path else Path(self.settings.get("last_dir") or Path.home())
        default = folder / f"{Path(doc.display_name).stem}.{fmt.ext}"
        path, _ = QFileDialog.getSaveFileName(self, f"Export as {fmt.label}", str(default), filetypes.file_filter(fmt))
        if not path:
            return False
        self.settings.set("export_format", fmt.key)
        if fmt.uses_dpi:
            self.settings.set("export_dpi", choice["dpi"])
        options = filetypes.export_options(pages=choice["pages"], dpi=choice["dpi"], delimiter=choice["delimiter"],
                                           all_tables=choice["all_tables"])
        return self.export_to(filetypes.with_extension(path, fmt), fmt.key, options)

    def export_to(self, path: Path, fmt_key: str, options, announce: bool = True) -> bool:
        """Write the edited document (every change applied) to ``path`` as another file type. True when it worked."""
        fmt = filetypes.format_by_key(fmt_key)
        if self.editor is None or self._busy or fmt is None:
            return False
        self.editor.finish_text_edit()
        try:
            data = self.editor.flattened_bytes()
        except Exception as exc:  # noqa: BLE001
            log.exception("could not prepare the document for export")
            QMessageBox.warning(self, APP_NAME, f"The document could not be prepared for export:\n{exc}")
            return False
        path = Path(path)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = self._run_job(f"Exporting as {fmt.label}…",
                                   lambda report, cancel: filetypes.run_export(data, path, fmt.key, options, report, cancel),
                                   "Exporting failed.")
        finally:
            QApplication.restoreOverrideCursor()
        if result is None:
            return False
        self.settings.set("last_dir", str(path.parent))
        self.status(f"Exported to {result.location}")
        if announce:
            self._announce_export(result)
        return True

    def _announce_export(self, result) -> None:
        many = len(result.outputs) > 1
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle(APP_NAME)
        box.setText(f"Exported {len(result.outputs)} files to the folder:\n{result.location}" if many
                    else f"Exported to:\n{result.location}")
        if result.warnings:
            box.setInformativeText("\n".join(dict.fromkeys(result.warnings)))
        open_btn = box.addButton("Open", QMessageBox.AcceptRole)
        show_btn = box.addButton("Show in folder", QMessageBox.ActionRole)
        box.addButton("Close", QMessageBox.RejectRole)
        box.setDefaultButton(open_btn)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        if clicked is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.location)))
        elif clicked is show_btn:
            if result.location.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.location)))
            else:
                subprocess.Popen(f'explorer /select,"{result.location}"')

    # ================================================================== inserting
    def insert_image(self) -> None:
        if self.editor is None:
            return
        start = self.settings.get("image_dir") or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Add picture", start,
                                              "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff *.heic *.heif *.avif *.ico);;All files (*.*)")
        if path:
            self.settings.set("image_dir", str(Path(path).parent))
            self.editor.place_image(Path(path).read_bytes())

    def insert_signature(self) -> None:
        if self.editor is None:
            return
        dlg = SignatureDialog(self)
        if dlg.exec() and dlg.result_data:
            self.editor.place_image(dlg.result_data, width=160, label="Add signature")
            self.status("Drag the signature where you want it; drag a corner to resize it.")

    def insert_file(self) -> None:
        if self.editor is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Insert pages from", self.settings.get("last_dir") or str(Path.home()), filetypes.open_filter())
        if path:
            self._insert_path(Path(path), self._current_index() + 1)

    def _insert_path(self, path: Path, index: int) -> None:
        try:
            if self._busy:
                return
            if path.suffix.lower() in PYMUPDF_EXTS:
                n = self.editor.insert_file(path, index, self.ask_password)
            else:
                data = self._convert_to_pdf(path)
                if data is None:
                    return
                n = self.editor.insert_file(path, index, self.ask_password, data=data)
            self.status(f"Inserted {n} page(s) from {path.name}.")
        except PasswordRequired:
            return
        except Exception as exc:
            QMessageBox.warning(self, APP_NAME, f"Could not insert pages:\n{exc}")

    def page_numbers(self) -> None:
        if self.editor is None:
            return
        idx = font_index()
        dlg = PageNumbersDialog(len(self.editor.doc.pages), idx.families(), idx.default_family(), self)
        if dlg.exec():
            n = self.editor.add_page_numbers(dlg.settings())
            self.status(f"Added page numbers to {n} page(s).")

    def watermark(self) -> None:
        if self.editor is None:
            return
        idx = font_index()
        dlg = WatermarkDialog(idx.families(), idx.default_family(), self)
        if dlg.exec():
            n = self.editor.add_watermark(dlg.settings())
            self.status(f"Added a watermark to {n} page(s).")

    def extract_pages(self) -> None:
        if self.editor is None:
            return
        ids = self._selected_pages()
        base = (self.editor.doc.path or Path(self.settings.get("last_dir") or Path.home()) / self.editor.doc.display_name)
        path, _ = QFileDialog.getSaveFileName(self, f"Save {len(ids)} page(s) as", str(Path(base).with_name(Path(base).stem + " (pages).pdf")), "PDF files (*.pdf)")
        if path:
            try:
                self.editor.extract_pages(ids, Path(path))
                self.status(f"Saved {len(ids)} page(s) to {path}")
            except Exception as exc:
                QMessageBox.warning(self, APP_NAME, f"Could not save the pages:\n{exc}")

    def document_properties(self) -> None:
        if self.editor is None:
            return
        doc = self.editor.doc
        info = f"{len(doc.pages)} page(s)" + (f" · {doc.path}" if doc.path else "")
        dlg = PropertiesDialog(doc.metadata(), info, self)
        if dlg.exec():
            doc.meta_override = dlg.values()
            self.editor.stack.resetClean()
            self.status("Properties will be saved with the document.")
            self._update_title()

    def protect(self) -> None:
        if self.editor is None:
            return
        doc = self.editor.doc
        dlg = PasswordDialog(bool(doc.encryption), self)
        if dlg.exec():
            doc.encryption = None if dlg.remove else (dlg.password(), dlg.password())
            self.status("Password removed when you save." if dlg.remove else "The PDF will be password-protected when you save.")
            self.editor.stack.resetClean()
            self._update_title()

    # ================================================================== pages
    def _selected_pages(self) -> list[str]:
        if self.editor is None:
            return []
        ids = self.pages_panel.selected_ids() if self.pages_panel.isVisible() else []
        if not ids:
            idx = self._current_index()
            ids = [self.editor.doc.pages[idx].id] if 0 <= idx < len(self.editor.doc.pages) else []
        return ids

    def _current_index(self) -> int:
        return self.view.current_page_index() if self.view else 0

    def _rotate(self, delta: int) -> None:
        if self.editor:
            self.editor.rotate_pages(self._selected_pages(), delta)

    def delete_pages(self) -> None:
        if self.editor is None:
            return
        ids = self._selected_pages()
        if len(ids) > 1 and QMessageBox.question(self, APP_NAME, f"Delete {len(ids)} pages?") != QMessageBox.Yes:
            return
        self.editor.delete_pages(ids)

    def _pages_menu(self, global_pos) -> None:
        menu = QMenu(self)
        for a in (self.a_rot_l, self.a_rot_r, None, self.a_dup_page, self.a_del_page, None, self.a_up, self.a_down,
                  None, self.a_blank, self.a_insert_file, self.a_extract):
            menu.addSeparator() if a is None else menu.addAction(a)
        menu.exec(global_pos)

    def _document_structure_changed(self) -> None:
        self.pages_panel.rebuild()
        self.page_total.setText(f" / {len(self.editor.doc.pages)} ")
        self._update_title()

    def _refresh_thumb_current(self) -> None:
        if self.editor and self.view:
            idx = self._current_index()
            if 0 <= idx < len(self.editor.doc.pages):
                self.pages_panel.refresh_page(self.editor.doc.pages[idx].id)

    # ================================================================== tools / state
    def set_tool(self, name: str) -> None:
        if self.editor is not None:
            self.editor.set_tool(name)

    def _tool_changed(self, name: str) -> None:
        a = self.tool_actions.get(name)
        if a is not None and not a.isChecked():
            a.setChecked(True)
        for btn in (self.shapes_btn, self.markup_btn):
            names = btn.property("names")
            if name in names:
                btn.setDefaultAction(self.tool_actions[name])

    def _text_editing(self, editing: bool) -> None:
        for a in self.edit_shortcut_actions + self.tool_shortcut_actions:
            a.setEnabled(not editing and self.editor is not None)
        self._update_enabled()

    def _toggle_format(self, key: str) -> None:
        if self.editor is None:
            return
        bar = self.prop_bar
        button = {"bold": bar.bold, "italic": bar.italic, "underline": bar.underline}[key]
        value = not button.isChecked()
        button.setChecked(value)
        self.editor.apply_style({key: value})

    def _toggle_panel(self) -> None:
        if self.editor is not None:
            self.pages_panel.setVisible(self.a_panel.isChecked())

    def _toggle_marks(self) -> None:
        if self.editor is not None:
            self.editor.show_edit_marks = self.a_marks.isChecked()
            self.view.viewport().update()

    def _zoom_changed(self, zoom: float) -> None:
        text = f"{zoom * 100:.0f}%"
        self.zoom_box.setEditText(text)
        self.status_zoom.setText(text + "  ")

    def _zoom_chosen(self, index: int) -> None:
        if self.view is None:
            return
        text = self.zoom_box.currentText().strip().lower() if index >= 0 else self.zoom_box.lineEdit().text().strip().lower()
        if "width" in text:
            self.view.fit("width")
        elif "page" in text:
            self.view.fit("page")
        else:
            try:
                self.view.set_zoom(float(text.rstrip("%")) / 100)
            except ValueError:
                pass
        self.view.setFocus()

    def _page_changed(self, index: int) -> None:
        if self.editor is None:
            return
        total = len(self.editor.doc.pages)
        self.page_box.setText(str(index + 1))
        self.page_total.setText(f" / {total} ")
        self.status_page.setText(f"Page {index + 1} of {total}   ")
        self.pages_panel.set_current(index)

    def _page_entered(self) -> None:
        try:
            n = int(self.page_box.text()) - 1
        except ValueError:
            return
        if self.view:
            self.view.go_to_page(n)
            self.view.setFocus()

    def show_find(self) -> None:
        if self.editor is not None:
            self.find_bar.open_bar()

    def status(self, text: str) -> None:
        self.status_hint.setText("  " + text)

    def _update_enabled(self) -> None:
        has_doc = self.editor is not None
        for a in self.doc_actions:
            a.setEnabled(has_doc)
        for w in (self.zoom_box, self.page_box):
            w.setEnabled(has_doc)
        for btn in (getattr(self, "shapes_btn", None), getattr(self, "markup_btn", None), getattr(self, "pages_btn", None),
                    getattr(self, "export_btn", None)):
            if btn is not None:
                btn.setEnabled(has_doc)
        if has_doc:
            editing = self.editor.editing_item is not None
            for a in self.edit_shortcut_actions + self.tool_shortcut_actions:
                a.setEnabled(not editing)
            has_sel = bool(self.view and self.view.selected_object_items())
            for a in (self.a_cut, self.a_copy, self.a_dup, self.a_delete, self.a_front, self.a_back):
                a.setEnabled(has_sel and not editing)
            self.a_undo.setEnabled(not editing and self.editor.stack.canUndo())
            self.a_redo.setEnabled(not editing and self.editor.stack.canRedo())
            for a in (self.a_bold, self.a_italic, self.a_underline):
                a.setEnabled(editing or any(it.obj.kind == "text" for it in (self.view.selected_object_items() if self.view else [])))

    def _update_title(self) -> None:
        if self.editor is None:
            self.setWindowTitle(APP_NAME)
            return
        modified = not self.editor.stack.isClean()
        dot = "• " if modified else ""
        self.setWindowTitle(f"{dot}{self.editor.doc.display_name} — {APP_NAME}")
        self.a_undo.setEnabled(self.editor.editing_item is None and self.editor.stack.canUndo())
        self.a_redo.setEnabled(self.editor.editing_item is None and self.editor.stack.canRedo())
        if self.editor.stack.undoText():
            self.a_undo.setToolTip(f"Undo {self.editor.stack.undoText()} (Ctrl+Z)")

    # ================================================================== misc
    def about(self) -> None:
        from .. import __version__

        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<h3>{APP_NAME}</h3><p>Part of File Conversion Tool {__version__}.</p>"
                          "<p>Edit text and pictures, add text, signatures, shapes, drawings, highlights, notes and links, "
                          "fill forms, redact, add page numbers and watermarks, and organise pages — all offline.</p>"
                          "<p>Built with Qt (PySide6) and PyMuPDF.</p>")

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        urls = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if not urls:
            return
        path = urls[0]
        if self.editor is not None and Path(path).suffix.lower() in IMAGE_EXTS:
            self.editor.place_image(Path(path).read_bytes())
        else:
            self.open_file(path)
        event.acceptProposedAction()

    def closeEvent(self, event) -> None:
        if self._busy or not self.maybe_save():
            event.ignore()
            return
        self.settings.set("geometry", bytes(self.saveGeometry().toBase64()).decode("ascii"))
        event.accept()
