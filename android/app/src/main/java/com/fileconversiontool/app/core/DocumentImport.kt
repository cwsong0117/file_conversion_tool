package com.fileconversiontool.app.core

import android.content.Context
import android.net.Uri
import java.io.File
import java.util.Locale

/** Turns other kinds of document into PDF: used by "open" in the PDF editor and by the converter. */
object DocumentImport {
    const val DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    const val XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    const val PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

    /** What the editor's file picker offers. */
    val OPENABLE: Array<String> = arrayOf(
        "application/pdf", "image/*", "text/*", "application/json", "application/xml", DOCX_MIME, XLSX_MIME, PPTX_MIME,
    )

    private val PLAIN_TEXT = setOf("xml", "yaml", "yml", "ini", "log", "md")

    /**
     * Write a PDF version of [file] (which the user knows as [described]) to [out].
     * Returns what it was ("Word document"), for the notice shown to the user.
     */
    fun toPdf(context: Context, file: File, described: InputFile, out: File, settings: AppSettings): String {
        val extension = described.name.substringAfterLast('.', "").lowercase(Locale.US)
        val format = if (extension in PLAIN_TEXT) "txt" else described.fmt ?: Formats.detect(described.name, described.mime)
        val pageSize = if (settings.pdfPageSize == "letter") "letter" else "a4"
        try {
            out.outputStream().use { stream ->
                when (format) {
                    "jpg", "png", "webp", "heic", "avif", "gif", "bmp" ->
                        PdfTools.imagesToPdf(context, listOf(Uri.fromFile(file)), settings, stream, described.baseName) {}
                    "txt", "json" -> PdfTools.textToPdf(PdfTools.readText(file.readBytes()), pageSize, stream)
                    "csv" -> DocumentPdf.fromSheets(listOf(OfficeFiles.Sheet("", DataConvert.parseCsv(PdfTools.readText(file.readBytes())))), pageSize, stream)
                    "docx" -> DocumentPdf.fromBlocks(OfficeFiles.readDocx(file), pageSize, stream)
                    "xlsx" -> DocumentPdf.fromSheets(OfficeFiles.readXlsx(file), pageSize, stream)
                    "pptx" -> DocumentPdf.fromSlides(OfficeFiles.readPptx(file), pageSize, stream)
                    else -> throw ConversionException(
                        "This kind of file can't be opened on the phone. You can open PDF, pictures, text, CSV, Word (.docx), " +
                            "Excel (.xlsx) and PowerPoint (.pptx).",
                    )
                }
            }
        } catch (e: Throwable) {
            out.delete()
            throw e
        }
        return when (format) {
            "docx" -> "Word document"
            "xlsx" -> "Excel workbook"
            "pptx" -> "PowerPoint presentation"
            "csv" -> "CSV table"
            "txt", "json" -> "text file"
            else -> "picture"
        }
    }
}
