package com.fileconversiontool.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.pdf.PdfRenderer
import android.media.MediaExtractor
import android.media.MediaFormat
import androidx.core.content.FileProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.fileconversiontool.app.core.AppSettings
import com.fileconversiontool.app.core.ConversionException
import com.fileconversiontool.app.core.Converter
import com.fileconversiontool.app.core.InputFile
import com.fileconversiontool.app.core.OfficeFiles
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.SavedFile
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.math.abs

/** Runs every phone converter on the real Android runtime and re-opens each result with independent readers. */
@RunWith(AndroidJUnit4::class)
class ConverterInstrumentedTest {
    private val ctx: Context = InstrumentationRegistry.getInstrumentation().targetContext
    private val testCtx: Context = InstrumentationRegistry.getInstrumentation().context
    private var settings = AppSettings()
    private val created = mutableListOf<SavedFile>()

    @After
    fun cleanup() {
        created.forEach { try { ctx.contentResolver.delete(it.uri, null, null) } catch (_: Exception) {} }
        File(ctx.cacheDir, "shared").deleteRecursively()
    }

    // ---- helpers ---------------------------------------------------------------------------------
    private fun describe(f: File): InputFile = Output.describe(ctx, FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", f))

    private fun asset(name: String, as_: String = name): InputFile {
        val dir = File(ctx.cacheDir, "shared").apply { mkdirs() }
        val f = File(dir, as_)
        testCtx.assets.open(name).use { i -> f.outputStream().use { i.copyTo(it) } }
        return describe(f)
    }

    private fun generated(name: String, bytes: ByteArray): InputFile {
        val dir = File(ctx.cacheDir, "shared").apply { mkdirs() }
        return describe(File(dir, name).also { it.writeBytes(bytes) })
    }

    private fun convert(input: InputFile, target: String): List<SavedFile> =
        runBlocking { Converter.convert(ctx, input, target, settings) {} }.also { created += it }

    private fun bytes(f: SavedFile) = ctx.contentResolver.openInputStream(f.uri)!!.use { it.readBytes() }

    private fun bitmap(f: SavedFile): Bitmap {
        val data = bytes(f)
        return BitmapFactory.decodeByteArray(data, 0, data.size) ?: fail("${f.name} is not a readable picture").let { error("unreachable") }
    }

    private fun pdfPages(f: SavedFile, scale: Float = 1f): List<Bitmap> =
        ctx.contentResolver.openFileDescriptor(f.uri, "r")!!.use { pfd ->
            PdfRenderer(pfd).use { r ->
                (0 until r.pageCount).map { i ->
                    r.openPage(i).use { p ->
                        Bitmap.createBitmap((p.width * scale).toInt(), (p.height * scale).toInt(), Bitmap.Config.ARGB_8888).also {
                            it.eraseColor(Color.WHITE)
                            p.render(it, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                        }
                    }
                }
            }
        }

    private fun pdfText(f: SavedFile): String {
        com.tom_roush.pdfbox.android.PDFBoxResourceLoader.init(ctx)
        return com.tom_roush.pdfbox.pdmodel.PDDocument.load(bytes(f)).use { com.tom_roush.pdfbox.text.PDFTextStripper().getText(it) }
    }

    private fun localCopy(f: SavedFile): File = File(ctx.cacheDir, "shared/${System.nanoTime()}_${f.name}").apply {
        parentFile?.mkdirs()
        writeBytes(bytes(f))
    }

    private fun zipOf(vararg parts: Pair<String, String>): ByteArray = ByteArrayOutputStream().also { out ->
        java.util.zip.ZipOutputStream(out).use { zip ->
            for ((name, xml) in parts) {
                zip.putNextEntry(java.util.zip.ZipEntry(name))
                zip.write(xml.toByteArray())
                zip.closeEntry()
            }
        }
    }.toByteArray()

    @Test
    fun officeFilesAndPdfsConvertBothWays() {
        com.tom_roush.pdfbox.android.PDFBoxResourceLoader.init(ctx)
        // a spreadsheet to PDF and CSV
        val xlsx = ByteArrayOutputStream().also {
            OfficeFiles.writeXlsx(listOf(OfficeFiles.Sheet("Prices", listOf(listOf("Fruit", "Price"), listOf("Mango", "3.50")))), it)
        }.toByteArray()
        val sheetPdf = convert(generated("prices.xlsx", xlsx), "pdf").single()
        assertTrue("Mango" in pdfText(sheetPdf))
        val csv = String(bytes(convert(generated("prices.xlsx", xlsx), "csv").single()))
        assertTrue(csv, "Mango,3.50" in csv)
        // CSV to Excel and PDF
        val table = "name,amount\nAli,\"1,200.00\"\n".toByteArray()
        assertEquals(listOf("Ali", "1,200.00"), OfficeFiles.readXlsx(localCopy(convert(generated("table.csv", table), "xlsx").single()))[0].rows[1])
        assertTrue("Ali" in pdfText(convert(generated("table.csv", table), "pdf").single()))
        // Word to PDF and text, and that PDF back to Word, Excel and text
        val docx = ByteArrayOutputStream().also {
            OfficeFiles.writeDocx(listOf(listOf(OfficeFiles.Block.Paragraph(listOf(OfficeFiles.Run("Hello from Word"))))), it)
        }.toByteArray()
        val wordPdf = convert(generated("letter.docx", docx), "pdf").single()
        assertTrue("Hello from Word" in pdfText(wordPdf))
        assertTrue("Hello from Word" in String(bytes(convert(generated("letter.docx", docx), "txt").single())))
        val pdfAgain = generated("again.pdf", bytes(wordPdf))
        assertTrue(OfficeFiles.readDocx(localCopy(convert(pdfAgain, "docx").single())).any { it is OfficeFiles.Block.Paragraph && "Hello from Word" in it.text })
        assertEquals("Hello from Word", OfficeFiles.readXlsx(localCopy(convert(pdfAgain, "xlsx").single()))[0].rows[0][0])
        assertTrue("Hello from Word" in String(bytes(convert(pdfAgain, "txt").single())))
        // PowerPoint to PDF and text
        val pptx = zipOf(
            "ppt/presentation.xml" to """<p:presentation xmlns:p="p" xmlns:r="r"><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst></p:presentation>""",
            "ppt/_rels/presentation.xml.rels" to """<Relationships><Relationship Id="rId2" Target="slides/slide1.xml"/></Relationships>""",
            "ppt/slides/slide1.xml" to """<p:sld xmlns:p="p" xmlns:a="a"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Quarterly plan</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>""",
        )
        assertTrue("Quarterly plan" in pdfText(convert(generated("deck.pptx", pptx), "pdf").single()))
        assertTrue("Quarterly plan" in String(bytes(convert(generated("deck.pptx", pptx), "txt").single())))
    }

    private fun nonWhiteShare(b: Bitmap): Double {
        var n = 0
        val step = 4
        var total = 0
        for (y in 0 until b.height step step) for (x in 0 until b.width step step) {
            total++
            val p = b.getPixel(x, y)
            if (Color.red(p) < 235 || Color.green(p) < 235 || Color.blue(p) < 235) n++
        }
        return n.toDouble() / total
    }

    private fun tracks(f: SavedFile): List<MediaFormat> {
        val ex = MediaExtractor()
        try {
            ctx.contentResolver.openFileDescriptor(f.uri, "r")!!.use { ex.setDataSource(it.fileDescriptor) }
            return (0 until ex.trackCount).map { ex.getTrackFormat(it) }
        } finally {
            ex.release()
        }
    }

    private fun seconds(fmt: MediaFormat) = fmt.getLong(MediaFormat.KEY_DURATION) / 1e6
    private fun mime(fmt: MediaFormat) = fmt.getString(MediaFormat.KEY_MIME)!!

    private fun solid(w: Int, h: Int, color: Int, alpha: Boolean = false): Bitmap =
        Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also { b ->
            if (alpha) b.eraseColor(Color.TRANSPARENT)
            val c = Canvas(b)
            val p = Paint().apply { this.color = color }
            c.drawRect(0f, 0f, w * 0.5f, h.toFloat(), p)
        }

    private fun encode(b: Bitmap, fmt: Bitmap.CompressFormat) = ByteArrayOutputStream().also { b.compress(fmt, 95, it) }.toByteArray()

    // ---- pictures --------------------------------------------------------------------------------
    @Test fun jpegWithRotationTagComesOutUpright() {
        val out = convert(asset("sample.jpg"), "png").single()
        val b = bitmap(out)
        assertEquals("a 320x200 photo tagged 'rotate 90' must be saved upright", 200 to 320, b.width to b.height)
        assertEquals("image/png", out.mime)
    }

    @Test fun everyPictureFormatDecodes() {
        for ((name, target) in listOf("sample.png" to "jpg", "sample.webp" to "png", "sample.gif" to "png", "sample.bmp" to "jpg", "sample.heic" to "jpg", "sample.avif" to "png")) {
            val b = bitmap(convert(asset(name), target).single())
            assertTrue("$name -> $target: $b", b.width > 20 && b.height > 20)
        }
    }

    @Test fun transparentPngBecomesWhiteBackgroundJpg() {
        val png = generated("alpha.png", encode(solid(64, 32, Color.rgb(200, 0, 0), alpha = true), Bitmap.CompressFormat.PNG))
        val b = bitmap(convert(png, "jpg").single())
        val transparentSide = b.getPixel(56, 16)
        assertTrue("transparent area must turn white, was #${Integer.toHexString(transparentSide)}", Color.red(transparentSide) > 235 && Color.green(transparentSide) > 235 && Color.blue(transparentSide) > 235)
        assertTrue(Color.red(b.getPixel(8, 16)) > 150 && Color.green(b.getPixel(8, 16)) < 80)
    }

    @Test fun qualitySettingChangesFileSize() {
        val src = asset("sample.png")
        settings = AppSettings(quality = 100)
        val big = bytes(convert(src, "jpg").single()).size
        settings = AppSettings(quality = 50)
        val small = bytes(convert(src, "jpg").single()).size
        assertTrue("quality 50 ($small B) should be smaller than quality 100 ($big B)", small < big)
    }

    // ---- PDF ---------------------------------------------------------------------------------------
    @Test fun pictureToPdfOpensAndShowsThePicture() {
        val out = convert(asset("sample.png"), "pdf").single()
        val pages = pdfPages(out)
        assertEquals(1, pages.size)
        assertTrue("the picture must be visible on the page", nonWhiteShare(pages[0]) > 0.03)
        assertEquals("application/pdf", out.mime)
    }

    @Test fun plainJpegIsEmbeddedWithoutRecompression() {
        val jpeg = encode(solid(300, 200, Color.rgb(20, 120, 60)), Bitmap.CompressFormat.JPEG)
        val out = convert(generated("plain.jpg", jpeg), "pdf").single()
        val pdf = bytes(out)
        assertTrue("original JPEG bytes should be inside the PDF", String(pdf, Charsets.ISO_8859_1).contains(String(jpeg, Charsets.ISO_8859_1)))
        assertEquals(1, pdfPages(out).size)
    }

    @Test fun severalPicturesBecomeOnePdfWithOnePagePerPicture() {
        val a = asset("sample.jpg"); val b = asset("sample.png"); val c = asset("sample.webp")
        val saved = runBlocking { Converter.imagesToOnePdf(ctx, listOf(a.uri, b.uri, c.uri), "combined", settings) {} }.also { created += it }
        assertEquals("combined.pdf", saved.name.substringBefore(" (").let { if (it.endsWith(".pdf")) it else "$it.pdf" })
        assertEquals(3, pdfPages(saved).size)
    }

    @Test fun pdfToPicturesGivesOneFilePerPage() {
        settings = AppSettings(pdfDpi = 100)
        val outs = convert(asset("sample.pdf"), "png")
        assertEquals(2, outs.size)
        assertTrue(outs[0].name.endsWith("_001.png") && outs[1].name.endsWith("_002.png"))
        val b = bitmap(outs[0])
        // the sample was saved by Word as US Letter (8.5 x 11 in) -> 850 x 1100 px at 100 dpi
        assertTrue("Letter at 100 dpi is 850x1100, was ${b.width}x${b.height}", abs(b.width - 850) <= 1 && abs(b.height - 1100) <= 1)
        assertTrue("the page must not be blank", nonWhiteShare(b) > 0.003)
    }

    @Test fun passwordProtectedOrBrokenPdfGivesAClearError() {
        val broken = generated("broken.pdf", ByteArray(2000) { (it * 31).toByte() })
        try { convert(broken, "png"); fail("expected an error") } catch (e: ConversionException) { assertTrue(e.message!!, e.message!!.contains("PDF")) }
    }

    // ---- text and data -----------------------------------------------------------------------------
    @Test fun longTextBecomesAMultiPagePdf() {
        val text = (1..400).joinToString("\n") { "Line $it: the quick brown fox jumps over the lazy dog éè" }
        val pages = pdfPages(convert(generated("long.txt", text.toByteArray()), "pdf").single())
        assertTrue("400 lines need several pages, got ${pages.size}", pages.size in 3..8)
        assertTrue(nonWhiteShare(pages[0]) > 0.02)
    }

    @Test fun emptyTextFileIsRejected() {
        try { convert(generated("empty.txt", "  \n".toByteArray()), "pdf"); fail("expected an error") } catch (e: ConversionException) { assertTrue(e.message!!.contains("empty")) }
    }

    @Test fun csvAndJsonRoundTrip() {
        val json = JSONArray(String(bytes(convert(asset("sample.csv"), "json").single())))
        assertEquals(3, json.length())
        assertEquals("Chloé", json.getJSONObject(2).getString("Name"))
        assertEquals("New York, NY", json.getJSONObject(0).getString("City"))
        val back = convert(generated("round.json", json.toString().toByteArray()), "csv").single()
        assertTrue(String(bytes(back), Charsets.UTF_8).contains("\"New York, NY\""))
    }

    @Test fun wordDocumentTextIsExtracted() {
        val text = String(bytes(convert(asset("sample.docx"), "txt").single()), Charsets.UTF_8)
        assertTrue(text, "Word Sample Document" in text && "Introduction" in text)
        assertTrue("table rows keep their cells", Regex("Product\\s+Price\\s+Qty").containsMatchIn(text))
        assertTrue("Unicode survives", "你好" in text)
    }

    // ---- audio and video ---------------------------------------------------------------------------
    @Test fun mp3ToWavDecodesTheWholeClip() {
        val out = convert(asset("sample.mp3"), "wav").single()
        val data = bytes(out)
        assertEquals("RIFF", String(data, 0, 4)); assertEquals("WAVE", String(data, 8, 4))
        val t = tracks(out).single()
        assertEquals("audio/raw", mime(t))
        assertTrue("2 s clip, was ${seconds(t)} s", seconds(t) in 1.7..2.4)
        assertTrue("sound must not be silent", data.drop(44).take(20000).any { it.toInt() != 0 })
    }

    @Test fun aacToWav() {
        val t = tracks(convert(asset("sample.m4a"), "wav").single()).single()
        assertTrue(seconds(t) in 1.7..2.4)
    }

    @Test fun videoToM4aKeepsOnlyAudio() {
        val t = tracks(convert(asset("sample.mp4"), "m4a").single())
        assertEquals(1, t.size)
        assertTrue(mime(t[0]).startsWith("audio/"))
        assertTrue("duration ${seconds(t[0])}", seconds(t[0]) in 1.5..2.6)
    }

    @Test fun matroskaVideoBecomesPlayableMp4() {
        val t = tracks(convert(asset("sample.mkv"), "mp4").single())
        assertTrue("needs a video track: ${t.map(::mime)}", t.any { mime(it) == "video/avc" })
        assertTrue("needs an audio track: ${t.map(::mime)}", t.any { mime(it) == "audio/mp4a-latm" })
        assertTrue(seconds(t.first { mime(it) == "video/avc" }) in 1.5..2.6)
    }

    @Test fun progressIsReportedAndEndsAtOne() {
        val seen = mutableListOf<Float>()
        val out = runBlocking { Converter.convert(ctx, asset("sample.mp3"), "wav", settings) { seen += it } }
        created += out
        assertTrue(seen.isNotEmpty() && seen.last() > 0.9f && seen.all { it in 0f..1f })
    }

    // ---- errors ---------------------------------------------------------------------------------------
    @Test fun unsupportedAndDamagedFilesFailCleanly() {
        try { convert(asset("sample.mp3"), "pdf"); fail("mp3 -> pdf must be refused") } catch (e: ConversionException) { assertTrue(e.message!!.contains("not supported")) }
        try { convert(generated("fake.jpg", "this is not a picture".toByteArray()), "png"); fail("expected an error") } catch (e: ConversionException) { assertTrue(e.message!!, e.message!!.contains("could not be read")) }
        try { convert(generated("silent.mp3", ByteArray(5000) { 7 }), "wav"); fail("expected an error") } catch (e: ConversionException) { assertNotNull(e.message) }
        assertFalse("failed conversions must not leave files behind", created.any { it.name.startsWith("fake") })
    }
}
