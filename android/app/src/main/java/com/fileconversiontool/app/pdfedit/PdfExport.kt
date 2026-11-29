package com.fileconversiontool.app.pdfedit

import android.content.Context
import android.net.Uri
import com.fileconversiontool.app.core.AppSettings
import com.fileconversiontool.app.core.ConversionException
import com.fileconversiontool.app.core.DocumentImport
import com.fileconversiontool.app.core.InputFile
import com.fileconversiontool.app.core.OfficeFiles
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.PdfTools
import com.fileconversiontool.app.core.SavedFile
import com.tom_roush.pdfbox.io.MemoryUsageSetting
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.PDAnnotationWidget
import java.io.File
import java.io.IOException

/** A PDF as Word, Excel, CSV, text or pictures. Word and Excel are rebuilt from the text and its positions. */
object PdfExport {
    fun export(context: Context, pdf: File, baseName: String, type: ExportType, settings: AppSettings, progress: (Float) -> Unit): List<SavedFile> {
        if (type == ExportType.PNG || type == ExportType.JPG) {
            val format = if (type == ExportType.PNG) "png" else "jpg"
            val input = InputFile(Uri.fromFile(pdf), "$baseName.pdf", pdf.length(), "application/pdf", "pdf")
            return PdfTools.pdfToImages(context, input, format, settings, progress)
        }
        val pages = textOf(pdf, progress)
        if (pages.all { it.isEmpty() }) {
            throw ConversionException("This PDF has no text (it may be a scan). Export it as pictures instead.")
        }
        val saved = when (type) {
            ExportType.TEXT -> Output.save(context, "$baseName.txt", "text/plain") { out ->
                out.write(plainText(pages).toByteArray(Charsets.UTF_8))
            }
            ExportType.WORD -> Output.save(context, "$baseName.docx", DocumentImport.DOCX_MIME) { out ->
                OfficeFiles.writeDocx(pages.map(::paragraphs), out)
            }
            ExportType.EXCEL -> Output.save(context, "$baseName.xlsx", DocumentImport.XLSX_MIME) { out ->
                OfficeFiles.writeXlsx(pages.mapIndexed { i, lines -> OfficeFiles.Sheet("Page ${i + 1}", TextLines.asRows(lines)) }, out)
            }
            else -> Output.save(context, "$baseName.csv", "text/csv") { out ->
                val rows = pages.map { TextLines.asRows(it) }.filter { it.isNotEmpty() }
                    .flatMapIndexed { i, rows -> if (i == 0) rows else listOf(emptyList<String>()) + rows }
                out.write(OfficeFiles.csv(rows).toByteArray(Charsets.UTF_8))
            }
        }
        return listOf(saved)
    }

    fun textOf(pdf: File, progress: (Float) -> Unit = {}): List<List<TextLine>> {
        val doc = try {
            PDDocument.load(pdf, MemoryUsageSetting.setupTempFileOnly())
        } catch (_: InvalidPasswordException) {
            throw ConversionException("This PDF is password-protected.")
        } catch (_: IOException) {
            throw ConversionException("The PDF could not be opened. It may be damaged.")
        }
        return doc.use {
            if (it.isEncrypted) it.isAllSecurityToBeRemoved = true
            (0 until it.numberOfPages).map { i ->
                progress((i + 1f) / it.numberOfPages)
                // filled form fields are annotations: paint them into the page (in memory only) so their text is exported too
                runCatching { AnnotationFlattener.flatten(it, it.getPage(i)) { a -> a is PDAnnotationWidget } }
                TextIndex.lines(it, i)
            }
        }
    }

    fun plainText(pages: List<List<TextLine>>): String =
        pages.joinToString("\n\n") { lines -> lines.joinToString("\n") { it.text.trimEnd() } }.trim() + "\n"

    /** Lines joined back into paragraphs where they clearly run on, with headings, bold and italic kept. */
    fun paragraphs(lines: List<TextLine>): List<OfficeFiles.Block> {
        if (lines.isEmpty()) return emptyList()
        val typical = lines.map { it.size }.sorted()[lines.size / 2]
        val right = lines.maxOf { it.box.x1 }
        val blocks = mutableListOf<OfficeFiles.Block.Paragraph>()
        var previous: TextLine? = null
        for (line in lines) {
            val (_, bold, italic) = TextIndex.fontLike(line.font)
            val run = OfficeFiles.Run(line.text.trim(), bold, italic)
            val heading = if (line.size > typical * 1.35f) 2 else 0
            val last = previous
            val runsOn = last != null && heading == 0 && blocks.last().heading == 0 &&
                kotlin.math.abs(last.size - line.size) < 0.6f && line.box.y0 - last.box.y1 < line.size * 0.5f &&
                last.box.x1 > right - line.size * 4f && !last.text.trimEnd().endsWith(':')
            if (runsOn) {
                val joined = blocks.removeAt(blocks.lastIndex)
                blocks += joined.copy(runs = joined.runs + run.copy(text = " " + run.text))
            } else {
                blocks += OfficeFiles.Block.Paragraph(listOf(run), heading)
            }
            previous = line
        }
        return blocks
    }
}
