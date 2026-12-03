"""PDF conversions using PyMuPDF (images, SVG, text, HTML, Markdown, Excel, PowerPoint) and pdf2docx (Word)."""

from __future__ import annotations

import html
import io
import logging
import re
import threading
from pathlib import Path

from ..core.errors import ConversionError
from ..core.options import parse_page_range
from ..core.registry import Converter, JobContext
from ._util import html_document, infer_scalar, numbered, safe_sheet_title, write_text

log = logging.getLogger("fileconverter")

PDF_IMAGE_OUTPUTS = ["png", "jpg", "webp", "tiff", "bmp", "gif", "avif", "heic"]
MAX_RENDER_PX = 12000


def open_pdf(path: Path):
    import pymupdf

    try:
        doc = pymupdf.open(str(path), filetype="pdf")
    except Exception as exc:
        raise ConversionError("The PDF could not be opened. It may be damaged or not a real PDF.", fatal=True) from exc
    if doc.needs_pass:
        doc.close()
        raise ConversionError("This PDF is password-protected. Remove the password and try again.", fatal=True)
    if doc.page_count == 0:
        doc.close()
        raise ConversionError("The PDF has no pages.", fatal=True)
    return doc


# ---------------------------------------------------------------------- combining PDFs
def pdf_info(path: Path, password: str | None = None) -> tuple[int, bool]:
    """(pages, protected) of a PDF. ``pages`` is -1 while a protected file has no correct password."""
    import pymupdf

    try:
        doc = pymupdf.open(str(path), filetype="pdf")
    except Exception as exc:
        raise ConversionError(f"“{Path(path).name}” could not be opened. It may be damaged or not a real PDF.", fatal=True) from exc
    try:
        if doc.needs_pass and not (password and doc.authenticate(password)):
            return -1, True
        return doc.page_count, bool(doc.needs_pass)
    finally:
        doc.close()


def _outline_levels(entries: list[list]) -> list[list]:
    """Make a bookmark list acceptable to PyMuPDF: start at level 1 and never skip a level."""
    fixed, previous = [], 0
    for level, title, page in entries:
        level = max(1, min(int(level), previous + 1))
        fixed.append([level, str(title or "Untitled"), page])
        previous = level
    return fixed


def merge_pdf_files(
    paths: list[Path],
    out: Path,
    ctx: JobContext,
    *,
    passwords: list[str | None] | None = None,
    titles: list[str] | None = None,
    bookmark_each_file: bool = True,
) -> int:
    """Join ``paths`` into ``out`` in order and return the number of pages written.

    Each file keeps its links, comments, form fields and bookmarks (moved to their new page numbers).
    With ``bookmark_each_file`` every file also gets a bookmark with its name, holding its own bookmarks.
    Protected files are opened with ``passwords[i]``; the combined PDF has no password.
    """
    import pymupdf

    from ..core.formats import split_name

    result = pymupdf.open()
    toc: list[list] = []
    try:
        for i, path in enumerate(paths):
            ctx.check()
            ctx.progress(i / (len(paths) + 1), f"Adding {path.name}")
            try:
                src = pymupdf.open(str(path), filetype="pdf")
            except Exception as exc:
                raise ConversionError(f"“{path.name}” could not be opened. It may be damaged or not a real PDF.", fatal=True) from exc
            try:
                if src.needs_pass:
                    password = passwords[i] if passwords and i < len(passwords) else None
                    if not password:
                        raise ConversionError(f"“{path.name}” is password-protected. Enter its password to combine it.", fatal=True)
                    if not src.authenticate(password):
                        raise ConversionError(f"The password for “{path.name}” is not right.", fatal=True)
                if src.page_count == 0:
                    ctx.warn(f"“{path.name}” has no pages and was skipped.")
                    continue
                start = result.page_count
                own = src.get_toc(simple=True)
                result.insert_pdf(src, links=True, annots=True, widgets=True)
                shift = 1 if bookmark_each_file else 0
                if bookmark_each_file:
                    title = titles[i] if titles and i < len(titles) else split_name(path)[0]
                    toc.append([1, title, start + 1])
                for level, text, page in own:
                    toc.append([level + shift, text, page + start if page > 0 else -1])
            finally:
                src.close()
        if result.page_count == 0:
            raise ConversionError("These PDFs have no pages.", fatal=True)
        ctx.check()
        if toc:
            result.set_toc(_outline_levels(toc), collapse=1 if bookmark_each_file else 0)
            if bookmark_each_file:
                result.set_pagemode("UseOutlines")
        ctx.progress(len(paths) / (len(paths) + 1), "Saving")
        result.save(str(out), garbage=3, deflate=True)
        return result.page_count
    finally:
        result.close()


def _pages(doc, ctx: JobContext) -> list[int]:
    return parse_page_range(ctx.options.pdf_page_range, doc.page_count)


def render_page(page, dpi: int):
    """Render a page to a Pillow RGB image."""
    import pymupdf
    from PIL import Image

    zoom = dpi / 72.0
    longest = max(page.rect.width, page.rect.height, 1)
    if longest * zoom > MAX_RENDER_PX:
        zoom = MAX_RENDER_PX / longest
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    if pix.n != 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    im.info["dpi"] = (round(zoom * 72), round(zoom * 72))
    return im


# ---------------------------------------------------------------------------
# images / svg
# ---------------------------------------------------------------------------
def pdf_to_images(src: Path, dst: Path, fmt: str, ctx: JobContext) -> list[Path]:
    from .image import conform, save_image

    doc = open_pdf(src)
    try:
        pages = _pages(doc, ctx)
        dpi = ctx.options.pdf_render_dpi
        bg = ctx.options.image_background
        if fmt == "tiff" and len(pages) > 1:
            from PIL import TiffImagePlugin

            with TiffImagePlugin.AppendingTiffWriter(str(dst), True) as tf:
                for i, pno in enumerate(pages):
                    ctx.progress(i / len(pages), f"Page {i + 1}/{len(pages)}")
                    im = render_page(doc[pno], dpi)
                    im.save(tf, "TIFF", compression="tiff_lzw", dpi=im.info["dpi"])
                    tf.newFrame()
            return [dst]
        outputs = []
        for i, pno in enumerate(pages):
            ctx.progress(i / len(pages), f"Page {i + 1}/{len(pages)}")
            im = render_page(doc[pno], dpi)
            im = conform(im, fmt, bg)
            out = numbered(dst, i, len(pages))
            save_image(im, out, fmt, ctx)
            outputs.append(out)
        return outputs
    finally:
        doc.close()


def pdf_to_svg(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    doc = open_pdf(src)
    try:
        pages = _pages(doc, ctx)
        outputs = []
        for i, pno in enumerate(pages):
            ctx.progress(i / len(pages), f"Page {i + 1}/{len(pages)}")
            svg = doc[pno].get_svg_image(text_as_path=True)
            out = numbered(dst, i, len(pages))
            out.write_text(svg, encoding="utf-8")
            outputs.append(out)
        return outputs
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# text / html / markdown
# ---------------------------------------------------------------------------
def _no_text_error() -> ConversionError:
    return ConversionError(
        "No selectable text was found. The PDF probably contains scanned images "
        "(text recognition/OCR is not supported). Try converting it to images instead.",
        fatal=True,
    )


def pdf_to_text(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    doc = open_pdf(src)
    try:
        pages = _pages(doc, ctx)
        parts = []
        for i, pno in enumerate(pages):
            ctx.progress(i / len(pages), f"Page {i + 1}/{len(pages)}")
            parts.append(doc[pno].get_text("text", sort=True).rstrip())
        text = "\n\n".join(parts).strip()
        if not text:
            raise _no_text_error()
        write_text(dst, text + "\n")
        return [dst]
    finally:
        doc.close()


_DIV_OPEN = re.compile(r"^\s*<div[^>]*>", re.S)
_DIV_CLOSE = re.compile(r"</div>\s*$", re.S)


def _inner(xhtml: str) -> str:
    return _DIV_CLOSE.sub("", _DIV_OPEN.sub("", xhtml, count=1), count=1).strip()


def _table_html(table) -> str:
    try:
        rows = table.extract()
    except Exception:
        return ""
    if not rows:
        return ""
    out = ["<table>"]
    for r, row in enumerate(rows):
        tag = "th" if r == 0 else "td"
        cells = "".join(f"<{tag}>{html.escape(str(c or '')).replace(chr(10), '<br>')}</{tag}>" for c in row)
        out.append(f"<tr>{cells}</tr>")
    out.append("</table>")
    return "\n".join(out)


def _find_tables(page) -> list:
    try:
        return list(page.find_tables().tables)
    except Exception:
        log.debug("table detection failed", exc_info=True)
        return []


def page_html(page, with_images: bool = True) -> str:
    import pymupdf

    flags = None if with_images else (pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_PRESERVE_WHITESPACE)
    kwargs = {} if flags is None else {"flags": flags}
    tables = _find_tables(page)
    if not tables:
        return _inner(page.get_text("xhtml", **kwargs))
    parts = []
    full = page.rect
    y = full.y0
    for t in sorted(tables, key=lambda t: t.bbox[1]):
        box = pymupdf.Rect(t.bbox)
        if box.y0 > y + 1:
            parts.append(_inner(page.get_text("xhtml", clip=pymupdf.Rect(full.x0, y, full.x1, box.y0), **kwargs)))
        parts.append(_table_html(t))
        y = max(y, box.y1)
    if y < full.y1 - 1:
        parts.append(_inner(page.get_text("xhtml", clip=pymupdf.Rect(full.x0, y, full.x1, full.y1), **kwargs)))
    return "\n".join(p for p in parts if p)


def pdf_html_body(src: Path, ctx: JobContext, with_images: bool = True) -> tuple[str, str]:
    doc = open_pdf(src)
    try:
        pages = _pages(doc, ctx)
        title = (doc.metadata or {}).get("title") or src.stem
        sections = []
        has_text = has_images = False
        for i, pno in enumerate(pages):
            ctx.progress(i / len(pages) * 0.9, f"Page {i + 1}/{len(pages)}")
            page = doc[pno]
            if page.get_text("text").strip():
                has_text = True
            if with_images and page.get_images():
                has_images = True
            sections.append(f'<div class="page" id="page{pno + 1}">\n{page_html(page, with_images)}\n</div>')
        if not has_text:
            if not has_images:
                raise _no_text_error()
            ctx.warn("The document has no selectable text (scanned pages or pictures), so only the images were kept.")
        return "\n<hr>\n".join(sections), title
    finally:
        doc.close()


def pdf_to_html(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    body, title = pdf_html_body(src, ctx, with_images=True)
    write_text(dst, html_document(body, title))
    return [dst]


def pdf_to_markdown(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    from .document import html_to_markdown_text

    body, _title = pdf_html_body(src, ctx, with_images=False)
    md = html_to_markdown_text(body, keep_images=False)
    write_text(dst, md)
    return [dst]


# ---------------------------------------------------------------------------
# Word (pdf2docx)
# ---------------------------------------------------------------------------
class _Pdf2DocxProgress(logging.Handler):
    _page_re = re.compile(r"^\((\d+)/(\d+)\) Page")

    def __init__(self, ctx: JobContext):
        super().__init__(logging.INFO)
        self.ctx = ctx
        self.thread = threading.get_ident()
        self.phase = 0

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread != self.thread:
            return
        try:
            msg = record.getMessage()
        except Exception:
            return
        if "[4/4]" in msg:
            self.phase = 1
            return
        m = self._page_re.match(msg)
        if m:
            i, n = int(m.group(1)), max(1, int(m.group(2)))
            frac = (self.phase + i / n) / 2
            try:
                self.ctx.progress(0.05 + frac * 0.9, f"{'Analysing' if self.phase == 0 else 'Writing'} page {i}/{n}")
            except Exception:
                # Cancellation: raise inside pdf2docx's loop by flagging; checked after the call.
                pass


def pdf_to_docx(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    doc = open_pdf(src)
    pages = _pages(doc, ctx)
    all_pages = len(pages) == doc.page_count
    doc.close()
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from pdf2docx import Converter as Pdf2Docx

    root = logging.getLogger()
    handler = _Pdf2DocxProgress(ctx)
    old_level = root.level
    root.addHandler(handler)
    if root.level > logging.INFO or root.level == logging.NOTSET:
        root.setLevel(logging.INFO)
    try:
        ctx.progress(0.02, "Analysing PDF layout")
        cv = Pdf2Docx(str(src))
        try:
            if all_pages:
                cv.convert(str(dst), multi_processing=False)
            else:
                cv.convert(str(dst), pages=pages, multi_processing=False)
        finally:
            cv.close()
    finally:
        root.removeHandler(handler)
        root.setLevel(old_level)
    ctx.check()
    return [dst]


# ---------------------------------------------------------------------------
# Excel (tables) and PowerPoint (page images)
# ---------------------------------------------------------------------------
def pdf_to_xlsx(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    doc = open_pdf(src)
    try:
        pages = _pages(doc, ctx)
        wb = Workbook()
        wb.remove(wb.active)
        titles: set[str] = set()
        tables_found = 0
        for i, pno in enumerate(pages):
            ctx.progress(i / len(pages) * 0.9, f"Scanning page {i + 1}/{len(pages)} for tables")
            tables = _find_tables(doc[pno])
            for ti, table in enumerate(tables):
                try:
                    rows = table.extract()
                except Exception:
                    continue
                if not rows:
                    continue
                tables_found += 1
                name = f"Page {pno + 1}" + (f" Table {ti + 1}" if len(tables) > 1 else "")
                ws = wb.create_sheet(safe_sheet_title(name, titles))
                for r, row in enumerate(rows):
                    ws.append([infer_scalar((c or "").strip()) if isinstance(c, str) else c for c in row])
                    if r == 0:
                        for cell in ws[1]:
                            cell.font = Font(bold=True)
                _autosize(ws)
        if not tables_found:
            ws = wb.create_sheet("Text")
            any_text = False
            for pno in pages:
                for line in doc[pno].get_text("text", sort=True).splitlines():
                    if line.strip():
                        any_text = True
                        ws.append([infer_scalar(cell.strip()) for cell in re.split(r"\s{2,}|\t", line.strip())])
            if not any_text:
                raise _no_text_error()
            _autosize(ws)
            ctx.warn("No tables were detected, so each text line was exported as a row.")
        ctx.progress(0.95, "Saving workbook")
        wb.save(str(dst))
        return [dst]
    finally:
        doc.close()


def _autosize(ws) -> None:
    widths: dict[int, int] = {}
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 300)):
        for cell in row:
            if cell.value is not None:
                widths[cell.column] = max(widths.get(cell.column, 0), min(60, len(str(cell.value))))
    from openpyxl.utils import get_column_letter

    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = max(8, width + 2)


def pdf_to_pptx(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    from pptx import Presentation
    from pptx.util import Emu

    doc = open_pdf(src)
    try:
        pages = _pages(doc, ctx)
        prs = Presentation()
        first = doc[pages[0]].rect
        # PowerPoint limits slides to 1..56 inches.
        scale = min(1.0, 4032 / max(first.width, first.height))
        width_pt = max(72.0, first.width * scale)
        height_pt = max(72.0, first.height * scale)
        prs.slide_width = Emu(int(width_pt * 12700))
        prs.slide_height = Emu(int(height_pt * 12700))
        layout = prs.slide_layouts[6]  # blank
        for i, pno in enumerate(pages):
            ctx.progress(i / len(pages) * 0.95, f"Slide {i + 1}/{len(pages)}")
            im = render_page(doc[pno], max(150, min(ctx.options.pdf_render_dpi, 220)))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90)
            buf.seek(0)
            slide = prs.slides.add_slide(layout)
            slide.shapes.add_picture(buf, 0, 0, width=prs.slide_width, height=prs.slide_height)
        prs.save(str(dst))
        ctx.warn("Each PDF page was placed on a slide as a picture.")
        return [dst]
    finally:
        doc.close()


class PdfConverter(Converter):
    name = "Built-in"

    def edges(self):
        edges = [("pdf", fmt, 1.0) for fmt in PDF_IMAGE_OUTPUTS]
        edges += [
            ("pdf", "svg", 1.0),
            ("pdf", "txt", 1.0),
            ("pdf", "html", 1.5),  # layout-based reconstruction: other routes win when they exist
            ("pdf", "md", 1.5),
            ("pdf", "docx", 2.0),
            ("pdf", "xlsx", 2.0),
            ("pdf", "pptx", 2.0),
        ]
        return edges

    def convert(self, src, dst, src_fmt, dst_fmt, ctx):
        if dst_fmt in PDF_IMAGE_OUTPUTS:
            return pdf_to_images(src, dst, dst_fmt, ctx)
        if dst_fmt == "svg":
            return pdf_to_svg(src, dst, ctx)
        if dst_fmt == "txt":
            return pdf_to_text(src, dst, ctx)
        if dst_fmt == "html":
            return pdf_to_html(src, dst, ctx)
        if dst_fmt == "md":
            return pdf_to_markdown(src, dst, ctx)
        if dst_fmt == "docx":
            return pdf_to_docx(src, dst, ctx)
        if dst_fmt == "xlsx":
            return pdf_to_xlsx(src, dst, ctx)
        if dst_fmt == "pptx":
            return pdf_to_pptx(src, dst, ctx)
        raise ConversionError(f"Unsupported PDF target {dst_fmt}")
