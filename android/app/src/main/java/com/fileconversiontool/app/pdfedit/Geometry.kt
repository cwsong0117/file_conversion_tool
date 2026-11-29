package com.fileconversiontool.app.pdfedit

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

// Pure Kotlin on purpose (no android.* classes), so all the coordinate maths can be unit-tested on the JVM.

data class Pt(val x: Float, val y: Float) {
    operator fun plus(o: Pt) = Pt(x + o.x, y + o.y)
    operator fun minus(o: Pt) = Pt(x - o.x, y - o.y)
    operator fun times(k: Float) = Pt(x * k, y * k)
    fun dist(o: Pt): Float = hypot(x - o.x, y - o.y)
}

data class Box(val x0: Float, val y0: Float, val x1: Float, val y1: Float) {
    val width: Float get() = x1 - x0
    val height: Float get() = y1 - y0
    val center: Pt get() = Pt((x0 + x1) / 2f, (y0 + y1) / 2f)

    fun contains(p: Pt) = p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1
    fun translate(dx: Float, dy: Float) = Box(x0 + dx, y0 + dy, x1 + dx, y1 + dy)
    fun inflate(d: Float) = Box(x0 - d, y0 - d, x1 + d, y1 + d)
    fun union(o: Box) = Box(min(x0, o.x0), min(y0, o.y0), max(x1, o.x1), max(y1, o.y1))

    companion object {
        fun of(a: Pt, b: Pt) = Box(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))
        fun around(c: Pt, w: Float, h: Float) = Box(c.x - w / 2f, c.y - h / 2f, c.x + w / 2f, c.y + h / 2f)
    }
}

/** Rotate [p] around [c] by [deg] degrees, clockwise on screen (y points down), like Canvas.rotate. */
fun rotateAround(p: Pt, c: Pt, deg: Float): Pt {
    if (deg == 0f) return p
    val r = deg * (PI / 180.0)
    val cs = cos(r).toFloat()
    val sn = sin(r).toFloat()
    val dx = p.x - c.x
    val dy = p.y - c.y
    return Pt(c.x + dx * cs - dy * sn, c.y + dx * sn + dy * cs)
}

/**
 * The visible, *unrotated* area of a page in PDF user space (points) plus the page's /Rotate.
 *
 * Editor objects live in "page space": points measured from the top-left corner of this box, y pointing down,
 * before /Rotate is applied (exactly like the desktop PDF Editor). Rotation is only a display transform.
 */
class PageGeometry(val x0: Float, val y0: Float, val width: Float, val height: Float, val rotation: Int) {
    /** Size of the page as shown on screen (after /Rotate). */
    val displayWidth: Float get() = if (rotation % 180 == 0) width else height
    val displayHeight: Float get() = if (rotation % 180 == 0) height else width

    /** Page-space point -> point on the displayed (rotated) page, both in points from the top-left corner. */
    fun toDisplay(p: Pt): Pt = when (rotation) {
        90 -> Pt(height - p.y, p.x)
        180 -> Pt(width - p.x, height - p.y)
        270 -> Pt(p.y, width - p.x)
        else -> p
    }

    fun fromDisplay(d: Pt): Pt = when (rotation) {
        90 -> Pt(d.y, height - d.x)
        180 -> Pt(width - d.x, height - d.y)
        270 -> Pt(width - d.y, d.x)
        else -> d
    }

    val pageBox: Box get() = Box(0f, 0f, width, height)

    /** The same page turned a further [degrees] clockwise (the editor's "rotate page"). */
    fun turned(degrees: Int): PageGeometry = PageGeometry(x0, y0, width, height, Math.floorMod(rotation + degrees, 360))

    companion object // PageGeometry.of(PDPage) lives next to the PDFBox code, so this file stays JVM-testable
}

/** Page space <-> screen pixels for one page: the page's /Rotate, then [scale] pixels per point, then the offset of the displayed page. */
class ViewMap(val geo: PageGeometry, val scale: Float, val ox: Float, val oy: Float) {
    fun toScreen(p: Pt): Pt {
        val d = geo.toDisplay(p)
        return Pt(ox + d.x * scale, oy + d.y * scale)
    }

    fun fromScreen(s: Pt): Pt = geo.fromDisplay(Pt((s.x - ox) / scale, (s.y - oy) / scale))

    fun pxToPt(px: Float): Float = px / scale
}
