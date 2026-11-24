"""Graphics items for editable objects (text, images, shapes, drawings, annotations)."""

from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QTextCursor
from PySide6.QtWidgets import QGraphicsItem, QGraphicsObject, QGraphicsTextItem

from .model import EditObject
from .pdfdoc import arrow_head
from . import textlayout as tl

ACCENT = QColor("#4F46E5")
HANDLE_PX = 9.0
CURSORS = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
           "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor, "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
           "p1": Qt.CrossCursor, "p2": Qt.CrossCursor}


def qcolor(value: str | None, alpha: float = 1.0) -> QColor:
    c = QColor(value or "#000000")
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


class ObjectItem(QGraphicsObject):
    """Base item: move with the mouse, resize with handles, commit changes as undoable commands."""

    handle_names = ("tl", "t", "tr", "r", "br", "b", "bl", "l")
    movable = True
    min_size = 4.0

    def __init__(self, editor, page_item, obj: EditObject):
        super().__init__(page_item.content)
        self.editor = editor
        self.page_item = page_item
        self.obj = obj
        self._drag: dict | None = None
        flags = QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges | QGraphicsItem.ItemIsFocusable
        if self.movable:
            flags |= QGraphicsItem.ItemIsMovable
        self.setFlags(flags)
        self.setAcceptHoverEvents(True)
        self.sync()

    # ---- geometry --------------------------------------------------------------------
    def local_rect(self) -> QRectF:
        return QRectF(0, 0, max(1.0, self.obj.w), max(1.0, self.obj.h))

    def sync(self) -> None:
        """Update position/appearance from the model object."""
        self.prepareGeometryChange()
        self.setPos(self.obj.rect[0], self.obj.rect[1])
        self.update()

    def px(self) -> float:
        """One screen pixel in item units."""
        return 1.0 / max(0.01, self.editor.view.pixels_per_point())

    def boundingRect(self) -> QRectF:
        m = HANDLE_PX * self.px() + 2
        return self.local_rect().adjusted(-m, -m, m, m)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.local_rect())
        if self.isSelected():
            for _n, r in self.handles():
                path.addRect(r)
        return path

    def handles(self) -> list[tuple[str, QRectF]]:
        r = self.local_rect()
        s = HANDLE_PX * self.px()
        pts = {"tl": r.topLeft(), "t": QPointF(r.center().x(), r.top()), "tr": r.topRight(), "r": QPointF(r.right(), r.center().y()),
               "br": r.bottomRight(), "b": QPointF(r.center().x(), r.bottom()), "bl": r.bottomLeft(), "l": QPointF(r.left(), r.center().y())}
        return [(n, QRectF(pts[n].x() - s / 2, pts[n].y() - s / 2, s, s)) for n in self.handle_names if n in pts]

    def handle_at(self, pos: QPointF) -> str | None:
        if not self.isSelected():
            return None
        for name, r in self.handles():
            if r.adjusted(-2 * self.px(), -2 * self.px(), 2 * self.px(), 2 * self.px()).contains(pos):
                return name
        return None

    # ---- painting --------------------------------------------------------------------
    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.save()
        self.paint_content(painter)
        painter.restore()
        if self.isSelected():
            self.paint_selection(painter)

    def paint_content(self, painter: QPainter) -> None:
        pass

    def paint_selection(self, painter: QPainter) -> None:
        pen = QPen(ACCENT, 1.2)
        pen.setCosmetic(True)
        pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(self.local_rect())
        pen.setStyle(Qt.SolidLine)
        painter.setPen(pen)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        for _n, r in self.handles():
            painter.drawRect(r)

    # ---- interaction -----------------------------------------------------------------
    def hoverMoveEvent(self, event) -> None:
        h = self.handle_at(event.pos())
        self.setCursor(CURSORS.get(h, Qt.SizeAllCursor if self.movable else Qt.ArrowCursor))
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        self.unsetCursor()
        super().hoverLeaveEvent(event)

    def mousePressEvent(self, event) -> None:
        h = self.handle_at(event.pos()) if event.button() == Qt.LeftButton else None
        if h:
            self._drag = {"handle": h, "before": self.obj.to_dict(), "rect": QRectF(*self._rect_xywh())}
            event.accept()
            return
        super().mousePressEvent(event)

    def _rect_xywh(self):
        x0, y0, x1, y1 = self.obj.rect
        return x0, y0, x1 - x0, y1 - y0

    def mouseMoveEvent(self, event) -> None:
        if self._drag:
            p = self.parentItem().mapFromScene(event.scenePos())
            self.resize_to(self._drag["handle"], self._drag["rect"], p, bool(event.modifiers() & Qt.ShiftModifier))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag:
            before = self._drag["before"]
            self._drag = None
            if before != self.obj.to_dict():
                self.editor.change_objects(self.page_item.pm, [(before, self.obj.to_dict())], "Resize")
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keep_aspect(self, handle: str, shift: bool) -> bool:
        return False

    def resize_to(self, handle: str, start: QRectF, p: QPointF, shift: bool) -> None:
        r = QRectF(start)
        if "l" in handle:
            r.setLeft(p.x())
        if "r" in handle:
            r.setRight(p.x())
        if handle.startswith("t") or handle == "t":
            r.setTop(p.y())
        if handle.startswith("b") or handle == "b":
            r.setBottom(p.y())
        r = r.normalized()
        if self.keep_aspect(handle, shift) and start.width() > 0 and start.height() > 0 and len(handle) == 2:
            ratio = start.width() / start.height()
            if r.width() / max(r.height(), 0.01) > ratio:
                w, h = r.width(), r.width() / ratio
            else:
                w, h = r.height() * ratio, r.height()
            anchor = {"tl": start.bottomRight(), "tr": start.bottomLeft(), "bl": start.topRight(), "br": start.topLeft()}[handle]
            x0 = anchor.x() - w if "l" in handle else anchor.x()
            y0 = anchor.y() - h if handle.startswith("t") else anchor.y()
            r = QRectF(x0, y0, w, h)
        if r.width() < self.min_size:
            r.setWidth(self.min_size)
        if r.height() < self.min_size:
            r.setHeight(self.min_size)
        self.apply_rect(r)

    def apply_rect(self, r: QRectF) -> None:
        self.obj.rect = (r.left(), r.top(), r.right(), r.bottom())
        self.sync()
        self.editor.object_live_changed(self)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedHasChanged:
            self.prepareGeometryChange()
            self.update()
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, event) -> None:
        self.editor.edit_object_properties(self)
        event.accept()


# ---------------------------------------------------------------------------
# text
# ---------------------------------------------------------------------------
class _EditableText(QGraphicsTextItem):
    def __init__(self, owner: "TextItem"):
        super().__init__(owner)
        self.owner = owner

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.owner.finish_edit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        # Editing continues while the user uses the formatting toolbar; it ends on canvas clicks / Esc.
        super().focusOutEvent(event)


class TextItem(ObjectItem):
    handle_names = ("r",)

    def __init__(self, editor, page_item, obj: EditObject):
        self.text = None
        self.doc = None
        self.editing = False
        self._before = None
        super().__init__(editor, page_item, obj)

    def sync(self) -> None:
        if self.text is None:
            self.text = _EditableText(self)
            self.text.setAcceptedMouseButtons(Qt.NoButton)
            self.text.setTextInteractionFlags(Qt.NoTextInteraction)
        if not self.editing:
            self.doc = tl.new_document(self.obj)
            self.text.setDocument(self.doc)
            self.doc.contentsChanged.connect(self._contents_changed)
        self.prepareGeometryChange()
        self.setPos(self.obj.rect[0], self.obj.rect[1])
        self.setTransformOriginPoint(0, 0)
        self.setRotation(-self.obj.rotation)
        self.text.setOpacity(self.obj.opacity)
        self.update()

    def _contents_changed(self) -> None:
        if self.editing and self.doc is not None:
            tl.refresh_rect(self.obj, self.doc)
            self.prepareGeometryChange()
            self.update()
            self.editor.object_live_changed(self)

    def paint_content(self, painter: QPainter) -> None:
        if self.editing:
            painter.fillRect(self.local_rect().adjusted(-2, -2, 2, 2), QColor(255, 255, 255, 120))
            pen = QPen(ACCENT, 1)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawRect(self.local_rect().adjusted(-2, -2, 2, 2))
        elif self.obj.edited and not self.isSelected() and self.editor.show_edit_marks:
            pen = QPen(QColor(79, 70, 229, 90), 1, Qt.DotLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawRect(self.local_rect().adjusted(-1, -1, 1, 1))

    def resize_to(self, handle, start, p, shift) -> None:
        local = self.mapFromParent(p)
        width = max(10.0, local.x())
        x0, y0 = self.obj.rect[0], self.obj.rect[1]
        self.obj.wrap = True
        self.obj.rect = (x0, y0, x0 + width, self.obj.rect[3])
        tl.apply_width(self.doc, self.obj)
        tl.refresh_rect(self.obj, self.doc)
        self.prepareGeometryChange()
        self.update()
        self.editor.object_live_changed(self)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag:
            super().mouseReleaseEvent(event)
            self.sync()
            return
        super().mouseReleaseEvent(event)

    # ---- editing ------------------------------------------------------------------------
    def start_edit(self, scene_pos: QPointF | None = None, select_all: bool = False) -> None:
        if self.editing:
            return
        self.editor.begin_text_edit(self)
        self.editing = True
        self._before = self.obj.to_dict()
        self.setFlag(QGraphicsItem.ItemIsMovable, False)
        self.setSelected(True)
        self.text.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.text.setAcceptedMouseButtons(Qt.LeftButton | Qt.RightButton)
        self.text.setFocus(Qt.MouseFocusReason)
        cursor = self.text.textCursor()
        if select_all:
            cursor.select(QTextCursor.Document)
        elif scene_pos is not None:
            local = self.text.mapFromScene(scene_pos)
            pos = self.doc.documentLayout().hitTest(local, Qt.FuzzyHit)
            cursor.setPosition(max(0, pos))
        else:
            cursor.movePosition(QTextCursor.End)
        self.text.setTextCursor(cursor)
        self.update()

    def finish_edit(self) -> None:
        if not self.editing:
            return
        self.editing = False
        self.text.setTextInteractionFlags(Qt.NoTextInteraction)
        self.text.setAcceptedMouseButtons(Qt.NoButton)
        cursor = self.text.textCursor()
        cursor.clearSelection()
        self.text.setTextCursor(cursor)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.obj.runs = tl.document_runs(self.doc)
        tl.refresh_rect(self.obj, self.doc)
        before, self._before = self._before, None
        self.editor.end_text_edit(self, before)
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if not self.editing:
            self.start_edit(event.scenePos())
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def merge_format(self, fmt) -> bool:
        """Apply a character format to the selected text while editing. Returns True if applied."""
        if not self.editing:
            return False
        cursor = self.text.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.WordUnderCursor)
            if not cursor.hasSelection():
                self.text.setTextCursor(cursor)
                self.text.mergeCurrentCharFormat(fmt) if hasattr(self.text, "mergeCurrentCharFormat") else None
                return True
        cursor.mergeCharFormat(fmt)
        self.text.setTextCursor(cursor)
        return True

    def current_format(self):
        if self.editing:
            return self.text.textCursor().charFormat()
        return None


# ---------------------------------------------------------------------------
# images
# ---------------------------------------------------------------------------
class ImageItem(ObjectItem):
    def keep_aspect(self, handle: str, shift: bool) -> bool:
        return self.obj.keep_aspect != shift

    def paint_content(self, painter: QPainter) -> None:
        pix = self.editor.image_pixmap(self.obj.image_key)
        r = self.local_rect()
        if pix is None or pix.isNull():
            painter.fillRect(r, QColor(230, 230, 230))
            return
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(self.obj.opacity)
        rot = int(self.obj.rotation) % 360
        painter.translate(r.center())
        painter.rotate(-rot)
        w, h = (r.height(), r.width()) if rot in (90, 270) else (r.width(), r.height())
        painter.drawPixmap(QRectF(-w / 2, -h / 2, w, h), pix, QRectF(pix.rect()))


# ---------------------------------------------------------------------------
# rectangles, ellipses, whiteout, redaction, links
# ---------------------------------------------------------------------------
class BoxItem(ObjectItem):
    def paint_content(self, painter: QPainter) -> None:
        o = self.obj
        r = self.local_rect()
        painter.setRenderHint(QPainter.Antialiasing)
        if o.kind == "whiteout":
            painter.fillRect(r, qcolor(o.fill or "#FFFFFF", o.opacity))
            if self.editor.show_edit_marks and not self.isSelected():
                pen = QPen(QColor(150, 150, 150, 120), 1, Qt.DotLine)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawRect(r)
            return
        if o.kind == "redact":
            painter.fillRect(r, qcolor(o.fill or "#000000", 1.0))
            pen = QPen(QColor("#DC2626"), 1.5, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawRect(r)
            return
        if o.kind == "link":
            painter.fillRect(r, QColor(37, 99, 235, 28))
            pen = QPen(QColor("#2563EB"), 1, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawRect(r)
            return
        pen = QPen(qcolor(o.color, o.opacity), o.width) if o.width > 0 else QPen(Qt.NoPen)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(QBrush(qcolor(o.fill, o.opacity)) if o.fill else Qt.NoBrush)
        inset = o.width / 2 if o.width > 0 else 0
        rr = r.adjusted(inset, inset, -inset, -inset) if r.width() > o.width and r.height() > o.width else r
        if o.kind == "ellipse":
            painter.drawEllipse(rr)
        else:
            painter.drawRect(rr)


# ---------------------------------------------------------------------------
# lines and arrows
# ---------------------------------------------------------------------------
class LineItem(ObjectItem):
    handle_names = ("p1", "p2")

    def _pts(self) -> tuple[QPointF, QPointF]:
        x0, y0 = self.obj.rect[0], self.obj.rect[1]
        (a, b) = self.obj.points
        return QPointF(a[0] - x0, a[1] - y0), QPointF(b[0] - x0, b[1] - y0)

    def local_rect(self) -> QRectF:
        a, b = self._pts()
        return QRectF(a, b).normalized()

    def boundingRect(self) -> QRectF:
        m = HANDLE_PX * self.px() + max(8.0, self.obj.width * 4)
        return self.local_rect().adjusted(-m, -m, m, m)

    def shape(self) -> QPainterPath:
        a, b = self._pts()
        path = QPainterPath(a)
        path.lineTo(b)
        from PySide6.QtGui import QPainterPathStroker

        stroker = QPainterPathStroker()
        stroker.setWidth(max(self.obj.width, 6 * self.px()))
        out = stroker.createStroke(path)
        if self.isSelected():
            for _n, r in self.handles():
                out.addRect(r)
        return out

    def handles(self):
        a, b = self._pts()
        s = HANDLE_PX * self.px()
        return [("p1", QRectF(a.x() - s / 2, a.y() - s / 2, s, s)), ("p2", QRectF(b.x() - s / 2, b.y() - s / 2, s, s))]

    def paint_content(self, painter: QPainter) -> None:
        o = self.obj
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(qcolor(o.color, o.opacity), o.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        a, b = self._pts()
        painter.drawLine(QLineF(a, b))
        if o.kind == "arrow":
            head = arrow_head((a.x(), a.y()), (b.x(), b.y()), o.width)
            painter.setBrush(qcolor(o.color, o.opacity))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in head]))

    def paint_selection(self, painter: QPainter) -> None:
        pen = QPen(ACCENT, 1.2)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        for _n, r in self.handles():
            painter.drawEllipse(r)

    def resize_to(self, handle, start, p, shift) -> None:
        pts = [list(pt) for pt in self.obj.points]
        i = 0 if handle == "p1" else 1
        other = pts[1 - i]
        x, y = p.x(), p.y()
        if shift:  # snap to 45 degrees
            dx, dy = x - other[0], y - other[1]
            ang = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
            dist = math.hypot(dx, dy)
            x, y = other[0] + dist * math.cos(ang), other[1] + dist * math.sin(ang)
        pts[i] = [x, y]
        self.obj.points = pts
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        self.obj.rect = (min(xs), min(ys), max(xs), max(ys))
        self.sync()
        self.editor.object_live_changed(self)


# ---------------------------------------------------------------------------
# freehand drawings
# ---------------------------------------------------------------------------
class InkItem(ObjectItem):
    def keep_aspect(self, handle, shift) -> bool:
        return not shift

    def local_rect(self) -> QRectF:
        return QRectF(0, 0, max(1.0, self.obj.w), max(1.0, self.obj.h))

    def paint_content(self, painter: QPainter) -> None:
        o = self.obj
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(qcolor(o.color, o.opacity), o.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x0, y0 = o.rect[0], o.rect[1]
        for stroke in o.points:
            if len(stroke) == 1:
                painter.drawPoint(QPointF(stroke[0][0] - x0, stroke[0][1] - y0))
                continue
            path = QPainterPath(QPointF(stroke[0][0] - x0, stroke[0][1] - y0))
            for pt in stroke[1:]:
                path.lineTo(pt[0] - x0, pt[1] - y0)
            painter.drawPath(path)

    def apply_rect(self, r: QRectF) -> None:
        x0, y0, x1, y1 = self.obj.rect
        sw = (r.width() / (x1 - x0)) if x1 > x0 else 1.0
        sh = (r.height() / (y1 - y0)) if y1 > y0 else 1.0
        self.obj.points = [[[r.left() + (p[0] - x0) * sw, r.top() + (p[1] - y0) * sh] for p in stroke] for stroke in self.obj.points]
        super().apply_rect(r)


# ---------------------------------------------------------------------------
# text markup (highlight / underline / strikethrough) and notes
# ---------------------------------------------------------------------------
class MarkupItem(ObjectItem):
    movable = False
    handle_names = ()

    def sync(self) -> None:
        xs = [q[0] for q in self.obj.points] + [q[2] for q in self.obj.points]
        ys = [q[1] for q in self.obj.points] + [q[3] for q in self.obj.points]
        if xs:
            self.obj.rect = (min(xs), min(ys), max(xs), max(ys))
        super().sync()

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        x0, y0 = self.obj.rect[0], self.obj.rect[1]
        for q in self.obj.points:
            path.addRect(QRectF(q[0] - x0, q[1] - y0, q[2] - q[0], q[3] - q[1]))
        return path

    def paint_content(self, painter: QPainter) -> None:
        o = self.obj
        x0, y0 = o.rect[0], o.rect[1]
        for q in o.points:
            r = QRectF(q[0] - x0, q[1] - y0, q[2] - q[0], q[3] - q[1])
            if o.kind == "highlight":
                painter.setCompositionMode(QPainter.CompositionMode_Multiply)
                painter.fillRect(r, qcolor(o.color, max(0.15, o.opacity)))
            else:
                pen = QPen(qcolor(o.color, o.opacity), max(0.8, r.height() * 0.07))
                painter.setPen(pen)
                y = r.bottom() - r.height() * 0.08 if o.kind == "underline" else r.center().y()
                painter.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

    def paint_selection(self, painter: QPainter) -> None:
        pen = QPen(ACCENT, 1.2, Qt.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(self.shape())


class NoteItem(ObjectItem):
    handle_names = ()
    SIZE = 20.0

    def local_rect(self) -> QRectF:
        return QRectF(0, 0, self.SIZE, self.SIZE)

    def sync(self) -> None:
        x0, y0 = self.obj.rect[0], self.obj.rect[1]
        self.obj.rect = (x0, y0, x0 + self.SIZE, y0 + self.SIZE)
        self.setToolTip(self.obj.text or "(empty note)")
        super().sync()

    def paint_content(self, painter: QPainter) -> None:
        r = self.local_rect().adjusted(1, 1, -1, -1)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(0, 0, 0, 90), 0.8))
        painter.setBrush(qcolor(self.obj.color or "#FFD23F", max(0.4, self.obj.opacity)))
        painter.drawRoundedRect(r, 3, 3)
        painter.setPen(QPen(QColor(60, 60, 60), 1.2))
        for i in range(3):
            y = r.top() + r.height() * (0.32 + 0.18 * i)
            painter.drawLine(QPointF(r.left() + 4, y), QPointF(r.right() - (4 if i < 2 else 8), y))


ITEM_CLASSES = {
    "text": TextItem, "image": ImageItem, "rect": BoxItem, "ellipse": BoxItem, "whiteout": BoxItem,
    "redact": BoxItem, "link": BoxItem, "line": LineItem, "arrow": LineItem, "ink": InkItem,
    "highlight": MarkupItem, "underline": MarkupItem, "strikeout": MarkupItem, "note": NoteItem,
}


def make_item(editor, page_item, obj: EditObject) -> ObjectItem:
    return ITEM_CLASSES.get(obj.kind, BoxItem)(editor, page_item, obj)


__all__ = ["make_item", "ObjectItem", "TextItem", "ImageItem", "BoxItem", "LineItem", "InkItem", "MarkupItem", "NoteItem", "QFont"]
