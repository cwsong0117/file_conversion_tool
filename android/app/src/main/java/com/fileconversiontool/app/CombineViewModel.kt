package com.fileconversiontool.app

import android.app.Application
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.fileconversiontool.app.core.ConversionException
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.PdfMerge
import com.fileconversiontool.app.core.SavedFile
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** One PDF in the "Combine PDFs" list. Its copy in the app's cache is what gets combined. */
class CombineItem(val id: Long, val name: String, val size: Long, val file: File) {
    /** -1 while the file is still being read. */
    var pages by mutableIntStateOf(-1)
    /** The file is protected and no working password has been given yet. */
    var locked by mutableStateOf(false)
    var password: String? = null
    /** Why the file can't be used (it is kept in the list so the user sees what happened). */
    var error by mutableStateOf<String?>(null)
    val ready: Boolean get() = pages > 0 && !locked && error == null
    val baseName: String get() = name.substringBeforeLast('.', name).ifBlank { "file" }
}

/** "Combine PDFs": choose PDFs, put them in order, save them as one PDF. */
class CombineViewModel(app: Application) : AndroidViewModel(app) {
    private val context get() = getApplication<Application>()
    private val dir = File(app.cacheDir, "combine").apply { deleteRecursively() } // copies left by an earlier run

    val items = mutableStateListOf<CombineItem>()
    var bookmarkEachFile by mutableStateOf(true)
    /** Files are being copied in and read. */
    var adding by mutableStateOf(false)
        private set
    var running by mutableStateOf(false)
        private set
    var progress by mutableFloatStateOf(0f)
        private set
    /** The combined file just saved (shown with Open / Share until dismissed). */
    var saved by mutableStateOf<SavedFile?>(null)
    /** A protected file waiting for its password; [passwordWrong] after a wrong try. */
    var passwordFor by mutableStateOf<CombineItem?>(null)
        private set
    var passwordWrong by mutableStateOf(false)
        private set
    val messages = MutableSharedFlow<String>(extraBufferCapacity = 8)

    private var nextId = 1L
    private var job: Job? = null

    val readyCount: Int get() = items.count { it.ready }
    val totalPages: Int get() = items.filter { it.ready }.sumOf { it.pages }
    val canCombine: Boolean get() = !running && !adding && readyCount >= 2 && items.all { it.ready }

    fun add(uris: List<Uri>) {
        if (uris.isEmpty() || running) return
        viewModelScope.launch {
            adding = true
            try {
                for (uri in uris) {
                    val described = withContext(Dispatchers.IO) { Output.describe(context, uri) }
                    val id = nextId++
                    val item = CombineItem(id, described.name, described.size, File(dir, "part-$id.pdf"))
                    items.add(item)
                    withContext(Dispatchers.IO) { readIn(uri, item) }
                }
            } finally {
                adding = false
            }
            askNextPassword()
        }
    }

    private fun readIn(uri: Uri, item: CombineItem) {
        try {
            dir.mkdirs()
            context.contentResolver.openInputStream(uri)?.use { input -> item.file.outputStream().use { input.copyTo(it, 1 shl 16) } }
                ?: throw ConversionException("The file could not be opened.")
            if (!PdfMerge.looksLikePdf(item.file)) throw ConversionException("This is not a PDF file.")
            val pages = PdfMerge.pageCount(item.file, item.name)
            if (pages == 0) throw ConversionException("This PDF has no pages.")
            item.pages = pages
        } catch (e: PdfMerge.PasswordNeeded) {
            item.locked = true
        } catch (e: OutOfMemoryError) {
            item.error = "The file is too large for this phone's memory."
        } catch (e: SecurityException) {
            item.error = "The file can no longer be read. Please add it again."
        } catch (e: ConversionException) {
            item.error = e.message
        } catch (e: Exception) {
            item.error = "The file could not be read."
        }
    }

    private fun askNextPassword() {
        if (passwordFor == null) items.firstOrNull { it.locked }?.let { unlock(it) }
    }

    fun unlock(item: CombineItem) {
        passwordWrong = false
        passwordFor = item
    }

    fun submitPassword(password: String) {
        val item = passwordFor ?: return
        passwordFor = null
        viewModelScope.launch {
            try {
                item.pages = withContext(Dispatchers.IO) { PdfMerge.pageCount(item.file, item.name, password) }
                item.password = password
                item.locked = false
                askNextPassword()
            } catch (e: PdfMerge.PasswordNeeded) {
                passwordWrong = true
                passwordFor = item
            } catch (e: ConversionException) {
                item.locked = false
                item.error = e.message
            }
        }
    }

    fun cancelPassword() {
        passwordFor = null
    }

    fun remove(item: CombineItem) {
        if (running) return
        items.remove(item)
        item.file.delete()
        if (passwordFor == item) passwordFor = null
    }

    fun move(item: CombineItem, delta: Int) {
        if (running) return
        val from = items.indexOf(item)
        val to = from + delta
        if (from < 0 || to !in items.indices) return
        items.add(to, items.removeAt(from))
    }

    fun clear() {
        if (running) return
        items.forEach { it.file.delete() }
        items.clear()
        passwordFor = null
        saved = null
    }

    /** Combine the list into "<first file>_combined.pdf" in Download/File Conversion Tool. */
    fun combine(onSaved: (SavedFile) -> Unit) {
        if (running || adding) return
        items.firstOrNull { it.locked }?.let { unlock(it); return }
        if (items.any { it.error != null }) {
            messages.tryEmit("Remove the files that can't be read first")
            return
        }
        if (readyCount < 2) {
            messages.tryEmit("Add at least two PDFs to combine")
            return
        }
        val parts = items.map { PdfMerge.Part(it.file, it.baseName, it.password) }
        val name = items.first().baseName + "_combined.pdf"
        val anyProtected = items.any { it.password != null }
        job = viewModelScope.launch {
            running = true
            progress = 0f
            saved = null
            val out = File(dir, "combined-${System.nanoTime()}.pdf")
            try {
                val file = withContext(Dispatchers.IO) {
                    val scope = coroutineContext
                    PdfMerge.merge(parts, out, bookmarkEachFile, progress = { progress = it * 0.9f }, checkCancelled = { scope.ensureActive() })
                    Output.saveFile(context, out, name, "application/pdf")
                }
                progress = 1f
                saved = file
                onSaved(file)
                messages.tryEmit(if (anyProtected) "Combined. The new PDF has no password." else "Combined into ${file.name}")
            } catch (e: CancellationException) {
                messages.tryEmit("Cancelled")
                throw e
            } catch (e: OutOfMemoryError) {
                messages.tryEmit("These files are too large to combine on this phone.")
            } catch (e: ConversionException) {
                messages.tryEmit(e.message ?: "The PDFs could not be combined.")
            } catch (e: Exception) {
                messages.tryEmit(e.message?.let { "The PDFs could not be combined: $it" } ?: "The PDFs could not be combined.")
            } finally {
                out.delete()
                running = false
            }
        }
    }

    fun cancel() {
        job?.cancel()
    }

    override fun onCleared() {
        dir.deleteRecursively()
    }
}
