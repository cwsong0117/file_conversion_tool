"""Mouse tools: select, edit existing content, add text, shapes, drawing, markup, notes, hand."""

from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsPathItem, QGraphicsRectItem, QGraphicsView

from .items import TextItem

ACCENT = QColor("#4F46E5")
OVERLAY_Z = 900_000


def _pen(color=ACCENT, width=1.2, style=Qt.SolidLine) -> QPen:
    pen = QPen(color, width, style)
    pen.setCosmetic(True)
    return pen


# ---------------------------------------------------------------------------
# word selection helpers (page words are (x0, y0, x1, y1, text, block, line, wordno))
# ---------------------------------------------------------------------------
def word_index_at(words, p: QPointF, tol: float = 2.0) -> int | None:
    for i, w in enumerate(words):
        if w[0] - tol <= p.x() <= w[2] + tol and w[1] - tol <= p.y() <= w[3] + tol:
            return i
    return None


def nearest_word_index(words, p: QPointF) -> int | None:
    best, dist = None, float("inf")
    for i, w in enumerate(words):
        dx = max(w[0] - p.x(), 0, p.x() - w[2])
        dy = max(w[1] - p.y(), 0, p.y() - w[3])
        d = dx * dx + dy * dy * 4  # prefer the same line
        if d < dist:
            best, dist = i, d
    return best


def selection_lines(words, i0: int, i1: int) -> list[list[float]]:
    a, b = min(i0, i1), max(i0, i1)
    lines: dict[tuple, list[float]] = {}
    order = []
    for w in words[a:b + 1]:
        key = (w[5], w[6])
        if key not in lines:
            lines[key] = [w[0], w[1], w[2], w[3]]
            order.append(key)
        else:
            r = lines[key]
            r[0], r[1], r[2], r[3] = min(r[0], w[0]), min(r[1], w[1]), max(r[2], w[2]), max(r[3], w[3])
    return [lines[k] for k in order]


def selection_text(words, i0: int, i1: int) -> str:
    a, b = min(i0, i1), max(i0, i1)
    out, last = [], None
    for w in words[a:b + 1]:
        key = (w[5], w[6])
        if last is not None:
            out.append("\n" if key != last else " ")
        out.append(w[4])
        last = key
    return "".join(out)


class Tool:
    name = "tool"
    cursor = Qt.ArrowCursor
    drag_mode = QGraphicsView.NoDrag
    hint = ""

    def __init__(self, view, editor):
        self.view = view
        self.editor = editor
        self.dragging = False
        self._overlays: list = []

    def activate(self) -> None:
        self.view.setDragMode(self.drag_mode)
        self.apply_cursor()

    def deactivate(self) -> None:
        self.cancel()
        self.clear_overlays()

    def apply_cursor(self) -> None:
        self.view.viewport().setCursor(self.cursor)

    def page_at(self, scene_pos):
        pi = self.view.page_item_at(scene_pos)
        return pi, (pi.to_page(scene_pos) if pi else None)

    def add_overlay(self, item, page_item) -> None:
        item.setParentItem(page_item.content)
        item.setZValue(OVERLAY_Z)
        item.setAcceptedMouseButtons(Qt.NoButton)
        self._overlays.append(item)

    def clear_overlays(self) -> None:
        for it in self._overlays:
            if it.scene() is not None:
                it.scene().removeItem(it)
        self._overlays = []

    def press(self, event, scene_pos, obj_item) -> bool:
        return False

    def move(self, event, scene_pos) -> None:
        pass

    def release(self, event, scene_pos) -> None:
        self.dragging = False

    def hover(self, event, scene_pos, obj_item) -> None:
        pass

    def double_click(self, event, scene_pos) -> bool:
        return False

    def cancel(self) -> None:
        self.dragging = False
        self.clear_overlays()


class _TextSelectMixin:
    """Drag across page text to select words."""

    def _start_text_select(self, pi, p, event) -> bool:
        words = self.editor.doc.page_info(pi.pm).words
        idx = word_index_at(words, p)
        if idx is None:
            return False
        self.sel_page, self.sel_words, self.sel_a, self.sel_b = pi, words, idx, idx
        self.press_screen = event.position()
        self.dragging = True
        self._draw_selection()
        return True

    def _update_text_select(self, scene_pos) -> None:
        p = self.sel_page.to_page(scene_pos)
        idx = nearest_word_index(self.sel_words, p)
        if idx is not None and idx != self.sel_b:
            self.sel_b = idx
            self._draw_selection()

    def _draw_selection(self) -> None:
        self.clear_overlays()
        path = QPainterPath()
        for r in selection_lines(self.sel_words, self.sel_a, self.sel_b):
            path.addRect(QRectF(r[0], r[1], r[2] - r[0], r[3] - r[1]))
        item = QGraphicsPathItem(path)
        item.setPen(QPen(Qt.NoPen))
        item.setBrush(QBrush(QColor(79, 70, 229, 70)))
        self.add_overlay(item, self.sel_page)

    def _moved_enough(self, event) -> bool:
        d = event.position() - self.press_screen
        return abs(d.x()) + abs(d.y()) > 4


class SelectTool(_TextSelectMixin, Tool):
    name = "select"
    drag_mode = QGraphicsView.RubberBandDrag
    hint = "Click objects to select, move or resize them. Drag across text to copy or highlight it."

    def press(self, event, scene_pos, obj_item) -> bool:
        if obj_item is not None:
            return False
        pi, p = self.page_at(scene_pos)
        if pi is None:
            return False
        if self.editor.activate_form_field(pi, p, scene_pos):
            return True
        if self._start_text_select(pi, p, event):
            self.view.scene().clearSelection()
            return True
        return False

    def move(self, event, scene_pos) -> None:
        if self.dragging:
            self._update_text_select(scene_pos)

    def release(self, event, scene_pos) -> None:
        self.dragging = False
        if not self._moved_enough(event) and self.sel_a == self.sel_b:
            self.clear_overlays()
            return
        lines = selection_lines(self.sel_words, self.sel_a, self.sel_b)
        text = selection_text(self.sel_words, self.sel_a, self.sel_b)
        self.editor.text_selection_menu(self.sel_page, lines, text, event.globalPosition().toPoint())
        self.clear_overlays()

    def hover(self, event, scene_pos, obj_item) -> None:
        if obj_item is not None:
            return
        pi, p = self.page_at(scene_pos)
        cursor = Qt.ArrowCursor
        if pi is not None:
            if self.editor.form_widget_at(pi, p) is not None:
                cursor = Qt.PointingHandCursor
            elif word_index_at(self.editor.doc.page_info(pi.pm).words, p) is not None:
                cursor = Qt.IBeamCursor
        self.view.viewport().setCursor(cursor)


class EditTool(Tool):
    name = "edit"
    cursor = Qt.IBeamCursor
    hint = "Click any text to edit it, or click a picture to move, resize or delete it."

    def _target(self, pi, p):
        if pi is None or p is None:
            return None
        info = self.editor.doc.page_info(pi.pm)
        removed = [QRectF(QPointF(r.rect[0], r.rect[1]), QPointF(r.rect[2], r.rect[3])) for r in pi.pm.removals if r.kind == "text"]
        for line in info.lines:
            box = QRectF(QPointF(line.bbox[0], line.bbox[1]), QPointF(line.bbox[2], line.bbox[3]))
            if box.adjusted(-1, -1, 1, 1).contains(p) and not any(box.intersects(r) for r in removed):
                return ("text", line, box)
        removed_images = {r.xref for r in pi.pm.removals if r.kind == "image"}
        for img in reversed(info.images):
            box = QRectF(QPointF(img.bbox[0], img.bbox[1]), QPointF(img.bbox[2], img.bbox[3]))
            if box.contains(p) and img.xref not in removed_images:
                return ("image", img, box)
        return None

    def hover(self, event, scene_pos, obj_item) -> None:
        self.clear_overlays()
        if obj_item is not None:
            self.view.viewport().setCursor(Qt.SizeAllCursor)
            return
        pi, p = self.page_at(scene_pos)
        target = self._target(pi, p)
        if target is None:
            self.view.viewport().setCursor(Qt.ArrowCursor)
            return
        kind, _obj, box = target
        outline = QGraphicsRectItem(box.adjusted(-1.5, -1.5, 1.5, 1.5))
        outline.setPen(_pen(ACCENT, 1.2, Qt.DashLine))
        outline.setBrush(QBrush(QColor(79, 70, 229, 18)))
        self.add_overlay(outline, pi)
        self.view.viewport().setCursor(Qt.IBeamCursor if kind == "text" else Qt.PointingHandCursor)

    def press(self, event, scene_pos, obj_item) -> bool:
        if obj_item is not None:
            if isinstance(obj_item, TextItem) and obj_item.isSelected():
                obj_item.start_edit(scene_pos)
                return True
            return False
        pi, p = self.page_at(scene_pos)
        target = self._target(pi, p)
        self.clear_overlays()
        if target is None:
            self.view.scene().clearSelection()
            return True
        kind, obj, _box = target
        if kind == "text":
            self.editor.edit_existing_line(pi, obj, scene_pos)
        else:
            self.editor.edit_existing_image(pi, obj)
        return True


class TextTool(Tool):
    name = "text"
    cursor = Qt.IBeamCursor
    hint = "Click on the page to add text. Use the bar above to change font, size and colour."

    def press(self, event, scene_pos, obj_item) -> bool:
        if isinstance(obj_item, TextItem):
            obj_item.start_edit(scene_pos)
            return True
        if obj_item is not None and obj_item.isSelected():
            return False
        pi, p = self.page_at(scene_pos)
        if pi is None:
            return False
        self.view.scene().clearSelection()
        self.editor.create_text_at(pi, p)
        return True


class ShapeTool(Tool):
    """Drag a rectangle: rect, ellipse, whiteout, redact, link."""

    cursor = Qt.CrossCursor
    DEFAULT_SIZE = {"rect": (120, 70), "ellipse": (110, 70), "whiteout": (140, 30), "redact": (140, 24), "link": (140, 22)}
    HINTS = {
        "rect": "Drag to draw a rectangle.", "ellipse": "Drag to draw an ellipse or circle (hold Shift).",
        "whiteout": "Drag over content to cover it with a white box.",
        "redact": "Drag over content to remove it permanently when you save.",
        "link": "Drag over an area to make it a clickable link.",
    }

    def __init__(self, view, editor, kind: str):
        super().__init__(view, editor)
        self.kind = kind
        self.name = kind
        self.hint = self.HINTS.get(kind, "")

    def press(self, event, scene_pos, obj_item) -> bool:
        if obj_item is not None and obj_item.isSelected():
            return False
        pi, p = self.page_at(scene_pos)
        if pi is None:
            return False
        self.view.scene().clearSelection()
        self.page, self.start = pi, p
        self.preview = QGraphicsRectItem(QRectF(p, p))
        self.preview.setPen(_pen(ACCENT, 1.2, Qt.DashLine))
        self.preview.setBrush(QBrush(QColor(79, 70, 229, 25)))
        self.add_overlay(self.preview, pi)
        self.dragging = True
        return True

    def _rect(self, scene_pos, shift: bool) -> QRectF:
        p = self.page.to_page(scene_pos)
        p = QPointF(min(max(p.x(), 0), self.page.pm.width), min(max(p.y(), 0), self.page.pm.height))
        r = QRectF(self.start, p).normalized()
        if shift and self.kind in ("rect", "ellipse"):
            side = max(r.width(), r.height())
            r = QRectF(self.start.x() - (side if p.x() < self.start.x() else 0), self.start.y() - (side if p.y() < self.start.y() else 0), side, side)
        return r

    def move(self, event, scene_pos) -> None:
        if self.dragging:
            self.preview.setRect(self._rect(scene_pos, bool(event.modifiers() & Qt.ShiftModifier)))

    def release(self, event, scene_pos) -> None:
        if not self.dragging:
            return
        self.dragging = False
        r = self._rect(scene_pos, bool(event.modifiers() & Qt.ShiftModifier))
        self.clear_overlays()
        if r.width() < 3 and r.height() < 3:
            w, h = self.DEFAULT_SIZE.get(self.kind, (100, 60))
            r = QRectF(self.start.x(), self.start.y(), w, h)
        self.editor.create_box(self.page, self.kind, r)


class LineTool(Tool):
    cursor = Qt.CrossCursor

    def __init__(self, view, editor, kind: str):
        super().__init__(view, editor)
        self.kind = kind
        self.name = kind
        self.hint = "Drag to draw a line" + (" with an arrow head" if kind == "arrow" else "") + ". Hold Shift for 45° angles."

    def press(self, event, scene_pos, obj_item) -> bool:
        if obj_item is not None and obj_item.isSelected():
            return False
        pi, p = self.page_at(scene_pos)
        if pi is None:
            return False
        self.view.scene().clearSelection()
        self.page, self.start = pi, p
        self.preview = QGraphicsLineItem(QLineF(p, p))
        self.preview.setPen(_pen(ACCENT, 1.5))
        self.add_overlay(self.preview, pi)
        self.dragging = True
        return True

    def _end(self, scene_pos, shift: bool) -> QPointF:
        p = self.page.to_page(scene_pos)
        if shift:
            dx, dy = p.x() - self.start.x(), p.y() - self.start.y()
            ang = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
            dist = math.hypot(dx, dy)
            p = QPointF(self.start.x() + dist * math.cos(ang), self.start.y() + dist * math.sin(ang))
        return p

    def move(self, event, scene_pos) -> None:
        if self.dragging:
            self.preview.setLine(QLineF(self.start, self._end(scene_pos, bool(event.modifiers() & Qt.ShiftModifier))))

    def release(self, event, scene_pos) -> None:
        if not self.dragging:
            return
        self.dragging = False
        end = self._end(scene_pos, bool(event.modifiers() & Qt.ShiftModifier))
        self.clear_overlays()
        if QLineF(self.start, end).length() < 3:
            end = QPointF(self.start.x() + 120, self.start.y())
        self.editor.create_line(self.page, self.kind, self.start, end)


class InkTool(Tool):
    name = "ink"
    cursor = Qt.CrossCursor
    hint = "Draw freehand with the mouse or a pen. Each stroke can be moved or deleted later."

    def press(self, event, scene_pos, obj_item) -> bool:
        if obj_item is not None and obj_item.isSelected():
            return False
        pi, p = self.page_at(scene_pos)
        if pi is None:
            return False
        self.page = pi
        self.points = [p]
        self.path = QPainterPath(p)
        self.preview = QGraphicsPathItem(self.path)
        style = self.editor.style
        pen = QPen(QColor(style["ink_color"]), style["ink_width"], Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        self.preview.setPen(pen)
        self.add_overlay(self.preview, pi)
        self.dragging = True
        return True

    def move(self, event, scene_pos) -> None:
        if not self.dragging:
            return
        p = self.page.to_page(scene_pos)
        last = self.points[-1]
        if abs(p.x() - last.x()) + abs(p.y() - last.y()) >= 0.8:
            self.points.append(p)
            self.path.lineTo(p)
            self.preview.setPath(self.path)

    def release(self, event, scene_pos) -> None:
        if not self.dragging:
            return
        self.dragging = False
        self.clear_overlays()
        self.editor.create_ink(self.page, [[p.x(), p.y()] for p in self.points])


class MarkupTool(_TextSelectMixin, Tool):
    cursor = Qt.IBeamCursor

    def __init__(self, view, editor, kind: str):
        super().__init__(view, editor)
        self.kind = kind
        self.name = kind
        label = {"highlight": "highlight", "underline": "underline", "strikeout": "strike through"}[kind]
        self.hint = f"Drag across text to {label} it. Drag on an empty area to mark a rectangle."
        self.area = False

    def press(self, event, scene_pos, obj_item) -> bool:
        if obj_item is not None and obj_item.isSelected():
            return False
        pi, p = self.page_at(scene_pos)
        if pi is None:
            return False
        self.area = False
        if self._start_text_select(pi, p, event):
            return True
        self.area = True
        self.sel_page, self.start = pi, p
        self.preview = QGraphicsRectItem(QRectF(p, p))
        self.preview.setPen(QPen(Qt.NoPen))
        self.preview.setBrush(QBrush(QColor(self.editor.markup_color(self.kind))))
        self.preview.setOpacity(0.4)
        self.add_overlay(self.preview, pi)
        self.dragging = True
        return True

    def move(self, event, scene_pos) -> None:
        if not self.dragging:
            return
        if self.area:
            self.preview.setRect(QRectF(self.start, self.sel_page.to_page(scene_pos)).normalized())
        else:
            self._update_text_select(scene_pos)

    def release(self, event, scene_pos) -> None:
        if not self.dragging:
            return
        self.dragging = False
        if self.area:
            r = QRectF(self.start, self.sel_page.to_page(scene_pos)).normalized()
            self.clear_overlays()
            if r.width() > 3 and r.height() > 3:
                self.editor.create_markup(self.sel_page, self.kind, [[r.left(), r.top(), r.right(), r.bottom()]])
            return
        lines = selection_lines(self.sel_words, self.sel_a, self.sel_b)
        self.clear_overlays()
        self.editor.create_markup(self.sel_page, self.kind, lines)


class NoteTool(Tool):
    name = "note"
    cursor = Qt.PointingHandCursor
    hint = "Click where you want to add a sticky note."

    def press(self, event, scene_pos, obj_item) -> bool:
        if obj_item is not None and (obj_item.isSelected() or obj_item.obj.kind == "note"):
            return False
        pi, p = self.page_at(scene_pos)
        if pi is None:
            return False
        self.view.scene().clearSelection()
        self.editor.create_note(pi, p)
        return True


class HandTool(Tool):
    name = "hand"
    cursor = Qt.OpenHandCursor
    hint = "Drag to scroll the page."


def make_tool(name: str, view, editor) -> Tool:
    if name == "select":
        return SelectTool(view, editor)
    if name == "edit":
        return EditTool(view, editor)
    if name == "text":
        return TextTool(view, editor)
    if name in ("rect", "ellipse", "whiteout", "redact", "link"):
        return ShapeTool(view, editor, name)
    if name in ("line", "arrow"):
        return LineTool(view, editor, name)
    if name == "ink":
        return InkTool(view, editor)
    if name in ("highlight", "underline", "strikeout"):
        return MarkupTool(view, editor, name)
    if name == "note":
        return NoteTool(view, editor)
    if name == "hand":
        return HandTool(view, editor)
    return SelectTool(view, editor)
