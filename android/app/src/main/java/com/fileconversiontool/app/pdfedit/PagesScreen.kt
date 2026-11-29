@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class)

package com.fileconversiontool.app.pdfedit

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.automirrored.filled.NoteAdd
import androidx.compose.material.icons.automirrored.filled.Undo
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.PostAdd
import androidx.compose.material.icons.filled.Rotate90DegreesCcw
import androidx.compose.material.icons.filled.Rotate90DegreesCw
import androidx.compose.material.icons.filled.SaveAlt
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** All pages as thumbnails, with the page tools. Tap to select; press and hold to open a page. */
@Composable
fun PagesScreen(
    vm: PdfEditorViewModel,
    snackbar: SnackbarHostState,
    onDone: () -> Unit,
    onOpenPage: (Int) -> Unit,
    onAddFile: (afterUid: String) -> Unit,
) {
    var picked by remember { mutableStateOf(emptySet<String>()) }
    val pages = vm.state.pages
    val chosen = pages.map { it.uid }.filter { it in picked }.toSet() // forget pages that no longer exist
    val some = chosen.isNotEmpty()
    fun anchor(): String = pages.lastOrNull { it.uid in chosen }?.uid ?: vm.currentPage?.uid ?: pages.last().uid

    Scaffold(
        topBar = {
            TopAppBar(
                navigationIcon = { IconButton(onClick = onDone) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back to the page") } },
                title = { Text(if (some) "${chosen.size} selected" else "Pages (${pages.size})", style = MaterialTheme.typography.titleMedium) },
                actions = {
                    IconButton(onClick = vm::undo, enabled = vm.canUndo) { Icon(Icons.AutoMirrored.Filled.Undo, contentDescription = "Undo") }
                    TextButton(onClick = { picked = if (chosen.size == pages.size) emptySet() else pages.map { it.uid }.toSet() }) {
                        Text(if (chosen.size == pages.size) "Select none" else "Select all")
                    }
                },
            )
        },
        bottomBar = {
            Surface(tonalElevation = 3.dp, shadowElevation = 6.dp) {
                Row(Modifier.fillMaxWidth().navigationBarsPadding().horizontalScroll(rememberScrollState()).padding(vertical = 4.dp)) {
                    PageAction("Rotate left", Icons.Filled.Rotate90DegreesCcw, some) { vm.turnPages(chosen, -90) }
                    PageAction("Rotate right", Icons.Filled.Rotate90DegreesCw, some) { vm.turnPages(chosen, 90) }
                    PageAction("Earlier", Icons.AutoMirrored.Filled.ArrowBack, some) { vm.shiftPages(chosen, -1) }
                    PageAction("Later", Icons.AutoMirrored.Filled.ArrowForward, some) { vm.shiftPages(chosen, 1) }
                    PageAction("Duplicate", Icons.Filled.ContentCopy, some) { vm.duplicatePages(chosen) }
                    PageAction("Delete", Icons.Filled.Delete, some) { if (vm.deletePages(chosen)) picked = emptySet() }
                    PageAction("Blank page", Icons.AutoMirrored.Filled.NoteAdd, true) { vm.insertBlankAfter(anchor()) }
                    PageAction("Add file", Icons.Filled.PostAdd, true) { onAddFile(anchor()) }
                    PageAction("Save as PDF", Icons.Filled.SaveAlt, some) { vm.extractPages(chosen) }
                }
            }
        },
        snackbarHost = { SnackbarHost(snackbar) },
    ) { padding ->
        LazyVerticalGrid(
            columns = GridCells.Adaptive(104.dp),
            modifier = Modifier.fillMaxSize().padding(padding),
            contentPadding = PaddingValues(12.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Text(
                    "Tap pages to select them, then use the tools below. Press and hold a page to open it.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            itemsIndexed(pages, key = { _, p -> p.uid }) { index, page ->
                Thumbnail(
                    vm, page, index,
                    isChosen = page.uid in chosen,
                    onTap = { picked = if (page.uid in chosen) chosen - page.uid else chosen + page.uid },
                    onHold = { onOpenPage(index) },
                )
            }
        }
    }
}

@Composable
private fun PageAction(label: String, icon: ImageVector, enabled: Boolean, onClick: () -> Unit) {
    TextButton(onClick = onClick, enabled = enabled) {
        Column(Modifier.widthIn(min = 56.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(icon, contentDescription = null)
            Text(label, fontSize = 11.sp, textAlign = TextAlign.Center, maxLines = 1)
        }
    }
}

@Composable
private fun Thumbnail(vm: PdfEditorViewModel, page: PageState, index: Int, isChosen: Boolean, onTap: () -> Unit, onHold: () -> Unit) {
    val state = vm.state
    val geo = vm.geometryOf(page)
    val picture by produceState<ImageBitmap?>(null, page, index, state.pages.size, state.numbering, state.watermark, state.formValues) {
        value = vm.thumbnail(page, index, 300, 420)?.asImageBitmap()
    }
    Column(
        Modifier
            .combinedClickable(onClick = onTap, onLongClick = onHold)
            .semantics {
                contentDescription = "Thumbnail of page ${index + 1}"
                selected = isChosen
            },
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            Modifier
                .fillMaxWidth()
                .aspectRatio((geo.displayWidth / geo.displayHeight).coerceIn(0.4f, 2.5f))
                .background(Color.White)
                .border(if (isChosen) 3.dp else 1.dp, if (isChosen) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant),
        ) {
            picture?.let { Image(it, contentDescription = null, modifier = Modifier.fillMaxSize(), contentScale = ContentScale.Fit) }
            if (isChosen) {
                Icon(
                    Icons.Filled.CheckCircle, contentDescription = null, tint = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.align(Alignment.TopEnd).padding(4.dp),
                )
            }
        }
        Text("${index + 1}", style = MaterialTheme.typography.labelMedium)
    }
}
