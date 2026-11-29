package com.fileconversiontool.app.pdfedit

import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot

// Pure Kotlin: grouping the characters of a page into lines, searching them, and laying them out as table rows.

/** One character (or ligature) on a page: [origin] is on its baseline, [dir] the writing direction (unit), page space. */
data class Glyph(
    val text: String,
    val origin: Pt,
    val dir: Pt,
    val advance: Float,
    val size: Float,
    val font: String = "",
    val color: Int = 0xFF000000.toInt(),
) {
    /** The corners of the character's cell: the usual ascent above the baseline and descent below it. */
    fun corners(): List<Pt> {
        val up = Pt(dir.y, -dir.x)
        val end = origin + dir * advance
        val above = up * (size * ASCENT)
        val below = up * (-size * DESCENT)
        return listOf(origin + above, end + above, end + below, origin + below)
    }

    /** Position along the writing direction and across it (towards "up"). */
    val along: Float get() = origin.x * dir.x + origin.y * dir.y
    val across: Float get() = origin.x * dir.y - origin.y * dir.x

    companion object {
        const val ASCENT = 0.8f
        const val DESCENT = 0.22f
    }
}

fun boundsOf(points: List<Pt>): Box = Box(points.minOf { it.x }, points.minOf { it.y }, points.maxOf { it.x }, points.maxOf { it.y })

/** A line of text. [glyphAt] gives the glyph of each character of [text] (-1 for spaces added between words). */
class TextLine(val text: String, private val glyphAt: IntArray, val glyphs: List<Glyph>) {
    val size: Float = glyphs.map { it.size }.sorted()[glyphs.size / 2]
    val font: String = glyphs.groupingBy { it.font }.eachCount().maxByOrNull { it.value }?.key.orEmpty()
    val color: Int = glyphs.groupingBy { it.color }.eachCount().maxByOrNull { it.value }?.key ?: 0xFF000000.toInt()

    /** The writing direction in degrees, clockwise on screen (0 = left to right). */
    val angle: Float = Math.floorMod(Math.round(Math.toDegrees(atan2(glyphs.first().dir.y, glyphs.first().dir.x).toDouble()) * 10), 3600L) / 10f
    val box: Box = boundsOf(glyphs.flatMap { it.corners() })

    /** The start of the baseline of the line. */
    val baselineStart: Pt get() = glyphs.minBy { it.along }.origin

    /** The area covered by characters [start] until [end] of [text]. */
    fun boxOf(start: Int, end: Int): Box? {
        val used = (start until end.coerceAtMost(glyphAt.size)).map { glyphAt[it] }.filter { it >= 0 }.distinct()
        return if (used.isEmpty()) null else boundsOf(used.flatMap { glyphs[it].corners() })
    }

    /** The line as an editor box: sized along the writing direction, plus the rotation that puts it there. */
    fun orientedBox(): Pair<Box, Float> {
        val centre = box.center
        val local = boundsOf(glyphs.flatMap { it.corners() }.map { rotateAround(it, centre, -angle) })
        return Box.around(rotateAround(local.center, centre, angle), local.width, local.height) to angle
    }

    /** Cells of a table row: split where the gap is wide (about two spaces or more). Pairs of (left edge, text). */
    fun cells(): List<Pair<Float, String>> {
        val cells = mutableListOf<Pair<Float, StringBuilder>>()
        var previous: Glyph? = null
        var lastIndex = -1
        for (i in text.indices) {
            val g = glyphAt[i].takeIf { it >= 0 }?.let { glyphs[it] } ?: continue
            if (glyphAt[i] == lastIndex) {
                cells.last().second.append(text[i])
                continue
            }
            val gap = previous?.let { g.along - (it.along + it.advance) }
            if (previous == null || gap!! > size * 1.0f) {
                cells += boundsOf(g.corners()).x0 to StringBuilder()
            } else if (i > 0 && glyphAt[i - 1] < 0) {
                cells.last().second.append(' ')
            }
            cells.last().second.append(text[i])
            previous = g
            lastIndex = glyphAt[i]
        }
        return cells.map { it.first to it.second.toString().trim() }.filter { it.second.isNotEmpty() }
    }
}

object TextLines {
    /** Glyphs that sit on the same baseline, split where a wide gap separates columns; in reading order. */
    fun group(glyphs: List<Glyph>): List<TextLine> {
        val usable = glyphs.filter { it.size > 0.5f && it.text.isNotEmpty() }
        val byDirection = usable.groupBy { Math.round(Math.toDegrees(atan2(it.dir.y, it.dir.x).toDouble())).toInt() }
        val lines = mutableListOf<TextLine>()
        for ((_, group) in byDirection) {
            val sorted = group.sortedBy { it.across }
            var cluster = mutableListOf<Glyph>()
            var level = 0f
            for (g in sorted) {
                if (cluster.isNotEmpty() && abs(g.across - level) > g.size * 0.45f) {
                    lines += segments(cluster)
                    cluster = mutableListOf()
                }
                if (cluster.isEmpty()) level = g.across
                cluster += g
            }
            if (cluster.isNotEmpty()) lines += segments(cluster)
        }
        return lines.sortedWith(compareBy<TextLine> { Math.round(it.box.y0 / 4f) }.thenBy { it.box.x0 })
    }

    private fun segments(cluster: List<Glyph>): List<TextLine> {
        val sorted = cluster.sortedBy { it.along }
        val result = mutableListOf<TextLine>()
        var part = mutableListOf<Glyph>()
        for (g in sorted) {
            val last = part.lastOrNull()
            if (last != null) {
                // some PDFs fake bold by drawing a character twice at almost the same place
                if (last.text == g.text && hypot(last.origin.x - g.origin.x, last.origin.y - g.origin.y) < g.size * 0.12f) continue
                if (g.along - (last.along + last.advance) > g.size * 2.5f) {
                    result += line(part)
                    part = mutableListOf()
                }
            }
            part += g
        }
        if (part.isNotEmpty()) result += line(part)
        return result.filter { it.text.isNotBlank() }
    }

    private fun line(glyphs: List<Glyph>): TextLine {
        val text = StringBuilder()
        val map = ArrayList<Int>()
        for ((i, g) in glyphs.withIndex()) {
            val previous = glyphs.getOrNull(i - 1)
            if (previous != null && g.along - (previous.along + previous.advance) > g.size * 0.18f && !text.endsWith(' ') && !g.text.startsWith(' ')) {
                text.append(' ')
                map.add(-1)
            }
            for (c in g.text) {
                text.append(c)
                map.add(i)
            }
        }
        return TextLine(text.toString(), map.toIntArray(), glyphs)
    }

    /** Every place [query] appears (ignoring case): the line and the area of the match. */
    fun find(lines: List<TextLine>, query: String): List<Pair<TextLine, Box>> {
        if (query.isEmpty()) return emptyList()
        val hits = mutableListOf<Pair<TextLine, Box>>()
        for (line in lines) {
            var from = line.text.indexOf(query, 0, ignoreCase = true)
            while (from >= 0) {
                line.boxOf(from, from + query.length)?.let { hits += line to it }
                from = line.text.indexOf(query, from + query.length, ignoreCase = true)
            }
        }
        return hits
    }

    /** The smallest line under [p] (with a little slack), if any. */
    fun lineAt(lines: List<TextLine>, p: Pt, slack: Float = 2f): TextLine? =
        lines.filter { line ->
            val (box, angle) = line.orientedBox()
            box.inflate(slack).contains(rotateAround(p, box.center, -angle))
        }.minByOrNull { it.box.width * it.box.height }

    /** Lines laid out as a table: one row per line of text, a column wherever cells start at about the same place. */
    fun asRows(lines: List<TextLine>): List<List<String>> {
        if (lines.isEmpty()) return emptyList()
        val typical = lines.map { it.size }.sorted()[lines.size / 2]
        val rows = mutableListOf<MutableList<TextLine>>()
        for (line in lines.sortedBy { it.box.center.y }) {
            val row = rows.lastOrNull()
            if (row != null && abs(row.first().box.center.y - line.box.center.y) < typical * 0.6f) row += line else rows += mutableListOf(line)
        }
        val rowCells = rows.map { row -> row.flatMap { it.cells() }.sortedBy { it.first } }
        val columns = mutableListOf<Float>()
        for (x in rowCells.flatten().map { it.first }.sorted()) if (columns.isEmpty() || x - columns.last() > typical * 1.5f) columns += x
        return rowCells.map { cells ->
            val row = MutableList(columns.size) { "" }
            for ((x, text) in cells) {
                val column = columns.indices.lastOrNull { columns[it] <= x + typical * 0.8f } ?: 0
                row[column] = if (row[column].isEmpty()) text else row[column] + " " + text
            }
            row.dropLastWhile { it.isEmpty() }
        }
    }
}
