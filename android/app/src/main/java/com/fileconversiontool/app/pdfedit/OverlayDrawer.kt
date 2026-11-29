package com.fileconversiontool.app.pdfedit

import android.graphics.BlendMode
import android.graphics.Canvas
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.sin

/** Text layout shared by drawing, hit testing and box sizing, so what you see is what is saved. Units: points. */
object TextLayouts {
    fun typefaceOf(o: EditObject): Typeface {
        val style = when {
            o.bold && o.italic -> Typeface.BOLD_ITALIC
            o.bold -> Typeface.BOLD
            o.italic -> Typeface.ITALIC
            else -> Typeface.NORMAL
        }
        return Typeface.create(o.font.android, style)
    }

    fun paintOf(o: EditObject): TextPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = o.color
        textSize = o.fontSize
        typeface = typefaceOf(o)
        isUnderlineText = o.underline
    }

    fun layout(o: EditObject): StaticLayout {
        val width = max(1, ceil(o.box.width).toInt())
        val align = when (o.align) {
            ALIGN_CENTER -> Layout.Alignment.ALIGN_CENTER
            ALIGN_RIGHT -> Layout.Alignment.ALIGN_OPPOSITE
            else -> Layout.Alignment.ALIGN_NORMAL
        }
        val text = o.text.ifEmpty { " " }
        return StaticLayout.Builder.obtain(text, 0, text.length, paintOf(o), width)
            .setAlignment(align)
            .setLineSpacing(0f, 1.1f)
            .setIncludePad(false)
            .build()
    }

    /** The same object with a box that is exactly as tall as its text (its top edge stays put, also when turned). */
    fun fitted(o: EditObject): EditObject {
        val h = layout(o).height.toFloat().coerceAtLeast(o.fontSize)
        if (abs(h - o.box.height) < 0.01f) return o
        val c = o.box.center
        val newCentre = rotateAround(Pt(c.x, o.box.y0 + h / 2f), c, o.rotation)
        return o.copy(box = Box.around(newCentre, o.box.width, h))
    }
}

/**
 * Draws editor objects with Android's [Canvas]. The very same code paints the on-screen preview and the overlay that is
 * stamped into the saved PDF (a PdfDocument page), which is what keeps "what you see" and "what you get" identical.
 * The canvas units are PDF points with the origin at the top-left of the unrotated page.
 */
class OverlayDrawer(private val images: ImageStore?) {
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val bitmapPaint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)

    /** [forSave] leaves out what becomes a real PDF annotation (markers, notes): those are added separately. */
    fun draw(canvas: Canvas, objects: List<EditObject>, forSave: Boolean) {
        for (o in objects) {
            if (forSave && o.kind.isAnnotation) continue
            drawOne(canvas, o)
        }
    }

    private fun drawOne(canvas: Canvas, o: EditObject) {
        val checkpoint = canvas.save()
        val c = o.box.center
        if (!o.kind.isStroke && o.rotation != 0f) canvas.rotate(o.rotation, c.x, c.y)
        if (o.opacity < 0.999f && o.kind != Kind.HIGHLIGHT) {
            val b = o.box.inflate(o.strokeWidth + 6f)
            canvas.saveLayerAlpha(b.x0, b.y0, b.x1, b.y1, (o.opacity * 255f).toInt().coerceIn(0, 255))
        }
        val r = RectF(o.box.x0, o.box.y0, o.box.x1, o.box.y1)
        when (o.kind) {
            Kind.TEXT -> {
                if (o.text.isNotEmpty()) {
                    canvas.translate(o.box.x0, o.box.y0)
                    TextLayouts.layout(o).draw(canvas)
                }
            }
            Kind.IMAGE -> {
                val bmp = images?.get(o.imageKey)
                if (bmp != null) {
                    canvas.drawBitmap(bmp, null, r, bitmapPaint)
                } else {
                    fill.color = 0xFFCBD5E1.toInt()
                    canvas.drawRect(r, fill)
                }
            }
            Kind.RECT, Kind.ELLIPSE -> {
                if (o.fill != null) {
                    fill.color = o.fill
                    if (o.kind == Kind.RECT) canvas.drawRect(r, fill) else canvas.drawOval(r, fill)
                }
                if (o.strokeWidth > 0f) {
                    stroke.color = o.color
                    stroke.strokeWidth = o.strokeWidth
                    // keep the outline inside the box so the box is also the visible extent
                    val inset = o.strokeWidth / 2f
                    val sr = RectF(r.left + inset, r.top + inset, r.right - inset, r.bottom - inset)
                    if (o.kind == Kind.RECT) canvas.drawRect(sr, stroke) else canvas.drawOval(sr, stroke)
                }
            }
            Kind.LINE, Kind.ARROW -> {
                val s = o.points.firstOrNull()
                if (s != null && s.size >= 2) {
                    stroke.color = o.color
                    stroke.strokeWidth = o.strokeWidth
                    canvas.drawLine(s.first().x, s.first().y, s.last().x, s.last().y, stroke)
                    if (o.kind == Kind.ARROW) arrowHead(canvas, s.first(), s.last(), o.strokeWidth)
                }
            }
            Kind.INK -> {
                stroke.color = o.color
                stroke.strokeWidth = o.strokeWidth
                for (s in o.points) canvas.drawPath(inkPath(s), stroke)
            }
            Kind.WHITEOUT -> {
                fill.color = 0xFFFFFFFF.toInt()
                canvas.drawRect(r, fill)
            }
            Kind.HIGHLIGHT -> {
                fill.color = o.color
                fill.blendMode = BlendMode.MULTIPLY // like a real marker: the text underneath stays readable
                canvas.drawRect(r, fill)
                fill.blendMode = null
            }
            Kind.UNDERLINE, Kind.STRIKEOUT -> {
                stroke.color = o.color
                stroke.strokeWidth = o.strokeWidth.coerceAtLeast(1.2f)
                val y = if (o.kind == Kind.UNDERLINE) r.bottom - stroke.strokeWidth else (r.top + r.bottom) / 2f
                canvas.drawLine(r.left, y, r.right, y, stroke)
            }
            Kind.NOTE -> noteIcon(canvas, r, o.color)
            Kind.REDACT -> {
                fill.color = 0xFF000000.toInt()
                canvas.drawRect(r, fill)
            }
            Kind.LINK -> linkBox(canvas, r) // only on screen: saved as a real link annotation
        }
        canvas.restoreToCount(checkpoint)
    }

    private fun linkBox(canvas: Canvas, r: RectF) {
        fill.color = 0x221D4ED8
        canvas.drawRect(r, fill)
        stroke.color = 0xFF1D4ED8.toInt()
        stroke.strokeWidth = 0.8f
        stroke.pathEffect = DashPathEffect(floatArrayOf(4f, 3f), 0f)
        canvas.drawRect(r, stroke)
        stroke.pathEffect = null
    }

    private fun arrowHead(canvas: Canvas, a: Pt, b: Pt, width: Float) {
        val angle = atan2(b.y - a.y, b.x - a.x)
        val len = max(10f, width * 4f)
        for (spread in floatArrayOf(-0.45f, 0.45f)) {
            canvas.drawLine(b.x, b.y, b.x - len * cos(angle + spread), b.y - len * sin(angle + spread), stroke)
        }
    }

    /** A pen stroke as a smooth curve through the midpoints of the recorded points. */
    private fun inkPath(s: List<Pt>): Path {
        val p = Path()
        if (s.isEmpty()) return p
        p.moveTo(s[0].x, s[0].y)
        if (s.size == 1) {
            p.lineTo(s[0].x + 0.01f, s[0].y) // a dot, drawn by the round cap
            return p
        }
        for (i in 1 until s.size - 1) {
            p.quadTo(s[i].x, s[i].y, (s[i].x + s[i + 1].x) / 2f, (s[i].y + s[i + 1].y) / 2f)
        }
        p.lineTo(s.last().x, s.last().y)
        return p
    }

    private fun noteIcon(canvas: Canvas, r: RectF, color: Int) {
        fill.color = color
        canvas.drawRoundRect(r, 3f, 3f, fill)
        stroke.color = 0x66000000
        stroke.strokeWidth = 1f
        canvas.drawRoundRect(r, 3f, 3f, stroke)
        stroke.color = 0xAA000000.toInt()
        for (i in 1..3) {
            val y = r.top + r.height() * (0.25f * i)
            canvas.drawLine(r.left + r.width() * 0.2f, y, r.right - r.width() * 0.2f, y, stroke)
        }
    }
}
