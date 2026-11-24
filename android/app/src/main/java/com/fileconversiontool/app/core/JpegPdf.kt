package com.fileconversiontool.app.core

import java.io.OutputStream
import java.util.Locale

/** Size and colour components of a JPEG, read from its SOF marker. */
data class JpegInfo(val width: Int, val height: Int, val components: Int)

fun jpegInfo(data: ByteArray): JpegInfo? {
    if (data.size < 4 || data[0] != 0xFF.toByte() || data[1] != 0xD8.toByte()) return null
    var i = 2
    while (i + 9 < data.size) {
        if (data[i] != 0xFF.toByte()) { i++; continue }
        val marker = data[i + 1].toInt() and 0xFF
        if (marker == 0xD8 || marker == 0x01 || marker in 0xD0..0xD7 || marker == 0xFF) { i++; continue }
        val length = ((data[i + 2].toInt() and 0xFF) shl 8) or (data[i + 3].toInt() and 0xFF)
        val isSof = marker in 0xC0..0xCF && marker != 0xC4 && marker != 0xC8 && marker != 0xCC
        if (isSof) {
            val h = ((data[i + 5].toInt() and 0xFF) shl 8) or (data[i + 6].toInt() and 0xFF)
            val w = ((data[i + 7].toInt() and 0xFF) shl 8) or (data[i + 8].toInt() and 0xFF)
            val comps = data[i + 9].toInt() and 0xFF
            return if (w > 0 && h > 0) JpegInfo(w, h, comps) else null
        }
        if (marker == 0xDA || length < 2) return null
        i += 2 + length
    }
    return null
}

/**
 * A minimal PDF writer for picture pages. JPEG data is embedded as-is (DCTDecode), which keeps
 * photo PDFs small and avoids recompressing photos that are already JPEG.
 * Coordinates are in PDF points with the origin at the TOP-left of the page.
 */
class JpegPdfWriter(private val out: OutputStream) {
    class Picture(val jpeg: ByteArray, val x: Float, val y: Float, val w: Float, val h: Float) {
        val info: JpegInfo = jpegInfo(jpeg) ?: throw ConversionException("Internal error: invalid JPEG data.")
    }

    class Outline(val x: Float, val y: Float, val w: Float, val h: Float, val radius: Float, val gray: Float = 0.73f, val lineWidth: Float = 0.6f)

    private var pos = 0L
    private val offsets = HashMap<Int, Long>()
    private val pageIds = mutableListOf<Int>()
    private var nextId = 3 // 1 = catalog, 2 = page tree

    init {
        write("%PDF-1.4\n")
        write(byteArrayOf('%'.code.toByte(), 0xE2.toByte(), 0xE3.toByte(), 0xCF.toByte(), 0xD3.toByte(), '\n'.code.toByte()))
    }

    private fun write(s: String) = write(s.toByteArray(Charsets.ISO_8859_1))
    private fun write(b: ByteArray) {
        out.write(b)
        pos += b.size
    }

    private fun begin(id: Int) {
        offsets[id] = pos
        write("$id 0 obj\n")
    }

    private fun num(v: Float): String {
        val s = String.format(Locale.US, "%.3f", v)
        return s.trimEnd('0').trimEnd('.').ifEmpty { "0" }
    }

    fun addPage(widthPt: Float, heightPt: Float, pictures: List<Picture>, outlines: List<Outline> = emptyList()) {
        val imageIds = pictures.map { pic ->
            val id = nextId++
            begin(id)
            val cs = when (pic.info.components) {
                1 -> "/DeviceGray"
                4 -> "/DeviceCMYK /Decode [1 0 1 0 1 0 1 0]"
                else -> "/DeviceRGB"
            }
            write("<< /Type /XObject /Subtype /Image /Width ${pic.info.width} /Height ${pic.info.height} /ColorSpace $cs /BitsPerComponent 8 /Filter /DCTDecode /Length ${pic.jpeg.size} >>\nstream\n")
            write(pic.jpeg)
            write("\nendstream\nendobj\n")
            id
        }
        val content = StringBuilder()
        pictures.forEachIndexed { i, p ->
            content.append("q ${num(p.w)} 0 0 ${num(p.h)} ${num(p.x)} ${num(heightPt - p.y - p.h)} cm /Im$i Do Q\n")
        }
        for (o in outlines) {
            content.append("q ${num(o.gray)} G ${num(o.lineWidth)} w ")
            content.append(roundedRect(o.x, heightPt - o.y - o.h, o.w, o.h, o.radius))
            content.append(" S Q\n")
        }
        val bytes = content.toString().toByteArray(Charsets.ISO_8859_1)
        val contentId = nextId++
        begin(contentId)
        write("<< /Length ${bytes.size} >>\nstream\n")
        write(bytes)
        write("\nendstream\nendobj\n")
        val pageId = nextId++
        begin(pageId)
        val xobjects = imageIds.indices.joinToString(" ") { "/Im$it ${imageIds[it]} 0 R" }
        write("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${num(widthPt)} ${num(heightPt)}] " +
            "/Resources << /XObject << $xobjects >> /ProcSet [/PDF /ImageB /ImageC] >> /Contents $contentId 0 R >>\nendobj\n")
        pageIds += pageId
    }

    private fun roundedRect(x: Float, y: Float, w: Float, h: Float, r0: Float): String {
        val r = r0.coerceIn(0f, minOf(w, h) / 2)
        if (r <= 0f) return "${num(x)} ${num(y)} ${num(w)} ${num(h)} re"
        val k = 0.5523f * r
        val sb = StringBuilder()
        sb.append("${num(x + r)} ${num(y)} m ")
        sb.append("${num(x + w - r)} ${num(y)} l ")
        sb.append("${num(x + w - r + k)} ${num(y)} ${num(x + w)} ${num(y + r - k)} ${num(x + w)} ${num(y + r)} c ")
        sb.append("${num(x + w)} ${num(y + h - r)} l ")
        sb.append("${num(x + w)} ${num(y + h - r + k)} ${num(x + w - r + k)} ${num(y + h)} ${num(x + w - r)} ${num(y + h)} c ")
        sb.append("${num(x + r)} ${num(y + h)} l ")
        sb.append("${num(x + r - k)} ${num(y + h)} ${num(x)} ${num(y + h - r + k)} ${num(x)} ${num(y + h - r)} c ")
        sb.append("${num(x)} ${num(y + r)} l ")
        sb.append("${num(x)} ${num(y + r - k)} ${num(x + r - k)} ${num(y)} ${num(x + r)} ${num(y)} c h")
        return sb.toString()
    }

    private fun pdfString(s: String): String {
        // PDFDocEncoding covers Latin-1; anything else is replaced so the file stays valid.
        val sb = StringBuilder("(")
        for (ch in s) {
            when {
                ch == '(' || ch == ')' || ch == '\\' -> sb.append('\\').append(ch)
                ch.code in 32..126 || ch.code in 160..255 -> sb.append(ch)
                else -> sb.append('?')
            }
        }
        return sb.append(')').toString()
    }

    fun close(title: String = "") {
        if (pageIds.isEmpty()) throw ConversionException("The PDF has no pages.")
        begin(1)
        write("<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
        begin(2)
        write("<< /Type /Pages /Kids [${pageIds.joinToString(" ") { "$it 0 R" }}] /Count ${pageIds.size} >>\nendobj\n")
        val infoId = nextId++
        begin(infoId)
        write("<< /Producer (File Conversion Tool) /Title ${pdfString(title)} >>\nendobj\n")
        val xref = pos
        val count = nextId - 1
        write("xref\n0 ${count + 1}\n0000000000 65535 f \n")
        for (id in 1..count) {
            write(String.format(Locale.US, "%010d 00000 n \n", offsets[id] ?: 0L))
        }
        write("trailer\n<< /Size ${count + 1} /Root 1 0 R /Info $infoId 0 R >>\nstartxref\n$xref\n%%EOF\n")
        out.flush()
    }
}

object PageSizes {
    const val A4_W = 595.276f
    const val A4_H = 841.89f
    const val LETTER_W = 612f
    const val LETTER_H = 792f

    fun points(name: String): Pair<Float, Float> = if (name == "letter") LETTER_W to LETTER_H else A4_W to A4_H
}
