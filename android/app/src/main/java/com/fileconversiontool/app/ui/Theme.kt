package com.fileconversiontool.app.ui

import android.app.UiModeManager
import android.content.Context
import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import com.fileconversiontool.app.core.ThemeChoice

val Indigo = Color(0xFF4F46E5)
val Violet = Color(0xFF8B5CF6)
val Success = Color(0xFF15803D)

private val LightColors = lightColorScheme(
    primary = Indigo,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFE0E7FF),
    onPrimaryContainer = Color(0xFF1E1B4B),
    secondary = Color(0xFF6366F1),
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFEEF2FF),
    onSecondaryContainer = Color(0xFF312E81),
    tertiary = Success,
    background = Color(0xFFF3F5FA),
    onBackground = Color(0xFF0F172A),
    surface = Color.White,
    onSurface = Color(0xFF0F172A),
    surfaceVariant = Color(0xFFEEF1F6),
    onSurfaceVariant = Color(0xFF5B6475),
    surfaceContainerLowest = Color.White,
    surfaceContainerLow = Color(0xFFF8FAFC),
    surfaceContainer = Color(0xFFF1F4F9),
    surfaceContainerHigh = Color(0xFFEAEEF4),
    surfaceContainerHighest = Color(0xFFE3E8EF),
    outline = Color(0xFFC9D1DE),
    outlineVariant = Color(0xFFE2E7EF),
    error = Color(0xFFDC2626),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF8B8CF8),
    onPrimary = Color(0xFF14123A),
    primaryContainer = Color(0xFF2B2E63),
    onPrimaryContainer = Color(0xFFE0E7FF),
    secondary = Color(0xFFA5B4FC),
    onSecondary = Color(0xFF1E1B4B),
    secondaryContainer = Color(0xFF252A4D),
    onSecondaryContainer = Color(0xFFE0E7FF),
    tertiary = Color(0xFF4ADE80),
    background = Color(0xFF0E1116),
    onBackground = Color(0xFFE7EAF0),
    surface = Color(0xFF171B22),
    onSurface = Color(0xFFE7EAF0),
    surfaceVariant = Color(0xFF222833),
    onSurfaceVariant = Color(0xFF98A2B3),
    surfaceContainerLowest = Color(0xFF0E1116),
    surfaceContainerLow = Color(0xFF151920),
    surfaceContainer = Color(0xFF1A1F27),
    surfaceContainerHigh = Color(0xFF20262F),
    surfaceContainerHighest = Color(0xFF272E38),
    outline = Color(0xFF3B4452),
    outlineVariant = Color(0xFF2A313C),
    error = Color(0xFFF87171),
)

@Composable
fun AppTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = if (dark) DarkColors else LightColors,
        typography = Typography(),
        content = content,
    )
}

/**
 * Android 12 and later: also give the choice to the system, so the launch screen, window background and system
 * dialogs use it from the first frame. The app's screens follow the setting on every Android version without this.
 */
fun syncNightMode(context: Context, choice: String) {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
    val mode = when (choice) {
        ThemeChoice.LIGHT -> UiModeManager.MODE_NIGHT_NO
        ThemeChoice.DARK -> UiModeManager.MODE_NIGHT_YES
        else -> UiModeManager.MODE_NIGHT_AUTO // for one app this removes the override: follow the phone again
    }
    context.getSystemService(UiModeManager::class.java)?.setApplicationNightMode(mode)
}
