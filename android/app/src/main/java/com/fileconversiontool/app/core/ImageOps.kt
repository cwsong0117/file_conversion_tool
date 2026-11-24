package com.fileconversiontool.app.core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ImageDecoder
import android.graphics.Paint
import android.net.Uri
import android.os.Build
import java.io.ByteArrayOutputStream
import java.io.OutputStream
import kotlin.math.sqrt

object ImageOps {
    /** Decode any supported picture upright (ImageDecoder applies the EXIF orientation), limited to [maxPixels]. */
    fun decode(context: Context, uri: Uri, maxPixels: Long = 40_000_000L): Bitmap {
        val source = ImageDecoder.createSource(context.contentResolver, uri)
        return try {
            ImageDecoder.decodeBitmap(source) { decoder, info, _ ->
                decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                val w = info.size.width.toLong()
                val h = info.size.height.toLong()
                if (w * h > maxPixels) {
                    val s = sqrt(maxPixels.toDouble() / (w * h))
                    decoder.setTargetSize((w * s).toInt().coerceAtLeast(1), (h * s).toInt().coerceAtLeast(1))
                }
            }
        } catch (e: ImageDecoder.DecodeException) {
            throw ConversionException("The picture could not be read. It may be damaged or in an unsupported format.")
        } catch (e: OutOfMemoryError) {
            throw ConversionException("The picture is too large for this phone's memory.")
        }
    }

    fun flattenOnWhite(bmp: Bitmap): Bitmap {
        if (!bmp.hasAlpha()) return bmp
        val out = Bitmap.createBitmap(bmp.width, bmp.height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(out)
        canvas.drawColor(Color.WHITE)
        canvas.drawBitmap(bmp, 0f, 0f, Paint(Paint.FILTER_BITMAP_FLAG))
        return out
    }

    fun encode(bmp: Bitmap, fmt: String, quality: Int, out: OutputStream) {
        val ok = when (fmt) {
            "jpg" -> flattenOnWhite(bmp).compress(Bitmap.CompressFormat.JPEG, quality, out)
            "png" -> bmp.compress(Bitmap.CompressFormat.PNG, 100, out)
            "webp" -> {
                val format = if (Build.VERSION.SDK_INT >= 30) {
                    if (quality >= 100) Bitmap.CompressFormat.WEBP_LOSSLESS else Bitmap.CompressFormat.WEBP_LOSSY
                } else {
                    @Suppress("DEPRECATION") Bitmap.CompressFormat.WEBP
                }
                bmp.compress(format, quality, out)
            }
            else -> throw ConversionException("Unsupported image format $fmt")
        }
        if (!ok) throw ConversionException("The picture could not be saved as ${fmt.uppercase()}.")
    }

    fun jpegBytes(bmp: Bitmap, quality: Int): ByteArray {
        val buf = ByteArrayOutputStream()
        flattenOnWhite(bmp).compress(Bitmap.CompressFormat.JPEG, quality, buf)
        return buf.toByteArray()
    }

    fun scaleToFit(bmp: Bitmap, maxSide: Int): Bitmap {
        val longest = maxOf(bmp.width, bmp.height)
        if (longest <= maxSide) return bmp
        val s = maxSide.toFloat() / longest
        return Bitmap.createScaledBitmap(bmp, (bmp.width * s).toInt().coerceAtLeast(1), (bmp.height * s).toInt().coerceAtLeast(1), true)
    }
}
