package com.fileconversiontool.app.pdfedit

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.LruCache
import java.io.File

/**
 * Pictures that the user placed on pages (photos, signatures). Each is written to a file in the app's cache, so
 * objects only need to remember a short key, and the bitmaps are decoded again on demand.
 */
class ImageStore(private val dir: File) {
    private val cache = object : LruCache<String, Bitmap>(((Runtime.getRuntime().maxMemory() / 8L).coerceAtMost(96L * 1024 * 1024)).toInt()) {
        override fun sizeOf(key: String, value: Bitmap): Int = value.byteCount
    }

    init {
        dir.mkdirs()
    }

    /** Store [bitmap] and return its key. Pictures with transparency (signatures) are kept lossless. */
    fun put(bitmap: Bitmap): String {
        val key = newObjectId()
        val lossless = bitmap.hasAlpha()
        File(dir, key + if (lossless) ".png" else ".jpg").outputStream().use { out ->
            bitmap.compress(if (lossless) Bitmap.CompressFormat.PNG else Bitmap.CompressFormat.JPEG, if (lossless) 100 else 92, out)
        }
        cache.put(key, bitmap)
        return key
    }

    fun get(key: String): Bitmap? {
        cache.get(key)?.let { return it }
        val f = file(key) ?: return null
        val bmp = BitmapFactory.decodeFile(f.path) ?: return null
        cache.put(key, bmp)
        return bmp
    }

    fun file(key: String): File? = listOf(".png", ".jpg").map { File(dir, key + it) }.firstOrNull { it.isFile }

    fun clear() {
        cache.evictAll()
        dir.deleteRecursively()
    }
}
