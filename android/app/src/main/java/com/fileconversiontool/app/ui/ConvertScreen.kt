@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.UploadFile
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.AppViewModel
import com.fileconversiontool.app.ConvertItem
import com.fileconversiontool.app.Status
import com.fileconversiontool.app.core.Formats
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.SavedFile

@Composable
fun ConvertScreen(
    vm: AppViewModel,
    onBack: () -> Unit,
    onAddFiles: () -> Unit,
    onOpen: (SavedFile) -> Unit,
    onShare: (List<SavedFile>) -> Unit,
) {
    val ready = vm.items.count { it.target != null && it.status in setOf(Status.READY, Status.FAILED, Status.CANCELLED) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
                title = { Text("Convert files") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") } },
                actions = {
                    if (vm.items.isNotEmpty()) TextButton(onClick = vm::clear, enabled = !vm.running) { Text("Clear list") }
                },
            )
        },
        bottomBar = {
            if (vm.items.isNotEmpty()) {
                Surface(tonalElevation = 3.dp, shadowElevation = 8.dp) {
                    Row(
                        Modifier.fillMaxWidth().navigationBarsPadding().padding(12.dp),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        OutlinedButton(onClick = onAddFiles, enabled = !vm.running) {
                            Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(6.dp))
                            Text("Add files")
                        }
                        if (vm.running) {
                            Button(
                                onClick = vm::cancel,
                                modifier = Modifier.weight(1f),
                                colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error, contentColor = MaterialTheme.colorScheme.onError),
                            ) { Text("Cancel") }
                        } else {
                            Button(onClick = vm::start, enabled = ready > 0, modifier = Modifier.weight(1f)) {
                                Text(if (ready > 1) "Convert $ready files" else "Convert")
                            }
                        }
                    }
                }
            }
        },
    ) { padding ->
        if (vm.items.isEmpty()) {
            EmptyState(Modifier.padding(padding), onAddFiles)
        } else {
            var allTarget by remember { mutableStateOf<String?>(null) }
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = padding.calculateTopPadding() + 4.dp, bottom = padding.calculateBottomPadding() + 16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item(key = "options") {
                    Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
                        Column(Modifier.padding(horizontal = 14.dp, vertical = 10.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("${vm.items.size} file${if (vm.items.size != 1) "s" else ""}", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                                Spacer(Modifier.weight(1f))
                                Text("Convert all to", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                Spacer(Modifier.width(8.dp))
                                FormatPicker(vm.allTargets, allTarget, enabled = !vm.running) {
                                    allTarget = it
                                    vm.setAllTargets(it)
                                }
                            }
                            if (vm.canMerge) {
                                Row(
                                    Modifier.fillMaxWidth().padding(top = 4.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Checkbox(checked = vm.mergeImages, onCheckedChange = { vm.mergeImages = it }, enabled = !vm.running)
                                    Text("Combine all pictures into one PDF", style = MaterialTheme.typography.bodyMedium)
                                }
                            }
                        }
                    }
                }
                items(vm.items, key = { it.id }) { item -> ItemCard(vm, item, onOpen, onShare) }
            }
        }
    }
}

@Composable
private fun EmptyState(modifier: Modifier, onAddFiles: () -> Unit) {
    Column(
        modifier.fillMaxSize().padding(32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(Icons.Filled.UploadFile, contentDescription = null, modifier = Modifier.size(64.dp), tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(16.dp))
        Text("Choose the files you want to convert", style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        Spacer(Modifier.height(8.dp))
        Text(
            "Pictures, PDF, audio, video, text and data files. Everything stays on your phone.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(20.dp))
        Button(onClick = onAddFiles) { Text("Choose files") }
        Spacer(Modifier.height(14.dp))
        Text(
            "Tip: share files from Gallery, Files or WhatsApp to File Converter.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
        )
    }
}

private fun metaLine(item: ConvertItem): String {
    val type = item.input.fmt?.let { Formats[it].label } ?: "Unknown file type"
    val size = Output.humanSize(item.input.size)
    return listOf(size, type).filter { it.isNotEmpty() }.joinToString(" · ")
}

@Composable
private fun statusInfo(item: ConvertItem): Pair<String, Color> {
    val cs = MaterialTheme.colorScheme
    return when (item.status) {
        Status.READY -> "Ready" to cs.onSurfaceVariant
        Status.WAITING -> "Waiting…" to cs.onSurfaceVariant
        Status.RUNNING -> (if (item.progress > 0f) "Converting ${(item.progress * 100).toInt()}%" else "Converting…") to cs.primary
        Status.DONE -> "Done" to cs.tertiary
        Status.FAILED -> "Failed" to cs.error
        Status.CANCELLED -> "Cancelled" to cs.onSurfaceVariant
        Status.UNSUPPORTED -> "Not supported" to cs.error
    }
}

@Composable
private fun ItemCard(vm: AppViewModel, item: ConvertItem, onOpen: (SavedFile) -> Unit, onShare: (List<SavedFile>) -> Unit) {
    val busy = item.status == Status.RUNNING || item.status == Status.WAITING
    val (statusLabel, statusColor) = statusInfo(item)
    Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(start = 12.dp, end = 4.dp, top = 12.dp, bottom = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                FormatBadge(item.input.fmt)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(item.input.name, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(metaLine(item), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                IconButton(onClick = { vm.remove(item) }, enabled = !busy) { Icon(Icons.Filled.Close, contentDescription = "Remove ${item.input.name}") }
            }
            Spacer(Modifier.height(6.dp))
            if (item.outputs.isEmpty()) {
                Text(
                    "This file type can't be converted on the phone.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(end = 8.dp),
                )
            } else {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(end = 8.dp)) {
                    Text("Convert to", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.width(8.dp))
                    FormatPicker(item.outputs, item.target, enabled = !busy) { vm.setTarget(item, it) }
                    Spacer(Modifier.weight(1f))
                    Text(statusLabel, color = statusColor, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                }
            }
            when (item.status) {
                Status.RUNNING -> {
                    Spacer(Modifier.height(10.dp))
                    if (item.progress > 0f) {
                        LinearProgressIndicator(progress = { item.progress }, modifier = Modifier.fillMaxWidth().padding(end = 8.dp))
                    } else {
                        LinearProgressIndicator(modifier = Modifier.fillMaxWidth().padding(end = 8.dp))
                    }
                }
                Status.DONE -> Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        item.message,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )
                    TextButton(onClick = { item.results.firstOrNull()?.let(onOpen) }, enabled = item.results.isNotEmpty()) {
                        Text(if (item.results.size > 1) "Open first" else "Open")
                    }
                    TextButton(onClick = { onShare(item.results) }, enabled = item.results.isNotEmpty()) { Text("Share") }
                }
                Status.FAILED -> Text(
                    item.message,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(top = 6.dp, end = 8.dp),
                )
                else -> {}
            }
        }
    }
}
