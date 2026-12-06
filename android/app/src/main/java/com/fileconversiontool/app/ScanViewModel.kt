package com.fileconversiontool.app

import android.app.Application
import android.graphics.ImageDecoder
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.fileconversiontool.app.core.AppSettings
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.PdfTools
import com.fileconversiontool.app.core.SavedFile
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** One scanned page: the scanner's picture, copied into the app's cache, and a small copy for the list. */
class ScanPage(val id: Long, val file: File, val thumbnail: ImageBitmap)

/**
 * "Scan to PDF": pages from one or more scans are collected here, put in order and then saved
 * as one PDF, or as a PDF for each page.
 */
class ScanViewModel(app: Application) : AndroidViewModel(app) {
    private val context get() = getApplication<Application>()
    private val dir = File(app.cacheDir, "scan").apply { deleteRecursively() } // pages left by an earlier run

    val pages = mutableStateListOf<ScanPage>()
    /** All pages in one PDF (true) or one PDF per page (false). */
    var onePdf by mutableStateOf(true)
    /** Pages from the scanner are being copied in. */
    var adding by mutableStateOf(false)
        private set
    var saving by mutableStateOf(false)
        private set
    var progress by mutableFloatStateOf(0f)
        private set
    /** The files just saved (shown with Open / Share until dismissed). */
    var saved by mutableStateOf<List<SavedFile>>(emptyList())
    val messages = MutableSharedFlow<String>(extraBufferCapacity = 8)

    private var nextId = 1L

    val busy: Boolean get() = adding || saving
    /** How many files saving makes. */
    val outputCount: Int get() = if (onePdf) 1 else pages.size

    /** Add the pages of one scan after the pages already here. */
    fun addPages(uris: List<Uri>) {
        if (uris.isEmpty() || saving) return
        viewModelScope.launch {
            adding = true
            var failed = 0
            try {
                for (uri in uris) {
                    val id = nextId++
                    val page = withContext(Dispatchers.IO) { copyIn(uri, id) }
                    if (page != null) pages.add(page) else failed++
                }
            } finally {
                adding = false
            }
            if (failed > 0) messages.tryEmit(if (failed == 1) "A scanned page could not be read" else "$failed scanned pages could not be read")
        }
    }

    private fun copyIn(uri: Uri, id: Long): ScanPage? {
        val file = File(dir, "page-$id.jpg")
        return try {
            dir.mkdirs()
            val copied = context.contentResolver.openInputStream(uri)?.use { input -> file.outputStream().use { input.copyTo(it, 1 shl 16) } }
            if (copied == null) null else ScanPage(id, file, thumbnail(file))
        } catch (e: Exception) {
            file.delete()
            null
        } catch (e: OutOfMemoryError) {
            file.delete()
            null
        }
    }

    /** A copy about [THUMBNAIL] pixels on its longest side, turned the right way up. */
    private fun thumbnail(file: File): ImageBitmap =
        ImageDecoder.decodeBitmap(ImageDecoder.createSource(file)) { decoder, info, _ ->
            val longest = maxOf(info.size.width, info.size.height)
            var sample = 1
            while (longest / (sample * 2) >= THUMBNAIL) sample *= 2
            decoder.setTargetSampleSize(sample)
        }.asImageBitmap()

    fun remove(page: ScanPage) {
        if (saving) return
        pages.remove(page)
        page.file.delete()
    }

    fun move(page: ScanPage, delta: Int) {
        if (saving) return
        val from = pages.indexOf(page)
        val to = from + delta
        if (from < 0 || to !in pages.indices) return
        pages.add(to, pages.removeAt(from))
    }

    /** Throw away every scanned page. */
    fun discard() {
        if (saving) return
        pages.forEach { it.file.delete() }
        pages.clear()
    }

    /** Save the pages in Download/File Conversion Tool as "Scan <date> <time>.pdf", or one PDF per page. */
    fun save(settings: AppSettings, onSaved: (List<SavedFile>) -> Unit) {
        if (busy || pages.isEmpty()) return
        val files = pages.map { it.file }
        val separate = !onePdf && files.size > 1
        val title = "Scan " + SimpleDateFormat("yyyy-MM-dd HH.mm", Locale.US).format(Date())
        viewModelScope.launch {
            saving = true
            progress = 0f
            val done = mutableListOf<SavedFile>()
            val ok = try {
                withContext(Dispatchers.IO) {
                    if (separate) {
                        files.forEachIndexed { i, file ->
                            val name = "$title - page ${i + 1}"
                            done += Output.save(context, "$name.pdf", "application/pdf") { out ->
                                PdfTools.imagesToPdf(context, listOf(Uri.fromFile(file)), settings, out, name) {}
                            }
                            progress = (i + 1f) / files.size
                        }
                    } else {
                        done += Output.save(context, "$title.pdf", "application/pdf") { out ->
                            PdfTools.imagesToPdf(context, files.map { Uri.fromFile(it) }, settings, out, title) { progress = it }
                        }
                    }
                }
                true
            } catch (e: Throwable) {
                // don't leave some of the per-page files behind; the pages stay here to try again
                withContext(NonCancellable + Dispatchers.IO) { done.forEach { runCatching { context.contentResolver.delete(it.uri, null, null) } } }
                if (e is CancellationException) throw e
                messages.tryEmit(
                    when (e) {
                        is OutOfMemoryError -> "These pages are too large for this phone's memory."
                        else -> e.message?.let { "The PDF could not be saved: $it" } ?: "The PDF could not be saved."
                    },
                )
                false
            } finally {
                saving = false
            }
            if (ok) {
                discard()
                saved = done.toList()
                onSaved(saved)
            }
        }
    }

    override fun onCleared() {
        dir.deleteRecursively()
    }

    private companion object {
        const val THUMBNAIL = 320
    }
}
