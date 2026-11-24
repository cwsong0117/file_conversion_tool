"""Built-in (pure Python) document conversions: TXT, Markdown, HTML, DOCX, RTF, ODT, PPTX text.

Microsoft Office / LibreOffice give the highest fidelity for Office formats (see office.py);
everything here works without any external program.
"""

from __future__ import annotations

import base64
import binascii
import html as html_lib
import io
import logging
import re
import urllib.parse
from pathlib import Path

from ..core.errors import ConversionError
from ..core.registry import Converter, JobContext
from ._util import BASE_CSS, data_uri, decode_bytes, guess_mime, html_document, read_text, write_text

log = logging.getLogger("fileconverter")

PAPER_SIZES = {
    "a4": (595.276, 841.89),
    "letter": (612.0, 792.0),
    "legal": (612.0, 1008.0),
    "a3": (841.89, 1190.551),
    "a5": (419.528, 595.276),
}

BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "body", "center", "dd", "details", "dialog", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr",
    "html", "li", "main", "nav", "ol", "p", "pre", "section", "summary", "table", "ul", "tr", "tbody", "thead",
    "tfoot", "caption",
}
SKIP_TAGS = {"script", "style", "head", "title", "meta", "link", "noscript", "template", "svg", "iframe", "object", "button", "input", "select", "textarea"}


# ---------------------------------------------------------------------------
# reading helpers
# ---------------------------------------------------------------------------
def read_html(path: Path) -> str:
    from bs4 import UnicodeDammit

    raw = path.read_bytes()
    dammit = UnicodeDammit(raw, is_html=True)
    return dammit.unicode_markup if dammit.unicode_markup is not None else decode_bytes(raw)


def soup_of(markup: str):
    from bs4 import BeautifulSoup

    try:
        return BeautifulSoup(markup, "lxml")
    except Exception:
        return BeautifulSoup(markup, "html.parser")


def _decode_data_uri(src: str) -> tuple[bytes, str] | None:
    try:
        header, payload = src.split(",", 1)
    except ValueError:
        return None
    mime = header[5:].split(";")[0] or "application/octet-stream"
    try:
        if ";base64" in header:
            return base64.b64decode(payload), mime
        return urllib.parse.unquote_to_bytes(payload), mime
    except (binascii.Error, ValueError):
        return None


def _resolve_local(src: str, base_dir: Path | None) -> Path | None:
    if not src or src.startswith(("http://", "https://", "//", "data:", "mailto:", "#")):
        return None
    if src.startswith("file:"):
        parsed = urllib.parse.urlparse(src)
        path = urllib.parse.unquote(parsed.path)
        if re.match(r"^/[A-Za-z]:", path):
            path = path[1:]
        candidate = Path(path)
    else:
        candidate = Path(urllib.parse.unquote(src.split("?")[0].split("#")[0]))
        if not candidate.is_absolute() and base_dir is not None:
            candidate = base_dir / candidate
    try:
        return candidate if candidate.is_file() else None
    except OSError:
        return None


def load_image_source(src: str, base_dir: Path | None) -> tuple[bytes, str] | None:
    """Return (bytes, mime) for an <img src> that is a data URI or a local file."""
    if src.startswith("data:"):
        return _decode_data_uri(src)
    local = _resolve_local(src, base_dir)
    if local is not None:
        try:
            return local.read_bytes(), guess_mime(local.name, "image/png")
        except OSError:
            return None
    return None


def to_web_image(data: bytes, mime: str) -> tuple[bytes, str] | None:
    """Convert images browsers/Word/MuPDF may not understand (EMF, WMF, TIFF, HEIC...) to PNG."""
    if mime in ("image/png", "image/jpeg", "image/gif"):
        return data, mime
    if mime in ("image/svg+xml",):
        try:
            import pymupdf

            doc = pymupdf.open(stream=data, filetype="svg")
            pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=True)
            return pix.tobytes("png"), "image/png"
        except Exception:
            return None
    try:
        from PIL import Image

        from .image import ensure_plugins

        ensure_plugins()
        im = Image.open(io.BytesIO(data))
        im.load()
        if im.mode not in ("RGB", "RGBA", "L", "LA"):
            im = im.convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue(), "image/png"
    except Exception:
        return None


def inline_local_images(markup: str, base_dir: Path | None) -> str:
    """Embed images referenced by relative/local paths as data URIs so the HTML is self-contained."""
    if "<img" not in markup.lower():
        return markup
    soup = soup_of(markup)
    changed = False
    for img in soup.find_all("img"):
        src = img.get("src") or ""
        if src.startswith(("data:", "http://", "https://", "//")):
            continue
        loaded = load_image_source(src, base_dir)
        if loaded:
            converted = to_web_image(*loaded)
            if converted:
                img["src"] = data_uri(*converted)
                changed = True
    return str(soup) if changed else markup


# ---------------------------------------------------------------------------
# text <-> html
# ---------------------------------------------------------------------------
def text_to_html_body(text: str) -> str:
    return f'<pre class="plain-text" style="white-space: pre-wrap">{html_lib.escape(text)}</pre>'


def html_to_text(markup: str) -> str:
    soup = soup_of(markup)
    for t in soup(list(SKIP_TAGS)):
        t.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for cell in soup.find_all(["td", "th"]):
        cell.append("\t")
    for li in soup.find_all("li"):
        li.insert(0, "\u2022 " if li.parent is not None and li.parent.name != "ol" else "")
    for el in soup.find_all(BLOCK_TAGS):
        el.insert_before("\n")
        el.insert_after("\n")
    for pre in soup.find_all("pre"):
        pre.replace_with("\n" + pre.get_text().replace(" ", "\u00a0") + "\n")
    text = soup.get_text("")
    lines = []
    for line in text.split("\n"):
        line = re.sub(r"[ \t\r\f\v]+", lambda m: "\t" if "\t" in m.group(0) else " ", line).strip()
        lines.append(line.replace("\u00a0", " "))
    out = "\n".join(lines)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out + "\n" if out else ""


def html_to_markdown_text(markup: str, keep_images: bool = True) -> str:
    from markdownify import markdownify

    soup = soup_of(markup)
    for t in soup(["script", "style", "head", "title", "meta", "link", "noscript"]):
        t.decompose()
    removed = False
    for img in soup.find_all("img"):
        src = img.get("src") or ""
        if not keep_images or src.startswith("data:"):
            alt = img.get("alt") or ""
            img.replace_with(f"[{alt}]" if alt else "")
            removed = True
    body = soup.body or soup
    md = markdownify(str(body), heading_style="ATX", bullets="-", escape_underscores=False, escape_asterisks=False)
    md = re.sub(r"\n{3,}", "\n\n", md).strip() + "\n"
    if removed:
        log.debug("embedded images were removed from Markdown output")
    return md


def markdown_to_html_body(text: str, base_dir: Path | None) -> str:
    import markdown

    body = markdown.markdown(text, extensions=["extra", "sane_lists", "toc"], output_format="html")
    return inline_local_images(body, base_dir)


# ---------------------------------------------------------------------------
# HTML -> PDF (PyMuPDF Story)
# ---------------------------------------------------------------------------
def _constrain_images(markup: str, max_width_px: float, max_height_px: float) -> str:
    """MuPDF does not support max-width, so give oversized images explicit sizes."""
    if "<img" not in markup.lower():
        return markup
    def num(value):
        try:
            return float(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            return None

    soup = soup_of(markup)
    changed = False
    for img in soup.find_all("img"):
        loaded = load_image_source(img.get("src") or "", None)
        if not loaded:
            continue
        try:
            from PIL import Image

            with Image.open(io.BytesIO(loaded[0])) as im:
                px_w, px_h = im.size
        except Exception:
            continue
        w_attr, h_attr = num(img.get("width")), num(img.get("height"))
        if w_attr and h_attr:
            w, h = w_attr, h_attr
        elif w_attr:
            w, h = w_attr, px_h * w_attr / max(px_w, 1)
        elif h_attr:
            w, h = px_w * h_attr / max(px_h, 1), h_attr
        else:
            w, h = px_w, px_h
        scale = min(1.0, max_width_px / max(w, 1), max_height_px / max(h, 1))
        img["width"] = str(max(1, int(w * scale)))
        img["height"] = str(max(1, int(h * scale)))
        if "style" in img.attrs:
            del img["style"]
        changed = True
    return str(soup) if changed else markup


def html_to_pdf(markup: str, dst: Path, ctx: JobContext, base_dir: Path | None = None, title: str = "", monospace: bool = False) -> list[Path]:
    import pymupdf

    o = ctx.options
    pw, ph = PAPER_SIZES.get(o.doc_page_size, PAPER_SIZES["a4"])
    margin = 54.0
    mediabox = pymupdf.Rect(0, 0, pw, ph)
    where = pymupdf.Rect(margin, margin, pw - margin, ph - margin)
    markup = inline_local_images(markup, base_dir)
    # 1 CSS px = 0.75 pt
    markup = _constrain_images(markup, where.width / 0.75, where.height / 0.75 * 0.95)
    css = BASE_CSS + f"\nbody {{ font-size: {o.doc_font_size}pt; }}\n"
    if monospace:
        css += "pre.plain-text { font-family: monospace; font-size: 0.85em; background: none; padding: 0; }\n"
    ctx.progress(0.2, "Laying out pages")
    try:
        story = pymupdf.Story(html=markup, user_css=css, archive=pymupdf.Archive(str(base_dir)) if base_dir else None)
    except Exception as exc:
        raise ConversionError("The HTML could not be processed by the built-in PDF renderer.") from exc

    pages = [0]

    def rectfn(rect_num, filled):
        pages[0] += 1
        if pages[0] > 20000:
            raise ConversionError("The document is too long to render.")
        ctx.check()
        return mediabox, where, None

    doc = story.write_with_links(rectfn)
    try:
        if title:
            doc.set_metadata({"title": title, "creator": "File Conversion Tool"})
        ctx.progress(0.9, "Saving PDF")
        doc.save(str(dst), garbage=3, deflate=True)
    finally:
        doc.close()
    return [dst]


# ---------------------------------------------------------------------------
# HTML -> DOCX (python-docx)
# ---------------------------------------------------------------------------
class DocxBuilder:
    HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}

    def __init__(self, base_dir: Path | None, ctx: JobContext):
        from docx import Document

        self.doc = Document()
        self.base_dir = base_dir
        self.ctx = ctx
        sec = self.doc.sections[0]
        self.max_width = sec.page_width - sec.left_margin - sec.right_margin
        self.max_height = int((sec.page_height - sec.top_margin - sec.bottom_margin) * 0.9)
        self.images_skipped = 0

    # -- block level ---------------------------------------------------------
    def build(self, root) -> None:
        self._container(root, None)

    def _container(self, node, style) -> None:
        from bs4 import NavigableString

        pending: list = []

        def flush():
            if not pending:
                return
            if any((isinstance(n, NavigableString) and n.strip()) or (not isinstance(n, NavigableString) and (n.get_text(strip=True) or n.find("img") or n.name in ("img", "br"))) for n in pending):
                p = self._paragraph(style)
                for n in pending:
                    self._inline(p, n, {})
                self._trim(p)
            pending.clear()

        for child in list(node.children):
            name = getattr(child, "name", None)
            if name is None:
                if type(child).__name__ in ("Comment", "Doctype", "Declaration", "ProcessingInstruction", "CData"):
                    continue
                pending.append(child)
            elif name in SKIP_TAGS:
                continue
            elif name in BLOCK_TAGS:
                flush()
                self._block(child, style)
            else:
                pending.append(child)
        flush()

    def _paragraph(self, style=None):
        try:
            return self.doc.add_paragraph(style=style) if style else self.doc.add_paragraph()
        except KeyError:
            return self.doc.add_paragraph()

    def _block(self, node, style) -> None:
        tag = node.name
        if tag in self.HEADINGS:
            p = self.doc.add_heading(level=self.HEADINGS[tag])
            self._inline_children(p, node, {})
            self._trim(p)
        elif tag == "p":
            p = self._paragraph(style)
            self._inline_children(p, node, {})
            self._trim(p)
        elif tag in ("ul", "ol"):
            self._list(node, tag, 0)
        elif tag == "table":
            self._table(node)
        elif tag == "pre":
            self._pre(node)
        elif tag == "blockquote":
            self._container(node, "Quote")
        elif tag == "hr":
            self._hr()
        elif tag in ("tr", "tbody", "thead", "tfoot"):
            self._container(node, style)
        elif tag == "li":
            p = self._paragraph("List Bullet")
            self._inline_children(p, node, {})
            self._trim(p)
        else:
            self._container(node, style)

    def _list(self, node, kind: str, level: int) -> None:
        base = "List Number" if kind == "ol" else "List Bullet"
        style = base if level == 0 else f"{base} {min(level + 1, 3)}"
        for li in node.find_all("li", recursive=False):
            p = self._paragraph(style)
            nested = []
            for child in li.children:
                if getattr(child, "name", None) in ("ul", "ol"):
                    nested.append(child)
                elif getattr(child, "name", None) in ("p", "div"):
                    self._inline_children(p, child, {})
                    p.add_run(" ")
                else:
                    self._inline(p, child, {})
            self._trim(p)
            for sub in nested:
                self._list(sub, sub.name, level + 1)

    def _table(self, node) -> None:
        rows = [tr for tr in node.find_all("tr") if tr.find_parent("table") is node]
        if not rows:
            return
        grid = [[c for c in tr.find_all(["td", "th"], recursive=False)] for tr in rows]
        grid = [r for r in grid if r]
        if not grid:
            return

        def span(cell) -> int:
            try:
                return max(1, min(63, int(cell.get("colspan", 1) or 1)))
            except (TypeError, ValueError):
                return 1

        ncols = max(1, min(63, max(sum(span(c) for c in r) for r in grid)))
        table = self.doc.add_table(rows=len(grid), cols=ncols)
        try:
            table.style = "Table Grid"
        except Exception:
            pass
        for r, cells in enumerate(grid):
            col = 0
            for c in cells:
                if col >= ncols:
                    break
                s = span(c)
                cell = table.cell(r, col)
                if s > 1 and col + s - 1 < ncols:
                    cell = cell.merge(table.cell(r, col + s - 1))
                p = cell.paragraphs[0]
                fmt = {"bold": True} if c.name == "th" else {}
                for child in c.children:
                    if getattr(child, "name", None) in BLOCK_TAGS and child.name not in ("table",):
                        if p.text or p.runs:
                            p = cell.add_paragraph()
                        self._inline_children(p, child, dict(fmt))
                    elif getattr(child, "name", None) == "table":
                        self._inline(p, child, dict(fmt))
                    else:
                        self._inline(p, child, dict(fmt))
                for para in cell.paragraphs:
                    self._trim(para)
                col += s
        self.doc.add_paragraph()

    def _pre(self, node) -> None:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt

        text = node.get_text().strip("\n")
        p = self.doc.add_paragraph()
        lines = text.split("\n")
        for i, line in enumerate(lines):
            run = p.add_run(line)
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
            if i < len(lines) - 1:
                run.add_break()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), "F3F4F6")
        p._p.get_or_add_pPr().append(shd)

    def _hr(self) -> None:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        p = self.doc.add_paragraph()
        pbdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "auto")):
            bottom.set(qn(k), v)
        pbdr.append(bottom)
        p._p.get_or_add_pPr().append(pbdr)

    # -- inline level --------------------------------------------------------
    def _inline_children(self, p, node, fmt: dict) -> None:
        for child in node.children:
            self._inline(p, child, fmt)

    def _inline(self, p, node, fmt: dict) -> None:
        from bs4 import NavigableString

        if isinstance(node, NavigableString):
            if type(node).__name__ in ("Comment", "Doctype", "Declaration", "ProcessingInstruction", "CData"):
                return
            text = re.sub(r"\s+", " ", str(node))
            if text:
                self._run(p, text, fmt)
            return
        tag = node.name
        if tag in SKIP_TAGS:
            return
        f = dict(fmt)
        if tag in ("b", "strong"):
            f["bold"] = True
        elif tag in ("i", "em", "cite", "var", "dfn"):
            f["italic"] = True
        elif tag in ("u", "ins"):
            f["underline"] = True
        elif tag in ("s", "strike", "del"):
            f["strike"] = True
        elif tag in ("code", "kbd", "samp", "tt"):
            f["mono"] = True
        elif tag == "sub":
            f["sub"] = True
        elif tag == "sup":
            f["sup"] = True
        elif tag == "mark":
            f["highlight"] = True
        elif tag == "br":
            p.add_run().add_break()
            return
        elif tag == "img":
            self._image(p, node)
            return
        elif tag == "a":
            href = node.get("href") or ""
            if href.startswith(("http://", "https://", "mailto:")) and not node.find("img"):
                self._hyperlink(p, node.get_text(), href, f)
                return
        style = (node.get("style") or "").lower().replace(" ", "")
        if "font-weight:bold" in style or "font-weight:700" in style:
            f["bold"] = True
        if "font-style:italic" in style:
            f["italic"] = True
        if "text-decoration:underline" in style:
            f["underline"] = True
        for child in node.children:
            self._inline(p, child, f)

    def _run(self, p, text: str, fmt: dict):
        from docx.enum.text import WD_COLOR_INDEX
        from docx.shared import Pt

        run = p.add_run(text)
        if fmt.get("bold"):
            run.bold = True
        if fmt.get("italic"):
            run.italic = True
        if fmt.get("underline"):
            run.underline = True
        if fmt.get("strike"):
            run.font.strike = True
        if fmt.get("mono"):
            run.font.name = "Consolas"
            run.font.size = Pt(10)
        if fmt.get("sub"):
            run.font.subscript = True
        if fmt.get("sup"):
            run.font.superscript = True
        if fmt.get("highlight"):
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW
        return run

    def _hyperlink(self, p, text: str, url: str, fmt: dict) -> None:
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        text = re.sub(r"\s+", " ", text)
        if not text.strip():
            return
        try:
            r_id = p.part.relate_to(url, RT.HYPERLINK, is_external=True)
        except Exception:
            self._run(p, text, fmt)
            return
        link = OxmlElement("w:hyperlink")
        link.set(qn("r:id"), r_id)
        run = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        color = OxmlElement("w:color")
        color.set(qn("w:val"), "0563C1")
        underline = OxmlElement("w:u")
        underline.set(qn("w:val"), "single")
        rpr.append(color)
        rpr.append(underline)
        if fmt.get("bold"):
            rpr.append(OxmlElement("w:b"))
        if fmt.get("italic"):
            rpr.append(OxmlElement("w:i"))
        run.append(rpr)
        t = OxmlElement("w:t")
        t.text = text
        t.set(qn("xml:space"), "preserve")
        run.append(t)
        link.append(run)
        p._p.append(link)

    def _image(self, p, node) -> None:
        from docx.shared import Emu

        src = node.get("src") or ""
        loaded = load_image_source(src, self.base_dir)
        converted = to_web_image(*loaded) if loaded else None
        if not converted:
            alt = node.get("alt")
            if alt:
                self._run(p, f"[{alt}]", {"italic": True})
            self.images_skipped += 1
            return
        data, _mime = converted
        try:
            from PIL import Image

            with Image.open(io.BytesIO(data)) as im:
                px_w, px_h = im.size
        except Exception:
            self.images_skipped += 1
            return
        try:
            w_attr = float(node.get("width")) if node.get("width") else None
        except ValueError:
            w_attr = None
        width_px = w_attr or px_w
        width = Emu(int(width_px / 96 * 914400))
        height = int(width * px_h / max(px_w, 1))
        if width > self.max_width:
            height = int(height * self.max_width / width)
            width = self.max_width
        if height > self.max_height:
            width = int(width * self.max_height / height)
            height = self.max_height
        try:
            p.add_run().add_picture(io.BytesIO(data), width=Emu(max(1, int(width))), height=Emu(max(1, int(height))))
        except Exception:
            log.debug("could not add picture", exc_info=True)
            self.images_skipped += 1

    @staticmethod
    def _trim(p) -> None:
        runs = p.runs
        if runs and runs[0].text:
            runs[0].text = runs[0].text.lstrip()
        if runs and runs[-1].text:
            runs[-1].text = runs[-1].text.rstrip()

    def save(self, dst: Path, title: str = "") -> None:
        if title:
            self.doc.core_properties.title = title[:250]
        self.doc.save(str(dst))


def html_to_docx(markup: str, dst: Path, ctx: JobContext, base_dir: Path | None = None, title: str = "") -> list[Path]:
    soup = soup_of(markup)
    if not title and soup.title and soup.title.string:
        title = soup.title.string.strip()
    builder = DocxBuilder(base_dir, ctx)
    ctx.progress(0.3, "Building Word document")
    builder.build(soup.body or soup)
    if builder.images_skipped:
        ctx.warn(f"{builder.images_skipped} image(s) could not be embedded (remote or unsupported).")
    builder.save(dst, title)
    return [dst]


# ---------------------------------------------------------------------------
# DOCX / RTF / ODT / PPTX readers
# ---------------------------------------------------------------------------
_MAMMOTH_STYLE_MAP = """
u => u
strike => s
p[style-name='Title'] => h1.title:fresh
p[style-name='Subtitle'] => p.subtitle:fresh
p[style-name='Quote'] => blockquote > p:fresh
p[style-name='Intense Quote'] => blockquote > p:fresh
"""


def docx_to_html_body(path: Path) -> str:
    import mammoth

    def convert_image(image):
        with image.open() as fh:
            data = fh.read()
        converted = to_web_image(data, image.content_type or "image/png") or (data, image.content_type or "image/png")
        return {"src": data_uri(*converted)}

    with open(path, "rb") as fh:
        try:
            result = mammoth.convert_to_html(fh, style_map=_MAMMOTH_STYLE_MAP, convert_image=mammoth.images.img_element(convert_image))
        except Exception as exc:
            raise ConversionError("The Word document could not be read. It may be damaged or password-protected.", fatal=True) from exc
    return result.value


def docx_to_text(path: Path) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        doc = Document(str(path))
    except Exception as exc:
        raise ConversionError("The Word document could not be read. It may be damaged or password-protected.", fatal=True) from exc
    lines: list[str] = []

    def table_lines(table: Table) -> None:
        for row in table.rows:
            seen = []
            for cell in row.cells:
                if cell._tc in [s._tc for s in seen]:
                    continue
                seen.append(cell)
            lines.append("\t".join(c.text.replace("\n", " ") for c in seen))
        lines.append("")

    for block in doc.iter_inner_content():
        if isinstance(block, Paragraph):
            lines.append(block.text)
        elif isinstance(block, Table):
            table_lines(block)
    return "\n".join(lines).strip() + "\n"


def rtf_to_text(path: Path) -> str:
    from striprtf.striprtf import rtf_to_text as strip

    raw = path.read_bytes().decode("latin-1")
    if not raw.lstrip().startswith("{\\rtf"):
        raise ConversionError("This is not a valid RTF file.", fatal=True)
    return strip(raw, errors="ignore").replace("\r\n", "\n").strip() + "\n"


def _odf_blocks(path: Path) -> list[tuple[str, object]]:
    """Walk an ODT document and return blocks: ("h", (level, text)), ("p", text), ("li", text), ("table", rows)."""
    from odf import teletype
    from odf.namespaces import TABLENS, TEXTNS
    from odf.opendocument import load
    from odf.table import TableRow

    try:
        doc = load(str(path))
    except Exception as exc:
        raise ConversionError("The OpenDocument file could not be read.", fatal=True) from exc
    blocks: list[tuple[str, object]] = []

    def walk(node, in_list=False):
        for child in node.childNodes:
            qn = getattr(child, "qname", None)
            if qn is None:
                continue
            if qn == (TEXTNS, "h"):
                level = int(child.getAttribute("outlinelevel") or 1)
                blocks.append(("h", (level, teletype.extractText(child))))
            elif qn == (TEXTNS, "p"):
                blocks.append(("li" if in_list else "p", teletype.extractText(child)))
            elif qn == (TEXTNS, "list"):
                walk(child, True)
            elif qn in ((TEXTNS, "list-item"), (TEXTNS, "section"), (TEXTNS, "list-header")):
                walk(child, in_list)
            elif qn == (TABLENS, "table"):
                rows = []
                for row in child.getElementsByType(TableRow):
                    rows.append([teletype.extractText(c) for c in row.childNodes if getattr(c, "qname", None) == (TABLENS, "table-cell")])
                blocks.append(("table", rows))
            else:
                walk(child, in_list)

    walk(doc.text)
    return blocks


def odt_to_text(path: Path) -> str:
    out = []
    for kind, value in _odf_blocks(path):
        if kind == "h":
            out.append(value[1])
        elif kind == "li":
            out.append("\u2022 " + value)
        elif kind == "table":
            out.extend("\t".join(r) for r in value)
            out.append("")
        else:
            out.append(value)
    return "\n".join(out).strip() + "\n"


def odt_to_html_body(path: Path) -> str:
    esc = html_lib.escape
    parts = []
    in_list = False
    for kind, value in _odf_blocks(path):
        if kind == "li":
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{esc(value)}</li>")
            continue
        if in_list:
            parts.append("</ul>")
            in_list = False
        if kind == "h":
            level = max(1, min(6, value[0]))
            parts.append(f"<h{level}>{esc(value[1])}</h{level}>")
        elif kind == "table":
            rows = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in value)
            parts.append(f"<table>{rows}</table>")
        elif value.strip():
            parts.append(f"<p>{esc(value)}</p>")
    if in_list:
        parts.append("</ul>")
    return "\n".join(parts)


def pptx_to_text(path: Path) -> str:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    try:
        prs = Presentation(str(path))
    except Exception as exc:
        raise ConversionError("The PowerPoint file could not be read.", fatal=True) from exc
    lines: list[str] = []

    def shape_text(shape):
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            for s in shape.shapes:
                shape_text(s)
            return
        if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            for para in shape.text_frame.paragraphs:
                text = "".join(r.text for r in para.runs).strip()
                if text:
                    lines.append(text)
        if getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                lines.append("\t".join(c.text.replace("\n", " ") for c in row.cells))

    for i, slide in enumerate(prs.slides, 1):
        lines.append(f"===== Slide {i} =====")
        for shape in slide.shapes:
            shape_text(shape)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip() if slide.notes_slide.notes_text_frame else ""
            if notes:
                lines.append(f"[Notes] {notes}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------------------
# writers for simple formats
# ---------------------------------------------------------------------------
def text_to_rtf(text: str) -> str:
    out = ["{\\rtf1\\ansi\\ansicpg1252\\deff0{\\fonttbl{\\f0\\fswiss Calibri;}}\\viewkind4\\uc1\\pard\\f0\\fs22 "]
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == "{":
            out.append("\\{")
        elif ch == "}":
            out.append("\\}")
        elif ch == "\n":
            out.append("\\par\n")
        elif ch == "\t":
            out.append("\\tab ")
        elif ch == "\r":
            continue
        elif code < 128:
            out.append(ch)
        elif code <= 0xFFFF:
            out.append(f"\\u{code if code < 32768 else code - 65536}?")
        else:
            code -= 0x10000
            hi, lo = 0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)
            out.append(f"\\u{hi - 65536}?\\u{lo - 65536}?")
    out.append("\n}")
    return "".join(out)


def text_to_docx(text: str, dst: Path) -> list[Path]:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    for line in text.split("\n"):
        p = doc.add_paragraph(line.rstrip("\r"))
        p.paragraph_format.space_after = Pt(0)
    doc.save(str(dst))
    return [dst]


def text_to_odt(text: str, dst: Path) -> list[Path]:
    from odf import teletype
    from odf.opendocument import OpenDocumentText
    from odf.text import P

    doc = OpenDocumentText()
    for line in text.split("\n"):
        p = P()
        teletype.addTextToElement(p, line.rstrip("\r"))
        doc.text.addElement(p)
    doc.save(str(dst))
    return [dst]


def _need_text(text: str, what: str = "document") -> str:
    if not text.strip():
        raise ConversionError(f"The {what} does not contain any text.", fatal=True)
    return text


class DocumentConverter(Converter):
    name = "Built-in"

    def edges(self):
        return [
            ("txt", "html", 1.0), ("txt", "md", 1.0), ("txt", "pdf", 1.5), ("txt", "docx", 1.5),
            ("txt", "rtf", 1.5), ("txt", "odt", 2.0),
            ("md", "html", 1.0), ("md", "pdf", 1.5), ("md", "docx", 2.0), ("md", "txt", 1.0),
            ("html", "pdf", 1.5), ("html", "docx", 2.0), ("html", "txt", 1.0), ("html", "md", 1.0),
            ("docx", "html", 1.0), ("docx", "txt", 1.0), ("docx", "md", 1.2), ("docx", "pdf", 4.0),
            ("rtf", "txt", 1.5),
            ("odt", "txt", 1.5), ("odt", "html", 2.5),
            ("pptx", "txt", 1.0),
        ]

    def convert(self, src, dst, src_fmt, dst_fmt, ctx):
        base_dir = (ctx.source_path or src).parent
        title = src.stem if src.stem != "file" else (ctx.source_path.stem if ctx.source_path else "")
        ctx.progress(0.05, "Reading")

        if src_fmt == "txt":
            text = read_text(src)
            if dst_fmt == "html":
                write_text(dst, html_document(text_to_html_body(text), title))
            elif dst_fmt == "md":
                write_text(dst, text)
            elif dst_fmt == "pdf":
                _need_text(text, "text file")
                return html_to_pdf(html_document(text_to_html_body(text), title), dst, ctx, None, title, monospace=True)
            elif dst_fmt == "docx":
                return text_to_docx(text, dst)
            elif dst_fmt == "rtf":
                write_text(dst, text_to_rtf(text))
            elif dst_fmt == "odt":
                return text_to_odt(text, dst)
            return [dst]

        if src_fmt == "md":
            text = read_text(src)
            if dst_fmt == "txt":
                write_text(dst, html_to_text(markdown_to_html_body(text, None)))
                return [dst]
            body = markdown_to_html_body(text, base_dir)
            doc_html = html_document(body, title)
            if dst_fmt == "html":
                write_text(dst, doc_html)
                return [dst]
            if dst_fmt == "pdf":
                return html_to_pdf(doc_html, dst, ctx, base_dir, title)
            if dst_fmt == "docx":
                return html_to_docx(doc_html, dst, ctx, base_dir, title)

        if src_fmt == "html":
            markup = read_html(src)
            if dst_fmt == "pdf":
                return html_to_pdf(markup, dst, ctx, base_dir, title)
            if dst_fmt == "docx":
                return html_to_docx(markup, dst, ctx, base_dir, title)
            if dst_fmt == "txt":
                write_text(dst, _need_text(html_to_text(markup), "web page"))
                return [dst]
            if dst_fmt == "md":
                write_text(dst, _need_text(html_to_markdown_text(markup, keep_images=True), "web page"))
                return [dst]

        if src_fmt == "docx":
            if dst_fmt == "txt":
                write_text(dst, _need_text(docx_to_text(src)))
                return [dst]
            body = docx_to_html_body(src)
            if dst_fmt == "html":
                write_text(dst, html_document(body, title))
                return [dst]
            if dst_fmt == "md":
                write_text(dst, _need_text(html_to_markdown_text(body, keep_images=False)))
                if "<img" in body:
                    ctx.warn("Pictures are not included in the Markdown output.")
                return [dst]
            if dst_fmt == "pdf":
                ctx.warn("Converted with the built-in engine; complex layouts may look different. "
                         "Microsoft Office or LibreOffice give the most faithful PDF.")
                return html_to_pdf(html_document(body, title), dst, ctx, None, title)

        if src_fmt == "rtf" and dst_fmt == "txt":
            write_text(dst, _need_text(rtf_to_text(src)))
            return [dst]
        if src_fmt == "odt":
            if dst_fmt == "txt":
                write_text(dst, _need_text(odt_to_text(src)))
                return [dst]
            if dst_fmt == "html":
                write_text(dst, html_document(odt_to_html_body(src), title))
                return [dst]
        if src_fmt == "pptx" and dst_fmt == "txt":
            write_text(dst, _need_text(pptx_to_text(src), "presentation"))
            return [dst]
        raise ConversionError(f"Unsupported document conversion {src_fmt} -> {dst_fmt}")
