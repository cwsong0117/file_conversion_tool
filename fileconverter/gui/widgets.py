"""Reusable widgets: drop zone, format picker popup and file rows."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.formats import CATEGORIES, FORMATS, human_size
from .icons import file_badge, glyph_icon, glyph_pixmap
from .theme import colors, repolish


# ---------------------------------------------------------------------------
# drop zone
# ---------------------------------------------------------------------------
class DropZone(QFrame):
    """Large dashed area that invites dropping files; shrinks once files are added."""

    browse_files = Signal()
    browse_folder = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setProperty("dragging", False)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        self.title = QLabel("Drag & drop files here")
        self.title.setObjectName("DropTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.hint = QLabel(
            "Images · PDF · Word · Excel · PowerPoint · eBooks · Audio · Video · Archives · Fonts · Data"
        )
        self.hint.setObjectName("DropHint")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)

        self.files_btn = QPushButton("  Choose files")
        self.files_btn.setObjectName("Primary")
        self.files_btn.setCursor(Qt.PointingHandCursor)
        self.files_btn.clicked.connect(self.browse_files)
        self.folder_btn = QPushButton("  Add folder")
        self.folder_btn.setCursor(Qt.PointingHandCursor)
        self.folder_btn.clicked.connect(self.browse_folder)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.files_btn)
        buttons.addSpacing(8)
        buttons.addWidget(self.folder_btn)
        buttons.addStretch(1)

        # expanded layout (empty list)
        self.big_box = QWidget()
        big = QVBoxLayout(self.big_box)
        big.setContentsMargins(24, 24, 24, 24)
        big.setSpacing(10)
        big.addStretch(1)
        big.addWidget(self.icon)
        big.addWidget(self.title)
        or_label = QLabel("or")
        or_label.setObjectName("DropHint")
        or_label.setAlignment(Qt.AlignCenter)
        big.addWidget(or_label)
        big.addLayout(buttons)
        big.addSpacing(6)
        big.addWidget(self.hint)
        big.addStretch(1)

        # compact one-line layout (files already added)
        self.small_box = QWidget()
        small = QHBoxLayout(self.small_box)
        small.setContentsMargins(16, 6, 16, 6)
        small.setSpacing(10)
        self.small_icon = QLabel()
        small_text = QLabel("Drop more files anywhere in this window, or")
        small_text.setObjectName("DropHint")
        self.small_files = QPushButton("  Add files")
        self.small_files.setCursor(Qt.PointingHandCursor)
        self.small_files.clicked.connect(self.browse_files)
        self.small_folder = QPushButton("  Add folder")
        self.small_folder.setCursor(Qt.PointingHandCursor)
        self.small_folder.clicked.connect(self.browse_folder)
        small.addStretch(1)
        small.addWidget(self.small_icon)
        small.addWidget(small_text)
        small.addWidget(self.small_files)
        small.addWidget(self.small_folder)
        small.addStretch(1)
        self.small_box.hide()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.big_box)
        outer.addWidget(self.small_box)
        self.compact = False
        self.refresh_icons()

    def refresh_icons(self) -> None:
        c = colors()
        self.icon.setPixmap(glyph_pixmap("upload", c["primary"], 46))
        self.small_icon.setPixmap(glyph_pixmap("upload", c["primary"], 18))
        self.files_btn.setIcon(glyph_icon("add", c["primary_text"], 14))
        self.folder_btn.setIcon(glyph_icon("folder", c["text"], 14))
        self.small_files.setIcon(glyph_icon("add", c["text"], 13))
        self.small_folder.setIcon(glyph_icon("folder", c["text"], 13))

    def set_compact(self, compact: bool) -> None:
        if compact == self.compact:
            return
        self.compact = compact
        self.big_box.setVisible(not compact)
        self.small_box.setVisible(compact)
        if compact:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.setFixedHeight(58)
        else:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)

    def set_dragging(self, value: bool) -> None:
        self.setProperty("dragging", value)
        repolish(self)

    def mouseReleaseEvent(self, event):  # click anywhere = browse
        if event.button() == Qt.LeftButton:
            self.browse_files.emit()
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------------------
# format picker popup
# ---------------------------------------------------------------------------
class FormatPicker(QFrame):
    """Popup with a search box, a category list and a grid of target formats."""

    selected = Signal(str)

    def __init__(self, formats: list[str], current: str | None = None, parent=None, title: str | None = None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setObjectName("FormatPicker")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.formats = formats
        self.current = current

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search formats…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._populate)
        self.search.installEventFilter(self)

        self.categories = QListWidget()
        self.categories.setObjectName("CategoryList")
        self.categories.setFixedWidth(138)
        present = []
        for fmt in formats:
            cat = FORMATS[fmt].category
            if cat not in present:
                present.append(cat)
        order = list(CATEGORIES)
        present.sort(key=order.index)
        self._cats = ["all"] + present
        for key in self._cats:
            label = "All formats" if key == "all" else CATEGORIES[key].label
            count = len(formats) if key == "all" else sum(1 for f in formats if FORMATS[f].category == key)
            item = QListWidgetItem(f"{label}  ({count})")
            item.setData(Qt.UserRole, key)
            self.categories.addItem(item)
        start_cat = FORMATS[current].category if current in FORMATS and current in formats else "all"
        if len(present) == 1:
            start_cat = present[0]
        self.categories.setCurrentRow(self._cats.index(start_cat) if start_cat in self._cats else 0)
        self.categories.currentRowChanged.connect(lambda _r: self._populate())

        self.chip_area = QWidget()
        self.chip_area.setObjectName("ChipArea")
        self.grid = QGridLayout(self.chip_area)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setSpacing(6)
        scroll = QScrollArea()
        scroll.setWidget(self.chip_area)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")

        body = QHBoxLayout()
        body.setSpacing(8)
        if len(present) > 1:
            body.addWidget(self.categories)
        else:
            self.categories.hide()
        body.addWidget(scroll, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        if title:
            t = QLabel(title)
            t.setObjectName("FileMeta")
            layout.addWidget(t)
        layout.addWidget(self.search)
        layout.addLayout(body, 1)
        self.resize(500 if len(present) > 1 else 350, 330)
        self._first_button: QPushButton | None = None
        self._populate()

    def _populate(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        query = self.search.text().strip().lower().lstrip(".")
        row = self.categories.currentRow()
        cat = self._cats[row] if 0 <= row < len(self._cats) else "all"
        if query:
            cat = "all"
        shown = []
        for fmt in self.formats:
            f = FORMATS[fmt]
            if cat != "all" and f.category != cat:
                continue
            if query and query not in f.key and query not in f.label.lower() and not any(query in e for e in f.extensions):
                continue
            shown.append(fmt)
        cols = 4
        self._first_button = None
        for i, fmt in enumerate(shown):
            f = FORMATS[fmt]
            btn = QPushButton(f.display)
            btn.setObjectName("FormatChip")
            btn.setProperty("current", fmt == self.current)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f"{f.label} (.{f.ext})")
            btn.clicked.connect(lambda _=False, k=fmt: self._choose(k))
            self.grid.addWidget(btn, i // cols, i % cols)
            if self._first_button is None:
                self._first_button = btn
        if not shown:
            empty = QLabel("No matching format")
            empty.setObjectName("PickerEmpty")
            empty.setAlignment(Qt.AlignCenter)
            self.grid.addWidget(empty, 0, 0, 1, cols)
        self.grid.setRowStretch(self.grid.rowCount(), 1)

    def _choose(self, fmt: str) -> None:
        self.selected.emit(fmt)
        self.close()

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == QEvent.KeyPress:
            key = event.key()
            if key in (Qt.Key_Return, Qt.Key_Enter) and self._first_button is not None:
                self._first_button.click()
                return True
            if key == Qt.Key_Escape:
                self.close()
                return True
        return super().eventFilter(obj, event)

    def popup_below(self, widget: QWidget) -> None:
        pos = widget.mapToGlobal(QPoint(0, widget.height() + 4))
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        x = min(max(geo.left() + 4, pos.x()), geo.right() - self.width() - 4)
        y = pos.y()
        if y + self.height() > geo.bottom():
            y = widget.mapToGlobal(QPoint(0, 0)).y() - self.height() - 4
        self.move(x, max(geo.top() + 4, y))
        self.show()
        self.search.setFocus()


class FormatButton(QPushButton):
    """Button showing the chosen target format; opens a FormatPicker."""

    format_changed = Signal(str)

    def __init__(self, formats: list[str], current: str | None, parent=None, placeholder: str = "Choose…"):
        super().__init__(parent)
        self.setObjectName("FormatButton")
        self.setCursor(Qt.PointingHandCursor)
        self.formats = formats
        self.placeholder = placeholder
        self.current = current
        self.setLayoutDirection(Qt.RightToLeft)  # chevron icon on the right
        self.clicked.connect(self.open_picker)
        self.refresh()

    def set_formats(self, formats: list[str], current: str | None) -> None:
        self.formats = formats
        self.current = current if current in formats else None
        self.refresh()

    def set_current(self, fmt: str | None) -> None:
        self.current = fmt
        self.refresh()

    def refresh(self) -> None:
        self.setText(FORMATS[self.current].display if self.current else self.placeholder)
        self.setIcon(glyph_icon("chevron_down", colors()["primary"], 10))
        self.setIconSize(QSize(10, 10))
        if self.current:
            self.setToolTip(f"Convert to {FORMATS[self.current].label}")

    def open_picker(self) -> None:
        if not self.formats:
            return
        picker = FormatPicker(self.formats, self.current, self.window())
        picker.selected.connect(self._picked)
        picker.popup_below(self)

    def _picked(self, fmt: str) -> None:
        self.current = fmt
        self.refresh()
        self.format_changed.emit(fmt)


# ---------------------------------------------------------------------------
# file row
# ---------------------------------------------------------------------------
STATUS_TEXT = {
    "ready": "Ready",
    "queued": "Waiting…",
    "running": "Converting",
    "done": "Done",
    "failed": "Failed",
    "cancelled": "Cancelled",
    "unsupported": "Not supported",
}


class FileRow(QFrame):
    remove_requested = Signal(int)
    target_changed = Signal(int, str)
    open_requested = Signal(int)
    show_folder_requested = Signal(int)
    details_requested = Signal(int)
    retry_requested = Signal(int)

    def __init__(self, item_id: int, path: Path, src_fmt: str | None, size: int, outputs: list[str], target: str | None, parent=None):
        super().__init__(parent)
        self.item_id = item_id
        self.path = path
        self.src_fmt = src_fmt
        self.state = "ready"
        self.setObjectName("FileRow")
        self.setProperty("selected", False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.badge = QLabel()
        self.badge.setPixmap(file_badge(src_fmt, 40))
        self.badge.setFixedSize(36, 42)
        self.badge.setAlignment(Qt.AlignCenter)

        self.name = QLabel(path.name)
        self.name.setObjectName("FileName")
        self.name.setTextInteractionFlags(Qt.NoTextInteraction)
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        fmt = FORMATS.get(src_fmt or "")
        self.base_meta = f"{human_size(size)} · {fmt.label if fmt else 'Unknown file type'}"
        self.meta = QLabel(self.base_meta)
        self.meta.setObjectName("FileMeta")
        self.meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.meta.setToolTip(str(path))
        self.name.setToolTip(str(path))

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        text_col.addWidget(self.name)
        text_col.addWidget(self.meta)

        self.arrow = QLabel()
        self.arrow.setObjectName("Arrow")
        self.arrow.setPixmap(glyph_pixmap("arrow", colors()["muted"], 13))
        self.format_btn = FormatButton(outputs, target)
        self.format_btn.format_changed.connect(lambda f: self.target_changed.emit(self.item_id, f))

        self.status = QLabel()
        self.status.setObjectName("Status")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setMinimumWidth(96)

        self.open_btn = self._action("folder_open", "Open the converted file")
        self.open_btn.clicked.connect(lambda: self.open_requested.emit(self.item_id))
        self.info_btn = self._action("info", "Show error details")
        self.info_btn.clicked.connect(lambda: self.details_requested.emit(self.item_id))
        self.retry_btn = self._action("refresh", "Try again")
        self.retry_btn.clicked.connect(lambda: self.retry_requested.emit(self.item_id))
        self.remove_btn = self._action("close", "Remove from list")
        self.remove_btn.clicked.connect(lambda: self.remove_requested.emit(self.item_id))

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        top.addWidget(self.badge)
        top.addLayout(text_col, 1)
        top.addWidget(self.arrow)
        top.addWidget(self.format_btn, 0, Qt.AlignVCenter)
        top.addSpacing(4)
        top.addWidget(self.status, 0, Qt.AlignVCenter)
        top.addWidget(self.open_btn)
        top.addWidget(self.info_btn)
        top.addWidget(self.retry_btn)
        top.addWidget(self.remove_btn)

        self.progress = QProgressBar()
        self.progress.setObjectName("RowProgress")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        self.progress.hide()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 10, 8)
        outer.setSpacing(6)
        outer.addLayout(top)
        outer.addWidget(self.progress)

        if not outputs:
            self.set_state("unsupported")
            self.format_btn.setEnabled(False)
            self.format_btn.setText("—")
            self.meta.setText(self.base_meta + " · no conversions available")
        else:
            self.set_state("ready")

    def _action(self, glyph: str, tip: str) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("RowAction")
        btn.setIcon(glyph_icon(glyph, colors()["muted"], 15))
        btn.setIconSize(QSize(15, 15))
        btn.setToolTip(tip)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setAutoRaise(True)
        return btn

    @property
    def target(self) -> str | None:
        return self.format_btn.current

    def set_target(self, fmt: str) -> None:
        if fmt in self.format_btn.formats:
            self.format_btn.set_current(fmt)

    def set_state(self, state: str, text: str | None = None, meta: str | None = None, meta_state: str = "") -> None:
        self.state = state
        self.status.setProperty("state", state)
        self.status.setText(text or STATUS_TEXT.get(state, state))
        repolish(self.status)
        busy = state in ("queued", "running")
        self.format_btn.setEnabled(not busy and state != "unsupported")
        self.remove_btn.setEnabled(not busy)
        self.open_btn.setVisible(state == "done")
        self.info_btn.setVisible(state in ("failed",))
        self.retry_btn.setVisible(state in ("failed", "cancelled"))
        self.progress.setVisible(state == "running")
        if state == "running":
            self.progress.setRange(0, 0)  # indeterminate until the first update
        self.meta.setText(meta if meta is not None else self.base_meta)
        self.meta.setProperty("state", meta_state)
        repolish(self.meta)

    def set_progress(self, fraction: float | None, message: str | None) -> None:
        if self.state != "running":
            return
        if fraction is None or fraction < 0:
            self.progress.setRange(0, 0)
            pct = None
        else:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(fraction * 1000))
            pct = int(fraction * 100)
        self.status.setText(f"{pct}%" if pct is not None else "Working…")
        if message:
            self.meta.setText(f"{self.base_meta} · {message}")

    def refresh_icons(self) -> None:
        c = colors()
        self.arrow.setPixmap(glyph_pixmap("arrow", c["muted"], 13))
        for btn, glyph in ((self.open_btn, "folder_open"), (self.info_btn, "info"), (self.retry_btn, "refresh"), (self.remove_btn, "close")):
            btn.setIcon(glyph_icon(glyph, c["muted"], 15))
        self.format_btn.refresh()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        if self.state == "done":
            menu.addAction("Open converted file", lambda: self.open_requested.emit(self.item_id))
            menu.addAction("Show in folder", lambda: self.show_folder_requested.emit(self.item_id))
            menu.addSeparator()
        if self.state == "failed":
            menu.addAction("Show error details", lambda: self.details_requested.emit(self.item_id))
        if self.state in ("failed", "cancelled", "done"):
            menu.addAction("Convert again", lambda: self.retry_requested.emit(self.item_id))
        if self.state not in ("queued", "running"):
            menu.addAction("Remove from list", lambda: self.remove_requested.emit(self.item_id))
        if not menu.isEmpty():
            menu.exec(QCursor.pos())

    def mouseDoubleClickEvent(self, event):
        if self.state == "done":
            self.open_requested.emit(self.item_id)
        super().mouseDoubleClickEvent(event)
