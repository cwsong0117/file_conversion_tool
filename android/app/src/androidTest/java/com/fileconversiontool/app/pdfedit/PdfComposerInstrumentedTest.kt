package com.fileconversiontool.app.pdfedit

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import com.tom_roush.pdfbox.pdmodel.font.PDType1Font
import com.tom_roush.pdfbox.text.PDFTextStripper
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.math.abs
import kotlin.math.ceil

/** Saves every kind of object into a real PDF and re-reads the result with independent readers (PDFBox text, PdfRenderer pixels). */
@RunWith(AndroidJUnit4::class)
class PdfComposerInstrumentedTest {
    private val ctx: Context = InstrumentationRegistry.getInstrumentation().targetContext
    private val dir = File(ctx.cacheDir, "composer_test").apply { mkdirs() }
    private val images = ImageStore(File(dir, "images"))

    @Before
    fun setUp() {
        PDFBoxResourceLoader.init(ctx)
    }

    @After
    fun tearDown() {
        images.clear()
        dir.deleteRecursively()
    }

    private fun sourcePdf(name: String, rotation: Int): File {
        val file = File(dir, name)
        PDDocument().use { doc ->
            val page = PDPage(PDRectangle.A4)
            page.rotation = rotation
            doc.addPage(page)
            PDPageContentStream(doc, page).use { cs ->
                cs.beginText()
                cs.setFont(PDType1Font.HELVETICA_BOLD, 18f)
                cs.newLineAtOffset(72f, 780f)
                cs.showText("ORIGINAL TEXT")
                cs.endText()
                cs.setNonStrokingColor(0f, 0f, 0f) // a black marker the whiteout must hide: page space (300,300)-(360,330)
                cs.addRect(300f, 841.89f - 330f, 60f, 30f)
                cs.fill()
            }
            doc.addPage(PDPage(PDRectangle.LETTER)) // a second page that stays untouched
            doc.save(file)
        }
        return file
    }

    private fun objects(): List<EditObject> {
        val solid = Bitmap.createBitmap(40, 30, Bitmap.Config.ARGB_8888).also { it.eraseColor(Color.rgb(20, 60, 220)) }
        val key = images.put(solid)
        return listOf(
            EditObject(newObjectId(), Kind.RECT, Box(100f, 100f, 200f, 160f), fill = Color.RED, strokeWidth = 0f),
            EditObject(newObjectId(), Kind.ELLIPSE, Box(250f, 100f, 350f, 160f), fill = Color.rgb(0, 170, 0), strokeWidth = 0f),
            ObjectOps.shape(Kind.LINE, Pt(100f, 200f), Pt(300f, 200f), Color.BLUE, null, 6f),
            ObjectOps.ink(listOf(Pt(100f, 230f), Pt(200f, 230f), Pt(300f, 230f)), Color.MAGENTA, 6f),
            ObjectOps.area(Kind.WHITEOUT, Pt(295f, 295f), Pt(365f, 335f), Color.WHITE),
            TextLayouts.fitted(EditObject(newObjectId(), Kind.TEXT, Box(72f, 400f, 372f, 430f), text = "Hello World 안녕하세요", fontSize = 24f)),
            EditObject(newObjectId(), Kind.IMAGE, Box(100f, 450f, 200f, 525f), imageKey = key),
            ObjectOps.area(Kind.HIGHLIGHT, Pt(100f, 560f), Pt(300f, 580f), Color.YELLOW),
            ObjectOps.area(Kind.UNDERLINE, Pt(100f, 600f), Pt(300f, 620f), Color.RED),
            ObjectOps.area(Kind.STRIKEOUT, Pt(100f, 640f), Pt(300f, 660f), Color.BLUE),
            EditObject(newObjectId(), Kind.NOTE, Box(400f, 100f, 424f, 124f), color = Color.rgb(255, 213, 79), text = "A sticky note"),
        )
    }

    private class Shot(val bmp: Bitmap, val g: PageGeometry, val scale: Float) {
        fun at(x: Float, y: Float): Int {
            val d = g.toDisplay(Pt(x, y))
            return bmp.getPixel((d.x * scale).toInt(), (d.y * scale).toInt())
        }
    }

    private fun render(file: File, geometry: PageGeometry, scale: Float = 2f): Shot {
        ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY).use { pfd ->
            PdfRenderer(pfd).use { r ->
                r.openPage(0).use { p ->
                    val bmp = Bitmap.createBitmap(ceil((geometry.displayWidth + 1) * scale).toInt(), ceil((geometry.displayHeight + 1) * scale).toInt(), Bitmap.Config.ARGB_8888)
                    bmp.eraseColor(Color.WHITE)
                    p.render(bmp, null, Matrix().apply { setScale(scale, scale) }, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    return Shot(bmp, geometry, scale)
                }
            }
        }
    }

    private fun near(expected: Int, actual: Int, tol: Int = 40): Boolean =
        abs(Color.red(expected) - Color.red(actual)) <= tol && abs(Color.green(expected) - Color.green(actual)) <= tol && abs(Color.blue(expected) - Color.blue(actual)) <= tol

    private fun checkSavedPage(rotation: Int) {
        val src = sourcePdf("src_$rotation.pdf", rotation)
        val out = File(dir, "out_$rotation.pdf")
        val state = DocState.withObjects(objects(), emptyList())
        PdfComposer.compose(src, state, images, out)

        val g = PageGeometry(0f, 0f, PDRectangle.A4.width, PDRectangle.A4.height, rotation)
        val shot = render(out, g)
        fun assertColor(name: String, x: Float, y: Float, expected: Int) =
            assertTrue("$name at ($x,$y) rotation $rotation: expected #%06X got #%06X".format(expected and 0xFFFFFF, shot.at(x, y) and 0xFFFFFF), near(expected, shot.at(x, y)))
        assertColor("filled rectangle", 150f, 130f, Color.RED)
        assertColor("filled ellipse", 300f, 130f, Color.rgb(0, 170, 0))
        assertColor("line", 200f, 200f, Color.BLUE)
        assertColor("pen stroke", 200f, 230f, Color.MAGENTA)
        assertColor("whiteout hides the original marker", 330f, 315f, Color.WHITE)
        assertColor("picture", 150f, 487f, Color.rgb(20, 60, 220))
        assertColor("outside everything stays white", 450f, 700f, Color.WHITE)

        PDDocument.load(out).use { doc ->
            assertEquals("page count", 2, doc.numberOfPages)
            // on rotated pages PDFBox may put every letter on its own line, so compare without white space
            val text = PDFTextStripper().apply { startPage = 1; endPage = 1 }.getText(doc).filterNot { it.isWhitespace() }
            assertTrue("original text kept: $text", text.contains("ORIGINALTEXT"))
            assertTrue("added text: $text", text.contains("HelloWorld"))
            assertTrue("added Korean text: $text", text.contains("안녕하세요"))
            val subtypes = doc.getPage(0).annotations.map { it.subtype }
            assertEquals(listOf("Highlight", "Underline", "StrikeOut", "Text"), subtypes)
            assertEquals("A sticky note", doc.getPage(0).annotations.last().contents)
            val highlight = doc.getPage(0).annotations.first() as com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationTextMarkup
            assertEquals("the highlight is saved as strong as it looks on screen", 1f, highlight.constantOpacity, 0.001f)
            assertEquals("the untouched page has no annotations", 0, doc.getPage(1).annotations.size)
        }
    }

    @Test
    fun everyKindIsSavedWhereItWasPlaced() = checkSavedPage(0)

    @Test
    fun rotatedPagesGetTheSameResult() {
        checkSavedPage(90)
        checkSavedPage(270)
    }

    @Test
    fun nothingEditedGivesAnEquivalentPdf() {
        val src = sourcePdf("plain.pdf", 0)
        val out = File(dir, "plain_out.pdf")
        PdfComposer.compose(src, DocState.withObjects(emptyList(), emptyList()), images, out)
        PDDocument.load(out).use { doc ->
            assertEquals(2, doc.numberOfPages)
            assertTrue(PDFTextStripper().getText(doc).contains("ORIGINAL TEXT"))
        }
    }

    @Test
    fun transparentObjectsBlendWithThePage() {
        val src = sourcePdf("alpha.pdf", 0)
        val out = File(dir, "alpha_out.pdf")
        val half = EditObject(newObjectId(), Kind.RECT, Box(100f, 100f, 200f, 160f), fill = Color.RED, strokeWidth = 0f, opacity = 0.5f)
        PdfComposer.compose(src, DocState.withObjects(listOf(half), emptyList()), images, out)
        val shot = render(out, PageGeometry(0f, 0f, PDRectangle.A4.width, PDRectangle.A4.height, 0))
        val c = shot.at(150f, 130f)
        assertTrue("50%% red over white is pink, got #%06X".format(c and 0xFFFFFF), Color.red(c) > 230 && Color.green(c) in 100..160 && Color.blue(c) in 100..160)
    }
}
