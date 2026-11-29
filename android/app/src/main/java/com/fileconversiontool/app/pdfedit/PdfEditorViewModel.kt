package com.fileconversiontool.app.pdfedit

import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.fileconversiontool.app.core.ConversionException
import com.fileconversiontool.app.core.DocumentImport
import com.fileconversiontool.app.core.ImageOps
import com.fileconversiontool.app.core.InputFile
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.core.SettingsStore
import com.tom_roush.pdfbox.io.MemoryUsageSetting
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationLink
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationPopup
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationWidget
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableSharedFlow

import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min

/** What a touch on the page does. */
enum class Tool(val label: String) {
    SELECT("Select"), EDIT("Edit"), TEXT("Text"), DRAW("Draw"), HIGHLIGHT("Highlight"), UNDERLINE("Underline"), STRIKEOUT("Strike"),
    RECT("Box"), ELLIPSE("Oval"), LINE("Line"), ARROW("Arrow"), WHITEOUT("Whiteout"), NOTE("Note"), LINK("Link"), REDACT("Redact");

    val kind: Kind?
        get() = when (this) {
            SELECT, EDIT -> null
            TEXT -> Kind.TEXT
            DRAW -> Kind.INK
            HIGHLIGHT -> Kind.HIGHLIGHT
            UNDERLINE -> Kind.UNDERLINE
            STRIKEOUT -> Kind.STRIKEOUT
            RECT -> Kind.RECT
            ELLIPSE -> Kind.ELLIPSE
            LINE -> Kind.LINE
            ARROW -> Kind.ARROW
            WHITEOUT -> Kind.WHITEOUT
            NOTE -> Kind.NOTE
            LINK -> Kind.LINK
            REDACT -> Kind.REDACT
        }

    /** Pens and markers stay active after use, so several things can be marked in a row. */
    val staysActive: Boolean get() = this == DRAW || this == HIGHLIGHT || this == UNDERLINE || this == STRIKEOUT || this == REDACT
}

/** How new objects look. Changing the selected object's style also becomes the default for the next one. */
data class ToolStyle(
    val textColor: Int = 0xFF111827.toInt(),
    val textSize: Float = 16f,
    val font: FontFamily = FontFamily.SANS,
    val bold: Boolean = false,
    val italic: Boolean = false,
    val penColor: Int = 0xFF1D4ED8.toInt(),
    val penWidth: Float = 2.5f,
    val shapeColor: Int = 0xFFDC2626.toInt(),
    val shapeWidth: Float = 2f,
    val shapeFill: Int? = null,
    val highlightColor: Int = 0xFFFFEB3B.toInt(),
    val underlineColor: Int = 0xFF16A34A.toInt(),
    val strikeColor: Int = 0xFFDC2626.toInt(),
    val noteColor: Int = 0xFFFFD54F.toInt(),
) {
    fun colorFor(kind: Kind): Int = when (kind) {
        Kind.TEXT -> textColor
        Kind.INK -> penColor
        Kind.HIGHLIGHT -> highlightColor
        Kind.UNDERLINE -> underlineColor
        Kind.STRIKEOUT -> strikeColor
        Kind.NOTE -> noteColor
        Kind.WHITEOUT -> Color.WHITE
        Kind.REDACT -> Color.BLACK
        Kind.LINK -> 0xFF1D4ED8.toInt()
        else -> shapeColor
    }

    fun remember(o: EditObject): ToolStyle = when (o.kind) {
        Kind.TEXT -> copy(textColor = o.color, textSize = o.fontSize, font = o.font, bold = o.bold, italic = o.italic)
        Kind.INK -> copy(penColor = o.color, penWidth = o.strokeWidth)
        Kind.HIGHLIGHT -> copy(highlightColor = o.color)
        Kind.UNDERLINE -> copy(underlineColor = o.color)
        Kind.STRIKEOUT -> copy(strikeColor = o.color)
        Kind.NOTE -> copy(noteColor = o.color)
        Kind.RECT, Kind.ELLIPSE, Kind.LINE, Kind.ARROW -> if (o.strokeWidth > 0f) copy(shapeColor = o.color, shapeWidth = o.strokeWidth, shapeFill = o.fill) else this
        else -> this
    }
}

class LoadedDocument(val name: String, val session: Long) {
    val baseName: String get() = name.substringBeforeLast('.', name).ifBlank { "document" }
}

/** A password is needed before a protected PDF can be shown or inserted. */
class PasswordPrompt(val fileName: String, val wrong: Boolean)

class SearchHit(val pageUid: String, val box: Box)

data class SearchState(val query: String = "", val hits: List<SearchHit> = emptyList(), val current: Int = -1, val running: Boolean = false)

/** Something of the PDF itself that was tapped with the Edit tool, waiting for the user's choice. */
sealed interface ContentEdit {
    val pageUid: String

    /** A line of text: [cover] hides it and [replacement] (holding the old words) goes on top. */
    class Line(override val pageUid: String, val cover: EditObject, val replacement: EditObject) : ContentEdit

    /** A picture: [cover] hides it; [picture] is a movable copy of it. */
    class Picture(override val pageUid: String, val cover: EditObject, val picture: EditObject) : ContentEdit
}

enum class ExportType(val label: String) {
    WORD("Word document (.docx)"), EXCEL("Excel workbook (.xlsx)"), CSV("CSV table (.csv)"),
    TEXT("Plain text (.txt)"), PNG("Pictures (PNG, one per page)"), JPG("Pictures (JPG, one per page)")
}

private class PasswordNeeded(val fileName: String, val wrong: Boolean) : Exception()

/** One PDF pages come from: [file] (never encrypted) is used for saving; the renderer shows a copy with comments painted in. */
private class Source(val file: File, val geometry: List<PageGeometry>, val renderer: PageRenderer)

/** The state of one editing session: the open PDF, the edits with undo/redo, selection, tool and saving. */
class PdfEditorViewModel(app: Application) : AndroidViewModel(app) {
    private val context get() = getApplication<Application>()
    private val renderDispatcher = Dispatchers.Default.limitedParallelism(1)

    var loading by mutableStateOf(false)
        private set
    var loadError by mutableStateOf<String?>(null)
        private set
    var document by mutableStateOf<LoadedDocument?>(null)
        private set
    var pageIndex by mutableIntStateOf(0)
        private set
    var state by mutableStateOf(DocState(emptyList()))
        private set
    var canUndo by mutableStateOf(false)
        private set
    var canRedo by mutableStateOf(false)
        private set
    var dirty by mutableStateOf(false)
        private set
    var selectedId by mutableStateOf<String?>(null)
        private set
    var tool by mutableStateOf(Tool.SELECT)
        private set
    /** The object currently being drawn or dragged; it replaces (or is added to) the page until it is committed. */
    var preview by mutableStateOf<EditObject?>(null)
        private set
    var style by mutableStateOf(ToolStyle())
        private set
    var saving by mutableStateOf(false)
        private set
    var saveProgress by mutableFloatStateOf(0f)
        private set
    var savingTitle by mutableStateOf("Saving your PDF…")
        private set
    /** Set after a successful save or export; the screen shows the "saved" dialog and clears it. */
    var savedFile by mutableStateOf<SavedFile?>(null)
    var savedCount by mutableIntStateOf(1)
        private set
    /** A longer job without progress (adding pages); the screen shows it as a waiting dialog. */
    var busy by mutableStateOf<String?>(null)
        private set
    var passwordPrompt by mutableStateOf<PasswordPrompt?>(null)
        private set
    /** The password the next saved copy will be protected with (not part of undo). */
    var savePassword by mutableStateOf<String?>(null)
        private set
    var formFields by mutableStateOf<List<FormField>>(emptyList())
        private set
    /** A text or choice field waiting for its value. */
    var fieldDialog by mutableStateOf<Pair<FormField, FormWidget>?>(null)
    /** A new link box waiting for its target. */
    var pendingLink by mutableStateOf<EditObject?>(null)
        private set
    var contentEdit by mutableStateOf<ContentEdit?>(null)
        private set
    var search by mutableStateOf<SearchState?>(null)
        private set
    var originalInfo by mutableStateOf(DocInfo())
        private set
    val messages = MutableSharedFlow<String>(extraBufferCapacity = 8)

    private var model: EditorModel? = null
    private val sources = ConcurrentHashMap<String, Source>()
    private val textCache = ConcurrentHashMap<Pair<String, Int>, List<TextLine>>()
    private var images: ImageStore? = null
    private var sessionDir: File? = null
    private var otherFiles = 0
    private var pendingOpen: Uri? = null
    private var pendingInsert: Pair<Uri, String>? = null
    /** The password as opened or last saved: setting or removing one is a change that still has to be saved. */
    private var keptPassword: String? = null
    var drawer: OverlayDrawer = OverlayDrawer(null)
        private set
    private var loadJob: Job? = null
    private var searchJob: Job? = null

    // ------------------------------------------------------------------ opening and closing
    fun open(uri: Uri) = open(uri, null)

    private fun open(uri: Uri, password: String?) {
        loadJob?.cancel()
        close()
        loading = true
        pendingOpen = uri
        loadJob = viewModelScope.launch {
            try {
                val session = System.currentTimeMillis()
                val loaded = withContext(Dispatchers.IO) { load(uri, session, password) }
                sources[MAIN_FILE] = loaded.source
                sessionDir = loaded.dir
                images = loaded.images
                drawer = OverlayDrawer(loaded.images)
                model = EditorModel(DocState.forPdf(loaded.source.geometry.size))
                formFields = loaded.forms
                originalInfo = loaded.info
                keptPassword = loaded.password
                savePassword = loaded.password
                document = LoadedDocument(loaded.name, session)
                publish()
                loaded.importedFrom?.let { messages.tryEmit("Opened as a PDF made from the $it. Layout may differ from the original.") }
                if (loaded.password != null) messages.tryEmit("Saved copies keep this PDF's password. To change that: ⋮ → Password…")
            } catch (e: CancellationException) {
                throw e
            } catch (e: PasswordNeeded) {
                passwordPrompt = PasswordPrompt(e.fileName, e.wrong)
            } catch (e: Throwable) {
                loadError = friendly(e)
            } finally {
                loading = false
            }
        }
    }

    fun submitPassword(password: String) {
        passwordPrompt ?: return
        passwordPrompt = null
        val insert = pendingInsert
        if (insert != null) {
            pendingInsert = null
            insertPdf(insert.first, insert.second, password)
        } else {
            pendingOpen?.let { open(it, password) }
        }
    }

    fun cancelPassword() {
        passwordPrompt = null
        if (pendingInsert != null) pendingInsert = null
        else if (document == null) loadError = "This PDF is password-protected."
    }

    private class Loaded(
        val name: String, val source: Source, val forms: List<FormField>, val info: DocInfo,
        val images: ImageStore, val dir: File, val importedFrom: String?,
        /** What a protected file needed to open (null for an ordinary one). */
        val password: String?,
    )

    private fun load(uri: Uri, session: Long, password: String?): Loaded {
        val root = File(context.cacheDir, "pdfedit")
        root.deleteRecursively() // earlier sessions
        val dir = File(root, session.toString()).apply { mkdirs() }
        val described = Output.describe(context, uri)
        val (pdf, importedFrom) = incomingPdf(uri, described, dir, MAIN_FILE)
        val source = openSource(pdf, dir, MAIN_FILE, described.name, password)
        try {
            val (forms, info) = PDDocument.load(source.file, MemoryUsageSetting.setupTempFileOnly()).use { doc ->
                val d = doc.documentInformation
                runCatching { Forms.read(doc) }.getOrDefault(emptyList()) to
                    DocInfo(d.title.orEmpty(), d.author.orEmpty(), d.subject.orEmpty(), d.keywords.orEmpty())
            }
            val name = if (importedFrom == null) described.name else described.baseName + ".pdf"
            val needed = password?.takeIf { it.isNotEmpty() && source.file != pdf } // it was unlocked into a second file
            return Loaded(name, source, forms, info, ImageStore(File(dir, "images")), dir, importedFrom, needed)
        } catch (e: Throwable) {
            source.renderer.close()
            throw e
        }
    }

    /** Copy the chosen file into the session folder; other kinds of document are turned into a PDF first. */
    private fun incomingPdf(uri: Uri, described: InputFile, dir: File, key: String): Pair<File, String?> {
        val incoming = File(dir, "$key.incoming")
        context.contentResolver.openInputStream(uri)?.use { input -> incoming.outputStream().use { input.copyTo(it) } }
            ?: throw ConversionException("The file could not be opened.")
        val head = incoming.inputStream().use { s -> ByteArray(1024).let { b -> String(b, 0, max(0, s.read(b)), Charsets.ISO_8859_1) } }
        if ("%PDF-" in head) return incoming to null
        val converted = File(dir, "$key.converted.pdf")
        val kind = DocumentImport.toPdf(context, incoming, described, converted, SettingsStore.load(context))
        return converted to kind
    }

    private fun openSource(pdf: File, dir: File, key: String, name: String, password: String?): Source {
        val readable = readablePdf(pdf, File(dir, "$key.open.pdf"), name, password)
        var geometry = PDDocument.load(readable, MemoryUsageSetting.setupTempFileOnly()).use { doc ->
            (0 until doc.numberOfPages).map { PageGeometry.of(doc.getPage(it)) }
        }
        if (geometry.isEmpty()) throw ConversionException("The PDF has no pages.")
        val display = displayCopy(readable, File(dir, "$key.display.pdf"))
        val renderer = try {
            PageRenderer(display)
        } catch (e: SecurityException) {
            throw ConversionException("This PDF uses a protection this phone cannot open.")
        } catch (e: IOException) {
            throw ConversionException("The PDF could not be opened. It may be damaged or not really a PDF.")
        }
        geometry = geometry.take(renderer.pageCount)
        return Source(readable, geometry, renderer)
    }

    /** The file itself, or an unprotected copy of a protected one. */
    private fun readablePdf(pdf: File, decrypted: File, name: String, password: String?): File {
        val doc = try {
            PDDocument.load(pdf, password.orEmpty(), MemoryUsageSetting.setupTempFileOnly())
        } catch (e: InvalidPasswordException) {
            throw PasswordNeeded(name, !password.isNullOrEmpty())
        } catch (e: IOException) {
            throw ConversionException("The PDF could not be opened. It may be damaged or not really a PDF.")
        }
        doc.use {
            if (!it.isEncrypted) return pdf
            it.isAllSecurityToBeRemoved = true
            it.save(decrypted)
            return decrypted
        }
    }

    /** Android never draws annotations, so what is shown has the existing comments and highlights painted in. */
    private fun displayCopy(file: File, out: File): File = runCatching {
        PDDocument.load(file, MemoryUsageSetting.setupTempFileOnly()).use { doc ->
            var painted = 0
            for (page in doc.pages) {
                painted += AnnotationFlattener.flatten(doc, page) { it !is PDAnnotationLink && it !is PDAnnotationWidget && it !is PDAnnotationPopup }
            }
            if (painted == 0) file else out.also { doc.save(it) }
        }
    }.getOrDefault(file)

    /** Forget the open document (and its unsaved changes). */
    fun close() {
        searchJob?.cancel()
        sources.values.forEach { it.renderer.close() }
        sources.clear()
        textCache.clear()
        model = null
        images = null
        sessionDir?.deleteRecursively() // working files, including the unlocked copy of a protected PDF
        sessionDir = null
        drawer = OverlayDrawer(null)
        document = null
        loadError = null
        pageIndex = 0
        selectedId = null
        preview = null
        tool = Tool.SELECT
        savedFile = null
        passwordPrompt = null
        pendingInsert = null
        savePassword = null
        keptPassword = null
        formFields = emptyList()
        fieldDialog = null
        pendingLink = null
        contentEdit = null
        search = null
        originalInfo = DocInfo()
        busy = null
        publish()
    }

    override fun onCleared() {
        sources.values.forEach { it.renderer.close() }
        sessionDir?.deleteRecursively()
    }

    // ------------------------------------------------------------------ what is on screen
    val currentPage: PageState? get() = state.pages.getOrNull(pageIndex)

    fun geometryOf(page: PageState): PageGeometry = when (val s = page.source) {
        is PageSource.Pdf -> (sources[s.file]?.geometry?.getOrNull(s.index) ?: A4_GEOMETRY).turned(page.turn)
        is PageSource.Blank -> PageGeometry(0f, 0f, s.width, s.height, 0).turned(page.turn)
    }

    val geometry: PageGeometry? get() = currentPage?.let(::geometryOf)

    suspend fun renderViewport(page: PageState, scale: Float, left: Float, top: Float, width: Int, height: Int): Bitmap? =
        withContext(renderDispatcher) {
            try {
                when (val s = page.source) {
                    is PageSource.Blank -> PageRenderer.renderBlank(geometryOf(page), scale, left, top, width, height)
                    is PageSource.Pdf -> sources[s.file]?.let { source ->
                        val own = source.geometry.getOrNull(s.index) ?: return@let null
                        source.renderer.render(s.index, own, page.turn, scale, left, top, width, height)
                    }
                }
            } catch (_: OutOfMemoryError) {
                null
            }
        }

    /** A small picture of a whole page with everything on it, for the page overview. */
    suspend fun thumbnail(page: PageState, index: Int, maxWidth: Int, maxHeight: Int): Bitmap? {
        val geo = geometryOf(page)
        val scale = min(maxWidth / geo.displayWidth, maxHeight / geo.displayHeight)
        val width = ceil(geo.displayWidth * scale).toInt().coerceAtLeast(1)
        val height = ceil(geo.displayHeight * scale).toInt().coerceAtLeast(1)
        val bmp = renderViewport(page, scale, 0f, 0f, width, height) ?: return null
        val canvas = Canvas(bmp)
        canvas.concat(pageMatrix(ViewMap(geo, scale, 0f, 0f)))
        paintPage(canvas, page, index, geo)
        return bmp
    }

    /** What the editor adds on top of a page (canvas in page space): form values, objects, page numbers, watermark. */
    fun paintPage(canvas: Canvas, page: PageState, index: Int, geo: PageGeometry, objects: List<EditObject> = page.objects) {
        for ((field, widget) in formWidgetsOn(page)) Forms.drawWidget(canvas, field, widget, valueOf(field), geo.rotation)
        drawer.draw(canvas, objects, forSave = false)
        Decorations.draw(canvas, geo, state.numbering, state.watermark, index, state.pages.size)
    }

    /** The current page's objects as they should be drawn right now (including one being drawn or dragged). */
    fun visibleObjects(): List<EditObject> {
        val list = state.page(pageIndex)
        val p = preview ?: return list
        return if (list.any { it.id == p.id }) list.map { if (it.id == p.id) p else it } else list + p
    }

    val selected: EditObject?
        get() {
            val id = selectedId ?: return null
            return preview?.takeIf { it.id == id } ?: state.page(pageIndex).firstOrNull { it.id == id }
        }

    fun goToPage(index: Int) {
        if (state.pages.isEmpty()) return
        preview = null
        selectedId = null
        pageIndex = index.coerceIn(0, state.pages.size - 1)
    }

    fun selectTool(t: Tool) {
        preview = null
        tool = t
        if (t != Tool.SELECT) selectedId = null
    }

    fun select(id: String?) {
        selectedId = id
        id?.let { i -> state.page(pageIndex).firstOrNull { it.id == i } }?.let { style = style.remember(it) }
    }

    // ------------------------------------------------------------------ changing things
    private fun publish() {
        val shown = state.pages.getOrNull(pageIndex)?.uid
        val m = model
        state = m?.state ?: DocState(emptyList())
        // stay on the same page when pages were moved around
        val now = shown?.let { state.indexOf(it) } ?: -1
        pageIndex = (if (now >= 0) now else pageIndex).coerceIn(0, max(0, state.pages.size - 1))
        canUndo = m?.canUndo == true
        canRedo = m?.canRedo == true
        dirty = m != null && (m.isDirty || savePassword != keptPassword)
        if (selectedId != null && state.page(pageIndex).none { it.id == selectedId }) selectedId = null
    }

    private fun change(next: DocState): Boolean {
        val done = model?.commit(next) == true
        if (done) publish()
        return done
    }

    private fun tidy(o: EditObject): EditObject = if (o.kind == Kind.TEXT) TextLayouts.fitted(o) else o

    fun showPreview(o: EditObject) {
        preview = tidy(o)
    }

    fun cancelPreview() {
        preview = null
    }

    /** Make the previewed object (new or dragged) a real, undoable change. */
    fun commitPreview(selectIt: Boolean = true) {
        val p = preview ?: return
        preview = null
        val m = model ?: return
        if (m.find(pageIndex, p.id) != null) m.replace(pageIndex, p) else m.add(pageIndex, p)
        if (selectIt) selectedId = p.id
        publish()
    }

    /** Add a new object; pens and markers stay active, everything else is selected so it can be adjusted. */
    fun add(o: EditObject) {
        val m = model ?: return
        preview = null
        val clean = tidy(o)
        m.add(pageIndex, clean)
        if (!tool.staysActive) {
            tool = Tool.SELECT
            selectedId = clean.id
        }
        publish()
    }

    fun updateSelected(change: (EditObject) -> EditObject) {
        val o = selected ?: return
        val next = tidy(change(o))
        model?.replace(pageIndex, next)
        style = style.remember(next)
        publish()
    }

    fun deleteSelected() {
        val id = selectedId ?: return
        model?.remove(pageIndex, id)
        selectedId = null
        publish()
    }

    fun duplicateSelected() {
        val o = selected ?: return
        val copy = ObjectOps.move(o, 12f, 12f).copy(id = newObjectId())
        model?.add(pageIndex, copy)
        selectedId = copy.id
        publish()
    }

    fun arrangeSelected(toFront: Boolean) {
        val id = selectedId ?: return
        model?.arrange(pageIndex, id, toFront)
        publish()
    }

    fun undo() {
        preview = null
        if (model?.undo() == true) publish()
    }

    fun redo() {
        preview = null
        if (model?.redo() == true) publish()
    }

    fun setStyle(change: (ToolStyle) -> ToolStyle) {
        style = change(style)
    }

    // ------------------------------------------------------------------ pages and the whole document
    fun turnPages(uids: Set<String>, degrees: Int) {
        change(PageOps.turn(state, uids, degrees))
    }

    fun deletePages(uids: Set<String>): Boolean {
        if (uids.count { state.indexOf(it) >= 0 } >= state.pages.size) {
            messages.tryEmit("A PDF needs at least one page")
            return false
        }
        return change(PageOps.delete(state, uids))
    }

    fun duplicatePages(uids: Set<String>) {
        change(PageOps.duplicate(state, uids))
    }

    fun shiftPages(uids: Set<String>, delta: Int) {
        change(PageOps.shift(state, uids, delta))
    }

    /** An empty page the size of the page it follows; returns its uid. */
    fun insertBlankAfter(uid: String): String? {
        val index = state.indexOf(uid)
        if (index < 0) return null
        val geo = geometryOf(state.pages[index])
        val blank = PageState(newObjectId(), PageSource.Blank(geo.displayWidth, geo.displayHeight))
        change(PageOps.insert(state, index + 1, listOf(blank)))
        return blank.uid
    }

    /** Add the pages of another document after the page [afterUid]. */
    fun insertPdf(uri: Uri, afterUid: String, password: String? = null) {
        val dir = sessionDir ?: return
        busy = "Adding pages…"
        val key = "ext${++otherFiles}"
        viewModelScope.launch {
            try {
                val source = withContext(Dispatchers.IO) {
                    val described = Output.describe(context, uri)
                    val (pdf, _) = incomingPdf(uri, described, dir, key)
                    openSource(pdf, dir, key, described.name, password)
                }
                if (sessionDir != dir) {
                    source.renderer.close()
                    return@launch
                }
                sources[key] = source
                val pages = source.geometry.indices.map { PageState(newObjectId(), PageSource.Pdf(key, it)) }
                val at = state.indexOf(afterUid).let { if (it < 0) state.pages.size else it + 1 }
                change(PageOps.insert(state, at, pages))
                val added = if (pages.size == 1) "Added 1 page" else "Added ${pages.size} pages"
                val wasLocked = !password.isNullOrEmpty() && savePassword == null // asked for only when the file needs one
                messages.tryEmit(if (wasLocked) "$added from a protected PDF. Your saved copy has no password unless you set one." else added)
            } catch (e: CancellationException) {
                throw e
            } catch (e: PasswordNeeded) {
                pendingInsert = uri to afterUid
                passwordPrompt = PasswordPrompt(e.fileName, e.wrong)
            } catch (e: Throwable) {
                messages.tryEmit(friendly(e))
            } finally {
                busy = null
            }
        }
    }

    fun setNumbering(numbering: PageNumbering?) {
        change(state.copy(numbering = numbering))
    }

    fun setWatermark(watermark: DocWatermark?) {
        change(state.copy(watermark = watermark?.takeIf { it.text.isNotBlank() }))
    }

    val info: DocInfo get() = state.info ?: originalInfo

    fun setInfo(info: DocInfo) {
        change(state.copy(info = info.takeIf { it != originalInfo }))
    }

    fun setPassword(password: String?) {
        savePassword = password?.takeIf { it.isNotEmpty() }
        publish()
        messages.tryEmit(if (savePassword == null) "The saved copy will not need a password" else "The next saved copy will need this password")
    }

    // ------------------------------------------------------------------ forms
    fun formWidgetsOn(page: PageState): List<Pair<FormField, FormWidget>> {
        val source = page.source as? PageSource.Pdf ?: return emptyList()
        if (source.file != MAIN_FILE) return emptyList()
        return formFields.flatMap { field -> field.widgets.filter { it.page == source.index }.map { field to it } }
    }

    fun valueOf(field: FormField): String = state.formValues[field.name] ?: field.value

    fun fieldAt(point: Pt): Pair<FormField, FormWidget>? {
        val source = currentPage?.source as? PageSource.Pdf ?: return null
        return if (source.file == MAIN_FILE) formFields.at(source.index, point) else null
    }

    /** A tap on a field: boxes and options change at once, text and lists open a dialog. */
    fun tapField(field: FormField, widget: FormWidget) {
        when (field.type) {
            FieldType.CHECKBOX -> setFieldValue(field, if (valueOf(field) == Forms.OFF) widget.onValue else Forms.OFF)
            FieldType.RADIO -> setFieldValue(field, widget.onValue)
            FieldType.TEXT, FieldType.CHOICE -> fieldDialog = field to widget
        }
    }

    fun setFieldValue(field: FormField, value: String) {
        val values = if (value == field.value) state.formValues - field.name else state.formValues + (field.name to value)
        change(state.copy(formValues = values))
    }

    // ------------------------------------------------------------------ links
    fun requestLink(box: EditObject) {
        pendingLink = box
    }

    /** [target] is a web address or [PAGE_LINK] followed by a page uid; blank cancels. */
    fun finishLink(target: String) {
        val box = pendingLink ?: return
        pendingLink = null
        if (target.isNotBlank()) add(box.copy(text = target.trim()))
    }

    // ------------------------------------------------------------------ editing what the PDF already has
    /** The Edit tool was tapped at [point]: find the line of text (or else the picture) there. */
    fun editContentAt(point: Pt) {
        val page = currentPage ?: return
        if (page.source !is PageSource.Pdf || busy != null) return
        viewModelScope.launch {
            try {
                val line = TextLines.lineAt(linesFor(page).filterNot { changed(page, it) }, point, 3f)
                if (line != null) {
                    contentEdit = lineEdit(page, line)
                } else {
                    contentEdit = pictureEdit(page, point)
                    if (contentEdit == null) messages.tryEmit("No text or picture here. (Scanned pages are pictures: use Text to write on them.)")
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Throwable) {
                messages.tryEmit(friendly(e))
            }
        }
    }

    /** Has the user already replaced this line of the PDF's own text? */
    private fun changed(page: PageState, line: TextLine): Boolean {
        val gone = page.objects.flatMap { it.removes }
        return gone.isNotEmpty() && line.glyphs.all { g -> gone.any { it.dist(g.origin) < 0.5f } }
    }

    private suspend fun linesFor(page: PageState): List<TextLine> {
        val s = page.source as? PageSource.Pdf ?: return emptyList()
        textCache[s.file to s.index]?.let { return it }
        val file = sources[s.file]?.file ?: return emptyList()
        val lines = withContext(Dispatchers.IO) {
            PDDocument.load(file, MemoryUsageSetting.setupTempFileOnly()).use { TextIndex.lines(it, s.index) }
        }
        textCache[s.file to s.index] = lines
        return lines
    }

    private suspend fun lineEdit(page: PageState, line: TextLine): ContentEdit.Line {
        val (area, angle) = line.orientedBox()
        val patch = area.inflate(0.8f)
        val background = backgroundColor(page, patch, angle)
        val cover = EditObject(
            newObjectId(), Kind.RECT, patch, rotation = angle, color = background, fill = background, strokeWidth = 0f,
            removes = line.glyphs.map { it.origin },
        )
        val (family, bold, italic) = TextIndex.fontLike(line.font)
        val text = EditObject(
            newObjectId(), Kind.TEXT, Box(0f, 0f, area.width * 1.3f + 24f, line.size * 1.4f), rotation = angle,
            color = line.color, text = line.text.trimEnd(), font = family, fontSize = line.size, bold = bold, italic = italic,
        )
        return ContentEdit.Line(page.uid, cover, onBaseline(text, line.baselineStart, angle))
    }

    /** Place a (rotated) text box so that its first baseline starts exactly at [start]. */
    private fun onBaseline(o: EditObject, start: Pt, angle: Float): EditObject {
        val fitted = TextLayouts.fitted(o)
        val layout = TextLayouts.layout(fitted)
        val baseline = layout.getLineBaseline(0).toFloat()
        val along = rotateAround(Pt(1f, 0f), Pt(0f, 0f), angle)
        val down = rotateAround(Pt(0f, 1f), Pt(0f, 0f), angle)
        val centre = start - down * baseline + along * (fitted.box.width / 2f) + down * (fitted.box.height / 2f)
        return fitted.copy(box = Box.around(centre, fitted.box.width, fitted.box.height))
    }

    /** The colour around [box]: the most common colour just outside it on the shown page. */
    private suspend fun backgroundColor(page: PageState, box: Box, angle: Float): Int {
        val geo = geometryOf(page)
        val c = box.center
        val corners = listOf(Pt(box.x0, box.y0), Pt(box.x1, box.y0), Pt(box.x1, box.y1), Pt(box.x0, box.y1))
            .map { geo.toDisplay(rotateAround(it, c, angle)) }
        val area = boundsOf(corners).inflate(2f)
        val scale = min(4f, 900f / max(area.width, area.height))
        val width = ceil(area.width * scale).toInt().coerceAtLeast(2)
        val height = ceil(area.height * scale).toInt().coerceAtLeast(2)
        val bmp = renderViewport(page, scale, -area.x0 * scale, -area.y0 * scale, width, height) ?: return Color.WHITE
        val groups = HashMap<Int, IntArray>() // coarse colour -> sum r, g, b, count
        fun sample(x: Int, y: Int) {
            val px = bmp.getPixel(x, y)
            if (Color.alpha(px) < 200) return
            val key = (Color.red(px) shr 4 shl 8) or (Color.green(px) shr 4 shl 4) or (Color.blue(px) shr 4)
            val g = groups.getOrPut(key) { IntArray(4) }
            g[0] += Color.red(px); g[1] += Color.green(px); g[2] += Color.blue(px); g[3]++
        }
        for (x in 0 until width) {
            sample(x, 0)
            sample(x, height - 1)
        }
        for (y in 0 until height) {
            sample(0, y)
            sample(width - 1, y)
        }
        val best = groups.values.maxByOrNull { it[3] } ?: return Color.WHITE
        return Color.rgb(best[0] / best[3], best[1] / best[3], best[2] / best[3])
    }

    private suspend fun pictureEdit(page: PageState, point: Pt): ContentEdit.Picture? {
        val s = page.source as? PageSource.Pdf ?: return null
        val file = sources[s.file]?.file ?: return null
        val store = images ?: return null
        val found = withContext(Dispatchers.IO) {
            PDDocument.load(file, MemoryUsageSetting.setupTempFileOnly()).use { PictureFinder.pictureAt(it, s.index, point) }
        } ?: return null
        val key = withContext(Dispatchers.IO) { store.put(found.bitmap) }
        val background = backgroundColor(page, found.box.inflate(0.5f), found.rotation)
        val cover = EditObject(newObjectId(), Kind.RECT, found.box.inflate(0.5f), rotation = found.rotation, color = background, fill = background, strokeWidth = 0f)
        val picture = EditObject(newObjectId(), Kind.IMAGE, found.box, rotation = found.rotation, imageKey = key, keepAspect = false)
        return ContentEdit.Picture(page.uid, cover, picture)
    }

    fun cancelContentEdit() {
        contentEdit = null
    }

    /** The new words for a line of the PDF: the old ones are covered. Empty words remove the line. */
    fun finishLineEdit(words: String) {
        val edit = contentEdit as? ContentEdit.Line ?: return
        contentEdit = null
        if (words == edit.replacement.text) return
        val added = if (words.isBlank()) listOf(edit.cover) else listOf(edit.cover, TextLayouts.fitted(edit.replacement.copy(text = words.trimEnd())))
        addToPage(edit.pageUid, added)
    }

    /** Delete a picture of the PDF, or replace it with a copy that can be moved and resized. */
    fun finishPictureEdit(keepCopy: Boolean) {
        val edit = contentEdit as? ContentEdit.Picture ?: return
        contentEdit = null
        addToPage(edit.pageUid, if (keepCopy) listOf(edit.cover, edit.picture) else listOf(edit.cover))
    }

    private fun addToPage(uid: String, added: List<EditObject>) {
        val index = state.indexOf(uid)
        if (index < 0) return
        if (change(state.withPage(index) { it + added })) {
            goToPage(index)
            tool = Tool.SELECT
            selectedId = added.last().id.takeIf { added.size > 1 }
        }
    }

    // ------------------------------------------------------------------ finding text
    fun openSearch() {
        selectTool(Tool.SELECT)
        selectedId = null
        search = SearchState()
    }

    fun closeSearch() {
        searchJob?.cancel()
        search = null
    }

    fun find(query: String) {
        searchJob?.cancel()
        val wanted = query.trim()
        search = SearchState(wanted, running = wanted.isNotEmpty())
        if (wanted.isEmpty()) return
        val pages = state.pages
        val startAt = pageIndex
        searchJob = viewModelScope.launch {
            val hits = mutableListOf<SearchHit>()
            try {
                for ((i, page) in pages.withIndex()) {
                    val inFile = runCatching { linesFor(page) }.getOrDefault(emptyList()).filterNot { changed(page, it) }
                    TextLines.find(inFile, wanted).forEach { hits += SearchHit(page.uid, it.second) }
                    page.objects.filter { it.kind == Kind.TEXT && it.text.contains(wanted, ignoreCase = true) }.forEach { hits += SearchHit(page.uid, it.box) }
                    val now = search ?: return@launch
                    var current = now.current
                    if (current < 0 && i >= startAt && hits.isNotEmpty()) {
                        current = hits.indexOfFirst { h -> state.indexOf(h.pageUid) >= startAt }
                        if (current >= 0) showHit(hits[current])
                    }
                    search = now.copy(hits = hits.toList(), current = current)
                }
                val done = search ?: return@launch
                var current = done.current
                if (current < 0 && hits.isNotEmpty()) {
                    current = 0
                    showHit(hits[0])
                }
                search = done.copy(current = current, running = false)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Throwable) {
                messages.tryEmit(friendly(e))
                search = search?.copy(running = false)
            }
        }
    }

    fun nextHit(delta: Int) {
        val s = search ?: return
        if (s.hits.isEmpty()) return
        val next = Math.floorMod(s.current + delta, s.hits.size)
        search = s.copy(current = next)
        showHit(s.hits[next])
    }

    private fun showHit(hit: SearchHit) {
        val index = state.indexOf(hit.pageUid)
        if (index >= 0 && index != pageIndex) goToPage(index)
    }

    // ------------------------------------------------------------------ creating things the right way up
    /**
     * A box that looks upright on screen (the page may be rotated): [at] is where its top-left corner should be seen,
     * [w] x [h] its size as seen. Returns the box in page space and the rotation that makes it upright.
     */
    fun uprightBox(geo: PageGeometry, at: Pt, w: Float, h: Float): Pair<Box, Float> {
        val d = geo.toDisplay(at)
        val centre = geo.fromDisplay(Pt(d.x + w / 2f, d.y + h / 2f))
        return Box.around(centre, w, h) to uprightRotation(geo)
    }

    fun uprightRotation(geo: PageGeometry): Float = ((360 - geo.rotation) % 360).toFloat()

    /** A marker or shape spanned by two page points, upright as seen on screen. */
    fun upright(geo: PageGeometry, o: EditObject): EditObject {
        if (geo.rotation == 0 || o.kind.isStroke) return o
        val a = geo.toDisplay(Pt(o.box.x0, o.box.y0))
        val b = geo.toDisplay(Pt(o.box.x1, o.box.y1))
        val w = kotlin.math.abs(a.x - b.x)
        val h = kotlin.math.abs(a.y - b.y)
        return o.copy(box = Box.around(o.box.center, w, h), rotation = uprightRotation(geo))
    }

    fun newText(at: Pt, text: String) {
        val geo = geometry ?: return
        if (text.isBlank()) return
        val room = geo.displayWidth - geo.toDisplay(at).x - 6f
        val width = min(max(90f, room), 260f)
        val (box, rotation) = uprightBox(geo, at, width, style.textSize * 1.3f)
        add(
            EditObject(newObjectId(), Kind.TEXT, box, rotation = rotation, color = style.textColor, text = text.trimEnd(),
                font = style.font, fontSize = style.textSize, bold = style.bold, italic = style.italic),
        )
    }

    fun newNote(at: Pt, text: String) {
        val geo = geometry ?: return
        val (box, rotation) = uprightBox(geo, at, NOTE_SIZE, NOTE_SIZE)
        add(EditObject(newObjectId(), Kind.NOTE, box, rotation = rotation, color = style.noteColor, text = text.trim()))
    }

    fun addPicture(uri: Uri) = placePicture(uri, widthPt = null, removeBackground = false)

    /** A photo of a signature: the paper becomes transparent. */
    fun addSignaturePhoto(uri: Uri) = placePicture(uri, widthPt = SIGNATURE_WIDTH, removeBackground = true)

    private fun placePicture(uri: Uri, widthPt: Float?, removeBackground: Boolean) {
        val store = images ?: return
        viewModelScope.launch {
            try {
                val (key, wPx, hPx) = withContext(Dispatchers.IO) {
                    var bmp = ImageOps.scaleToFit(ImageOps.decode(context, uri, 12_000_000L), if (removeBackground) 1400 else 2000)
                    if (removeBackground) bmp = SignatureImages.removeBackground(bmp)
                    Triple(store.put(bmp), bmp.width, bmp.height)
                }
                placeImage(key, wPx, hPx, widthPt)
            } catch (e: Throwable) {
                if (e is CancellationException) throw e
                messages.tryEmit(friendly(e))
            }
        }
    }

    private fun placeImage(key: String, wPx: Int, hPx: Int, widthPt: Float?) {
        val geo = geometry ?: return
        var w = widthPt ?: min(geo.displayWidth * 0.6f, wPx * 72f / 150f).coerceAtLeast(60f)
        var h = w * hPx / wPx
        val maxH = geo.displayHeight * 0.7f
        if (h > maxH) {
            w *= maxH / h
            h = maxH
        }
        val centre = geo.fromDisplay(Pt(geo.displayWidth / 2f, geo.displayHeight / 2f))
        add(EditObject(newObjectId(), Kind.IMAGE, Box.around(centre, w, h), rotation = uprightRotation(geo), imageKey = key))
    }

    /** A signature drawn on the pad: [strokes] in pad pixels. Placed in the middle of the page, 170 pt wide. */
    fun addDrawnSignature(strokes: List<List<Pt>>, color: Int) {
        val geo = geometry ?: return
        val placed = SignatureImages.fitStrokes(strokes, geo, SIGNATURE_WIDTH) ?: return
        add(EditObject(newObjectId(), Kind.INK, strokeBounds(placed, 2f), color = color, strokeWidth = 2f, points = placed))
    }

    fun addTypedSignature(name: String, color: Int) {
        val geo = geometry ?: return
        if (name.isBlank()) return
        val width = min(geo.displayWidth * 0.8f, 260f)
        val centre = geo.fromDisplay(Pt(geo.displayWidth / 2f, geo.displayHeight / 2f))
        add(
            EditObject(newObjectId(), Kind.TEXT, Box.around(centre, width, 44f), rotation = uprightRotation(geo), color = color,
                text = name.trim(), font = FontFamily.HAND, fontSize = 32f, align = ALIGN_CENTER),
        )
    }

    // ------------------------------------------------------------------ saving, exporting, printing
    private fun files(): Map<String, File> = sources.mapValues { it.value.file }

    private fun composeTo(snapshot: DocState, out: File, password: String?, progress: (Float) -> Unit) =
        PdfComposer.compose(files(), snapshot, images, out, SaveOptions(password), progress)

    /** Save a copy of the edited PDF to Download/File Conversion Tool. */
    fun save() {
        val m = model ?: return
        val doc = document ?: return
        commitPreview(selectIt = false)
        val snapshot = m.state
        val password = savePassword
        saveJob("Saving your PDF…", onSaved = {
            if (model === m && m.state == snapshot) {
                m.markSaved()
                keptPassword = password
                publish()
            }
        }) { out, progress ->
            composeTo(snapshot, out, password) { progress(it * 0.95f) }
            listOf(Output.saveFile(context, out, "${doc.baseName}_edited.pdf", "application/pdf"))
        }
    }

    /** Save just the chosen pages as a new PDF. */
    fun extractPages(uids: Set<String>) {
        val doc = document ?: return
        val subset = PageOps.subset(state, uids)
        if (subset.pages.isEmpty()) return
        val password = savePassword
        saveJob("Saving the chosen pages…") { out, progress ->
            composeTo(subset, out, password, progress)
            listOf(Output.saveFile(context, out, "${doc.baseName}_pages.pdf", "application/pdf"))
        }
    }

    fun export(type: ExportType) {
        val doc = document ?: return
        commitPreview(selectIt = false)
        val snapshot = state
        saveJob("Exporting…") { out, progress ->
            composeTo(snapshot, out, null) { progress(it * 0.5f) }
            PdfExport.export(context, out, doc.baseName, type, SettingsStore.load(context)) { progress(0.5f + it * 0.5f) }
        }
    }

    /** Run a job that writes into [temp] and returns what it saved; shows progress and then the "saved" dialog. */
    private fun saveJob(title: String, onSaved: () -> Unit = {}, job: (temp: File, progress: (Float) -> Unit) -> List<SavedFile>) {
        val dir = sessionDir
        if (saving || dir == null) return
        saving = true
        savingTitle = title
        saveProgress = 0f
        savedFile = null
        viewModelScope.launch {
            try {
                val results = withContext(Dispatchers.IO) {
                    val temp = File(dir, "composed.pdf")
                    try {
                        job(temp) { saveProgress = it }
                    } finally {
                        temp.delete()
                    }
                }
                onSaved()
                savedCount = results.size
                savedFile = results.firstOrNull()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Throwable) {
                messages.tryEmit("Saving failed: ${friendly(e)}")
            } finally {
                saving = false
            }
        }
    }

    /** The edited PDF as a file for the print service (it prints what is on screen; no password). */
    suspend fun composeForPrint(): File? {
        val dir = sessionDir ?: return null
        commitPreview(selectIt = false)
        val snapshot = state
        busy = "Preparing to print…"
        return try {
            withContext(Dispatchers.IO) {
                val out = File(dir, "print.pdf")
                composeTo(snapshot, out, null) {}
                out
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Throwable) {
            messages.tryEmit(friendly(e))
            null
        } finally {
            busy = null
        }
    }

    private fun friendly(e: Throwable): String = when (e) {
        is ConversionException -> e.message ?: "Something went wrong."
        is SecurityException -> "The file can no longer be read. Please open it again."
        is OutOfMemoryError -> "There is not enough memory for this file."
        else -> e.message ?: "Something went wrong (${e.javaClass.simpleName})."
    }

    companion object {
        const val NOTE_SIZE = 24f
        const val SIGNATURE_WIDTH = 170f
        private val A4_GEOMETRY = PageGeometry(0f, 0f, 595.276f, 841.89f, 0)
    }
}
