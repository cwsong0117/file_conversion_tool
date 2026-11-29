package com.fileconversiontool.app.core

import org.w3c.dom.Element
import org.w3c.dom.Node
import java.io.File
import java.io.OutputStream
import java.math.BigDecimal
import java.math.MathContext
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.floor
import kotlin.math.roundToLong

/**
 * Reading and writing Word, Excel and PowerPoint files (the zipped XML kinds) well enough to show their content and to
 * write tables and text. Pure Kotlin, unit tested on the JVM. Microsoft Office on a PC keeps much more of the layout.
 */
object OfficeFiles {
    data class Run(val text: String, val bold: Boolean = false, val italic: Boolean = false)

    sealed interface Block {
        data class Paragraph(val runs: List<Run>, val heading: Int = 0, val bullet: Boolean = false, val pageBreakBefore: Boolean = false) : Block {
            val text: String get() = runs.joinToString("") { it.text }
        }

        data class Table(val rows: List<List<String>>) : Block
    }

    data class Sheet(val name: String, val rows: List<List<String>>)

    private const val MAX_PART = 64L * 1024 * 1024

    // ------------------------------------------------------------------ reading
    private fun <T> withPackage(file: File, what: String, read: (ZipFile) -> T): T {
        val head = file.inputStream().use { s -> ByteArray(2).also { s.read(it) } }
        if (head[0] == 0xD0.toByte() && head[1] == 0xCF.toByte()) {
            throw ConversionException("This $what is password-protected, or an old Office format. Save it as the newer format on a PC.")
        }
        val zip = try {
            ZipFile(file)
        } catch (_: Exception) {
            throw ConversionException("This is not a valid $what.")
        }
        return zip.use(read)
    }

    private fun xml(zip: ZipFile, name: String): Element? {
        val entry = zip.getEntry(name) ?: return null
        if (entry.size > MAX_PART) throw ConversionException("The document is too large to open on the phone.")
        val bytes = zip.getInputStream(entry).use { it.readBytes() }
        // Office files never declare a DOCTYPE; refusing it closes the door on XML entity tricks
        if (String(bytes, 0, minOf(bytes.size, 2048), Charsets.ISO_8859_1).contains("<!DOCTYPE", ignoreCase = true)) {
            throw ConversionException("The document contains content that is not allowed.")
        }
        val factory = DocumentBuilderFactory.newInstance()
        factory.isNamespaceAware = false
        runCatching { factory.isExpandEntityReferences = false }
        return factory.newDocumentBuilder().parse(bytes.inputStream()).documentElement
    }

    private val Node.local: String get() = nodeName.substringAfter(':')

    private fun Node.elements(): List<Element> = (0 until childNodes.length).mapNotNull { childNodes.item(it) as? Element }

    private fun Node.child(name: String): Element? = elements().firstOrNull { it.local == name }

    private fun Node.children(name: String): List<Element> = elements().filter { it.local == name }

    private fun Node.all(name: String): List<Element> = elements().flatMap { (if (it.local == name) listOf(it) else emptyList()) + it.all(name) }

    /** An attribute by its local name ("val" matches w:val; "id" with prefix matches r:id). */
    private fun Element.attr(name: String): String? {
        val attributes = attributes
        for (i in 0 until attributes.length) {
            val a = attributes.item(i)
            if (a.nodeName == name || (':' !in name && a.nodeName.substringAfter(':') == name)) return a.nodeValue
        }
        return null
    }

    private fun relationships(zip: ZipFile, part: String): Map<String, String> {
        val folder = part.substringBeforeLast('/', "")
        val root = xml(zip, "$folder/_rels/${part.substringAfterLast('/')}.rels") ?: return emptyMap()
        return root.children("Relationship").mapNotNull { r ->
            val id = r.attr("Id") ?: return@mapNotNull null
            val target = r.attr("Target") ?: return@mapNotNull null
            id to if (target.startsWith('/')) target.drop(1) else normalize("$folder/$target")
        }.toMap()
    }

    private fun normalize(path: String): String {
        val parts = ArrayList<String>()
        for (p in path.split('/')) when (p) {
            "", "." -> Unit
            ".." -> parts.removeLastOrNull()
            else -> parts.add(p)
        }
        return parts.joinToString("/")
    }

    fun readDocx(file: File): List<Block> = withPackage(file, "Word document") { zip ->
        val root = xml(zip, "word/document.xml") ?: throw ConversionException("This is not a valid Word document.")
        val body = root.child("body") ?: throw ConversionException("This is not a valid Word document.")
        val blocks = mutableListOf<Block>()
        fun walk(container: Node) {
            for (e in container.elements()) when (e.local) {
                "p" -> blocks += paragraph(e)
                "tbl" -> blocks += Block.Table(e.children("tr").map { row -> row.children("tc").map { cell -> cell.all("p").joinToString("\n") { paragraph(it).text } } })
                "sdt" -> e.child("sdtContent")?.let(::walk)
                "customXml", "smartTag" -> walk(e)
            }
        }
        walk(body)
        blocks
    }

    private fun paragraph(p: Element): Block.Paragraph {
        val properties = p.child("pPr")
        val style = properties?.child("pStyle")?.attr("val").orEmpty()
        val heading = when {
            style.equals("Title", true) -> 1
            style.startsWith("Heading", true) -> style.filter(Char::isDigit).toIntOrNull()?.coerceIn(1, 6) ?: 2
            else -> 0
        }
        val bullet = properties?.child("numPr") != null || style.startsWith("List", true)
        var pageBreak = properties?.child("pageBreakBefore") != null
        val runs = mutableListOf<Run>()
        fun on(e: Element?, name: String): Boolean {
            val flag = e?.child(name) ?: return false
            return flag.attr("val")?.let { it != "0" && it != "false" && it != "none" } ?: true
        }
        fun walk(container: Node) {
            for (e in container.elements()) when (e.local) {
                "r" -> {
                    val rPr = e.child("rPr")
                    val text = StringBuilder()
                    for (t in e.elements()) when (t.local) {
                        "t" -> text.append(t.textContent)
                        "tab" -> text.append('\t')
                        "br", "cr" -> if (t.attr("type") == "page") pageBreak = true else text.append('\n')
                        "noBreakHyphen" -> text.append('-')
                    }
                    if (text.isNotEmpty()) runs += Run(text.toString(), on(rPr, "b"), on(rPr, "i"))
                }
                "hyperlink", "ins", "smartTag", "customXml", "fldSimple" -> walk(e)
                "sdt" -> e.child("sdtContent")?.let(::walk)
            }
        }
        walk(p)
        return Block.Paragraph(runs, heading, bullet, pageBreak)
    }

    fun readXlsx(file: File): List<Sheet> = withPackage(file, "Excel workbook") { zip ->
        val workbook = xml(zip, "xl/workbook.xml") ?: throw ConversionException("This is not a valid Excel workbook.")
        val targets = relationships(zip, "xl/workbook.xml")
        val shared = xml(zip, "xl/sharedStrings.xml")?.children("si")?.map { si ->
            si.elements().filter { it.local != "rPh" }.flatMap { e -> if (e.local == "t") listOf(e) else e.all("t") }.joinToString("") { it.textContent }
        } ?: emptyList()
        val styles = numberStyles(xml(zip, "xl/styles.xml"))
        val date1904 = workbook.child("workbookPr")?.attr("date1904").let { it == "1" || it == "true" }
        workbook.child("sheets")?.children("sheet")?.mapNotNull { s ->
            val target = targets[s.attr("r:id") ?: s.attr("id")] ?: return@mapNotNull null
            val root = xml(zip, target) ?: return@mapNotNull null
            Sheet(s.attr("name") ?: "Sheet", sheetRows(root, shared, styles, date1904))
        } ?: emptyList()
    }

    private fun sheetRows(root: Element, shared: List<String>, styles: List<NumberStyle>, date1904: Boolean): List<List<String>> {
        val rows = mutableListOf<List<String>>()
        var last = 0
        var cellsSeen = 0
        for (row in root.child("sheetData")?.children("row") ?: emptyList()) {
            val number = row.attr("r")?.toIntOrNull() ?: (last + 1)
            if (rows.isNotEmpty() && number > last + 1) rows += emptyList<String>() // keep one blank line for a gap
            last = number
            val cells = ArrayList<String>()
            for (c in row.children("c")) {
                val column = c.attr("r")?.let(::columnOf) ?: cells.size
                if (column > 1000) continue
                while (cells.size < column) cells.add("")
                val type = c.attr("t")
                val raw = c.child("v")?.textContent.orEmpty()
                val value = when (type) {
                    "s" -> shared.getOrElse(raw.toIntOrNull() ?: -1) { "" }
                    "inlineStr" -> c.child("is")?.all("t")?.joinToString("") { it.textContent }.orEmpty()
                    "b" -> if (raw == "1") "TRUE" else "FALSE"
                    "str", "e" -> raw
                    else -> formatNumber(raw, styles.getOrNull(c.attr("s")?.toIntOrNull() ?: 0) ?: NumberStyle.General, date1904)
                }
                cells.add(value)
                if (++cellsSeen > 200_000) throw ConversionException("The workbook is too large to open on the phone.")
            }
            rows += cells.dropLastWhile { it.isEmpty() }
        }
        return rows.dropLastWhile { it.isEmpty() }
    }

    /** "B3" -> 1 */
    fun columnOf(reference: String): Int {
        var column = 0
        for (ch in reference) {
            if (!ch.isLetter()) break
            column = column * 26 + (ch.uppercaseChar() - 'A' + 1)
        }
        return column - 1
    }

    /** How a cell's number is shown; enough of Excel's formats to keep dates, money and percentages readable. */
    private sealed interface NumberStyle {
        data object General : NumberStyle
        data object Date : NumberStyle
        data class Fixed(val decimals: Int, val thousands: Boolean, val percent: Boolean) : NumberStyle
    }

    private fun numberStyles(styles: Element?): List<NumberStyle> {
        if (styles == null) return emptyList()
        val custom = styles.child("numFmts")?.children("numFmt")?.associate {
            (it.attr("numFmtId")?.toIntOrNull() ?: -1) to (it.attr("formatCode") ?: "")
        } ?: emptyMap()
        val formats = styles.child("cellXfs")?.children("xf")?.map { it.attr("numFmtId")?.toIntOrNull() ?: 0 } ?: emptyList()
        return formats.map { id ->
            when {
                id in 14..22 || id in 45..47 -> NumberStyle.Date
                id == 2 -> NumberStyle.Fixed(2, false, false)
                id == 3 -> NumberStyle.Fixed(0, true, false)
                id == 4 -> NumberStyle.Fixed(2, true, false)
                id == 9 -> NumberStyle.Fixed(0, false, true)
                id == 10 -> NumberStyle.Fixed(2, false, true)
                else -> custom[id]?.let(::customStyle) ?: NumberStyle.General
            }
        }
    }

    private fun customStyle(code: String): NumberStyle {
        val bare = code.substringBefore(';').replace(Regex("\"[^\"]*\"|\\[[^]]*]|\\\\."), "").lowercase(Locale.US)
        if (bare.any { it == 'y' || it == 'd' || it == 'h' || it == 's' }) return NumberStyle.Date
        val decimals = Regex("0\\.(0+)").find(bare)?.groupValues?.get(1)?.length ?: return NumberStyle.General
        return NumberStyle.Fixed(decimals, "#,##" in bare, '%' in bare)
    }

    private fun formatNumber(raw: String, style: NumberStyle, date1904: Boolean): String = when (style) {
        NumberStyle.General -> plainNumber(raw)
        NumberStyle.Date -> excelDate(raw, date1904)
        is NumberStyle.Fixed -> raw.toDoubleOrNull()?.let { v ->
            val shown = if (style.percent) v * 100 else v
            String.format(Locale.US, if (style.thousands) "%,.${style.decimals}f" else "%.${style.decimals}f", shown) + if (style.percent) "%" else ""
        } ?: raw
    }

    private fun plainNumber(raw: String): String {
        val number = raw.toBigDecimalOrNull() ?: return raw
        val rounded = number.round(MathContext(15)).stripTrailingZeros()
        return if (rounded.compareTo(BigDecimal.ZERO) == 0) "0" else rounded.toPlainString()
    }

    private fun excelDate(raw: String, date1904: Boolean): String {
        val serial = raw.toDoubleOrNull() ?: return raw
        if (serial < 0 || serial > 2_958_465) return plainNumber(raw)
        val days = floor(serial).toLong()
        val seconds = ((serial - days) * 86_400).roundToLong()
        val epoch = if (date1904) LocalDate.of(1904, 1, 1) else LocalDate.of(1899, 12, 30)
        val moment: LocalDateTime = epoch.plusDays(days).atStartOfDay().plusSeconds(seconds)
        return when {
            days == 0L && !date1904 -> moment.format(DateTimeFormatter.ofPattern("HH:mm", Locale.US))
            seconds == 0L -> moment.toLocalDate().toString()
            else -> moment.format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm", Locale.US))
        }
    }

    /** Each slide as its lines of text, the title first. */
    fun readPptx(file: File): List<List<String>> = withPackage(file, "PowerPoint presentation") { zip ->
        val presentation = xml(zip, "ppt/presentation.xml") ?: throw ConversionException("This is not a valid PowerPoint presentation.")
        val targets = relationships(zip, "ppt/presentation.xml")
        presentation.child("sldIdLst")?.children("sldId")?.mapNotNull { id ->
            val target = targets[id.attr("r:id")] ?: return@mapNotNull null
            val slide = xml(zip, target) ?: return@mapNotNull null
            val shapes = slide.all("sp")
            val isTitle = { shape: Element -> shape.all("ph").any { it.attr("type") == "title" || it.attr("type") == "ctrTitle" } }
            val ordered = shapes.filter(isTitle) + shapes.filterNot(isTitle)
            val lines = ordered.flatMap { shape -> shape.all("p").map { p -> p.all("t").joinToString("") { it.textContent } } }
            val tables = slide.all("tbl").flatMap { table -> table.all("tr").map { row -> row.all("tc").joinToString("   ") { cell -> cell.all("t").joinToString("") { it.textContent } } } }
            (lines + tables).filter { it.isNotBlank() }
        } ?: emptyList()
    }

    // ------------------------------------------------------------------ writing
    private fun escape(text: String): String = buildString {
        for (ch in text) when {
            ch == '&' -> append("&amp;")
            ch == '<' -> append("&lt;")
            ch == '>' -> append("&gt;")
            ch == '"' -> append("&quot;")
            ch == '\t' || ch == '\n' || ch == '\r' || (ch >= ' ' && ch != '￾' && ch != '￿') -> append(ch)
        }
    }

    private fun ZipOutputStream.part(name: String, content: String) {
        putNextEntry(ZipEntry(name))
        write(("<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" + content).toByteArray(Charsets.UTF_8))
        closeEntry()
    }

    private const val RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
    private const val OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    private fun contentTypes(overrides: List<Pair<String, String>>) =
        "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">" +
            "<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/>" +
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>" +
            overrides.joinToString("") { (part, type) -> "<Override PartName=\"$part\" ContentType=\"$type\"/>" } + "</Types>"

    private fun mainRelationship(target: String) =
        "<Relationships xmlns=\"$RELS_NS\"><Relationship Id=\"rId1\" Type=\"$OFFICE_REL/officeDocument\" Target=\"$target\"/></Relationships>"

    /** A Word document; each list of [pages] starts on a new page. */
    fun writeDocx(pages: List<List<Block>>, out: OutputStream) {
        val body = StringBuilder()
        pages.forEachIndexed { index, blocks ->
            if (index > 0) body.append("<w:p><w:r><w:br w:type=\"page\"/></w:r></w:p>")
            for (block in blocks) when (block) {
                is Block.Paragraph -> body.append(paragraphXml(block))
                is Block.Table -> body.append(tableXml(block))
            }
        }
        ZipOutputStream(out).use { zip ->
            zip.part("[Content_Types].xml", contentTypes(listOf("/word/document.xml" to "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml")))
            zip.part("_rels/.rels", mainRelationship("word/document.xml"))
            zip.part(
                "word/document.xml",
                "<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>$body" +
                    "<w:sectPr><w:pgSz w:w=\"11906\" w:h=\"16838\"/><w:pgMar w:top=\"1134\" w:right=\"1134\" w:bottom=\"1134\" w:left=\"1134\"/></w:sectPr></w:body></w:document>",
            )
        }
    }

    private fun runXml(run: Run, halfPoints: Int?): String {
        val properties = (if (run.bold) "<w:b/>" else "") + (if (run.italic) "<w:i/>" else "") + (halfPoints?.let { "<w:sz w:val=\"$it\"/>" } ?: "")
        val pieces = run.text.split('\t')
        val text = pieces.joinToString("<w:tab/>") { "<w:t xml:space=\"preserve\">${escape(it)}</w:t>" }
        return "<w:r>" + (if (properties.isEmpty()) "" else "<w:rPr>$properties</w:rPr>") + text + "</w:r>"
    }

    private fun paragraphXml(p: Block.Paragraph): String {
        val size = when (p.heading) {
            1 -> 36
            2 -> 30
            3 -> 26
            0 -> null
            else -> 24
        }
        val runs = p.runs.map { if (p.heading > 0) it.copy(bold = true) else it }
        val bullet = if (p.bullet) "<w:r><w:t xml:space=\"preserve\">• </w:t></w:r>" else ""
        return "<w:p>" + bullet + runs.joinToString("") { runXml(it, size) } + "</w:p>"
    }

    private fun tableXml(t: Block.Table): String {
        val columns = t.rows.maxOfOrNull { it.size } ?: return ""
        val width = 9600 / columns.coerceAtLeast(1)
        val border = listOf("top", "left", "bottom", "right", "insideH", "insideV").joinToString("") { "<w:$it w:val=\"single\" w:sz=\"4\" w:color=\"BFBFBF\"/>" }
        val rows = t.rows.joinToString("") { row ->
            "<w:tr>" + (0 until columns).joinToString("") { i ->
                "<w:tc><w:tcPr><w:tcW w:w=\"$width\" w:type=\"dxa\"/></w:tcPr><w:p>" + runXml(Run(row.getOrElse(i) { "" }), null) + "</w:p></w:tc>"
            } + "</w:tr>"
        }
        return "<w:tbl><w:tblPr><w:tblW w:w=\"0\" w:type=\"auto\"/><w:tblBorders>$border</w:tblBorders></w:tblPr>$rows</w:tbl><w:p/>"
    }

    private val NUMBER = Regex("^-?(0|[1-9]\\d{0,14})(\\.\\d{1,15})?$")

    /** "1,200" or "12,345.50": digits grouped in threes. */
    private val GROUPED = Regex("^-?[1-9]\\d{0,2}(,\\d{3}){1,4}(\\.\\d{1,10})?$")

    // cell styles: 0 general, 1 "0.00", 2 "#,##0", 3 "#,##0.00" (Excel's built-in formats 2, 3 and 4)
    private val STYLES =
        "<styleSheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\">" +
            "<fonts count=\"1\"><font><sz val=\"11\"/><name val=\"Calibri\"/></font></fonts>" +
            "<fills count=\"2\"><fill><patternFill patternType=\"none\"/></fill><fill><patternFill patternType=\"gray125\"/></fill></fills>" +
            "<borders count=\"1\"><border><left/><right/><top/><bottom/><diagonal/></border></borders>" +
            "<cellStyleXfs count=\"1\"><xf numFmtId=\"0\" fontId=\"0\" fillId=\"0\" borderId=\"0\"/></cellStyleXfs>" +
            "<cellXfs count=\"4\">" +
            listOf(0, 2, 3, 4).joinToString("") { "<xf numFmtId=\"$it\" fontId=\"0\" fillId=\"0\" borderId=\"0\" xfId=\"0\"" + (if (it > 0) " applyNumberFormat=\"1\"" else "") + "/>" } +
            "</cellXfs><cellStyles count=\"1\"><cellStyle name=\"Normal\" xfId=\"0\" builtinId=\"0\"/></cellStyles></styleSheet>"

    /** The cell for [value]: a number (keeping how it was written) when it clearly is one, else text. */
    private fun cellXml(reference: String, value: String): String {
        val decimals = value.substringAfter('.', "").length
        val grouped = GROUPED.matches(value) && value.count(Char::isDigit) <= 15
        val plain = value.replace(",", "")
        return when {
            value.isEmpty() -> ""
            grouped -> "<c r=\"$reference\" s=\"" + (if (decimals == 2) 3 else if (decimals == 0) 2 else 0) + "\"><v>$plain</v></c>"
            NUMBER.matches(value) && value.count(Char::isDigit) <= 15 ->
                "<c r=\"$reference\"" + (if (decimals == 2) " s=\"1\"" else "") + "><v>$value</v></c>"
            else -> "<c r=\"$reference\" t=\"inlineStr\"><is><t xml:space=\"preserve\">${escape(value)}</t></is></c>"
        }
    }

    fun columnName(index: Int): String {
        var n = index + 1
        val name = StringBuilder()
        while (n > 0) {
            val remainder = (n - 1) % 26
            name.insert(0, 'A' + remainder)
            n = (n - 1) / 26
        }
        return name.toString()
    }

    private fun sheetNames(sheets: List<Sheet>): List<String> {
        val used = HashSet<String>()
        return sheets.mapIndexed { i, s ->
            val base = s.name.replace(Regex("[\\[\\]:*?/\\\\]"), " ").trim().take(31).ifEmpty { "Sheet${i + 1}" }
            var name = base
            var k = 2
            while (!used.add(name.lowercase(Locale.US))) name = base.take(31 - 4) + " (${k++})"
            name
        }
    }

    /** An Excel workbook. Numbers become numbers; everything else (also long ids and codes with leading zeros) stays text. */
    fun writeXlsx(sheets: List<Sheet>, out: OutputStream) {
        val all = sheets.ifEmpty { listOf(Sheet("Sheet1", emptyList())) }
        val names = sheetNames(all)
        ZipOutputStream(out).use { zip ->
            zip.part(
                "[Content_Types].xml",
                contentTypes(
                    listOf(
                        "/xl/workbook.xml" to "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
                        "/xl/styles.xml" to "application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml",
                    ) + all.indices.map { "/xl/worksheets/sheet${it + 1}.xml" to "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml" },
                ),
            )
            zip.part("xl/styles.xml", STYLES)
            zip.part("_rels/.rels", mainRelationship("xl/workbook.xml"))
            zip.part(
                "xl/workbook.xml",
                "<workbook xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" xmlns:r=\"$OFFICE_REL\"><sheets>" +
                    names.mapIndexed { i, n -> "<sheet name=\"${escape(n)}\" sheetId=\"${i + 1}\" r:id=\"rId${i + 1}\"/>" }.joinToString("") +
                    "</sheets></workbook>",
            )
            zip.part(
                "xl/_rels/workbook.xml.rels",
                "<Relationships xmlns=\"$RELS_NS\">" +
                    all.indices.joinToString("") { "<Relationship Id=\"rId${it + 1}\" Type=\"$OFFICE_REL/worksheet\" Target=\"worksheets/sheet${it + 1}.xml\"/>" } +
                    "<Relationship Id=\"rId${all.size + 1}\" Type=\"$OFFICE_REL/styles\" Target=\"styles.xml\"/>" +
                    "</Relationships>",
            )
            all.forEachIndexed { i, sheet ->
                val rows = sheet.rows.mapIndexed { r, cells ->
                    "<row r=\"${r + 1}\">" + cells.mapIndexed { c, value -> cellXml(columnName(c) + (r + 1), value) }.joinToString("") + "</row>"
                }.joinToString("")
                zip.part("xl/worksheets/sheet${i + 1}.xml", "<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\"><sheetData>$rows</sheetData></worksheet>")
            }
        }
    }

    /** RFC 4180 text with a byte-order mark, so Excel reads it as UTF-8. */
    fun csv(rows: List<List<String>>): String {
        fun quote(v: String) = if (v.any { it == ',' || it == '"' || it == '\n' || it == '\r' } || v != v.trim()) "\"" + v.replace("\"", "\"\"") + "\"" else v
        return "\uFEFF" + rows.joinToString("") { row -> row.joinToString(",") { quote(it) } + "\r\n" }
    }
}
