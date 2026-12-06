package com.fileconversiontool.app.idcard

import android.graphics.Bitmap
import android.graphics.BitmapShader
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import com.fileconversiontool.app.core.ImageOps
import com.fileconversiontool.app.core.JpegPdfWriter
import java.io.OutputStream
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** Page layout for an "ID card copy": front on the top half, back on the bottom half, real ID-1 size. */
object IdCard {
    const val ID1_W = 85.60f
    const val ID1_H = 53.98f
    const val ID1_RATIO = ID1_W / ID1_H
    const val CORNER = 3.18f
    private const val MARGIN = 15f
    private const val GAP = 10f
    private const val MM_PER_PT = 25.4f / 72f

    data class Options(
        val page: String = "a4",
        val size: String = "actual",
        val rounded: Boolean = true,
        val border: Boolean = true,
        val watermark: Watermark.Spec? = null,   // printed over each card picture (not on the blank page)
    )

    data class Placement(val card: Bitmap, val x: Float, val y: Float, val w: Float, val h: Float, val radius: Float)

    fun pageMm(page: String): Pair<Float, Float> = if (page == "letter") 215.9f to 279.4f else 210f to 297f

    private fun slotSize(card: Bitmap, o: Options, boxW: Float, boxH: Float): Triple<Float, Float, Float> {
        val ratio = card.width.toFloat() / card.height
        var w: Float
        var h: Float
        if (o.size == "large") {
            w = boxW
            h = w / ratio
            if (h > boxH) { h = boxH; w = h * ratio }
        } else {
            when {
                abs(ratio - ID1_RATIO) / ID1_RATIO < 0.2f -> { w = ID1_W; h = ID1_H }
                abs(1f / ratio - ID1_RATIO) / ID1_RATIO < 0.2f -> { w = ID1_H; h = ID1_W }
                ratio >= 1f -> { w = ID1_W; h = ID1_W / ratio }
                else -> { w = ID1_W * ratio; h = ID1_W }
            }
            val s = min(1f, min(boxW / w, boxH / h))
            w *= s
            h *= s
        }
        val r = if (o.rounded) CORNER * (min(w, h) / ID1_H) else 0f
        return Triple(w, h, r)
    }

    fun plan(cards: List<Bitmap>, o: Options): Pair<Pair<Float, Float>, List<Placement>> {
        val (pw, ph) = pageMm(o.page)
        val boxW = pw - 2 * MARGIN
        val half = (ph - 2 * MARGIN - GAP) / 2
        val placements = cards.take(2).mapIndexed { i, card ->
            val (w, h, r) = slotSize(card, o, boxW, half)
            val top = MARGIN + i * (half + GAP)
            Placement(card, (pw - w) / 2, top + (half - h) / 2, w, h, r)
        }
        return (pw to ph) to placements
    }

    private fun rounded(card: Bitmap, w: Int, h: Int, radius: Float, watermark: Watermark.Spec? = null): Bitmap {
        val out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(out)
        canvas.drawColor(Color.WHITE)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        val matrix = Matrix().apply { setScale(w.toFloat() / card.width, h.toFloat() / card.height) }
        paint.shader = BitmapShader(card, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP).apply { setLocalMatrix(matrix) }
        canvas.drawRoundRect(RectF(0f, 0f, w.toFloat(), h.toFloat()), radius, radius, paint)
        if (watermark != null) Watermark.apply(out, watermark, radius)
        return out
    }

    /** The page as a picture (also used for the on-screen preview). */
    fun renderPage(cards: List<Bitmap>, o: Options, dpi: Int): Bitmap {
        val (size, placements) = plan(cards, o)
        val px = dpi / 25.4f
        val page = Bitmap.createBitmap((size.first * px).roundToInt(), (size.second * px).roundToInt(), Bitmap.Config.ARGB_8888)
        val canvas = Canvas(page)
        canvas.drawColor(Color.WHITE)
        val border = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            color = Color.rgb(185, 185, 185)
            strokeWidth = max(1f, dpi / 150f)
        }
        for (p in placements) {
            val w = (p.w * px).roundToInt().coerceAtLeast(1)
            val h = (p.h * px).roundToInt().coerceAtLeast(1)
            val r = p.radius * px
            val x = p.x * px
            val y = p.y * px
            canvas.drawBitmap(rounded(p.card, w, h, r, o.watermark), x, y, null)
            if (o.border) canvas.drawRoundRect(RectF(x, y, x + w, y + h), r, r, border)
        }
        return page
    }

    /** One side on its own ("Save as: Separate"): just the card, rounded and watermarked as on the page; big photos are made smaller. */
    fun renderCard(card: Bitmap, o: Options, maxSide: Int = 2400): Bitmap {
        val scale = min(1f, maxSide.toFloat() / max(card.width, card.height))
        val w = (card.width * scale).roundToInt().coerceAtLeast(1)
        val h = (card.height * scale).roundToInt().coerceAtLeast(1)
        return rounded(card, w, h, if (o.rounded) CORNER / ID1_H * min(w, h) else 0f, o.watermark)
    }

    fun writePdf(cards: List<Bitmap>, o: Options, out: OutputStream) {
        val (size, placements) = plan(cards, o)
        val writer = JpegPdfWriter(out)
        val pictures = placements.map { p ->
            val targetW = (p.w / 25.4f * 300f * 2f).roundToInt()   // up to 600 dpi when the photo has that much detail
            val w = min(p.card.width, targetW).coerceAtLeast(1)
            val h = (w * p.h / p.w).roundToInt().coerceAtLeast(1)
            val bmp = rounded(p.card, w, h, p.radius * w / p.w, o.watermark)
            JpegPdfWriter.Picture(ImageOps.jpegBytes(bmp, 92), p.x / MM_PER_PT, p.y / MM_PER_PT, p.w / MM_PER_PT, p.h / MM_PER_PT)
        }
        val outlines = if (o.border) placements.map {
            JpegPdfWriter.Outline(it.x / MM_PER_PT, it.y / MM_PER_PT, it.w / MM_PER_PT, it.h / MM_PER_PT, it.radius / MM_PER_PT)
        } else emptyList()
        writer.addPage(size.first / MM_PER_PT, size.second / MM_PER_PT, pictures, outlines)
        writer.close("ID card copy")
    }
}

/** Straightening a card photographed at an angle, from its four corners. */
object Perspective {
    /** Sort four points as top-left, top-right, bottom-right, bottom-left. */
    fun order(points: List<Pair<Float, Float>>): List<Pair<Float, Float>> {
        val cx = points.sumOf { it.first.toDouble() } / 4
        val cy = points.sumOf { it.second.toDouble() } / 4
        val sorted = points.sortedBy { atan2(it.second - cy, it.first - cx) }
        val start = sorted.indices.minBy { sorted[it].first + sorted[it].second }
        return sorted.drop(start) + sorted.take(start)
    }

    private fun sides(q: List<Pair<Float, Float>>): Pair<Float, Float> {
        fun d(a: Pair<Float, Float>, b: Pair<Float, Float>) = hypot(a.first - b.first, a.second - b.second)
        return (d(q[0], q[1]) + d(q[3], q[2])) / 2 to (d(q[0], q[3]) + d(q[1], q[2])) / 2
    }

    fun aspect(q: List<Pair<Float, Float>>): Float {
        val (w, h) = sides(q)
        val ratio = if (h > 0) w / h else IdCard.ID1_RATIO
        val landscape = ratio >= 1f
        var r = if (landscape) ratio else 1f / ratio
        if (abs(r - IdCard.ID1_RATIO) / IdCard.ID1_RATIO < 0.15f) r = IdCard.ID1_RATIO
        return if (landscape) r else 1f / r
    }

    fun warp(src: Bitmap, quad: List<Pair<Float, Float>>, maxSide: Int = 2400): Bitmap {
        val q = order(quad)
        val (sw, sh) = sides(q)
        val a = aspect(q)
        val long = min(maxSide.toFloat(), max(1011f, max(sw, sh)))
        val (ow, oh) = if (a >= 1f) long to long / a else long * a to long
        val outW = ow.roundToInt().coerceAtLeast(1)
        val outH = oh.roundToInt().coerceAtLeast(1)
        val srcPts = floatArrayOf(q[0].first, q[0].second, q[1].first, q[1].second, q[2].first, q[2].second, q[3].first, q[3].second)
        val dstPts = floatArrayOf(0f, 0f, outW.toFloat(), 0f, outW.toFloat(), outH.toFloat(), 0f, outH.toFloat())
        val matrix = Matrix()
        matrix.setPolyToPoly(srcPts, 0, dstPts, 0, 4)
        val out = Bitmap.createBitmap(outW, outH, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(out)
        canvas.drawColor(Color.WHITE)
        canvas.drawBitmap(src, matrix, Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG))
        return out
    }

    /** Turn an ID-1 shaped card that is standing upright into landscape. */
    fun landscape(card: Bitmap): Bitmap {
        val r = card.height.toFloat() / card.width
        // scanner output keeps a little margin around the card, so allow some slack in the shape
        return if (card.height > card.width * 1.05f && abs(r - IdCard.ID1_RATIO) / IdCard.ID1_RATIO < 0.25f) rotate(card, -90) else card
    }

    fun rotate(bmp: Bitmap, degrees: Int): Bitmap {
        val d = ((degrees % 360) + 360) % 360
        if (d == 0) return bmp
        val m = Matrix().apply { postRotate(d.toFloat()) }
        return Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
    }
}
