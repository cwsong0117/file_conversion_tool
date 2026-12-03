"""System font index: maps family/style names (and PDF font names) to installed font files.

Edited and new text is written with real installed fonts so it can be embedded in the PDF.
The index uses the Windows font registry or Fontconfig on Linux.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..core.fontconfig import fontconfig_output

log = logging.getLogger("fileconverter")

FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
STYLE_WORDS = {"regular", "bold", "italic", "oblique"}
FONT_EXTS = {".ttf", ".ttc", ".otf"}

# Used when a character is missing from the chosen font (Korean, Chinese, Japanese, symbols...).
FALLBACK_FAMILIES = ["Segoe UI", "Malgun Gothic", "Microsoft YaHei", "Yu Gothic", "Microsoft JhengHei",
                     "Nirmala UI", "Leelawadee UI", "Segoe UI Symbol", "Segoe UI Emoji", "Arial Unicode MS", "Arial"]
LINUX_FALLBACK_FAMILIES = ["Noto Sans CJK JP", "Noto Sans CJK KR", "Noto Sans CJK SC", "Noto Sans",
                           "Noto Sans Arabic", "Noto Sans Devanagari", "DejaVu Sans", "Liberation Sans"]
LINUX_SUBSTITUTES = {
    "arial": ("Liberation Sans", "DejaVu Sans"),
    "timesnewroman": ("Liberation Serif", "DejaVu Serif"),
    "couriernew": ("Liberation Mono", "DejaVu Sans Mono"),
}

# Families offered first in the font picker (if installed).
PREFERRED_FAMILIES = ["Arial", "Calibri", "Cambria", "Times New Roman", "Georgia", "Verdana", "Tahoma",
                      "Segoe UI", "Trebuchet MS", "Courier New", "Consolas", "Garamond", "Book Antiqua",
                      "Century Gothic", "Comic Sans MS", "Malgun Gothic", "Microsoft YaHei", "Yu Gothic", "Gulim", "Batang"]

ALIASES = {
    "helvetica": "Arial", "helv": "Arial", "arialmt": "Arial", "helveticaneue": "Arial", "swiss": "Arial",
    "times": "Times New Roman", "timesroman": "Times New Roman", "tiro": "Times New Roman", "timesnewroman": "Times New Roman",
    "courier": "Courier New", "cour": "Courier New", "couriernew": "Courier New",
    "symbol": "Symbol", "zapfdingbats": "Wingdings", "dejavusans": "Segoe UI", "liberationsans": "Arial",
    "liberationserif": "Times New Roman", "liberationmono": "Courier New", "opensans": "Segoe UI",
    "roboto": "Segoe UI", "notosans": "Segoe UI", "notoserif": "Georgia", "sourcesanspro": "Segoe UI",
    "malgun": "Malgun Gothic", "simsun": "SimSun", "mingliu": "MingLiU", "msmincho": "MS Mincho",
    "msgothic": "MS Gothic", "yugothic": "Yu Gothic", "nanumgothic": "Malgun Gothic", "nanummyeongjo": "Batang",
}


@dataclass(frozen=True)
class FontFace:
    family: str
    bold: bool
    italic: bool
    path: str


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


class FontIndex:
    def __init__(self) -> None:
        self.faces: dict[str, dict[tuple[bool, bool], FontFace]] = {}  # normalised family -> (bold, italic) -> face
        self.display: dict[str, str] = {}  # normalised family -> display name

    # ------------------------------------------------------------------ building
    def add(self, family: str, bold: bool, italic: bool, path: str) -> None:
        key = _norm(family)
        if not key:
            return
        self.display.setdefault(key, family)
        self.faces.setdefault(key, {}).setdefault((bold, italic), FontFace(self.display[key], bold, italic, path))

    def add_registry_name(self, name: str, path: str) -> None:
        name = re.sub(r"\s*\((TrueType|OpenType|All res)\)\s*$", "", name, flags=re.I).strip()
        families = [n.strip() for n in name.split("&")]
        family = families[0]  # only the first face of a collection can be loaded by index 0
        words = family.split()
        style = set()
        while words and words[-1].lower() in STYLE_WORDS:
            style.add(words.pop().lower())
        if not words:
            return
        bold = "bold" in style
        italic = "italic" in style or "oblique" in style
        self.add(" ".join(words), bold, italic, path)

    @classmethod
    def build(cls) -> "FontIndex":
        idx = cls()
        if sys.platform == "win32":
            import winreg

            locations = [
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts", FONT_DIR),
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts",
                 Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"),
            ]
            for hive, sub, base in locations:
                try:
                    with winreg.OpenKey(hive, sub) as key:
                        i = 0
                        while True:
                            try:
                                name, value, _t = winreg.EnumValue(key, i)
                            except OSError:
                                break
                            i += 1
                            path = Path(value) if os.path.isabs(str(value)) else base / str(value)
                            if path.suffix.lower() in FONT_EXTS and path.is_file():
                                idx.add_registry_name(name, str(path))
                except OSError:
                    continue
            if not idx.faces and FONT_DIR.is_dir():  # last resort: guess from file names
                for f in FONT_DIR.iterdir():
                    if f.suffix.lower() in FONT_EXTS:
                        idx.add(f.stem, False, False, str(f))
        elif sys.platform.startswith("linux"):
            records = fontconfig_output("fc-list", "%{family[0]}\t%{weight}\t%{slant}\t%{index}\t%{file}\n")
            for record in records.splitlines():
                fields = record.split("\t", 4)
                if len(fields) != 5:
                    continue
                family, weight, slant, index, path = fields
                # The PDF libraries read the first face from a font collection.
                if index != "0" or Path(path).suffix.lower() not in FONT_EXTS:
                    continue
                try:
                    bold, italic = int(weight) >= 180, int(slant) != 0
                except ValueError:
                    continue
                idx.add(family, bold, italic, path)
        log.info("font index: %d families", len(idx.faces))
        return idx

    # ------------------------------------------------------------------ queries
    def has(self, family: str) -> bool:
        return _norm(family) in self.faces

    def canonical(self, family: str) -> str | None:
        key = _norm(family)
        return self.display.get(key)

    def face(self, family: str, bold: bool = False, italic: bool = False) -> FontFace | None:
        styles = self.faces.get(_norm(family))
        if not styles:
            return None
        for want in ((bold, italic), (bold, False), (False, italic), (False, False)):
            if want in styles:
                return styles[want]
        return next(iter(styles.values()))

    def family_faces(self, family: str) -> list[FontFace]:
        return list(self.faces.get(_norm(family), {}).values())

    def families(self) -> list[str]:
        preferred = [f for f in PREFERRED_FAMILIES if self.has(f)]
        rest = sorted((self.display[k] for k in self.faces if self.display[k] not in preferred), key=str.lower)
        rest = [f for f in rest if not f.startswith("@")]
        return preferred + rest

    def default_family(self) -> str:
        for f in ("Arial", "Segoe UI", "Calibri", "Tahoma", "Liberation Sans", "DejaVu Sans", "Noto Sans"):
            if self.has(f):
                return self.canonical(f) or f
        return self.families()[0] if self.faces else "Arial"

    def fallback_faces(self, bold: bool, italic: bool) -> list[FontFace]:
        out = []
        families = LINUX_FALLBACK_FAMILIES if sys.platform.startswith("linux") else FALLBACK_FAMILIES
        for fam in families:
            face = self.face(fam, bold, italic)
            if face:
                out.append(face)
        return out

    def resolve_pdf_font(self, pdf_name: str, flags: int = 0, sample: str = "") -> tuple[str, bool, bool]:
        """Map a PDF font name such as 'ABCDEF+Calibri-BoldItalic' to (installed family, bold, italic)."""
        name = pdf_name or ""
        if re.match(r"^[A-Z]{6}\+", name):
            name = name[7:]
        lower = name.lower()
        bold = bool(flags & 16) or any(w in lower for w in ("bold", "black", "heavy", "semibold", "demibold", "-demi", ",demi"))
        italic = bool(flags & 2) or "italic" in lower or "oblique" in lower
        base = re.split(r"[-,]", name)[0]
        base = re.sub(r"(PSMT|PS|MT|Std|Pro)$", "", base)
        candidates = [base]
        stripped = re.sub(r"(BoldItalic|BoldOblique|Bold|Italic|Oblique|Regular|Roman|Medium|Light|Semibold|Book)$", "", base, flags=re.I)
        if stripped and stripped != base:
            candidates.append(stripped)
        for cand in candidates:
            key = _norm(cand)
            if key in self.faces:
                return self.display[key], bold, italic
            alias = ALIASES.get(key, cand)
            substitutes = LINUX_SUBSTITUTES.get(_norm(alias), ()) if sys.platform.startswith("linux") else ()
            for family in (alias, *substitutes):
                if self.has(family):
                    return self.canonical(family) or family, bold, italic
        # unknown font: choose by character set and by serif / monospace flags
        if _has_hangul(sample) and self.has("Malgun Gothic"):
            return self.canonical("Malgun Gothic") or "Malgun Gothic", bold, italic
        if _has_cjk(sample):
            for fam in ("Microsoft YaHei", "Yu Gothic", "SimSun"):
                if self.has(fam):
                    return self.canonical(fam) or fam, bold, italic
        if flags & 8:
            for family in ("Courier New", "Liberation Mono", "DejaVu Sans Mono"):
                if self.has(family):
                    return family, bold, italic
        if flags & 4:
            for family in ("Times New Roman", "Liberation Serif", "DejaVu Serif"):
                if self.has(family):
                    return family, bold, italic
        return self.default_family(), bold, italic


def _has_hangul(text: str) -> bool:
    return any("\uac00" <= ch <= "\ud7a3" or "\u1100" <= ch <= "\u11ff" or "\u3130" <= ch <= "\u318f" for ch in text)


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u4dbf" for ch in text)


_index: FontIndex | None = None
_index_lock = threading.Lock()


def font_index() -> FontIndex:
    global _index
    with _index_lock:
        if _index is None:
            _index = FontIndex.build()
        return _index


@lru_cache(maxsize=64)
def mupdf_font(path: str):
    """A cached PyMuPDF Font object for a font file."""
    import pymupdf

    return pymupdf.Font(fontfile=path)


def covering_face(ch: str, primary: FontFace, fallbacks: list[FontFace]) -> FontFace:
    """First font (primary, then fallbacks) that has a glyph for ``ch``."""
    code = ord(ch)
    for face in [primary, *fallbacks]:
        try:
            if mupdf_font(face.path).has_glyph(code):
                return face
        except Exception:
            continue
    return primary
