package com.fileconversiontool.app.pdfedit

import android.app.Application
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.fileconversiontool.app.core.AppSettings
import com.fileconversiontool.app.core.DocumentImport
import com.fileconversiontool.app.core.InputFile
import com.fileconversiontool.app.core.OfficeFiles
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.cos.COSArray
import com.tom_roush.pdfbox.cos.COSDictionary
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.cos.COSStream
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.PDResources
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException
import com.tom_roush.pdfbox.pdmodel.font.PDType1Font
import com.tom_roush.pdfbox.pdmodel.graphics.color.PDColor
import com.tom_roush.pdfbox.pdmodel.graphics.color.PDDeviceRGB
import com.tom_roush.pdfbox.pdmodel.graphics.image.LosslessFactory
import com.tom_roush.pdfbox.pdmodel.interactive.action.PDActionGoTo
import com.tom_roush.pdfbox.pdmodel.interactive.action.PDActionURI
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationLink
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationTextMarkup
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationWidget
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAppearanceStream
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.destination.PDPageDestination
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDAcroForm
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDCheckBox
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDComboBox
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDRadioButton
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDTerminalField
import com.tom_roush.pdfbox.pdmodel.interactive.form.PDTextField
import com.tom_roush.pdfbox.text.PDFTextStripper
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.math.abs
import kotlin.math.ceil

/** Page tools, forms, links, passwords, redaction, editing what a PDF already has, and other file types. */
@RunWith(AndroidJUnit4::class)
class PdfDocumentToolsTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val ctx: Context = instrumentation.targetContext
    private val dir = File(ctx.cacheDir, "tools_test").apply { mkdirs() }
    private val images = ImageStore(File(dir, "images"))
    private val viewModels = mutableListOf<PdfEditorViewModel>()

    @Before
    fun setUp() {
        PDFBoxResourceLoader.init(ctx)
    }

    @After
    fun tearDown() {
        instrumentation.runOnMainSync { viewModels.forEach { it.close() } }
        dir.deleteRecursively()
    }

    // ------------------------------------------------------------------ helpers
    private fun textPage(doc: PDDocument, vararg lines: String, size: PDRectangle = PDRectangle.A4): PDPage {
        val page = PDPage(size)
        doc.addPage(page)
        PDPageContentStream(doc, page).use { cs ->
            lines.forEachIndexed { i, line ->
                cs.beginText()
                cs.setFont(PDType1Font.HELVETICA, 18f)
                cs.newLineAtOffset(72f, size.height - 80f - i * 40f)
                cs.showText(line)
                cs.endText()
            }
        }
        return page
    }

    private fun pdf(name: String, build: (PDDocument) -> Unit): File {
        val file = File(dir, name)
        PDDocument().use { doc ->
            build(doc)
            doc.save(file)
        }
        return file
    }

    private fun pageText(file: File, index: Int, password: String = ""): String = PDDocument.load(file, password).use { doc ->
        PDFTextStripper().apply { startPage = index + 1; endPage = index + 1 }.getText(doc).trim()
    }

    /** Everything stored in the file, decompressed: used to prove that removed content is really gone. */
    private fun everythingInside(file: File): String {
        val text = StringBuilder(String(file.readBytes(), Charsets.ISO_8859_1))
        PDDocument.load(file).use { doc ->
            for (item in doc.document.objects) {
                val value = item.`object`
                if (value is COSStream) runCatching { value.createInputStream().use { text.append(String(it.readBytes(), Charsets.ISO_8859_1)) } }
            }
        }
        return text.toString()
    }

    private fun imageCount(file: File): Int = PDDocument.load(file).use { doc ->
        doc.document.objects.count { val v = it.`object`; v is COSDictionary && v.getNameAsString(COSName.SUBTYPE) == "Image" }
    }

    private fun render(file: File, index: Int = 0, scale: Float = 1f): Bitmap {
        ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY).use { pfd ->
            PdfRenderer(pfd).use { r ->
                r.openPage(index).use { p ->
                    val bmp = Bitmap.createBitmap(ceil(p.width * scale).toInt() + 2, ceil(p.height * scale).toInt() + 2, Bitmap.Config.ARGB_8888)
                    bmp.eraseColor(Color.WHITE)
                    p.render(bmp, null, Matrix().apply { setScale(scale, scale) }, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    return bmp
                }
            }
        }
    }

    private fun darkPixels(bmp: Bitmap, box: Box): Int {
        var dark = 0
        for (y in box.y0.toInt()..box.y1.toInt()) for (x in box.x0.toInt()..box.x1.toInt()) {
            val c = bmp.getPixel(x, y)
            if (Color.red(c) + Color.green(c) + Color.blue(c) < 250) dark++
        }
        return dark
    }

    private fun state(file: File): DocState = PDDocument.load(file).use { DocState.forPdf(it.numberOfPages) }

    private fun <T> onMain(block: () -> T): T {
        var result: Result<T>? = null
        instrumentation.runOnMainSync { result = runCatching(block) }
        return result!!.getOrThrow()
    }

    private fun waitFor(what: String, condition: () -> Boolean) {
        val end = SystemClock.uptimeMillis() + 20_000
        while (!onMain(condition)) {
            if (SystemClock.uptimeMillis() > end) fail("timed out waiting for $what")
            Thread.sleep(50)
        }
    }

    private fun viewModel(): PdfEditorViewModel = onMain { PdfEditorViewModel(ctx.applicationContext as Application) }.also { viewModels += it }

    private fun open(file: File): PdfEditorViewModel {
        val vm = viewModel()
        onMain { vm.open(Uri.fromFile(file)) }
        waitFor("the file to open (${onMain { vm.loadError }})") { vm.document != null || vm.loadError != null }
        assertEquals(null, onMain { vm.loadError })
        return vm
    }

    private fun assertNeedsPassword(file: File) {
        try {
            PDDocument.load(file).close()
            fail("opened without the password")
        } catch (_: InvalidPasswordException) {
        }
    }

    /** Presses Save in the editor and takes the copy back out of Downloads. */
    private fun saveFromEditor(vm: PdfEditorViewModel, name: String): File {
        onMain { vm.save() }
        waitFor("the copy to be saved") { vm.savedFile != null }
        val saved = onMain { vm.savedFile!! }
        val copy = File(dir, name)
        ctx.contentResolver.openInputStream(saved.uri)!!.use { input -> copy.outputStream().use { input.copyTo(it) } }
        ctx.contentResolver.delete(saved.uri, null, null)
        onMain { vm.savedFile = null }
        return copy
    }

    // ------------------------------------------------------------------ page tools
    @Test
    fun pageToolsRearrangeAndDeletedPagesAreReallyGone() {
        val src = pdf("abc.pdf") { doc ->
            textPage(doc, "PAGE-ALPHA")
            textPage(doc, "PAGE-BRAVO-SECRET")
            textPage(doc, "PAGE-CHARLIE")
        }
        var s = state(src)
        val (a, b, c) = s.pages.map { it.uid }
        s = PageOps.delete(s, setOf(b))
        s = PageOps.shift(s, setOf(c), -1)
        s = PageOps.duplicate(s, setOf(a))
        s = PageOps.insert(s, 3, listOf(PageState("blank", PageSource.Blank(300f, 200f))))
        s = PageOps.turn(s, setOf(c), 90)
        val out = File(dir, "abc_out.pdf")
        PdfComposer.compose(src, s, images, out)
        PDDocument.load(out).use { doc ->
            assertEquals(4, doc.numberOfPages)
            assertEquals(90, doc.getPage(0).rotation)
            assertEquals(300f, doc.getPage(3).mediaBox.width, 0.1f)
        }
        // on the turned page PDFBox puts every letter on its own line, so compare without white space
        assertEquals(listOf("PAGE-CHARLIE", "PAGE-ALPHA", "PAGE-ALPHA", ""), (0..3).map { pageText(out, it).filterNot(Char::isWhitespace) })
        assertFalse("the deleted page must not be anywhere in the file", "BRAVO" in everythingInside(out))
    }

    @Test
    fun stampingADuplicateDoesNotChangeTheOriginalCopy() {
        val src = pdf("dup.pdf") { textPage(it, "ONE") }
        var s = DocState.forPdf(1)
        s = PageOps.duplicate(s, setOf(s.pages[0].uid))
        s = s.withPage(1) { listOf(TextLayouts.fitted(EditObject(newObjectId(), Kind.TEXT, Box(72f, 300f, 400f, 330f), text = "ONLY ON THE COPY", fontSize = 20f))) }
        val out = File(dir, "dup_out.pdf")
        PdfComposer.compose(src, s, images, out)
        assertEquals("ONE", pageText(out, 0))
        assertTrue(pageText(out, 1).replace(" ", "").contains("ONLYONTHECOPY"))
    }

    @Test
    fun pagesFromAnotherFileCanBeInserted() {
        val main = pdf("main.pdf") { textPage(it, "MAIN-PAGE") }
        val other = pdf("other.pdf") {
            textPage(it, "OTHER-ONE")
            textPage(it, "OTHER-TWO")
        }
        var s = DocState.forPdf(1)
        s = PageOps.insert(s, 0, listOf(PageState("x2", PageSource.Pdf("ext1", 1))))
        s = PageOps.insert(s, 2, listOf(PageState("x1", PageSource.Pdf("ext1", 0))))
        val out = File(dir, "merged.pdf")
        PdfComposer.compose(mapOf(MAIN_FILE to main, "ext1" to other), s, images, out)
        assertEquals(listOf("OTHER-TWO", "MAIN-PAGE", "OTHER-ONE"), (0..2).map { pageText(out, it) })
    }

    @Test
    fun pageNumbersWatermarkAndLinksAreSaved() {
        val src = pdf("three.pdf") { doc -> repeat(3) { textPage(doc, "BODY") } }
        var s = state(src).copy(numbering = PageNumbering(style = PageNumbering.Style.PAGE_OF), watermark = DocWatermark("TOPCOPY"))
        val web = ObjectOps.area(Kind.LINK, Pt(70f, 40f), Pt(200f, 70f), 0).copy(text = "example.com")
        val jump = ObjectOps.area(Kind.LINK, Pt(70f, 100f), Pt(200f, 130f), 0).copy(text = PAGE_LINK + s.pages[2].uid)
        s = s.withPage(0) { listOf(web, jump) }
        val out = File(dir, "numbered.pdf")
        PdfComposer.compose(src, s, images, out)
        for (i in 0..2) {
            val text = pageText(out, i).filterNot { it.isWhitespace() }
            assertTrue("page ${i + 1}: $text", "Page${i + 1}of3" in text && "TOPCOPY" in text && "BODY" in text)
        }
        PDDocument.load(out).use { doc ->
            val links = doc.getPage(0).annotations.filterIsInstance<PDAnnotationLink>()
            assertEquals(2, links.size)
            assertEquals("https://example.com", (links[0].action as PDActionURI).uri)
            val destination = (links[1].action as PDActionGoTo).destination as PDPageDestination
            assertEquals(2, doc.pages.indexOf(destination.page))
        }
    }

    // ------------------------------------------------------------------ forms
    private fun onOff(doc: PDDocument, widget: PDAnnotationWidget, on: String) {
        val normal = COSDictionary()
        for (name in listOf(on, "Off")) {
            val stream = PDAppearanceStream(doc)
            stream.bBox = PDRectangle(widget.rectangle.width, widget.rectangle.height)
            stream.resources = PDResources()
            normal.setItem(COSName.getPDFName(name), stream.cosObject)
        }
        widget.cosObject.setItem(COSName.AP, COSDictionary().apply { setItem(COSName.N, normal) })
        widget.cosObject.setItem(COSName.getPDFName("AS"), COSName.getPDFName("Off"))
    }

    private fun formPdf(): File = pdf("form.pdf") { doc ->
        val page = PDPage(PDRectangle.A4)
        doc.addPage(page)
        val form = PDAcroForm(doc)
        doc.documentCatalog.acroForm = form
        form.defaultResources = PDResources().apply { put(COSName.getPDFName("Helv"), PDType1Font.HELVETICA) }
        val annotations = mutableListOf<PDAnnotationWidget>()
        fun place(field: PDTerminalField, widget: PDAnnotationWidget, rect: PDRectangle) {
            widget.rectangle = rect
            widget.page = page
            annotations += widget
        }
        val name = PDTextField(form).apply { partialName = "name"; defaultAppearance = "/Helv 12 Tf 0 g" }
        place(name, name.widgets[0], PDRectangle(100f, 700f, 220f, 22f))
        val notes = PDTextField(form).apply { partialName = "notes"; defaultAppearance = "/Helv 10 Tf 0 g"; isMultiline = true }
        place(notes, notes.widgets[0], PDRectangle(100f, 600f, 220f, 60f))
        val agree = PDCheckBox(form).apply { partialName = "agree" }
        place(agree, agree.widgets[0], PDRectangle(100f, 560f, 16f, 16f))
        onOff(doc, agree.widgets[0], "Yes")
        agree.cosObject.setItem(COSName.V, COSName.getPDFName("Off"))
        val size = PDRadioButton(form).apply { partialName = "size" }
        val small = PDAnnotationWidget()
        val medium = PDAnnotationWidget()
        size.widgets = listOf(small, medium)
        place(size, small, PDRectangle(100f, 520f, 14f, 14f))
        place(size, medium, PDRectangle(140f, 520f, 14f, 14f))
        onOff(doc, small, "S")
        onOff(doc, medium, "M")
        size.cosObject.setItem(COSName.V, COSName.getPDFName("Off"))
        val city = PDComboBox(form).apply { partialName = "city"; defaultAppearance = "/Helv 12 Tf 0 g" }
        city.setOptions(listOf("Kuala Lumpur", "Penang"))
        place(city, city.widgets[0], PDRectangle(100f, 480f, 150f, 20f))
        page.annotations = annotations.toList()
        form.fields = listOf(name, notes, agree, size, city)
    }

    @Test
    fun formsAreReadFilledAndSavedInAnyLanguage() {
        val src = formPdf()
        val fields = PDDocument.load(src).use { Forms.read(it) }.associateBy { it.name }
        assertEquals(setOf("name", "notes", "agree", "size", "city"), fields.keys)
        assertEquals(FieldType.CHECKBOX, fields.getValue("agree").type)
        assertEquals(listOf("S", "M"), fields.getValue("size").widgets.map { it.onValue })
        assertEquals(listOf("Kuala Lumpur", "Penang"), fields.getValue("city").options)
        assertTrue(fields.getValue("notes").multiline)
        val nameBox = fields.getValue("name").widgets[0].box
        assertEquals(PDRectangle.A4.height - 722f, nameBox.y0, 0.1f)
        assertEquals("name", fields.values.toList().at(0, Pt(150f, nameBox.center.y))?.first?.name)

        val values = mapOf("name" to "Tan 陈 한글", "notes" to "line one\nline two", "agree" to "Yes", "size" to "M", "city" to "Penang")
        val out = File(dir, "form_out.pdf")
        PdfComposer.compose(src, state(src).copy(formValues = values), images, out)
        PDDocument.load(out).use { doc ->
            val form = doc.documentCatalog.acroForm
            assertEquals("Tan 陈 한글", form.getField("name").valueAsString)
            assertEquals("line one\nline two", form.getField("notes").valueAsString)
            assertTrue((form.getField("agree") as PDCheckBox).isChecked)
            assertEquals("M", (form.getField("size") as PDRadioButton).value)
            assertTrue(form.getField("city").valueAsString.contains("Penang"))
        }
        // paint the saved fields into a copy: the new text must be visible inside the name field
        val painted = File(dir, "form_painted.pdf")
        PDDocument.load(out).use { doc ->
            AnnotationFlattener.flatten(doc, doc.getPage(0)) { true }
            doc.save(painted)
        }
        val bmp = render(painted, scale = 2f)
        val onPage = Box(nameBox.x0 * 2, nameBox.y0 * 2, nameBox.x1 * 2, nameBox.y1 * 2)
        assertTrue("the filled name is drawn", darkPixels(bmp, onPage) > 40)
        val exported = PdfExport.plainText(PdfExport.textOf(out))
        assertTrue("filled values are in the exported text: $exported", "한글" in exported && "line two" in exported)
    }

    // ------------------------------------------------------------------ passwords and redaction
    @Test
    fun aPasswordProtectsTheSavedCopy() {
        val src = pdf("secret.pdf") { textPage(it, "LOCKED-WORDS") }
        val out = File(dir, "locked.pdf")
        PdfComposer.compose(mapOf(MAIN_FILE to src), state(src), images, out, SaveOptions("open sesame"))
        assertNeedsPassword(out)
        assertTrue(pageText(out, 0, "open sesame").contains("LOCKED-WORDS"))
        try {
            ParcelFileDescriptor.open(out, ParcelFileDescriptor.MODE_READ_ONLY).use { PdfRenderer(it).close() }
            fail("Android opened a protected file")
        } catch (_: SecurityException) {
        }
    }

    @Test
    fun theEditorAsksForThePasswordOfAProtectedPdf() {
        val src = pdf("plain.pdf") { textPage(it, "INSIDE") }
        val locked = File(dir, "locked_in.pdf")
        PdfComposer.compose(mapOf(MAIN_FILE to src), state(src), images, locked, SaveOptions("1234"))
        val vm = viewModel()
        onMain { vm.open(Uri.fromFile(locked)) }
        waitFor("the password question") { vm.passwordPrompt != null }
        assertEquals(false, onMain { vm.passwordPrompt!!.wrong })
        onMain { vm.submitPassword("nope") }
        waitFor("being asked again") { vm.passwordPrompt?.wrong == true }
        onMain { vm.submitPassword("1234") }
        waitFor("the document") { vm.document != null }
        assertEquals(1, onMain { vm.state.pages.size })
    }

    @Test
    fun theSavedCopyOfAProtectedPdfKeepsItsPasswordUntilTheUserRemovesIt() {
        val src = pdf("plain.pdf") { textPage(it, "INSIDE") }
        val locked = File(dir, "locked_in.pdf")
        PdfComposer.compose(mapOf(MAIN_FILE to src), state(src), images, locked, SaveOptions("1234"))
        val vm = viewModel()
        onMain { vm.open(Uri.fromFile(locked)) }
        waitFor("the password question") { vm.passwordPrompt != null }
        onMain { vm.submitPassword("1234") }
        waitFor("the document") { vm.document != null }
        assertEquals("1234", onMain { vm.savePassword })
        assertFalse("opening it is not a change", onMain { vm.dirty })

        val kept = saveFromEditor(vm, "kept.pdf")
        assertNeedsPassword(kept)
        assertTrue(pageText(kept, 0, "1234").contains("INSIDE"))

        onMain { vm.setPassword(null) }
        assertTrue("removing the password is a change to save", onMain { vm.dirty })
        val unlocked = saveFromEditor(vm, "unlocked.pdf")
        assertTrue(pageText(unlocked, 0).contains("INSIDE"))
        assertFalse(onMain { vm.dirty })

        onMain { vm.close() }
        val left = File(ctx.cacheDir, "pdfedit").walk().filter { it.isFile }.map { it.name }.toList()
        assertEquals("no working copy stays behind", emptyList<String>(), left)
    }

    @Test
    fun redactionRemovesTheContentForGood() {
        val src = pdf("redact.pdf") { doc ->
            val first = textPage(doc, "TOPSECRET-4471", "ALSO-ON-THAT-PAGE")
            val picture = Bitmap.createBitmap(60, 40, Bitmap.Config.ARGB_8888).also { it.eraseColor(Color.RED) }
            PDPageContentStream(doc, first, PDPageContentStream.AppendMode.APPEND, true).use {
                it.drawImage(LosslessFactory.createFromImage(doc, picture), 300f, 300f, 120f, 80f)
            }
            val second = textPage(doc, "SECOND-PAGE")
            // some PDF writers share one resource list between pages: page 2 then also refers to page 1's picture
            val shared = COSDictionary(first.resources.cosObject)
            val fonts = COSDictionary(shared.getDictionaryObject(COSName.FONT) as COSDictionary)
            fonts.addAll(second.resources.cosObject.getDictionaryObject(COSName.FONT) as COSDictionary)
            shared.setItem(COSName.FONT, fonts)
            second.resources = PDResources(shared)
        }
        // the black box covers the secret line (18 pt text with its baseline at y = 80 from the top)
        val box = ObjectOps.area(Kind.REDACT, Pt(66f, 62f), Pt(300f, 86f), Color.BLACK)
        val out = File(dir, "redacted.pdf")
        PdfComposer.compose(src, state(src).withPage(0) { listOf(box) }, images, out)

        val inside = everythingInside(out)
        assertFalse("the redacted words are nowhere in the file", "TOPSECRET" in inside)
        assertFalse("nor the other text of that page", "ALSO-ON" in inside)
        assertEquals("the redacted page has no text left", "", pageText(out, 0))
        assertEquals("other pages keep their text", "SECOND-PAGE", pageText(out, 1))
        assertEquals("only the picture of the redacted page remains; the original picture is gone", 1, imageCount(out))
        val bmp = render(out, 0, 2f)
        val covered = bmp.getPixel(2 * 150, 2 * 74)
        assertTrue("black where the box was, got #%06X".format(covered and 0xFFFFFF), Color.red(covered) + Color.green(covered) + Color.blue(covered) < 30)
        assertTrue("the rest of the page still shows", darkPixels(bmp, Box(140f, 190f, 600f, 250f)) > 20)
        assertTrue(PDDocument.load(out).use { it.getPage(0).annotations.isEmpty() })
    }

    // ------------------------------------------------------------------ what the PDF already has
    @Test
    fun textLinesAreFoundWhereTheTextIs() {
        val src = pdf("lines.pdf") { textPage(it, "ORIGINAL TEXT HERE") }
        val line = PDDocument.load(src).use { TextIndex.lines(it, 0) }.single()
        assertEquals("ORIGINAL TEXT HERE", line.text)
        assertEquals(72f, line.baselineStart.x, 0.5f)
        assertEquals(80f, line.baselineStart.y, 0.5f)
        assertEquals(18f, line.size, 0.5f)
        assertEquals(PDType1Font.HELVETICA.getStringWidth("ORIGINAL TEXT HERE") / 1000f * 18f, line.box.width, 1.5f)
    }

    @Test
    fun removingPartOfALineLeavesTheRestExactlyInPlace() {
        val src = pdf("partial.pdf") { doc ->
            val page = PDPage(PDRectangle.A4)
            doc.addPage(page)
            PDPageContentStream(doc, page).use { cs ->
                cs.beginText()
                cs.setFont(PDType1Font.TIMES_ROMAN, 16f)
                cs.newLineAtOffset(72f, 760f)
                cs.showText("AAAA BBBB")
                cs.newLineAtOffset(0f, -30f) // a second line in the same text object
                cs.showText("CCCC")
                cs.endText()
            }
        }
        val before = PDDocument.load(src).use { TextIndex.lines(it, 0) }
        val first = before.first { it.text.startsWith("AAAA") }
        val gone = first.glyphs.take(5).map { it.origin }
        val out = File(dir, "partial_out.pdf")
        PDDocument.load(src).use { doc ->
            assertEquals(5, TextRemover.remove(doc, 0, gone).size)
            doc.save(out)
        }
        val after = PDDocument.load(out).use { TextIndex.lines(it, 0) }
        assertEquals(listOf("BBBB", "CCCC"), after.map { it.text.trim() })
        val bStart = first.glyphs.first { it.text == "B" }.origin
        assertEquals("BBBB has not moved", bStart.x, after[0].baselineStart.x, 0.3f)
        assertEquals("the next line has not moved", before[1].baselineStart.x, after[1].baselineStart.x, 0.01f)
        assertFalse("AAAA" in everythingInside(out))
    }

    @Test
    fun linesOfDocumentsMadeOnThePhoneCanBeRemovedToo() {
        val made = imported("note.txt", "txt") { it.writeText("first line stays\nsecond line goes\nthird line stays") }
        val lines = PDDocument.load(made).use { TextIndex.lines(it, 0) }
        val target = lines.single { it.text.contains("goes") }
        val out = File(dir, "note_out.pdf")
        PDDocument.load(made).use { doc ->
            assertEquals(target.glyphs.size, TextRemover.remove(doc, 0, target.glyphs.map { it.origin }).size)
            doc.save(out)
        }
        val text = allText(out)
        assertTrue(text, "first line stays" in text && "third line stays" in text)
        assertFalse(text, "goes" in text)
    }

    @Test
    fun editingALineReplacesTheWordsOnTheSameBaseline() {
        for (rotation in listOf(0, 90)) {
            val src = pdf("edit_$rotation.pdf") { textPage(it, "OLD SENTENCE").rotation = rotation }
            val vm = open(src)
            onMain {
                vm.selectTool(Tool.EDIT)
                vm.editContentAt(Pt(120f, 74f))
            }
            waitFor("the line to be found") { vm.contentEdit != null }
            val edit = onMain { vm.contentEdit as ContentEdit.Line }
            assertEquals("OLD SENTENCE", edit.replacement.text)
            onMain { vm.finishLineEdit("NEW WORDS") }
            val objects = onMain { vm.state.page(0) }
            assertEquals(listOf(Kind.RECT, Kind.TEXT), objects.map { it.kind })
            assertEquals("white paper behind the old words", Color.WHITE, objects[0].fill)
            val out = File(dir, "edit_out_$rotation.pdf")
            PdfComposer.compose(src, onMain { vm.state }, images, out)
            val lines = PDDocument.load(out).use { TextIndex.lines(it, 0) }
            val added = lines.firstOrNull { it.text.replace(" ", "") == "NEWWORDS" }
                ?: throw AssertionError("rotation $rotation: new words not found in ${lines.map { "'${it.text}' at ${it.baselineStart}" }}")
            assertEquals("only the new words are left", 1, lines.size)
            assertEquals("same start, rotation $rotation", 72f, added.baselineStart.x, 1.5f)
            assertEquals("same baseline, rotation $rotation", 80f, added.baselineStart.y, 1.5f)
            assertFalse("the old words are gone from the file", "OLD SENTENCE" in everythingInside(out))
            // undo brings the old words back
            onMain { vm.undo() }
            val undone = File(dir, "edit_undone_$rotation.pdf")
            PdfComposer.compose(src, onMain { vm.state }, images, undone)
            assertTrue(pageText(undone, 0).filterNot(Char::isWhitespace).contains("OLDSENTENCE"))
        }
    }

    @Test
    fun aPictureInThePdfCanBeMovedOrRemoved() {
        val src = pdf("picture.pdf") { doc ->
            val page = textPage(doc, "words")
            val picture = Bitmap.createBitmap(50, 25, Bitmap.Config.ARGB_8888).also { it.eraseColor(Color.rgb(0, 150, 60)) }
            PDPageContentStream(doc, page, PDPageContentStream.AppendMode.APPEND, true).use {
                it.drawImage(LosslessFactory.createFromImage(doc, picture), 200f, 400f, 200f, 100f)
            }
        }
        val vm = open(src)
        val top = PDRectangle.A4.height - 500f
        onMain { vm.editContentAt(Pt(300f, top + 50f)) }
        waitFor("the picture to be found") { vm.contentEdit != null }
        val edit = onMain { vm.contentEdit as ContentEdit.Picture }
        assertEquals(200f, edit.picture.box.x0, 0.5f)
        assertEquals(top, edit.picture.box.y0, 0.5f)
        assertEquals(200f, edit.picture.box.width, 0.5f)
        onMain { vm.finishPictureEdit(keepCopy = true) }
        assertEquals(listOf(Kind.RECT, Kind.IMAGE), onMain { vm.state.page(0).map { it.kind } })
    }

    @Test
    fun commentsAlreadyInThePdfAreShownInTheEditor() {
        val src = pdf("marked.pdf") { doc ->
            val page = textPage(doc, "highlighted words")
            val mark = PDAnnotationTextMarkup(PDAnnotationTextMarkup.SUB_TYPE_HIGHLIGHT)
            mark.rectangle = PDRectangle(70f, 750f, 200f, 24f)
            mark.quadPoints = floatArrayOf(70f, 774f, 270f, 774f, 70f, 750f, 270f, 750f)
            mark.color = PDColor(floatArrayOf(1f, 1f, 0f), PDDeviceRGB.INSTANCE)
            mark.constructAppearances()
            page.annotations = listOf(mark)
        }
        val vm = open(src)
        val bitmap = kotlinx.coroutines.runBlocking { vm.renderViewport(onMain { vm.currentPage!! }, 1f, 0f, 0f, 596, 842) }!!
        val pixel = bitmap.getPixel(250, (PDRectangle.A4.height - 755f).toInt())
        assertTrue("yellow highlight visible, got #%06X".format(pixel and 0xFFFFFF), Color.red(pixel) > 200 && Color.green(pixel) > 200 && Color.blue(pixel) < 120)
    }

    // ------------------------------------------------------------------ other file types
    private fun imported(name: String, fmt: String, content: (File) -> Unit): File {
        val file = File(dir, name).also(content)
        val out = File(dir, "$name.pdf")
        DocumentImport.toPdf(ctx, file, InputFile(Uri.fromFile(file), name, file.length(), null, fmt), out, AppSettings())
        return out
    }

    private fun allText(file: File): String = PDDocument.load(file).use { PDFTextStripper().getText(it) }

    @Test
    fun otherDocumentsOpenAsPdf() {
        val word = imported("a.docx", "docx") { f ->
            f.outputStream().use {
                OfficeFiles.writeDocx(
                    listOf(listOf(OfficeFiles.Block.Paragraph(listOf(OfficeFiles.Run("Tenancy Agreement")), heading = 1),
                        OfficeFiles.Block.Paragraph(listOf(OfficeFiles.Run("The tenant pays monthly."))),
                        OfficeFiles.Block.Table(listOf(listOf("Rent", "1500"), listOf("Deposit", "3000"))))), it,
                )
            }
        }
        val words = allText(word)
        assertTrue(words, "Tenancy Agreement" in words && "pays monthly" in words && "Deposit" in words && "3000" in words)

        val sheet = imported("b.xlsx", "xlsx") { f ->
            f.outputStream().use { OfficeFiles.writeXlsx(listOf(OfficeFiles.Sheet("Prices", listOf(listOf("Item", "Price")) + (1..80).map { listOf("Item $it", "$it.50") })), it) }
        }
        PDDocument.load(sheet).use { assertTrue("a long sheet runs over several pages", it.numberOfPages >= 2) }
        assertTrue("Item 80" in allText(sheet) && "80.50" in allText(sheet))

        val table = imported("c.csv", "csv") { it.writeText("name,city\nAli,Ipoh\n") }
        assertTrue("Ipoh" in allText(table))
        val notes = imported("d.txt", "txt") { it.writeText("plain notes here") }
        assertTrue("plain notes here" in allText(notes))
        val photo = imported("e.png", "png") { f ->
            f.outputStream().use { Bitmap.createBitmap(300, 200, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.BLUE) }.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
        PDDocument.load(photo).use { assertEquals(1, it.numberOfPages) }
    }

    @Test
    fun exportRebuildsTextAndTables() {
        val src = pdf("table.pdf") { doc ->
            val page = PDPage(PDRectangle.A4)
            doc.addPage(page)
            PDPageContentStream(doc, page).use { cs ->
                fun put(text: String, x: Float, y: Float) {
                    cs.beginText(); cs.setFont(PDType1Font.HELVETICA, 12f); cs.newLineAtOffset(x, y); cs.showText(text); cs.endText()
                }
                put("Item", 72f, 700f); put("Qty", 300f, 700f)
                put("Green apples", 72f, 680f); put("12", 300f, 680f)
            }
        }
        val pages = PdfExport.textOf(src)
        assertEquals(listOf(listOf("Item", "Qty"), listOf("Green apples", "12")), TextLines.asRows(pages[0]))
        assertTrue(PdfExport.plainText(pages).contains("Green apples"))
        val vm = open(src)
        onMain { vm.export(ExportType.EXCEL) }
        waitFor("the export") { vm.savedFile != null }
        val saved = onMain { vm.savedFile!! }
        val copy = File(dir, "export.xlsx")
        ctx.contentResolver.openInputStream(saved.uri)!!.use { i -> copy.outputStream().use { i.copyTo(it) } }
        assertEquals(listOf("Green apples", "12"), OfficeFiles.readXlsx(copy)[0].rows[1])
        ctx.contentResolver.delete(saved.uri, null, null)
    }

    @Test
    fun theFindBarJumpsToMatchesAcrossPages() {
        val src = pdf("find.pdf") { doc ->
            textPage(doc, "nothing here")
            textPage(doc, "the needle is here", "another NEEDLE")
        }
        val vm = open(src)
        onMain {
            vm.openSearch()
            vm.find("needle")
        }
        waitFor("the search to finish") { vm.search?.running == false }
        assertEquals(2, onMain { vm.search!!.hits.size })
        assertEquals("jumped to the first match", 1, onMain { vm.pageIndex })
        onMain { vm.nextHit(1) }
        assertEquals(1, onMain { vm.search!!.current })
        val hit = onMain { vm.search!!.hits[1] }
        assertTrue("the second match is lower on the page", hit.box.y0 > onMain { vm.search!!.hits[0] }.box.y0 + 20f)
    }

    @Test
    fun pictureOfAPageShowsTheEdits() {
        val src = pdf("thumb.pdf") { textPage(it, "x") }
        val vm = open(src)
        onMain { vm.add(EditObject(newObjectId(), Kind.RECT, Box(100f, 400f, 300f, 500f), fill = Color.RED, strokeWidth = 0f)) }
        val picture = kotlinx.coroutines.runBlocking { vm.thumbnail(onMain { vm.currentPage!! }, 0, 595, 842) }!!
        val scale = picture.width / PDRectangle.A4.width
        val centre = picture.getPixel((200 * scale).toInt(), (450 * scale).toInt())
        assertTrue(abs(Color.red(centre) - 255) < 10 && Color.green(centre) < 40)
        Canvas(picture) // the picture is a normal, drawable bitmap
    }
}
