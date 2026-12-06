package com.fileconversiontool.app

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.ParcelFileDescriptor
import androidx.activity.ComponentActivity
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.fileconversiontool.app.core.AppSettings
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.ui.ScanScreen
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.Collections

/** "Scan to PDF": pages from several scans, their order, one PDF or a PDF per page, and the screen. */
@RunWith(AndroidJUnit4::class)
class ScanInstrumentedTest {
    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val ctx get() = rule.activity.applicationContext
    private val dir by lazy { File(ctx.cacheDir, "scan_test").apply { mkdirs() } }
    private val saved = mutableListOf<SavedFile>()

    @After
    fun tearDown() {
        saved.forEach { runCatching { ctx.contentResolver.delete(it.uri, null, null) } }
        dir.deleteRecursively()
    }

    // ------------------------------------------------------------------ helpers
    /** A "scanned page": a JPEG filled with one colour, like the scanner hands back. */
    private fun page(name: String, color: Int, width: Int = 600, height: Int = 800): File {
        val file = File(dir, name)
        val bmp = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).apply { eraseColor(color) }
        file.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 90, it) }
        return file
    }

    private fun newViewModel(): ScanViewModel {
        lateinit var vm: ScanViewModel
        rule.runOnUiThread { vm = ScanViewModel(rule.activity.application) }
        return vm
    }

    private fun add(vm: ScanViewModel, vararg files: File, expect: Int) {
        rule.runOnUiThread { vm.addPages(files.map { Uri.fromFile(it) }) }
        rule.waitUntil(15_000) { !vm.adding && vm.pages.size == expect }
    }

    private fun save(vm: ScanViewModel, settings: AppSettings = AppSettings()): List<SavedFile> {
        var reported: List<SavedFile>? = null
        rule.runOnUiThread { vm.save(settings) { reported = it } }
        rule.waitUntil(20_000) { !vm.saving && vm.saved.isNotEmpty() }
        saved += vm.saved
        assertEquals("the saved files are handed on (for Recent files)", vm.saved, reported)
        return vm.saved
    }

    private fun copy(file: SavedFile): File {
        val out = File(dir, "check-${System.nanoTime()}.pdf")
        ctx.contentResolver.openInputStream(file.uri)!!.use { input -> out.outputStream().use { input.copyTo(it) } }
        return out
    }

    /** Each page's size in points and the colour in its middle. */
    private fun pages(pdf: File): List<Triple<Int, Int, Int>> =
        ParcelFileDescriptor.open(pdf, ParcelFileDescriptor.MODE_READ_ONLY).use { pfd ->
            PdfRenderer(pfd).use { renderer ->
                (0 until renderer.pageCount).map { i ->
                    renderer.openPage(i).use { p ->
                        val bmp = Bitmap.createBitmap(p.width / 2, p.height / 2, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.WHITE) }
                        p.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                        Triple(p.width, p.height, bmp.getPixel(bmp.width / 2, bmp.height / 2))
                    }
                }
            }
        }

    private fun assertColor(expected: Int, actual: Int) {
        val ok = listOf(Color::red, Color::green, Color::blue).all { channel -> kotlin.math.abs(channel(expected) - channel(actual)) < 40 }
        assertTrue("expected #%06X, got #%06X".format(expected and 0xFFFFFF, actual and 0xFFFFFF), ok)
    }

    private fun ByteArray.contains(part: ByteArray): Boolean {
        outer@ for (i in 0..size - part.size) {
            for (j in part.indices) if (this[i + j] != part[j]) continue@outer
            return true
        }
        return false
    }

    // ------------------------------------------------------------------ view model
    @Test
    fun pagesFromSeveralScansAreSavedAsOnePdfInTheChosenOrder() {
        val red = page("red.jpg", Color.RED)
        val green = page("green.jpg", Color.GREEN)
        val blue = page("blue.jpg", Color.BLUE)
        val vm = newViewModel()
        add(vm, red, green, expect = 2)   // first scan: two sheets
        add(vm, blue, expect = 3)         // "Scan more": one more sheet
        assertTrue("small pictures for the list", vm.pages.all { it.thumbnail.height <= 400 && it.thumbnail.width <= 300 })

        rule.runOnUiThread {
            vm.move(vm.pages[2], -2)      // the blue page first
            vm.move(vm.pages[0], -1)      // already first: nothing happens
        }
        assertEquals(1, vm.outputCount)
        val files = save(vm)
        assertEquals(1, files.size)
        assertTrue(files[0].name, Regex("""Scan \d{4}-\d\d-\d\d \d\d\.\d\d( \(\d+\))?\.pdf""").matches(files[0].name))
        assertEquals("application/pdf", files[0].mime)

        val pdf = copy(files[0])
        val result = pages(pdf)
        assertEquals(3, result.size)
        // A4 is 595.28 × 841.89 pt; PdfRenderer reports whole points
        assertTrue("A4 pages (the default setting): ${result.map { it.first to it.second }}", result.all { (w, h, _) -> w == 595 && h in 841..842 })
        assertColor(Color.BLUE, result[0].third)
        assertColor(Color.RED, result[1].third)
        assertColor(Color.GREEN, result[2].third)
        assertTrue("the scanner's JPEG goes in unchanged (no second compression)", pdf.readBytes().contains(red.readBytes()))

        assertTrue("the pages are cleared once saved", vm.pages.isEmpty())
        assertTrue("and their working copies deleted", File(ctx.cacheDir, "scan").listFiles().orEmpty().isEmpty())
    }

    @Test
    fun eachPageCanBecomeItsOwnPdf() {
        val vm = newViewModel()
        add(vm, page("one.jpg", Color.RED), page("two.jpg", Color.BLUE, width = 900, height = 600), expect = 2)
        rule.runOnUiThread { vm.onePdf = false }
        assertEquals(2, vm.outputCount)
        val files = save(vm, AppSettings(pdfPageSize = "letter"))
        assertEquals(2, files.size)
        assertTrue(files[0].name, files[0].name.endsWith(" - page 1.pdf"))
        assertTrue(files[1].name, files[1].name.endsWith(" - page 2.pdf"))
        val first = pages(copy(files[0]))
        val second = pages(copy(files[1]))
        assertEquals(1, first.size)
        assertEquals(1, second.size)
        assertEquals("Letter, upright", 612 to 792, first[0].first to first[0].second)
        assertEquals("Letter, turned for a wide page", 792 to 612, second[0].first to second[0].second)
        assertColor(Color.RED, first[0].third)
        assertColor(Color.BLUE, second[0].third)
    }

    @Test
    fun pagesThatCannotBeReadAreSkippedAndReported() {
        val vm = newViewModel()
        val messages = Collections.synchronizedList(mutableListOf<String>())
        val listener = CoroutineScope(Dispatchers.Default)
        listener.launch { vm.messages.collect { messages += it } }
        rule.waitUntil(5_000) { vm.messages.subscriptionCount.value > 0 }
        try {
            val missing = File(dir, "gone.jpg")
            val notAPicture = File(dir, "notes.jpg").apply { writeText("not a picture") }
            add(vm, missing, notAPicture, page("ok.jpg", Color.GREEN), expect = 1)
            rule.waitUntil(5_000) { messages.isNotEmpty() }
            assertEquals(listOf("2 scanned pages could not be read"), messages.toList())
            assertEquals("no copies left of the pages that failed", 1, File(ctx.cacheDir, "scan").listFiles().orEmpty().size)
            rule.runOnUiThread { vm.discard() }
            assertTrue(vm.pages.isEmpty())
            assertTrue(File(ctx.cacheDir, "scan").listFiles().orEmpty().isEmpty())
            rule.runOnUiThread { vm.save(AppSettings()) {} }
            assertFalse("nothing to save", vm.saving)
        } finally {
            listener.cancel()
        }
    }

    // ------------------------------------------------------------------ the screen
    @Test
    fun theScreenLetsYouChooseOnePdfOrSeparatePdfs() {
        val vm = newViewModel()
        add(vm, page("a.jpg", Color.RED), page("b.jpg", Color.GREEN), expect = 2)
        var scans = 0
        var saves = 0
        rule.setContent {
            MaterialTheme {
                ScanScreen(vm, onBack = {}, onScan = { scans++ }, onSave = { saves++ }, onOpen = {}, onShare = {}, onFinished = {})
            }
        }
        rule.onNodeWithText("2 pages scanned").assertExists()
        rule.onNodeWithText("All 2 pages go into one PDF file.").assertExists()
        rule.onNodeWithText("Save PDF").performClick()
        assertEquals(1, saves)

        rule.onNodeWithText("Separate PDFs").performClick()
        assertFalse(vm.onePdf)
        rule.onNodeWithText("Save 2 PDFs").assertExists()
        rule.onNodeWithText("Each page becomes its own PDF file (2 files).").assertExists()

        val second = vm.pages[1]
        rule.onNodeWithContentDescription("Move page 2 up").performClick()
        rule.waitForIdle()
        assertEquals(second, vm.pages[0])

        rule.onNodeWithText("Scan more").performClick()
        assertEquals(1, scans)

        rule.onNodeWithContentDescription("Remove page 1").performClick()
        rule.waitForIdle()
        assertEquals(1, vm.pages.size)
        rule.onNodeWithText("1 page scanned").assertExists()
        rule.onNodeWithText("Save as").assertDoesNotExist()
        rule.onNodeWithText("Save PDF").assertExists()

        rule.onNodeWithText("Discard").performClick()
        rule.onNodeWithText("Discard the scanned pages?").assertExists()
        rule.onNode(hasText("Discard") and hasAnyAncestor(isDialog())).performClick()
        rule.waitForIdle()
        assertTrue(vm.pages.isEmpty())
        rule.onNodeWithText("Start scanning").performClick()
        assertEquals(2, scans)
    }
}
