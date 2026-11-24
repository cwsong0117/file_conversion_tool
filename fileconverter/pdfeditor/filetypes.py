"""File types of the PDF Editor: what it opens and what it can export to.

Everything comes from the converter engine, so a type is only offered when this PC can really handle
it (for example "Word 97-2003" only appears when Microsoft Word is installed). No Qt in here, so
the logic can be tested on its own.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..core.options import Options
from ..core.paths import safe_filename, unique_path

log = logging.getLogger("fileconverter")

# ---------------------------------------------------------------------------------------------- opening
OPEN_GROUPS = (
    ("document", "Word, text and web documents"),
    ("spreadsheet", "Excel spreadsheets and CSV files"),
    ("presentation", "PowerPoint presentations"),
    ("image", "Pictures"),
    ("ebook", "E-books and comics"),
    ("data", "Data files (JSON, XML, YAML)"),
)


@lru_cache(maxsize=1)
def openable_extensions() -> dict[str, list[str]]:
    """Category -> file extensions that the editor can open (PDF itself, plus everything that converts to PDF)."""
    from ..core import engine
    from ..core.formats import FORMATS

    found: dict[str, list[str]] = {}
    for key, fmt in FORMATS.items():
        if key == "pdf" or "pdf" in engine.outputs_for(key):
            found.setdefault("pdf" if key == "pdf" else fmt.category, []).extend(fmt.extensions)
    return found


def _pattern(extensions) -> str:
    return " ".join(f"*.{e}" for e in extensions)


def open_filter() -> str:
    """The "Files of type" list of the Open dialog."""
    found = openable_extensions()
    everything = ["pdf"] + [e for cat, _label in OPEN_GROUPS for e in found.get(cat, [])]
    parts = [f"All supported files ({_pattern(everything)})", "PDF files (*.pdf)"]
    for cat, label in OPEN_GROUPS:
        if found.get(cat):
            parts.append(f"{label} ({_pattern(found[cat])})")
    parts.append("All files (*.*)")
    return ";;".join(parts)


# ---------------------------------------------------------------------------------------------- exporting
@dataclass(frozen=True)
class ExportFormat:
    key: str        # converter format key, e.g. "docx"
    group: str      # menu group
    label: str      # "Word document"
    hint: str       # one sentence about what the result looks like

    @property
    def ext(self) -> str:
        from ..core.formats import FORMATS

        return FORMATS[self.key].ext

    @property
    def extensions(self) -> tuple[str, ...]:
        from ..core.formats import FORMATS

        return FORMATS[self.key].extensions

    @property
    def is_picture(self) -> bool:
        return self.group == "Pictures"

    @property
    def uses_dpi(self) -> bool:
        return self.is_picture and self.key != "svg"

    @property
    def title(self) -> str:
        return f"{self.label} (.{self.ext})"


GROUPS = ("Documents", "Spreadsheets", "Presentations", "Pictures")

_INFO = {
    "docx": ("Documents", "Word document", "An editable Word file: text, pictures and tables are rebuilt from the page layout."),
    "doc": ("Documents", "Word 97-2003 document", "The older Word format (made by Microsoft Word on this PC)."),
    "odt": ("Documents", "OpenDocument text", "For LibreOffice and OpenOffice."),
    "rtf": ("Documents", "Rich Text document", "Opens in Word, WordPad and most other text programs."),
    "txt": ("Documents", "Plain text", "Only the text, page after page."),
    "html": ("Documents", "Web page", "A web page with the text and pictures of the document."),
    "md": ("Documents", "Markdown", "Text with simple formatting marks, for notes and websites."),
    "epub": ("Documents", "E-book", "A reflowable e-book for phones and readers."),
    "xps": ("Documents", "XPS document", "A fixed-layout document, similar to PDF."),
    "xlsx": ("Spreadsheets", "Excel workbook", "Tables found on the pages become Excel sheets (without tables, each text line becomes a row)."),
    "csv": ("Spreadsheets", "CSV (comma-separated values)", "Tables as plain .csv files that Excel and databases can import."),
    "pptx": ("Presentations", "PowerPoint presentation", "One slide per page, each page placed on its slide as a picture."),
    "png": ("Pictures", "PNG pictures", "One sharp picture per page."),
    "jpg": ("Pictures", "JPEG pictures", "One picture per page, small files."),
    "tiff": ("Pictures", "TIFF pictures", "One picture per page, for printing and archives."),
    "webp": ("Pictures", "WebP pictures", "One picture per page, very small files."),
    "gif": ("Pictures", "GIF pictures", "One picture per page."),
    "bmp": ("Pictures", "BMP pictures", "One uncompressed picture per page."),
    "heic": ("Pictures", "HEIC pictures", "One picture per page, in the iPhone picture format."),
    "avif": ("Pictures", "AVIF pictures", "One picture per page, very small files."),
    "svg": ("Pictures", "SVG drawings", "One scalable drawing per page."),
}


@lru_cache(maxsize=1)
def export_formats() -> tuple[ExportFormat, ...]:
    """The types the edited PDF can be exported to on this PC, in menu order."""
    from ..core import engine

    available = set(engine.outputs_for("pdf"))
    return tuple(ExportFormat(key, *_INFO[key]) for key in _INFO if key in available)


def format_by_key(key: str | None) -> ExportFormat | None:
    for fmt in export_formats():
        if fmt.key == key:
            return fmt
    return None


def file_filter(fmt: ExportFormat) -> str:
    """Save dialog entry, e.g. ``Word document (*.docx)``."""
    return f"{fmt.label} (*.{fmt.ext})"


def format_for_path(path: str | Path, chosen_filter: str = "") -> ExportFormat | None:
    """Which export type a save dialog answer asks for (``None`` = PDF).

    An extension the user typed for another type (``report.docx``) wins. Otherwise the selected "Save as type"
    decides, so choosing Word in the list works even when the name box still ends in ``.pdf``.
    """
    ext = Path(str(path)).suffix.lower().lstrip(".")
    for fmt in export_formats():
        if ext and ext in fmt.extensions:
            return fmt
    for fmt in export_formats():
        if chosen_filter and file_filter(fmt) == chosen_filter:
            return fmt
    return None


def with_extension(path: str | Path, fmt: ExportFormat) -> Path:
    """Give the file the type's extension (a leftover ``.pdf`` is replaced; a name that already fits is kept)."""
    p = Path(str(path))
    suffix = p.suffix.lower().lstrip(".")
    if suffix in fmt.extensions:
        return p
    if suffix == "pdf":
        p = p.with_suffix("")
    return p.with_name(p.name + "." + fmt.ext)


_SINGLE_PAGE = re.compile(r"^\d+$")
_PAGE_SPAN = re.compile(r"^(\d*)\s*-\s*(\d*)$")


def clean_page_range(text: str, page_count: int) -> str | None:
    """Normalise "1-3, 5" to "1-3,5". Empty text means every page. ``None`` when the text is not a usable range."""
    text = (text or "").strip()
    if not text:
        return ""
    cleaned: list[str] = []
    for part in text.split(","):
        part = part.strip()
        if _SINGLE_PAGE.match(part):
            first = last = int(part)
        else:
            m = _PAGE_SPAN.match(part)
            if not m or not (m.group(1) or m.group(2)):
                return None
            first = int(m.group(1)) if m.group(1) else 1
            last = int(m.group(2)) if m.group(2) else page_count
        if first < 1 or last < first or first > page_count:
            return None
        last = min(last, page_count)
        cleaned.append(str(first) if first == last else f"{first}-{last}")
    return ",".join(cleaned)


def export_options(*, pages: str = "", dpi: int = 150, delimiter: str = ",", all_tables: bool = True) -> Options:
    """Conversion settings for one export (everything else keeps the converter defaults)."""
    opts = Options(pdf_page_range=pages, pdf_render_dpi=dpi, csv_delimiter=delimiter,
                   sheets_mode="all" if all_tables else "first", overwrite=False)
    opts.validate()
    return opts


@dataclass
class ExportResult:
    outputs: list[Path]
    warnings: list[str]

    @property
    def location(self) -> Path:
        """The file (one output) or the folder (several pictures / tables) to show the user."""
        return self.outputs[0] if len(self.outputs) == 1 else self.outputs[0].parent


def _place(src: Path, dst: Path) -> None:
    """Copy ``src`` to ``dst`` so that an existing ``dst`` is only replaced once the new file is complete."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    try:
        shutil.copy2(src, part)
        os.replace(part, dst)
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise


def run_export(pdf_bytes: bytes, dest: Path, fmt_key: str, options: Options, progress=None,
               cancel_event: threading.Event | None = None) -> ExportResult:
    """Convert a PDF (given as bytes) to another type and put the result at ``dest``.

    One output file goes exactly to ``dest`` (replacing a file there). Several outputs (a picture per
    page, one CSV per table) go to a new folder next to ``dest`` named after it, so nothing is overwritten.
    """
    from ..core import engine

    work = Path(tempfile.mkdtemp(prefix="pdfedit_export_"))
    try:
        stem = safe_filename(dest.stem, "document")
        src = work / f"{stem}.pdf"
        src.write_bytes(pdf_bytes)
        result = engine.convert_file(src, fmt_key, output_dir=work / "out", options=options, progress=progress,
                                     cancel_event=cancel_event)
        produced = [Path(p) for p in result.outputs]
        if len(produced) == 1:
            _place(produced[0], dest)
            outputs = [dest]
        else:
            from ..core.formats import FORMATS

            folder = unique_path(dest.parent / safe_filename(f"{dest.stem}_{FORMATS[fmt_key].ext}"))
            outputs = []
            for p in produced:
                target = folder / p.name
                _place(p, target)
                outputs.append(target)
        log.info("exported to %s via %s", [str(p) for p in outputs], result.route)
        return ExportResult(outputs, list(result.warnings))
    finally:
        shutil.rmtree(work, ignore_errors=True)
