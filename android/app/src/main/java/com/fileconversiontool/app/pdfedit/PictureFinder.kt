package com.fileconversiontool.app.pdfedit

import android.graphics.Bitmap
import android.graphics.Matrix
import android.graphics.Path
import android.graphics.PointF
import com.tom_roush.pdfbox.contentstream.PDFGraphicsStreamEngine
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.graphics.image.PDImage
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max

/** Finds the pictures a PDF page itself draws, so one can be removed or moved. */
object PictureFinder {
    class Found(val box: Box, val rotation: Float, val bitmap: Bitmap)

    /** The topmost picture under [point] (page space), or null. Pictures covering the whole page (scans) are left alone. */
    fun pictureAt(doc: PDDocument, pageIndex: Int, point: Pt): Found? {
        val page = doc.getPage(pageIndex)
        val geo = PageGeometry.of(page)
        val engine = Collector(page, geo)
        engine.processPage(page)
        val hit = engine.placed.lastOrNull { p ->
            p.box.width > 8f && p.box.height > 8f && p.box.width * p.box.height < geo.width * geo.height * 0.9f &&
                p.box.contains(rotateAround(point, p.box.center, -p.rotation))
        } ?: return null
        var bitmap = runCatching { hit.image.image }.getOrNull() ?: return null
        val longest = max(bitmap.width, bitmap.height)
        if (longest > 2400) bitmap = Bitmap.createScaledBitmap(bitmap, bitmap.width * 2400 / longest, bitmap.height * 2400 / longest, true)
        if (hit.mirrored) bitmap = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, Matrix().apply { setScale(1f, -1f) }, true)
        return Found(hit.box, hit.rotation, bitmap)
    }

    private class Placed(val box: Box, val rotation: Float, val mirrored: Boolean, val image: PDImage)

    private class Collector(page: PDPage, private val geo: PageGeometry) : PDFGraphicsStreamEngine(page) {
        val placed = mutableListOf<Placed>()

        override fun drawImage(pdImage: PDImage) {
            if (pdImage.isStencil) return
            val m = graphicsState.currentTransformationMatrix
            // the picture fills the unit square: (0,0) bottom left ... (1,1) top right, in user space
            fun corner(u: Float, v: Float): Pt {
                val x = m.scaleX * u + m.shearX * v + m.translateX
                val y = m.shearY * u + m.scaleY * v + m.translateY
                return Pt(x - geo.x0, geo.y0 + geo.height - y)
            }
            val topLeft = corner(0f, 1f)
            val topRight = corner(1f, 1f)
            val bottomLeft = corner(0f, 0f)
            val bottomRight = corner(1f, 0f)
            val across = topRight - topLeft
            val down = bottomLeft - topLeft
            val width = hypot(across.x, across.y)
            val height = hypot(down.x, down.y)
            if (width <= 0f || height <= 0f) return
            val angle = Math.toDegrees(atan2(across.y, across.x).toDouble()).toFloat()
            val centre = (topLeft + topRight + bottomLeft + bottomRight) * 0.25f
            val mirrored = across.x * down.y - across.y * down.x < 0f
            placed += Placed(Box.around(centre, width, height), (angle + 360f) % 360f, mirrored, pdImage)
        }

        private var current = PointF()

        override fun appendRectangle(p0: PointF, p1: PointF, p2: PointF, p3: PointF) {}
        override fun clip(windingRule: Path.FillType) {}
        override fun moveTo(x: Float, y: Float) {
            current = PointF(x, y)
        }
        override fun lineTo(x: Float, y: Float) {
            current = PointF(x, y)
        }
        override fun curveTo(x1: Float, y1: Float, x2: Float, y2: Float, x3: Float, y3: Float) {
            current = PointF(x3, y3)
        }
        override fun getCurrentPoint(): PointF = current
        override fun closePath() {}
        override fun endPath() {}
        override fun strokePath() {}
        override fun fillPath(windingRule: Path.FillType) {}
        override fun fillAndStrokePath(windingRule: Path.FillType) {}
        override fun shadingFill(shadingName: COSName) {}
    }
}
