package com.fileconversiontool.app.core

import android.content.Context
import android.net.Uri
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
            kind == Kind.PDF -> withContext(Dispatchers.IO) { PdfTools.pdfToImages(context, input, target, settings, progress) }
            src == "txt" -> withContext(Dispatchers.IO) {
                val text = PdfTools.readText(readBytes(context, input.uri))
                listOf(Output.save(context, name, out.mime) { os -> PdfTools.textToPdf(text, settings.pdfPageSize.let { if (it == "fit") "a4" else it }, os) })
            }
            src == "docx" -> withContext(Dispatchers.IO) {
                val text = context.contentResolver.openInputStream(input.uri)?.use { DocxText.extract(it) }
                    ?: throw ConversionException("The document could not be opened.")
                if (text.isBlank()) throw ConversionException("The document does not contain any text.")
                listOf(Output.save(context, name, out.mime) { os -> os.write(text.toByteArray(Charsets.UTF_8)) })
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

    private fun readBytes(context: Context, uri: Uri): ByteArray =
        context.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: throw ConversionException("The file could not be opened.")
}
