package com.fileconversiontool.app.core

import android.content.Context

data class AppSettings(
    val quality: Int = 90,            // JPEG / WebP quality
    val pdfPageSize: String = "a4",   // images -> PDF: a4 | letter | fit
    val pdfDpi: Int = 150,            // PDF -> images
    val idPage: String = "a4",        // ID card copy: a4 | letter
    val idCardSize: String = "actual",// actual | large
    val idOutput: String = "pdf",     // pdf | jpg | separate (front and back as their own JPGs)
    val wmEnabled: Boolean = false,   // ID card copy: print a watermark over the card pictures
    val wmText: String = "For verification only",
    val wmDate: Boolean = true,       // add the date the copy is saved
    val wmStrength: String = "normal",// light | normal | strong
    val wmColor: String = "red",      // red | gray | blue
    val theme: String = ThemeChoice.SYSTEM, // system | light | dark
)

object SettingsStore {
    private const val PREFS = "settings"

    fun load(context: Context): AppSettings {
        val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val d = AppSettings()
        return AppSettings(
            quality = p.getInt("quality", d.quality).coerceIn(10, 100),
            pdfPageSize = p.getString("pdfPageSize", d.pdfPageSize).takeIf { it in setOf("a4", "letter", "fit") } ?: d.pdfPageSize,
            pdfDpi = p.getInt("pdfDpi", d.pdfDpi).coerceIn(72, 600),
            idPage = p.getString("idPage", d.idPage).takeIf { it in setOf("a4", "letter") } ?: d.idPage,
            idCardSize = p.getString("idCardSize", d.idCardSize).takeIf { it in setOf("actual", "large") } ?: d.idCardSize,
            idOutput = p.getString("idOutput", d.idOutput).takeIf { it in setOf("pdf", "jpg", "separate") } ?: d.idOutput,
            wmEnabled = p.getBoolean("wmEnabled", d.wmEnabled),
            wmText = p.getString("wmText", d.wmText)?.take(60) ?: d.wmText,
            wmDate = p.getBoolean("wmDate", d.wmDate),
            wmStrength = p.getString("wmStrength", d.wmStrength).takeIf { it in setOf("light", "normal", "strong") } ?: d.wmStrength,
            wmColor = p.getString("wmColor", d.wmColor).takeIf { it in setOf("red", "gray", "blue") } ?: d.wmColor,
            theme = p.getString("theme", d.theme).takeIf { it in ThemeChoice.ALL } ?: d.theme,
        )
    }

    fun save(context: Context, s: AppSettings) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .putInt("quality", s.quality)
            .putString("pdfPageSize", s.pdfPageSize)
            .putInt("pdfDpi", s.pdfDpi)
            .putString("idPage", s.idPage)
            .putString("idCardSize", s.idCardSize)
            .putString("idOutput", s.idOutput)
            .putBoolean("wmEnabled", s.wmEnabled)
            .putString("wmText", s.wmText)
            .putBoolean("wmDate", s.wmDate)
            .putString("wmStrength", s.wmStrength)
            .putString("wmColor", s.wmColor)
            .putString("theme", s.theme)
            .apply()
    }
}
