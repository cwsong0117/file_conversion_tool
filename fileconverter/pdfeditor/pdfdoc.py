"""The editable document: PDF sources + page models, page analysis, rendering and saving."""

from __future__ import annotations

import hashlib
import io
import logging
import math
import os
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pymupdf

from .model import ANNOT_KINDS, CONTENT_KINDS, EditObject, PageModel, Removal

log = logging.getLogger("fileconverter")
pymupdf._layout_enabled = False  # classic, faster text/table analysis (see converters.configure_pymupdf)

MARKUP_TYPES = {8: "highlight", 9: "underline", 10: "underline", 11: "strikeout"}  # 10 = squiggly


class PasswordRequired(Exception):
    pass


def hex_color(value) -> str:
    """PyMuPDF colour (int sRGB or float tuple) -> '#RRGGBB'."""
    if value is None:
        return "#000000"
    if isinstance(value, int):
        return f"#{(value >> 16) & 255:02X}{(value >> 8) & 255:02X}{value & 255:02X}"
    vals = list(value)
    if len(vals) == 1:
        vals = vals * 3
    if len(vals) == 4:  # CMYK
        c, m, y, k = vals
        vals = [(1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)]
    return "#" + "".join(f"{max(0, min(255, round(v * 255))):02X}" for v in vals[:3])


def rgb(color: str | None):
    if not color:
        return None
    c = color.lstrip("#")
    try:
        return (int(c[0:2], 16) / 255, int(c[2:4], 16) / 255, int(c[4:6], 16) / 255)
    except (ValueError, IndexError):
        return (0, 0, 0)


@dataclass
class TextLine:
    bbox: tuple
    origin: tuple
    rotation: float
    text: str
    spans: list


@dataclass
class PageImage:
    xref: int
    bbox: tuple
    axis_aligned: bool


@dataclass
class PageWidget:
    index: int
    type: int
    type_name: str
    name: str
    rect: tuple
    value: object
    choices: list
    on_state: str | None
    read_only: bool
    multiline: bool
    max_len: int


@dataclass
class PageInfo:
    lines: list = field(default_factory=list)
    words: list = field(default_factory=list)
    images: list = field(default_factory=list)
    widgets: list = field(default_factory=list)
    annots: list = field(default_factory=list)


@dataclass
class TextRun:
    """One positioned piece of text, in text-frame coordinates (relative to the anchor)."""

    x: float
    y: float          # baseline
    text: str
    path: str         # font file
    size: float
    color: str
    width: float = 0.0
    underline: bool = False
    strike: bool = False


class SourceDoc:
    def __init__(self, name: str, data: bytes, password: str = ""):
        self.name = name
        self.data = data
        self.password = password
        self.doc = self.open_copy()
        self.image_uses: Counter | None = None

    def open_copy(self) -> pymupdf.Document:
        doc = pymupdf.open(stream=self.data, filetype="pdf")
        if doc.needs_pass and not doc.authenticate(self.password):
            raise PasswordRequired(self.name)
        return doc

    def count_image_uses(self) -> Counter:
        if self.image_uses is None:
            uses: Counter = Counter()
            for page in self.doc:
                for img in page.get_images(full=True):
                    uses[img[0]] += 1
            self.image_uses = uses
        return self.image_uses


def to_pdf_bytes(path: Path) -> bytes:
    """Read a PDF, or turn anything PyMuPDF can open (images, XPS, EPUB, SVG...) into PDF bytes."""
    data = path.read_bytes()
    if data[:5] == b"%PDF-" or path.suffix.lower() == ".pdf":
        return data
    doc = pymupdf.open(str(path))
    try:
        if doc.is_pdf:
            return doc.tobytes()
        if doc.is_reflowable:
            doc.layout(width=595.276, height=841.89, fontsize=11)
        return doc.convert_to_pdf()
    finally:
        doc.close()


class EditorDocument:
    def __init__(self) -> None:
        self.path: Path | None = None
        self.display_name = "Untitled"
        self.sources: list[SourceDoc] = []
        self.pages: list[PageModel] = []
        self.images: dict[str, bytes] = {}
        self.encryption: tuple[str, str] | None = None  # (user password, owner password) for saving
        self.meta_override: dict | None = None            # title/author/subject/keywords set by the user
        self._info: dict[tuple[int, int], PageInfo] = {}

    def metadata(self) -> dict:
        meta = dict(self.sources[0].doc.metadata or {}) if self.sources else {}
        if self.meta_override:
            meta.update(self.meta_override)
        return meta

    # ------------------------------------------------------------------ loading
    @classmethod
    def from_bytes(cls, data: bytes, name: str, path: Path | None, password_cb: Callable[[str, bool], str | None] | None = None) -> "EditorDocument":
        doc = cls()
        doc.path = path
        doc.display_name = name
        src = doc.add_source(data, name, password_cb)
        if src.password:
            doc.encryption = (src.password, src.password)
        for i, page in enumerate(src.doc):
            w, h = _unrotated_size(page)
            doc.pages.append(PageModel(0, i, w, h, page.rotation))
        if not doc.pages:
            raise ValueError("The document has no pages.")
        return doc

    @classmethod
    def open(cls, path: str | Path, password_cb=None) -> "EditorDocument":
        path = Path(path)
        data = to_pdf_bytes(path)
        is_pdf = data[:5] == b"%PDF-" and path.suffix.lower() == ".pdf"
        return cls.from_bytes(data, path.name, path if is_pdf else None, password_cb)

    def add_source(self, data: bytes, name: str, password_cb=None) -> SourceDoc:
        password = ""
        while True:
            try:
                src = SourceDoc(name, data, password)
                break
            except PasswordRequired:
                if password_cb is None:
                    raise
                password = password_cb(name, bool(password))
                if password is None:
                    raise
        self.sources.append(src)
        return src

    def insert_pdf_pages(self, data: bytes, name: str, at: int, password_cb=None) -> list[PageModel]:
        src = self.add_source(data, name, password_cb)
        src_index = len(self.sources) - 1
        models = []
        for i, page in enumerate(src.doc):
            w, h = _unrotated_size(page)
            models.append(PageModel(src_index, i, w, h, page.rotation))
        return models

    def add_image(self, data: bytes) -> str:
        key = hashlib.sha1(data).hexdigest()[:16]
        self.images.setdefault(key, data)
        return key

    def page_by_id(self, page_id: str) -> PageModel | None:
        for p in self.pages:
            if p.id == page_id:
                return p
        return None

    # ------------------------------------------------------------------ analysis
    def page_info(self, pm: PageModel) -> PageInfo:
        if pm.src < 0:
            return PageInfo()
        key = (pm.src, pm.index)
        info = self._info.get(key)
        if info is None:
            info = _analyse(self.sources[pm.src].doc[pm.index])
            self._info[key] = info
        return info

    def import_annotations(self, pm: PageModel) -> list[EditObject]:
        """Turn supported annotations (highlights, notes...) into editable objects, once per page."""
        if pm.annots_loaded:
            return []
        pm.annots_loaded = True
        objs = []
        for a in self.page_info(pm).annots:
            obj = EditObject(kind=a["kind"], rect=a["rect"], color=a["color"], opacity=a["opacity"], text=a.get("text", ""))
            if a["kind"] in ("highlight", "underline", "strikeout"):
                obj.points = a["quads"]
            pm.imported_annots.append(a["index"])
            pm.objects.append(obj)
            objs.append(obj)
        return objs

    # ------------------------------------------------------------------ rendering
    def render(self, pm: PageModel, scale: float) -> pymupdf.Pixmap:
        """Render the *unrotated* page with pending removals applied (edited text, moved images...)."""
        if pm.src < 0:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, max(1, int(pm.width * scale)), max(1, int(pm.height * scale))), False)
            pix.set_rect(pix.irect, (255, 255, 255))
            return pix
        src = self.sources[pm.src]
        modified = bool(pm.removals or pm.imported_annots or pm.form_values)
        doc = src.open_copy() if modified else src.doc
        page = doc[pm.index]
        if modified:
            self._apply_base_changes(doc, page, pm, src.count_image_uses())
        rot = page.rotation
        if rot:
            page.set_rotation(0)
        try:
            return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=True)
        finally:
            if rot and not modified:
                page.set_rotation(rot)

    def _apply_base_changes(self, doc, page, pm: PageModel, image_uses: Counter) -> None:
        """Changes to the original page content: removed annotations/text/images and form values."""
        if pm.imported_annots:
            annots = list(page.annots())
            for a in [annots[i] for i in pm.imported_annots if i < len(annots)]:
                try:
                    page.delete_annot(a)
                except Exception:
                    log.debug("could not delete annotation", exc_info=True)
        text_rects = [r.rect for r in pm.removals if r.kind == "text"]
        if text_rects:
            for r in text_rects:
                page.add_redact_annot(pymupdf.Rect(r), fill=False, cross_out=False)
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                  text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        for r in pm.removals:
            if r.kind == "image":
                _remove_image(page, r.xref, r.rect, image_uses.get(r.xref, 0))
        if pm.form_values:
            widgets = list(page.widgets())
            for idx, value in pm.form_values.items():
                idx = int(idx)
                if 0 <= idx < len(widgets):
                    _set_widget_value(widgets[idx], value)

    # ------------------------------------------------------------------ saving
    def build_output(self, text_runs: Callable[[EditObject], list[TextRun]], progress: Callable[[int, int], None] | None = None) -> pymupdf.Document:
        primary = self.sources[0]
        out = primary.open_copy()
        base_count = out.page_count
        order: list[int] = []
        used: set[int] = set()
        for pm in self.pages:
            if pm.src == 0 and pm.index not in used:
                used.add(pm.index)
                order.append(pm.index)
            elif pm.src == 0:
                out.fullcopy_page(pm.index)
                order.append(out.page_count - 1)
            elif pm.src < 0:
                out.new_page(-1, width=pm.width, height=pm.height)
                order.append(out.page_count - 1)
            else:
                out.insert_pdf(self.sources[pm.src].doc, from_page=pm.index, to_page=pm.index)
                order.append(out.page_count - 1)
        if order != list(range(base_count)):
            out.select(order)
        image_uses: Counter = Counter()
        for page in out:
            for img in page.get_images(full=True):
                image_uses[img[0]] += 1
        total = len(self.pages)
        for i, pm in enumerate(self.pages):
            if progress:
                progress(i, total)
            page = out[i]
            page.set_rotation(0)  # draw in unrotated coordinates, rotate at the end
            self._apply_base_changes(out, page, pm, image_uses)
            redactions = []
            for obj in pm.objects:
                if obj.kind in CONTENT_KINDS:
                    _draw_content(page, obj, self.images, text_runs)
                elif obj.kind == "redact":
                    redactions.append(obj)
            if redactions:
                for obj in redactions:
                    page.add_redact_annot(pymupdf.Rect(obj.rect), fill=rgb(obj.fill or "#000000"), cross_out=False)
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                                      graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                                      text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            for obj in pm.objects:
                if obj.kind in ANNOT_KINDS:
                    _add_annotation(page, obj, self.page_count_hint(i))
            page.set_rotation(pm.rotation)
        if any(o.kind == "text" for pm in self.pages for o in pm.objects):
            try:
                out.subset_fonts()
            except Exception:
                log.warning("font subsetting failed", exc_info=True)
        if self.meta_override:
            meta = dict(out.metadata or {})
            meta.update({k: v for k, v in self.meta_override.items() if k in ("title", "author", "subject", "keywords")})
            meta["producer"] = "File Conversion Tool - PDF Editor"
            try:
                out.set_metadata({k: v for k, v in meta.items() if isinstance(v, str)})
            except Exception:
                log.warning("could not set metadata", exc_info=True)
        return out

    def page_count_hint(self, _i: int) -> int:
        return len(self.pages)

    def save(self, path: str | Path, text_runs, progress=None) -> Path:
        path = Path(path)
        out = self.build_output(text_runs, progress)
        kwargs = {"garbage": 4, "deflate": True, "deflate_images": True, "deflate_fonts": True}
        if self.encryption and self.encryption[0]:
            user_pw, owner_pw = self.encryption
            kwargs.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=user_pw, owner_pw=owner_pw or user_pw,
                          permissions=int(pymupdf.PDF_PERM_ACCESSIBILITY | pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_ANNOTATE))
        else:
            kwargs["encryption"] = pymupdf.PDF_ENCRYPT_NONE
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".pdfedit_", suffix=".pdf", dir=str(path.parent))
        os.close(fd)
        try:
            out.save(tmp, **kwargs)
            out.close()
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return path

    def to_bytes(self, text_runs) -> bytes:
        out = self.build_output(text_runs)
        try:
            return out.tobytes(garbage=3, deflate=True)
        finally:
            out.close()


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _unrotated_size(page) -> tuple[float, float]:
    r = page.rect
    if page.rotation in (90, 270):
        return r.height, r.width
    return r.width, r.height


def _analyse(page) -> PageInfo:
    info = PageInfo()
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    try:
        d = page.get_text("dict", flags=flags)
    except Exception:
        d = {"blocks": []}
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        for line in b.get("lines", []):
            spans = [s for s in line.get("spans", []) if s.get("text")]
            text = "".join(s["text"] for s in spans)
            if not text.strip():
                continue
            dx, dy = line.get("dir", (1.0, 0.0))
            rotation = round(math.degrees(math.atan2(-dy, dx)), 2) % 360
            info.lines.append(TextLine(
                bbox=tuple(line["bbox"]), origin=tuple(spans[0]["origin"]), rotation=rotation, text=text,
                spans=[{"text": s["text"], "font": s.get("font", ""), "size": s.get("size", 11.0), "flags": s.get("flags", 0),
                        "color": s.get("color", 0), "origin": tuple(s.get("origin", (0, 0))), "bbox": tuple(s.get("bbox", (0, 0, 0, 0))),
                        "ascender": s.get("ascender", 0.9), "descender": s.get("descender", -0.2)} for s in spans],
            ))
    try:
        info.words = [tuple(w) for w in page.get_text("words", flags=pymupdf.TEXTFLAGS_WORDS)]
    except Exception:
        info.words = []
    try:
        for im in page.get_image_info(xrefs=True):
            if im.get("xref", 0) > 0:
                t = im.get("transform", (1, 0, 0, 1, 0, 0))
                aligned = abs(t[1]) < 1e-3 and abs(t[2]) < 1e-3 and t[0] > 0 and t[3] > 0
                info.images.append(PageImage(im["xref"], tuple(im["bbox"]), aligned))
    except Exception:
        log.debug("image analysis failed", exc_info=True)
    try:
        for i, w in enumerate(page.widgets()):
            on = None
            if w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
                try:
                    on = w.on_state()
                except Exception:
                    on = "Yes"
            info.widgets.append(PageWidget(
                index=i, type=w.field_type, type_name=w.field_type_string, name=w.field_name or "", rect=tuple(w.rect),
                value=w.field_value, choices=list(w.choice_values or []), on_state=on,
                read_only=bool((w.field_flags or 0) & 1), multiline=bool((w.field_flags or 0) & 4096),
                max_len=int(w.text_maxlen or 0),
            ))
    except Exception:
        log.debug("form analysis failed", exc_info=True)
    try:
        for i, a in enumerate(page.annots()):
            t = a.type[0]
            colors = a.colors or {}
            stroke = colors.get("stroke") or (1, 0.9, 0)
            if t in MARKUP_TYPES:
                verts = a.vertices or []
                quads = []
                for q in range(0, len(verts) - 3, 4):
                    xs = [p[0] for p in verts[q:q + 4]]
                    ys = [p[1] for p in verts[q:q + 4]]
                    quads.append([min(xs), min(ys), max(xs), max(ys)])
                if not quads:
                    r = a.rect
                    quads = [[r.x0, r.y0, r.x1, r.y1]]
                info.annots.append({"index": i, "kind": MARKUP_TYPES[t], "rect": tuple(a.rect), "quads": quads,
                                    "color": hex_color(stroke), "opacity": a.opacity if a.opacity >= 0 else 1.0})
            elif t == 0:  # sticky note
                info.annots.append({"index": i, "kind": "note", "rect": tuple(a.rect), "color": hex_color(stroke),
                                    "opacity": a.opacity if a.opacity >= 0 else 1.0, "text": a.info.get("content", "")})
    except Exception:
        log.debug("annotation analysis failed", exc_info=True)
    return info


def _remove_image(page, xref: int, rect, uses: int) -> None:
    """Remove one image placement from a page."""
    try:
        if uses <= 1 and len(page.get_image_rects(xref)) <= 1:
            page.delete_image(xref)
            return
    except Exception:
        log.debug("delete_image failed, using pixel redaction", exc_info=True)
    r = pymupdf.Rect(rect)
    inner = pymupdf.Rect(r.x0 + 0.5, r.y0 + 0.5, r.x1 - 0.5, r.y1 - 0.5)
    page.add_redact_annot(inner if not inner.is_empty else r, fill=False, cross_out=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_NONE)


def _set_widget_value(widget, value) -> None:
    try:
        if widget.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
            widget.field_value = widget.on_state() if value else "Off"
        else:
            widget.field_value = "" if value is None else str(value)
        widget.update()
    except Exception:
        log.warning("could not set form field %s", getattr(widget, "field_name", "?"), exc_info=True)


def image_with_opacity(data: bytes, opacity: float) -> bytes:
    if opacity >= 0.999:
        return data
    from PIL import Image

    im = Image.open(io.BytesIO(data)).convert("RGBA")
    alpha = im.getchannel("A").point(lambda a: int(a * max(0.0, opacity)))
    im.putalpha(alpha)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _draw_content(page, obj: EditObject, images: dict, text_runs) -> None:
    r = pymupdf.Rect(obj.rect)
    if obj.kind == "text":
        _draw_text(page, obj, text_runs(obj))
    elif obj.kind == "image":
        data = images.get(obj.image_key)
        if data and not r.is_empty:
            page.insert_image(r, stream=image_with_opacity(data, obj.opacity), keep_proportion=False,
                              rotate=int(obj.rotation) % 360, overlay=True)
    elif obj.kind in ("rect", "ellipse", "whiteout"):
        if r.is_empty:
            return
        shape = page.new_shape()
        if obj.kind == "ellipse":
            shape.draw_oval(r)
        else:
            shape.draw_rect(r)
        if obj.kind == "whiteout":
            fill = rgb(obj.fill or "#FFFFFF")
            shape.finish(color=None, fill=fill, width=0, fill_opacity=obj.opacity)
        else:
            stroke = rgb(obj.color) if obj.width > 0 else None
            shape.finish(color=stroke, fill=rgb(obj.fill), width=obj.width, stroke_opacity=obj.opacity,
                         fill_opacity=obj.opacity, lineJoin=1)
        shape.commit(overlay=True)
    elif obj.kind in ("line", "arrow") and len(obj.points) == 2:
        p1, p2 = pymupdf.Point(obj.points[0]), pymupdf.Point(obj.points[1])
        shape = page.new_shape()
        shape.draw_line(p1, p2)
        shape.finish(color=rgb(obj.color), width=obj.width, stroke_opacity=obj.opacity, lineCap=1)
        if obj.kind == "arrow":
            head = arrow_head(obj.points[0], obj.points[1], obj.width)
            shape.draw_polyline([pymupdf.Point(p) for p in head])
            shape.finish(color=rgb(obj.color), fill=rgb(obj.color), width=obj.width, closePath=True,
                         stroke_opacity=obj.opacity, fill_opacity=obj.opacity, lineJoin=1)
        shape.commit(overlay=True)
    elif obj.kind == "ink":
        shape = page.new_shape()
        for stroke in obj.points:
            pts = [pymupdf.Point(p) for p in stroke]
            if len(pts) == 1:
                shape.draw_circle(pts[0], max(0.5, obj.width / 2))
                shape.finish(color=rgb(obj.color), fill=rgb(obj.color), width=0, fill_opacity=obj.opacity)
            elif len(pts) > 1:
                shape.draw_polyline(pts)
                shape.finish(color=rgb(obj.color), width=obj.width, stroke_opacity=obj.opacity, lineCap=1, lineJoin=1, closePath=False)
        shape.commit(overlay=True)


def arrow_head(p1, p2, width: float) -> list[tuple[float, float]]:
    """Triangle points for an arrow head at p2."""
    x1, y1 = p1
    x2, y2 = p2
    ang = math.atan2(y2 - y1, x2 - x1)
    length = max(8.0, width * 4.0)
    spread = math.radians(25)
    a = (x2 - length * math.cos(ang - spread), y2 - length * math.sin(ang - spread))
    b = (x2 - length * math.cos(ang + spread), y2 - length * math.sin(ang + spread))
    return [a, (x2, y2), b]


def _draw_text(page, obj: EditObject, runs: list[TextRun]) -> None:
    if not runs:
        return
    from .fonts import mupdf_font

    anchor = pymupdf.Point(obj.rect[0], obj.rect[1])
    morph = (anchor, pymupdf.Matrix(obj.rotation)) if abs(obj.rotation) > 0.01 else None
    writers: dict[str, pymupdf.TextWriter] = {}
    decorations = []
    for run in runs:
        if run.underline:
            decorations.append((run, run.size * 0.12))
        if run.strike:
            decorations.append((run, -run.size * 0.28))
        if not run.text:
            continue
        try:
            font = mupdf_font(run.path)
        except Exception:
            log.warning("cannot load font %s", run.path, exc_info=True)
            continue
        tw = writers.get(run.color)
        if tw is None:
            tw = writers[run.color] = pymupdf.TextWriter(page.rect)
        tw.append(pymupdf.Point(anchor.x + run.x, anchor.y + run.y), run.text, font=font, fontsize=run.size)
    for color, tw in writers.items():
        tw.write_text(page, color=rgb(color), opacity=obj.opacity, morph=morph, overlay=True)
    for run, offset in decorations:
        p1 = pymupdf.Point(anchor.x + run.x, anchor.y + run.y + offset)
        p2 = pymupdf.Point(anchor.x + run.x + run.width, anchor.y + run.y + offset)
        if morph:
            m = pymupdf.Matrix(1, 0, 0, 1, -anchor.x, -anchor.y) * morph[1] * pymupdf.Matrix(1, 0, 0, 1, anchor.x, anchor.y)
            p1, p2 = p1 * m, p2 * m
        page.draw_line(p1, p2, color=rgb(run.color), width=max(0.5, run.size * 0.06), stroke_opacity=obj.opacity)


def _add_annotation(page, obj: EditObject, page_count: int) -> None:
    color = rgb(obj.color)
    if obj.kind in ("highlight", "underline", "strikeout"):
        quads = [pymupdf.Rect(q).quad for q in obj.points if pymupdf.Rect(q).is_valid and not pymupdf.Rect(q).is_empty]
        if not quads:
            return
        add = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
               "strikeout": page.add_strikeout_annot}[obj.kind]
        annot = add(quads=quads)
        annot.set_colors(stroke=color)
        annot.set_opacity(obj.opacity)
        annot.update()
    elif obj.kind == "note":
        annot = page.add_text_annot(pymupdf.Point(obj.rect[0], obj.rect[1]), obj.text or "", icon="Note")
        annot.set_colors(stroke=color)
        annot.set_opacity(obj.opacity)
        annot.update()
    elif obj.kind == "link":
        r = pymupdf.Rect(obj.rect)
        if obj.text.strip():
            uri = obj.text.strip()
            if "://" not in uri and not uri.startswith("mailto:"):
                uri = ("mailto:" + uri) if "@" in uri and " " not in uri else "https://" + uri
            page.insert_link({"kind": pymupdf.LINK_URI, "from": r, "uri": uri})
        elif 0 <= obj.target_page < page_count:
            page.insert_link({"kind": pymupdf.LINK_GOTO, "from": r, "page": obj.target_page, "to": pymupdf.Point(0, 0)})


def removal_rect_for_line(line: TextLine) -> tuple:
    """A slightly shrunk line box so redaction removes this line only."""
    x0, y0, x1, y1 = line.bbox
    w, h = x1 - x0, y1 - y0
    inset = min(w, h) * 0.18
    return (x0 + min(0.6, w * 0.02), y0 + inset, x1 - min(0.6, w * 0.02), y1 - inset) if w >= h else \
           (x0 + inset, y0 + min(0.6, h * 0.02), x1 - inset, y1 - min(0.6, h * 0.02))


__all__ = ["EditorDocument", "PageInfo", "TextLine", "PageImage", "PageWidget", "TextRun", "PasswordRequired",
           "hex_color", "rgb", "arrow_head", "removal_rect_for_line", "to_pdf_bytes", "Removal"]
