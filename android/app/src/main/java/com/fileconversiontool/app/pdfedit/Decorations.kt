package com.fileconversiontool.app.pdfedit

import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Typeface
import android.text.TextPaint
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.min

/**
 * What goes on every page: page numbers and the document watermark. The same code paints the preview and the saved
 * pages. Both are laid out on the page as it is shown (upright), whatever its rotation.
 */
object Decorations {
    private const val MARGIN = 28f

    /** Page space -> the shown (rotated) page in points, and back. */
    fun pageToDisplay(geo: PageGeometry): Matrix = pageMatrix(ViewMap(geo, 1f, 0f, 0f))

    fun displayToPage(geo: PageGeometry): Matrix = Matrix().also { pageToDisplay(geo).invert(it) }

    /** Draw on [canvas] whose units are page space (as for [OverlayDrawer]). */
    fun draw(canvas: Canvas, geo: PageGeometry, numbering: PageNumbering?, watermark: DocWatermark?, index: Int, count: Int) {
        if (numbering == null && watermark == null) return
        canvas.save()
        canvas.concat(displayToPage(geo))
        if (watermark != null) drawWatermark(canvas, geo.displayWidth, geo.displayHeight, watermark)
        val number = numbering?.textFor(index, count)
        if (number != null) drawNumber(canvas, geo.displayWidth, geo.displayHeight, numbering, number)
        canvas.restore()
    }

    private fun drawNumber(canvas: Canvas, w: Float, h: Float, n: PageNumbering, text: String) {
        val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
            color = 0xFF111827.toInt()
            textSize = n.fontSize
        }
        val width = paint.measureText(text)
        val x = when (n.position) {
            PageNumbering.Position.BOTTOM_LEFT, PageNumbering.Position.TOP_LEFT -> MARGIN
            PageNumbering.Position.BOTTOM_RIGHT, PageNumbering.Position.TOP_RIGHT -> w - MARGIN - width
            else -> (w - width) / 2f
        }
        val y = if (n.position.isTop) MARGIN + n.fontSize * 0.8f else h - MARGIN
        canvas.drawText(text, x, y, paint)
    }

    private fun drawWatermark(canvas: Canvas, w: Float, h: Float, mark: DocWatermark) {
        val text = mark.text.replace('\n', ' ').trim()
        if (text.isEmpty()) return
        val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
            typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
            color = mark.color
            alpha = (mark.opacity * 255f).toInt().coerceIn(0, 255)
            textAlign = Paint.Align.CENTER
            textSize = 100f
        }
        val across = if (mark.diagonal) hypot(w, h) * 0.65f else w * 0.8f
        paint.textSize = min(across * 100f / paint.measureText(text).coerceAtLeast(1f), min(w, h) * 0.2f)
        canvas.save()
        canvas.translate(w / 2f, h / 2f)
        if (mark.diagonal) canvas.rotate(-Math.toDegrees(atan2(h, w).toDouble()).toFloat()) // rising to the right
        canvas.drawText(text, 0f, -(paint.ascent() + paint.descent()) / 2f, paint)
        canvas.restore()
    }
}
