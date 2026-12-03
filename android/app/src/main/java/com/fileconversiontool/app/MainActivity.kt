package com.fileconversiontool.app

import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.DisposableEffect
import androidx.core.content.IntentCompat
import com.fileconversiontool.app.core.ThemeChoice
import com.fileconversiontool.app.pdfedit.PdfEditorViewModel
import com.fileconversiontool.app.ui.AppRoot
import com.fileconversiontool.app.ui.AppTheme
import com.fileconversiontool.app.ui.syncNightMode

// the same see-through backgrounds androidx uses behind three-button navigation
private val LIGHT_NAV_SCRIM = Color.argb(0xE6, 0xFF, 0xFF, 0xFF)
private val DARK_NAV_SCRIM = Color.argb(0x80, 0x1B, 0x1B, 0x1B)

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()
    private val editor: PdfEditorViewModel by viewModels() // the same instance the editor screen gets from viewModel()

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        com.tom_roush.pdfbox.android.PDFBoxResourceLoader.init(applicationContext) // fonts / glyph lists for the PDF editor
        syncNightMode(this, vm.settings.theme) // e.g. after a restored backup; does nothing when already set
        if (savedInstanceState == null) handleShare(intent)
        setContent {
            val dark = ThemeChoice.isDark(vm.settings.theme, isSystemInDarkTheme())
            DisposableEffect(dark) {
                matchSystemBars(dark)
                onDispose {}
            }
            AppTheme(dark) {
                AppRoot(vm, this, ::openInEditor)
            }
        }
    }

    /** Status and navigation bar icons that stay readable on the app's theme, whatever the phone is set to. */
    private fun matchSystemBars(dark: Boolean) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT) { dark },
            navigationBarStyle = SystemBarStyle.auto(LIGHT_NAV_SCRIM, DARK_NAV_SCRIM) { dark },
        )
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShare(intent)
    }

    /** Files shared to the app go to the convert list; a PDF opened with the app goes to the editor. */
    private fun handleShare(intent: Intent?) {
        when (intent?.action) {
            Intent.ACTION_SEND -> IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)?.let { vm.addUris(listOf(it)) }
            Intent.ACTION_SEND_MULTIPLE -> IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)?.let { vm.addUris(it) }
            Intent.ACTION_VIEW, Intent.ACTION_EDIT -> intent.data?.let { openInEditor(it) }
        }
    }

    private fun openInEditor(uri: Uri) {
        if (editor.dirty) {
            vm.screen = Screen.PDF_EDITOR
            vm.message("Save or discard the PDF you are editing first")
            return
        }
        editor.open(uri)
        vm.screen = Screen.PDF_EDITOR
    }
}
