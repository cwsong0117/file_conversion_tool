package com.fileconversiontool.app.pdfedit

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import com.tom_roush.pdfbox.cos.COSName
import com.tom_roush.pdfbox.io.MemoryUsageSetting
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.PDResources
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import com.tom_roush.pdfbox.pdmodel.graphics.image.JPEGFactory
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationLink
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min

/**
 * Real redaction: a page with a redaction box is saved as a picture of itself with the box painted in. Its text,
 * pictures, comments and form values are removed from the file, so nothing under the box can be recovered.
 */
object Redaction {
    private const val DPI = 200f
    private const val MAX_SIDE = 4200f

    /** [staged] already has the black boxes drawn on the pages [pages]; write [out] with those pages as pictures. */
    fun flatten(staged: File, pages: List<Int>, out: File, password: String?) {
        // a copy with comments and form fields painted into those pages, which is what the picture is made from
        val painted = File(staged.parentFile, staged.name + ".painted")
        try {
            PDDocument.load(staged, MemoryUsageSetting.setupTempFileOnly()).use { doc ->
                for (i in pages) AnnotationFlattener.flatten(doc, doc.getPage(i)) { it !is PDAnnotationLink }
                doc.save(painted)
            }
            PDDocument.load(staged, MemoryUsageSetting.setupTempFileOnly()).use { doc ->
                val removed = PageAssembly.annotationsOf(pages.map { doc.getPage(it) })
                ParcelFileDescriptor.open(painted, ParcelFileDescriptor.MODE_READ_ONLY).use { pfd ->
                    PdfRenderer(pfd).use { renderer ->
                        for (i in pages) {
                            val page = doc.getPage(i)
                            val geo = PageGeometry.of(page)
                            val picture = renderPage(renderer, i, geo)
                            replaceWithPicture(doc, page, picture, geo)
                            picture.recycle()
                        }
                    }
                }
                PageAssembly.removeFields(doc, removed)
                // pictures shared through other pages' resource lists must not keep the redacted ones alive
                PageAssembly.pruneXObjects(doc.pages.filterIndexed { i, _ -> i !in pages })
                PageAssembly.dropStructureTree(doc)
                doc.documentCatalog.cosObject.removeItem(COSName.METADATA)
                if (password != null) PdfComposer.protect(doc, password)
                doc.save(out)
            }
        } finally {
            painted.delete()
        }
    }

    private fun renderPage(renderer: PdfRenderer, index: Int, geo: PageGeometry): Bitmap {
        val scale = min(DPI / 72f, MAX_SIDE / max(geo.displayWidth, geo.displayHeight))
        val bmp = Bitmap.createBitmap(ceil(geo.displayWidth * scale).toInt(), ceil(geo.displayHeight * scale).toInt(), Bitmap.Config.ARGB_8888)
        bmp.eraseColor(Color.WHITE)
        renderer.openPage(index).use { it.render(bmp, null, Matrix().apply { setScale(scale, scale) }, PdfRenderer.Page.RENDER_MODE_FOR_PRINT) }
        return bmp
    }

    private fun replaceWithPicture(doc: PDDocument, page: PDPage, picture: Bitmap, geo: PageGeometry) {
        val jpeg = ByteArrayOutputStream().also { picture.compress(Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        val image = JPEGFactory.createFromStream(doc, ByteArrayInputStream(jpeg))
        PageAssembly.scrub(page)
        for (key in listOf("BleedBox", "TrimBox", "ArtBox")) page.cosObject.removeItem(COSName.getPDFName(key))
        val size = PDRectangle(geo.displayWidth, geo.displayHeight)
        page.mediaBox = size
        page.cropBox = size
        page.rotation = 0
        page.resources = PDResources()
        PDPageContentStream(doc, page).use { it.drawImage(image, 0f, 0f, size.width, size.height) }
    }
}
