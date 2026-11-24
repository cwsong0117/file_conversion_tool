"""Generate one realistic sample file per supported input format (used by the conversion tests).

Usage:  python tests/make_samples.py <output-dir>
"""

from __future__ import annotations

import ctypes
import io
import json
import shutil
import struct
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

TEXT = "Hello, world! Ünïcödé text — 你好 — ¡Hola! 1 < 2 & 3 > 2."


def picture(size=(320, 200), alpha=False) -> Image.Image:
    w, h = size
    im = Image.new("RGBA" if alpha else "RGB", size, (255, 255, 255, 0) if alpha else (255, 255, 255))
    d = ImageDraw.Draw(im)
    for x in range(w):
        d.line([(x, 0), (x, h // 3)], fill=(int(255 * x / w), 80, 200, 255))
    d.rectangle([20, h // 2, w // 2, h - 20], fill=(30, 160, 90, 255), outline=(0, 0, 0, 255), width=3)
    d.ellipse([w // 2 + 10, h // 2 - 20, w - 20, h - 10], fill=(240, 180, 20, 200 if alpha else 255))
    d.text((24, h // 3 + 8), "Sample", fill=(0, 0, 0, 255))
    return im


# ---------------------------------------------------------------------------
def make_images(out: Path) -> None:
    import pillow_heif

    pillow_heif.register_heif_opener()
    base = picture()
    rgba = picture(alpha=True)
    exif = Image.Exif()
    exif[0x0112] = 6  # rotated 90° (phone photo)
    base.save(out / "sample.jpg", quality=90, exif=exif, dpi=(150, 150))
    rgba.save(out / "sample.png")
    rgba.save(out / "sample.webp", quality=90)
    frames = [picture().rotate(a) for a in (0, 15, 30)]
    frames[0].save(out / "sample.gif", save_all=True, append_images=frames[1:], duration=200, loop=0)
    base.save(out / "sample.bmp")
    base.save(out / "sample.tiff", save_all=True, append_images=[picture().rotate(180)], compression="tiff_lzw")
    rgba.save(out / "sample.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    base.save(out / "sample.heic", quality=80)
    base.save(out / "sample.avif", quality=70)
    base.save(out / "sample.tga")
    base.save(out / "sample.ppm")
    base.save(out / "sample.jp2")
    base.save(out / "sample.pcx")
    write_psd(out / "sample.psd", base)
    (out / "sample.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120">'
        '<rect width="200" height="120" fill="#eef"/><circle cx="60" cy="60" r="40" fill="#e44"/>'
        '<text x="110" y="65" font-size="20" fill="#222">SVG</text></svg>',
        encoding="utf-8",
    )
    if sys.platform == "win32":
        write_metafiles(out)


def write_psd(path: Path, im: Image.Image) -> None:
    """Minimal flattened RGB Photoshop file."""
    w, h = im.size
    r, g, b = im.convert("RGB").split()
    data = bytearray()
    data += b"8BPS" + struct.pack(">H", 1) + b"\0" * 6 + struct.pack(">HIIHH", 3, h, w, 8, 3)
    data += struct.pack(">I", 0) + struct.pack(">I", 0) + struct.pack(">I", 0)
    data += struct.pack(">H", 0)  # raw image data
    for ch in (r, g, b):
        data += ch.tobytes()
    path.write_bytes(bytes(data))


def write_metafiles(out: Path) -> None:
    gdi32 = ctypes.windll.gdi32
    gdi32.CreateEnhMetaFileW.restype = ctypes.c_void_p
    gdi32.CreateEnhMetaFileW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_wchar_p]
    gdi32.CloseEnhMetaFile.restype = ctypes.c_void_p
    gdi32.CloseEnhMetaFile.argtypes = [ctypes.c_void_p]
    gdi32.DeleteEnhMetaFile.argtypes = [ctypes.c_void_p]
    gdi32.Rectangle.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 4
    gdi32.Ellipse.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 4
    hdc = gdi32.CreateEnhMetaFileW(None, str(out / "sample.emf"), None, None)
    gdi32.Rectangle(hdc, 10, 10, 300, 200)
    gdi32.Ellipse(hdc, 40, 40, 200, 160)
    gdi32.DeleteEnhMetaFile(gdi32.CloseEnhMetaFile(hdc))

    gdi32.CreateMetaFileW.restype = ctypes.c_void_p
    gdi32.CreateMetaFileW.argtypes = [ctypes.c_wchar_p]
    gdi32.CloseMetaFile.restype = ctypes.c_void_p
    gdi32.CloseMetaFile.argtypes = [ctypes.c_void_p]
    gdi32.DeleteMetaFile.argtypes = [ctypes.c_void_p]
    raw = out / "raw.wmf"
    hdc = gdi32.CreateMetaFileW(str(raw))
    gdi32.Rectangle(hdc, 10, 10, 300, 200)
    gdi32.Ellipse(hdc, 40, 40, 200, 160)
    gdi32.DeleteMetaFile(gdi32.CloseMetaFile(hdc))
    body = raw.read_bytes()
    raw.unlink()
    header = struct.pack("<IHhhhhHI", 0x9AC6CDD7, 0, 0, 0, 320, 220, 96, 0)
    words = struct.unpack("<10H", header[:20])
    checksum = 0
    for w in words:
        checksum ^= w
    (out / "sample.wmf").write_bytes(header + struct.pack("<H", checksum) + body)


# ---------------------------------------------------------------------------
def make_text_docs(out: Path) -> None:
    (out / "sample.txt").write_text(f"Sample text file\n\n{TEXT}\nSecond line\twith tab.\n\nLast paragraph.\n", encoding="utf-8")
    picture((120, 80)).save(out / "md_image.png")
    (out / "sample.md").write_text(
        "# Markdown Sample\n\nSome **bold**, *italic* and `code`. " + TEXT + "\n\n"
        "## List\n\n- one\n- two\n  - nested\n\n1. first\n2. second\n\n"
        "| Name | Qty |\n|------|-----|\n| Apple | 3 |\n| Pear | 007 |\n\n"
        "```python\nprint('hi')\n```\n\n![picture](md_image.png)\n\n> A quote.\n\n[A link](https://example.com)\n",
        encoding="utf-8",
    )
    buf = io.BytesIO()
    picture((100, 60)).save(buf, "PNG")
    import base64

    uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    (out / "sample.html").write_text(
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>HTML Sample</title>"
        "<style>td{border:1px solid #999}</style></head><body>"
        f"<h1>HTML Sample</h1><p>Paragraph with <b>bold</b> and <i>italic</i>. {TEXT}</p>"
        "<h2>Table</h2><table><tr><th>City</th><th>Population</th></tr><tr><td>Paris</td><td>2100000</td></tr>"
        "<tr><td>Rome</td><td>2800000</td></tr></table>"
        f"<h2>Images</h2><p><img src='{uri}' alt='inline'> <img src='md_image.png' alt='file'></p>"
        "<ul><li>alpha</li><li>beta</li></ul><pre>pre  formatted\n  text</pre>"
        "<p><a href='https://example.com'>link</a></p></body></html>",
        encoding="utf-8",
    )


def make_docx(out: Path) -> None:
    from docx import Document
    from docx.shared import Inches

    doc = Document()
    doc.core_properties.title = "Word Sample"
    doc.add_heading("Word Sample Document", 0)
    doc.add_heading("Introduction", level=1)
    p = doc.add_paragraph("This paragraph has ")
    p.add_run("bold").bold = True
    p.add_run(" and ")
    p.add_run("italic").italic = True
    p.add_run(" text. " + TEXT)
    doc.add_paragraph("First bullet", style="List Bullet")
    doc.add_paragraph("Second bullet", style="List Bullet")
    doc.add_heading("Data table", level=1)
    table = doc.add_table(rows=3, cols=3)
    table.style = "Table Grid"
    for r, row in enumerate([("Product", "Price", "Qty"), ("Apple", "1.20", "10"), ("Banana", "0.50", "25")]):
        for c, val in enumerate(row):
            table.cell(r, c).text = val
    buf = io.BytesIO()
    picture().save(buf, "PNG")
    buf.seek(0)
    doc.add_paragraph()
    doc.add_picture(buf, width=Inches(3))
    doc.add_page_break()
    doc.add_heading("Second page", level=1)
    doc.add_paragraph("Content on the second page.")
    doc.save(str(out / "sample.docx"))


def make_spreadsheets(out: Path) -> None:
    import datetime as dt

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Date", "Product", "Units", "Price", "Code", "Total"])
    for i in range(1, 11):
        ws.append([dt.date(2024, 1, i), f"Item {i} ü", i * 3, round(1.25 * i, 2), f"00{i}", None])
        ws.cell(row=i + 1, column=6, value=f"=C{i + 1}*D{i + 1}")
    ws2 = wb.create_sheet("Notes")
    ws2.append(["Key", "Value"])
    ws2.append(["Author", "Tester"])
    ws2.append(["Flag", True])
    wb.save(str(out / "sample.xlsx"))
    (out / "sample.csv").write_text(
        'Name,Age,City,Note\nAlice,30,"New York, NY","Says ""hi"""\nBob,25,Zürich,007\nChloé,41,東京,\n', encoding="utf-8"
    )
    (out / "sample.tsv").write_text("id\tvalue\tlabel\n1\t3.14\tpi\n2\t2.72\te\n", encoding="utf-8")


def make_presentation(out: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Presentation Sample"
    s.placeholders[1].text = "Subtitle " + TEXT
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Bullet slide"
    s.placeholders[1].text = "Point one\nPoint two"
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Table slide"
    rows = s.shapes.add_table(3, 2, Inches(1), Inches(2), Inches(6), Inches(1.5)).table
    for r, (a, b) in enumerate([("A", "B"), ("1", "2"), ("3", "4")]):
        rows.cell(r, 0).text, rows.cell(r, 1).text = a, b
    prs.save(str(out / "sample.pptx"))


def make_ebooks(out: Path) -> None:
    import warnings

    warnings.simplefilter("ignore")
    from ebooklib import epub

    book = epub.EpubBook()
    book.set_identifier("sample-id-123")
    book.set_title("EPUB Sample")
    book.set_language("en")
    book.add_author("Test Author")
    buf = io.BytesIO()
    picture((200, 120)).save(buf, "PNG")
    img = epub.EpubItem(uid="img1", file_name="images/pic.png", media_type="image/png", content=buf.getvalue())
    book.add_item(img)
    c1 = epub.EpubHtml(title="Chapter One", file_name="c1.xhtml", lang="en")
    c1.content = f"<h1>Chapter One</h1><p>{TEXT}</p><p><img src='images/pic.png' alt='pic'/></p>"
    c2 = epub.EpubHtml(title="Chapter Two", file_name="c2.xhtml", lang="en")
    c2.content = "<h1>Chapter Two</h1><p>The second chapter.</p><ul><li>x</li><li>y</li></ul>"
    for c in (c1, c2):
        book.add_item(c)
    book.toc = [c1, c2]
    book.spine = ["nav", c1, c2]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    epub.write_epub(str(out / "sample.epub"), book)

    (out / "sample.fb2").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
        "<description><title-info><genre>prose</genre><author><first-name>Test</first-name><last-name>Author</last-name></author>"
        "<book-title>FB2 Sample</book-title><lang>en</lang></title-info></description>"
        "<body><section><title><p>Chapter 1</p></title><p>" + TEXT.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") +
        "</p></section><section><title><p>Chapter 2</p></title><p>More text.</p></section></body></FictionBook>",
        encoding="utf-8",
    )
    with zipfile.ZipFile(out / "sample.cbz", "w") as zf:
        for i in range(2):
            b = io.BytesIO()
            picture((300, 420)).rotate(i * 10).save(b, "JPEG")
            zf.writestr(f"page{i + 1:02d}.jpg", b.getvalue())


def make_data(out: Path) -> None:
    records = [
        {"id": 1, "name": "Alice", "tags": ["a", "b"], "address": {"city": "Paris", "zip": "75001"}, "active": True},
        {"id": 2, "name": "Bob", "tags": [], "address": {"city": "Berlin", "zip": "10115"}, "active": False, "score": 9.5},
    ]
    (out / "sample.json").write_text(json.dumps({"users": records}, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "sample.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<catalog>\n'
        '  <book id="bk101"><author>Gambardella</author><title>XML Guide</title><price>44.95</price></book>\n'
        '  <book id="bk102"><author>Ralls, Kim</author><title>Midnight Rain</title><price>5.95</price></book>\n'
        "</catalog>\n",
        encoding="utf-8",
    )
    (out / "sample.yaml").write_text(
        "server:\n  host: example.com\n  port: 8080\nusers:\n  - name: Alice\n    role: admin\n  - name: Bob\n    role: user\n",
        encoding="utf-8",
    )


def make_media(out: Path) -> None:
    from fileconverter.converters.media import ffmpeg_exe

    ff = ffmpeg_exe()

    def run(args):
        subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y"] + args, check=True)

    tone = ["-f", "lavfi", "-i", "sine=frequency=440:duration=2:sample_rate=44100"]
    audio = {
        "mp3": ["-c:a", "libmp3lame", "-b:a", "128k"], "wav": ["-c:a", "pcm_s16le"], "ogg": ["-c:a", "libvorbis"],
        "flac": ["-c:a", "flac"], "aac": ["-c:a", "aac", "-f", "adts"], "m4a": ["-c:a", "aac"], "m4r": ["-c:a", "aac", "-f", "ipod"],
        "wma": ["-c:a", "wmav2"], "opus": ["-c:a", "libopus"], "aiff": ["-c:a", "pcm_s16be"],
        "amr": ["-c:a", "libopencore_amrnb", "-ar", "8000", "-ac", "1", "-b:a", "12.2k"], "ac3": ["-c:a", "ac3"],
        "mka": ["-c:a", "flac", "-f", "matroska"],
    }
    for ext, args in audio.items():
        run(tone + args + [str(out / f"sample.{ext}")])
    av = ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=2", "-f", "lavfi", "-i", "sine=frequency=660:duration=2", "-shortest"]
    video = {
        "mp4": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"],
        "mkv": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "libvorbis"],
        "avi": ["-c:v", "mpeg4", "-c:a", "libmp3lame"],
        "mov": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"],
        "webm": ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "40", "-deadline", "realtime", "-c:a", "libopus"],
        "wmv": ["-c:v", "wmv2", "-c:a", "wmav2"],
        "flv": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"],
        "m4v": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-f", "mp4"],
        "mpeg": ["-c:v", "mpeg2video", "-c:a", "mp2", "-f", "mpeg"],
        "3gp": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100"],
        "ts": ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-f", "mpegts"],
        "ogv": ["-c:v", "libtheora", "-c:a", "libvorbis", "-f", "ogg"],
        "vob": ["-c:v", "mpeg2video", "-c:a", "mp2", "-f", "vob"],
    }
    for ext, args in video.items():
        run(av + args + [str(out / f"sample.{ext}")])


def make_archives(out: Path) -> None:
    src = out / "_archive_src"
    (src / "folder").mkdir(parents=True, exist_ok=True)
    (src / "readme.txt").write_text("archive readme ü", encoding="utf-8")
    (src / "folder" / "data.json").write_text('{"a": 1}', encoding="utf-8")
    picture((64, 64)).save(src / "folder" / "img.png")
    with zipfile.ZipFile(out / "sample.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(src.rglob("*")):
            zf.write(p, p.relative_to(src).as_posix())
    for name, mode in (("sample.tar", "w"), ("sample.tar.gz", "w:gz"), ("sample.tar.bz2", "w:bz2"), ("sample.tar.xz", "w:xz")):
        with tarfile.open(out / name, mode) as tf:
            for child in sorted(src.iterdir()):
                tf.add(child, arcname=child.name)
    import py7zr

    with py7zr.SevenZipFile(out / "sample.7z", "w") as z:
        for child in sorted(src.iterdir()):
            z.writeall(child, child.name)
    shutil.rmtree(src)


def make_fonts(out: Path) -> None:
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    names = {"familyName": "Sample Font", "styleName": "Regular", "uniqueFontIdentifier": "SampleFont-1",
             "fullName": "Sample Font Regular", "psName": "SampleFont-Regular", "version": "Version 1.0"}
    order = [".notdef", "space", "A", "B"]
    cmap = {32: "space", 65: "A", 66: "B"}
    metrics = {g: (600, 50) for g in order}

    def draw(pen, name):
        if name == "space":
            return
        pen.moveTo((50, 0))
        pen.lineTo((300, 700))
        pen.lineTo((550, 0))
        pen.closePath()
        if name == "B":
            pen.moveTo((100, 100))
            pen.qCurveTo((300, 400), (500, 100)) if hasattr(pen, "qCurveTo") else pen.lineTo((500, 100))
            pen.lineTo((100, 100))
            pen.closePath()

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    glyphs = {}
    for g in order:
        pen = TTGlyphPen(None)
        draw(pen, g)
        glyphs[g] = pen.glyph()
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable(names)
    fb.setupOS2(sTypoAscender=800, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.save(str(out / "sample.ttf"))

    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    charstrings = {}
    for g in order:
        pen = T2CharStringPen(600, None)
        draw(pen, g)
        charstrings[g] = pen.getCharString()
    fb.setupCFF("SampleFont-Regular", {"FullName": "Sample Font Regular"}, charstrings, {})
    lsb = {g: 50 for g in order}
    fb.setupHorizontalMetrics({g: (600, lsb[g]) for g in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable(names)
    fb.setupOS2(sTypoAscender=800, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.save(str(out / "sample.otf"))

    from fontTools.ttLib import TTFont

    for flavor in ("woff", "woff2"):
        f = TTFont(str(out / "sample.ttf"))
        f.flavor = flavor
        f.save(str(out / f"sample.{flavor}"))


# ---------------------------------------------------------------------------
def make_office(out: Path) -> list[str]:
    """Use Microsoft Office (if installed) for formats only Office can create."""
    made = []
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return made
    pythoncom.CoInitialize()
    try:
        try:
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0
            doc = word.Documents.Open(str(out / "sample.docx"), ReadOnly=True)
            for ext, fmt in (("doc", 0), ("rtf", 6), ("odt", 23), ("xps", 18)):
                doc.SaveAs2(str(out / f"sample.{ext}"), FileFormat=fmt)
                made.append(ext)
            doc.ExportAsFixedFormat(str(out / "sample.pdf"), 17)
            made.append("pdf")
            doc.Close(0)
            word.Quit(0)
        except Exception as exc:
            print("Word sample generation failed:", exc)
        try:
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.Visible = False
            excel.DisplayAlerts = False
            wb = excel.Workbooks.Open(str(out / "sample.xlsx"), ReadOnly=True)
            for ext, fmt in (("xls", 56), ("xlsm", 52), ("xlsb", 50), ("ods", 60)):
                wb.SaveAs(str(out / f"sample.{ext}"), FileFormat=fmt)
                made.append(ext)
            wb.Close(False)
            excel.Quit()
        except Exception as exc:
            print("Excel sample generation failed:", exc)
        try:
            ppt = win32com.client.DispatchEx("PowerPoint.Application")
            pres = ppt.Presentations.Open(str(out / "sample.pptx"), ReadOnly=True, WithWindow=False)
            for ext, fmt in (("ppt", 1), ("ppsx", 28), ("odp", 35)):
                pres.SaveAs(str(out / f"sample.{ext}"), fmt)
                made.append(ext)
            pres.Close()
            if ppt.Presentations.Count == 0:
                ppt.Quit()
        except Exception as exc:
            print("PowerPoint sample generation failed:", exc)
    finally:
        pythoncom.CoUninitialize()
    return made


def make_fallbacks(out: Path) -> None:
    """Pure-Python fallbacks for samples normally produced by Office."""
    from fileconverter.converters.document import text_to_odt, text_to_rtf

    if not (out / "sample.rtf").exists():
        (out / "sample.rtf").write_text(text_to_rtf("RTF sample\n" + TEXT), encoding="ascii")
    if not (out / "sample.odt").exists():
        text_to_odt("ODT sample\n" + TEXT, out / "sample.odt")
    if not (out / "sample.pdf").exists():
        import pymupdf

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "PDF Sample", fontsize=24)
        page.insert_text((72, 110), "Body text of the sample PDF.", fontsize=11)
        doc.save(str(out / "sample.pdf"))


def main(out_dir: str) -> None:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    steps = [make_images, make_text_docs, make_docx, make_spreadsheets, make_presentation, make_ebooks, make_data, make_media, make_archives, make_fonts]
    for step in steps:
        step(out)
        print("done:", step.__name__)
    print("office samples:", make_office(out))
    make_fallbacks(out)
    print("samples:", len([p for p in out.iterdir() if p.name.startswith("sample")]))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "tests" / "samples"))
