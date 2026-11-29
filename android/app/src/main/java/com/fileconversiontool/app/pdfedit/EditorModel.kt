package com.fileconversiontool.app.pdfedit

// Pure Kotlin on purpose (no android.* classes), so the document model and the page tools are unit-tested on the JVM.

/** The key of the PDF that was opened. Pages inserted from other files use their own keys ("ext1", "ext2", …). */
const val MAIN_FILE = "main"

/** Where a page of the edited document comes from. */
sealed interface PageSource {
    /** Page [index] (0-based) of the PDF with key [file]. */
    data class Pdf(val file: String, val index: Int) : PageSource

    /** An empty page the user added; size in points. */
    data class Blank(val width: Float, val height: Float) : PageSource
}

/**
 * One page of the edited document: where it comes from, how far the user turned it (clockwise, on top of the page's
 * own rotation) and what was added to it. [uid] stays the same while pages are moved around.
 */
data class PageState(
    val uid: String,
    val source: PageSource,
    val turn: Int = 0,
    val objects: List<EditObject> = emptyList(),
)

/** Page numbers printed on every page. */
data class PageNumbering(
    val position: Position = Position.BOTTOM_CENTER,
    val style: Style = Style.PLAIN,
    val startAt: Int = 1,
    val fontSize: Float = 11f,
    val skipFirst: Boolean = false,
) {
    enum class Position(val label: String) {
        BOTTOM_CENTER("Bottom centre"), BOTTOM_RIGHT("Bottom right"), BOTTOM_LEFT("Bottom left"),
        TOP_CENTER("Top centre"), TOP_RIGHT("Top right"), TOP_LEFT("Top left");

        val isTop: Boolean get() = name.startsWith("TOP")
    }

    enum class Style(val label: String) { PLAIN("1"), PAGE("Page 1"), OF("1 / 5"), PAGE_OF("Page 1 of 5") }

    /** The text for page [index] (0-based) of [count] pages, or null when that page gets no number. */
    fun textFor(index: Int, count: Int): String? {
        if (skipFirst && index == 0) return null
        val skipped = if (skipFirst) 1 else 0
        val number = startAt + index - skipped
        val last = startAt + count - 1 - skipped
        return when (style) {
            Style.PLAIN -> "$number"
            Style.PAGE -> "Page $number"
            Style.OF -> "$number / $last"
            Style.PAGE_OF -> "Page $number of $last"
        }
    }
}

/** A text printed across every page of the document (the ID card copy has its own watermark). */
data class DocWatermark(
    val text: String,
    val color: Int = 0xFF6B7280.toInt(),
    val opacity: Float = 0.3f,
    val diagonal: Boolean = true,
)

/** Title, author and so on, written into the saved file. */
data class DocInfo(val title: String = "", val author: String = "", val subject: String = "", val keywords: String = "")

/** Everything about the edited document. Immutable: every change makes a new one, so undo is just the previous one. */
data class DocState(
    val pages: List<PageState>,
    val formValues: Map<String, String> = emptyMap(),   // form fields the user changed: full field name -> value
    val numbering: PageNumbering? = null,
    val watermark: DocWatermark? = null,
    val info: DocInfo? = null,
) {
    fun page(i: Int): List<EditObject> = pages.getOrNull(i)?.objects ?: emptyList()

    fun withPage(i: Int, change: (List<EditObject>) -> List<EditObject>): DocState =
        copy(pages = pages.mapIndexed { index, p -> if (index == i) p.copy(objects = change(p.objects)) else p })

    fun indexOf(uid: String): Int = pages.indexOfFirst { it.uid == uid }

    /** Nothing added to any page and no document-wide changes. */
    val isEmpty: Boolean
        get() = pages.all { it.objects.isEmpty() } && formValues.isEmpty() && numbering == null && watermark == null && info == null

    companion object {
        /** The untouched document: one entry per page of the opened PDF. */
        fun forPdf(count: Int, file: String = MAIN_FILE): DocState =
            DocState(List(count) { PageState(newObjectId(), PageSource.Pdf(file, it)) })

        /** A document of the opened PDF's first pages with [objects] added (one list per page). */
        fun withObjects(vararg objects: List<EditObject>): DocState {
            val plain = forPdf(objects.size)
            return plain.copy(pages = plain.pages.mapIndexed { i, p -> p.copy(objects = objects[i]) })
        }
    }
}

/** The page tools: each one is a pure step from one [DocState] to the next, so each is exactly one undo step. */
object PageOps {
    fun turn(s: DocState, uids: Set<String>, degrees: Int): DocState =
        s.copy(pages = s.pages.map { if (it.uid in uids) it.copy(turn = Math.floorMod(it.turn + degrees, 360)) else it })

    /** Delete pages. A document keeps at least one page, so deleting all of them changes nothing. */
    fun delete(s: DocState, uids: Set<String>): DocState {
        val rest = s.pages.filter { it.uid !in uids }
        return if (rest.isEmpty()) s else s.copy(pages = rest)
    }

    /** A copy of each chosen page right after it; the copied objects get their own ids. */
    fun duplicate(s: DocState, uids: Set<String>, newId: () -> String = ::newObjectId): DocState =
        s.copy(
            pages = s.pages.flatMap { p ->
                if (p.uid in uids) listOf(p, p.copy(uid = newId(), objects = p.objects.map { it.copy(id = newId()) })) else listOf(p)
            },
        )

    /** Move the chosen pages one step earlier ([delta] = -1) or later (+1); they keep their order. */
    fun shift(s: DocState, uids: Set<String>, delta: Int): DocState {
        val step = if (delta < 0) -1 else 1
        val list = s.pages.toMutableList()
        val order = if (step < 0) list.indices.toList() else list.indices.reversed().toList()
        for (i in order) {
            val j = i + step
            if (list[i].uid in uids && j in list.indices && list[j].uid !in uids) {
                val moving = list[i]
                list[i] = list[j]
                list[j] = moving
            }
        }
        return s.copy(pages = list)
    }

    fun insert(s: DocState, at: Int, pages: List<PageState>): DocState =
        s.copy(pages = s.pages.toMutableList().apply { addAll(at.coerceIn(0, size), pages) })

    /** A document made of just the chosen pages, in document order (used by "Extract"). */
    fun subset(s: DocState, uids: Set<String>): DocState = s.copy(pages = s.pages.filter { it.uid in uids })
}

/**
 * The editing state with unlimited-ish undo/redo. Because [DocState] and everything in it are immutable, an undo step
 * is just the previous snapshot: no per-action "inverse" code that could get out of sync.
 */
class EditorModel(initial: DocState, private val maxUndo: Int = 300) {
    constructor(pageCount: Int, maxUndo: Int = 300) : this(DocState.forPdf(pageCount), maxUndo)

    var state: DocState = initial
        private set
    private val undoStack = ArrayDeque<DocState>()
    private val redoStack = ArrayDeque<DocState>()
    private var savedState: DocState = initial

    val canUndo: Boolean get() = undoStack.isNotEmpty()
    val canRedo: Boolean get() = redoStack.isNotEmpty()
    val isDirty: Boolean get() = state != savedState

    fun markSaved() {
        savedState = state
    }

    /** Make [next] the current state as one undoable step. Returns false when nothing changed. */
    fun commit(next: DocState): Boolean {
        if (next == state) return false
        undoStack.addLast(state)
        while (undoStack.size > maxUndo) undoStack.removeFirst()
        redoStack.clear()
        state = next
        return true
    }

    fun undo(): Boolean {
        val previous = undoStack.removeLastOrNull() ?: return false
        redoStack.addLast(state)
        state = previous
        return true
    }

    fun redo(): Boolean {
        val next = redoStack.removeLastOrNull() ?: return false
        undoStack.addLast(state)
        state = next
        return true
    }

    // ------------------------------------------------------------------ the usual edits
    fun find(page: Int, id: String): EditObject? = state.page(page).firstOrNull { it.id == id }

    fun add(page: Int, o: EditObject) = commit(state.withPage(page) { it + o })

    /** Replace the object that has the same id. */
    fun replace(page: Int, o: EditObject) = commit(state.withPage(page) { list -> list.map { if (it.id == o.id) o else it } })

    fun remove(page: Int, id: String) = commit(state.withPage(page) { list -> list.filter { it.id != id } })

    /** Move an object to the front (top of the z-order) or the back. */
    fun arrange(page: Int, id: String, toFront: Boolean) = commit(state.withPage(page) { list ->
        val o = list.firstOrNull { it.id == id } ?: return@withPage list
        val rest = list.filter { it.id != id }
        if (toFront) rest + o else listOf(o) + rest
    })
}
