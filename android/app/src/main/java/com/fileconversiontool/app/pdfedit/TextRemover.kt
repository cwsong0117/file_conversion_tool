package com.fileconversiontool.app.pdfedit

import com.tom_roush.pdfbox.contentstream.operator.Operator
import com.tom_roush.pdfbox.cos.COSArray
import com.tom_roush.pdfbox.cos.COSBase
import com.tom_roush.pdfbox.cos.COSFloat
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.cos.COSNumber
import com.tom_roush.pdfbox.cos.COSString
import com.tom_roush.pdfbox.pdfparser.PDFStreamParser
import com.tom_roush.pdfbox.pdfwriter.ContentStreamWriter
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.common.PDStream
import com.tom_roush.pdfbox.pdmodel.font.PDFont
import com.tom_roush.pdfbox.pdmodel.graphics.form.PDFormXObject
import com.tom_roush.pdfbox.pdmodel.graphics.form.PDTransparencyGroup
import com.tom_roush.pdfbox.text.PDFTextStripper
import com.tom_roush.pdfbox.util.Matrix
import com.tom_roush.pdfbox.util.Vector
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream

/**
 * Takes chosen characters out of a page's own content, leaving everything else exactly where it was: each removed
 * character is replaced by the same horizontal movement, so the text after it does not shift. Used when the user
 * changes a line of the PDF, so the old words are really gone. Text inside embedded "form" objects is left alone
 * (the editor then covers it instead).
 */
object TextRemover {
    private val SHOWING = setOf("Tj", "TJ", "'", "\"")

    /** A character shown by the page's own content: where, and how far it moves the text position (TJ units). */
    private class Shown(val origin: Pt, val size: Float, val move: Float)

    private class Run(val glyphs: List<Shown>, val font: PDFont?)

    /** Remove the characters whose baseline starts at one of [targets] (page space). Returns the targets removed. */
    fun remove(doc: PDDocument, pageIndex: Int, targets: List<Pt>): Set<Pt> {
        if (targets.isEmpty()) return emptySet()
        val page = doc.getPage(pageIndex)
        val parser = PDFStreamParser(page)
        parser.parse()
        val tokens = ArrayList<Any>(parser.tokens)
        val showingAt = tokens.indices.filter { val t = tokens[it]; t is Operator && t.name in SHOWING }
        val runs = record(doc, pageIndex)
        if (runs.size != showingAt.size) return emptySet() // the two readings disagree: do not touch the page

        fun target(g: Shown): Pt? = targets.firstOrNull { it.dist(g.origin) < maxOf(0.3f, g.size * 0.15f) }
        val removed = HashSet<Pt>()
        for (k in showingAt.indices.reversed()) {
            val run = runs[k]
            if (run.glyphs.none { target(it) != null }) continue
            val font = run.font ?: continue
            val at = showingAt[k]
            val operator = (tokens[at] as Operator).name
            val operand = tokens.getOrNull(at - 1) as? COSBase ?: continue
            val pieces = when {
                operator == "TJ" && operand is COSArray -> (0 until operand.size()).map { operand.getObject(it) }
                operand is COSString -> listOf(operand)
                else -> continue
            }
            val rebuilt = rebuild(pieces, font, run.glyphs) { g -> target(g)?.also { removed.add(it) } != null } ?: continue
            val replacement = ArrayList<Any>()
            if (operator == "'") replacement.add(Operator.getOperator("T*") as Any)
            if (operator == "\"") {
                val wordSpacing = tokens.getOrNull(at - 3) as? COSNumber ?: continue
                val charSpacing = tokens.getOrNull(at - 2) as? COSNumber ?: continue
                for (token in listOf<Any>(wordSpacing, Operator.getOperator("Tw") as Any, charSpacing, Operator.getOperator("Tc") as Any, Operator.getOperator("T*") as Any)) {
                    replacement.add(token)
                }
            }
            replacement.add(rebuilt)
            replacement.add(Operator.getOperator("TJ") as Any)
            val first = if (operator == "\"") at - 3 else at - 1
            repeat(at - first + 1) { tokens.removeAt(first) }
            tokens.addAll(first, replacement)
        }
        if (removed.isEmpty()) return removed
        val content = PDStream(doc)
        content.createOutputStream(COSName.FLATE_DECODE).use { ContentStreamWriter(it).writeTokens(tokens) }
        page.setContents(content)
        return removed
    }

    /** The same strings with removed characters turned into movements. Null if the codes don't line up. */
    private fun rebuild(pieces: List<COSBase>, font: PDFont, glyphs: List<Shown>, isRemoved: (Shown) -> Boolean): COSArray? {
        val result = COSArray()
        var index = 0
        for (piece in pieces) {
            if (piece !is COSString) {
                result.add(piece)
                continue
            }
            val bytes = piece.bytes
            val input = ByteArrayInputStream(bytes)
            val kept = ByteArrayOutputStream()
            while (input.available() > 0) {
                val before = bytes.size - input.available()
                font.readCode(input)
                val after = bytes.size - input.available()
                val glyph = glyphs.getOrNull(index++) ?: return null
                if (isRemoved(glyph)) {
                    if (kept.size() > 0) {
                        result.add(COSString(kept.toByteArray()))
                        kept.reset()
                    }
                    result.add(COSFloat(glyph.move))
                } else {
                    kept.write(bytes, before, after - before)
                }
            }
            if (kept.size() > 0) result.add(COSString(kept.toByteArray()))
        }
        return if (index == glyphs.size) result else null
    }

    /** What each text operator of the page's own content shows, in order. */
    private fun record(doc: PDDocument, pageIndex: Int): List<Run> {
        val geo = PageGeometry.of(doc.getPage(pageIndex))
        val runs = ArrayList<Run>()
        val recorder = object : PDFTextStripper() {
            private var depth = 0
            private var current: ArrayList<Shown>? = null
            private var currentFont: PDFont? = null

            override fun processOperator(operator: Operator, operands: MutableList<COSBase>) {
                if (depth == 0 && operator.name in SHOWING) {
                    val shown = ArrayList<Shown>()
                    current = shown
                    currentFont = null
                    super.processOperator(operator, operands)
                    runs.add(Run(shown, currentFont))
                    current = null
                } else {
                    super.processOperator(operator, operands)
                }
            }

            override fun showForm(form: PDFormXObject) {
                depth++
                try {
                    super.showForm(form)
                } finally {
                    depth--
                }
            }

            override fun showTransparencyGroup(form: PDTransparencyGroup) {
                depth++
                try {
                    super.showTransparencyGroup(form)
                } finally {
                    depth--
                }
            }

            override fun showGlyph(textRenderingMatrix: Matrix, font: PDFont, code: Int, unicode: String?, displacement: Vector) {
                val list = current
                if (depth == 0 && list != null) {
                    currentFont = font
                    val text = graphicsState.textState
                    val fontSize = text.fontSize
                    val spacing = text.characterSpacing + if (code == 32 && font.isSingleByteCode32()) text.wordSpacing else 0f
                    val move = if (fontSize != 0f) -(displacement.x + spacing / fontSize) * 1000f else 0f
                    val origin = Pt(textRenderingMatrix.translateX - geo.x0, geo.y0 + geo.height - textRenderingMatrix.translateY)
                    list.add(Shown(origin, kotlin.math.hypot(textRenderingMatrix.shearX, textRenderingMatrix.scaleY), move))
                }
                super.showGlyph(textRenderingMatrix, font, code, unicode, displacement)
            }
        }
        recorder.startPage = pageIndex + 1
        recorder.endPage = pageIndex + 1
        recorder.getText(doc)
        return runs
    }

    /** Word spacing only applies to a single-byte space (PDF 32000, 9.3.3). */
    private fun PDFont.isSingleByteCode32(): Boolean = this !is com.tom_roush.pdfbox.pdmodel.font.PDType0Font
}
