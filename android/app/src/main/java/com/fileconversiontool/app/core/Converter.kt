package com.fileconversiontool.app.core

import android.content.Context
import android.net.Uri
import com.fileconversiontool.app.pdfedit.ExportType
import com.fileconversiontool.app.pdfedit.PdfExport
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

/** Runs one conversion and saves the result(s) to shared storage. */
object Converter {
    suspend fun convert(context: Context, input: InputFile, target: String, settings: AppSettings, progress: (Float) -> Unit): List<SavedFile> {
        val src = input.fmt ?: throw ConversionException("This file type is not supported.")
        if (target !in Formats.outputs(src)) {
            throw ConversionException("${Formats[src].display} to ${Formats[target].display} is not supported on the phone.")
        }
        val out = Formats[target]
        val name = "${input.baseName}.${out.ext}"
        val kind = Formats[src].kind
        return when {
            kind == Kind.IMAGE && target == "pdf" -> withContext(Dispatchers.IO) {
                listOf(Output.save(context, name, out.mime) { os ->
                    PdfTools.imagesToPdf(context, listOf(input.uri), settings, os, input.baseName, progress)
                })
            }
            kind == Kind.IMAGE -> withContext(Dispatchers.IO) {
                val bmp = ImageOps.decode(context, input.uri)
                progress(0.6f)
                listOf(Output.save(context, name, out.mime) { os -> ImageOps.encode(bmp, target, settings.quality, os) }).also { bmp.recycle() }
            }
            kind == Kind.PDF && (target == "jpg" || target == "png") -> withContext(Dispatchers.IO) { PdfTools.pdfToImages(context, input, target, settings, progress) }
            kind == Kind.PDF -> withContext(Dispatchers.IO) {
                val type = when (target) {
                    "docx" -> ExportType.WORD
                    "xlsx" -> ExportType.EXCEL
                    else -> ExportType.TEXT
                }
                withLocalCopy(context, input) { file -> PdfExport.export(context, file, input.baseName, type, settings, progress) }
            }
            src == "txt" -> withContext(Dispatchers.IO) {
                val text = PdfTools.readText(readBytes(context, input.uri))
                listOf(Output.save(context, name, out.mime) { os -> PdfTools.textToPdf(text, settings.pdfPageSize.let { if (it == "fit") "a4" else it }, os) })
            }
            src == "docx" && target == "txt" -> withContext(Dispatchers.IO) {
                val text = context.contentResolver.openInputStream(input.uri)?.use { DocxText.extract(it) }
                    ?: throw ConversionException("The document could not be opened.")
                if (text.isBlank()) throw ConversionException("The document does not contain any text.")
                listOf(Output.save(context, name, out.mime) { os -> os.write(text.toByteArray(Charsets.UTF_8)) })
            }
            src == "pptx" && target == "txt" -> withContext(Dispatchers.IO) {
                val slides = withLocalCopy(context, input) { OfficeFiles.readPptx(it) }
                val text = slides.mapIndexed { i, lines -> "Slide ${i + 1}\n" + lines.joinToString("\n") }.joinToString("\n\n") + "\n"
                listOf(Output.save(context, name, out.mime) { os -> os.write(text.toByteArray(Charsets.UTF_8)) })
            }
            src == "xlsx" && target == "csv" -> withContext(Dispatchers.IO) {
                val sheets = withLocalCopy(context, input) { OfficeFiles.readXlsx(it) }.filter { s -> s.rows.any { it.isNotEmpty() } }
                if (sheets.isEmpty()) throw ConversionException("The spreadsheet is empty.")
                sheets.map { sheet ->
                    val fileName = if (sheets.size == 1) name else "${input.baseName}_${Output.sanitize(sheet.name)}.csv"
                    Output.save(context, fileName, out.mime, if (sheets.size == 1) null else "${input.baseName}_csv") { os ->
                        os.write(OfficeFiles.csv(sheet.rows).toByteArray(Charsets.UTF_8))
                    }
                }
            }
            src == "csv" && target == "xlsx" -> withContext(Dispatchers.IO) {
                val rows = DataConvert.parseCsv(PdfTools.readText(readBytes(context, input.uri)))
                listOf(Output.save(context, name, out.mime) { os -> OfficeFiles.writeXlsx(listOf(OfficeFiles.Sheet(input.baseName, rows)), os) })
            }
            (src == "docx" || src == "xlsx" || src == "pptx" || src == "csv") && target == "pdf" -> withContext(Dispatchers.IO) {
                withLocalCopy(context, input) { file ->
                    val pdf = File(context.cacheDir, "convert_${System.nanoTime()}.pdf")
                    try {
                        DocumentImport.toPdf(context, file, input, pdf, settings)
                        listOf(Output.saveFile(context, pdf, name, out.mime))
                    } finally {
                        pdf.delete()
                    }
                }
            }
            src == "csv" -> withContext(Dispatchers.IO) {
                val json = DataConvert.csvToJson(PdfTools.readText(readBytes(context, input.uri)))
                listOf(Output.save(context, name, out.mime) { os -> os.write(json.toByteArray(Charsets.UTF_8)) })
            }
            src == "json" -> withContext(Dispatchers.IO) {
                val csv = DataConvert.jsonToCsv(PdfTools.readText(readBytes(context, input.uri)))
                listOf(Output.save(context, name, out.mime) { os -> os.write(csv.toByteArray(Charsets.UTF_8)) })
            }
            kind == Kind.AUDIO || kind == Kind.VIDEO -> convertMedia(context, input.uri, name, target, progress)
            else -> throw ConversionException("This conversion is not supported on the phone.")
        }
    }

    /** Combine several pictures into one PDF, one picture per page, in list order. */
    suspend fun imagesToOnePdf(context: Context, uris: List<Uri>, baseName: String, settings: AppSettings, progress: (Float) -> Unit): SavedFile =
        withContext(Dispatchers.IO) {
            Output.save(context, "$baseName.pdf", "application/pdf") { os ->
                PdfTools.imagesToPdf(context, uris, settings, os, baseName, progress)
            }
        }

    private suspend fun convertMedia(context: Context, uri: Uri, name: String, target: String, progress: (Float) -> Unit): List<SavedFile> {
        val tmp = File(context.cacheDir, "media_${System.nanoTime()}.$target")
        try {
            when (target) {
                "mp4" -> MediaConvert.toMp4(context, uri, tmp, audioOnly = false, progress = progress)
                "m4a" -> MediaConvert.toMp4(context, uri, tmp, audioOnly = true, progress = progress)
                "wav" -> MediaConvert.toWav(context, uri, tmp, progress)
                else -> throw ConversionException("Unsupported target $target")
            }
            if (!tmp.exists() || tmp.length() == 0L) throw ConversionException("The conversion produced no output.")
            return withContext(Dispatchers.IO) { listOf(Output.saveFile(context, tmp, name, Formats[target].mime)) }
        } finally {
            tmp.delete()
        }
    }

    /** Some readers need a real file: copy the input into the cache for the duration of [use]. */
    private fun <T> withLocalCopy(context: Context, input: InputFile, use: (File) -> T): T {
        val copy = File.createTempFile("source", ".tmp", context.cacheDir) // the prefix needs 3 characters or more
        try {
            context.contentResolver.openInputStream(input.uri)?.use { i -> copy.outputStream().use { i.copyTo(it) } }
                ?: throw ConversionException("The file could not be opened.")
            return use(copy)
        } finally {
            copy.delete()
        }
    }

    private fun readBytes(context: Context, uri: Uri): ByteArray =
        context.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: throw ConversionException("The file could not be opened.")
}
