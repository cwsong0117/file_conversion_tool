package com.fileconversiontool.app.pdfedit

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min

/** The grab points of a selected object. LEFT / RIGHT are the side handles of a text box (its width). */
enum class Handle { BODY, TL, TR, BR, BL, LEFT, RIGHT, ROTATE, START, END }

/** Hit testing and direct manipulation of objects, all in page space (points). Pure functions. */
object ObjectOps {
    const val MIN_SIZE = 12f

    // ------------------------------------------------------------------ hit testing
    /** Distance from [p] to the segment a-b. */
    fun distanceToSegment(p: Pt, a: Pt, b: Pt): Float {
        val dx = b.x - a.x
        val dy = b.y - a.y
        val len2 = dx * dx + dy * dy
        if (len2 == 0f) return p.dist(a)
        val t = (((p.x - a.x) * dx + (p.y - a.y) * dy) / len2).coerceIn(0f, 1f)
        return hypot(p.x - (a.x + t * dx), p.y - (a.y + t * dy))
    }

    private fun nearStroke(stroke: List<Pt>, p: Pt, tol: Float): Boolean = when {
        stroke.isEmpty() -> false
        stroke.size == 1 -> stroke[0].dist(p) <= tol
        else -> (0 until stroke.size - 1).any { distanceToSegment(p, stroke[it], stroke[it + 1]) <= tol }
    }

    /** Is [p] on the object? [slop] widens thin things so a finger can hit them. */
    fun hits(o: EditObject, p: Pt, slop: Float): Boolean = when {
        o.removes.isNotEmpty() -> false // the patch over a changed line is part of the page now (undo brings it back)
        o.kind == Kind.INK || o.kind == Kind.LINE || o.kind == Kind.ARROW -> o.points.any { nearStroke(it, p, o.strokeWidth / 2f + slop) }
        else -> o.box.inflate(slop).contains(rotateAround(p, o.box.center, -o.rotation))
    }

    /** The topmost object under [p] (the list is in z-order, last = front). */
    fun topmostAt(objects: List<EditObject>, p: Pt, slop: Float): EditObject? = objects.lastOrNull { hits(it, p, slop) }

    // ------------------------------------------------------------------ handles
    /**
     * Where a handle is on the page. [gap] is how far the rotate handle floats above the top edge; [pad] moves the box
     * handles that far outside the object, so they don't cover it (important for small things like one line of text).
     */
    fun handlePoint(o: EditObject, h: Handle, gap: Float, pad: Float = 0f): Pt {
        val c = o.box.center
        val b = o.box.inflate(pad)
        val local = when (h) {
            Handle.TL -> Pt(b.x0, b.y0)
            Handle.TR -> Pt(b.x1, b.y0)
            Handle.BR -> Pt(b.x1, b.y1)
            Handle.BL -> Pt(b.x0, b.y1)
            Handle.LEFT -> Pt(b.x0, c.y)
            Handle.RIGHT -> Pt(b.x1, c.y)
            Handle.ROTATE -> Pt(c.x, b.y0 - gap)
            Handle.START -> return o.points.firstOrNull()?.firstOrNull() ?: c
            Handle.END -> return o.points.firstOrNull()?.lastOrNull() ?: c
            Handle.BODY -> c
        }
        return rotateAround(local, c, o.rotation)
    }

    /** Which handles an object offers. Pen strokes can only be moved; lines have two end points; text has its sides. */
    fun handlesOf(o: EditObject): List<Handle> = when (o.kind) {
        Kind.INK -> emptyList()
        Kind.LINE, Kind.ARROW -> listOf(Handle.START, Handle.END)
        Kind.TEXT -> listOf(Handle.LEFT, Handle.RIGHT, Handle.ROTATE)
        Kind.NOTE -> emptyList()
        Kind.LINK, Kind.REDACT -> listOf(Handle.TL, Handle.TR, Handle.BR, Handle.BL)
        else -> listOf(Handle.TL, Handle.TR, Handle.BR, Handle.BL, Handle.ROTATE)
    }

    /** The handle within [radius] of [p] (page points), nearest first, or null. */
    fun handleAt(o: EditObject, p: Pt, radius: Float, gap: Float, pad: Float = 0f): Handle? =
        handlesOf(o).map { it to handlePoint(o, it, gap, pad).dist(p) }.filter { it.second <= radius }.minByOrNull { it.second }?.first

    // ------------------------------------------------------------------ manipulation
    fun move(o: EditObject, dx: Float, dy: Float): EditObject =
        o.copy(box = o.box.translate(dx, dy), points = o.points.map { stroke -> stroke.map { Pt(it.x + dx, it.y + dy) } })

    /**
     * Drag a corner handle to [to] (page space). The opposite corner stays where it is on the page, also for rotated
     * objects. Text boxes only change their width (the height follows the text); pictures keep their proportions.
     */
    fun resize(o: EditObject, h: Handle, to: Pt, minSize: Float = MIN_SIZE): EditObject {
        val b = o.box
        val c = b.center
        if (h == Handle.LEFT || h == Handle.RIGHT) return resizeWidth(o, h, to, minSize)
        val (corner, anchor) = when (h) {
            Handle.TL -> Pt(b.x0, b.y0) to Pt(b.x1, b.y1)
            Handle.TR -> Pt(b.x1, b.y0) to Pt(b.x0, b.y1)
            Handle.BR -> Pt(b.x1, b.y1) to Pt(b.x0, b.y0)
            Handle.BL -> Pt(b.x0, b.y1) to Pt(b.x1, b.y0)
            else -> return o
        }
        val local = rotateAround(to, c, -o.rotation)
        var nx = local.x
        var ny = if (o.kind == Kind.TEXT) corner.y else local.y
        if (o.kind == Kind.IMAGE && o.keepAspect && b.width > 0f && b.height > 0f) {
            val s = max(abs(nx - anchor.x) / b.width, abs(ny - anchor.y) / b.height)
            nx = anchor.x + (if (nx >= anchor.x) 1f else -1f) * b.width * s
            ny = anchor.y + (if (ny >= anchor.y) 1f else -1f) * b.height * s
        }
        val minH = if (o.kind == Kind.TEXT) 0f else minSize
        if (abs(nx - anchor.x) < minSize) nx = anchor.x + (if (corner.x >= anchor.x) 1f else -1f) * minSize
        if (abs(ny - anchor.y) < minH) ny = anchor.y + (if (corner.y >= anchor.y) 1f else -1f) * max(minH, 0.0001f)
        val nb = Box.of(anchor, Pt(nx, ny))
        // the box is stored around its own centre, so keep the opposite corner fixed by moving that centre
        return o.copy(box = Box.around(rotateAround(nb.center, c, o.rotation), nb.width, nb.height))
    }

    /** Drag one side of a box; the opposite side stays put on the page, also for turned boxes. */
    private fun resizeWidth(o: EditObject, h: Handle, to: Pt, minSize: Float): EditObject {
        val b = o.box
        val c = b.center
        val local = rotateAround(to, c, -o.rotation)
        val fixed = if (h == Handle.RIGHT) b.x0 else b.x1
        val moving = if (h == Handle.RIGHT) max(local.x, fixed + minSize) else min(local.x, fixed - minSize)
        val nb = Box(min(fixed, moving), b.y0, max(fixed, moving), b.y1)
        return o.copy(box = Box.around(rotateAround(nb.center, c, o.rotation), nb.width, nb.height))
    }

    /** Turn the object so its rotate handle points at [to]; snaps to the right angles. */
    fun rotateTo(o: EditObject, to: Pt): EditObject {
        val c = o.box.center
        var deg = (atan2((to.y - c.y).toDouble(), (to.x - c.x).toDouble()) * 180.0 / PI + 90.0).toFloat()
        deg = ((deg % 360f) + 360f) % 360f
        for (snap in floatArrayOf(0f, 90f, 180f, 270f, 360f)) {
            if (abs(deg - snap) < 4f) deg = snap % 360f
        }
        return o.copy(rotation = deg)
    }

    /** Move one end of a line or arrow. */
    fun moveEnd(o: EditObject, h: Handle, to: Pt): EditObject {
        val s = o.points.firstOrNull() ?: return o
        if (s.size < 2) return o
        val np = if (h == Handle.START) listOf(to, s.last()) else listOf(s.first(), to)
        return o.copy(points = listOf(np), box = strokeBounds(listOf(np), o.strokeWidth))
    }

    /** Resize [o] after its stroke width changed: bounds of stroke objects include half the line width. */
    fun withStrokeWidth(o: EditObject, width: Float): EditObject =
        if (o.kind.isStroke) o.copy(strokeWidth = width, box = strokeBounds(o.points, width)) else o.copy(strokeWidth = width)

    // ------------------------------------------------------------------ creating objects
    fun shape(kind: Kind, a: Pt, b: Pt, color: Int, fill: Int?, width: Float): EditObject = when (kind) {
        Kind.LINE, Kind.ARROW -> {
            val pts = listOf(listOf(a, b))
            EditObject(newObjectId(), kind, strokeBounds(pts, width), color = color, strokeWidth = width, points = pts)
        }
        else -> EditObject(newObjectId(), kind, Box.of(a, b), color = color, fill = fill, strokeWidth = width)
    }

    fun ink(stroke: List<Pt>, color: Int, width: Float): EditObject {
        val pts = listOf(stroke)
        return EditObject(newObjectId(), Kind.INK, strokeBounds(pts, width), color = color, strokeWidth = width, points = pts)
    }

    /**
     * A rectangle for the markers and the whiteout. A highlight multiplies its colour onto the page (like a real
     * marker, the text stays readable) at full strength, both on screen and in the saved annotation.
     */
    fun area(kind: Kind, a: Pt, b: Pt, color: Int): EditObject = EditObject(newObjectId(), kind, Box.of(a, b), color = color, strokeWidth = 1.5f)

    /** Keep a box inside the page, as far as its size allows. */
    fun clampInside(o: EditObject, page: Box): EditObject {
        val b = o.box
        var dx = 0f
        var dy = 0f
        if (b.x1 < page.x0 + 8f) dx = page.x0 + 8f - b.x1
        if (b.x0 > page.x1 - 8f) dx = page.x1 - 8f - b.x0
        if (b.y1 < page.y0 + 8f) dy = page.y0 + 8f - b.y1
        if (b.y0 > page.y1 - 8f) dy = page.y1 - 8f - b.y0
        return if (dx == 0f && dy == 0f) o else move(o, dx, dy)
    }
}
