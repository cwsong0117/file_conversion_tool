"""Editor controller: owns the document and undo stack, and performs every edit."""

from __future__ import annotations


import io

import logging
from pathlib import Path

import pymupdf
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QBrush, QColor, QFont, QImage, QPixmap, QTextBlockFormat, QTextCharFormat, QTextCursor,
                           QUndoStack)
from PySide6.QtWidgets import QApplication, QGraphicsProxyWidget, QInputDialog, QLineEdit, QMenu, QPlainTextEdit

from . import textlayout as tl
from .commands import UNSET, AddObjects, ChangeObjects, RemoveObjects, ReorderObjects, RotatePages, SetFormValue, SetPages
from .fonts import font_index
from .items import ObjectItem, TextItem
from .model import EditObject, PageModel, Removal, make_run
from .pdfdoc import EditorDocument, PageImage, TextLine, removal_rect_for_line, to_pdf_bytes
from .tools import make_tool

log = logging.getLogger("fileconverter")
_CLIPBOARD: dict = {}  # copied objects (shared by all editor windows of this process)
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".jfif", ".bmp", ".gif", ".webp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".ico"}


def extract_image_png(doc, xref: int) -> bytes:
    """Bytes of an embedded image, with its transparency mask applied."""
    info = None
    try:
        info = doc.extract_image(xref)
    except Exception:
        info = None
    smask = (info or {}).get("smask", 0)
    if info and not smask and info.get("ext") in ("jpeg", "jpg", "png") and (info.get("colorspace", 3) or 3) <= 3:
        return info["image"]
    pix = pymupdf.Pixmap(doc, xref)
    if smask:
        try:
            pix = pymupdf.Pixmap(pix, pymupdf.Pixmap(doc, smask))
        except Exception:
            log.debug("could not apply image mask", exc_info=True)
    if pix.colorspace is not None and pix.colorspace.n > 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    return pix.tobytes("png")


def normalise_image(data: bytes) -> bytes:
    """PNG/JPEG bytes Qt and PyMuPDF both understand (HEIC, AVIF, WebP, TIFF... are converted)."""
    if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":
        return data
    from PIL import Image, ImageOps

    from ..converters.image import ensure_plugins

    ensure_plugins()
    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im) or im
    if im.mode not in ("RGB", "RGBA", "L", "LA"):
        im = im.convert("RGBA")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def truthy(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() not in ("", "off", "no", "false", "0")
    return bool(value)


class Editor(QObject):
    selection_changed = Signal()
    document_changed = Signal()
    text_editing_changed = Signal(bool)
    live_changed = Signal()
    status_message = Signal(str)
    open_requested = Signal(str)
    tool_changed = Signal(str)

    def __init__(self, doc: EditorDocument, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.stack = QUndoStack(self)
        self.stack.setUndoLimit(300)
        self.view = None
        self.editing_item: TextItem | None = None
        self.show_edit_marks = True
        self.tool_name = "select"
        idx = font_index()
        self.style = {
            "font": idx.default_family(), "size": 12.0, "bold": False, "italic": False, "underline": False,
            "text_color": "#000000", "align": "left",
            "stroke": "#2563EB", "fill": None, "stroke_width": 2.0, "opacity": 1.0,
            "ink_color": "#2563EB", "ink_width": 2.5,
            "highlight": "#FFE600", "underline_color": "#2563EB", "strikeout_color": "#DC2626",
            "note_color": "#FFD23F", "whiteout": "#FFFFFF", "redact": "#000000",
        }
        self._pixmaps: dict[str, QPixmap] = {}
        self._form_proxy = None
        self.parent_widget = None

    # ------------------------------------------------------------------ wiring
    def attach(self, view) -> None:
        self.view = view
        view.scene().selectionChanged.connect(self.selection_changed)
        view.rebuild()
        self.set_tool("select")

    def set_tool(self, name: str) -> None:
        self.finish_text_edit()
        if self.view.tool is not None:
            self.view.tool.deactivate()
        self.view.tool = make_tool(name, self.view, self)
        self.view.tool.activate()
        self.tool_name = name
        self.tool_changed.emit(name)
        if self.view.tool.hint:
            self.status_message.emit(self.view.tool.hint)

    def request_tool(self, name: str) -> None:
        self.set_tool(name)

    def page(self, page_id: str) -> PageModel | None:
        return self.doc.page_by_id(page_id)

    def current_page_item(self):
        if not self.view or not self.view.ordered:
            return None
        return self.view.ordered[max(0, self.view.current_page_index())]

    # ------------------------------------------------------------------ change notifications
    def page_changed(self, page_id: str, rerender: bool = False, select=None) -> None:
        it = self.view.page_item(page_id) if self.view else None
        if it is not None:
            it.sync_objects()
        if rerender and self.view:
            self.view.invalidate_page(page_id)
        if select is not None and self.view:
            self.view.select_ids(page_id, select)
        self.selection_changed.emit()

    def pages_changed(self, focus: int | None = None, rotated=None) -> None:
        self.finish_text_edit()
        if self.view:
            self.view.rebuild()
            if focus is not None:
                QTimer.singleShot(0, lambda: self.view.go_to_page(min(focus, len(self.doc.pages) - 1)))
        self.document_changed.emit()

    def object_live_changed(self, item) -> None:
        self.live_changed.emit()

    # ------------------------------------------------------------------ object helpers
    def push(self, cmd) -> None:
        self.stack.push(cmd)

    def add_objects(self, pm: PageModel, objs: list[EditObject], removals: list[Removal] = (), text: str = "Add") -> None:
        self.push(AddObjects(self, pm.id, [o.to_dict() for o in objs], [r.to_dict() for r in removals], text))

    def change_objects(self, pm: PageModel, pairs: list[tuple[dict, dict]], text: str = "Edit", merge_id: int = -1) -> None:
        pairs = [(b, a) for b, a in pairs if b != a]
        if pairs:
            self.push(ChangeObjects(self, pm.id, pairs, text, merge_id))

    def selected_by_page(self) -> dict[str, list[ObjectItem]]:
        groups: dict[str, list[ObjectItem]] = {}
        for it in self.view.selected_object_items():
            groups.setdefault(it.page_item.pm.id, []).append(it)
        return groups

    def commit_moves(self, moved) -> None:
        groups: dict[str, list] = {}
        for item, delta in moved:
            before = item.obj.to_dict()
            after_obj = item.obj.clone(new_identity=False)
            after_obj.translate(delta.x(), delta.y())
            groups.setdefault(item.page_item.pm.id, []).append((before, after_obj.to_dict()))
        self.stack.beginMacro("Move")
        for pid, pairs in groups.items():
            self.push(ChangeObjects(self, pid, pairs, "Move"))
        self.stack.endMacro()

    def nudge(self, dx: float, dy: float) -> None:
        for pid, items in self.selected_by_page().items():
            pairs = []
            for it in items:
                if not it.movable:
                    continue
                after = it.obj.clone(new_identity=False)
                after.translate(dx, dy)
                pairs.append((it.obj.to_dict(), after.to_dict()))
            if pairs:
                self.push(ChangeObjects(self, pid, pairs, "Nudge", merge_id=101))

    def delete_selected(self) -> None:
        groups = self.selected_by_page()
        if not groups:
            return
        self.stack.beginMacro("Delete")
        for pid, items in groups.items():
            self.push(RemoveObjects(self, pid, [it.obj.id for it in items]))
        self.stack.endMacro()

    def select_all(self) -> None:
        it = self.current_page_item()
        if it:
            self.view.scene().clearSelection()
            for item in it.items.values():
                item.setSelected(True)

    def arrange(self, front: bool) -> None:
        for pid, items in self.selected_by_page().items():
            pm = self.page(pid)
            before = [o.id for o in pm.objects]
            chosen = {it.obj.id for it in items}
            rest = [i for i in before if i not in chosen]
            moved = [i for i in before if i in chosen]
            after = rest + moved if front else moved + rest
            if after != before:
                self.push(ReorderObjects(self, pid, before, after, "Bring to front" if front else "Send to back"))

    # ------------------------------------------------------------------ clipboard
    def copy(self, cut: bool = False) -> bool:
        groups = self.selected_by_page()
        if not groups:
            return False
        objs = [it.obj.to_dict() for items in groups.values() for it in items]
        payload = {"objects": objs, "images": {o["image_key"]: self.doc.images[o["image_key"]]
                                               for o in objs if o.get("image_key") in self.doc.images}}
        # Objects stay in an internal clipboard; only plain text goes to the system clipboard
        # (a Python-owned QMimeData on the clipboard crashes Qt at shutdown).
        texts = [EditObject.from_dict(o).plain_text() for o in objs if o["kind"] == "text"]
        clipboard = QApplication.clipboard()
        if texts:
            clipboard.setText("\n".join(texts))
        else:
            clipboard.clear()
        payload["stamp"] = clipboard.text()
        _CLIPBOARD.clear()
        _CLIPBOARD.update(payload)
        if cut:
            self.delete_selected()
        return True

    def paste(self) -> None:
        mime = QApplication.clipboard().mimeData()
        it = self.current_page_item()
        if it is None or mime is None:
            return
        ours = bool(_CLIPBOARD) and QApplication.clipboard().text() == _CLIPBOARD.get("stamp") and not (
            not _CLIPBOARD.get("stamp") and mime.hasImage())
        if ours:
            payload = _CLIPBOARD
            for key, data in payload.get("images", {}).items():
                self.doc.images.setdefault(key, data)
            objs = []
            for d in payload["objects"]:
                o = EditObject.from_dict(d).clone()
                o.edited = False
                o.translate(12, 12)
                objs.append(o)
            self.add_objects(it.pm, objs, text="Paste")
        elif mime.hasImage():
            img = QImage(mime.imageData())
            if not img.isNull():
                buf = _qimage_png(img)
                self.place_image(buf, it)
        elif mime.hasText() and mime.text().strip():
            rect = self.visible_page_rect(it)
            obj = tl.new_text_object(rect.center().x() - 60, rect.center().y(), self.style["font"], self.style["size"],
                                     self.style["text_color"], rotation=it.pm.rotation, text=mime.text().strip())
            self.add_objects(it.pm, [obj], text="Paste text")

    def duplicate(self) -> None:
        for pid, items in self.selected_by_page().items():
            objs = []
            for i in items:
                o = i.obj.clone()
                o.edited = False
                o.translate(12, 12)
                objs.append(o)
            self.add_objects(self.page(pid), objs, text="Duplicate")

    # ------------------------------------------------------------------ text editing
    def begin_text_edit(self, item: TextItem) -> None:
        if self.editing_item is not None and self.editing_item is not item:
            self.editing_item.finish_edit()
        self.editing_item = item
        self.text_editing_changed.emit(True)

    def end_text_edit(self, item: TextItem, before: dict | None) -> None:
        if self.editing_item is item:
            self.editing_item = None
        self.text_editing_changed.emit(False)
        pm = item.page_item.pm
        after = item.obj.to_dict()
        empty = not item.obj.plain_text().strip()
        if getattr(item, "pending_new", False):
            item.pending_new = False
            if empty:
                pm.objects = [o for o in pm.objects if o.id != item.obj.id]
                self.page_changed(pm.id)
                return
            self.push(AddObjects(self, pm.id, [after], text="Add text", applied=True))
            return
        if getattr(item, "fresh_edit", False):
            item.fresh_edit = False
            if before is not None and before.get("runs") == after.get("runs"):
                # clicked an existing line but changed nothing: put the original back
                cmd = self.stack.command(self.stack.index() - 1)
                if cmd is not None and isinstance(cmd, AddObjects):
                    cmd.undo()  # Qt skips undo() for obsolete commands, so restore the page ourselves first
                    cmd.setObsolete(True)
                    self.stack.undo()  # ...then drop the now-pointless command from the history
                    return
        if before is None:
            return
        if empty and not item.obj.edited:
            item.obj.__dict__.update(EditObject.from_dict(before).__dict__)
            self.push(RemoveObjects(self, pm.id, [item.obj.id], "Delete text"))
            return
        if before != after:
            self.push(ChangeObjects(self, pm.id, [(before, after)], "Edit text"))

    def finish_text_edit(self) -> None:
        if self.editing_item is not None:
            self.editing_item.finish_edit()

    def create_text_at(self, pi, p: QPointF) -> None:
        s = self.style
        rotation = pi.pm.rotation
        dx, dy = tl.rotate_vec(0.0, -s["size"] * 0.6, rotation)
        obj = tl.new_text_object(p.x() + dx, p.y() + dy, s["font"], s["size"], s["text_color"], s["bold"], s["italic"],
                                 s["underline"], rotation, align=s["align"])
        pi.pm.objects.append(obj)
        self.page_changed(pi.pm.id)
        item = pi.items[obj.id]
        item.pending_new = True
        item.start_edit()

    def edit_existing_line(self, pi, line: TextLine, scene_pos: QPointF) -> None:
        obj = tl.object_from_line(line)
        removal = Removal("text", removal_rect_for_line(line), owner=obj.id)
        self.add_objects(pi.pm, [obj], [removal], "Edit text")
        item = pi.items.get(obj.id)
        if item is not None:
            item.fresh_edit = True
            item.start_edit(scene_pos)

    def edit_existing_image(self, pi, img: PageImage) -> None:
        if not img.axis_aligned:
            self.status_message.emit("This picture is rotated or skewed, so it can't be moved. You can cover it with Whiteout.")
            return
        try:
            data = extract_image_png(self.doc.sources[pi.pm.src].doc, img.xref)
        except Exception:
            log.warning("could not extract image %s", img.xref, exc_info=True)
            self.status_message.emit("This picture can't be edited.")
            return
        obj = EditObject(kind="image", rect=tuple(img.bbox), image_key=self.doc.add_image(data), edited=True)
        self.add_objects(pi.pm, [obj], [Removal("image", tuple(img.bbox), xref=img.xref, owner=obj.id)], "Edit picture")
        self.status_message.emit("Drag the picture to move it, drag a corner to resize it, or press Delete to remove it.")

    # ------------------------------------------------------------------ creating objects
    def visible_page_rect(self, pi) -> QRectF:
        """Part of the page currently on screen (unrotated page coordinates)."""
        view_rect = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
        r = pi.content.mapRectFromScene(view_rect).intersected(QRectF(0, 0, pi.pm.width, pi.pm.height))
        return r if r.width() > 20 and r.height() > 20 else QRectF(0, 0, pi.pm.width, pi.pm.height)

    def place_image(self, data: bytes, pi=None, scene_pos: QPointF | None = None, width: float | None = None, label: str = "Add picture") -> None:
        pi = pi or self.current_page_item()
        if pi is None:
            return
        try:
            data = normalise_image(data)
        except Exception:
            self.status_message.emit("That file is not a picture this editor can read.")
            return
        img = QImage.fromData(data)
        if img.isNull():
            self.status_message.emit("That file is not a picture this editor can read.")
            return
        rot = pi.pm.rotation
        w_pt, h_pt = img.width() * 72 / 96, img.height() * 72 / 96
        limit = width or min(pi.pm.display_size()[0] * 0.5, w_pt)
        if w_pt > limit:
            h_pt, w_pt = h_pt * limit / w_pt, limit
        disp_w, disp_h = pi.pm.display_size()
        if h_pt > disp_h * 0.8:
            w_pt, h_pt = w_pt * disp_h * 0.8 / h_pt, disp_h * 0.8
        if rot in (90, 270):
            w_pt, h_pt = h_pt, w_pt
        center = pi.to_page(scene_pos) if scene_pos is not None else self.visible_page_rect(pi).center()
        x0 = min(max(0.0, center.x() - w_pt / 2), max(0.0, pi.pm.width - w_pt))
        y0 = min(max(0.0, center.y() - h_pt / 2), max(0.0, pi.pm.height - h_pt))
        obj = EditObject(kind="image", rect=(x0, y0, x0 + w_pt, y0 + h_pt), image_key=self.doc.add_image(data), rotation=rot)
        self.add_objects(pi.pm, [obj], text=label)
        self.set_tool("select")
        self.view.select_ids(pi.pm.id, [obj.id])

    def create_box(self, pi, kind: str, r: QRectF) -> None:
        s = self.style
        rect = (r.left(), r.top(), r.right(), r.bottom())
        if kind == "whiteout":
            obj = EditObject(kind=kind, rect=rect, fill=s["whiteout"], width=0)
        elif kind == "redact":
            obj = EditObject(kind=kind, rect=rect, fill=s["redact"], width=0)
        elif kind == "link":
            obj = EditObject(kind=kind, rect=rect, width=0)
            if not self.edit_link(obj):
                return
        else:
            obj = EditObject(kind=kind, rect=rect, color=s["stroke"], fill=s["fill"], width=s["stroke_width"], opacity=s["opacity"])
        self.add_objects(pi.pm, [obj], text=f"Add {kind}")

    def create_line(self, pi, kind: str, a: QPointF, b: QPointF) -> None:
        s = self.style
        obj = EditObject(kind=kind, points=[[a.x(), a.y()], [b.x(), b.y()]], color=s["stroke"], width=s["stroke_width"], opacity=s["opacity"])
        obj.rect = (min(a.x(), b.x()), min(a.y(), b.y()), max(a.x(), b.x()), max(a.y(), b.y()))
        self.add_objects(pi.pm, [obj], text=f"Add {kind}")

    def create_ink(self, pi, points: list) -> None:
        if not points:
            return
        s = self.style
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        obj = EditObject(kind="ink", points=[points], color=s["ink_color"], width=s["ink_width"], opacity=s["opacity"],
                         rect=(min(xs), min(ys), max(xs) + 0.01, max(ys) + 0.01))
        self.add_objects(pi.pm, [obj], text="Draw")

    def markup_color(self, kind: str) -> str:
        return {"highlight": self.style["highlight"], "underline": self.style["underline_color"],
                "strikeout": self.style["strikeout_color"]}.get(kind, "#FFE600")

    def create_markup(self, pi, kind: str, quads: list) -> None:
        if not quads:
            return
        obj = EditObject(kind=kind, points=quads, color=self.markup_color(kind), opacity=0.5 if kind == "highlight" else 1.0)
        xs = [q[0] for q in quads] + [q[2] for q in quads]
        ys = [q[1] for q in quads] + [q[3] for q in quads]
        obj.rect = (min(xs), min(ys), max(xs), max(ys))
        self.add_objects(pi.pm, [obj], text={"highlight": "Highlight", "underline": "Underline", "strikeout": "Strikethrough"}[kind])

    def create_note(self, pi, p: QPointF) -> None:
        text, ok = QInputDialog.getMultiLineText(self.parent_widget, "Add note", "Note text:")
        if not ok:
            return
        obj = EditObject(kind="note", rect=(p.x() - 10, p.y() - 10, p.x() + 10, p.y() + 10), text=text, color=self.style["note_color"])
        self.add_objects(pi.pm, [obj], text="Add note")

    def text_selection_menu(self, pi, lines: list, text: str, global_pos) -> None:
        menu = QMenu(self.parent_widget)
        copy = menu.addAction("Copy text")
        menu.addSeparator()
        hl = menu.addAction("Highlight")
        ul = menu.addAction("Underline")
        st = menu.addAction("Strikethrough")
        chosen = menu.exec(global_pos)
        if chosen is copy:
            QApplication.clipboard().setText(text)
            self.status_message.emit(f"Copied {len(text)} characters.")
        elif chosen in (hl, ul, st):
            kind = {hl: "highlight", ul: "underline", st: "strikeout"}[chosen]
            self.create_markup(pi, kind, lines)

    # ------------------------------------------------------------------ properties
    def edit_object_properties(self, item) -> None:
        obj = item.obj
        pm = item.page_item.pm
        if obj.kind == "note":
            text, ok = QInputDialog.getMultiLineText(self.parent_widget, "Edit note", "Note text:", obj.text)
            if ok and text != obj.text:
                before = obj.to_dict()
                after = dict(before, text=text)
                self.change_objects(pm, [(before, after)], "Edit note")
        elif obj.kind == "link":
            before = obj.to_dict()
            tmp = obj.clone(new_identity=False)
            if self.edit_link(tmp):
                self.change_objects(pm, [(before, tmp.to_dict())], "Edit link")

    def edit_link(self, obj: EditObject) -> bool:
        current = obj.text or (str(obj.target_page + 1) if obj.target_page >= 0 else "")
        value, ok = QInputDialog.getText(self.parent_widget, "Link", "Web address (https://...) or page number:", QLineEdit.Normal, current)
        if not ok or not value.strip():
            return False
        value = value.strip()
        if value.isdigit():
            obj.text, obj.target_page = "", int(value) - 1
        else:
            obj.text, obj.target_page = value, -1
        return True

    def apply_style(self, changes: dict) -> None:
        """Apply formatting from the property bar to the text being edited or to the selected objects."""
        tool = self.tool_name
        for key, value in changes.items():
            target = {"color": "text_color" if tool in ("text", "edit") else "stroke"}.get(key, key)
            if key == "color" and tool == "ink":
                target = "ink_color"
            if key == "color" and tool in ("highlight", "underline", "strikeout"):
                target = {"highlight": "highlight", "underline": "underline_color", "strikeout": "strikeout_color"}[tool]
            if key == "color" and tool == "note":
                target = "note_color"
            if key == "width" and tool == "ink":
                target = "ink_width"
            elif key == "width":
                target = "stroke_width"
            if target in self.style:
                self.style[target] = value
        if self.editing_item is not None and self._apply_to_editing(changes):
            return
        for pid, items in self.selected_by_page().items():
            pairs = []
            for it in items:
                before = it.obj.to_dict()
                after = _apply_changes(it.obj.clone(new_identity=False), changes)
                if after.kind == "text":
                    doc = tl.new_document(after)
                    tl.refresh_rect(after, doc)
                pairs.append((before, after.to_dict()))
            self.change_objects(self.page(pid), pairs, "Format")

    def _apply_to_editing(self, changes: dict) -> bool:
        item = self.editing_item
        fmt = QTextCharFormat()
        any_char = False
        if "font" in changes:
            fmt.setFontFamilies([changes["font"]])
            any_char = True
        if "size" in changes:
            fmt.setFontPointSize(float(changes["size"]))
            any_char = True
        if "bold" in changes:
            fmt.setFontWeight(QFont.Bold if changes["bold"] else QFont.Normal)
            any_char = True
        if "italic" in changes:
            fmt.setFontItalic(bool(changes["italic"]))
            any_char = True
        if "underline" in changes:
            fmt.setFontUnderline(bool(changes["underline"]))
            any_char = True
        if "strike" in changes:
            fmt.setFontStrikeOut(bool(changes["strike"]))
            any_char = True
        if "color" in changes:
            fmt.setForeground(QBrush(QColor(changes["color"])))
            any_char = True
        if any_char:
            cursor = item.text.textCursor()
            if cursor.hasSelection():
                cursor.mergeCharFormat(fmt)
            else:
                item.text.mergeCurrentCharFormat(fmt) if hasattr(item.text, "mergeCurrentCharFormat") else cursor.mergeCharFormat(fmt)
                cursor.mergeCharFormat(fmt)
                item.text.setTextCursor(cursor)
        if "align" in changes:
            item.obj.align = changes["align"]
            bfmt = QTextBlockFormat()
            bfmt.setAlignment(Qt.AlignmentFlag(tl.ALIGN.get(changes["align"], 1)))
            cursor = item.text.textCursor()
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.mergeBlockFormat(bfmt)
            tl.apply_width(item.doc, item.obj)
        item.text.setFocus()
        return True

    # ------------------------------------------------------------------ images
    def image_pixmap(self, key: str) -> QPixmap | None:
        pm = self._pixmaps.get(key)
        if pm is None:
            data = self.doc.images.get(key)
            if data is None:
                return None
            img = QImage.fromData(data)
            if img.isNull():
                try:
                    img = QImage.fromData(normalise_image(data))
                except Exception:
                    return None
            if max(img.width(), img.height()) > 2400:
                img = img.scaled(2400, 2400, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm = QPixmap.fromImage(img)
            self._pixmaps[key] = pm
        return pm

    def handle_drop(self, mime, scene_pos: QPointF) -> bool:
        pi = self.view.page_item_at(scene_pos)
        if mime.hasUrls():
            handled = False
            for url in mime.urls():
                if not url.isLocalFile():
                    continue
                path = Path(url.toLocalFile())
                if path.suffix.lower() in IMAGE_EXTS and pi is not None:
                    try:
                        self.place_image(path.read_bytes(), pi, scene_pos)
                        handled = True
                    except OSError:
                        continue
                elif path.is_file():
                    self.open_requested.emit(str(path))
                    handled = True
            return handled
        if mime.hasImage() and pi is not None:
            img = QImage(mime.imageData())
            if not img.isNull():
                self.place_image(_qimage_png(img), pi, scene_pos)
                return True
        return False

    # ------------------------------------------------------------------ forms
    def form_widget_at(self, pi, p: QPointF):
        if pi.pm.src < 0:
            return None
        for w in self.doc.page_info(pi.pm).widgets:
            x0, y0, x1, y1 = w.rect
            if x0 <= p.x() <= x1 and y0 <= p.y() <= y1 and w.type_name in ("Text", "CheckBox", "RadioButton", "ComboBox", "ListBox"):
                return w
        return None

    def form_value(self, pm: PageModel, w):
        return pm.form_values.get(w.index, w.value)

    def set_form_value(self, pm: PageModel, index: int, value) -> None:
        old = pm.form_values.get(index, UNSET)
        if old is not UNSET and old == value:
            return
        self.push(SetFormValue(self, pm.id, index, old, value))

    def activate_form_field(self, pi, p: QPointF, scene_pos: QPointF) -> bool:
        w = self.form_widget_at(pi, p)
        if w is None or w.read_only:
            return False
        pm = pi.pm
        current = self.form_value(pm, w)
        if w.type_name == "CheckBox":
            self.set_form_value(pm, w.index, not truthy(current))
        elif w.type_name == "RadioButton":
            self.stack.beginMacro("Choose option")
            for other in self.doc.page_info(pm).widgets:
                if other.type_name == "RadioButton" and other.name == w.name and other.index != w.index:
                    if truthy(self.form_value(pm, other)):
                        self.set_form_value(pm, other.index, False)
            self.set_form_value(pm, w.index, True)
            self.stack.endMacro()
        elif w.type_name in ("ComboBox", "ListBox") and w.choices:
            menu = QMenu(self.parent_widget)
            for choice in w.choices:
                label = choice[1] if isinstance(choice, (list, tuple)) and len(choice) > 1 else str(choice)
                value = choice[0] if isinstance(choice, (list, tuple)) else choice
                act = menu.addAction(label)
                act.setCheckable(True)
                act.setChecked(str(value) == str(current))
                act.setData(value)
            chosen = menu.exec(self.view.mapToGlobal(self.view.mapFromScene(scene_pos)))
            if chosen is not None:
                self.set_form_value(pm, w.index, chosen.data())
        elif w.type_name == "Text":
            self._edit_text_field(pi, w, current)
        else:
            return False
        return True

    def _edit_text_field(self, pi, w, current) -> None:
        self.close_form_editor()
        x0, y0, x1, y1 = w.rect
        editor = QPlainTextEdit(str(current or "")) if w.multiline else QLineEdit(str(current or ""))
        font = editor.font()
        font.setPixelSize(max(6, int(min(y1 - y0, 40) * (0.3 if w.multiline else 0.62))))
        editor.setFont(font)
        editor.setStyleSheet("background: #FFFDE7; border: 1px solid #4F46E5; color: #111; padding: 0px;")
        if isinstance(editor, QLineEdit) and w.max_len:
            editor.setMaxLength(w.max_len)
        proxy = QGraphicsProxyWidget(pi.content)
        proxy.setWidget(editor)
        proxy.setGeometry(QRectF(x0, y0, x1 - x0, y1 - y0))
        proxy.setZValue(950_000)
        self._form_proxy = (proxy, editor, pi, w)

        def commit():
            if self._form_proxy is None or self._form_proxy[1] is not editor:
                return
            value = editor.toPlainText() if isinstance(editor, QPlainTextEdit) else editor.text()
            self.close_form_editor()
            if str(value) != str(current or ""):
                self.set_form_value(pi.pm, w.index, value)

        if isinstance(editor, QLineEdit):
            editor.editingFinished.connect(commit)
            editor.selectAll()
        else:
            editor.focusOutEvent = lambda ev, ed=editor: (QPlainTextEdit.focusOutEvent(ed, ev), commit())
        editor.setFocus()
        proxy.setFocus()

    def close_form_editor(self) -> None:
        if self._form_proxy is None:
            return
        proxy = self._form_proxy[0]
        self._form_proxy = None
        try:
            proxy.hide()
            proxy.deleteLater()  # also deletes the embedded editor widget
        except RuntimeError:
            pass

    # ------------------------------------------------------------------ search
    def find_all(self, needle: str) -> list[tuple[str, QRectF]]:
        needle = needle.strip()
        hits: list[tuple[str, QRectF]] = []
        if not needle:
            return hits
        for pm in self.doc.pages:
            if pm.src >= 0:
                page = self.doc.sources[pm.src].doc[pm.index]
                removed = [pymupdf.Rect(r.rect) for r in pm.removals if r.kind == "text"]
                try:
                    found = page.search_for(needle)
                except Exception:
                    found = []
                for r in found:
                    if not any(r.intersects(x) for x in removed):
                        hits.append((pm.id, QRectF(r.x0, r.y0, r.width, r.height)))
            for obj in pm.objects:
                if obj.kind == "text" and needle.lower() in obj.plain_text().lower():
                    hits.append((pm.id, QRectF(obj.rect[0], obj.rect[1], obj.w, obj.h)))
        return hits

    # ------------------------------------------------------------------ pages
    def page_ids(self) -> list[str]:
        return [p.id for p in self.doc.pages]

    def rotate_pages(self, ids: list[str], delta: int) -> None:
        if ids:
            self.push(RotatePages(self, ids, delta, "Rotate page" if len(ids) == 1 else "Rotate pages"))

    def delete_pages(self, ids: list[str]) -> bool:
        before = list(self.doc.pages)
        after = [p for p in before if p.id not in set(ids)]
        if not after:
            self.status_message.emit("A document needs at least one page.")
            return False
        first = min(i for i, p in enumerate(before) if p.id in set(ids))
        self.push(SetPages(self, before, after, "Delete page" if len(ids) == 1 else "Delete pages", focus_index=min(first, len(after) - 1)))
        return True

    def duplicate_pages(self, ids: list[str]) -> None:
        before = list(self.doc.pages)
        after = []
        focus = None
        for p in before:
            after.append(p)
            if p.id in set(ids):
                snap = p.snapshot()
                clone = PageModel.restore(snap)
                from .model import new_id

                clone.id = new_id()
                for o in clone.objects:
                    o.id = new_id()
                for r in clone.removals:
                    r.owner = ""
                after.append(clone)
                focus = len(after) - 1
        self.push(SetPages(self, before, after, "Duplicate page", focus_index=focus))

    def insert_blank(self, index: int) -> None:
        before = list(self.doc.pages)
        ref = before[min(max(index - 1, 0), len(before) - 1)] if before else None
        w, h = (ref.width, ref.height) if ref else (595.276, 841.89)
        blank = PageModel(-1, -1, w, h, ref.rotation if ref else 0)
        blank.annots_loaded = True
        after = before[:index] + [blank] + before[index:]
        self.push(SetPages(self, before, after, "Insert blank page", focus_index=index))

    def insert_file(self, path: Path, index: int, password_cb=None, data: bytes | None = None) -> int:
        data = data if data is not None else to_pdf_bytes(Path(path))
        models = self.doc.insert_pdf_pages(data, Path(path).name, index, password_cb)
        before = list(self.doc.pages)
        after = before[:index] + models + before[index:]
        self.push(SetPages(self, before, after, f"Insert {len(models)} page(s)", focus_index=index))
        return len(models)

    def reorder_pages(self, ids_in_order: list[str]) -> None:
        before = list(self.doc.pages)
        by_id = {p.id: p for p in before}
        after = [by_id[i] for i in ids_in_order if i in by_id]
        if [p.id for p in after] != [p.id for p in before] and len(after) == len(before):
            self.push(SetPages(self, before, after, "Move pages"))

    def move_pages(self, ids: list[str], delta: int) -> None:
        order = self.page_ids()
        chosen = [i for i in order if i in set(ids)]
        if not chosen:
            return
        rest = [i for i in order if i not in set(ids)]
        first = order.index(chosen[0])
        new_pos = max(0, min(len(rest), first + delta))
        self.reorder_pages(rest[:new_pos] + chosen + rest[new_pos:])

    def extract_pages(self, ids: list[str], path: Path) -> None:
        self.finish_text_edit()
        indexes = [i for i, p in enumerate(self.doc.pages) if p.id in set(ids)]
        out = self.doc.build_output(tl.pdf_runs)
        try:
            out.select(indexes)
            out.save(str(path), garbage=4, deflate=True)
        finally:
            out.close()

    # ------------------------------------------------------------------ page numbers / watermark
    def _display_to_page(self, pm: PageModel, x: float, y: float) -> tuple[float, float]:
        from .canvas import rotation_transform

        inv, _ok = rotation_transform(pm.rotation, pm.width, pm.height).inverted()
        p = inv.map(QPointF(x, y))
        return p.x(), p.y()

    def add_page_numbers(self, s: dict) -> int:
        total = len(self.doc.pages)
        margin = s["margin_mm"] * 72 / 25.4
        self.stack.beginMacro("Add page numbers")
        count = 0
        for i, pm in enumerate(self.doc.pages):
            if s["skip_first"] and i == 0:
                continue
            text = s["format"].replace("{n}", str(i + s["start"] - (1 if s["skip_first"] else 0))).replace("{total}", str(total))
            obj = tl.new_text_object(0, 0, s["font"], s["size"], s["color"], rotation=pm.rotation, text=text)
            w, h = obj.w, obj.h
            dw, dh = pm.display_size()
            pos = s["position"]
            x = {0: (dw - w) / 2, 3: (dw - w) / 2, 1: dw - margin - w, 4: dw - margin - w}.get(pos, margin)
            y = dh - margin - h if pos < 3 else margin
            ax, ay = self._display_to_page(pm, x, y)
            obj.rect = (ax, ay, ax + w, ay + h)
            self.add_objects(pm, [obj], text="Page number")
            count += 1
        self.stack.endMacro()
        return count

    def add_watermark(self, s: dict) -> int:
        if not s["text"]:
            return 0
        self.stack.beginMacro("Add watermark")
        for pm in self.doc.pages:
            obj = tl.new_text_object(0, 0, s["font"], s["size"], s["color"], bold=s["bold"], rotation=0, text=s["text"])
            w, h = obj.w, obj.h
            dw, dh = pm.display_size()
            angle = float(s["angle"])
            cx, cy = tl.rotate_vec(w / 2, h / 2, angle)
            ax_d, ay_d = dw / 2 - cx, dh / 2 - cy
            ax, ay = self._display_to_page(pm, ax_d, ay_d)
            obj.rotation = (angle + pm.rotation) % 360
            obj.opacity = s["opacity"]
            obj.rect = (ax, ay, ax + w, ay + h)
            self.add_objects(pm, [obj], text="Watermark")
        self.stack.endMacro()
        return len(self.doc.pages)

    # ------------------------------------------------------------------ saving
    def save(self, path: Path, progress=None) -> Path:
        self.finish_text_edit()
        self.close_form_editor()
        out = self.doc.save(path, tl.pdf_runs, progress)
        self.doc.path = Path(path)
        self.doc.display_name = Path(path).name
        self.stack.setClean()
        return out

    def flattened_bytes(self) -> bytes:
        self.finish_text_edit()
        return self.doc.to_bytes(tl.pdf_runs)


def _apply_changes(obj: EditObject, changes: dict) -> EditObject:
    if obj.kind == "text":
        for para in obj.runs:
            for run in para:
                if "font" in changes:
                    run["f"] = changes["font"]
                if "size" in changes:
                    run["s"] = float(changes["size"])
                if "bold" in changes:
                    run["b"] = bool(changes["bold"])
                if "italic" in changes:
                    run["i"] = bool(changes["italic"])
                if "underline" in changes:
                    run["u"] = bool(changes["underline"])
                if "strike" in changes:
                    run["k"] = bool(changes["strike"])
                if "color" in changes:
                    run["c"] = changes["color"]
        if "align" in changes:
            obj.align = changes["align"]
        if "opacity" in changes:
            obj.opacity = float(changes["opacity"])
        if "rotation" in changes:
            obj.rotation = float(changes["rotation"]) % 360
        return obj
    if "color" in changes and obj.kind not in ("whiteout", "redact", "image", "link"):
        obj.color = changes["color"]
    if "fill" in changes:
        if obj.kind in ("rect", "ellipse"):
            obj.fill = changes["fill"]
        elif obj.kind in ("whiteout", "redact") and changes["fill"]:
            obj.fill = changes["fill"]
    if "width" in changes and obj.kind in ("rect", "ellipse", "line", "arrow", "ink"):
        obj.width = float(changes["width"])
    if "opacity" in changes and obj.kind not in ("redact",):
        obj.opacity = float(changes["opacity"])
    if "rotate" in changes and obj.kind == "image":
        obj.rotation = (obj.rotation + changes["rotate"]) % 360
        x0, y0, x1, y1 = obj.rect
        cx, cy, w, h = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
        obj.rect = (cx - h / 2, cy - w / 2, cx + h / 2, cy + w / 2)
    if "keep_aspect" in changes and obj.kind == "image":
        obj.keep_aspect = bool(changes["keep_aspect"])
    return obj


def _qimage_png(img: QImage) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


__all__ = ["Editor", "extract_image_png", "normalise_image", "QAction", "make_run"]
