@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.ui

import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ArrowDownward
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Merge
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.CombineItem
import com.fileconversiontool.app.CombineViewModel
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.pdfedit.PasswordPromptDialog
import com.fileconversiontool.app.pdfedit.SavedDialog

@Composable
fun CombineScreen(
    vm: CombineViewModel,
    onBack: () -> Unit,
    onAddFiles: () -> Unit,
    onOpen: (SavedFile) -> Unit,
    onShare: (SavedFile) -> Unit,
    onSaved: (SavedFile) -> Unit,
) {
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
                title = { Text("Combine PDFs") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") } },
                actions = {
                    if (vm.items.isNotEmpty()) TextButton(onClick = vm::clear, enabled = !vm.running) { Text("Clear list") }
                },
            )
        },
        bottomBar = {
            if (vm.items.isNotEmpty()) {
                Surface(tonalElevation = 3.dp, shadowElevation = 8.dp) {
                    Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(12.dp)) {
                        if (vm.running) {
                            LinearProgressIndicator(progress = { vm.progress }, modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp))
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                            OutlinedButton(onClick = onAddFiles, enabled = !vm.running && !vm.adding) {
                                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Add PDFs")
                            }
                            if (vm.running) {
                                Button(
                                    onClick = vm::cancel,
                                    modifier = Modifier.weight(1f),
                                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error, contentColor = MaterialTheme.colorScheme.onError),
                                ) { Text("Cancel") }
                            } else {
                                Button(onClick = { vm.combine(onSaved) }, enabled = !vm.adding && vm.items.size >= 2, modifier = Modifier.weight(1f)) {
                                    Text(if (vm.items.size >= 2) "Combine ${vm.items.size} PDFs" else "Combine")
                                }
                            }
                        }
                    }
                }
            }
        },
    ) { padding ->
        if (vm.items.isEmpty()) {
            EmptyCombine(Modifier.padding(padding), onAddFiles)
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = padding.calculateTopPadding() + 4.dp, bottom = padding.calculateBottomPadding() + 16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item(key = "options") { OptionsCard(vm) }
                itemsIndexed(vm.items, key = { _, it -> it.id }) { index, item ->
                    PartCard(vm, item, index, Modifier.animateItem())
                }
            }
        }
    }

    vm.passwordFor?.let { item ->
        PasswordPromptDialog(item.name, vm.passwordWrong, onSubmit = vm::submitPassword, onCancel = vm::cancelPassword)
    }
    vm.saved?.let { file ->
        SavedDialog(
            name = file.name, location = file.location, count = 1,
            onOpen = { onOpen(file) }, onShare = { onShare(file) }, onClose = { vm.saved = null },
            closeLabel = "Close",
        )
    }
}

@Composable
private fun OptionsCard(vm: CombineViewModel) {
    Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 10.dp)) {
            val pages = vm.totalPages
            Text(
                buildString {
                    append("${vm.items.size} PDF${if (vm.items.size != 1) "s" else ""}")
                    if (pages > 0) append(" · $pages page${if (pages != 1) "s" else ""}")
                },
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                "They are joined from top to bottom. Use the arrows to change the order.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = vm.bookmarkEachFile, onCheckedChange = { vm.bookmarkEachFile = it }, enabled = !vm.running)
                Text("Add a bookmark for each file", style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

@Composable
private fun PartCard(vm: CombineViewModel, item: CombineItem, index: Int, modifier: Modifier) {
    val cs = MaterialTheme.colorScheme
    Card(modifier, shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = cs.surface)) {
        Row(Modifier.padding(start = 12.dp, end = 2.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(30.dp).clip(CircleShape).background(cs.primaryContainer), contentAlignment = Alignment.Center) {
                Text("${index + 1}", color = cs.onPrimaryContainer, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(item.name, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                val size = Output.humanSize(item.size)
                when {
                    item.error != null -> Text(item.error!!, style = MaterialTheme.typography.bodySmall, color = cs.error)
                    item.locked -> TextButton(onClick = { vm.unlock(item) }, enabled = !vm.running, contentPadding = PaddingValues(0.dp)) {
                        Icon(Icons.Filled.Lock, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(4.dp))
                        Text("Password protected – tap to unlock")
                    }
                    item.pages < 0 -> Text("Reading…", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                    else -> Text(
                        listOf("${item.pages} page${if (item.pages != 1) "s" else ""}", size, if (item.password != null) "unlocked" else "")
                            .filter { it.isNotEmpty() }.joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall,
                        color = cs.onSurfaceVariant,
                    )
                }
            }
            IconButton(onClick = { vm.move(item, -1) }, enabled = !vm.running && index > 0) {
                Icon(Icons.Filled.ArrowUpward, contentDescription = "Move ${item.name} up")
            }
            IconButton(onClick = { vm.move(item, 1) }, enabled = !vm.running && index < vm.items.lastIndex) {
                Icon(Icons.Filled.ArrowDownward, contentDescription = "Move ${item.name} down")
            }
            IconButton(onClick = { vm.remove(item) }, enabled = !vm.running) {
                Icon(Icons.Filled.Close, contentDescription = "Remove ${item.name}")
            }
        }
    }
}

@Composable
private fun EmptyCombine(modifier: Modifier, onAddFiles: () -> Unit) {
    Column(
        modifier.fillMaxSize().padding(32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(Icons.Filled.Merge, contentDescription = null, modifier = Modifier.size(64.dp), tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(16.dp))
        Text("Choose the PDFs to combine", style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        Spacer(Modifier.height(8.dp))
        Text(
            "Pick two or more PDF files. You can change their order before they are joined into one PDF.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(20.dp))
        Button(onClick = onAddFiles) { Text("Choose PDFs") }
    }
}
