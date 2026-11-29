package com.fileconversiontool.app.pdfedit

import org.json.JSONArray
import org.json.JSONObject

/**
 * What an editor object is. Mirrors the desktop editor (fileconverter/pdfeditor/model.py). A LINK keeps its target in
 * [EditObject.text]; a REDACT box makes its page be saved as a picture, so what is under it is really gone.
 */
enum class Kind { TEXT, IMAGE, RECT, ELLIPSE, LINE, ARROW, INK, WHITEOUT, HIGHLIGHT, UNDERLINE, STRIKEOUT, NOTE, LINK, REDACT;

    /** Saved as a real PDF annotation (editable in other PDF programs) instead of being drawn into the page. */
    val isAnnotation: Boolean get() = this == HIGHLIGHT || this == UNDERLINE || this == STRIKEOUT || this == NOTE || this == LINK

    /** Objects whose shape is a list of points instead of a rotated box. */
    val isStroke: Boolean get() = this == INK || this == LINE || this == ARROW
}

/** Fonts are the phone's own typefaces (Skia embeds what it draws, so every language the phone can show works). */
enum class FontFamily(val label: String, val android: String) {
    SANS("Sans", "sans-serif"),
    SERIF("Serif", "serif"),
    MONO("Mono", "monospace"),
    HAND("Handwriting", "cursive"),
}

const val ALIGN_LEFT = 0
const val ALIGN_CENTER = 1
const val ALIGN_RIGHT = 2

/**
 * One thing the user added to a page. Immutable: every change makes a new object, which is what makes undo/redo a
 * matter of keeping the previous state. Geometry is in page space (see [PageGeometry]).
 */
data class EditObject(
    val id: String,
    val kind: Kind,
    val box: Box,
    val rotation: Float = 0f,          // degrees, clockwise, around the centre of [box]
    val opacity: Float = 1f,
    val color: Int = 0xFF000000.toInt(),
    val fill: Int? = null,             // shapes only: null = no fill
    val strokeWidth: Float = 2f,       // points
    val points: List<List<Pt>> = emptyList(), // INK: strokes; LINE / ARROW: one stroke with two points
    val text: String = "",             // TEXT and NOTE
    val font: FontFamily = FontFamily.SANS,
    val fontSize: Float = 16f,         // points
    val bold: Boolean = false,
    val italic: Boolean = false,
    val underline: Boolean = false,
    val align: Int = ALIGN_LEFT,
    val imageKey: String = "",         // IMAGE: key in the [ImageStore]
    val keepAspect: Boolean = true,
    // a patch over a line the user changed: where the old characters start (page space). Saving removes them from
    // the page and then leaves the patch out; if they can't be removed, the patch is saved and covers them.
    val removes: List<Pt> = emptyList(),
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("id", id)
        put("kind", kind.name)
        put("box", JSONArray(listOf(box.x0, box.y0, box.x1, box.y1).map { it.toDouble() }))
        put("rotation", rotation.toDouble())
        put("opacity", opacity.toDouble())
        put("color", color)
        if (fill != null) put("fill", fill)
        put("strokeWidth", strokeWidth.toDouble())
        if (points.isNotEmpty()) {
            put("points", JSONArray(points.map { stroke -> JSONArray(stroke.flatMap { listOf(it.x.toDouble(), it.y.toDouble()) }) }))
        }
        if (text.isNotEmpty()) put("text", text)
        put("font", font.name)
        put("fontSize", fontSize.toDouble())
        put("bold", bold)
        put("italic", italic)
        put("underline", underline)
        put("align", align)
        if (imageKey.isNotEmpty()) put("imageKey", imageKey)
        put("keepAspect", keepAspect)
        if (removes.isNotEmpty()) put("removes", JSONArray(removes.flatMap { listOf(it.x.toDouble(), it.y.toDouble()) }))
    }

    companion object {
        fun fromJson(j: JSONObject): EditObject {
            val b = j.getJSONArray("box")
            val strokes = j.optJSONArray("points")?.let { arr ->
                (0 until arr.length()).map { i ->
                    val flat = arr.getJSONArray(i)
                    (0 until flat.length() / 2).map { k -> Pt(flat.getDouble(2 * k).toFloat(), flat.getDouble(2 * k + 1).toFloat()) }
                }
            } ?: emptyList()
            return EditObject(
                id = j.getString("id"),
                kind = Kind.valueOf(j.getString("kind")),
                box = Box(b.getDouble(0).toFloat(), b.getDouble(1).toFloat(), b.getDouble(2).toFloat(), b.getDouble(3).toFloat()),
                rotation = j.optDouble("rotation", 0.0).toFloat(),
                opacity = j.optDouble("opacity", 1.0).toFloat(),
                color = j.optInt("color", 0xFF000000.toInt()),
                fill = if (j.has("fill")) j.getInt("fill") else null,
                strokeWidth = j.optDouble("strokeWidth", 2.0).toFloat(),
                points = strokes,
                text = j.optString("text", ""),
                font = runCatching { FontFamily.valueOf(j.optString("font", "SANS")) }.getOrDefault(FontFamily.SANS),
                fontSize = j.optDouble("fontSize", 16.0).toFloat(),
                bold = j.optBoolean("bold", false),
                italic = j.optBoolean("italic", false),
                underline = j.optBoolean("underline", false),
                align = j.optInt("align", ALIGN_LEFT),
                imageKey = j.optString("imageKey", ""),
                keepAspect = j.optBoolean("keepAspect", true),
                removes = j.optJSONArray("removes")?.let { a -> (0 until a.length() / 2).map { k -> Pt(a.getDouble(2 * k).toFloat(), a.getDouble(2 * k + 1).toFloat()) } } ?: emptyList(),
            )
        }
    }
}

/** The start of a LINK object's text when it goes to another page of the document; that page's uid follows. */
const val PAGE_LINK = "page:"

/** What the user typed as a link target, as a web or mail address: "example.com" becomes "https://example.com". */
fun normalizeLink(target: String): String {
    val t = target.trim()
    return when {
        Regex("^[a-zA-Z][a-zA-Z0-9+.-]*://").containsMatchIn(t) -> t
        t.startsWith("mailto:", ignoreCase = true) || t.startsWith("tel:", ignoreCase = true) -> t
        '@' in t && '/' !in t -> "mailto:$t"
        else -> "https://$t"
    }
}

/** Short unique id for a new object. */
fun newObjectId(): String = java.util.UUID.randomUUID().toString().replace("-", "").take(12)

/** The bounding box of a stroke object's points, padded by half the line width. */
fun strokeBounds(points: List<List<Pt>>, strokeWidth: Float): Box {
    val all = points.flatten()
    require(all.isNotEmpty()) { "a stroke object needs points" }
    val pad = strokeWidth / 2f
    return Box(all.minOf { it.x } - pad, all.minOf { it.y } - pad, all.maxOf { it.x } + pad, all.maxOf { it.y } + pad)
}
