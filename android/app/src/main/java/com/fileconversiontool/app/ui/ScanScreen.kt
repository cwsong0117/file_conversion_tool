@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ArrowDownward
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.DocumentScanner
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.ScanPage
import com.fileconversiontool.app.ScanViewModel
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.pdfedit.SavedDialog

/** Pages from one or more scans: add more, reorder, then save as one PDF or a PDF per page. */
@Composable
fun ScanScreen(
    vm: ScanViewModel,
    onBack: () -> Unit,
    onScan: () -> Unit,
    onSave: () -> Unit,
    onOpen: (SavedFile) -> Unit,
    onShare: (List<SavedFile>) -> Unit,
    onFinished: () -> Unit,
) {
    var confirmDiscard by remember { mutableStateOf(false) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
                title = { Text("Scan to PDF") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") } },
                actions = {
                    if (vm.pages.isNotEmpty()) TextButton(onClick = { confirmDiscard = true }, enabled = !vm.busy) { Text("Discard") }
                },
            )
        },
        bottomBar = {
            if (vm.pages.isNotEmpty()) {
                Surface(tonalElevation = 3.dp, shadowElevation = 8.dp) {
                    Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(12.dp)) {
                        if (vm.saving) {
                            LinearProgressIndicator(progress = { vm.progress }, modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp))
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                            OutlinedButton(onClick = onScan, enabled = !vm.busy, modifier = Modifier.weight(1f)) {
                                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Scan more")
                            }
                            Button(onClick = onSave, enabled = !vm.busy, modifier = Modifier.weight(1f)) {
                                Text(if (vm.outputCount > 1) "Save ${vm.outputCount} PDFs" else "Save PDF")
                            }
                        }
                    }
                }
            }
        },
    ) { padding ->
        if (vm.pages.isEmpty()) {
            EmptyScan(Modifier.padding(padding), vm.adding, onScan)
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = padding.calculateTopPadding() + 4.dp, bottom = padding.calculateBottomPadding() + 16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item(key = "options") { ScanOptionsCard(vm) }
                itemsIndexed(vm.pages, key = { _, it -> it.id }) { index, page ->
                    PageCard(vm, page, index, Modifier.animateItem())
                }
            }
        }
    }

    if (confirmDiscard) {
        val n = vm.pages.size
        AlertDialog(
            onDismissRequest = { confirmDiscard = false },
            title = { Text("Discard the scanned pages?") },
            text = { Text("The $n page${if (n != 1) "s" else ""} you scanned will be removed. This can't be undone.") },
            confirmButton = {
                TextButton(onClick = { confirmDiscard = false; vm.discard() }) { Text("Discard", color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton(onClick = { confirmDiscard = false }) { Text("Keep") } },
        )
    }
    vm.saved.firstOrNull()?.let { first ->
        SavedDialog(
            name = first.name, location = first.location, count = vm.saved.size,
            onOpen = { onOpen(first) }, onShare = { onShare(vm.saved) },
            onClose = { vm.saved = emptyList(); onFinished() },
            closeLabel = "Done",
        )
    }
}

@Composable
private fun ScanOptionsCard(vm: ScanViewModel) {
    val cs = MaterialTheme.colorScheme
    val n = vm.pages.size
    Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = cs.surfaceContainerLow)) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 12.dp)) {
            Text(
                if (vm.adding) "Adding pages…" else "$n page${if (n != 1) "s" else ""} scanned",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                "More than one sheet of paper? Tap Scan more to add the next one. Use the arrows to change the order.",
                style = MaterialTheme.typography.bodySmall,
                color = cs.onSurfaceVariant,
            )
            if (n >= 2) {
                Text("Save as", style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = 12.dp))
                SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(top = 6.dp)) {
                    SegmentedButton(
                        selected = vm.onePdf, onClick = { vm.onePdf = true }, enabled = !vm.saving,
                        shape = SegmentedButtonDefaults.itemShape(index = 0, count = 2),
                    ) { Text("One PDF") }
                    SegmentedButton(
                        selected = !vm.onePdf, onClick = { vm.onePdf = false }, enabled = !vm.saving,
                        shape = SegmentedButtonDefaults.itemShape(index = 1, count = 2),
                    ) { Text("Separate PDFs") }
                }
                Text(
                    if (vm.onePdf) "All $n pages go into one PDF file." else "Each page becomes its own PDF file ($n files).",
                    style = MaterialTheme.typography.bodySmall,
                    color = cs.onSurfaceVariant,
                    modifier = Modifier.padding(top = 6.dp),
                )
            }
        }
    }
}

@Composable
private fun PageCard(vm: ScanViewModel, page: ScanPage, index: Int, modifier: Modifier) {
    val cs = MaterialTheme.colorScheme
    val number = index + 1
    Card(modifier, shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = cs.surface)) {
        Row(Modifier.padding(start = 10.dp, end = 2.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            val frame = RoundedCornerShape(6.dp)
            Box(
                Modifier.size(width = 72.dp, height = 96.dp).clip(frame).background(cs.surfaceVariant).border(1.dp, cs.outlineVariant, frame),
                contentAlignment = Alignment.Center,
            ) {
                Image(page.thumbnail, contentDescription = "Page $number", contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
            }
            Spacer(Modifier.width(12.dp))
            Text("Page $number", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
            IconButton(onClick = { vm.move(page, -1) }, enabled = !vm.saving && index > 0) {
                Icon(Icons.Filled.ArrowUpward, contentDescription = "Move page $number up")
            }
            IconButton(onClick = { vm.move(page, 1) }, enabled = !vm.saving && index < vm.pages.lastIndex) {
                Icon(Icons.Filled.ArrowDownward, contentDescription = "Move page $number down")
            }
            IconButton(onClick = { vm.remove(page) }, enabled = !vm.saving) {
                Icon(Icons.Filled.Delete, contentDescription = "Remove page $number")
            }
        }
    }
}

@Composable
private fun EmptyScan(modifier: Modifier, adding: Boolean, onScan: () -> Unit) {
    Column(
        modifier.fillMaxSize().padding(32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        if (adding) {
            CircularProgressIndicator()
            Spacer(Modifier.height(16.dp))
            Text("Adding pages…", style = MaterialTheme.typography.titleMedium)
        } else {
            Icon(Icons.Filled.DocumentScanner, contentDescription = null, modifier = Modifier.size(64.dp), tint = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.height(16.dp))
            Text("Scan paper to PDF", style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
            Spacer(Modifier.height(8.dp))
            Text(
                "Scan one sheet or many. You can add more pages, change their order, and save them as one PDF or a PDF for each page.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(20.dp))
            Button(onClick = onScan) { Text("Start scanning") }
        }
    }
}
