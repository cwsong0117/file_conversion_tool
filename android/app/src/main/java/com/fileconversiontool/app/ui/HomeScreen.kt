@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.ui

import android.text.format.DateUtils
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Badge
import androidx.compose.material.icons.filled.DocumentScanner
import androidx.compose.material.icons.filled.EditNote
import androidx.compose.material.icons.filled.Merge
import androidx.compose.material.icons.filled.PictureAsPdf
import androidx.compose.material.icons.filled.SwapHoriz
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.AppViewModel
import com.fileconversiontool.app.BuildConfig
import com.fileconversiontool.app.core.Formats
import com.fileconversiontool.app.core.SavedFile

@Composable
fun HomeScreen(
    vm: AppViewModel,
    onConvert: () -> Unit,
    onIdCard: () -> Unit,
    onScanDocument: () -> Unit,
    /** Scanned pages waiting on the Scan to PDF screen (not saved yet). */
    scanPagesWaiting: Int,
    onPhotosToPdf: () -> Unit,
    onCombinePdfs: () -> Unit,
    onSettings: () -> Unit,
    onOpen: (SavedFile) -> Unit,
    onShare: (SavedFile) -> Unit,
    onEditPdf: () -> Unit,
    onEdit: (SavedFile) -> Unit,
    advertisement: @Composable () -> Unit = {},
    snackbarHost: @Composable () -> Unit = {},
) {
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        bottomBar = advertisement,
        snackbarHost = snackbarHost,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
                title = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        AppIcon(36.dp)
                        Spacer(Modifier.width(12.dp))
                        Column {
                            Text("File Converter", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                            Text(
                                if (BuildConfig.FLAVOR == "play") "Files stay on your phone" else "Private · works offline",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                },
                actions = { IconButton(onClick = onSettings) { Icon(Icons.Outlined.Settings, contentDescription = "Settings") } },
            )
        },
    ) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = padding.calculateTopPadding() + 4.dp, bottom = padding.calculateBottomPadding() + 24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                FeatureCard(
                    icon = Icons.Filled.SwapHoriz,
                    title = "Convert files",
                    subtitle = "Pictures, PDF, audio, video, text and data — e.g. JPG → PDF, HEIC → JPG, MP4 → M4A",
                    modifier = Modifier.fillMaxWidth(),
                    highlight = true,
                    onClick = onConvert,
                )
            }
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    FeatureCard(Icons.Filled.Badge, "ID card copy", "Front and back on one page", Modifier.weight(1f), onClick = onIdCard)
                    val scanSubtitle = when (scanPagesWaiting) {
                        0 -> "One or more paper pages"
                        1 -> "1 page not saved yet"
                        else -> "$scanPagesWaiting pages not saved yet"
                    }
                    FeatureCard(Icons.Filled.DocumentScanner, "Scan to PDF", scanSubtitle, Modifier.weight(1f), onClick = onScanDocument)
                }
            }
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    FeatureCard(Icons.Filled.PictureAsPdf, "Photos to PDF", "Pictures into one PDF", Modifier.weight(1f), onClick = onPhotosToPdf)
                    FeatureCard(Icons.Filled.Merge, "Combine PDFs", "Join PDF files into one", Modifier.weight(1f), onClick = onCombinePdfs)
                }
            }
            item {
                FeatureCard(
                    Icons.Filled.EditNote, "Edit a PDF", "Edit text, pages and forms, sign and redact. Also opens Word, Excel and pictures",
                    Modifier.fillMaxWidth(), onClick = onEditPdf,
                )
            }
            item {
                Spacer(Modifier.height(4.dp))
                Text("Recent files", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            }
            if (vm.recents.isEmpty()) {
                item {
                    Text(
                        "Files you convert or scan will appear here. Tip: you can also share files to File Converter from your gallery or any other app.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            items(vm.recents, key = { it.uri.toString() }) { file -> RecentRow(file, onOpen, onShare, onEdit) }
        }
    }
}

@Composable
private fun RecentRow(file: SavedFile, onOpen: (SavedFile) -> Unit, onShare: (SavedFile) -> Unit, onEdit: (SavedFile) -> Unit) {
    Card(
        onClick = { onOpen(file) },
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            FormatBadge(Formats.detect(file.name, file.mime))
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(file.name, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    "${file.location} · ${DateUtils.getRelativeTimeSpanString(file.time)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            if (file.mime == "application/pdf") {
                IconButton(onClick = { onEdit(file) }) { Icon(Icons.Outlined.Edit, contentDescription = "Edit PDF") }
            }
            IconButton(onClick = { onShare(file) }) { Icon(Icons.Outlined.Share, contentDescription = "Share") }
        }
    }
}
