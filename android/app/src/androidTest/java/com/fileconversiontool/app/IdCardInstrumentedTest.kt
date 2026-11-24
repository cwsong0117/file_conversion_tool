package com.fileconversiontool.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.fileconversiontool.app.idcard.CardDetector
import com.fileconversiontool.app.idcard.IdCard
import com.fileconversiontool.app.idcard.Perspective
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.io.FileOutputStream
import kotlin.math.abs

@RunWith(AndroidJUnit4::class)
class IdCardInstrumentedTest {
    private val ctx = InstrumentationRegistry.getInstrumentation().targetContext
    private val blue = Color.rgb(30, 60, 200)
    private val red = Color.rgb(220, 30, 30)

    private fun card(w: Int, h: Int, top: Int = red, body: Int = blue) = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also {
        val c = Canvas(it)
        val p = Paint().apply { color = body }
        c.drawRect(0f, 0f, w.toFloat(), h.toFloat(), p)
        p.color = top
        c.drawRect(0f, 0f, w.toFloat(), h * 0.2f, p)
    }

    private fun near(actual: Int, expected: Int, tol: Int = 70) =
        abs(Color.red(actual) - Color.red(expected)) < tol && abs(Color.green(actual) - Color.green(expected)) < tol && abs(Color.blue(actual) - Color.blue(expected)) < tol

    private fun hex(c: Int) = "#" + Integer.toHexString(c)

    @Test fun frontAndBackSitOnTheTopAndBottomHalfAtRealSize() {
        val (size, places) = IdCard.plan(listOf(card(1011, 638), card(1011, 638)), IdCard.Options())
        assertEquals(210f, size.first, 0.01f); assertEquals(297f, size.second, 0.01f)
        assertEquals(2, places.size)
        for (p in places) {
            assertEquals(85.60f, p.w, 0.01f); assertEquals(53.98f, p.h, 0.01f)
            assertEquals((210f - 85.6f) / 2, p.x, 0.01f)
            assertEquals(3.18f, p.radius, 0.01f)
        }
        assertTrue(places[0].y + places[0].h < 297f / 2 && places[1].y > 297f / 2)
    }

    @Test fun largeSizeAndLetterPage() {
        val (size, places) = IdCard.plan(listOf(card(1011, 638), card(1011, 638)), IdCard.Options(page = "letter", size = "large"))
        assertEquals(215.9f, size.first, 0.01f); assertEquals(279.4f, size.second, 0.01f)
        assertEquals(215.9f - 30f, places[0].w, 0.01f)   // as wide as the page allows
        assertTrue(places[0].h * 2 + 10 + 30 <= 279.4f + 0.01f)
        assertEquals(places[0].w / places[0].h, 1011f / 638f, 0.01f)
    }

    @Test fun squareCornersWhenRoundingIsOff() {
        val (_, places) = IdCard.plan(listOf(card(1011, 638)), IdCard.Options(rounded = false))
        assertEquals(0f, places[0].radius, 0f)
    }

    @Test fun uprightCardKeepsItsOrientation() {
        val (_, places) = IdCard.plan(listOf(card(638, 1011)), IdCard.Options())
        assertEquals(53.98f, places[0].w, 0.01f); assertEquals(85.60f, places[0].h, 0.01f)
    }

    @Test fun renderedPageShowsBothCards() {
        val page = IdCard.renderPage(listOf(card(1011, 638, top = red, body = blue), card(1011, 638, top = blue, body = red)), IdCard.Options(), dpi = 50)
        assertEquals(413, page.width); assertEquals(585, page.height)
        val cx = page.width / 2
        val px = 50 / 25.4f
        val frontBody = page.getPixel(cx, ((15f + 64.25f) * px + 8).toInt())
        val backBody = page.getPixel(cx, ((153.5f + 64.25f) * px + 8).toInt())
        assertTrue("front body should be blue, was ${hex(frontBody)}", near(frontBody, blue))
        assertTrue("back body should be red, was ${hex(backBody)}", near(backBody, red))
        assertEquals(Color.WHITE, page.getPixel(5, 5))
        assertEquals("gap between the cards stays white", Color.WHITE, page.getPixel(cx, (148f * px).toInt()))
    }

    @Test fun pdfOpensAndShowsBothCardsAtTheRightPlaces() {
        val file = File(ctx.cacheDir, "id_test.pdf")
        FileOutputStream(file).use { IdCard.writePdf(listOf(card(1500, 946, red, blue), card(1500, 946, blue, red)), IdCard.Options(), it) }
        ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY).use { pfd ->
            PdfRenderer(pfd).use { r ->
                assertEquals(1, r.pageCount)
                r.openPage(0).use { p ->
                    assertEquals(595, p.width)
                    assertTrue("A4 is 841.9 pt high, was ${p.height}", abs(p.height - 842) <= 1)
                    val b = Bitmap.createBitmap(p.width, p.height, Bitmap.Config.ARGB_8888)
                    b.eraseColor(Color.WHITE)
                    p.render(b, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    val mm = 72f / 25.4f
                    val front = b.getPixel(b.width / 2, ((15f + 64.25f) * mm + 10).toInt())
                    val back = b.getPixel(b.width / 2, ((153.5f + 64.25f) * mm + 10).toInt())
                    assertTrue("front body blue, was ${hex(front)}", near(front, blue))
                    assertTrue("back body red, was ${hex(back)}", near(back, red))
                    // the card is 85.6 mm wide: the pixel 2 mm outside its left edge is white, 2 mm inside is card colour
                    val y = ((15f + 64.25f) * mm + 10).toInt()
                    val leftEdge = (210f - 85.6f) / 2 * mm
                    assertEquals(Color.WHITE, b.getPixel((leftEdge - 2 * mm).toInt(), y))
                    assertTrue(near(b.getPixel((leftEdge + 2 * mm).toInt(), y), blue))
                }
            }
        }
        file.delete()
    }

    @Test fun cornersAreStraightenedFromATiltedPhoto() {
        val source = card(856, 540)
        val photo = Bitmap.createBitmap(2000, 1500, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(photo)
        canvas.drawColor(Color.rgb(95, 70, 45))
        val quad = listOf(520f to 330f, 1480f to 410f, 1430f to 1020f, 470f to 950f)
        val m = Matrix()
        m.setPolyToPoly(
            floatArrayOf(0f, 0f, 856f, 0f, 856f, 540f, 0f, 540f), 0,
            floatArrayOf(quad[0].first, quad[0].second, quad[1].first, quad[1].second, quad[2].first, quad[2].second, quad[3].first, quad[3].second), 0, 4,
        )
        canvas.drawBitmap(source, m, Paint(Paint.FILTER_BITMAP_FLAG))
        val out = Perspective.warp(photo, quad)
        assertTrue("card shape, was ${out.width}x${out.height}", abs(out.width.toFloat() / out.height - IdCard.ID1_RATIO) < 0.02f)
        assertTrue(near(out.getPixel(out.width / 2, (out.height * 0.1).toInt()), red, 50))
        assertTrue(near(out.getPixel(out.width / 2, (out.height * 0.6).toInt()), blue, 50))
        for ((x, y) in listOf(4 to 4, out.width - 5 to 4, out.width - 5 to out.height - 5, 4 to out.height - 5)) {
            val px = out.getPixel(x, y)
            assertTrue("corner pixel ($x,$y) must be card colour, not table: ${hex(px)}", near(px, red, 60) || near(px, blue, 60))
        }
    }

    /** A noisy "table" photo with a card pasted in perspective at [quad] (TL, TR, BR, BL in picture pixels). */
    private fun photoWithCard(quad: List<Pair<Float, Float>>, table: Int = Color.rgb(95, 70, 45), card: Bitmap = card(856, 540)): Bitmap {
        val w = 2000
        val h = 1500
        val rnd = java.util.Random(7)
        val pixels = IntArray(w * h) {
            val n = rnd.nextInt(41) - 20
            Color.rgb((Color.red(table) + n).coerceIn(0, 255), (Color.green(table) + n).coerceIn(0, 255), (Color.blue(table) + n).coerceIn(0, 255))
        }
        val photo = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        photo.setPixels(pixels, 0, w, 0, 0, w, h)
        val m = Matrix()
        m.setPolyToPoly(
            floatArrayOf(0f, 0f, card.width.toFloat(), 0f, card.width.toFloat(), card.height.toFloat(), 0f, card.height.toFloat()), 0,
            floatArrayOf(quad[0].first, quad[0].second, quad[1].first, quad[1].second, quad[2].first, quad[2].second, quad[3].first, quad[3].second), 0, 4,
        )
        Canvas(photo).drawBitmap(card, m, Paint(Paint.FILTER_BITMAP_FLAG))
        return photo
    }

    private fun maxCornerError(found: List<Pair<Float, Float>>, truth: List<Pair<Float, Float>>) =
        truth.maxOf { t -> found.minOf { f -> kotlin.math.hypot(f.first - t.first, f.second - t.second) } }

    @Test fun findsATiltedCardOnATable() {
        val truth = listOf(520f to 330f, 1480f to 410f, 1430f to 1020f, 470f to 950f)
        val found = CardDetector.detect(photoWithCard(truth))
        assertTrue("card must be found", found != null)
        val err = maxCornerError(found!!, truth)
        assertTrue("corners should be within 3% of the picture width, worst error ${err}px", err < 60f)
        assertEquals("corners come back as TL, TR, BR, BL", truth[0].first, found[0].first, 60f)
        assertTrue(found[1].first > found[0].first && found[2].second > found[1].second && found[3].first < found[2].first)
    }

    @Test fun findsAWhiteCardOnADarkTableAndStronglyRotatedCards() {
        val white = card(856, 540, top = Color.rgb(235, 235, 240), body = Color.rgb(250, 250, 252))
        val dark = Color.rgb(30, 32, 36)
        for (angle in listOf(-25.0, 0.0, 18.0)) {
            val a = Math.toRadians(angle)
            val cx = 1000f
            val cy = 750f
            val truth = listOf(-470f to -300f, 470f to -300f, 470f to 300f, -470f to 300f).map { (x, y) ->
                (cx + x * Math.cos(a) - y * Math.sin(a)).toFloat() to (cy + x * Math.sin(a) + y * Math.cos(a)).toFloat()
            }
            val found = CardDetector.detect(photoWithCard(truth, table = dark, card = white))
            assertTrue("card at $angle degrees must be found", found != null)
            val err = maxCornerError(found!!, truth)
            assertTrue("at $angle degrees the worst corner error was ${err}px", err < 60f)
        }
    }

    @Test fun aDarkStripeAcrossTheCardDoesNotSplitIt() {
        // like the back of a real card: coloured header, a black magnetic stripe edge to edge, light body
        val back = Bitmap.createBitmap(856, 540, Bitmap.Config.ARGB_8888)
        Canvas(back).apply {
            val p = Paint()
            p.color = Color.rgb(245, 235, 220); drawRect(0f, 0f, 856f, 540f, p)
            p.color = Color.rgb(40, 90, 170); drawRect(0f, 0f, 856f, 90f, p)
            p.color = Color.rgb(25, 25, 25); drawRect(0f, 130f, 856f, 230f, p)
        }
        val truth = listOf(640f to 420f, 1520f to 300f, 1590f to 860f, 700f to 990f)
        val found = CardDetector.detect(photoWithCard(truth, card = back))
        assertTrue("card must be found", found != null)
        val err = maxCornerError(found!!, truth)
        assertTrue("the whole card (header included) must be found, worst corner error ${err}px", err < 60f)
    }

    @Test fun anEmptyTableHasNoCard() {
        val plain = photoWithCard(listOf(0f to 0f, 1f to 0f, 1f to 1f, 0f to 1f))
        assertTrue("nothing card-shaped on the table", CardDetector.detect(plain) == null)
    }

    @Test fun detectedCornersStraightenIntoAnUprightCard() {
        val truth = listOf(520f to 330f, 1480f to 410f, 1430f to 1020f, 470f to 950f)
        val photo = photoWithCard(truth)
        val out = Perspective.landscape(Perspective.warp(photo, CardDetector.detect(photo)!!))
        assertTrue(abs(out.width.toFloat() / out.height - IdCard.ID1_RATIO) < 0.03f)
        assertTrue("top strip is red", near(out.getPixel(out.width / 2, (out.height * 0.1).toInt()), red, 60))
        assertTrue("body is blue", near(out.getPixel(out.width / 2, (out.height * 0.6).toInt()), blue, 60))
        for ((x, y) in listOf(10 to 10, out.width - 11 to 10, out.width - 11 to out.height - 11, 10 to out.height - 11)) {
            val px = out.getPixel(x, y)
            assertTrue("pixel ($x,$y) must be card colour, not table: ${hex(px)}", near(px, red, 70) || near(px, blue, 70))
        }
    }

    @Test fun cornersAreOrderedClockwiseFromTopLeft() {
        val shuffled = listOf(900f to 800f, 100f to 100f, 100f to 800f, 900f to 100f)
        assertEquals(listOf(100f to 100f, 900f to 100f, 900f to 800f, 100f to 800f), Perspective.order(shuffled))
    }

    @Test fun uprightCardsAreTurnedLandscapeAndRotationWorks() {
        val up = Perspective.landscape(card(638, 1011))
        assertTrue(up.width > up.height)
        val landscape = card(1011, 638)
        assertTrue(Perspective.landscape(landscape).width == 1011)
        val r = Perspective.rotate(landscape, 90)
        assertEquals(638 to 1011, r.width to r.height)
        assertEquals(landscape.width to landscape.height, Perspective.rotate(landscape, 360).let { it.width to it.height })
    }
}
