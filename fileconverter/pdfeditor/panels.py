"""Property bar, page thumbnails, find bar and colour picker."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QImage, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QGraphicsRectItem,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSizePolicy,
    QSpinBox,
    QToolBar,
    QToolButton,
    QWidget,
    QWidgetAction,
)

from ..gui.theme import colors
from .fonts import font_index
from .icons import icon
from .textlayout import FOREGROUND_BRUSH

PRESET_COLORS = ["#000000", "#404040", "#7F7F7F", "#BFBFBF", "#FFFFFF", "#DC2626", "#EA580C", "#F59E0B",
                 "#FFE600", "#16A34A", "#0D9488", "#0EA5E9", "#2563EB", "#4F46E5", "#7C3AED", "#DB2777"]


def swatch_icon(color: str | None, size: int = 16) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(2, 2, size * 2 - 4, size * 2 - 4)
    p.setPen(QPen(QColor(120, 120, 120), 2))
    p.setBrush(QBrush(QColor(color)) if color else QBrush(QColor("#FFFFFF")))
    p.drawRoundedRect(r, 5, 5)
    if not color:
        p.setPen(QPen(QColor("#DC2626"), 3))
        p.drawLine(r.bottomLeft(), r.topRight())
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


class ColorButton(QToolButton):
    color_changed = Signal(object)

    def __init__(self, tooltip: str, allow_none: bool = False, parent=None):
        super().__init__(parent)
        self.setToolTip(tooltip)
        self.setFocusPolicy(Qt.NoFocus)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setAutoRaise(True)
        self._color: str | None = "#000000"
        menu = QMenu(self)
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(8, 8, 8, 4)
        grid.setSpacing(4)
        for i, c in enumerate(PRESET_COLORS):
            b = QToolButton()
            b.setFixedSize(22, 22)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(c)
            b.setStyleSheet(f"QToolButton {{ background: {c}; border: 1px solid #9CA3AF; border-radius: 4px; }}"
                            "QToolButton:hover { border: 2px solid #4F46E5; }")
            b.clicked.connect(lambda _=False, col=c: self._pick(col))
            grid.addWidget(b, i // 8, i % 8)
        act = QWidgetAction(menu)
        act.setDefaultWidget(grid_host)
        menu.addAction(act)
        if allow_none:
            menu.addAction(swatch_icon(None), "No colour", lambda: self._pick(None))
        menu.addAction("More colours…", self._more)
        self.setMenu(menu)
        self.set_color(self._color)

    def _pick(self, color) -> None:
        self.menu().close()
        self.set_color(color)
        self.color_changed.emit(color)

    def _more(self) -> None:
        c = QColorDialog.getColor(QColor(self._color or "#000000"), self, "Choose colour")
        if c.isValid():
            self._pick(c.name().upper())

    def set_color(self, color: str | None) -> None:
        self._color = color
        self.setIcon(swatch_icon(color))

    def color(self) -> str | None:
        return self._color


class PropertyBar(QToolBar):
    """Formatting controls; what is shown depends on the active tool or the selection."""

    def __init__(self, editor, parent=None):
        super().__init__("Format", parent)
        self.editor = editor
        self.setMovable(False)
        self.setIconSize(QSize(16, 16))
        self.setObjectName("PropertyBar")
        self._updating = False
        c = colors()
        self.hint = QLabel("  Select an object, or choose a tool, to see its options.")
        self.hint.setObjectName("FileMeta")
        self.a_hint = self.addWidget(self.hint)

        self.font = QComboBox()
        self.font.setMaxVisibleItems(22)
        self.font.setMinimumWidth(170)
        self.font.addItems(font_index().families())
        self.font.setToolTip("Font")
        self.font.currentTextChanged.connect(lambda v: self._emit({"font": v}))
        self.size = QDoubleSpinBox()
        self.size.setRange(4, 300)
        self.size.setDecimals(1)
        self.size.setSingleStep(1)
        self.size.setSuffix(" pt")
        self.size.setToolTip("Font size")
        self.size.setKeyboardTracking(False)
        self.size.valueChanged.connect(lambda v: self._emit({"size": v}))
        self.bold = self._toggle("bold", "Bold (Ctrl+B)", lambda v: self._emit({"bold": v}))
        self.italic = self._toggle("italic", "Italic (Ctrl+I)", lambda v: self._emit({"italic": v}))
        self.underline = self._toggle("underline", "Underline (Ctrl+U)", lambda v: self._emit({"underline": v}))
        self.strike = self._toggle("strikeout", "Strikethrough", lambda v: self._emit({"strike": v}))
        self.text_color = ColorButton("Text colour")
        self.text_color.color_changed.connect(lambda v: self._emit({"color": v}))
        self.align_group = QButtonGroup(self)
        self.align_group.setExclusive(True)
        self.align_buttons = {}
        for key, glyph, tip in (("left", "align_left", "Align left"), ("center", "align_center", "Centre"), ("right", "align_right", "Align right")):
            b = self._toggle(glyph, tip, None)
            b.clicked.connect(lambda _=False, k=key: self._emit({"align": k}))
            self.align_group.addButton(b)
            self.align_buttons[key] = b
        self.text_actions = [self.addWidget(self.font), self.addWidget(self.size)] + \
            [self.addWidget(w) for w in (self.bold, self.italic, self.underline, self.strike, self.text_color)]
        self.text_actions += [self.addSeparator()] + [self.addWidget(b) for b in self.align_buttons.values()]

        self.stroke_label = QLabel(" Line ")
        self.stroke_color = ColorButton("Line colour")
        self.stroke_color.color_changed.connect(lambda v: self._emit({"color": v}))
        self.fill_label = QLabel(" Fill ")
        self.fill_color = ColorButton("Fill colour", allow_none=True)
        self.fill_color.color_changed.connect(lambda v: self._emit({"fill": v}))
        self.width = QDoubleSpinBox()
        self.width.setRange(0, 40)
        self.width.setDecimals(1)
        self.width.setSingleStep(0.5)
        self.width.setSuffix(" pt")
        self.width.setToolTip("Line width")
        self.width.setKeyboardTracking(False)
        self.width.valueChanged.connect(lambda v: self._emit({"width": v}))
        self.a_stroke_label = self.addWidget(self.stroke_label)
        self.a_stroke = self.addWidget(self.stroke_color)
        self.a_width = self.addWidget(self.width)
        self.a_fill_label = self.addWidget(self.fill_label)
        self.a_fill = self.addWidget(self.fill_color)

        self.opacity_label = QLabel(" Opacity ")
        self.opacity = QSpinBox()
        self.opacity.setRange(5, 100)
        self.opacity.setSuffix(" %")
        self.opacity.setKeyboardTracking(False)
        self.opacity.valueChanged.connect(lambda v: self._emit({"opacity": v / 100.0}))
        self.a_opacity = [self.addWidget(self.opacity_label), self.addWidget(self.opacity)]

        self.rot_left = self._button("rotate_left", "Rotate picture left", lambda: self._emit({"rotate": 90}))
        self.rot_right = self._button("rotate_right", "Rotate picture right", lambda: self._emit({"rotate": -90}))
        self.aspect = self._toggle("lock", "Keep proportions when resizing (hold Shift to switch)", lambda v: self._emit({"keep_aspect": v}))
        self.image_actions = [self.addSeparator(), self.addWidget(self.rot_left), self.addWidget(self.rot_right), self.addWidget(self.aspect)]

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.addWidget(spacer)
        self.front = self._button("layers", "Bring to front", lambda: editor.arrange(True))
        self.back = self._button("layers", "Send to back", lambda: editor.arrange(False))
        self.back.setIcon(icon("layers", c["muted"], 16))
        self.delete = self._button("delete", "Delete (Del)", editor.delete_selected)
        self.arrange_actions = [self.addWidget(self.front), self.addWidget(self.back), self.addWidget(self.delete)]

        editor.selection_changed.connect(self.refresh)
        editor.text_editing_changed.connect(lambda _e: self.refresh())
        editor.tool_changed.connect(lambda _t: self.refresh())
        editor.live_changed.connect(self._live)
        self._cursor_timer = QTimer(self)
        self._cursor_timer.setInterval(250)
        self._cursor_timer.timeout.connect(self._sync_from_cursor)
        self.refresh()

    # ---- building helpers ---------------------------------------------------------------
    def _toggle(self, glyph: str, tip: str, slot) -> QToolButton:
        b = QToolButton()
        b.setCheckable(True)
        b.setFocusPolicy(Qt.NoFocus)
        b.setAutoRaise(True)
        b.setToolTip(tip)
        b.setIcon(icon(glyph, colors()["text"], 16))
        if slot is not None:
            b.toggled.connect(lambda v: slot(v) if not self._updating else None)
        return b

    def _button(self, glyph: str, tip: str, slot) -> QToolButton:
        b = QToolButton()
        b.setFocusPolicy(Qt.NoFocus)
        b.setAutoRaise(True)
        b.setToolTip(tip)
        b.setIcon(icon(glyph, colors()["text"], 16))
        b.clicked.connect(lambda: slot())
        return b

    def _emit(self, change: dict) -> None:
        if not self._updating:
            self.editor.apply_style(change)

    # ---- context ---------------------------------------------------------------------------
    def _show(self, actions, visible: bool) -> None:
        for a in actions if isinstance(actions, list) else [actions]:
            a.setVisible(visible)

    def _live(self) -> None:
        pass

    def refresh(self) -> None:
        ed = self.editor
        if ed.view is None:
            return
        items = ed.view.selected_object_items() if ed.editing_item is None else [ed.editing_item]
        kinds = {it.obj.kind for it in items}
        tool = ed.tool_name
        if not kinds and tool not in ("select", "edit", "hand"):
            kinds = {{"text": "text", "ink": "ink"}.get(tool, tool)}
        show_text = "text" in kinds
        show_stroke = bool(kinds & {"rect", "ellipse", "line", "arrow", "ink", "highlight", "underline", "strikeout", "note"})
        show_width = bool(kinds & {"rect", "ellipse", "line", "arrow", "ink"})
        show_fill = bool(kinds & {"rect", "ellipse", "whiteout", "redact"})
        show_opacity = bool(kinds - {"redact", "whiteout", "link"}) and bool(kinds)
        show_image = "image" in kinds
        self._show(self.a_hint, not kinds)
        self._show(self.text_actions, show_text)
        self._show([self.a_stroke_label, self.a_stroke], show_stroke)
        self._show(self.a_width, show_width)
        self._show([self.a_fill_label, self.a_fill], show_fill)
        self._show(self.a_opacity, show_opacity)
        self._show(self.image_actions, show_image)
        self._show(self.arrange_actions, bool(items) and ed.editing_item is None)
        self.stroke_label.setText(" Line " if show_width else " Colour ")
        self._load_values(items, kinds)
        if ed.editing_item is not None:
            self._cursor_timer.start()
        else:
            self._cursor_timer.stop()

    def _load_values(self, items, kinds) -> None:
        ed = self.editor
        s = ed.style
        self._updating = True
        try:
            obj = items[0].obj if items else None
            if "text" in kinds:
                run = None
                if obj is not None and obj.kind == "text" and obj.runs and obj.runs[0]:
                    run = obj.runs[0][0]
                fam = run["f"] if run else s["font"]
                self._set_font(fam)
                self.size.setValue(float(run["s"]) if run else s["size"])
                self.bold.setChecked(bool(run["b"]) if run else s["bold"])
                self.italic.setChecked(bool(run["i"]) if run else s["italic"])
                self.underline.setChecked(bool(run["u"]) if run else s["underline"])
                self.strike.setChecked(bool(run["k"]) if run else False)
                self.text_color.set_color(run["c"] if run else s["text_color"])
                align = obj.align if obj is not None and obj.kind == "text" else s["align"]
                if align in self.align_buttons:
                    self.align_buttons[align].setChecked(True)
            if obj is not None:
                self.stroke_color.set_color(obj.color)
                self.fill_color.set_color(obj.fill)
                self.width.setValue(obj.width)
                self.opacity.setValue(int(round(obj.opacity * 100)))
                self.aspect.setChecked(obj.keep_aspect)
            else:
                tool = ed.tool_name
                if tool == "ink":
                    self.stroke_color.set_color(s["ink_color"])
                    self.width.setValue(s["ink_width"])
                elif tool in ("highlight", "underline", "strikeout"):
                    self.stroke_color.set_color(ed.markup_color(tool))
                elif tool == "note":
                    self.stroke_color.set_color(s["note_color"])
                else:
                    self.stroke_color.set_color(s["stroke"])
                    self.width.setValue(s["stroke_width"])
                self.fill_color.set_color(s["whiteout"] if tool == "whiteout" else s["redact"] if tool == "redact" else s["fill"])
                self.opacity.setValue(int(round(s["opacity"] * 100)))
        finally:
            self._updating = False

    def _set_font(self, family: str) -> None:
        i = self.font.findText(family, Qt.MatchFixedString)
        if i < 0:
            self.font.addItem(family)
            i = self.font.count() - 1
        self.font.setCurrentIndex(i)

    def _sync_from_cursor(self) -> None:
        item = self.editor.editing_item
        if item is None:
            self._cursor_timer.stop()
            return
        fmt = item.current_format()
        if fmt is None:
            return
        self._updating = True
        try:
            fams = fmt.fontFamilies()
            if fams:
                self._set_font(fams[0] if isinstance(fams, (list, tuple)) else str(fams))
            if fmt.fontPointSize() > 0 and abs(self.size.value() - fmt.fontPointSize()) > 0.05 and not self.size.hasFocus():
                self.size.setValue(fmt.fontPointSize())
            self.bold.setChecked(fmt.fontWeight() >= 600)
            self.italic.setChecked(fmt.fontItalic())
            self.underline.setChecked(fmt.fontUnderline())
            self.strike.setChecked(fmt.fontStrikeOut())
            if fmt.hasProperty(FOREGROUND_BRUSH):
                self.text_color.set_color(fmt.foreground().color().name().upper())
        finally:
            self._updating = False


class PagesPanel(QListWidget):
    """Page thumbnails: click to jump, drag to reorder, right-click for page actions."""

    page_activated = Signal(int)
    context_requested = Signal(object)

    THUMB_W = 116

    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.TopToBottom)
        self.setWrapping(False)
        self.setMovement(QListView.Snap)
        self.setResizeMode(QListView.Adjust)
        self.setIconSize(QSize(self.THUMB_W, int(self.THUMB_W * 1.42)))
        self.setSpacing(6)
        self.setUniformItemSizes(False)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(self.THUMB_W + 44)
        self.setMaximumWidth(self.THUMB_W + 60)
        self.setObjectName("PagesPanel")
        c = colors()
        self.setStyleSheet(
            f"QListWidget#PagesPanel {{ background: {c['surface_alt']}; border: none; border-right: 1px solid {c['border']}; }}"
            f"QListWidget#PagesPanel::item {{ border: 2px solid transparent; border-radius: 6px; padding: 3px; color: {c['muted']}; }}"
            f"QListWidget#PagesPanel::item:selected {{ border: 2px solid {c['primary']}; background: transparent; color: {c['primary']}; }}"
            f"QListWidget#PagesPanel::item:hover:!selected {{ border: 2px solid {c['border_strong']}; }}")
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self.context_requested.emit(self.mapToGlobal(pos)))
        self.itemClicked.connect(lambda it: self.page_activated.emit(self.row(it)))
        self._thumbs: dict[tuple, QIcon] = {}
        self._pending: list[str] = []
        self._timer = QTimer(self)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._render_one)
        self._syncing = False

    def page_ids(self) -> list[str]:
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())]

    def selected_ids(self) -> list[str]:
        return [it.data(Qt.UserRole) for it in sorted(self.selectedItems(), key=self.row)]

    def rebuild(self) -> None:
        self._syncing = True
        selected = set(self.selected_ids())
        self.clear()
        for i, pm in enumerate(self.editor.doc.pages):
            item = QListWidgetItem(self._placeholder(pm), str(i + 1))
            item.setData(Qt.UserRole, pm.id)
            item.setTextAlignment(Qt.AlignHCenter)
            key = self._key(pm)
            if key in self._thumbs:
                item.setIcon(self._thumbs[key])
            else:
                self._pending.append(pm.id)
            self.addItem(item)
            if pm.id in selected:
                item.setSelected(True)
        self._syncing = False
        if self._pending:
            self._timer.start()

    def _key(self, pm) -> tuple:
        return (pm.src, pm.index, pm.rotation, len(pm.removals), tuple(sorted(pm.form_values.items(), key=lambda kv: str(kv[0]))) if pm.form_values else ())

    def _placeholder(self, pm) -> QIcon:
        w, h = pm.display_size()
        tw = self.THUMB_W
        th = int(tw * h / max(w, 1))
        pix = QPixmap(tw, max(10, th))
        pix.fill(QColor("#FFFFFF"))
        ic = QIcon(pix)
        ic.addPixmap(pix, QIcon.Selected)
        return ic

    def refresh_page(self, page_id: str) -> None:
        if page_id not in self._pending:
            self._pending.append(page_id)
        self._timer.start()

    def _render_one(self) -> None:
        if not self._pending:
            self._timer.stop()
            return
        pid = self._pending.pop(0)
        pm = self.editor.doc.page_by_id(pid)
        if pm is None:
            return
        try:
            scale = self.THUMB_W * 2 / max(pm.display_size()[0], 1)
            pix = self.editor.doc.render(pm, scale)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
            if pm.rotation:
                img = img.transformed(QTransform().rotate(pm.rotation), Qt.SmoothTransformation)
            qp = QPixmap.fromImage(img)
            qp.setDevicePixelRatio(2)
            ic = QIcon(qp)
            ic.addPixmap(qp, QIcon.Selected)
        except Exception:
            return
        self._thumbs[self._key(pm)] = ic
        for i in range(self.count()):
            if self.item(i).data(Qt.UserRole) == pid:
                self.item(i).setIcon(ic)

    def set_current(self, index: int) -> None:
        if 0 <= index < self.count() and not self._syncing:
            self._syncing = True
            item = self.item(index)
            if not item.isSelected() or len(self.selectedItems()) <= 1:
                self.setCurrentItem(item)
            self.scrollToItem(item)
            self._syncing = False

    def dropEvent(self, event) -> None:
        before = self.page_ids()
        super().dropEvent(event)
        after = self.page_ids()
        if after != before and len(after) == len(before):
            QTimer.singleShot(0, lambda: self.editor.reorder_pages(after))


class FindBar(QWidget):
    closed = Signal()

    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.hits: list = []
        self.index = -1
        self._needle = ""
        self._overlays: list = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Find text in the document…")
        self.edit.setClearButtonEnabled(True)
        self.edit.setMinimumWidth(260)
        self.edit.returnPressed.connect(self.next)
        self.count = QLabel("")
        self.count.setObjectName("FileMeta")
        prev_b = QToolButton()
        prev_b.setIcon(icon("chevron_up", colors()["text"], 14))
        prev_b.setToolTip("Previous (Shift+Enter)")
        prev_b.clicked.connect(self.prev)
        next_b = QToolButton()
        next_b.setIcon(icon("chevron_down", colors()["text"], 14))
        next_b.setToolTip("Next (Enter)")
        next_b.clicked.connect(self.next)
        close_b = QToolButton()
        close_b.setIcon(icon("close", colors()["text"], 14))
        close_b.setToolTip("Close (Esc)")
        close_b.clicked.connect(self.close_bar)
        for w in (QLabel("Find:"), self.edit, prev_b, next_b, self.count):
            lay.addWidget(w)
        lay.addStretch(1)
        lay.addWidget(close_b)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.close_bar()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ShiftModifier:
            self.prev()
            return
        super().keyPressEvent(event)

    def open_bar(self) -> None:
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()

    def close_bar(self) -> None:
        self._clear()
        self.hide()
        self.closed.emit()

    def _clear(self) -> None:
        for it in self._overlays:
            if it.scene() is not None:
                it.scene().removeItem(it)
        self._overlays = []

    def _search(self) -> None:
        self._needle = self.edit.text()
        self.hits = self.editor.find_all(self._needle)
        self.index = -1
        self._draw()

    def _draw(self) -> None:
        self._clear()
        view = self.editor.view
        for i, (pid, rect) in enumerate(self.hits):
            pi = view.page_item(pid)
            if pi is None:
                continue
            box = QGraphicsRectItem(rect.adjusted(-1, -1, 1, 1))
            current = i == self.index
            box.setBrush(QBrush(QColor(255, 140, 0, 120) if current else QColor(255, 230, 0, 90)))
            box.setPen(QPen(Qt.NoPen))
            box.setParentItem(pi.content)
            box.setZValue(800_000)
            box.setAcceptedMouseButtons(Qt.NoButton)
            self._overlays.append(box)
        total = len(self.hits)
        self.count.setText(f"{self.index + 1} of {total}" if total and self.index >= 0 else (f"{total} found" if total else ("No matches" if self._needle else "")))

    def _go(self, step: int) -> None:
        if self.edit.text() != self._needle or not self.hits:
            self._search()
        if not self.hits:
            return
        self.index = (self.index + step) % len(self.hits)
        self._draw()
        pid, rect = self.hits[self.index]
        pi = self.editor.view.page_item(pid)
        if pi is not None:
            self.editor.view.ensure_visible_rect(pi, rect)

    def next(self) -> None:
        self._go(1)

    def prev(self) -> None:
        self._go(-1)
