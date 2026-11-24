package com.fileconversiontool.app.core

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import android.provider.OpenableColumns
import java.io.File
import java.io.IOException
import java.io.OutputStream
import java.util.Locale

class ConversionException(message: String) : Exception(message)

/** A file chosen by the user (or shared from another app). */
data class InputFile(val uri: Uri, val name: String, val size: Long, val mime: String?, val fmt: String?) {
    val baseName: String get() = name.substringBeforeLast('.', name).ifBlank { "file" }
}

/** A file this app saved. [location] is the folder shown to the user, e.g. "Pictures/File Conversion Tool". */
data class SavedFile(val uri: Uri, val name: String, val mime: String, val location: String, val time: Long = System.currentTimeMillis())

object Output {
    const val FOLDER = "File Conversion Tool"

    fun describe(context: Context, uri: Uri): InputFile {
        var name: String? = null
        var size = -1L
        try {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    val ni = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    val si = c.getColumnIndex(OpenableColumns.SIZE)
                    if (ni >= 0) name = c.getString(ni)
                    if (si >= 0 && !c.isNull(si)) size = c.getLong(si)
                }
            }
        } catch (_: Exception) {
        }
        val finalName = name ?: uri.lastPathSegment?.substringAfterLast('/') ?: "file"
        val mime = try { context.contentResolver.getType(uri) } catch (_: Exception) { null }
        return InputFile(uri, finalName, size, mime, Formats.detect(finalName, mime))
    }

    private fun collection(mime: String): Pair<Uri, String> = when {
        mime.startsWith("image/") -> MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY) to Environment.DIRECTORY_PICTURES
        mime.startsWith("video/") -> MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY) to Environment.DIRECTORY_MOVIES
        mime.startsWith("audio/") -> MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY) to Environment.DIRECTORY_MUSIC
        else -> MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY) to Environment.DIRECTORY_DOWNLOADS
    }

    /** Save a new file to the shared storage (Pictures / Movies / Music / Download)/File Conversion Tool. */
    fun save(context: Context, displayName: String, mime: String, subfolder: String? = null, write: (OutputStream) -> Unit): SavedFile {
        val resolver = context.contentResolver
        val (target, root) = collection(mime)
        val relative = "$root/$FOLDER" + (subfolder?.let { "/" + sanitize(it) } ?: "")
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, sanitize(displayName))
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, relative)
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = resolver.insert(target, values) ?: throw IOException("Could not create the output file.")
        try {
            resolver.openOutputStream(uri)?.use(write) ?: throw IOException("Could not write the output file.")
            values.clear()
            values.put(MediaStore.MediaColumns.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
        } catch (e: Throwable) {
            try { resolver.delete(uri, null, null) } catch (_: Exception) {}
            throw e
        }
        var finalName = displayName
        resolver.query(uri, arrayOf(MediaStore.MediaColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) finalName = c.getString(0) ?: displayName
        }
        return SavedFile(uri, finalName, mime, relative)
    }

    fun saveFile(context: Context, file: File, displayName: String, mime: String, subfolder: String? = null): SavedFile =
        save(context, displayName, mime, subfolder) { out -> file.inputStream().use { it.copyTo(out, 1 shl 16) } }

    fun sanitize(name: String): String = name.replace(Regex("[\\\\/:*?\"<>|\\u0000-\\u001f]"), "_").trim().ifEmpty { "file" }.take(150)

    fun openIntent(file: SavedFile): Intent = Intent(Intent.ACTION_VIEW)
        .setDataAndType(file.uri, file.mime)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)

    fun shareIntent(files: List<SavedFile>): Intent {
        val send = if (files.size == 1) {
            Intent(Intent.ACTION_SEND).setType(files[0].mime).putExtra(Intent.EXTRA_STREAM, files[0].uri)
        } else {
            val mimes = files.map { it.mime }.distinct()
            val type = if (mimes.size == 1) mimes[0] else mimes.map { it.substringBefore('/') }.distinct().singleOrNull()?.let { "$it/*" } ?: "*/*"
            Intent(Intent.ACTION_SEND_MULTIPLE).setType(type).putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(files.map { it.uri }))
        }
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        return Intent.createChooser(send, "Share").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }

    fun humanSize(bytes: Long): String {
        if (bytes < 0) return ""
        val units = listOf("B", "KB", "MB", "GB")
        var v = bytes.toDouble()
        var i = 0
        while (v >= 1024 && i < units.lastIndex) { v /= 1024; i++ }
        return if (i == 0) "$bytes B" else String.format(Locale.US, "%.1f %s", v, units[i])
    }
}
