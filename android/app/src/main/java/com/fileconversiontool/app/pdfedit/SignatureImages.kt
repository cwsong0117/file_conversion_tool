package com.fileconversiontool.app.pdfedit

import android.graphics.Bitmap
import android.graphics.Color
import kotlin.math.max
import kotlin.math.min

/** Helpers for signatures: a photo with the paper removed, and pad strokes fitted onto a page. */
object SignatureImages {
    /**
     * Make the light paper of a signature photo transparent and crop to the ink. Pixels are judged by brightness
     * relative to the paper's own brightness, so photos taken in dim light still work.
     */
    fun removeBackground(src: Bitmap): Bitmap {
        val w = src.width
        val h = src.height
        val px = IntArray(w * h)
        src.getPixels(px, 0, w, 0, 0, w, h)
        val histogram = IntArray(256)
        for (c in px) histogram[luma(c)]++
        // the paper is the bright majority: take the 60th percentile as "paper brightness"
        var seen = 0
        var paper = 255
        for (v in 0..255) {
            seen += histogram[v]
            if (seen >= px.size * 0.6) {
                paper = v
                break
            }
        }
        val inkBelow = (paper * 0.72f).toInt()
        val soft = max(1, paper - inkBelow)
        var x0 = w
        var y0 = h
        var x1 = -1
        var y1 = -1
        for (i in px.indices) {
            val l = luma(px[i])
            val alpha = when {
                l >= paper - soft / 4 -> 0
                l <= inkBelow -> 255
                else -> ((paper - l) * 255 / soft).coerceIn(0, 255)
            }
            px[i] = Color.argb(alpha, Color.red(px[i]), Color.green(px[i]), Color.blue(px[i]))
            if (alpha > 96) {
                val x = i % w
                val y = i / w
                x0 = min(x0, x)
                y0 = min(y0, y)
                x1 = max(x1, x)
                y1 = max(y1, y)
            }
        }
        val out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        out.setPixels(px, 0, w, 0, 0, w, h)
        if (x1 < x0 || y1 < y0) return out
        val pad = 4
        val left = max(0, x0 - pad)
        val top = max(0, y0 - pad)
        return Bitmap.createBitmap(out, left, top, min(w, x1 + pad + 1) - left, min(h, y1 + pad + 1) - top)
    }

    private fun luma(c: Int): Int = (Color.red(c) * 299 + Color.green(c) * 587 + Color.blue(c) * 114) / 1000

    /**
     * Fit pad strokes (in pixels) onto the middle of [geo], [widthPt] wide (less if that would make them too tall),
     * the right way up on screen even when the page is rotated. Returns page-space strokes, or null if there is nothing.
     */
    fun fitStrokes(strokes: List<List<Pt>>, geo: PageGeometry, widthPt: Float): List<List<Pt>>? {
        val all = strokes.flatten()
        if (all.isEmpty()) return null
        val minX = all.minOf { it.x }
        val minY = all.minOf { it.y }
        val w = max(1f, all.maxOf { it.x } - minX)
        val h = max(1f, all.maxOf { it.y } - minY)
        var scale = widthPt / w
        scale = min(scale, geo.displayHeight * 0.3f / h)
        val originX = geo.displayWidth / 2f - w * scale / 2f
        val originY = geo.displayHeight / 2f - h * scale / 2f
        return strokes.filter { it.isNotEmpty() }.map { s -> s.map { p -> geo.fromDisplay(Pt(originX + (p.x - minX) * scale, originY + (p.y - minY) * scale)) } }
    }
}
