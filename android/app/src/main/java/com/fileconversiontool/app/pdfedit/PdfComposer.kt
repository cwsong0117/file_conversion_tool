package com.fileconversiontool.app.pdfedit

import android.graphics.Color
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.io.MemoryUsageSetting
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import com.tom_roush.pdfbox.pdmodel.encryption.AccessPermission
import com.tom_roush.pdfbox.pdmodel.encryption.StandardProtectionPolicy
import com.tom_roush.pdfbox.pdmodel.graphics.color.PDColor
import com.tom_roush.pdfbox.pdmodel.graphics.color.PDDeviceRGB
import com.tom_roush.pdfbox.pdmodel.interactive.action.PDActionGoTo
import com.tom_roush.pdfbox.pdmodel.interactive.action.PDActionURI
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationLink
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationText
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationTextMarkup
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDBorderStyleDictionary
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.destination.PDPageFitDestination
import java.io.File
import java.util.UUID

/** What belongs to one save rather than to the document's undoable state. */
data class SaveOptions(val password: String? = null)

/**
 * Builds the edited PDF: the opened document with its pages rearranged as in the editor, the user's objects stamped on
 * top (text, pictures, shapes, drawings, signatures), page numbers and watermark, filled form fields, and markers,
 * notes and links added as real PDF annotations. Pages with redaction boxes are then turned into pictures.
 */
object PdfComposer {
    fun compose(source: File, state: DocState, images: ImageStore?, out: File, progress: (Float) -> Unit = {}) =
        compose(mapOf(MAIN_FILE to source), state, images, out, SaveOptions(), progress)

    /** [files] holds every PDF the pages come from, by key ([MAIN_FILE] is the opened one), without encryption. */
    fun compose(files: Map<String, File>, state: DocState, images: ImageStore?, out: File, options: SaveOptions = SaveOptions(), progress: (Float) -> Unit = {}) {
        require(state.pages.isNotEmpty()) { "a PDF needs at least one page" }
        out.parentFile?.mkdirs()
        val redacted = state.pages.indices.filter { i -> state.pages[i].objects.any { it.kind == Kind.REDACT } }
        val password = options.password?.takeIf { it.isNotEmpty() }
        val staged = if (redacted.isEmpty()) out else File(out.parentFile, out.name + ".stage")
        val drawer = OverlayDrawer(images)
        val opened = HashMap<String, PDDocument>() // other files must stay open until the result is written
        try {
            PDDocument.load(files.getValue(MAIN_FILE), MemoryUsageSetting.setupTempFileOnly()).use { doc ->
                PageAssembly.arrange(doc, state.pages) { key ->
                    opened.getOrPut(key) {
                        val file = files.getValue(if (key == PageAssembly.MAIN_COPY) MAIN_FILE else key)
                        PDDocument.load(file, MemoryUsageSetting.setupTempFileOnly())
                    }
                }
                Forms.apply(doc, state.formValues)
                val count = state.pages.size
                for ((i, pageState) in state.pages.withIndex()) {
                    val becomesPicture = i in redacted
                    // changed lines: take the old characters out; a patch whose characters are all gone is not drawn
                    val removed = TextRemover.remove(doc, i, pageState.objects.flatMap { it.removes })
                    // a page that becomes a picture gets its markers painted in, since its annotations are dropped
                    val content = pageState.objects.filter { if (becomesPicture) it.kind != Kind.LINK else !it.kind.isAnnotation }
                        .filterNot { it.removes.isNotEmpty() && removed.containsAll(it.removes) }
                    if (content.isNotEmpty() || state.numbering != null || state.watermark != null) {
                        val geo = PageGeometry.of(doc.getPage(i))
                        OverlayStamper.stamp(doc, i) { canvas ->
                            drawer.draw(canvas, content, forSave = !becomesPicture)
                            Decorations.draw(canvas, geo, state.numbering, state.watermark, i, count)
                        }
                    }
                    val annotations = pageState.objects.filter { it.kind.isAnnotation && !becomesPicture }
                    if (annotations.isNotEmpty()) addAnnotations(doc, i, annotations, state)
                    progress((i + 1f) / count * 0.9f)
                }
                state.info?.let { applyInfo(doc, it) }
                if (redacted.isEmpty() && password != null) protect(doc, password)
                doc.save(staged)
            }
        } finally {
            opened.values.forEach { it.close() }
        }
        if (redacted.isNotEmpty()) {
            try {
                Redaction.flatten(staged, redacted, out, password)
            } finally {
                staged.delete()
            }
        }
        progress(1f)
    }

    /** AES-256 password protection: the password is needed to open the file. */
    fun protect(doc: PDDocument, password: String) {
        val policy = StandardProtectionPolicy(UUID.randomUUID().toString(), password, AccessPermission())
        policy.encryptionKeyLength = 256
        doc.protect(policy)
    }

    private fun applyInfo(doc: PDDocument, info: DocInfo) {
        val d = doc.documentInformation
        d.title = info.title.trim().ifEmpty { null }
        d.author = info.author.trim().ifEmpty { null }
        d.subject = info.subject.trim().ifEmpty { null }
        d.keywords = info.keywords.trim().ifEmpty { null }
        doc.documentCatalog.cosObject.removeItem(COSName.METADATA) // an old XMP block would still show the old values
    }

    private fun rgb(color: Int) = PDColor(floatArrayOf(Color.red(color) / 255f, Color.green(color) / 255f, Color.blue(color) / 255f), PDDeviceRGB.INSTANCE)

    /** A page-space point (top-left origin, y down) in PDF user space. */
    private fun pdfPoint(g: PageGeometry, p: Pt) = Pt(g.x0 + p.x, g.y0 + g.height - p.y)

    private fun addAnnotations(doc: PDDocument, pageIndex: Int, objects: List<EditObject>, state: DocState) {
        val page = doc.getPage(pageIndex)
        val g = PageGeometry.of(page)
        val list = page.annotations
        for (o in objects) {
            // the object's corners as the user sees them (it may be turned, e.g. upright on a rotated page)
            val corners = listOf(Handle.TL, Handle.TR, Handle.BL, Handle.BR).map { pdfPoint(g, ObjectOps.handlePoint(o, it, 0f)) }
            val x0 = corners.minOf { it.x }
            val y0 = corners.minOf { it.y }
            val r = PDRectangle(x0, y0, corners.maxOf { it.x } - x0, corners.maxOf { it.y } - y0)
            when (o.kind) {
                Kind.HIGHLIGHT, Kind.UNDERLINE, Kind.STRIKEOUT -> {
                    val subtype = when (o.kind) {
                        Kind.HIGHLIGHT -> PDAnnotationTextMarkup.SUB_TYPE_HIGHLIGHT
                        Kind.UNDERLINE -> PDAnnotationTextMarkup.SUB_TYPE_UNDERLINE
                        else -> PDAnnotationTextMarkup.SUB_TYPE_STRIKEOUT
                    }
                    val a = PDAnnotationTextMarkup(subtype)
                    a.rectangle = r
                    // quad points in the order Acrobat writes them: top-left, top-right, bottom-left, bottom-right
                    a.quadPoints = corners.flatMap { listOf(it.x, it.y) }.toFloatArray()
                    a.color = rgb(o.color)
                    a.constantOpacity = o.opacity
                    a.isPrinted = true
                    a.constructAppearances()
                    list.add(a)
                }
                Kind.NOTE -> {
                    val a = PDAnnotationText()
                    a.rectangle = r
                    a.contents = o.text
                    a.color = rgb(o.color)
                    a.isPrinted = true
                    runCatching { a.constructAppearances() } // draws the note icon where the library can
                    list.add(a)
                }
                Kind.LINK -> {
                    val a = PDAnnotationLink()
                    a.rectangle = r
                    a.borderStyle = PDBorderStyleDictionary().apply { width = 0f }
                    if (o.text.startsWith(PAGE_LINK)) {
                        val target = state.indexOf(o.text.removePrefix(PAGE_LINK))
                        if (target < 0) continue // the page it pointed to was deleted
                        val destination = PDPageFitDestination()
                        destination.page = doc.getPage(target)
                        a.action = PDActionGoTo().also { it.destination = destination }
                    } else {
                        a.action = PDActionURI().also { it.uri = normalizeLink(o.text) }
                    }
                    list.add(a)
                }
                else -> Unit
            }
        }
        page.annotations = list
    }
}
