package com.fileconversiontool.app.core

import com.tom_roush.pdfbox.io.MemoryUsageSetting
import com.tom_roush.pdfbox.multipdf.PDFMergerUtility
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PageMode
import com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.outline.PDDocumentOutline
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.outline.PDOutlineItem
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.outline.PDOutlineNode
import java.io.File
import java.io.IOException

/** Join several PDF files into one, in the order given (the "Combine PDFs" tool). */
object PdfMerge {
    /** One PDF to add. [password] opens a protected file; [title] names its bookmark. */
    class Part(val file: File, val title: String, val password: String? = null)

    /** A file is protected: it needs a password, or [wrong] the one given is not right. */
    class PasswordNeeded(val wrong: Boolean) : Exception()

    /** A bookmark of the combined file: [page] counts from 0, -1 goes nowhere. */
    data class Mark(val title: String, val level: Int, val page: Int)

    private const val MAX_MARKS = 5000 // a damaged outline can loop forever

    /** Is this a PDF at all? (Pickers sometimes hand over other files.) */
    fun looksLikePdf(file: File): Boolean = file.inputStream().use { s ->
        val head = ByteArray(1024)
        val n = s.read(head)
        n > 0 && "%PDF-" in String(head, 0, n, Charsets.ISO_8859_1)
    }

    /** The number of pages; throws [PasswordNeeded] for a protected file without the right password. */
    fun pageCount(file: File, name: String, password: String? = null): Int = open(file, name, password).use { it.numberOfPages }

    private fun open(file: File, name: String, password: String?): PDDocument = try {
        PDDocument.load(file, password.orEmpty(), MemoryUsageSetting.setupTempFileOnly())
    } catch (e: InvalidPasswordException) {
        throw PasswordNeeded(!password.isNullOrEmpty())
    } catch (e: IOException) {
        throw ConversionException("$name could not be opened. It may be damaged or not really a PDF.")
    }

    /**
     * Write [parts] one after another into [out]. Each file keeps its own bookmarks (moved to its new page
     * numbers); with [bookmarkEachFile] they go under a new bookmark named after the file. Protected files
     * are unlocked with their password and the result has none. Returns the number of pages written.
     */
    fun merge(
        parts: List<Part>,
        out: File,
        bookmarkEachFile: Boolean,
        progress: (Float) -> Unit = {},
        checkCancelled: () -> Unit = {},
    ): Int {
        if (parts.isEmpty()) throw ConversionException("Choose the PDFs to combine first.")
        val opened = ArrayList<PDDocument>() // the sources must stay open until the result is saved
        try {
            val dest = PDDocument(MemoryUsageSetting.setupTempFileOnly())
            opened += dest
            val merger = PDFMergerUtility().apply { isIgnoreAcroFormErrors = true }
            val marks = ArrayList<Mark>()
            var pages = 0
            parts.forEachIndexed { i, part ->
                checkCancelled()
                val src = open(part.file, part.title, part.password)
                opened += src
                if (src.isEncrypted) src.isAllSecurityToBeRemoved = true
                val count = src.numberOfPages
                if (count > 0) {
                    val shift = if (bookmarkEachFile) 1 else 0
                    if (bookmarkEachFile) marks += Mark(part.title, 0, pages)
                    for (m in bookmarks(src)) marks += Mark(m.title, m.level + shift, if (m.page >= 0) m.page + pages else -1)
                    src.documentCatalog.documentOutline = null // rebuilt below, so the page numbers fit the combined file
                    try {
                        merger.appendDocument(dest, src)
                    } catch (e: IOException) {
                        throw ConversionException("${part.title} could not be added: ${e.message ?: "it may be damaged"}.")
                    }
                    pages += count
                }
                progress((i + 1f) / (parts.size + 1f))
            }
            if (pages == 0) throw ConversionException("These PDFs have no pages.")
            writeBookmarks(dest, marks, collapseFiles = bookmarkEachFile)
            checkCancelled()
            dest.save(out)
            progress(1f)
            return pages
        } finally {
            opened.asReversed().forEach { runCatching { it.close() } }
        }
    }

    /** The bookmarks of [doc] in reading order, with the page each one opens. */
    fun bookmarks(doc: PDDocument): List<Mark> {
        val root = doc.documentCatalog.documentOutline ?: return emptyList()
        val tree = doc.pages
        val found = ArrayList<Mark>()
        fun walk(node: PDOutlineNode, level: Int) {
            for (item in node.children()) {
                if (found.size >= MAX_MARKS || level > 50) return
                val page = runCatching { item.findDestinationPage(doc)?.let(tree::indexOf) ?: -1 }.getOrDefault(-1)
                found += Mark(item.title.orEmpty(), level, page)
                walk(item, level + 1)
            }
        }
        runCatching { walk(root, 0) }
        return found
    }

    /** Replace the outline of [doc] with [marks]; levels that skip a step are attached to the nearest parent. */
    fun writeBookmarks(doc: PDDocument, marks: List<Mark>, collapseFiles: Boolean) {
        if (marks.isEmpty()) return
        val outline = PDDocumentOutline()
        val parents = arrayListOf<PDOutlineNode>(outline) // parents[level] receives the bookmarks of that level
        val top = ArrayList<PDOutlineItem>()
        for (m in marks) {
            val level = m.level.coerceIn(0, parents.size - 1)
            while (parents.size > level + 1) parents.removeAt(parents.lastIndex)
            val item = PDOutlineItem()
            item.title = m.title.ifBlank { "Untitled" }
            if (m.page in 0 until doc.numberOfPages) item.setDestination(doc.getPage(m.page))
            parents[level].addLast(item)
            parents += item
            if (level == 0) top += item
        }
        // a long combined outline is easier to read with each file folded
        if (collapseFiles) top.filter { it.hasChildren() }.forEach { it.closeNode() }
        doc.documentCatalog.documentOutline = outline
        if (collapseFiles) doc.documentCatalog.pageMode = PageMode.USE_OUTLINES
    }
}
