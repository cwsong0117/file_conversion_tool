package com.fileconversiontool.app

import com.fileconversiontool.app.core.ConversionException
import com.fileconversiontool.app.core.OfficeFiles
import com.fileconversiontool.app.pdfedit.DocState
import com.fileconversiontool.app.pdfedit.EditObject
import com.fileconversiontool.app.pdfedit.EditorModel
import com.fileconversiontool.app.pdfedit.Box
import com.fileconversiontool.app.pdfedit.Glyph
import com.fileconversiontool.app.pdfedit.Kind
import com.fileconversiontool.app.pdfedit.PageNumbering
import com.fileconversiontool.app.pdfedit.PageOps
import com.fileconversiontool.app.pdfedit.PageSource
import com.fileconversiontool.app.pdfedit.PageState
import com.fileconversiontool.app.pdfedit.Pt
import com.fileconversiontool.app.pdfedit.TextLines
import com.fileconversiontool.app.pdfedit.newObjectId
import com.fileconversiontool.app.pdfedit.normalizeLink
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** The page tools of the editor. */
class PageToolsTest {
    private val doc = DocState.forPdf(4)
    private fun order(s: DocState) = s.pages.map { (it.source as? PageSource.Pdf)?.index ?: -1 }
    private fun uid(i: Int) = doc.pages[i].uid

    @Test fun turningAddsUpAndWrapsAround() {
        var s = PageOps.turn(doc, setOf(uid(1)), 90)
        s = PageOps.turn(s, setOf(uid(1)), -180)
        assertEquals(listOf(0, 270, 0, 0), s.pages.map { it.turn })
    }

    @Test fun deletingKeepsAtLeastOnePage() {
        assertEquals(listOf(0, 3), order(PageOps.delete(doc, setOf(uid(1), uid(2)))))
        assertEquals(doc, PageOps.delete(doc, doc.pages.map { it.uid }.toSet()))
    }

    @Test fun duplicatesGetTheirOwnIds() {
        val o = EditObject(newObjectId(), Kind.RECT, Box(0f, 0f, 10f, 10f))
        val s = PageOps.duplicate(doc.withPage(2) { listOf(o) }, setOf(uid(2)))
        assertEquals(listOf(0, 1, 2, 2, 3), order(s))
        assertNotEquals(s.pages[2].uid, s.pages[3].uid)
        assertNotEquals(s.pages[2].objects[0].id, s.pages[3].objects[0].id)
        assertEquals(s.pages[2].objects[0].box, s.pages[3].objects[0].box)
    }

    @Test fun movingKeepsTheOrderOfTheChosenPages() {
        assertEquals(listOf(1, 2, 0, 3), order(PageOps.shift(doc, setOf(uid(1), uid(2)), -1)))
        assertEquals(listOf(0, 3, 1, 2), order(PageOps.shift(doc, setOf(uid(1), uid(2)), 1)))
        assertEquals("the first page can't move earlier", listOf(0, 1, 2, 3), order(PageOps.shift(doc, setOf(uid(0)), -1)))
        assertEquals(listOf(1, 0, 3, 2), order(PageOps.shift(doc, setOf(uid(1), uid(3)), -1)))
    }

    @Test fun insertingAndExtracting() {
        val blank = PageState("blank", PageSource.Blank(100f, 200f))
        assertEquals(listOf(0, 1, -1, 2, 3), order(PageOps.insert(doc, 2, listOf(blank))))
        assertEquals(listOf(0, 1, 2, 3, -1), order(PageOps.insert(doc, 99, listOf(blank))))
        assertEquals(listOf(1, 3), order(PageOps.subset(doc, setOf(uid(3), uid(1)))))
    }

    @Test fun pageToolsAreOneUndoStepEach() {
        val m = EditorModel(doc)
        m.commit(PageOps.delete(m.state, setOf(uid(0))))
        m.commit(PageOps.turn(m.state, setOf(uid(1)), 90))
        assertTrue(m.isDirty)
        m.undo()
        m.undo()
        assertEquals(doc, m.state)
        assertFalse(m.isDirty)
        assertTrue(m.state.isEmpty)
        assertFalse(m.state.copy(numbering = PageNumbering()).isEmpty)
    }

    @Test fun pageNumberTexts() {
        assertEquals("1", PageNumbering().textFor(0, 3))
        assertEquals("Page 2 of 3", PageNumbering(style = PageNumbering.Style.PAGE_OF).textFor(1, 3))
        val skip = PageNumbering(style = PageNumbering.Style.OF, startAt = 5, skipFirst = true)
        assertNull(skip.textFor(0, 3))
        assertEquals("5 / 6", skip.textFor(1, 3))
        assertEquals("6 / 6", skip.textFor(2, 3))
    }

    @Test fun linksTypedWithoutASchemeBecomeWebOrMailAddresses() {
        assertEquals("https://example.com/a?b=1", normalizeLink(" example.com/a?b=1 "))
        assertEquals("https://example.com:8080", normalizeLink("example.com:8080"))
        assertEquals("http://x.org", normalizeLink("http://x.org"))
        assertEquals("mailto:me@x.org", normalizeLink("me@x.org"))
        assertEquals("tel:+60123", normalizeLink("tel:+60123"))
    }
}

/** Grouping characters into lines, searching, and table layout. */
class TextLinesTest {
    /** Glyphs of [text] starting at (x, y), each [size]/2 wide, with real spaces left out (as many PDFs do). */
    private fun word(text: String, x: Float, y: Float, size: Float = 10f): List<Glyph> =
        text.mapIndexedNotNull { i, c -> if (c == ' ') null else Glyph(c.toString(), Pt(x + i * size / 2, y), Pt(1f, 0f), size / 2, size) }

    @Test fun wordsOnOneBaselineMakeOneLineWithSpaces() {
        val lines = TextLines.group(word("Hello", 10f, 100f) + word("world", 40f, 100.5f))
        assertEquals(listOf("Hello world"), lines.map { it.text })
    }

    @Test fun columnsAndLinesAreSeparatedAndInReadingOrder() {
        val lines = TextLines.group(word("right", 300f, 50f) + word("left", 10f, 50f) + word("below", 10f, 70f))
        assertEquals(listOf("left", "right", "below"), lines.map { it.text })
    }

    @Test fun doubledCharactersOfFakeBoldAreDropped() {
        val bold = word("AB", 10f, 20f) + word("AB", 10.3f, 20f)
        assertEquals("AB", TextLines.group(bold).single().text)
    }

    @Test fun findingReturnsTheAreaOfEachMatch() {
        val lines = TextLines.group(word("one two one", 100f, 200f))
        val hits = TextLines.find(lines, "ONE")
        assertEquals(2, hits.size)
        assertEquals(100f, hits[0].second.x0, 0.01f)
        assertEquals(115f, hits[0].second.x1, 0.01f)
        assertEquals(140f, hits[1].second.x0, 0.01f)
        assertTrue(hits[0].second.y0 < 200f && hits[0].second.y1 > 200f)
        assertNull(TextLines.lineAt(lines, Pt(500f, 500f)))
        assertEquals("one two one", TextLines.lineAt(lines, Pt(120f, 196f))?.text)
    }

    @Test fun turnedTextKeepsItsDirection() {
        val down = "abc".mapIndexed { i, c -> Glyph(c.toString(), Pt(50f, 100f + i * 5f), Pt(0f, 1f), 5f, 10f) }
        val line = TextLines.group(down).single()
        assertEquals("abc", line.text)
        assertEquals(90f, line.angle, 0.1f)
        val (box, angle) = line.orientedBox()
        assertEquals(15f, box.width, 0.1f)
        assertEquals(90f, angle, 0.1f)
    }

    @Test fun linesBecomeTableRowsWithColumns() {
        val rows = TextLines.asRows(
            TextLines.group(
                word("Name", 10f, 20f) + word("Qty", 200f, 20f) +
                    word("Apples", 10f, 40f) + word("12", 200f, 40f) +
                    word("Total", 10f, 60f),
            ),
        )
        assertEquals(listOf(listOf("Name", "Qty"), listOf("Apples", "12"), listOf("Total")), rows)
    }
}

/** Reading and writing Office files. */
class OfficeFilesTest {
    @get:Rule val folder = TemporaryFolder()

    @Test fun wordDocumentsRoundTrip() {
        val file = folder.newFile("a.docx")
        file.outputStream().use { out ->
            OfficeFiles.writeDocx(
                listOf(
                    listOf(
                        OfficeFiles.Block.Paragraph(listOf(OfficeFiles.Run("Title <&> \"q\"")), heading = 1),
                        OfficeFiles.Block.Paragraph(listOf(OfficeFiles.Run("plain "), OfficeFiles.Run("bold", bold = true), OfficeFiles.Run("\ttab 한글"))),
                        OfficeFiles.Block.Table(listOf(listOf("a", "b"), listOf("c"))),
                    ),
                    listOf(OfficeFiles.Block.Paragraph(listOf(OfficeFiles.Run("second page")))),
                ),
                out,
            )
        }
        val blocks = OfficeFiles.readDocx(file)
        val texts = blocks.filterIsInstance<OfficeFiles.Block.Paragraph>().map { it.text }
        assertTrue(texts.toString(), "Title <&> \"q\"" in texts && "plain bold\ttab 한글" in texts && "second page" in texts)
        val bold = blocks.filterIsInstance<OfficeFiles.Block.Paragraph>().first { it.text.startsWith("plain") }.runs.single { it.bold }
        assertEquals("bold", bold.text)
        assertTrue(blocks.any { it is OfficeFiles.Block.Paragraph && it.pageBreakBefore })
        assertEquals(listOf(listOf("a", "b"), listOf("c", "")), blocks.filterIsInstance<OfficeFiles.Block.Table>().single().rows)
    }

    @Test fun workbooksRoundTripAndKeepIdsAsText() {
        val file = folder.newFile("b.xlsx")
        val sheets = listOf(
            OfficeFiles.Sheet("Page 1", listOf(listOf("id", "amount"), listOf("00123", "12.5"), listOf("1234567890123456789", "-3"), emptyList(), listOf("80.50", "x"))),
            OfficeFiles.Sheet("Page 1", listOf(listOf("dup name"))),
        )
        file.outputStream().use { OfficeFiles.writeXlsx(sheets, it) }
        val back = OfficeFiles.readXlsx(file)
        assertEquals(listOf("Page 1", "Page 1 (2)"), back.map { it.name })
        assertEquals(listOf("00123", "12.5"), back[0].rows[1])
        assertEquals(listOf("1234567890123456789", "-3"), back[0].rows[2])
        assertEquals("two decimals stay visible", listOf("80.50", "x"), back[0].rows.last())
        val money = folder.newFile("m.xlsx")
        money.outputStream().use { OfficeFiles.writeXlsx(listOf(OfficeFiles.Sheet("M", listOf(listOf("1,200.00", "-3,000", "1,5", "12,34")))), it) }
        assertEquals("grouped amounts become numbers and look the same; other commas stay text",
            listOf("1,200.00", "-3,000", "1,5", "12,34"), OfficeFiles.readXlsx(money).single().rows.single())
    }

    @Test fun excelDatesAreShownAsDates() {
        val file = folder.newFile("d.xlsx")
        ZipOutputStream(file.outputStream()).use { zip ->
            fun part(name: String, xml: String) {
                zip.putNextEntry(ZipEntry(name)); zip.write(xml.toByteArray()); zip.closeEntry()
            }
            part("xl/workbook.xml", """<workbook xmlns:r="r"><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>""")
            part("xl/_rels/workbook.xml.rels", """<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>""")
            part("xl/styles.xml", """<styleSheet><numFmts><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/></numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="22"/></cellXfs></styleSheet>""")
            part("xl/sharedStrings.xml", """<sst><si><r><t>rich </t></r><r><t>text</t></r></si></sst>""")
            part(
                "xl/worksheets/sheet1.xml",
                """<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" s="1"><v>46351</v></c><c r="D1" s="2"><v>46351.75</v></c><c r="E1"><v>0.30000000000000004</v></c></row></sheetData></worksheet>""",
            )
        }
        assertEquals(listOf("rich text", "2026-11-25", "", "2026-11-25 18:00", "0.3"), OfficeFiles.readXlsx(file).single().rows.single())
    }

    @Test fun presentationsListSlidesInOrderWithTheTitleFirst() {
        val file = folder.newFile("p.pptx")
        ZipOutputStream(file.outputStream()).use { zip ->
            fun part(name: String, xml: String) {
                zip.putNextEntry(ZipEntry(name)); zip.write(xml.toByteArray()); zip.closeEntry()
            }
            part("ppt/presentation.xml", """<p:presentation xmlns:p="p" xmlns:r="r"><p:sldIdLst><p:sldId id="2" r:id="rId3"/><p:sldId id="3" r:id="rId2"/></p:sldIdLst></p:presentation>""")
            part("ppt/_rels/presentation.xml.rels", """<Relationships><Relationship Id="rId2" Target="slides/slide1.xml"/><Relationship Id="rId3" Target="slides/slide2.xml"/></Relationships>""")
            fun slide(title: String, body: String) =
                """<p:sld xmlns:p="p" xmlns:a="a"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>$body</a:t></a:r></a:p></p:txBody></p:sp><p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>$title</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"""
            part("ppt/slides/slide1.xml", slide("Second", "b2"))
            part("ppt/slides/slide2.xml", slide("First", "b1"))
        }
        assertEquals(listOf(listOf("First", "b1"), listOf("Second", "b2")), OfficeFiles.readPptx(file))
    }

    @Test fun oldOrProtectedAndHostileFilesAreRefused() {
        val old = folder.newFile("old.docx").apply { writeBytes(byteArrayOf(0xD0.toByte(), 0xCF.toByte(), 0x11, 0xE0.toByte())) }
        expectRefusal { OfficeFiles.readDocx(old) }
        val notZip = folder.newFile("x.xlsx").apply { writeText("hello") }
        expectRefusal { OfficeFiles.readXlsx(notZip) }
        val bomb = folder.newFile("bomb.docx")
        ZipOutputStream(bomb.outputStream()).use { zip ->
            zip.putNextEntry(ZipEntry("word/document.xml"))
            zip.write("""<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaaaaaaaa">]><w:document><w:body><w:p><w:r><w:t>&a;</w:t></w:r></w:p></w:body></w:document>""".toByteArray())
            zip.closeEntry()
        }
        expectRefusal { OfficeFiles.readDocx(bomb) }
    }

    private fun expectRefusal(block: () -> Unit) {
        try {
            block()
            fail("expected a refusal")
        } catch (_: ConversionException) {
        }
    }

    @Test fun csvQuotesWhatNeedsQuotingAndStartsWithABom() {
        val text = OfficeFiles.csv(listOf(listOf("a,b", "say \"hi\"", " padded ", "plain"), emptyList()))
        assertEquals("\uFEFF\"a,b\",\"say \"\"hi\"\"\",\" padded \",plain\r\n\r\n", text)
        assertEquals("AB", OfficeFiles.columnName(27))
        assertEquals(27, OfficeFiles.columnOf("AB12"))
    }
}
