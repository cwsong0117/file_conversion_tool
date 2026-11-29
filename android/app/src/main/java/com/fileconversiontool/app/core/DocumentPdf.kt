package com.fileconversiontool.app.core

import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.text.Layout
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.StaticLayout
import android.text.TextPaint
import android.text.style.StyleSpan
import java.io.OutputStream
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min

/**
 * Lays out the content of Word, Excel and PowerPoint files (and CSV tables) as PDF pages: text with headings, bold and
 * italic, lists and tables. It shows the content faithfully but not Office's exact layout.
 */
object DocumentPdf {
    private const val MARGIN = 50f

    /** Pages being filled from the top; [y] is where the next thing goes. */
    private class Pages(val width: Float, val height: Float) {
        val document = PdfDocument()
        private var page: PdfDocument.Page? = null
        private var number = 0
        var y = MARGIN
        val contentWidth: Float get() = width - 2 * MARGIN
        val bottom: Float get() = height - MARGIN
        val atTop: Boolean get() = y <= MARGIN + 0.5f

        fun canvas(): Canvas {
            if (page == null) {
                page = document.startPage(PdfDocument.PageInfo.Builder(ceil(width).toInt(), ceil(height).toInt(), ++number).create())
                y = MARGIN
            }
            return page!!.canvas
        }

        fun newPage() {
            canvas()
            document.finishPage(page)
            page = null
            y = MARGIN
        }

        fun space(h: Float) {
            if (!atTop) y = min(bottom, y + h)
        }

        /** Draw a laid-out text, continuing on new pages when it does not fit. */
        fun draw(layout: StaticLayout, x: Float) {
            var first = 0
            while (first < layout.lineCount) {
                canvas()
                val top = layout.getLineTop(first)
                var last = first
                while (last < layout.lineCount && layout.getLineBottom(last) - top <= bottom - y) last++
                if (last == first) {
                    if (!atTop) {
                        newPage()
                        continue
                    }
                    last = first + 1
                }
                val c = canvas()
                c.save()
                c.translate(x, y - top)
                c.clipRect(0f, top.toFloat(), layout.width.toFloat(), layout.getLineBottom(last - 1).toFloat())
                layout.draw(c)
                c.restore()
                y += (layout.getLineBottom(last - 1) - top).toFloat()
                first = last
                if (first < layout.lineCount) newPage()
            }
        }

        fun writeTo(out: OutputStream) {
            canvas() // a document has at least one page
            document.finishPage(page)
            page = null
            try {
                document.writeTo(out)
            } finally {
                document.close()
            }
        }
    }

    private fun pageSize(name: String, landscape: Boolean): Pair<Float, Float> {
        val (w, h) = PageSizes.points(if (name == "letter") "letter" else "a4")
        return if (landscape) h to w else w to h
    }

    private fun paint(size: Float, bold: Boolean = false) = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.BLACK
        textSize = size
        typeface = if (bold) Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD) else Typeface.SANS_SERIF
    }

    private fun layout(text: CharSequence, paint: TextPaint, width: Float): StaticLayout =
        StaticLayout.Builder.obtain(text, 0, text.length, paint, max(1, width.toInt()))
            .setAlignment(Layout.Alignment.ALIGN_NORMAL)
            .setLineSpacing(0f, 1.15f)
            .setIncludePad(false)
            .build()

    private fun styled(runs: List<OfficeFiles.Run>): CharSequence {
        val text = SpannableStringBuilder()
        for (run in runs) {
            val start = text.length
            text.append(run.text.replace("\t", "    "))
            val style = when {
                run.bold && run.italic -> Typeface.BOLD_ITALIC
                run.bold -> Typeface.BOLD
                run.italic -> Typeface.ITALIC
                else -> continue
            }
            text.setSpan(StyleSpan(style), start, text.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        return text
    }

    fun fromBlocks(blocks: List<OfficeFiles.Block>, size: String, out: OutputStream) {
        if (blocks.all { it is OfficeFiles.Block.Paragraph && it.text.isBlank() }) throw ConversionException("The document does not contain any text.")
        val (w, h) = pageSize(size, false)
        val pages = Pages(w, h)
        for (block in blocks) when (block) {
            is OfficeFiles.Block.Paragraph -> {
                if (block.pageBreakBefore && !pages.atTop) pages.newPage()
                val fontSize = when (block.heading) {
                    0 -> 11f
                    1 -> 20f
                    2 -> 16f
                    3 -> 13.5f
                    else -> 12f
                }
                if (block.heading > 0) pages.space(fontSize * 0.6f)
                if (block.text.isBlank()) {
                    pages.space(fontSize * 0.9f)
                    continue
                }
                val indent = if (block.bullet) 16f else 0f
                if (block.bullet) {
                    val mark = layout("•", paint(fontSize), 12f)
                    if (pages.y + mark.height > pages.bottom) pages.newPage()
                    val c = pages.canvas()
                    c.save()
                    c.translate(MARGIN + 3f, pages.y)
                    mark.draw(c)
                    c.restore()
                }
                pages.draw(layout(styled(block.runs), paint(fontSize, block.heading > 0), pages.contentWidth - indent), MARGIN + indent)
                pages.space(fontSize * 0.45f)
            }
            is OfficeFiles.Block.Table -> {
                table(pages, block.rows, header = false)
                pages.space(8f)
            }
        }
        pages.writeTo(out)
    }

    private const val MAX_COLUMNS = 12

    /** A table with thin borders; very wide tables are split into several, [MAX_COLUMNS] columns at a time. */
    private fun table(pages: Pages, rows: List<List<String>>, header: Boolean) {
        val columns = rows.maxOfOrNull { it.size } ?: return
        if (columns == 0) return
        for (first in 0 until columns step MAX_COLUMNS) {
            val range = first until min(columns, first + MAX_COLUMNS)
            val fontSize = if (range.count() > 7) 7.5f else 9f
            val text = paint(fontSize)
            val bold = paint(fontSize, true)
            val weights = range.map { c -> rows.maxOf { (it.getOrNull(c)?.lineSequence()?.maxOfOrNull { l -> l.length } ?: 0) }.coerceIn(3, 36).toFloat() }
            val natural = weights.sum() * fontSize * 0.55f + range.count() * 6f
            val total = min(pages.contentWidth, max(natural, pages.contentWidth * 0.5f))
            val widths = weights.map { it / weights.sum() * total }
            val border = Paint().apply {
                style = Paint.Style.STROKE
                color = 0xFFB0B7C3.toInt()
                strokeWidth = 0.6f
            }
            val shade = Paint().apply { color = 0xFFF1F3F6.toInt() }
            for ((r, row) in rows.withIndex()) {
                val isHeader = header && r == 0
                val cells = range.mapIndexed { k, c -> layout(row.getOrElse(c) { "" }, if (isHeader) bold else text, widths[k] - 6f) }
                val height = min(pages.bottom - MARGIN, (cells.maxOf { it.height } + 5).toFloat())
                pages.canvas()
                if (pages.y + height > pages.bottom && !pages.atTop) pages.newPage()
                val canvas = pages.canvas()
                var x = MARGIN
                for ((k, cell) in cells.withIndex()) {
                    if (isHeader) canvas.drawRect(x, pages.y, x + widths[k], pages.y + height, shade)
                    canvas.save()
                    canvas.clipRect(x, pages.y, x + widths[k], pages.y + height)
                    canvas.translate(x + 3f, pages.y + 2.5f)
                    cell.draw(canvas)
                    canvas.restore()
                    canvas.drawRect(x, pages.y, x + widths[k], pages.y + height, border)
                    x += widths[k]
                }
                pages.y += height
            }
            pages.space(10f)
        }
    }

    fun fromSheets(sheets: List<OfficeFiles.Sheet>, size: String, out: OutputStream) {
        val filled = sheets.filter { s -> s.rows.any { it.isNotEmpty() } }
        if (filled.isEmpty()) throw ConversionException("The spreadsheet is empty.")
        val wide = filled.any { s -> s.rows.maxOf { it.size } > 6 }
        val (w, h) = pageSize(size, wide)
        val pages = Pages(w, h)
        filled.forEachIndexed { i, sheet ->
            if (i > 0) pages.newPage()
            if (filled.size > 1 && sheet.name.isNotBlank()) {
                pages.draw(layout(sheet.name, paint(13f, true), pages.contentWidth), MARGIN)
                pages.space(6f)
            }
            table(pages, sheet.rows, header = true)
        }
        pages.writeTo(out)
    }

    /** One landscape page per slide (more if its text does not fit). */
    fun fromSlides(slides: List<List<String>>, size: String, out: OutputStream) {
        if (slides.isEmpty()) throw ConversionException("The presentation has no slides.")
        val (w, h) = pageSize(size, true)
        val pages = Pages(w, h)
        slides.forEachIndexed { i, lines ->
            if (i > 0) pages.newPage()
            pages.canvas()
            pages.draw(layout(lines.firstOrNull() ?: "Slide ${i + 1}", paint(24f, true), pages.contentWidth), MARGIN)
            pages.space(14f)
            for (line in lines.drop(1)) {
                pages.draw(layout("•  $line", paint(14f), pages.contentWidth), MARGIN)
                pages.space(5f)
            }
        }
        pages.writeTo(out)
    }
}
