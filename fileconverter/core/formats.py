"""Catalogue of every file format the tool knows about, plus format detection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    color: str


CATEGORIES: dict[str, Category] = {
    c.key: c
    for c in [
        Category("image", "Image", "#10B981"),
        Category("document", "Document", "#3B82F6"),
        Category("spreadsheet", "Spreadsheet", "#16A34A"),
        Category("presentation", "Presentation", "#F97316"),
        Category("ebook", "eBook", "#8B5CF6"),
        Category("data", "Data", "#6366F1"),
        Category("audio", "Audio", "#EC4899"),
        Category("video", "Video", "#F59E0B"),
        Category("archive", "Archive", "#78716C"),
        Category("font", "Font", "#0EA5E9"),
    ]
}


@dataclass(frozen=True)
class FileFormat:
    key: str                     # canonical id, e.g. "jpg" or "tar.gz"
    label: str                   # human readable name
    category: str                # key into CATEGORIES
    extensions: tuple[str, ...]  # lowercase, no dot; the first one is used for output files
    color: str | None = None     # optional badge colour override

    @property
    def ext(self) -> str:
        return self.extensions[0]

    @property
    def display(self) -> str:
        return self.key.upper()

    @property
    def badge_color(self) -> str:
        return self.color or CATEGORIES[self.category].color


_F = FileFormat
_FORMAT_LIST: list[FileFormat] = [
    # ---- images -------------------------------------------------------------
    _F("jpg", "JPEG Image", "image", ("jpg", "jpeg", "jpe", "jfif")),
    _F("png", "PNG Image", "image", ("png",)),
    _F("webp", "WebP Image", "image", ("webp",)),
    _F("gif", "GIF Image / Animation", "image", ("gif",)),
    _F("bmp", "Bitmap Image", "image", ("bmp", "dib")),
    _F("tiff", "TIFF Image", "image", ("tiff", "tif")),
    _F("ico", "Windows Icon", "image", ("ico",)),
    _F("heic", "HEIC / HEIF Image", "image", ("heic", "heif", "hif")),
    _F("avif", "AVIF Image", "image", ("avif",)),
    _F("svg", "SVG Vector Image", "image", ("svg",)),
    _F("tga", "Targa Image", "image", ("tga", "icb", "vda", "vst")),
    _F("ppm", "Netpbm Image", "image", ("ppm", "pgm", "pbm", "pnm")),
    _F("jp2", "JPEG 2000 Image", "image", ("jp2", "j2k", "jpx", "jpf", "j2c")),
    _F("psd", "Photoshop Image", "image", ("psd",)),
    _F("pcx", "PCX Image", "image", ("pcx",)),
    _F("emf", "Enhanced Metafile", "image", ("emf",)),
    _F("wmf", "Windows Metafile", "image", ("wmf",)),
    # ---- documents ----------------------------------------------------------
    _F("pdf", "PDF Document", "document", ("pdf",), color="#EF4444"),
    _F("docx", "Word Document", "document", ("docx",), color="#2563EB"),
    _F("doc", "Word 97-2003 Document", "document", ("doc",), color="#2563EB"),
    _F("odt", "OpenDocument Text", "document", ("odt",)),
    _F("rtf", "Rich Text Format", "document", ("rtf",)),
    _F("txt", "Plain Text", "document", ("txt", "text")),
    _F("md", "Markdown", "document", ("md", "markdown", "mdown", "mkd")),
    _F("html", "HTML Web Page", "document", ("html", "htm", "xhtml")),
    _F("xps", "XPS Document", "document", ("xps", "oxps")),
    # ---- spreadsheets -------------------------------------------------------
    _F("xlsx", "Excel Workbook", "spreadsheet", ("xlsx",)),
    _F("xlsm", "Excel Macro-Enabled Workbook", "spreadsheet", ("xlsm",)),
    _F("xlsb", "Excel Binary Workbook", "spreadsheet", ("xlsb",)),
    _F("xls", "Excel 97-2003 Workbook", "spreadsheet", ("xls",)),
    _F("ods", "OpenDocument Spreadsheet", "spreadsheet", ("ods",)),
    _F("csv", "Comma-Separated Values", "spreadsheet", ("csv",)),
    _F("tsv", "Tab-Separated Values", "spreadsheet", ("tsv", "tab")),
    # ---- presentations ------------------------------------------------------
    _F("pptx", "PowerPoint Presentation", "presentation", ("pptx",)),
    _F("ppt", "PowerPoint 97-2003 Presentation", "presentation", ("ppt",)),
    _F("ppsx", "PowerPoint Show", "presentation", ("ppsx", "pps")),
    _F("odp", "OpenDocument Presentation", "presentation", ("odp",)),
    # ---- ebooks -------------------------------------------------------------
    _F("epub", "EPUB eBook", "ebook", ("epub",)),
    _F("mobi", "Mobipocket eBook", "ebook", ("mobi", "prc")),
    _F("fb2", "FictionBook", "ebook", ("fb2",)),
    _F("cbz", "Comic Book Archive", "ebook", ("cbz",)),
    # ---- data ---------------------------------------------------------------
    _F("json", "JSON Data", "data", ("json",)),
    _F("xml", "XML Data", "data", ("xml",)),
    _F("yaml", "YAML Data", "data", ("yaml", "yml")),
    # ---- audio --------------------------------------------------------------
    _F("mp3", "MP3 Audio", "audio", ("mp3",)),
    _F("wav", "WAV Audio", "audio", ("wav", "wave")),
    _F("ogg", "Ogg Vorbis Audio", "audio", ("ogg", "oga")),
    _F("flac", "FLAC Lossless Audio", "audio", ("flac",)),
    _F("aac", "AAC Audio", "audio", ("aac",)),
    _F("m4a", "MPEG-4 Audio", "audio", ("m4a",)),
    _F("m4r", "iPhone Ringtone", "audio", ("m4r",)),
    _F("wma", "Windows Media Audio", "audio", ("wma",)),
    _F("opus", "Opus Audio", "audio", ("opus",)),
    _F("aiff", "AIFF Audio", "audio", ("aiff", "aif", "aifc")),
    _F("amr", "AMR Voice Audio", "audio", ("amr",)),
    _F("ac3", "Dolby Digital Audio", "audio", ("ac3",)),
    _F("ape", "Monkey's Audio", "audio", ("ape",)),
    _F("mka", "Matroska Audio", "audio", ("mka",)),
    # ---- video --------------------------------------------------------------
    _F("mp4", "MP4 Video", "video", ("mp4",)),
    _F("mkv", "Matroska Video", "video", ("mkv",)),
    _F("avi", "AVI Video", "video", ("avi",)),
    _F("mov", "QuickTime Video", "video", ("mov", "qt")),
    _F("webm", "WebM Video", "video", ("webm",)),
    _F("wmv", "Windows Media Video", "video", ("wmv", "asf")),
    _F("flv", "Flash Video", "video", ("flv",)),
    _F("m4v", "iTunes Video", "video", ("m4v",)),
    _F("mpeg", "MPEG Video", "video", ("mpeg", "mpg", "mpe", "m1v", "m2v")),
    _F("3gp", "3GPP Mobile Video", "video", ("3gp", "3g2")),
    _F("ts", "MPEG Transport Stream", "video", ("ts", "mts", "m2ts")),
    _F("ogv", "Ogg Video", "video", ("ogv",)),
    _F("vob", "DVD Video Object", "video", ("vob",)),
    # ---- archives -----------------------------------------------------------
    _F("zip", "ZIP Archive", "archive", ("zip",)),
    _F("7z", "7-Zip Archive", "archive", ("7z",)),
    _F("tar", "TAR Archive", "archive", ("tar",)),
    _F("tar.gz", "TAR.GZ Archive", "archive", ("tar.gz", "tgz")),
    _F("tar.bz2", "TAR.BZ2 Archive", "archive", ("tar.bz2", "tbz2", "tbz")),
    _F("tar.xz", "TAR.XZ Archive", "archive", ("tar.xz", "txz")),
    # ---- fonts --------------------------------------------------------------
    _F("ttf", "TrueType Font", "font", ("ttf",)),
    _F("otf", "OpenType Font", "font", ("otf",)),
    _F("woff", "Web Font (WOFF)", "font", ("woff",)),
    _F("woff2", "Web Font (WOFF2)", "font", ("woff2",)),
]

FORMATS: dict[str, FileFormat] = {f.key: f for f in _FORMAT_LIST}

_EXT_TO_KEY: dict[str, str] = {}
for _fmt in _FORMAT_LIST:
    for _ext in _fmt.extensions:
        _EXT_TO_KEY.setdefault(_ext, _fmt.key)

# Multi-part extensions must be tested before single ones (".tar.gz" before ".gz").
_MULTI_EXTS = sorted((e for e in _EXT_TO_KEY if "." in e), key=len, reverse=True)


def get_format(key: str) -> FileFormat:
    return FORMATS[key]


def format_from_extension(ext: str) -> str | None:
    ext = ext.lower().lstrip(".")
    return _EXT_TO_KEY.get(ext)


def split_name(path: str | Path) -> tuple[str, str]:
    """Split a file name into (stem, extension) honouring multi-part extensions like .tar.gz."""
    name = Path(path).name
    lower = name.lower()
    for ext in _MULTI_EXTS:
        if lower.endswith("." + ext) and len(name) > len(ext) + 1:
            return name[: -(len(ext) + 1)], ext
    p = Path(name)
    if p.suffix and p.stem:
        return p.stem, p.suffix[1:].lower()
    return name, ""


def detect_format(path: str | Path) -> str | None:
    """Return the format key for a file, using its extension and falling back to content sniffing."""
    _stem, ext = split_name(path)
    key = _EXT_TO_KEY.get(ext) if ext else None
    if key:
        return key
    try:
        return sniff_format(Path(path))
    except OSError:
        return None


def sniff_format(path: Path) -> str | None:
    """Guess a format from magic bytes (used for files without a known extension)."""
    with open(path, "rb") as fh:
        head = fh.read(4096)
    if not head:
        return None
    h = head
    if h.startswith(b"%PDF"):
        return "pdf"
    if h.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if h.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if h.startswith(b"BM"):
        return "bmp"
    if h[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if h.startswith(b"8BPS"):
        return "psd"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return "webp"
    if h[:4] == b"RIFF" and h[8:12] == b"WAVE":
        return "wav"
    if h[:4] == b"RIFF" and h[8:12] == b"AVI ":
        return "avi"
    if h[4:8] == b"ftyp":
        brand = h[8:12]
        if brand in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"):
            return "heic"
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand in (b"M4A ", b"M4B "):
            return "m4a"
        if brand.startswith(b"qt"):
            return "mov"
        if brand.startswith(b"3g"):
            return "3gp"
        return "mp4"
    if h.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm" if b"webm" in h[:64] else "mkv"
    if h.startswith(b"fLaC"):
        return "flac"
    if h.startswith(b"OggS"):
        if b"OpusHead" in h:
            return "opus"
        if b"theora" in h:
            return "ogv"
        return "ogg"
    if h.startswith(b"ID3") or (len(h) > 1 and h[0] == 0xFF and (h[1] & 0xE0) == 0xE0 and (h[1] & 0x06) != 0):
        return "mp3"
    if h.startswith(b"FORM") and h[8:12] in (b"AIFF", b"AIFC"):
        return "aiff"
    if h.startswith(b"#!AMR"):
        return "amr"
    if h.startswith(b"0&\xb2u\x8ef\xcf\x11"):
        return "wmv"
    if h.startswith(b"FLV"):
        return "flv"
    if h.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    if h.startswith(b"\x1f\x8b"):
        return "tar.gz"
    if h.startswith(b"BZh"):
        return "tar.bz2"
    if h.startswith(b"\xfd7zXZ\x00"):
        return "tar.xz"
    if len(head) >= 262 and head[257:262] == b"ustar":
        return "tar"
    if h.startswith(b"wOFF"):
        return "woff"
    if h.startswith(b"wOF2"):
        return "woff2"
    if h.startswith(b"OTTO"):
        return "otf"
    if h.startswith(b"\x00\x01\x00\x00") or h.startswith(b"true"):
        return "ttf"
    if h.startswith(b"{\\rtf"):
        return "rtf"
    if h.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return None  # legacy Office (doc/xls/ppt) – cannot tell which without an extension
    if h.startswith(b"PK\x03\x04"):
        return _sniff_zip(path)
    text = h.lstrip(b"\xef\xbb\xbf").lstrip()
    lower = text[:512].lower()
    if lower.startswith(b"<svg") or (lower.startswith(b"<?xml") and b"<svg" in lower):
        return "svg"
    if lower.startswith(b"<!doctype html") or lower.startswith(b"<html"):
        return "html"
    if lower.startswith(b"<?xml"):
        return "xml"
    if text[:1] in (b"{", b"["):
        return "json"
    return None


def _sniff_zip(path: Path) -> str:
    import zipfile

    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            if "mimetype" in names:
                mt = zf.read("mimetype").decode("ascii", "ignore").strip()
                if mt == "application/epub+zip":
                    return "epub"
                if mt.endswith("opendocument.text"):
                    return "odt"
                if mt.endswith("opendocument.spreadsheet"):
                    return "ods"
                if mt.endswith("opendocument.presentation"):
                    return "odp"
            if "word/document.xml" in names:
                return "docx"
            if "xl/workbook.xml" in names:
                return "xlsx"
            if "ppt/presentation.xml" in names:
                return "pptx"
    except (zipfile.BadZipFile, OSError):
        pass
    return "zip"


def human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"
