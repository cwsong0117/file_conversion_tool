package com.fileconversiontool.app.core

import android.util.Xml
import org.xmlpull.v1.XmlPullParser
import java.io.FilterInputStream
import java.io.InputStream
import java.util.zip.ZipInputStream

/** Extract the text of a Word (.docx) document: paragraphs, tabs, line breaks and table cells. */
object DocxText {
    fun extract(input: InputStream): String {
        val buffered = input.buffered()
        buffered.mark(8)
        val head = ByteArray(8)
        val n = buffered.read(head)
        buffered.reset()
        if (n == 8 && head[0] == 0xD0.toByte() && head[1] == 0xCF.toByte()) {
            throw ConversionException("This Word document is password-protected (or an old .doc file).")
        }
        ZipInputStream(buffered).use { zip ->
            var entry = zip.nextEntry
            while (entry != null) {
                if (entry.name == "word/document.xml") {
                    return parse(object : FilterInputStream(zip) { override fun close() {} })
                }
                entry = zip.nextEntry
            }
        }
        throw ConversionException("This is not a valid Word document.")
    }

    private fun parse(stream: InputStream): String {
        val parser = Xml.newPullParser()
        parser.setFeature(XmlPullParser.FEATURE_PROCESS_NAMESPACES, false)
        parser.setInput(stream, "UTF-8")
        val sb = StringBuilder()
        var inText = false
        var event = parser.eventType
        while (event != XmlPullParser.END_DOCUMENT) {
            when (event) {
                XmlPullParser.START_TAG -> when (parser.name) {
                    "w:t" -> inText = true
                    "w:tab" -> sb.append('\t')
                    "w:br", "w:cr" -> sb.append('\n')
                }
                XmlPullParser.TEXT -> if (inText) sb.append(parser.text)
                XmlPullParser.END_TAG -> when (parser.name) {
                    "w:t" -> inText = false
                    "w:p" -> sb.append('\n')
                    "w:tc" -> if (sb.endsWith("\n")) { sb.setLength(sb.length - 1); sb.append('\t') } else sb.append('\t')
                    "w:tr" -> { if (sb.endsWith("\t")) sb.setLength(sb.length - 1); sb.append('\n') }
                }
            }
            event = parser.next()
        }
        return sb.toString().replace(Regex("\n{3,}"), "\n\n").trim() + "\n"
    }
}
