package com.fileconversiontool.app.ui

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.lifecycle.viewmodel.compose.viewModel
import com.fileconversiontool.app.pdfedit.PdfEditorScreen
import com.fileconversiontool.app.pdfedit.PdfEditorViewModel
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.AppViewModel
import com.fileconversiontool.app.CombineViewModel
import com.fileconversiontool.app.IdSide
import com.fileconversiontool.app.ScanViewModel
import com.fileconversiontool.app.Screen
import com.fileconversiontool.app.core.DocumentImport
import com.fileconversiontool.app.core.Output
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.ads.AdvertisingSettings
import com.fileconversiontool.app.ads.HomeAdvertisement

@Composable
fun AppRoot(vm: AppViewModel, activity: Activity, openEditor: (Uri) -> Unit) {
    val context = LocalContext.current
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(Unit) { vm.messages.collect { snackbar.showSnackbar(it) } }
    val openLink: (String) -> Unit = { url ->
        try {
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addCategory(Intent.CATEGORY_BROWSABLE))
        } catch (_: ActivityNotFoundException) {
            vm.message("No app can open this link")
        }
    }

    val open: (SavedFile) -> Unit = { file ->
        try {
            context.startActivity(Output.openIntent(file))
        } catch (_: ActivityNotFoundException) {
            vm.message("No app on this phone can open ${file.name}")
        } catch (_: SecurityException) {
            vm.message("${file.name} is no longer available")
            vm.forgetRecent(file)
        }
    }
    val share: (List<SavedFile>) -> Unit = { files -> if (files.isNotEmpty()) context.startActivity(Output.shareIntent(files)) }

    val pickFiles = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) vm.addUris(uris)
    }
    val pickPhotosForPdf = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia()) { uris ->
        if (uris.isNotEmpty()) vm.startImagesToPdf(uris)
    }

    // the PDF editor keeps its own state (the same instance MainActivity uses for "Open with")
    val pdfEditor: PdfEditorViewModel = viewModel()
    val combine: CombineViewModel = viewModel()
    LaunchedEffect(Unit) { combine.messages.collect { snackbar.showSnackbar(it) } }
    val pickPdfsToCombine = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) combine.add(uris)
    }
    val choosePdfsToCombine = { pickPdfsToCombine.launch(arrayOf("application/pdf")) }
    val pickPdf = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri -> uri?.let(openEditor) }

    var editing by remember { mutableStateOf<IdSide?>(null) }
    var photoSide by remember { mutableStateOf<IdSide?>(null) }
    val pickIdPhoto = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        val side = photoSide
        if (uri != null && side != null) vm.setIdFromPhoto(side, uri) { editing = side }
    }
    val scanBoth = rememberDocumentScanner(
        pageLimit = 2, wantPdf = false,
        onResult = { pages, _ ->
            pages.getOrNull(0)?.let { vm.setIdFromScan(vm.front, it) }
            pages.getOrNull(1)?.let { vm.setIdFromScan(vm.back, it) }
            if (pages.size == 1) vm.message("Only one side was scanned. Use \"Camera\" on the back to add the other side.")
        },
        onError = vm::message,
    )
    var scanSide by remember { mutableStateOf<IdSide?>(null) }
    val scanOne = rememberDocumentScanner(
        pageLimit = 1, wantPdf = false,
        onResult = { pages, _ -> scanSide?.let { side -> pages.firstOrNull()?.let { vm.setIdFromScan(side, it) } } },
        onError = vm::message,
    )
    // Scan to PDF: every scan adds its pages to the Scan screen, which saves them as one PDF or a PDF per page
    val scan: ScanViewModel = viewModel()
    LaunchedEffect(Unit) { scan.messages.collect { snackbar.showSnackbar(it) } }
    val scanDocument = rememberDocumentScanner(
        pageLimit = 0, wantPdf = false,
        onResult = { pages, _ ->
            if (pages.isNotEmpty()) {
                scan.addPages(pages)
                vm.screen = Screen.SCAN
            }
        },
        onError = vm::message,
    )

    val closeScreen = { vm.screen = Screen.HOME }
    BackHandler(enabled = vm.screen != Screen.HOME, onBack = closeScreen)

    Box(Modifier.fillMaxSize()) {
        when (vm.screen) {
            Screen.HOME -> HomeScreen(
                vm = vm,
                onConvert = { vm.screen = Screen.CONVERT },
                onIdCard = { vm.screen = Screen.IDCARD },
                // with pages still waiting, go back to them instead of starting a new scan
                onScanDocument = { if (scan.pages.isEmpty() && !scan.adding) scanDocument() else vm.screen = Screen.SCAN },
                scanPagesWaiting = scan.pages.size,
                onPhotosToPdf = { pickPhotosForPdf.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                onCombinePdfs = {
                    vm.screen = Screen.COMBINE
                    if (combine.items.isEmpty()) choosePdfsToCombine()
                },
                onSettings = { vm.screen = Screen.SETTINGS },
                onOpen = open,
                onShare = { share(listOf(it)) },
                onEditPdf = { pickPdf.launch(DocumentImport.OPENABLE) },
                onEdit = { file -> openEditor(file.uri) },
                advertisement = { HomeAdvertisement(activity, openLink) },
                snackbarHost = { SnackbarHost(snackbar) },
            )
            Screen.PDF_EDITOR -> PdfEditorScreen(
                vm = pdfEditor,
                onClose = closeScreen,
                onOpen = open,
                onShare = { share(listOf(it)) },
                onSaved = vm::addRecent,
            )
            Screen.CONVERT -> ConvertScreen(
                vm = vm,
                onBack = { vm.screen = Screen.HOME },
                onAddFiles = { pickFiles.launch(arrayOf("*/*")) },
                onOpen = open,
                onShare = share,
            )
            Screen.IDCARD -> IdCardScreen(
                vm = vm,
                onBack = { vm.screen = Screen.HOME },
                onScanBoth = scanBoth,
                onScanSide = { side -> scanSide = side; scanOne() },
                onPickPhoto = { side ->
                    photoSide = side
                    pickIdPhoto.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                },
                onEditCorners = { side -> editing = side },
                onOpen = open,
                onShare = share,
            )
            Screen.COMBINE -> CombineScreen(
                vm = combine,
                onBack = closeScreen,
                onAddFiles = choosePdfsToCombine,
                onOpen = open,
                onShare = { share(listOf(it)) },
                onSaved = vm::addRecent,
            )
            Screen.SCAN -> ScanScreen(
                vm = scan,
                onBack = closeScreen,
                onScan = scanDocument,
                onSave = { scan.save(vm.settings, vm::addRecents) },
                onOpen = open,
                onShare = share,
                onFinished = closeScreen,
            )
            Screen.SETTINGS -> SettingsScreen(
                vm = vm,
                onBack = closeScreen,
                advertisingOptions = { AdvertisingSettings(activity, openLink, vm::message) },
            )
        }
        if (vm.screen != Screen.HOME) {
            SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 80.dp))
        }
    }

    editing?.let { side ->
        val original = side.original
        if (original == null) {
            editing = null
        } else {
            CornerEditorDialog(
                bitmap = original,
                initial = side.quad,
                onDone = { quad -> vm.applyCorners(side, quad); editing = null },
                onWholePicture = { vm.useWholePicture(side); editing = null },
                onDismiss = { editing = null },
            )
        }
    }
}
