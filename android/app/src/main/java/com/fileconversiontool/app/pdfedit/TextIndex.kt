package com.fileconversiontool.app.pdfedit

import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import com.tom_roush.pdfbox.text.TextPosition
import kotlin.math.abs
import kotlin.math.hypot

/** Reads where each character of a page is (PDFBox), in the editor's page space. */
object TextIndex {
    fun lines(doc: PDDocument, pageIndex: Int): List<TextLine> = TextLines.group(glyphs(doc, pageIndex))

    fun glyphs(doc: PDDocument, pageIndex: Int): List<Glyph> {
        val geo = PageGeometry.of(doc.getPage(pageIndex))
        val found = ArrayList<Glyph>()
        val stripper = object : PDFTextStripper() {
            override fun processTextPosition(text: TextPosition) {
                val unicode = text.unicode ?: return
                if (unicode.isEmpty()) return
                // PDFBox's text matrix is in user space, measured from the crop box's lower left corner
                val m = text.textMatrix
                val along = hypot(m.scaleX, m.shearY)
                val size = hypot(m.shearX, m.scaleY)
                if (along <= 0f || size <= 0f) return
                val direction = Pt(m.scaleX / along, -m.shearY / along)
                val fromFont = runCatching { text.characterCodes.sumOf { text.font.getWidth(it).toDouble() }.toFloat() / 1000f * along }.getOrDefault(0f)
                val advance = if (fromFont > 0.01f) fromFont else abs(text.widthDirAdj)
                val color = runCatching { graphicsState.nonStrokingColor.toRGB() or 0xFF000000.toInt() }.getOrDefault(0xFF000000.toInt())
                found.add(Glyph(unicode, Pt(m.translateX, geo.height - m.translateY), direction, advance, size, text.font?.name.orEmpty(), color))
            }
        }
        stripper.startPage = pageIndex + 1
        stripper.endPage = pageIndex + 1
        stripper.getText(doc)
        return found
    }

    /** The editor font closest to a PDF font name such as "ABCDEF+TimesNewRomanPS-BoldItalicMT". */
    fun fontLike(name: String): Triple<FontFamily, Boolean, Boolean> {
        val n = name.substringAfter('+').lowercase()
        val family = when {
            "courier" in n || "mono" in n || "consol" in n -> FontFamily.MONO
            ("serif" in n && "sans" !in n) || "times" in n || "roman" in n || "georgia" in n || "garamond" in n || "mingliu" in n || "batang" in n || "simsun" in n -> FontFamily.SERIF
            else -> FontFamily.SANS
        }
        val bold = "bold" in n || "black" in n || "heavy" in n || n.endsWith("-bd")
        val italic = "italic" in n || "oblique" in n || n.endsWith("-it")
        return Triple(family, bold, italic)
    }
}
