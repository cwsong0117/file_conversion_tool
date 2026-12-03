package com.fileconversiontool.app

import android.app.Application
import android.net.Uri
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.fileconversiontool.app.core.ConversionException
import com.fileconversiontool.app.core.PdfMerge
import com.fileconversiontool.app.core.SavedFile
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.PDResources
import com.tom_roush.pdfbox.pdmodel.PageMode
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import com.tom_roush.pdfbox.pdmodel.encryption.AccessPermission
import com.tom_roush.pdfbox.pdmodel.encryption.StandardProtectionPolicy
import com.tom_roush.pdfbox.pdmodel.font.PDType1Font
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.outline.PDDocumentOutline
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.outline.PDOutlineItem
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDAcroForm
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDTextField
import com.tom_roush.pdfbox.text.PDFTextStripper
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** "Combine PDFs": order, bookmarks, protected files, forms, and the screen's view model. */
@RunWith(AndroidJUnit4::class)
class PdfMergeInstrumentedTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val ctx = instrumentation.targetContext
    private val dir = File(ctx.cacheDir, "merge_test").apply { mkdirs() }

    @Before
    fun setUp() {
        PDFBoxResourceLoader.init(ctx)
    }

    @After
    fun tearDown() {
        dir.deleteRecursively()
    }

    // ------------------------------------------------------------------ helpers
    private fun pdf(name: String, vararg pages: String, password: String? = null, build: (PDDocument) -> Unit = {}): File {
        val file = File(dir, name)
        PDDocument().use { doc ->
            for (text in pages) {
                val page = PDPage(PDRectangle.A4)
                doc.addPage(page)
                PDPageContentStream(doc, page).use { cs ->
                    cs.beginText()
                    cs.setFont(PDType1Font.HELVETICA, 18f)
                    cs.newLineAtOffset(72f, 700f)
                    cs.showText(text)
                    cs.endText()
                }
            }
            build(doc)
            if (password != null) {
                doc.protect(StandardProtectionPolicy(password, password, AccessPermission()).apply { encryptionKeyLength = 128 })
            }
            doc.save(file)
        }
        return file
    }

    private fun texts(file: File): List<String> = PDDocument.load(file).use { doc ->
        (1..doc.numberOfPages).map { p -> PDFTextStripper().apply { startPage = p; endPage = p }.getText(doc).trim() }
    }

    private fun marks(file: File): List<PdfMerge.Mark> = PDDocument.load(file).use { PdfMerge.bookmarks(it) }

    private fun withChapter(doc: PDDocument) {
        val outline = PDDocumentOutline()
        val item = PDOutlineItem()
        item.title = "Chapter 2"
        item.setDestination(doc.getPage(1))
        outline.addLast(item)
        doc.documentCatalog.documentOutline = outline
    }

    private fun formPdf(name: String, value: String): File = pdf(name, "Form") { doc ->
        val form = PDAcroForm(doc)
        doc.documentCatalog.acroForm = form
        form.defaultResources = PDResources().apply { put(COSName.getPDFName("Helv"), PDType1Font.HELVETICA) }
        form.defaultAppearance = "/Helv 12 Tf 0 g"
        val field = PDTextField(form)
        field.partialName = "name"
        val widget = field.widgets[0]
        widget.rectangle = PDRectangle(72f, 600f, 200f, 20f)
        widget.page = doc.getPage(0)
        doc.getPage(0).annotations.add(widget)
        form.fields.add(field)
        field.value = value
    }

    private fun waitFor(what: String, timeoutMs: Long = 20_000, check: () -> Boolean) {
        val end = SystemClock.uptimeMillis() + timeoutMs
        while (!check()) {
            if (SystemClock.uptimeMillis() > end) fail("Timed out waiting for $what")
            SystemClock.sleep(50)
        }
    }

    // ------------------------------------------------------------------ PdfMerge
    @Test
    fun joinsTheFilesInTheOrderGiven() {
        val a = pdf("a.pdf", "A1")
        val b = pdf("b.pdf", "B1", "B2")
        val c = pdf("c.pdf", "C1")
        val out = File(dir, "out.pdf")
        val progress = mutableListOf<Float>()
        val pages = PdfMerge.merge(listOf(PdfMerge.Part(c, "c"), PdfMerge.Part(a, "a"), PdfMerge.Part(b, "b")), out, false, progress = { progress += it })
        assertEquals(4, pages)
        assertEquals(listOf("C1", "A1", "B1", "B2"), texts(out))
        assertEquals(1f, progress.last())
        assertTrue("progress only goes up", progress.zipWithNext().all { (x, y) -> y >= x })
    }

    @Test
    fun eachFileGetsABookmarkAndKeepsItsOwnUnderIt() {
        val a = pdf("a.pdf", "A1")
        val b = pdf("b.pdf", "B1", "B2", build = ::withChapter)
        val c = pdf("c.pdf", "C1")
        val out = File(dir, "out.pdf")
        PdfMerge.merge(listOf(PdfMerge.Part(a, "First"), PdfMerge.Part(b, "Second"), PdfMerge.Part(c, "Third")), out, true)
        assertEquals(
            listOf(PdfMerge.Mark("First", 0, 0), PdfMerge.Mark("Second", 0, 1), PdfMerge.Mark("Chapter 2", 1, 2), PdfMerge.Mark("Third", 0, 3)),
            marks(out),
        )
        PDDocument.load(out).use { assertEquals(PageMode.USE_OUTLINES, it.documentCatalog.pageMode) }
    }

    @Test
    fun withoutFileBookmarksTheFilesOwnBookmarksMoveToTheirNewPages() {
        val a = pdf("a.pdf", "A1")
        val b = pdf("b.pdf", "B1", "B2", build = ::withChapter)
        val out = File(dir, "out.pdf")
        PdfMerge.merge(listOf(PdfMerge.Part(a, "a"), PdfMerge.Part(b, "b")), out, false)
        assertEquals(listOf(PdfMerge.Mark("Chapter 2", 0, 2)), marks(out))
        val plain = File(dir, "plain.pdf")
        PdfMerge.merge(listOf(PdfMerge.Part(a, "a"), PdfMerge.Part(a, "a")), plain, false)
        PDDocument.load(plain).use { assertNull("no outline when no file had one", it.documentCatalog.documentOutline) }
    }

    @Test
    fun protectedFilesNeedTheirPasswordAndTheResultHasNone() {
        val a = pdf("a.pdf", "A1")
        val locked = pdf("locked.pdf", "Secret page", password = "pw12")
        try {
            PdfMerge.pageCount(locked, "locked.pdf")
            fail("a protected file needs its password")
        } catch (e: PdfMerge.PasswordNeeded) {
            assertFalse(e.wrong)
        }
        try {
            PdfMerge.pageCount(locked, "locked.pdf", "nope")
            fail("a wrong password must not open it")
        } catch (e: PdfMerge.PasswordNeeded) {
            assertTrue(e.wrong)
        }
        assertEquals(1, PdfMerge.pageCount(locked, "locked.pdf", "pw12"))
        val out = File(dir, "out.pdf")
        PdfMerge.merge(listOf(PdfMerge.Part(a, "a"), PdfMerge.Part(locked, "locked", "pw12")), out, false)
        PDDocument.load(out).use { assertFalse(it.isEncrypted) }
        assertEquals(listOf("A1", "Secret page"), texts(out))
    }

    @Test
    fun formsFromEveryFileAreKept() {
        val first = formPdf("f1.pdf", "Ann")
        val second = formPdf("f2.pdf", "Bob")
        val out = File(dir, "out.pdf")
        PdfMerge.merge(listOf(PdfMerge.Part(first, "f1"), PdfMerge.Part(second, "f2")), out, false)
        PDDocument.load(out).use { doc ->
            val values = doc.documentCatalog.acroForm.fieldTree.filterIsInstance<PDTextField>().map { it.value }
            assertEquals(setOf("Ann", "Bob"), values.toSet())
            assertEquals(listOf(1, 1), doc.pages.map { page -> page.annotations.size })
        }
    }

    @Test
    fun theSameFileCanBeAddedTwiceAndEmptyListsAreRefused() {
        val a = pdf("a.pdf", "A1", "A2")
        val out = File(dir, "out.pdf")
        assertEquals(4, PdfMerge.merge(listOf(PdfMerge.Part(a, "a"), PdfMerge.Part(a, "a")), out, true))
        assertEquals(listOf("A1", "A2", "A1", "A2"), texts(out))
        try {
            PdfMerge.merge(emptyList(), File(dir, "none.pdf"), false)
            fail("nothing to combine")
        } catch (_: ConversionException) {
        }
    }

    @Test
    fun aFileThatIsNotAPdfIsRefused() {
        val text = File(dir, "notes.pdf").apply { writeText("just some notes, not a PDF") }
        assertFalse(PdfMerge.looksLikePdf(text))
        assertTrue(PdfMerge.looksLikePdf(pdf("real.pdf", "R")))
        try {
            PdfMerge.pageCount(text, "notes.pdf")
            fail("not a PDF")
        } catch (e: ConversionException) {
            assertTrue(e.message!!.startsWith("notes.pdf"))
        }
    }

    // ------------------------------------------------------------------ the screen's view model
    @Test
    fun theCombineScreenUnlocksReordersAndSavesOneFile() {
        val a = pdf("Alpha.pdf", "A1")
        val b = pdf("Beta.pdf", "B1", "B2")
        val locked = pdf("Gamma.pdf", "G1", password = "pw12")
        val notPdf = File(dir, "Delta.pdf").apply { writeText("not a PDF") }
        lateinit var vm: CombineViewModel
        instrumentation.runOnMainSync { vm = CombineViewModel(ctx.applicationContext as Application) }
        instrumentation.runOnMainSync { vm.add(listOf(a, b, locked, notPdf).map { Uri.fromFile(it) }) }
        waitFor("the files to be read") { !vm.adding && vm.items.size == 4 }
        waitFor("the password prompt") { vm.passwordFor != null }
        assertEquals("Gamma.pdf", vm.passwordFor!!.name)
        assertEquals(listOf(1, 2, -1, -1), vm.items.map { it.pages })
        assertEquals("This is not a PDF file.", vm.items[3].error)
        assertFalse("an unreadable file blocks combining", vm.canCombine)

        instrumentation.runOnMainSync { vm.submitPassword("wrong") }
        waitFor("the wrong password to be noticed") { vm.passwordFor != null && vm.passwordWrong }
        instrumentation.runOnMainSync { vm.submitPassword("pw12") }
        waitFor("the file to unlock") { vm.items[2].pages == 1 }
        assertFalse(vm.items[2].locked)

        instrumentation.runOnMainSync {
            vm.remove(vm.items[3])
            vm.move(vm.items[2], -2) // Gamma first
            vm.move(vm.items[0], -1) // already first: nothing happens
            vm.bookmarkEachFile = true
        }
        assertEquals(listOf("Gamma.pdf", "Alpha.pdf", "Beta.pdf"), vm.items.map { it.name })
        assertTrue(vm.canCombine)
        assertEquals(4, vm.totalPages)

        var reported: SavedFile? = null
        instrumentation.runOnMainSync { vm.combine { reported = it } }
        waitFor("the combined file") { !vm.running && vm.saved != null }
        val saved = vm.saved!!
        assertEquals(saved, reported)
        assertEquals("Gamma_combined.pdf", saved.name)
        assertEquals("application/pdf", saved.mime)
        val copy = File(dir, "saved.pdf")
        ctx.contentResolver.openInputStream(saved.uri)!!.use { input -> copy.outputStream().use { input.copyTo(it) } }
        ctx.contentResolver.delete(saved.uri, null, null)
        assertEquals(listOf("G1", "A1", "B1", "B2"), texts(copy))
        assertEquals(listOf("Gamma", "Alpha", "Beta"), marks(copy).map { it.title })
        PDDocument.load(copy).use { assertFalse(it.isEncrypted) }

        val parts = vm.items.map { it.file }
        instrumentation.runOnMainSync { vm.clear() }
        assertTrue(vm.items.isEmpty())
        assertTrue("the working copies are removed", parts.none { it.exists() })
    }
}
