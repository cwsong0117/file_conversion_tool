package com.fileconversiontool.app.pdfedit

import com.tom_roush.pdfbox.contentstream.operator.Operator
import com.tom_roush.pdfbox.cos.COSArray
import com.tom_roush.pdfbox.cos.COSBase
import com.tom_roush.pdfbox.cos.COSDictionary
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.pdfparser.PDFStreamParser
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDResources
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import com.tom_roush.pdfbox.pdmodel.graphics.form.PDFormXObject
import java.util.Collections
import java.util.IdentityHashMap

/**
 * Rebuilds the page list of the opened PDF the way the editor arranged it, keeping the document's own things (form
 * fields, links, bookmarks) — and removing everything that belonged only to deleted pages, so a deleted page's text,
 * pictures and form values are really gone from the saved file.
 */
object PageAssembly {
    /** Key under which [open] is asked for a second, independent copy of the opened PDF (to duplicate its pages). */
    const val MAIN_COPY = "$MAIN_FILE#copy"

    /**
     * Rearrange [doc] (the opened PDF) to [pages]. Other files are asked for with [open]; the caller must keep them open
     * until [doc] has been saved, and close them afterwards.
     */
    fun arrange(doc: PDDocument, pages: List<PageState>, open: (String) -> PDDocument) {
        val originals = doc.pages.toList()
        originals.forEach(::materialize)
        val used = HashSet<Int>()
        val ordered = pages.map { ps ->
            val page: PDPage = when (val s = ps.source) {
                is PageSource.Pdf -> if (s.file == MAIN_FILE && used.add(s.index)) {
                    originals[s.index]
                } else {
                    val source = open(if (s.file == MAIN_FILE) MAIN_COPY else s.file).getPage(s.index)
                    materialize(source)
                    importCopy(doc, source)
                }
                is PageSource.Blank -> PDPage(PDRectangle(s.width, s.height))
            }
            page.rotation = Math.floorMod(page.rotation + ps.turn, 360)
            page
        }
        val deleted = originals.filterIndexed { i, _ -> i !in used }
        val rearranged = ordered.size != originals.size || ordered.indices.any { ordered[it] !== originals[it] }
        if (deleted.isNotEmpty()) {
            removeFields(doc, annotationsOf(deleted))
            removeLinksTo(ordered, identitySet(deleted.map { it.cosObject }))
            deleted.forEach(::scrub)
        }
        setPageTree(doc, ordered)
        if (rearranged) {
            val catalog = doc.documentCatalog.cosObject
            catalog.removeItem(COSName.getPDFName("PageLabels")) // they would label the wrong pages now
            catalog.removeItem(COSName.getPDFName("OpenAction"))
        }
        if (deleted.isNotEmpty()) dropStructureTree(doc)
    }

    /** Write the attributes a page may inherit from the page tree onto the page itself, so it can move. */
    fun materialize(page: PDPage) {
        page.mediaBox = page.mediaBox
        page.cropBox = page.cropBox
        page.rotation = page.rotation
        page.resources = page.resources ?: PDResources()
    }

    private fun importCopy(doc: PDDocument, source: PDPage): PDPage {
        val page = doc.importPage(source)
        // importPage shares the annotation list and resources with the source: give this copy its own
        val annots = source.cosObject.getDictionaryObject(COSName.ANNOTS) as? COSArray
        if (annots != null) page.cosObject.setItem(COSName.ANNOTS, COSArray().apply { addAll(annots) })
        page.resources = PDResources(COSDictionary(source.resources.cosObject))
        return page
    }

    private fun setPageTree(doc: PDDocument, pages: List<PDPage>) {
        val root = doc.documentCatalog.cosObject.getDictionaryObject(COSName.PAGES) as COSDictionary
        val kids = COSArray()
        for (p in pages) {
            p.cosObject.setItem(COSName.PARENT, root)
            kids.add(p.cosObject)
        }
        root.setItem(COSName.KIDS, kids)
        root.setInt(COSName.COUNT, pages.size)
        // every page now carries its own values, so nothing may be inherited from the root any more
        for (key in listOf(COSName.RESOURCES, COSName.MEDIA_BOX, COSName.CROP_BOX, COSName.ROTATE)) root.removeItem(key)
    }

    private fun <T> identitySet(items: Collection<T>): MutableSet<T> =
        Collections.newSetFromMap(IdentityHashMap<T, Boolean>()).apply { addAll(items) }

    /** The annotation dictionaries on [pages]. */
    fun annotationsOf(pages: List<PDPage>): Set<COSDictionary> = identitySet(
        pages.flatMap { p ->
            val array = p.cosObject.getDictionaryObject(COSName.ANNOTS) as? COSArray
            if (array == null) emptyList() else (0 until array.size()).mapNotNull { array.getObject(it) as? COSDictionary }
        },
    )

    /** Remove form fields whose widgets are all in [dead] (and dead widgets of the others), with their values. */
    fun removeFields(doc: PDDocument, dead: Set<COSDictionary>) {
        if (dead.isEmpty()) return
        val form = doc.documentCatalog.cosObject.getDictionaryObject(COSName.ACRO_FORM) as? COSDictionary ?: return
        val fields = form.getDictionaryObject(COSName.FIELDS) as? COSArray ?: return
        fun prune(array: COSArray, depth: Int) {
            for (i in array.size() - 1 downTo 0) {
                val node = array.getObject(i) as? COSDictionary ?: continue
                val kids = node.getDictionaryObject(COSName.KIDS) as? COSArray
                if (kids != null && depth < 32) {
                    prune(kids, depth + 1)
                    if (kids.size() == 0) array.remove(i)
                } else if (node in dead) {
                    array.remove(i)
                }
            }
        }
        prune(fields, 0)
    }

    private fun destinationPage(annotation: COSDictionary): COSBase? {
        var destination = annotation.getDictionaryObject(COSName.DEST)
        if (destination == null) {
            val action = annotation.getDictionaryObject(COSName.A) as? COSDictionary ?: return null
            if (action.getNameAsString(COSName.S) != "GoTo") return null
            destination = action.getDictionaryObject(COSName.D)
        }
        return (destination as? COSArray)?.takeIf { it.size() > 0 }?.getObject(0)
    }

    private fun removeLinksTo(pages: List<PDPage>, dead: Set<COSDictionary>) {
        for (p in pages) {
            val array = p.cosObject.getDictionaryObject(COSName.ANNOTS) as? COSArray ?: continue
            for (i in array.size() - 1 downTo 0) {
                val a = array.getObject(i) as? COSDictionary ?: continue
                val target = destinationPage(a)
                if (target is COSDictionary && target in dead) array.remove(i)
            }
        }
    }

    /** Empty a page that left the document: even if a bookmark still points at it, nothing of it is written out. */
    fun scrub(page: PDPage) {
        for (key in listOf("Contents", "Resources", "Annots", "Thumb", "PieceInfo", "Metadata", "Group", "B", "AA", "StructParents")) {
            page.cosObject.removeItem(COSName.getPDFName(key))
        }
    }

    /** The accessibility tree can repeat the text of pages (ActualText); drop it when content is removed. */
    fun dropStructureTree(doc: PDDocument) {
        val catalog = doc.documentCatalog.cosObject
        catalog.removeItem(COSName.getPDFName("StructTreeRoot"))
        catalog.removeItem(COSName.getPDFName("MarkInfo"))
    }

    /**
     * Give each page of [pages] a resource list with only the pictures and forms its content actually draws. Some PDFs
     * share one list between all pages; without this, the pictures of a redacted page would stay in the file.
     */
    fun pruneXObjects(pages: List<PDPage>) {
        for (page in pages) {
            val resources = page.resources ?: continue
            val xobjects = resources.cosObject.getDictionaryObject(COSName.XOBJECT) as? COSDictionary ?: continue
            val used = HashSet<COSName>()
            val parsedFine = runCatching { collectDrawn(PDFStreamParser(page), resources, used, 0) }.isSuccess
            if (!parsedFine) continue
            val own = COSDictionary(resources.cosObject)
            val kept = COSDictionary()
            for (name in xobjects.keySet()) if (name in used) kept.setItem(name, xobjects.getItem(name))
            own.setItem(COSName.XOBJECT, kept)
            page.resources = PDResources(own)
        }
    }

    private fun collectDrawn(parser: PDFStreamParser, resources: PDResources, used: MutableSet<COSName>, depth: Int) {
        parser.parse()
        val tokens = parser.tokens
        for (i in 1 until tokens.size) {
            val token = tokens[i]
            if (token !is Operator || token.name != "Do") continue
            val name = tokens[i - 1] as? COSName ?: continue
            if (!used.add(name) || depth >= 6) continue
            // a form without its own resources draws with the page's
            val x = runCatching { resources.getXObject(name) }.getOrNull()
            if (x is PDFormXObject && x.resources == null) collectDrawn(PDFStreamParser(x), resources, used, depth + 1)
        }
    }
}
