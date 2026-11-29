package com.fileconversiontool.app.pdfedit

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import java.io.File
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/**
 * Shows pages with Android's PdfRenderer. It allows one open page at a time and is not thread-safe, so every call is
 * synchronized. Only the visible part is drawn, at the current zoom, which keeps text sharp with small bitmaps.
 */
class PageRenderer(file: File) : AutoCloseable {
    private val descriptor = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
    private val renderer: PdfRenderer = try {
        PdfRenderer(descriptor) // SecurityException for password-protected files
    } catch (e: Throwable) {
        descriptor.close()
        throw e
    }
    private var closed = false

    val pageCount: Int get() = renderer.pageCount

    /**
     * Render the part of page [index] visible in a [width] x [height] viewport. [source] is the page's own geometry and
     * [turn] how far the user turned it; the shown (turned) page's top-left corner is at ([left], [top]) and one point is
     * [scale] pixels. Pixels outside the page stay transparent.
     * The explicit matrix matters: without it PdfRenderer scales by the page size cut to whole points.
     */
    @Synchronized
    fun render(index: Int, source: PageGeometry, turn: Int, scale: Float, left: Float, top: Float, width: Int, height: Int): Bitmap? {
        if (closed || width <= 0 || height <= 0 || index !in 0 until renderer.pageCount) return null
        val bmp = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val clip = pageClip(source.turned(turn), scale, left, top, width, height) ?: return bmp
        paintPaper(bmp, source.turned(turn), scale, left, top)
        renderer.openPage(index).use { page ->
            val m = turnMatrix(source, turn).apply {
                postScale(scale, scale)
                postTranslate(left, top)
            }
            page.render(bmp, clip, m, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
        }
        return bmp
    }

    @Synchronized
    override fun close() {
        if (!closed) {
            closed = true
            renderer.close()
            descriptor.close()
        }
    }

    companion object {
        /** From the page as the file shows it to the page turned a further [turn] degrees clockwise (both in points). */
        fun turnMatrix(source: PageGeometry, turn: Int): Matrix = Matrix().apply {
            when (Math.floorMod(turn, 360)) {
                90 -> {
                    setRotate(90f)
                    postTranslate(source.displayHeight, 0f)
                }
                180 -> {
                    setRotate(180f)
                    postTranslate(source.displayWidth, source.displayHeight)
                }
                270 -> {
                    setRotate(270f)
                    postTranslate(0f, source.displayWidth)
                }
            }
        }

        private fun pageClip(shown: PageGeometry, scale: Float, left: Float, top: Float, width: Int, height: Int): Rect? {
            val right = left + shown.displayWidth * scale
            val bottom = top + shown.displayHeight * scale
            val clip = Rect(max(0, floor(left).toInt()), max(0, floor(top).toInt()), min(width, ceil(right).toInt()), min(height, ceil(bottom).toInt()))
            return if (clip.width() <= 0 || clip.height() <= 0) null else clip
        }

        /** A page has no background of its own: paint it white first. */
        private fun paintPaper(bmp: Bitmap, shown: PageGeometry, scale: Float, left: Float, top: Float) {
            Canvas(bmp).drawRect(left, top, left + shown.displayWidth * scale, top + shown.displayHeight * scale, Paint().apply { color = Color.WHITE })
        }

        /** An empty (added) page, positioned like [render] does it. */
        fun renderBlank(shown: PageGeometry, scale: Float, left: Float, top: Float, width: Int, height: Int): Bitmap? {
            if (width <= 0 || height <= 0) return null
            return Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also { paintPaper(it, shown, scale, left, top) }
        }
    }
}
