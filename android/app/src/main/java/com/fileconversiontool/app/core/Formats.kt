package com.fileconversiontool.app.core

import java.util.Locale

enum class Kind(val label: String, val color: Long) {
    IMAGE("Image", 0xFF10B981),
    PDF("PDF", 0xFFEF4444),
    DOCUMENT("Document", 0xFF2563EB),
    DATA("Data", 0xFF6366F1),
    AUDIO("Audio", 0xFFEC4899),
    VIDEO("Video", 0xFFF59E0B),
}

data class Fmt(val key: String, val label: String, val kind: Kind, val exts: List<String>, val mime: String) {
    val ext: String get() = exts.first()
    val display: String get() = key.uppercase(Locale.US)
}

/** Formats the mobile app can read or write, and what each one can become. */
object Formats {
    val all: List<Fmt> = listOf(
        Fmt("jpg", "JPEG image", Kind.IMAGE, listOf("jpg", "jpeg", "jfif", "jpe"), "image/jpeg"),
        Fmt("png", "PNG image", Kind.IMAGE, listOf("png"), "image/png"),
        Fmt("webp", "WebP image", Kind.IMAGE, listOf("webp"), "image/webp"),
        Fmt("heic", "HEIC photo", Kind.IMAGE, listOf("heic", "heif"), "image/heic"),
        Fmt("avif", "AVIF image", Kind.IMAGE, listOf("avif"), "image/avif"),
        Fmt("gif", "GIF image", Kind.IMAGE, listOf("gif"), "image/gif"),
        Fmt("bmp", "Bitmap image", Kind.IMAGE, listOf("bmp"), "image/bmp"),
        Fmt("pdf", "PDF document", Kind.PDF, listOf("pdf"), "application/pdf"),
        Fmt("txt", "Text file", Kind.DOCUMENT, listOf("txt", "text", "log", "md"), "text/plain"),
        Fmt("docx", "Word document", Kind.DOCUMENT, listOf("docx"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        Fmt("xlsx", "Excel workbook", Kind.DOCUMENT, listOf("xlsx", "xlsm"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        Fmt("pptx", "PowerPoint presentation", Kind.DOCUMENT, listOf("pptx"), "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
        Fmt("csv", "CSV table", Kind.DATA, listOf("csv", "tsv"), "text/csv"),
        Fmt("json", "JSON data", Kind.DATA, listOf("json"), "application/json"),
        Fmt("mp4", "MP4 video", Kind.VIDEO, listOf("mp4", "m4v"), "video/mp4"),
        Fmt("mov", "QuickTime video", Kind.VIDEO, listOf("mov"), "video/quicktime"),
        Fmt("mkv", "Matroska video", Kind.VIDEO, listOf("mkv"), "video/x-matroska"),
        Fmt("webm", "WebM video", Kind.VIDEO, listOf("webm"), "video/webm"),
        Fmt("3gp", "3GP video", Kind.VIDEO, listOf("3gp", "3g2"), "video/3gpp"),
        Fmt("mp3", "MP3 audio", Kind.AUDIO, listOf("mp3"), "audio/mpeg"),
        Fmt("m4a", "M4A audio (AAC)", Kind.AUDIO, listOf("m4a"), "audio/mp4"),
        Fmt("aac", "AAC audio", Kind.AUDIO, listOf("aac"), "audio/aac"),
        Fmt("wav", "WAV audio", Kind.AUDIO, listOf("wav"), "audio/wav"),
        Fmt("ogg", "Ogg audio", Kind.AUDIO, listOf("ogg", "oga"), "audio/ogg"),
        Fmt("opus", "Opus audio", Kind.AUDIO, listOf("opus"), "audio/opus"),
        Fmt("flac", "FLAC audio", Kind.AUDIO, listOf("flac"), "audio/flac"),
        Fmt("amr", "AMR voice", Kind.AUDIO, listOf("amr"), "audio/amr"),
    )

    private val byKey = all.associateBy { it.key }
    private val byExt = buildMap { all.forEach { f -> f.exts.forEach { putIfAbsent(it, f.key) } } }
    private val byMime = mapOf(
        "image/jpeg" to "jpg", "image/jpg" to "jpg", "image/png" to "png", "image/webp" to "webp",
        "image/heic" to "heic", "image/heif" to "heic", "image/avif" to "avif", "image/gif" to "gif",
        "image/bmp" to "bmp", "image/x-ms-bmp" to "bmp", "application/pdf" to "pdf", "text/plain" to "txt",
        "text/markdown" to "txt", "text/csv" to "csv", "text/comma-separated-values" to "csv",
        "application/json" to "json", "video/mp4" to "mp4", "video/quicktime" to "mov",
        "video/x-matroska" to "mkv", "video/webm" to "webm", "video/3gpp" to "3gp", "audio/mpeg" to "mp3",
        "audio/mp4" to "m4a", "audio/x-m4a" to "m4a", "audio/aac" to "aac", "audio/wav" to "wav",
        "audio/x-wav" to "wav", "audio/ogg" to "ogg", "audio/opus" to "opus", "audio/flac" to "flac",
        "audio/x-flac" to "flac", "audio/amr" to "amr", "audio/3gpp" to "amr",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document" to "docx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" to "xlsx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation" to "pptx",
        "text/tab-separated-values" to "csv",
    )

    operator fun get(key: String): Fmt = byKey.getValue(key)
    fun find(key: String?): Fmt? = key?.let { byKey[it] }

    /** Detect a format from the file name, falling back to the MIME type reported by the system. */
    fun detect(name: String?, mime: String?): String? {
        val ext = name?.substringAfterLast('.', "")?.lowercase(Locale.US).orEmpty()
        byExt[ext]?.let { return it }
        return mime?.lowercase(Locale.US)?.let { byMime[it.substringBefore(';').trim()] }
    }

    fun outputs(src: String?): List<String> {
        val fmt = find(src) ?: return emptyList()
        val list = when (fmt.kind) {
            Kind.IMAGE -> listOf("jpg", "png", "webp", "pdf")
            Kind.PDF -> listOf("jpg", "png", "docx", "xlsx", "txt")
            Kind.DOCUMENT -> when (fmt.key) {
                "docx", "pptx" -> listOf("pdf", "txt")
                "xlsx" -> listOf("pdf", "csv")
                else -> listOf("pdf")
            }
            Kind.DATA -> if (fmt.key == "csv") listOf("json", "xlsx", "pdf") else listOf("csv")
            Kind.VIDEO -> listOf("mp4", "m4a", "wav")
            Kind.AUDIO -> listOf("m4a", "wav")
        }
        return list.filter { it != fmt.key }
    }

    fun defaultTarget(src: String?): String? {
        val outs = outputs(src)
        val preferred = when (src) {
            "jpg" -> "pdf"
            "png", "webp", "heic", "avif", "bmp" -> "jpg"
            "gif" -> "png"
            "pdf" -> "jpg"
            "mp4" -> "m4a"
            "m4a" -> "wav"
            else -> outs.firstOrNull()
        }
        return if (preferred in outs) preferred else outs.firstOrNull()
    }
}
