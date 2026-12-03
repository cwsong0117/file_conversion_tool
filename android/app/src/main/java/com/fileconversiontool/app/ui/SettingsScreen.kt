@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.AppViewModel
import com.fileconversiontool.app.BuildConfig
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.ThemeChoice
import kotlin.math.roundToInt

@Composable
fun SettingsScreen(vm: AppViewModel, onBack: () -> Unit, advertisingOptions: @Composable () -> Unit = {}) {
    val s = vm.settings
    var quality by remember(s.quality) { mutableFloatStateOf(s.quality.toFloat()) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
                title = { Text("Settings") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") } },
            )
        },
    ) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(top = padding.calculateTopPadding(), bottom = padding.calculateBottomPadding())
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Section("Appearance") {
                Choice(
                    "Theme",
                    listOf(ThemeChoice.SYSTEM to "System", ThemeChoice.LIGHT to "Light", ThemeChoice.DARK to "Dark"),
                    s.theme,
                ) { vm.updateSettings(vm.settings.copy(theme = it)) }
                Text(
                    "System follows your phone's dark theme setting.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Section("Pictures") {
                Text("Quality: ${quality.roundToInt()}%", style = MaterialTheme.typography.bodyLarge)
                Slider(
                    value = quality,
                    onValueChange = { quality = it },
                    onValueChangeFinished = { vm.updateSettings(vm.settings.copy(quality = quality.roundToInt())) },
                    valueRange = 50f..100f,
                    steps = 9,
                )
                Text(
                    "Used when saving JPG and WebP pictures. Higher quality makes bigger files.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Section("PDF") {
                Choice("Page size (pictures → PDF)", listOf("a4" to "A4", "letter" to "Letter", "fit" to "Fit picture"), s.pdfPageSize) {
                    vm.updateSettings(vm.settings.copy(pdfPageSize = it))
                }
                Choice("Sharpness (PDF → pictures, DPI)", listOf(100 to "100", 150 to "150", 200 to "200", 300 to "300"), s.pdfDpi) {
                    vm.updateSettings(vm.settings.copy(pdfDpi = it))
                }
            }
            Section("Where converted files are saved") {
                Text(
                    "Pictures → Pictures/${Output.FOLDER}\nVideos → Movies/${Output.FOLDER}\nAudio → Music/${Output.FOLDER}\nPDF, text and data → Download/${Output.FOLDER}",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
            Section("About") {
                Text("File Converter ${BuildConfig.VERSION_NAME}", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(4.dp))
                Text(
                    if (BuildConfig.FLAVOR == "play") {
                        "Converted files and scans stay on your phone. Camera scanning uses Google Play services. Ads may make network requests."
                    } else {
                        "Files are converted on your phone. Camera scanning uses Google's document scanner (Google Play services)."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                advertisingOptions()
            }
        }
    }
}

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        Text(title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(6.dp))
        Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface), modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp)) { content() }
        }
    }
}
