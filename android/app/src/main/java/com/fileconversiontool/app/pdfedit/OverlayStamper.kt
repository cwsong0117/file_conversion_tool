package com.fileconversiontool.app.pdfedit

import android.graphics.Canvas
import android.graphics.pdf.PdfDocument
import com.tom_roush.pdfbox.multipdf.LayerUtility
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.util.Matrix
import java.io.ByteArrayOutputStream
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min

/** The page's visible (crop box), unrotated area and /Rotate as PDFBox sees them. */
fun PageGeometry.Companion.of(page: PDPage): PageGeometry {
    val box = page.cropBox // PDFBox: defaults to the media box and is clipped to it
    return PageGeometry(box.lowerLeftX, box.lowerLeftY, box.width, box.height, ((page.rotation % 360) + 360) % 360)
}

/** Puts things drawn with Android's [Canvas] on top of a page of an existing PDF. Proven exact in the M0 spike (24 page shapes). */
object OverlayStamper {
    /** The overlay is drawn at this many pixels per point, so fractional page sizes (A4 = 595.276 x 841.89) stay exact. */
    private const val TARGET_SCALE = 10f
    private const val MAX_OVERLAY_SIDE = 14000f

    /**
     * Draw with [draw] (units: points, origin: top-left of the visible unrotated page, y down) and stamp the result on
     * top of page [pageIndex] of [doc]. Skia's PDF backend embeds the fonts itself, so any text the phone can draw
     * (Korean, emoji, ...) ends up in the file as real text without font-embedding code here.
     */
    fun stamp(doc: PDDocument, pageIndex: Int, draw: (Canvas) -> Unit) {
        val page = doc.getPage(pageIndex)
        val g = PageGeometry.of(page)
        val s = min(TARGET_SCALE, MAX_OVERLAY_SIDE / max(g.width, g.height))
        val wPx = ceil(g.width * s).toInt().coerceAtLeast(1)
        val hPx = ceil(g.height * s).toInt().coerceAtLeast(1)

        val overlayBytes = ByteArrayOutputStream().also { out ->
            val pdf = PdfDocument()
            try {
                val p = pdf.startPage(PdfDocument.PageInfo.Builder(wPx, hPx, 1).create())
                p.canvas.scale(s, s)
                draw(p.canvas)
                pdf.finishPage(p)
                pdf.writeTo(out)
            } finally {
                pdf.close()
            }
        }.toByteArray()

        PDDocument.load(overlayBytes).use { overlay ->
            val form = LayerUtility(doc).importPageAsForm(overlay, 0)
            // resetContext = true: the original content is wrapped in q/Q so its graphics state cannot leak into ours
            PDPageContentStream(doc, page, PDPageContentStream.AppendMode.APPEND, true, true).use { cs ->
                cs.saveGraphicsState()
                // overlay space (y up, size wPx x hPx, top-left = (0, hPx)) -> page space (top-left = (x0, y0 + height))
                cs.transform(Matrix(1f / s, 0f, 0f, 1f / s, g.x0, g.y0 + g.height - hPx / s))
                cs.drawForm(form)
                cs.restoreGraphicsState()
            }
        }
    }
}
