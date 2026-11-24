"""Font conversion with fontTools: TTF, OTF, WOFF, WOFF2 (including TrueType <-> CFF outline conversion)."""

from __future__ import annotations

import logging

from ..core.errors import ConversionError
from ..core.registry import Converter, matrix

log = logging.getLogger("fileconverter")

FONTS = ["ttf", "otf", "woff", "woff2"]
TT_ONLY_TABLES = ("glyf", "loca", "fpgm", "prep", "cvt ", "gasp", "hdmx", "LTSH", "VDMX", "cvar", "gvar")


def otf_to_ttf(font, max_err: float = 1.0) -> None:
    """Convert cubic CFF outlines to quadratic TrueType outlines (based on fontTools' otf2ttf snippet)."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import newTable

    glyph_order = font.getGlyphOrder()
    glyph_set = font.getGlyphSet()
    glyphs = {}
    for name in glyph_order:
        pen = TTGlyphPen(glyph_set)
        glyph_set[name].draw(Cu2QuPen(pen, max_err, reverse_direction=True))
        glyphs[name] = pen.glyph()
    font["loca"] = newTable("loca")
    font["glyf"] = glyf = newTable("glyf")
    glyf.glyphOrder = glyph_order
    glyf.glyphs = glyphs
    del font["CFF "]
    if "VORG" in font:
        del font["VORG"]
    glyf.compile(font)
    hmtx = font["hmtx"]
    for name, glyph in glyf.glyphs.items():
        if hasattr(glyph, "xMin"):
            hmtx[name] = (hmtx[name][0], glyph.xMin)
    font["maxp"] = maxp = newTable("maxp")
    maxp.tableVersion = 0x00010000
    maxp.maxZones = 1
    maxp.maxTwilightPoints = 0
    maxp.maxStorage = 0
    maxp.maxFunctionDefs = 0
    maxp.maxInstructionDefs = 0
    maxp.maxStackElements = 0
    maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = max((len(getattr(g, "components", []) or []) for g in glyphs.values()), default=0)
    maxp.compile(font)
    post = font["post"]
    post.formatType = 2.0
    post.extraNames = []
    post.mapping = {}
    post.glyphOrder = glyph_order
    try:
        post.compile(font)
    except OverflowError:
        post.formatType = 3.0
    font.sfntVersion = "\x00\x01\x00\x00"


def ttf_to_otf(font) -> None:
    """Convert quadratic TrueType outlines to cubic CFF outlines (exact conversion)."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen

    glyph_order = font.getGlyphOrder()
    glyph_set = font.getGlyphSet()
    hmtx = font["hmtx"]
    charstrings = {}
    for name in glyph_order:
        pen = T2CharStringPen(hmtx[name][0], glyph_set)
        glyph_set[name].draw(pen)
        charstrings[name] = pen.getCharString()
    names = font["name"]
    family = names.getDebugName(1) or "Font"
    full = names.getDebugName(4) or family
    ps_name = (names.getDebugName(6) or full).replace(" ", "")[:63] or "Font"
    for tag in TT_ONLY_TABLES:
        if tag in font:
            del font[tag]
    fb = FontBuilder(font=font)
    fb.isTTF = False
    fb.setupCFF(ps_name, {"FullName": full, "FamilyName": family}, charstrings, {})
    fb.setupMaxp()
    post = font["post"]
    post.formatType = 3.0
    post.extraNames = []
    post.mapping = {}
    font.sfntVersion = "OTTO"


class FontConverter(Converter):
    name = "Built-in"

    def edges(self):
        return matrix(FONTS, FONTS, 1.0)

    def convert(self, src, dst, src_fmt, dst_fmt, ctx):
        from fontTools.ttLib import TTFont, TTLibError

        ctx.progress(0.1, "Reading font")
        try:
            font = TTFont(str(src), recalcBBoxes=True, recalcTimestamp=False)
        except (TTLibError, Exception) as exc:
            raise ConversionError("The font file could not be read. It may be damaged or a font collection (.ttc).", fatal=True) from exc
        try:
            is_cff = "CFF " in font or "CFF2" in font
            variable = "fvar" in font
            ctx.progress(0.4, "Converting")
            if dst_fmt in ("woff", "woff2"):
                font.flavor = dst_fmt
            else:
                font.flavor = None
                if dst_fmt == "ttf" and is_cff:
                    if "CFF2" in font or variable:
                        raise ConversionError("Variable OpenType (CFF2) fonts cannot be converted to TTF.", fatal=True)
                    otf_to_ttf(font)
                elif dst_fmt == "otf" and not is_cff:
                    if variable:
                        raise ConversionError("Variable TrueType fonts cannot be converted to OTF outlines.", fatal=True)
                    ttf_to_otf(font)
            ctx.progress(0.8, "Saving font")
            font.save(str(dst))
        finally:
            font.close()
        return [dst]
