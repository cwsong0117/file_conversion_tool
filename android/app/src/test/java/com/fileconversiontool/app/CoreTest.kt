package com.fileconversiontool.app

import com.fileconversiontool.app.core.ConversionException
import com.fileconversiontool.app.core.DataConvert
import com.fileconversiontool.app.core.Formats
import com.fileconversiontool.app.core.JpegPdfWriter
import com.fileconversiontool.app.core.MediaConvert
import com.fileconversiontool.app.core.jpegInfo
import com.fileconversiontool.app.idcard.Watermark
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.util.Calendar
import java.util.GregorianCalendar

class FormatsTest {
    @Test fun detectsByExtensionThenMime() {
        assertEquals("jpg", Formats.detect("IMG_0001.JPG", null))
        assertEquals("jpg", Formats.detect("photo.jpeg", "image/jpeg"))
        assertEquals("heic", Formats.detect("noextension", "image/heic"))
        assertEquals("csv", Formats.detect("data", "text/csv; charset=utf-8"))
        assertEquals("txt", Formats.detect("notes.md", null))
        assertNull(Formats.detect("archive.rar", "application/x-rar"))
    }

    @Test fun offersSensibleTargets() {
        val jpg = Formats.outputs("jpg")
        assertTrue("pdf" in jpg && "png" in jpg && "jpg" !in jpg)
        assertEquals(listOf("jpg", "png", "docx", "xlsx", "txt"), Formats.outputs("pdf"))
        assertEquals(listOf("pdf", "txt"), Formats.outputs("docx"))
        assertEquals(listOf("pdf", "csv"), Formats.outputs("xlsx"))
        assertEquals("json", Formats.defaultTarget("csv"))
        assertEquals("xlsx", Formats.detect("Book1.XLSM", null))
        assertEquals("csv", Formats.detect("data.tsv", null))
        assertTrue("m4a" in Formats.outputs("mp4"))
        assertTrue(Formats.outputs("rar").isEmpty())
        assertEquals("pdf", Formats.defaultTarget("jpg"))
        assertEquals("jpg", Formats.defaultTarget("png"))
        assertNull(Formats.defaultTarget("unknown"))
    }

    @Test fun everyOutputIsAKnownFormat() {
        for (f in Formats.all) for (o in Formats.outputs(f.key)) assertNotNull("$o missing", Formats.find(o))
    }
}

class DataConvertTest {
    @Test fun parsesQuotedFieldsDoubledQuotesAndMultilineCells() {
        val rows = DataConvert.parseCsv("a,b\n\"x, y\",\"he said \"\"hi\"\"\"\n\"multi\nline\",3\n")
        assertEquals(listOf(listOf("a", "b"), listOf("x, y", "he said \"hi\""), listOf("multi\nline", "3")), rows)
    }

    @Test fun handlesWindowsLineEndingsAndBom() {
        val rows = DataConvert.parseCsv("\uFEFFid,name\r\n1,Zoë\r\n2,\"Ana\"\r\n")
        assertEquals(listOf(listOf("id", "name"), listOf("1", "Zoë"), listOf("2", "Ana")), rows)
    }

    @Test fun sniffsDelimiters() {
        assertEquals(';', DataConvert.sniffDelimiter("a;b;c\n1;2;3\n"))
        assertEquals('\t', DataConvert.sniffDelimiter("a\tb\n1\t2\n"))
        assertEquals(',', DataConvert.sniffDelimiter("a,b\n\"1,5\",2\n"))
    }

    @Test fun csvToJsonKeepsTextThatLooksLikeIds() {
        val json = JSONArray(DataConvert.csvToJson("zip,qty,price,note\n02134,3,1.5,hello\n,,,\n"))
        val first = json.getJSONObject(0)
        assertEquals("02134", first.getString("zip"))       // leading zero kept as text
        assertEquals(3L, first.getLong("qty"))
        assertEquals(1.5, first.getDouble("price"), 0.0)
        assertEquals("hello", first.getString("note"))
    }

    @Test fun csvToJsonDeduplicatesHeadersAndKeepsExtraCells() {
        val json = JSONArray(DataConvert.csvToJson("a,a,\n1,2,3,4\n"))
        val o = json.getJSONObject(0)
        assertEquals(setOf("a", "a_2", "column_3", "column_4"), o.keys().asSequence().toSet())
    }

    @Test fun jsonToCsvFlattensNestedObjectsAndLists() {
        val json = """{"users":[{"id":1,"name":"Alice","tags":["a","b"],"address":{"city":"Paris"}},{"id":2,"name":"Bob, Jr.","address":{"city":"Rome"},"score":9.5}]}"""
        val rows = DataConvert.parseCsv(DataConvert.jsonToCsv(json))
        val header = rows[0]
        assertEquals(setOf("id", "name", "tags", "address.city", "score"), header.toSet())
        fun cell(row: Int, col: String) = rows[row][header.indexOf(col)]
        assertEquals("a; b", cell(1, "tags"))
        assertEquals("Paris", cell(1, "address.city"))
        assertEquals("Bob, Jr.", cell(2, "name"))
        assertEquals("9.5", cell(2, "score"))
        assertEquals("", cell(1, "score"))
    }

    @Test fun jsonToCsvStartsWithBomForExcel() {
        assertTrue(DataConvert.jsonToCsv("[{\"a\":1}]").startsWith("\uFEFF"))
        assertFalse(DataConvert.jsonToCsv("[{\"a\":1}]", bom = false).startsWith("\uFEFF"))
    }

    @Test fun invalidInputGivesFriendlyErrors() {
        try { DataConvert.jsonToCsv("{\"a\": [1, 2,,]"); fail("expected an error") } catch (e: ConversionException) { assertTrue(e.message!!.contains("not valid")) }
        try { DataConvert.csvToJson("\n\n"); fail("expected an error") } catch (e: ConversionException) { assertTrue(e.message!!.contains("data")) }
    }

    @Test fun numberInferenceIsStrict() {
        assertEquals(42L, DataConvert.infer("42"))
        assertEquals(-3.25, DataConvert.infer("-3.25"))
        assertEquals("007", DataConvert.infer("007"))
        assertEquals("1e999", DataConvert.infer("1e999"))
        assertEquals("1234567890123456789", DataConvert.infer("1234567890123456789")) // too long: keep as text
        assertEquals("12abc", DataConvert.infer("12abc"))
    }
}

class JpegPdfTest {
    /** A JPEG-shaped byte stream (SOI, JFIF header, SOF0, scan, EOI). Only the structure matters here. */
    private fun jpeg(w: Int, h: Int, gray: Boolean = false): ByteArray {
        val comps = if (gray) 1 else 3
        val out = ByteArrayOutputStream()
        fun b(vararg v: Int) = out.write(ByteArray(v.size) { v[it].toByte() })
        b(0xFF, 0xD8)                                                            // SOI
        b(0xFF, 0xE0, 0, 16, 'J'.code, 'F'.code, 'I'.code, 'F'.code, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0) // APP0
        val sofLength = 8 + 3 * comps
        b(0xFF, 0xC0, sofLength shr 8, sofLength and 0xFF, 8, h shr 8, h and 0xFF, w shr 8, w and 0xFF, comps)  // SOF0
        repeat(comps) { b(it + 1, 0x11, 0) }
        b(0xFF, 0xDA, 0, 8, 1, 1, 0, 0, 63, 0)                                    // SOS
        out.write(ByteArray(50) { (it * 7 + 1).toByte() })                         // pretend scan data
        b(0xFF, 0xD9)                                                            // EOI
        return out.toByteArray()
    }

    @Test fun readsJpegSizeAndComponents() {
        val info = jpegInfo(jpeg(321, 123))!!
        assertEquals(321, info.width); assertEquals(123, info.height); assertEquals(3, info.components)
        assertEquals(1, jpegInfo(jpeg(50, 40, gray = true))!!.components)
        assertNull(jpegInfo(byteArrayOf(1, 2, 3, 4, 5)))
        assertNull(jpegInfo(ByteArray(0)))
    }

    private fun build(pages: Int): ByteArray {
        val out = ByteArrayOutputStream()
        val w = JpegPdfWriter(out)
        repeat(pages) {
            val data = jpeg(200 + it, 100)
            w.addPage(595f, 842f, listOf(JpegPdfWriter.Picture(data, 50f, 60f, 200f, 100f)), listOf(JpegPdfWriter.Outline(50f, 60f, 200f, 100f, 8f)))
        }
        w.close("Test (title) \\ é")
        return out.toByteArray()
    }

    @Test fun writesAStructurallyValidPdf() {
        val pdf = build(3)
        val text = String(pdf, Charsets.ISO_8859_1)
        assertTrue(text.startsWith("%PDF-1.4"))
        assertTrue(text.trimEnd().endsWith("%%EOF"))
        val startxref = Regex("startxref\\s+(\\d+)\\s+%%EOF").find(text)!!.groupValues[1].toInt()
        assertTrue("startxref must point at the xref table", text.startsWith("xref", startxref))
        val lines = text.substring(startxref).lines()
        val count = lines[1].split(" ")[1].toInt()
        assertEquals("0000000000 65535 f ", lines[2].trimEnd() + " ")
        for (id in 1 until count) {
            val offset = lines[2 + id].substring(0, 10).toInt()
            assertTrue("object $id must start at its xref offset", text.startsWith("$id 0 obj", offset))
        }
        assertTrue(Regex("/Type /Pages /Kids \\[[^]]*] /Count 3").containsMatchIn(text))
        assertEquals(3, Regex("/Type /Page /Parent").findAll(text).count())
    }

    @Test fun embedsTheJpegBytesUnchanged() {
        val data = jpeg(120, 80)
        val out = ByteArrayOutputStream()
        JpegPdfWriter(out).apply { addPage(300f, 200f, listOf(JpegPdfWriter.Picture(data, 0f, 0f, 300f, 200f))); close() }
        val pdf = out.toByteArray()
        val at = indexOf(pdf, data)
        assertTrue("the original JPEG must be inside the PDF untouched", at > 0)
        assertEquals(data.size, Regex("/Length (\\d+) >>\\s+stream").find(String(pdf, 0, at, Charsets.ISO_8859_1))!!.groupValues[1].toInt())
    }

    @Test fun placesPicturesFromTheTopLeft() {
        val out = ByteArrayOutputStream()
        JpegPdfWriter(out).apply { addPage(600f, 800f, listOf(JpegPdfWriter.Picture(jpeg(10, 10), 100f, 50f, 200f, 150f))); close() }
        // top-left origin (y=50, h=150) -> PDF bottom-left origin: y = 800 - 50 - 150 = 600
        assertTrue(String(out.toByteArray(), Charsets.ISO_8859_1).contains("q 200 0 0 150 100 600 cm /Im0 Do Q"))
    }

    @Test fun refusesAnEmptyDocument() {
        try { JpegPdfWriter(ByteArrayOutputStream()).close(); fail("expected an error") } catch (_: ConversionException) {}
    }

    private fun indexOf(haystack: ByteArray, needle: ByteArray): Int {
        outer@ for (i in 0..haystack.size - needle.size) {
            for (j in needle.indices) if (haystack[i + j] != needle[j]) continue@outer
            return i
        }
        return -1
    }
}

class WavHeaderTest {
    @Test fun buildsAStandardPcmHeader() {
        val h = MediaConvert.wavHeader(dataBytes = 176_400, sampleRate = 44100, channels = 2)
        assertEquals(44, h.size)
        assertEquals("RIFF", String(h, 0, 4)); assertEquals("WAVE", String(h, 8, 4)); assertEquals("fmt ", String(h, 12, 4)); assertEquals("data", String(h, 36, 4))
        fun le32(o: Int) = (h[o].toInt() and 0xFF) or ((h[o + 1].toInt() and 0xFF) shl 8) or ((h[o + 2].toInt() and 0xFF) shl 16) or ((h[o + 3].toInt() and 0xFF) shl 24)
        assertEquals(36 + 176_400, le32(4))
        assertEquals(44100, le32(24)); assertEquals(44100 * 2 * 2, le32(28)); assertEquals(176_400, le32(40))
        assertArrayEquals(byteArrayOf(1, 0, 2, 0), h.copyOfRange(20, 24)) // PCM, 2 channels
    }
}

class WatermarkTest {
    @Test fun labelJoinsTheTextAndTheDate() {
        assertEquals("For rental only · 25 Nov 2026", Watermark.label("  For   rental\tonly ", "25 Nov 2026"))
        assertEquals("25 Nov 2026", Watermark.label("   ", "25 Nov 2026"))
        assertEquals("For rental only", Watermark.label("For rental only", null))
        assertEquals("For rental only", Watermark.label("For rental only", "  "))
        assertEquals("", Watermark.label("  ", null))
    }

    @Test fun longTextIsCutToTheLimit() {
        assertEquals(Watermark.MAX_TEXT, Watermark.label("x".repeat(200), null).length)
    }

    @Test fun theDateIsWrittenInEnglishWhateverThePhoneLanguage() {
        assertEquals("5 Nov 2026", Watermark.dateLabel(GregorianCalendar(2026, Calendar.NOVEMBER, 5, 12, 0).time))
        assertEquals("31 Jan 2026", Watermark.dateLabel(GregorianCalendar(2026, Calendar.JANUARY, 31, 23, 59).time))
    }

    @Test fun nothingToPrintMeansNoWatermark() {
        assertNull(Watermark.spec("", false, "normal", "red"))
        assertNull(Watermark.spec("   ", false, "normal", "red"))
        val onlyDate = Watermark.spec("", true, "light", "blue", GregorianCalendar(2026, Calendar.JANUARY, 31, 9, 0).time)
        assertEquals(Watermark.Spec("31 Jan 2026", "light", "blue"), onlyDate)
    }

    @Test fun suggestionsFitTheTextLimit() {
        assertTrue(Watermark.SUGGESTIONS.isNotEmpty())
        assertTrue(Watermark.SUGGESTIONS.all { it.length <= Watermark.MAX_TEXT && Watermark.label(it, null) == it })
    }
}

@Suppress("unused")
private val keepImports = listOf(JSONObject::class)
