"""Page canvas: pages stacked vertically, rendered lazily, with editable object items on top."""

from __future__ import annotations

import logging

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsItem,
    QGraphicsObject,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
)

from .items import ObjectItem, TextItem, make_item
from .model import PageModel

log = logging.getLogger("fileconverter")

GAP = 16.0
SCREEN_PX_PER_PT = 96.0 / 72.0
MAX_RENDER_PIXELS = 36_000_000


def rotation_transform(rotation: int, w: float, h: float) -> QTransform:
    """Unrotated page coordinates -> displayed coordinates (same as PyMuPDF's rotation matrix)."""
    r = rotation % 360
    if r == 90:
        return QTransform(0, 1, -1, 0, h, 0)
    if r == 180:
        return QTransform(-1, 0, 0, -1, w, h)
    if r == 270:
        return QTransform(0, -1, 1, 0, 0, w)
    return QTransform()


class PageItem(QGraphicsObject):
    def __init__(self, editor, pm: PageModel):
        super().__init__()
        self.editor = editor
        self.pm = pm
        self.setAcceptedMouseButtons(Qt.NoButton)
        self.content = QGraphicsRectItem(self)
        self.content.setPen(Qt.NoPen)
        self.content.setBrush(Qt.NoBrush)
        self.content.setAcceptedMouseButtons(Qt.NoButton)
        self.bg = QGraphicsPixmapItem(self.content)
        self.bg.setTransformationMode(Qt.SmoothTransformation)
        self.bg.setAcceptedMouseButtons(Qt.NoButton)
        self.bg.setZValue(-1_000_000)
        self.items: dict[str, ObjectItem] = {}
        self.render_scale = 0.0
        self.bg_dirty = True
        self.apply_geometry()

    # ---- geometry -------------------------------------------------------------------------
    def display_size(self) -> tuple[float, float]:
        return self.pm.display_size()

    def boundingRect(self) -> QRectF:
        w, h = self.display_size()
        return QRectF(-3, -3, w + 7, h + 8)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        w, h = self.display_size()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 28))
        painter.drawRect(QRectF(1.5, 2.5, w, h))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawRect(QRectF(0, 0, w, h))

    def apply_geometry(self) -> None:
        self.prepareGeometryChange()
        self.content.setRect(QRectF(0, 0, self.pm.width, self.pm.height))
        self.content.setTransform(rotation_transform(self.pm.rotation, self.pm.width, self.pm.height))
        self.update()

    def to_page(self, scene_pos: QPointF) -> QPointF:
        return self.content.mapFromScene(scene_pos)

    def contains_page_point(self, p: QPointF) -> bool:
        return 0 <= p.x() <= self.pm.width and 0 <= p.y() <= self.pm.height

    # ---- objects -------------------------------------------------------------------------
    def sync_objects(self) -> None:
        ids = {o.id for o in self.pm.objects}
        for oid in list(self.items):
            if oid not in ids:
                item = self.items.pop(oid)
                if item is self.editor.editing_item:
                    self.editor.editing_item = None
                    self.editor.text_editing_changed.emit(False)
                if item.scene() is not None:
                    item.scene().removeItem(item)
        for z, obj in enumerate(self.pm.objects):
            item = self.items.get(obj.id)
            if item is None or item.obj is not obj:
                if item is not None and item.scene() is not None:
                    item.scene().removeItem(item)
                item = make_item(self.editor, self, obj)
                self.items[obj.id] = item
            elif not (isinstance(item, TextItem) and item.editing):
                item.sync()
            base = 200_000 if obj.kind == "redact" else 100_000 if obj.kind in ("note", "link") else 0
            item.setZValue(base + z)

    # ---- background -------------------------------------------------------------------------
    def set_background(self, image: QImage, scale: float) -> None:
        self.bg.setPixmap(QPixmap.fromImage(image))
        self.bg.setScale(1.0 / scale)
        self.render_scale = scale
        self.bg_dirty = False

    def clear_background(self) -> None:
        if self.render_scale:
            self.bg.setPixmap(QPixmap())
            self.render_scale = 0.0


class EditorView(QGraphicsView):
    zoom_changed = Signal(float)
    current_page_changed = Signal(int)

    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setRubberBandSelectionMode(Qt.IntersectsItemShape)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.setFrameShape(QFrame.NoFrame)
        from ..gui.theme import colors

        dark = QColor(colors()["bg"]).lightness() < 100
        self.setBackgroundBrush(QColor("#0A0C10" if dark else "#E3E6ED"))
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.page_items: dict[str, PageItem] = {}
        self.ordered: list[PageItem] = []
        self.zoom = 1.0
        self.fit_mode: str | None = "width"
        self.tool = None
        self._move_start: dict = {}
        self._pan: QPointF | None = None
        self._current = -1
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render_next)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(lambda _v: self.schedule_render())

    # ---- pages -------------------------------------------------------------------------
    def rebuild(self) -> None:
        pages = self.editor.doc.pages
        ids = {p.id for p in pages}
        for pid in list(self.page_items):
            if pid not in ids:
                item = self.page_items.pop(pid)
                self.scene().removeItem(item)
        self.ordered = []
        for pm in pages:
            item = self.page_items.get(pm.id)
            if item is None:
                item = PageItem(self.editor, pm)
                self.page_items[pm.id] = item
                self.scene().addItem(item)
                if not pm.annots_loaded:
                    self.editor.doc.import_annotations(pm)
            elif item.pm is not pm:
                item.pm = pm
            item.apply_geometry()
            item.sync_objects()
            self.ordered.append(item)
        self.layout_pages()

    def layout_pages(self) -> None:
        widths = [it.display_size()[0] for it in self.ordered] or [595]
        maxw = max(widths)
        y = 0.0
        for it in self.ordered:
            w, h = it.display_size()
            it.setPos((maxw - w) / 2, y)
            y += h + GAP
        self.scene().setSceneRect(QRectF(-GAP, -GAP, maxw + GAP * 2, max(y, 10) + GAP))
        if self.fit_mode:
            self.apply_fit()
        self.schedule_render()

    def page_item(self, page_id: str) -> PageItem | None:
        return self.page_items.get(page_id)

    def page_item_at(self, scene_pos: QPointF) -> PageItem | None:
        for it in self.ordered:
            p = it.to_page(scene_pos)
            if it.contains_page_point(p):
                return it
        return None

    def page_index_of(self, item: PageItem) -> int:
        try:
            return self.ordered.index(item)
        except ValueError:
            return -1

    # ---- zoom ---------------------------------------------------------------------------
    def pixels_per_point(self) -> float:
        return self.transform().m11() or 1.0

    def set_zoom(self, zoom: float, keep_fit: bool = False) -> None:
        zoom = max(0.1, min(8.0, zoom))
        if not keep_fit:
            self.fit_mode = None
        center = self.mapToScene(self.viewport().rect().center())
        self.zoom = zoom
        s = zoom * SCREEN_PX_PER_PT
        self.setTransform(QTransform.fromScale(s, s))
        if not keep_fit:
            self.centerOn(center)
        self.zoom_changed.emit(zoom)
        self.schedule_render()
        for it in self.ordered:
            for obj_item in it.items.values():
                obj_item.prepareGeometryChange()

    def zoom_by(self, factor: float) -> None:
        self.set_zoom(self.zoom * factor)

    def fit(self, mode: str) -> None:
        self.fit_mode = mode
        self.apply_fit()

    def apply_fit(self) -> None:
        if not self.ordered:
            return
        vw = max(50, self.viewport().width() - 6)
        vh = max(50, self.viewport().height() - 6)
        w = max(it.display_size()[0] for it in self.ordered) + GAP * 2  # page plus the scene margins
        if self.fit_mode == "page":
            cur = self.ordered[max(0, self.current_page_index())]
            pw, ph = cur.display_size()
            zoom = min(vw / (pw + GAP * 2), vh / (ph + GAP * 2)) / SCREEN_PX_PER_PT
        else:
            zoom = vw / w / SCREEN_PX_PER_PT
        self.set_zoom(zoom, keep_fit=True)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.fit_mode:
            self.apply_fit()
        self.schedule_render()

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            self.zoom_by(factor)
            event.accept()
            return
        super().wheelEvent(event)

    # ---- rendering -----------------------------------------------------------------------
    def schedule_render(self) -> None:
        self._render_timer.start(25)

    def visible_page_items(self, extra: int = 1) -> list[PageItem]:
        rect = self.mapToScene(self.viewport().rect()).boundingRect()
        idx = [i for i, it in enumerate(self.ordered) if it.sceneBoundingRect().intersects(rect)]
        if not idx:
            return []
        lo, hi = max(0, min(idx) - extra), min(len(self.ordered) - 1, max(idx) + extra)
        center = rect.center().y()
        items = self.ordered[lo:hi + 1]
        return sorted(items, key=lambda it: abs(it.sceneBoundingRect().center().y() - center))

    def desired_scale(self, item: PageItem) -> float:
        dpr = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
        scale = self.pixels_per_point() * dpr
        w, h = item.pm.width, item.pm.height
        if w * h * scale * scale > MAX_RENDER_PIXELS:
            scale = (MAX_RENDER_PIXELS / (w * h)) ** 0.5
        return max(0.1, scale)

    def _render_next(self) -> None:
        wanted = self.visible_page_items(extra=1)
        keep = set(wanted)
        for it in self.ordered:
            if it not in keep:
                it.clear_background()
        for it in wanted:
            scale = self.desired_scale(it)
            if it.bg_dirty or not it.render_scale or abs(it.render_scale - scale) / scale > 0.12:
                try:
                    pix = self.editor.doc.render(it.pm, scale)
                    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                    it.set_background(img, scale)
                except Exception:
                    log.exception("rendering page failed")
                    it.bg_dirty = False
                    it.render_scale = scale
                self._render_timer.start(1)  # continue with the next page on the next event loop turn
                return

    def invalidate_page(self, page_id: str) -> None:
        it = self.page_items.get(page_id)
        if it is not None:
            it.bg_dirty = True
            self.schedule_render()

    # ---- navigation ------------------------------------------------------------------------
    def current_page_index(self) -> int:
        if not self.ordered:
            return -1
        rect = self.mapToScene(self.viewport().rect()).boundingRect()
        probe = rect.top() + rect.height() * 0.35
        best, dist = 0, float("inf")
        for i, it in enumerate(self.ordered):
            r = it.sceneBoundingRect()
            if r.top() <= probe <= r.bottom():
                return i
            d = min(abs(r.top() - probe), abs(r.bottom() - probe))
            if d < dist:
                best, dist = i, d
        return best

    def _scrolled(self, _v=None) -> None:
        self.schedule_render()
        cur = self.current_page_index()
        if cur != self._current:
            self._current = cur
            self.current_page_changed.emit(cur)

    def go_to_page(self, index: int) -> None:
        if 0 <= index < len(self.ordered):
            it = self.ordered[index]
            r = it.sceneBoundingRect()
            self.verticalScrollBar().setValue(int(self.mapFromScene(QPointF(r.left(), r.top() - GAP / 2)).y() + self.verticalScrollBar().value()))
            self._scrolled()

    def ensure_visible_rect(self, page_item: PageItem, page_rect: QRectF) -> None:
        r = page_item.content.mapRectToScene(page_rect)
        self.ensureVisible(r, 60, 120)

    # ---- selection helpers --------------------------------------------------------------------
    def selected_object_items(self) -> list[ObjectItem]:
        return [it for it in self.scene().selectedItems() if isinstance(it, ObjectItem)]

    def select_ids(self, page_id: str, ids: list[str]) -> None:
        it = self.page_items.get(page_id)
        if it is None:
            return
        self.scene().clearSelection()
        for oid in ids:
            item = it.items.get(oid)
            if item is not None:
                item.setSelected(True)

    @staticmethod
    def object_item_for(item) -> ObjectItem | None:
        while item is not None:
            if isinstance(item, ObjectItem):
                return item
            item = item.parentItem()
        return None

    # ---- mouse -----------------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton or (self.tool and self.tool.name == "hand" and event.button() == Qt.LeftButton):
            self._pan = event.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        pos = event.position().toPoint()
        scene_pos = self.mapToScene(pos)
        obj_item = self.object_item_for(self.itemAt(pos))
        editing = self.editor.editing_item
        if editing is not None and obj_item is not editing:
            editing.finish_edit()
        if event.button() == Qt.LeftButton and self.tool and self.tool.press(event, scene_pos, obj_item):
            event.accept()
            return
        super().mousePressEvent(event)
        if event.button() == Qt.LeftButton:
            self._move_start = {it: QPointF(it.pos()) for it in self.selected_object_items() if it.flags() & QGraphicsItem.ItemIsMovable}

    def mouseMoveEvent(self, event) -> None:
        if self._pan is not None:
            delta = event.position() - self._pan
            self._pan = event.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - delta.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - delta.y()))
            event.accept()
            return
        scene_pos = self.mapToScene(event.position().toPoint())
        if self.tool and self.tool.dragging:
            self.tool.move(event, scene_pos)
            event.accept()
            return
        if self.tool and not (event.buttons() & Qt.LeftButton):
            self.tool.hover(event, scene_pos, self.object_item_for(self.itemAt(event.position().toPoint())))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._pan is not None:
            self._pan = None
            self.viewport().unsetCursor()
            if self.tool:
                self.tool.apply_cursor()
            event.accept()
            return
        scene_pos = self.mapToScene(event.position().toPoint())
        if self.tool and self.tool.dragging:
            self.tool.release(event, scene_pos)
            event.accept()
            return
        super().mouseReleaseEvent(event)
        if self._move_start:
            moved = [(it, it.pos() - start) for it, start in self._move_start.items() if it.scene() and (it.pos() - start).manhattanLength() > 0.01]
            self._move_start = {}
            if moved:
                self.editor.commit_moves(moved)

    def mouseDoubleClickEvent(self, event) -> None:
        obj_item = self.object_item_for(self.itemAt(event.position().toPoint()))
        if obj_item is None and self.tool and self.tool.double_click(event, self.mapToScene(event.position().toPoint())):
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:
        if self.editor.editing_item is not None:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and self.selected_object_items():
            step = 10.0 if event.modifiers() & Qt.ShiftModifier else 1.0
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(key, 0.0)
            dy = {Qt.Key_Up: -step, Qt.Key_Down: step}.get(key, 0.0)
            self.editor.nudge(dx, dy)
            event.accept()
            return
        if key == Qt.Key_Escape:
            if self.tool and self.tool.dragging:
                self.tool.cancel()
            elif self.selected_object_items():
                self.scene().clearSelection()
            else:
                self.editor.request_tool("select")
            event.accept()
            return
        if key in (Qt.Key_PageDown, Qt.Key_PageUp) and not event.modifiers():
            self.go_to_page(self.current_page_index() + (1 if key == Qt.Key_PageDown else -1))
            event.accept()
            return
        super().keyPressEvent(event)

    # ---- drag & drop ----------------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        scene_pos = self.mapToScene(event.position().toPoint())
        if self.editor.handle_drop(event.mimeData(), scene_pos):
            event.acceptProposedAction()
        else:
            super().dropEvent(event)
