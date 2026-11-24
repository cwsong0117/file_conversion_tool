"""Searchable overview of every supported conversion."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..core import engine
from ..core.formats import CATEGORIES, FORMATS
from ..core.options import Options
from ..core.registry import REGISTRY
from .icons import file_badge


class FormatsDialog(QDialog):
    def __init__(self, options: Options, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Supported formats")
        self.resize(860, 600)
        engine._ensure_converters_loaded()
        rows = []
        for fmt in REGISTRY.all_input_formats():
            outs = engine.outputs_for(fmt, options)
            if outs:
                rows.append((fmt, outs))
        total = sum(len(o) for _f, o in rows)

        intro = QLabel(f"{len(rows)} input formats · {total} conversion types. Type to filter (for example “pdf” or “video”).")
        intro.setObjectName("FileMeta")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter formats…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)

        self.table = QTableWidget(len(rows), 3)
        self.table.setHorizontalHeaderLabels(["From", "Type", "Can be converted to"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setWordWrap(True)
        self.table.setIconSize(QSize(20, 24))
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        for r, (fmt, outs) in enumerate(rows):
            f = FORMATS[fmt]
            first = QTableWidgetItem(f"  {f.display}   {f.label}")
            first.setIcon(file_badge(fmt, 24))
            first.setData(Qt.UserRole, " ".join([fmt, f.label, CATEGORIES[f.category].label, *f.extensions]).lower())
            self.table.setItem(r, 0, first)
            self.table.setItem(r, 1, QTableWidgetItem(CATEGORIES[f.category].label))
            targets = ", ".join(FORMATS[o].display for o in outs)
            item = QTableWidgetItem(targets)
            item.setData(Qt.UserRole, " ".join(outs))
            self.table.setItem(r, 2, item)
        self.table.resizeRowsToContents()

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.addWidget(intro)
        layout.addWidget(self.search)
        layout.addWidget(self.table, 1)
        layout.addWidget(buttons)

    def _filter(self, text: str) -> None:
        q = text.strip().lower().lstrip(".")
        for r in range(self.table.rowCount()):
            hay = self.table.item(r, 0).data(Qt.UserRole) + " " + self.table.item(r, 2).data(Qt.UserRole)
            self.table.setRowHidden(r, bool(q) and q not in hay)
