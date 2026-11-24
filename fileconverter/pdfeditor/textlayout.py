"""Rich text <-> Qt documents, and Qt layout -> positioned PDF text runs.

Text objects are edited with Qt (QTextDocument). When saving, the *same* Qt layout is used
to place every word in the PDF, so the saved page matches what was shown on screen.
Qt is configured to measure like PDF: 72 DPI layout device (1 pt = 1 unit), design
metrics, no hinting and no kerning (PyMuPDF does not kern either).
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF
from PySide6.QtGui import (QColor, QFont, QImage, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
                           QTextFormat, QTextOption)

from .fonts import covering_face, font_index
from .model import EditObject, make_run
from .pdfdoc import TextLine, TextRun, hex_color

# Qt only allows enum members like this on the class (never on a format instance such as ``fmt.ForegroundBrush``).
FOREGROUND_BRUSH = QTextFormat.Property.ForegroundBrush

ALIGN = {"left": 0x0001, "right": 0x0002, "center": 0x0004, "justify": 0x0008}  # Qt.AlignmentFlag values
_device: list[QImage] = []


def layout_device() -> QImage:
    if not _device:
        img = QImage(1, 1, QImage.Format_ARGB32)
        dpm = round(72 / 0.0254)
        img.setDotsPerMeterX(dpm)
        img.setDotsPerMeterY(dpm)
        _device.append(img)
    return _device[0]


def char_format(run: dict) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setFontFamilies([run.get("f") or font_index().default_family()])
    fmt.setFontPointSize(max(1.0, float(run.get("s", 11.0))))
    fmt.setFontWeight(QFont.Bold if run.get("b") else QFont.Normal)
    fmt.setFontItalic(bool(run.get("i")))
    fmt.setFontUnderline(bool(run.get("u")))
    fmt.setFontStrikeOut(bool(run.get("k")))
    fmt.setForeground(QColor(run.get("c") or "#000000"))
    fmt.setFontKerning(False)
    fmt.setFontHintingPreference(QFont.PreferNoHinting)
    return fmt


def block_format(obj: EditObject) -> QTextBlockFormat:
    fmt = QTextBlockFormat()
    from PySide6.QtCore import Qt

    fmt.setAlignment(Qt.AlignmentFlag(ALIGN.get(obj.align, 1)))
    if obj.line_height > 0:
        fmt.setLineHeight(obj.line_height, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
    return fmt


def configure_document(doc: QTextDocument, default_run: dict | None = None) -> QTextDocument:
    doc.documentLayout().setPaintDevice(layout_device())
    doc.setDocumentMargin(0)
    doc.setUseDesignMetrics(True)
    opt = doc.defaultTextOption()
    opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    doc.setDefaultTextOption(opt)
    if default_run:
        font = QFont(default_run.get("f") or font_index().default_family())
        font.setPointSizeF(max(1.0, float(default_run.get("s", 11.0))))
        font.setHintingPreference(QFont.PreferNoHinting)
        font.setKerning(False)
        doc.setDefaultFont(font)
    return doc


def new_document(obj: EditObject) -> QTextDocument:
    """Build a QTextDocument from a text object's runs."""
    paragraphs = obj.runs or [[make_run("", font_index().default_family(), 12)]]
    first = next((r for p in paragraphs for r in p), make_run("", font_index().default_family(), 12))
    doc = configure_document(QTextDocument(), first)
    cursor = QTextCursor(doc)
    bfmt = block_format(obj)
    for pi, para in enumerate(paragraphs):
        if pi == 0:
            cursor.setBlockFormat(bfmt)
        else:
            cursor.insertBlock(bfmt)
        fmt0 = char_format(para[0] if para else first)
        cursor.setBlockCharFormat(fmt0)
        cursor.setCharFormat(fmt0)
        for run in para:
            if run.get("t"):
                cursor.insertText(run["t"], char_format(run))
    apply_width(doc, obj)
    return doc


def apply_width(doc: QTextDocument, obj: EditObject) -> None:
    if obj.wrap and obj.w > 1:
        doc.setTextWidth(obj.w)
    elif obj.align in ("center", "right", "justify") and obj.w > 1:
        doc.setTextWidth(obj.w)
    else:
        doc.setTextWidth(-1)


def _family(fmt: QTextCharFormat, doc: QTextDocument) -> str:
    fams = fmt.fontFamilies()
    if fams:
        fam = fams[0] if isinstance(fams, (list, tuple)) else str(fams)
        if fam:
            return fam
    return doc.defaultFont().family()


def _size(fmt: QTextCharFormat, doc: QTextDocument) -> float:
    s = fmt.fontPointSize()
    return s if s and s > 0 else doc.defaultFont().pointSizeF()


def _run_from_format(text: str, fmt: QTextCharFormat, doc: QTextDocument) -> dict:
    color = fmt.foreground().color() if fmt.hasProperty(FOREGROUND_BRUSH) else QColor("#000000")
    return make_run(text, _family(fmt, doc), round(_size(fmt, doc), 2), fmt.fontWeight() >= 600, fmt.fontItalic(),
                    color.name().upper(), fmt.fontUnderline(), fmt.fontStrikeOut())


def document_runs(doc: QTextDocument) -> list[list[dict]]:
    """Read the rich text back from a QTextDocument."""
    paragraphs: list[list[dict]] = []
    block = doc.begin()
    while block.isValid():
        text = block.text()
        para = []
        for fr in block.textFormats():
            seg = text[fr.start: fr.start + fr.length]
            if seg:
                run = _run_from_format(seg, fr.format, doc)
                if para and {k: v for k, v in para[-1].items() if k != "t"} == {k: v for k, v in run.items() if k != "t"}:
                    para[-1]["t"] += seg
                else:
                    para.append(run)
        if not para:
            para.append(_run_from_format("", block.charFormat(), doc))
        paragraphs.append(para)
        block = block.next()
    return paragraphs


def _x(line, pos: int) -> float:
    v = line.cursorToX(pos)
    return v[0] if isinstance(v, tuple) else v


def pdf_runs(obj: EditObject, doc: QTextDocument | None = None) -> list[TextRun]:
    """Positioned runs (text-frame coordinates) matching Qt's layout of the object."""
    doc = doc or new_document(obj)
    idx = font_index()
    default_family = idx.default_family()
    runs: list[TextRun] = []
    layout = doc.documentLayout()
    block = doc.begin()
    while block.isValid():
        bl = block.layout()
        origin = layout.blockBoundingRect(block).topLeft()
        text = block.text()
        formats = list(block.textFormats())
        for li in range(bl.lineCount()):
            line = bl.lineAt(li)
            base_y = origin.y() + line.y() + line.ascent()
            ls, le = line.textStart(), line.textStart() + line.textLength()
            for fr in formats:
                s, e = max(ls, fr.start), min(le, fr.start + fr.length)
                if s >= e:
                    continue
                fmt = fr.format
                family = _family(fmt, doc)
                bold, italic = fmt.fontWeight() >= 600, fmt.fontItalic()
                size = _size(fmt, doc)
                color = (fmt.foreground().color() if fmt.hasProperty(FOREGROUND_BRUSH) else QColor("#000000")).name().upper()
                face = idx.face(family, bold, italic) or idx.face(default_family, bold, italic)
                if face is None:
                    continue
                fallbacks = idx.fallback_faces(bold, italic)
                # decorations span the whole range (minus trailing spaces)
                if fmt.fontUnderline() or fmt.fontStrikeOut():
                    e2 = e
                    while e2 > s and text[e2 - 1].isspace():
                        e2 -= 1
                    if e2 > s:
                        x0, x1 = _x(line, s), _x(line, e2)
                        runs.append(TextRun(origin.x() + min(x0, x1), base_y, "", face.path, size, color, abs(x1 - x0),
                                            fmt.fontUnderline(), fmt.fontStrikeOut()))
                # words, split further where another font is needed for some characters
                pos = s
                while pos < e:
                    if text[pos].isspace() or text[pos] in "  ￼":
                        pos += 1
                        continue
                    cur_face = covering_face(text[pos], face, fallbacks)
                    end = pos + 1
                    while end < e and not text[end].isspace() and covering_face(text[end], face, fallbacks) == cur_face:
                        end += 1
                    x0 = _x(line, pos)
                    x1 = _x(line, end)
                    runs.append(TextRun(origin.x() + x0, base_y, text[pos:end], cur_face.path, size, color, x1 - x0))
                    pos = end
        block = block.next()
    return runs


def frame_size(obj: EditObject, doc: QTextDocument | None = None) -> tuple[float, float]:
    doc = doc or new_document(obj)
    w = doc.textWidth() if doc.textWidth() > 0 else doc.idealWidth()
    return max(1.0, w), max(1.0, doc.size().height())


def first_ascent(doc: QTextDocument) -> float:
    block = doc.firstBlock()
    if block.isValid() and block.layout().lineCount():
        return block.layout().lineAt(0).ascent()
    return doc.defaultFont().pointSizeF() * 0.8


def rotate_vec(x: float, y: float, rotation: float) -> tuple[float, float]:
    """Frame vector -> page vector for a frame rotated ``rotation`` degrees counter-clockwise (as seen)."""
    a = math.radians(-rotation)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def object_from_line(line: TextLine) -> EditObject:
    """An editable text object that reproduces an existing line of the page."""
    idx = font_index()
    runs = []
    for s in line.spans:
        family, bold, italic = idx.resolve_pdf_font(s["font"], int(s["flags"]), s["text"])
        run = make_run(s["text"], family, round(float(s["size"]), 2), bold, italic, hex_color(s["color"]))
        if runs and {k: v for k, v in runs[-1].items() if k != "t"} == {k: v for k, v in run.items() if k != "t"}:
            runs[-1]["t"] += s["text"]
        else:
            runs.append(run)
    obj = EditObject(kind="text", runs=[runs], rotation=round(line.rotation, 2) % 360, edited=True)
    doc = new_document(obj)
    ascent = first_ascent(doc)
    dx, dy = rotate_vec(0.0, -ascent, obj.rotation)
    ax, ay = line.origin[0] + dx, line.origin[1] + dy
    w, h = frame_size(obj, doc)
    obj.rect = (ax, ay, ax + w, ay + h)
    return obj


def new_text_object(x: float, y: float, family: str, size: float, color: str, bold=False, italic=False,
                    underline=False, rotation: float = 0.0, text: str = "", align: str = "left") -> EditObject:
    obj = EditObject(kind="text", runs=[[make_run(text, family, size, bold, italic, color, underline)]],
                     rotation=rotation, align=align)
    obj.rect = (x, y, x + 1, y + 1)
    refresh_rect(obj)
    return obj


def refresh_rect(obj: EditObject, doc: QTextDocument | None = None) -> None:
    """Recompute the frame size after the text changed (anchor stays)."""
    w, h = frame_size(obj, doc)
    if obj.wrap or obj.align in ("center", "right", "justify"):
        w = max(w, obj.w)
    x0, y0 = obj.rect[0], obj.rect[1]
    obj.rect = (x0, y0, x0 + w, y0 + h)


__all__ = ["new_document", "document_runs", "pdf_runs", "object_from_line", "new_text_object", "refresh_rect",
           "configure_document", "char_format", "layout_device", "apply_width", "rotate_vec", "first_ascent", "QPointF"]
