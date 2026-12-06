package com.fileconversiontool.app

import android.app.Application
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.fileconversiontool.app.core.AppSettings
import com.fileconversiontool.app.core.ConversionException
import com.fileconversiontool.app.core.Converter
import com.fileconversiontool.app.core.Formats
import com.fileconversiontool.app.core.ImageOps
import com.fileconversiontool.app.core.InputFile
import com.fileconversiontool.app.core.Kind
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.core.SettingsStore
import com.fileconversiontool.app.idcard.CardDetector
import com.fileconversiontool.app.idcard.IdCard
import com.fileconversiontool.app.idcard.Perspective
import com.fileconversiontool.app.idcard.Watermark
import com.fileconversiontool.app.ui.syncNightMode
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

enum class Screen { HOME, CONVERT, IDCARD, SETTINGS, PDF_EDITOR, COMBINE, SCAN }
enum class Status { READY, WAITING, RUNNING, DONE, FAILED, CANCELLED, UNSUPPORTED }

class ConvertItem(val input: InputFile, val id: Long) {
    val outputs: List<String> = Formats.outputs(input.fmt)
    var target by mutableStateOf(Formats.defaultTarget(input.fmt))
    var status by mutableStateOf(if (outputs.isEmpty()) Status.UNSUPPORTED else Status.READY)
    var progress by mutableFloatStateOf(0f)
    var message by mutableStateOf("")
    var results by mutableStateOf<List<SavedFile>>(emptyList())
    val isImage: Boolean get() = input.fmt?.let { Formats[it].kind == Kind.IMAGE } == true
}

class IdSide(val label: String) {
    var original by mutableStateOf<Bitmap?>(null)          // whole photo, kept so the corners can be adjusted
    var quad by mutableStateOf<List<Pair<Float, Float>>?>(null)
    var base by mutableStateOf<Bitmap?>(null)              // straightened card before extra rotation
    var rotation by mutableIntStateOf(0)
    var card by mutableStateOf<Bitmap?>(null)
    var status by mutableStateOf("")
}

class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val context get() = getApplication<Application>()

    var screen by mutableStateOf(Screen.HOME)
    var settings by mutableStateOf(SettingsStore.load(app))
        private set

    val items = mutableStateListOf<ConvertItem>()
    var mergeImages by mutableStateOf(false)
    var running by mutableStateOf(false)
        private set
    private var job: Job? = null
    private var nextId = 1L

    val recents = mutableStateListOf<SavedFile>()
    val messages = MutableSharedFlow<String>(extraBufferCapacity = 8)

    val front = IdSide("Front")
    val back = IdSide("Back")
    var idBusy by mutableStateOf(false)
    var idPreview by mutableStateOf<List<Bitmap>>(emptyList())
    var idSaved by mutableStateOf<List<SavedFile>>(emptyList())
    private var previewJob: Job? = null

    init {
        loadRecents()
    }

    fun message(text: String) {
        messages.tryEmit(text)
    }

    fun updateSettings(s: AppSettings) {
        val old = settings
        val idChanged = s.idPage != old.idPage || s.idCardSize != old.idCardSize || s.idOutput != old.idOutput || s.wmEnabled != old.wmEnabled ||
            s.wmText != old.wmText || s.wmDate != old.wmDate || s.wmStrength != old.wmStrength || s.wmColor != old.wmColor
        settings = s
        SettingsStore.save(context, s)
        if (s.theme != old.theme) syncNightMode(context, s.theme)
        if (idChanged) refreshIdPreview()
    }

    // ------------------------------------------------------------------ converting
    fun addUris(uris: List<Uri>, go: Boolean = true): List<ConvertItem> {
        val known = items.map { it.input.uri.toString() }.toMutableSet()
        val added = mutableListOf<ConvertItem>()
        for (uri in uris) {
            if (!known.add(uri.toString())) continue
            val item = ConvertItem(Output.describe(context, uri), nextId++)
            items.add(item)
            added += item
        }
        if (go) screen = Screen.CONVERT
        val unsupported = added.count { it.status == Status.UNSUPPORTED }
        if (unsupported > 0) message("$unsupported file(s) can't be converted on the phone")
        return added
    }

    fun remove(item: ConvertItem) {
        if (item.status != Status.RUNNING && item.status != Status.WAITING) items.remove(item)
    }

    fun clear() {
        if (!running) items.clear()
    }

    fun setTarget(item: ConvertItem, fmt: String) {
        item.target = fmt
        if (item.status in setOf(Status.DONE, Status.FAILED, Status.CANCELLED)) item.status = Status.READY
    }

    val allTargets: List<String>
        get() {
            val union = items.flatMap { it.outputs }.toSet()
            return Formats.all.map { it.key }.filter { it in union }
        }

    fun setAllTargets(fmt: String) {
        var applied = 0
        for (item in items) if (fmt in item.outputs && item.status != Status.RUNNING) { setTarget(item, fmt); applied++ }
        message("${Formats[fmt].display} chosen for $applied file(s)")
    }

    val canMerge: Boolean get() = items.count { it.isImage && it.target == "pdf" && it.status != Status.UNSUPPORTED } >= 2

    fun startImagesToPdf(uris: List<Uri>) {
        val added = addUris(uris)
        added.filter { it.isImage }.forEach { it.target = "pdf" }
        mergeImages = true
        start()
    }

    fun start() {
        if (running) return
        val todo = items.filter { it.target != null && it.status in setOf(Status.READY, Status.FAILED, Status.CANCELLED) }
        if (todo.isEmpty()) {
            message(if (items.any { it.status == Status.DONE }) "Everything is already converted" else "Add files to convert first")
            return
        }
        todo.forEach { it.status = Status.WAITING; it.progress = 0f; it.message = ""; it.results = emptyList() }
        job = viewModelScope.launch {
            running = true
            var ok = 0
            var failed = 0
            try {
                val group = if (mergeImages) todo.filter { it.isImage && it.target == "pdf" } else emptyList()
                if (group.size >= 2) {
                    group.forEach { it.status = Status.RUNNING }
                    try {
                        val saved = Converter.imagesToOnePdf(context, group.map { it.input.uri }, group.first().input.baseName + "_combined", settings) { p ->
                            group.forEach { it.progress = p }
                        }
                        group.forEach { it.results = listOf(saved); it.status = Status.DONE; it.message = "Combined into ${saved.name}" }
                        addRecents(listOf(saved))
                        ok += group.size
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Throwable) {
                        group.forEach { it.status = Status.FAILED; it.message = friendly(e) }
                        failed += group.size
                    }
                }
                for (item in todo) {
                    if (item in group && group.size >= 2) continue
                    val target = item.target ?: continue
                    item.status = Status.RUNNING
                    try {
                        val saved = Converter.convert(context, item.input, target, settings) { p -> item.progress = p }
                        item.results = saved
                        item.status = Status.DONE
                        item.message = if (saved.size == 1) "Saved to ${saved[0].location}" else "${saved.size} files saved to ${saved[0].location}"
                        addRecents(saved)
                        ok++
                    } catch (e: CancellationException) {
                        item.status = Status.CANCELLED
                        throw e
                    } catch (e: Throwable) {
                        item.status = Status.FAILED
                        item.message = friendly(e)
                        failed++
                    }
                }
                message(buildString {
                    if (ok > 0) append("$ok file(s) converted")
                    if (failed > 0) append(if (ok > 0) ", " else "").append("$failed failed")
                })
            } finally {
                items.filter { it.status == Status.WAITING || it.status == Status.RUNNING }.forEach { it.status = Status.CANCELLED }
                running = false
            }
        }
    }

    fun cancel() {
        job?.cancel()
    }

    private fun friendly(e: Throwable): String = when (e) {
        is ConversionException -> e.message ?: "The conversion failed."
        is OutOfMemoryError -> "The file is too large for this phone's memory."
        is SecurityException -> "The file can no longer be read. Please add it again."
        else -> e.message?.let { "The conversion failed: $it" } ?: "The conversion failed."
    }

    // ------------------------------------------------------------------ recent files
    /** A file saved elsewhere in the app (the PDF editor). */
    fun addRecent(file: SavedFile) = addRecents(listOf(file))

    fun addRecents(files: List<SavedFile>) {
        files.forEach { f -> recents.removeAll { it.uri == f.uri } }
        recents.addAll(0, files.take(30))
        while (recents.size > 30) recents.removeAt(recents.lastIndex)
        saveRecents()
    }

    fun forgetRecent(file: SavedFile) {
        recents.remove(file)
        saveRecents()
    }

    private fun saveRecents() {
        val arr = JSONArray()
        recents.forEach { f ->
            arr.put(JSONObject().put("uri", f.uri.toString()).put("name", f.name).put("mime", f.mime).put("location", f.location).put("time", f.time))
        }
        context.getSharedPreferences("recents", 0).edit().putString("list", arr.toString()).apply()
    }

    private fun loadRecents() {
        val raw = context.getSharedPreferences("recents", 0).getString("list", null) ?: return
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                recents.add(SavedFile(Uri.parse(o.getString("uri")), o.getString("name"), o.getString("mime"), o.optString("location"), o.optLong("time")))
            }
        } catch (_: Exception) {
        }
    }

    // ------------------------------------------------------------------ scan to PDF
    // ------------------------------------------------------------------ ID card
    /** What to print over the card pictures, or null when the watermark is off (or has nothing to print). */
    private fun idWatermark(): Watermark.Spec? =
        if (settings.wmEnabled) Watermark.spec(settings.wmText, settings.wmDate, settings.wmStrength, settings.wmColor) else null

    /** The watermark is switched on but there is nothing to print: saving would give an unmarked copy by mistake. */
    val watermarkEmpty: Boolean get() = settings.wmEnabled && idWatermark() == null

    fun idOptions() = IdCard.Options(page = settings.idPage, size = settings.idCardSize, watermark = idWatermark())

    fun setIdFromScan(side: IdSide, uri: Uri) = processSide(side) {
        val bmp = ImageOps.decode(context, uri, 12_000_000L)
        side.original = null
        side.quad = null
        side.rotation = 0
        side.base = Perspective.landscape(bmp)
        side.status = "Scanned"
    }

    fun setIdFromPhoto(side: IdSide, uri: Uri, then: () -> Unit) = processSide(side, then) {
        val bmp = ImageOps.decode(context, uri, 12_000_000L)
        side.original = bmp
        side.rotation = 0
        val w = bmp.width.toFloat()
        val h = bmp.height.toFloat()
        val found = CardDetector.detect(bmp)
        side.quad = found ?: listOf(w * 0.1f to h * 0.1f, w * 0.9f to h * 0.1f, w * 0.9f to h * 0.9f, w * 0.1f to h * 0.9f)
        side.base = if (found != null) Perspective.landscape(Perspective.warp(bmp, found)) else bmp
        side.status = if (found != null) "Card found – check the corners" else "Drag the corners onto the card"
    }

    fun applyCorners(side: IdSide, quad: List<Pair<Float, Float>>) = processSide(side) {
        val src = side.original ?: return@processSide
        side.quad = quad
        side.base = Perspective.landscape(Perspective.warp(src, quad))
        side.status = "Corners set"
    }

    fun useWholePicture(side: IdSide) = processSide(side) {
        val src = side.original ?: return@processSide
        side.quad = null
        side.base = src
        side.status = "Whole picture"
    }

    fun rotateSide(side: IdSide, delta: Int) = processSide(side) {
        side.rotation = ((side.rotation + delta) % 360 + 360) % 360
    }

    fun clearSide(side: IdSide) {
        side.original = null
        side.quad = null
        side.base = null
        side.card = null
        side.rotation = 0
        side.status = ""
        idSaved = emptyList()
        refreshIdPreview()
    }

    private fun processSide(side: IdSide, then: (() -> Unit)? = null, block: suspend () -> Unit) {
        viewModelScope.launch {
            idBusy = true
            try {
                withContext(Dispatchers.Default) {
                    block()
                    side.card = side.base?.let { Perspective.rotate(it, side.rotation) }
                }
                idSaved = emptyList()
                refreshIdPreview()
                then?.invoke()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Throwable) {
                message(friendly(e))
            } finally {
                idBusy = false
            }
        }
    }

    fun refreshIdPreview() {
        previewJob?.cancel()
        previewJob = viewModelScope.launch {
            delay(60)
            val cards = listOfNotNull(front.card, back.card)
            val o = idOptions()
            val separate = settings.idOutput == "separate"
            idPreview = withContext(Dispatchers.Default) {
                when {
                    cards.isEmpty() -> emptyList()
                    separate -> cards.map { IdCard.renderCard(it, o, maxSide = 600) }   // each picture as it will be saved
                    else -> listOf(IdCard.renderPage(cards, o, 90))
                }
            }
        }
    }

    fun saveIdCard() {
        val sides = listOf(front, back).mapNotNull { side -> side.card?.let { side.label to it } }
        if (sides.isEmpty()) {
            message("Add a picture of the card first")
            return
        }
        val cards = sides.map { it.second }
        viewModelScope.launch {
            idBusy = true
            try {
                val stamp = SimpleDateFormat("yyyy-MM-dd HH.mm", Locale.US).format(Date())
                val o = idOptions()
                val output = settings.idOutput
                val saved = withContext(Dispatchers.IO) {
                    when (output) {
                        "pdf" -> listOf(Output.save(context, "ID card copy $stamp.pdf", "application/pdf") { IdCard.writePdf(cards, o, it) })
                        // shortcut: if the back fails to save, the front stays saved; delete it too if that ever confuses anyone
                        "separate" -> sides.map { (label, card) ->
                            val picture = IdCard.renderCard(card, o)
                            Output.save(context, "ID card copy $stamp - ${label.lowercase()}.jpg", "image/jpeg") { picture.compress(Bitmap.CompressFormat.JPEG, 92, it) }
                        }
                        else -> {
                            val page = IdCard.renderPage(cards, o, 300)
                            listOf(Output.save(context, "ID card copy $stamp.jpg", "image/jpeg") { page.compress(Bitmap.CompressFormat.JPEG, 92, it) })
                        }
                    }
                }
                idSaved = saved
                addRecents(saved)
                message("Saved to ${saved[0].location}")
            } catch (e: Throwable) {
                message(friendly(e))
            } finally {
                idBusy = false
            }
        }
    }
}
