package com.fileconversiontool.app.idcard

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.hypot

/**
 * A visible mark printed across each ID picture (diagonal, repeated), so a soft copy that was sent to someone
 * can't simply be reused for something else. It is drawn into the pixels of the pictures, so opening the saved
 * PDF or JPG can't switch it off.
 */
object Watermark {
    const val MAX_TEXT = 60

    /** One-tap texts offered next to the text field. */
    val SUGGESTIONS = listOf("For verification only", "For rental application only", "For job application only", "For bank use only")

    data class Spec(val label: String, val strength: String = "normal", val color: String = "red")

    /** The words printed on the copy: the text, then the date, e.g. "For rental application only · 25 Nov 2026". */
    fun label(text: String, date: String?): String =
        listOf(text.replace(Regex("\\s+"), " ").trim().take(MAX_TEXT).trim(), date?.trim().orEmpty())
            .filter { it.isNotEmpty() }
            .joinToString(" · ")

    fun dateLabel(date: Date = Date()): String = SimpleDateFormat("d MMM yyyy", Locale.ENGLISH).format(date)

    /** What to print, or null when there is nothing to print. */
    fun spec(text: String, withDate: Boolean, strength: String, color: String, now: Date = Date()): Spec? {
        val label = label(text, if (withDate) dateLabel(now) else null)
        return if (label.isEmpty()) null else Spec(label, strength, color)
    }

    private fun alphaOf(strength: String) = when (strength) {
        "light" -> 60
        "strong" -> 140
        else -> 95
    }

    private fun colorOf(color: String, alpha: Int) = when (color) {
        "gray" -> Color.argb(alpha, 55, 55, 62)
        "blue" -> Color.argb(alpha, 18, 62, 175)
        else -> Color.argb(alpha, 200, 25, 35)
    }

    /**
     * Print [spec] over the whole of [bitmap] (which must be mutable), inside its rounded corners. Sizes are relative to
     * the picture, so a card looks the same on the page, in the preview and in the PDF.
     */
    fun apply(bitmap: Bitmap, spec: Spec, cornerRadius: Float = 0f) {
        if (spec.label.isBlank()) return
        val w = bitmap.width.toFloat()
        val h = bitmap.height.toFloat()
        val canvas = Canvas(bitmap)
        canvas.save()
        if (cornerRadius > 0f) {
            canvas.clipPath(Path().apply { addRoundRect(RectF(0f, 0f, w, h), cornerRadius, cornerRadius, Path.Direction.CW) })
        }
        val alpha = alphaOf(spec.strength)
        val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
            color = colorOf(spec.color, alpha)
        }
        // a light outline keeps the text readable on the dark parts of a card
        val halo = Paint(fill).apply {
            style = Paint.Style.STROKE
            strokeJoin = Paint.Join.ROUND
            color = Color.argb(alpha * 3 / 4, 255, 255, 255)
        }
        // one line spans about 60 % of the picture's width, within sensible limits
        fill.textSize = 100f
        val perUnit = fill.measureText(spec.label) / 100f
        val size = (0.6f * w / perUnit).coerceIn(0.03f * w, 0.1f * w)
        fill.textSize = size
        halo.textSize = size
        halo.strokeWidth = size * 0.16f
        val stepX = fill.measureText(spec.label) + size * 2f
        val stepY = size * 3.2f
        val reach = hypot(w, h) / 2f + stepX

        canvas.translate(w / 2f, h / 2f)
        canvas.rotate(-30f)
        var row = 0
        var y = -reach
        while (y < reach) {
            var x = -reach - if (row % 2 == 0) 0f else stepX / 2f
            while (x < reach) {
                canvas.drawText(spec.label, x, y, halo)
                canvas.drawText(spec.label, x, y, fill)
                x += stepX
            }
            y += stepY
            row++
        }
        canvas.restore()
    }
}
