@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.pdfedit

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.core.DocumentImport
import com.fileconversiontool.app.core.SavedFile
import kotlinx.coroutines.launch

/** What the text dialog is for. */
private sealed interface TextRequest {
    class NewText(val at: Pt) : TextRequest
    class NewNote(val at: Pt) : TextRequest
    class Change(val target: EditObject) : TextRequest
}

/** Document-wide dialogs opened from the menu. */
private enum class DocumentDialog { NUMBERS, WATERMARK, INFO, PASSWORD, EXPORT }

private val PAGE_BACKDROP = Color(0xFF474D57)

/** The PDF editor: page in the middle, tools at the bottom. */
@Composable
fun PdfEditorScreen(
    vm: PdfEditorViewModel,
    onClose: () -> Unit,
    onOpen: (SavedFile) -> Unit,
    onShare: (SavedFile) -> Unit,
    onSaved: (SavedFile) -> Unit,
) {
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(Unit) { vm.messages.collect { snackbar.showSnackbar(it) } }
    var textRequest by remember { mutableStateOf<TextRequest?>(null) }
    var changingLink by remember { mutableStateOf<EditObject?>(null) }
    var signing by remember { mutableStateOf(false) }
    var leaving by remember { mutableStateOf(false) }
    var leaveAfterSave by remember { mutableStateOf(false) }
    var pagesOpen by rememberSaveable { mutableStateOf(false) }
    var dialog by remember { mutableStateOf<DocumentDialog?>(null) }
    var insertAfter by rememberSaveable { mutableStateOf<String?>(null) }

    val pickPicture = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> if (uri != null) vm.addPicture(uri) }
    val pickSignature = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> if (uri != null) vm.addSignaturePhoto(uri) }
    val pickPages = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val after = insertAfter
        if (uri != null && after != null) vm.insertPdf(uri, after)
    }
    val imagesOnly = PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    fun leave() {
        vm.close()
        onClose()
    }

    fun requestClose() {
        if (vm.dirty) leaving = true else leave()
    }

    fun print() {
        scope.launch {
            val file = vm.composeForPrint() ?: return@launch
            runCatching { printPdf(context, file, vm.document?.baseName ?: "document") }
                .onFailure { snackbar.showSnackbar("Printing is not available on this phone") }
        }
    }

    BackHandler { // composed after AppRoot's handler, so it wins
        when {
            pagesOpen -> pagesOpen = false
            vm.search != null -> vm.closeSearch()
            else -> requestClose()
        }
    }

    LaunchedEffect(vm.savedFile) { vm.savedFile?.let(onSaved) }

    val menu: List<Pair<String, () -> Unit>> = if (vm.document == null) emptyList() else listOf(
        "Pages…" to { pagesOpen = true },
        "Find text" to { vm.openSearch() },
        "Page numbers…" to { dialog = DocumentDialog.NUMBERS },
        "Watermark…" to { dialog = DocumentDialog.WATERMARK },
        "Document properties…" to { dialog = DocumentDialog.INFO },
        "Password…" to { dialog = DocumentDialog.PASSWORD },
        "Export…" to { dialog = DocumentDialog.EXPORT },
        "Print" to { print() },
    )

    if (pagesOpen && vm.document != null) {
        PagesScreen(
            vm = vm,
            snackbar = snackbar,
            onDone = { pagesOpen = false },
            onOpenPage = {
                vm.goToPage(it)
                pagesOpen = false
            },
            onAddFile = {
                insertAfter = it
                pickPages.launch(DocumentImport.OPENABLE)
            },
        )
    } else {
        Scaffold(
            containerColor = MaterialTheme.colorScheme.surface,
            topBar = {
                val search = vm.search
                if (search != null) {
                    SearchBar(search, onFind = vm::find, onStep = vm::nextHit, onClose = vm::closeSearch)
                } else {
                    EditorTopBar(
                        title = vm.document?.name ?: "Edit PDF",
                        canUndo = vm.canUndo,
                        canRedo = vm.canRedo,
                        canSave = vm.document != null && !vm.saving,
                        onBack = ::requestClose,
                        onUndo = vm::undo,
                        onRedo = vm::redo,
                        onSave = vm::save,
                        menu = menu,
                    )
                }
            },
            snackbarHost = { SnackbarHost(snackbar) },
        ) { padding ->
            Column(Modifier.fillMaxSize().padding(padding)) {
                val doc = vm.document
                when {
                    vm.loading -> Centered {
                        CircularProgressIndicator()
                        Text("Opening…")
                    }
                    vm.loadError != null -> Centered {
                        Text(vm.loadError.orEmpty(), textAlign = TextAlign.Center)
                        Button(onClick = ::leave) { Text("Close") }
                    }
                    doc == null -> Centered {
                        Text(if (vm.passwordPrompt != null) "This file is protected." else "No PDF is open.")
                        Button(onClick = ::leave) { Text("Close") }
                    }
                    else -> {
                        val pageKey = vm.currentPage?.let { "${it.uid}:${it.turn}" }
                        val zoom = remember(doc.session, pageKey) { ZoomState() }
                        PageCanvas(
                            vm = vm,
                            zoom = zoom,
                            modifier = Modifier.weight(1f).fillMaxWidth().clipToBounds().background(PAGE_BACKDROP),
                            onNewText = { textRequest = TextRequest.NewText(it) },
                            onNewNote = { textRequest = TextRequest.NewNote(it) },
                            onEditObject = { if (it.kind == Kind.LINK) changingLink = it else textRequest = TextRequest.Change(it) },
                        )
                        PageNavigation(
                            vm.pageIndex, vm.state.pages.size, zoomed = zoom.zoom > 1.02f,
                            onPage = vm::goToPage, onFit = zoom::reset, onPages = { pagesOpen = true },
                        )
                        val selected = vm.selected
                        if (selected != null) {
                            SelectionBar(vm, selected) { if (it.kind == Kind.LINK) changingLink = it else textRequest = TextRequest.Change(it) }
                        } else {
                            ToolOptions(vm)
                        }
                        Surface(color = MaterialTheme.colorScheme.surface, shadowElevation = 4.dp) {
                            ToolRow(
                                current = vm.tool,
                                onTool = vm::selectTool,
                                onPicture = {
                                    vm.selectTool(Tool.SELECT)
                                    pickPicture.launch(imagesOnly)
                                },
                                onSignature = {
                                    vm.selectTool(Tool.SELECT)
                                    signing = true
                                },
                            )
                        }
                    }
                }
            }
        }
    }

    textRequest?.let { request ->
        when (request) {
            is TextRequest.NewText -> TextEntryDialog("Add text", "", "Add", onDismiss = { textRequest = null }) {
                textRequest = null
                vm.newText(request.at, it)
            }
            is TextRequest.NewNote -> TextEntryDialog("Add a note", "", "Add", onDismiss = { textRequest = null }) {
                textRequest = null
                if (it.isNotBlank()) vm.newNote(request.at, it)
            }
            is TextRequest.Change -> {
                val note = request.target.kind == Kind.NOTE
                TextEntryDialog(if (note) "Edit note" else "Edit text", request.target.text, "OK", onDismiss = { textRequest = null }) { value ->
                    textRequest = null
                    vm.select(request.target.id)
                    if (value.isBlank()) vm.deleteSelected() else vm.updateSelected { it.copy(text = value.trimEnd()) }
                }
            }
        }
    }

    val pageUids = vm.state.pages.map { it.uid }
    vm.pendingLink?.let { LinkDialog("", pageUids, onDone = vm::finishLink, onCancel = { vm.finishLink("") }) }
    changingLink?.let { link ->
        LinkDialog(link.text, pageUids, onDone = { target ->
            changingLink = null
            vm.select(link.id)
            vm.updateSelected { it.copy(text = target) }
        }, onCancel = { changingLink = null })
    }

    vm.fieldDialog?.let { (field, _) ->
        FieldDialog(field, vm.valueOf(field), onDone = {
            vm.fieldDialog = null
            vm.setFieldValue(field, it)
        }, onCancel = { vm.fieldDialog = null })
    }

    when (val edit = vm.contentEdit) {
        is ContentEdit.Line -> TextEntryDialog("Change the text", edit.replacement.text, "OK", onDismiss = vm::cancelContentEdit) { vm.finishLineEdit(it) }
        is ContentEdit.Picture -> PictureEditDialog(
            onMove = { vm.finishPictureEdit(true) },
            onDelete = { vm.finishPictureEdit(false) },
            onCancel = vm::cancelContentEdit,
        )
        null -> Unit
    }

    when (dialog) {
        DocumentDialog.NUMBERS -> PageNumbersDialog(vm.state.numbering, onDone = { dialog = null; vm.setNumbering(it) }, onCancel = { dialog = null })
        DocumentDialog.WATERMARK -> DocumentWatermarkDialog(vm.state.watermark, onDone = { dialog = null; vm.setWatermark(it) }, onCancel = { dialog = null })
        DocumentDialog.INFO -> DocumentInfoDialog(vm.info, onDone = { dialog = null; vm.setInfo(it) }, onCancel = { dialog = null })
        DocumentDialog.PASSWORD -> SetPasswordDialog(vm.savePassword, onDone = { dialog = null; vm.setPassword(it) }, onCancel = { dialog = null })
        DocumentDialog.EXPORT -> ExportDialog(onPick = { dialog = null; vm.export(it) }, onCancel = { dialog = null })
        null -> Unit
    }

    vm.passwordPrompt?.let { PasswordPromptDialog(it.fileName, it.wrong, onSubmit = vm::submitPassword, onCancel = vm::cancelPassword) }

    if (signing) {
        SignatureDialog(
            onDismiss = { signing = false },
            onDrawn = { strokes, color ->
                signing = false
                vm.addDrawnSignature(strokes, color)
            },
            onTyped = { name, color ->
                signing = false
                vm.addTypedSignature(name, color)
            },
            onPickPhoto = {
                signing = false
                pickSignature.launch(imagesOnly)
            },
        )
    }

    if (leaving) {
        DiscardChangesDialog(
            onSave = {
                leaving = false
                leaveAfterSave = true
                vm.save()
            },
            onDiscard = {
                leaving = false
                leave()
            },
            onKeepEditing = { leaving = false },
        )
    }

    vm.busy?.let { BusyDialog(it) }
    if (vm.saving) SavingDialog(vm.savingTitle, vm.saveProgress)

    vm.savedFile?.let { file ->
        fun done() {
            vm.savedFile = null
            if (leaveAfterSave) leave()
            leaveAfterSave = false
        }
        SavedDialog(
            name = file.name,
            location = file.location,
            count = vm.savedCount,
            onOpen = {
                onOpen(file)
                done()
            },
            onShare = {
                onShare(file)
                done()
            },
            onClose = ::done,
        )
    }
}

@Composable
private fun Centered(content: @Composable () -> Unit) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(
            Modifier.padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) { content() }
    }
}
