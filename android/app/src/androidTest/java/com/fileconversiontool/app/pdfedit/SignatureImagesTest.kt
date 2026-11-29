package com.fileconversiontool.app.pdfedit

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/** A photographed signature loses its paper but keeps the ink; drawn strokes are placed upright on any page. */
@RunWith(AndroidJUnit4::class)
class SignatureImagesTest {
    /** Blue ink on paper of the given brightness, with the ink somewhere in the middle. */
    private fun photo(paper: Int): Bitmap {
        val bmp = Bitmap.createBitmap(600, 300, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.drawColor(Color.rgb(paper, paper, paper - 6))
        val ink = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.rgb(20, 40, 120)
            strokeWidth = 10f
        }
        c.drawLine(150f, 180f, 250f, 110f, ink)
        c.drawLine(250f, 110f, 300f, 190f, ink)
        c.drawLine(300f, 190f, 450f, 120f, ink)
        return bmp
    }

    @Test
    fun paperBecomesTransparentAndThePictureIsCroppedToTheInk() {
        for (paper in intArrayOf(250, 190)) { // bright paper and a dim photo
            val out = SignatureImages.removeBackground(photo(paper))
            assertTrue("cropped to the ink, got ${out.width}x${out.height}", out.width in 300..325 && out.height in 85..105)
            assertTrue(out.hasAlpha())
            assertEquals("the paper at the corner is gone (paper $paper)", 0, Color.alpha(out.getPixel(0, 0)))
            var solid = 0
            var clear = 0
            for (y in 0 until out.height step 2) for (x in 0 until out.width step 2) {
                val a = Color.alpha(out.getPixel(x, y))
                if (a == 255) solid++
                if (a == 0) clear++
            }
            assertTrue("ink stays solid: $solid", solid > 300)
            assertTrue("most of the crop is transparent: $clear", clear > solid * 3)
        }
    }

    @Test
    fun drawnStrokesAreCentredAndScaledToTheRequestedWidth() {
        val geo = PageGeometry(0f, 0f, 595f, 842f, 0)
        val strokes = listOf(listOf(Pt(100f, 300f), Pt(500f, 200f)), listOf(Pt(300f, 250f), Pt(300f, 350f)))
        val placed = SignatureImages.fitStrokes(strokes, geo, 170f)
        assertNotNull(placed)
        val all = placed!!.flatten()
        assertEquals(170f, all.maxOf { it.x } - all.minOf { it.x }, 0.01f)
        assertEquals(595f / 2f, (all.maxOf { it.x } + all.minOf { it.x }) / 2f, 0.01f)
        // on a page rotated by 90 degrees the signature still reads left to right on screen
        val rotated = SignatureImages.fitStrokes(strokes, PageGeometry(0f, 0f, 595f, 842f, 90), 170f)!!
        val onScreen = rotated.flatten().map { PageGeometry(0f, 0f, 595f, 842f, 90).toDisplay(it) }
        assertEquals(170f, onScreen.maxOf { it.x } - onScreen.minOf { it.x }, 0.01f)
        assertNull(SignatureImages.fitStrokes(emptyList(), geo, 170f))
    }
}
