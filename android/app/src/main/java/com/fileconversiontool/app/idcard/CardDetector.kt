package com.fileconversiontool.app.idcard

import android.graphics.Bitmap
import android.graphics.Color
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Finds a card lying on a plain surface in an ordinary photo, without any extra library:
 * everything that differs from the background colour (taken from the picture's border) is the
 * card; its four corners are the extreme points along the diagonals. Returns null when nothing
 * card-shaped stands out, in which case the user places the corners by hand.
 */
object CardDetector {
    private const val WORK_SIZE = 480f

    fun detect(src: Bitmap): List<Pair<Float, Float>>? {
        if (src.width < 16 || src.height < 16) return null
        val scale = min(1f, WORK_SIZE / max(src.width, src.height))
        val w = max(16, (src.width * scale).roundToInt())
        val h = max(16, (src.height * scale).roundToInt())
        val bmp = if (scale < 1f) Bitmap.createScaledBitmap(src, w, h, true) else src
        val px = IntArray(w * h)
        bmp.getPixels(px, 0, w, 0, 0, w, h)
        if (bmp !== src) bmp.recycle()

        val (br, bg, bb) = backgroundColour(px, w, h)
        val diff = IntArray(w * h)
        for (i in px.indices) {
            val c = px[i]
            diff[i] = max(abs(Color.red(c) - br), max(abs(Color.green(c) - bg), abs(Color.blue(c) - bb)))
        }
        // Half of Otsu's split keeps dark parts of a card (a black magnetic stripe, a dark design) attached to the
        // card instead of cutting it in two, while staying above the surface's own texture and noise.
        val threshold = (otsu(diff) / 2).coerceIn(18, 60)
        val mask = BooleanArray(w * h) { diff[it] > threshold }
        val blob = largestBlob(mask, w, h) ?: return null

        val total = w.toLong() * h
        if (blob.area < total * 0.06 || blob.area > total * 0.95) return null
        val quad = listOf(blob.topLeft, blob.topRight, blob.bottomRight, blob.bottomLeft)
        // The outline must really look like a four-sided shape (not a ragged blob)
        val quadArea = polygonArea(quad)
        if (quadArea <= 0.0 || blob.area / quadArea !in 0.78..1.25) return null
        val sides = listOf(dist(quad[0], quad[1]), dist(quad[1], quad[2]), dist(quad[2], quad[3]), dist(quad[3], quad[0]))
        val longSide = (sides[0] + sides[2]) / 2
        val shortSide = (sides[1] + sides[3]) / 2
        val ratio = max(longSide, shortSide) / max(1.0, min(longSide, shortSide))
        if (ratio !in 1.05..2.6) return null
        return quad.map { (it.first / scale) to (it.second / scale) }
    }

    private fun backgroundColour(px: IntArray, w: Int, h: Int): Triple<Int, Int, Int> {
        val strip = max(2, (min(w, h) * 0.03f).toInt())
        val rs = ArrayList<Int>()
        val gs = ArrayList<Int>()
        val bs = ArrayList<Int>()
        for (y in 0 until h) {
            for (x in 0 until w) {
                if (x < strip || y < strip || x >= w - strip || y >= h - strip) {
                    val c = px[y * w + x]
                    rs += Color.red(c); gs += Color.green(c); bs += Color.blue(c)
                }
            }
        }
        fun median(l: ArrayList<Int>): Int { l.sort(); return l[l.size / 2] }
        return Triple(median(rs), median(gs), median(bs))
    }

    private fun otsu(values: IntArray): Int {
        val hist = IntArray(256)
        for (v in values) hist[v.coerceIn(0, 255)]++
        val total = values.size.toDouble()
        var sum = 0.0
        for (i in 0..255) sum += i * hist[i].toDouble()
        var sumB = 0.0
        var wB = 0.0
        var best = 0.0
        var threshold = 40
        for (t in 0..255) {
            wB += hist[t]
            if (wB == 0.0) continue
            val wF = total - wB
            if (wF == 0.0) break
            sumB += t * hist[t].toDouble()
            val mB = sumB / wB
            val mF = (sum - sumB) / wF
            val between = wB * wF * (mB - mF) * (mB - mF)
            if (between > best) { best = between; threshold = t }
        }
        return threshold
    }

    private class Blob(
        val area: Int,
        val topLeft: Pair<Float, Float>, val topRight: Pair<Float, Float>,
        val bottomRight: Pair<Float, Float>, val bottomLeft: Pair<Float, Float>,
    )

    /** Largest 4-connected region of set pixels, with its extreme points along both diagonals. */
    private fun largestBlob(mask: BooleanArray, w: Int, h: Int): Blob? {
        val seen = BooleanArray(w * h)
        val stack = IntArray(w * h)
        var best: Blob? = null
        for (start in mask.indices) {
            if (!mask[start] || seen[start]) continue
            var sp = 0
            stack[sp++] = start
            seen[start] = true
            var area = 0
            var minSum = Int.MAX_VALUE; var maxSum = Int.MIN_VALUE; var minDiff = Int.MAX_VALUE; var maxDiff = Int.MIN_VALUE
            var tl = 0; var br = 0; var tr = 0; var bl = 0
            while (sp > 0) {
                val i = stack[--sp]
                val x = i % w
                val y = i / w
                area++
                val s = x + y
                val d = x - y
                if (s < minSum) { minSum = s; tl = i }
                if (s > maxSum) { maxSum = s; br = i }
                if (d > maxDiff) { maxDiff = d; tr = i }
                if (d < minDiff) { minDiff = d; bl = i }
                if (x > 0 && mask[i - 1] && !seen[i - 1]) { seen[i - 1] = true; stack[sp++] = i - 1 }
                if (x < w - 1 && mask[i + 1] && !seen[i + 1]) { seen[i + 1] = true; stack[sp++] = i + 1 }
                if (y > 0 && mask[i - w] && !seen[i - w]) { seen[i - w] = true; stack[sp++] = i - w }
                if (y < h - 1 && mask[i + w] && !seen[i + w]) { seen[i + w] = true; stack[sp++] = i + w }
            }
            if (best == null || area > best.area) {
                fun p(i: Int) = (i % w).toFloat() to (i / w).toFloat()
                best = Blob(area, p(tl), p(tr), p(br), p(bl))
            }
        }
        return best
    }

    private fun polygonArea(q: List<Pair<Float, Float>>): Double {
        var a = 0.0
        for (i in q.indices) {
            val (x1, y1) = q[i]
            val (x2, y2) = q[(i + 1) % q.size]
            a += x1.toDouble() * y2 - x2.toDouble() * y1
        }
        return abs(a) / 2
    }

    private fun dist(a: Pair<Float, Float>, b: Pair<Float, Float>) = hypot((a.first - b.first).toDouble(), (a.second - b.second).toDouble())
}
