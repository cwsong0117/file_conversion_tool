package com.fileconversiontool.app.core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import androidx.exifinterface.media.ExifInterface
import java.io.File
import java.io.OutputStream
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.Charset
import java.nio.charset.CodingErrorAction
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

object PdfTools {
    // ------------------------------------------------------------------ images -> PDF
    /** Put each picture on its own page. Original JPEGs are embedded without recompression when possible. */
    fun imagesToPdf(context: Context, uris: List<Uri>, settings: AppSettings, out: OutputStream, title: String, progress: (Float) -> Unit) {
        val writer = JpegPdfWriter(out)
        uris.forEachIndexed { index, uri ->
            val (jpeg, w, h) = pageImage(context, uri, settings)
            val (pw, ph) = pageFor(w, h, settings.pdfPageSize)
            val scale = min(pw / w, ph / h)
            val dw = w * scale
            val dh = h * scale
            writer.addPage(pw, ph, listOf(JpegPdfWriter.Picture(jpeg, (pw - dw) / 2, (ph - dh) / 2, dw, dh)))
            progress((index + 1f) / uris.size)
        }
        writer.close(title)
    }

    private fun pageFor(w: Float, h: Float, size: String): Pair<Float, Float> {
        if (size == "fit") return w * 72f / 150f to h * 72f / 150f
        val (pw, ph) = PageSizes.points(size)
        return if (w > h) ph to pw else pw to ph
    }

    /** JPEG bytes plus pixel size for one page; returns the original file when it needs no changes. */
    private fun pageImage(context: Context, uri: Uri, settings: AppSettings): Triple<ByteArray, Float, Float> {
        val resolver = context.contentResolver
        // file:// pages (scans kept in the app's cache) have no MIME type; jpegInfo below checks the bytes anyway
        val mime = resolver.getType(uri) ?: if (uri.path.orEmpty().lowercase().let { it.endsWith(".jpg") || it.endsWith(".jpeg") }) "image/jpeg" else ""
        if (mime == "image/jpeg" || mime == "image/jpg") {
            val raw = resolver.openInputStream(uri)?.use { it.readBytes() }
            val info = raw?.let { jpegInfo(it) }
            val orientation = try {
                resolver.openInputStream(uri)?.use { ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL) }
            } catch (_: Exception) { null } ?: ExifInterface.ORIENTATION_NORMAL
            if (raw != null && info != null && info.components in setOf(1, 3) &&
                orientation in setOf(ExifInterface.ORIENTATION_NORMAL, ExifInterface.ORIENTATION_UNDEFINED) &&
                max(info.width, info.height) <= 6000
            ) {
                return Triple(raw, info.width.toFloat(), info.height.toFloat())
            }
        }
        val bmp = ImageOps.scaleToFit(ImageOps.decode(context, uri), 3508) // A4 at 300 dpi
        val bytes = ImageOps.jpegBytes(bmp, max(settings.quality, 85))
        return Triple(bytes, bmp.width.toFloat(), bmp.height.toFloat())
    }

    // ------------------------------------------------------------------ PDF -> images
    fun openPdf(context: Context, uri: Uri): Pair<ParcelFileDescriptor, File?> {
        val pfd = context.contentResolver.openFileDescriptor(uri, "r")
            ?: throw ConversionException("The PDF could not be opened.")
        return try {
            // PdfRenderer needs a seekable file; copy streams that are not.
            android.system.Os.lseek(pfd.fileDescriptor, 0, android.system.OsConstants.SEEK_SET)
            pfd to null
        } catch (_: Exception) {
            pfd.close()
            val tmp = File.createTempFile("source", ".pdf", context.cacheDir)
            context.contentResolver.openInputStream(uri)?.use { input -> tmp.outputStream().use { input.copyTo(it) } }
            ParcelFileDescriptor.open(tmp, ParcelFileDescriptor.MODE_READ_ONLY) to tmp
        }
    }

    fun pdfToImages(context: Context, input: InputFile, fmt: String, settings: AppSettings, progress: (Float) -> Unit): List<SavedFile> {
        val (pfd, tmp) = openPdf(context, input.uri)
        val renderer = try {
            PdfRenderer(pfd)
        } catch (e: SecurityException) {
            pfd.close()
            throw ConversionException("This PDF is password-protected.")
        } catch (e: Exception) {
            pfd.close()
            throw ConversionException("The PDF could not be opened. It may be damaged.")
        }
        val saved = mutableListOf<SavedFile>()
        try {
            val count = renderer.pageCount
            if (count == 0) throw ConversionException("The PDF has no pages.")
            val mime = Formats[fmt].mime
            val folder = if (count > 1) "${input.baseName}_$fmt" else null
            for (i in 0 until count) {
                renderer.openPage(i).use { page ->
                    var scale = settings.pdfDpi / 72f
                    val longest = max(page.width, page.height) * scale
                    if (longest > 6000f) scale *= 6000f / longest
                    val w = (page.width * scale).roundToInt().coerceAtLeast(1)
                    val h = (page.height * scale).roundToInt().coerceAtLeast(1)
                    val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                    bmp.eraseColor(Color.WHITE)
                    page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_PRINT)
                    val name = if (count > 1) "${input.baseName}_%03d.$fmt".format(i + 1) else "${input.baseName}.$fmt"
                    saved += Output.save(context, name, mime, folder) { out -> ImageOps.encode(bmp, fmt, settings.quality, out) }
                    bmp.recycle()
                }
                progress((i + 1f) / count)
            }
        } finally {
            renderer.close()
            pfd.close()
            tmp?.delete()
        }
        return saved
    }

    // ------------------------------------------------------------------ text -> PDF
    fun readText(bytes: ByteArray): String {
        if (bytes.size >= 3 && bytes[0] == 0xEF.toByte() && bytes[1] == 0xBB.toByte() && bytes[2] == 0xBF.toByte()) {
            return String(bytes, 3, bytes.size - 3, Charsets.UTF_8)
        }
        if (bytes.size >= 2 && ((bytes[0] == 0xFF.toByte() && bytes[1] == 0xFE.toByte()) || (bytes[0] == 0xFE.toByte() && bytes[1] == 0xFF.toByte()))) {
            return String(bytes, Charsets.UTF_16)
        }
        return try {
            Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(bytes)).toString()
        } catch (_: CharacterCodingException) {
            String(bytes, Charset.forName("windows-1252"))
        }
    }

    fun textToPdf(text: String, pageSize: String, out: OutputStream) {
        val cleaned = text.replace("\r\n", "\n").replace('\r', '\n').replace("\t", "    ")
        if (cleaned.isBlank()) throw ConversionException("The text file is empty.")
        val (pwF, phF) = PageSizes.points(pageSize)
        val pw = pwF.toInt()
        val ph = phF.toInt()
        val margin = 54
        val width = pw - 2 * margin
        val height = ph - 2 * margin
        val paint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.BLACK
            textSize = 9.5f
            typeface = Typeface.MONOSPACE
        }
        val layout = StaticLayout.Builder.obtain(cleaned, 0, cleaned.length, paint, width)
            .setAlignment(Layout.Alignment.ALIGN_NORMAL)
            .setLineSpacing(0f, 1.12f)
            .setIncludePad(false)
            .build()
        val doc = PdfDocument()
        try {
            var line = 0
            var pageNumber = 1
            while (line < layout.lineCount) {
                val top = layout.getLineTop(line)
                var last = line
                while (last < layout.lineCount && layout.getLineBottom(last) - top <= height) last++
                if (last == line) last = line + 1
                val page = doc.startPage(PdfDocument.PageInfo.Builder(pw, ph, pageNumber).create())
                val canvas = page.canvas
                canvas.save()
                canvas.translate(margin.toFloat(), (margin - top).toFloat())
                canvas.clipRect(0, top, width, layout.getLineBottom(last - 1))
                layout.draw(canvas)
                canvas.restore()
                doc.finishPage(page)
                line = last
                pageNumber++
            }
            doc.writeTo(out)
        } finally {
            doc.close()
        }
    }
}
