"""eBook conversions: EPUB/MOBI/FB2/CBZ/XPS via PyMuPDF, EPUB reading and writing via EbookLib."""

from __future__ import annotations

import html as html_lib
import logging
import posixpath
import uuid
import warnings
from pathlib import Path

from ..core.errors import ConversionError
from ..core.registry import Converter, JobContext
from ._util import data_uri, guess_mime, html_document, write_text
from .document import PAPER_SIZES, html_to_text, load_image_source, read_html, soup_of, to_web_image

log = logging.getLogger("fileconverter")

MUPDF_DOCS = ["epub", "mobi", "fb2", "cbz", "xps"]


def open_mupdf(src: Path, fmt: str, ctx: JobContext):
    import pymupdf

    try:
        doc = pymupdf.open(str(src), filetype=fmt)
    except Exception as exc:
        raise ConversionError(f"The {fmt.upper()} file could not be opened. It may be damaged or DRM-protected.", fatal=True) from exc
    if doc.needs_pass:
        doc.close()
        raise ConversionError("This document is password/DRM protected.", fatal=True)
    if doc.is_reflowable:
        w, h = PAPER_SIZES.get(ctx.options.doc_page_size, PAPER_SIZES["a4"])
        doc.layout(width=w, height=h, fontsize=ctx.options.doc_font_size)
    if doc.page_count == 0:
        doc.close()
        raise ConversionError("The document has no content.", fatal=True)
    return doc


def mupdf_to_pdf(src: Path, dst: Path, fmt: str, ctx: JobContext) -> list[Path]:
    import pymupdf

    doc = open_mupdf(src, fmt, ctx)
    try:
        ctx.progress(0.3, "Rendering pages")
        pdf = pymupdf.open("pdf", doc.convert_to_pdf())
        try:
            toc = doc.get_toc()
            if toc:
                try:
                    pdf.set_toc(toc)
                except Exception:
                    log.debug("could not copy table of contents", exc_info=True)
            meta = {k: v for k, v in (doc.metadata or {}).items() if k in ("title", "author", "subject", "keywords") and v}
            if meta:
                pdf.set_metadata(meta)
            ctx.progress(0.9, "Saving PDF")
            pdf.save(str(dst), garbage=3, deflate=True)
        finally:
            pdf.close()
    finally:
        doc.close()
    return [dst]


def mupdf_to_text(src: Path, dst: Path, fmt: str, ctx: JobContext) -> list[Path]:
    doc = open_mupdf(src, fmt, ctx)
    try:
        parts = []
        for i in range(doc.page_count):
            ctx.progress(i / doc.page_count, f"Page {i + 1}/{doc.page_count}")
            parts.append(doc[i].get_text("text").rstrip())
    finally:
        doc.close()
    text = "\n\n".join(parts).strip()
    if not text:
        raise ConversionError("The document does not contain any text.", fatal=True)
    write_text(dst, text + "\n")
    return [dst]


def mupdf_to_html(src: Path, dst: Path, fmt: str, ctx: JobContext) -> list[Path]:
    from .pdf import _inner

    doc = open_mupdf(src, fmt, ctx)
    try:
        title = (doc.metadata or {}).get("title") or (ctx.source_path.stem if ctx.source_path else src.stem)
        parts = []
        for i in range(doc.page_count):
            ctx.progress(i / doc.page_count, f"Page {i + 1}/{doc.page_count}")
            parts.append(_inner(doc[i].get_text("xhtml")))
    finally:
        doc.close()
    write_text(dst, html_document("\n".join(parts), title))
    return [dst]


# ---------------------------------------------------------------------------
# EPUB (EbookLib)
# ---------------------------------------------------------------------------
def _read_epub(src: Path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from ebooklib import epub

        try:
            return epub.read_epub(str(src), options={"ignore_ncx": True})
        except Exception as exc:
            raise ConversionError("The EPUB file could not be read. It may be damaged or DRM-protected.", fatal=True) from exc


def epub_to_html(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    import ebooklib

    book = _read_epub(src)
    titles = book.get_metadata("DC", "title")
    title = titles[0][0] if titles else (ctx.source_path.stem if ctx.source_path else src.stem)
    sections = []
    spine = [idref for idref, _linear in book.spine]
    for n, idref in enumerate(spine):
        ctx.progress(n / max(1, len(spine)), f"Chapter {n + 1}/{len(spine)}")
        item = book.get_item_with_id(idref)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        soup = soup_of(item.get_content().decode("utf-8", "replace"))
        base = posixpath.dirname(item.file_name)
        for img in soup.find_all(["img", "image"]):
            attr = "src" if img.name == "img" else next((a for a in ("href", "xlink:href") if img.get(a)), None)
            ref = img.get(attr) if attr else None
            if not ref or ref.startswith(("data:", "http")):
                continue
            href = posixpath.normpath(posixpath.join(base, ref.split("#")[0]))
            res = book.get_item_with_href(href)
            if res is not None:
                converted = to_web_image(res.get_content(), res.media_type or guess_mime(href, "image/png"))
                if converted:
                    if img.name == "image":
                        new = soup.new_tag("img", src=data_uri(*converted))
                        svg = img.find_parent("svg")
                        (svg or img).replace_with(new)
                    else:
                        img["src"] = data_uri(*converted)
        body = soup.body or soup
        for t in body(["script", "style", "link"]):
            t.decompose()
        sections.append(f'<section class="chapter">\n{body.decode_contents()}\n</section>')
    if not sections:
        raise ConversionError("The EPUB does not contain any readable chapters.", fatal=True)
    write_text(dst, html_document("\n<hr>\n".join(sections), title))
    return [dst]


EPUB_CSS = """
body { font-family: serif; line-height: 1.5; margin: 0 4%; }
h1, h2, h3 { font-family: sans-serif; line-height: 1.25; }
table { border-collapse: collapse; } th, td { border: 1px solid #999; padding: 3px 6px; }
pre { white-space: pre-wrap; font-family: monospace; }
img { max-width: 100%; height: auto; }
"""


def html_to_epub(src: Path, dst: Path, ctx: JobContext) -> list[Path]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from ebooklib import epub

    base_dir = (ctx.source_path or src).parent
    soup = soup_of(read_html(src))
    title = (soup.title.string.strip() if soup.title and soup.title.string else "") or (ctx.source_path.stem if ctx.source_path else src.stem)
    lang = "en"
    if soup.html and soup.html.get("lang"):
        lang = soup.html.get("lang")
    body = soup.body or soup
    for t in body(["script", "style", "link", "meta"]):
        t.decompose()

    book = epub.EpubBook()
    book.set_identifier(str(uuid.uuid4()))
    book.set_title(title)
    book.set_language(lang)
    css = epub.EpubItem(uid="style", file_name="style/main.css", media_type="text/css", content=EPUB_CSS.encode("utf-8"))
    book.add_item(css)

    for n, img in enumerate(body.find_all("img")):
        loaded = load_image_source(img.get("src") or "", base_dir)
        converted = to_web_image(*loaded) if loaded else None
        if not converted:
            if not (img.get("src") or "").startswith("http"):
                img.decompose()
            continue
        data, mime = converted
        ext = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif"}.get(mime, "png")
        name = f"images/img{n:04d}.{ext}"
        book.add_item(epub.EpubItem(uid=f"img{n}", file_name=name, media_type=mime, content=data))
        img["src"] = name

    # unwrap single wrapper elements so headings become top level
    root = body
    while True:
        kids = [c for c in root.children if getattr(c, "name", None)]
        texts = [c for c in root.children if not getattr(c, "name", None) and str(c).strip()]
        if len(kids) == 1 and not texts and kids[0].name in ("div", "section", "article", "main"):
            root = kids[0]
        else:
            break
    top = list(root.children)
    level = next((h for h in ("h1", "h2") if sum(1 for c in top if getattr(c, "name", None) == h) >= 2), None)
    chapters: list[tuple[str, list]] = []
    current_title, current = title, []
    for node in top:
        if level and getattr(node, "name", None) == level:
            if current and any(str(c).strip() for c in current):
                chapters.append((current_title, current))
            current_title, current = node.get_text(" ", strip=True) or title, [node]
        else:
            current.append(node)
    if current and any(str(c).strip() for c in current):
        chapters.append((current_title, current))
    if not chapters:
        raise ConversionError("The document is empty.", fatal=True)

    items = []
    for i, (ctitle, nodes) in enumerate(chapters):
        ctx.progress(0.3 + 0.6 * i / len(chapters), f"Chapter {i + 1}/{len(chapters)}")
        content = "".join(str(n) for n in nodes)
        chapter = epub.EpubHtml(title=ctitle[:200] or f"Chapter {i + 1}", file_name=f"chap_{i + 1:03d}.xhtml", lang=lang)
        chapter.content = f"<html><head><title>{html_lib.escape(ctitle)}</title></head><body>{content}</body></html>"
        chapter.add_item(css)
        book.add_item(chapter)
        items.append(chapter)
    book.toc = items
    book.spine = ["nav"] + items
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        epub.write_epub(str(dst), book)
    return [dst]


class EbookConverter(Converter):
    name = "Built-in"

    def edges(self):
        edges = []
        for fmt in MUPDF_DOCS:
            edges.append((fmt, "pdf", 1.0))
            if fmt == "cbz":
                continue  # comic books are pictures: no text to extract
            edges.append((fmt, "txt", 1.5))
            if fmt != "epub":
                edges.append((fmt, "html", 1.5))
        edges.append(("epub", "html", 1.0))
        edges.append(("html", "epub", 1.0))
        return edges

    def convert(self, src, dst, src_fmt, dst_fmt, ctx):
        ctx.progress(0.05, "Opening")
        if dst_fmt == "epub":
            return html_to_epub(src, dst, ctx)
        if src_fmt == "epub" and dst_fmt == "html":
            return epub_to_html(src, dst, ctx)
        if src_fmt == "epub" and dst_fmt == "txt":
            tmp = dst.with_suffix(".tmp.html")
            epub_to_html(src, tmp, ctx)
            text = html_to_text(tmp.read_text(encoding="utf-8"))
            tmp.unlink(missing_ok=True)
            if not text.strip():
                raise ConversionError("The EPUB does not contain any text.", fatal=True)
            write_text(dst, text)
            return [dst]
        if dst_fmt == "pdf":
            return mupdf_to_pdf(src, dst, src_fmt, ctx)
        if dst_fmt == "txt":
            return mupdf_to_text(src, dst, src_fmt, ctx)
        if dst_fmt == "html":
            return mupdf_to_html(src, dst, src_fmt, ctx)
        raise ConversionError(f"Unsupported eBook conversion {src_fmt} -> {dst_fmt}")
