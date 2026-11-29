package com.fileconversiontool.app.pdfedit

import com.tom_roush.pdfbox.cos.COSArray
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.cos.COSNumber
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotation
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAppearanceStream
import com.tom_roush.pdfbox.util.Matrix

/**
 * Paints annotations (highlights, comments, stamps, filled form fields) into the page itself. Android's PdfRenderer
 * never draws annotations, so the editor shows a copy of the PDF with them painted in, and a redacted page is
 * flattened this way before it becomes a picture.
 */
object AnnotationFlattener {
    /** Paint the annotations of [page] that [include] accepts into its content and remove them. Returns how many. */
    fun flatten(doc: PDDocument, page: PDPage, include: (PDAnnotation) -> Boolean): Int {
        val annotations = page.annotations.toList()
        val chosen = annotations.filter(include)
        if (chosen.isEmpty()) return 0
        PDPageContentStream(doc, page, PDPageContentStream.AppendMode.APPEND, true, true).use { cs ->
            for (a in chosen) runCatching { draw(cs, a) } // one broken annotation must not break the page
        }
        page.annotations = annotations.filter { a -> chosen.none { it.cosObject === a.cosObject } }
        return chosen.size
    }

    private fun appearanceOf(a: PDAnnotation): PDAppearanceStream? {
        if (a.appearance == null) runCatching { a.constructAppearances() }
        val normal = a.appearance?.normalAppearance ?: return null
        return if (normal.isSubDictionary) normal.subDictionary[a.appearanceState ?: COSName.getPDFName("Off")] else normal.appearanceStream
    }

    private fun numbers(array: COSArray?, fallback: FloatArray): FloatArray {
        if (array == null || array.size() < fallback.size) return fallback
        return FloatArray(fallback.size) { (array.getObject(it) as? COSNumber)?.floatValue() ?: fallback[it] }
    }

    /** Draw the appearance so that its box, after its own matrix, covers the annotation's rectangle (PDF 32000, 12.5.5). */
    private fun draw(cs: PDPageContentStream, a: PDAnnotation) {
        if (a.isHidden || a.isNoView) return
        val rect = a.rectangle ?: return
        val form = appearanceOf(a) ?: return
        val box = form.bBox ?: return
        val m = numbers(form.cosObject.getDictionaryObject(COSName.MATRIX) as? COSArray, floatArrayOf(1f, 0f, 0f, 1f, 0f, 0f))
        val corners = listOf(box.lowerLeftX to box.lowerLeftY, box.upperRightX to box.lowerLeftY, box.upperRightX to box.upperRightY, box.lowerLeftX to box.upperRightY)
            .map { (x, y) -> (m[0] * x + m[2] * y + m[4]) to (m[1] * x + m[3] * y + m[5]) }
        val x0 = corners.minOf { it.first }
        val y0 = corners.minOf { it.second }
        val width = corners.maxOf { it.first } - x0
        val height = corners.maxOf { it.second } - y0
        if (width <= 0f || height <= 0f) return
        val sx = rect.width / width
        val sy = rect.height / height
        cs.saveGraphicsState()
        cs.transform(Matrix(sx, 0f, 0f, sy, rect.lowerLeftX - x0 * sx, rect.lowerLeftY - y0 * sy))
        cs.drawForm(form)
        cs.restoreGraphicsState()
    }
}
