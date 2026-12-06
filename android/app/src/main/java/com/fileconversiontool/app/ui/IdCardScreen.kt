@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.CameraAlt
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Crop
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material.icons.filled.Rotate90DegreesCcw
import androidx.compose.material.icons.filled.Rotate90DegreesCw
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.AppViewModel
import com.fileconversiontool.app.IdSide
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.idcard.IdCard
import com.fileconversiontool.app.idcard.Watermark

@Composable
fun IdCardScreen(
    vm: AppViewModel,
    onBack: () -> Unit,
    onScanBoth: () -> Unit,
    onScanSide: (IdSide) -> Unit,
    onPickPhoto: (IdSide) -> Unit,
    onEditCorners: (IdSide) -> Unit,
    onOpen: (SavedFile) -> Unit,
    onShare: (List<SavedFile>) -> Unit,
) {
    val s = vm.settings
    val hasCard = vm.front.card != null || vm.back.card != null
    val separate = s.idOutput == "separate"
    Scaffold(
        modifier = Modifier.imePadding(),   // keep the text field (and the Save button) above the keyboard
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
                title = { Text("ID card copy") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") } },
            )
        },
        bottomBar = {
            Surface(tonalElevation = 3.dp, shadowElevation = 8.dp) {
                Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(12.dp)) {
                    Button(onClick = vm::saveIdCard, enabled = hasCard && !vm.idBusy && !vm.watermarkEmpty, modifier = Modifier.fillMaxWidth()) {
                        Text(
                            when {
                                separate -> if (vm.front.card != null && vm.back.card != null) "Save 2 pictures" else "Save picture"
                                s.idOutput == "pdf" -> "Save page as PDF"
                                else -> "Save page as JPG"
                            },
                        )
                    }
                }
            }
        },
    ) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(top = padding.calculateTopPadding(), bottom = padding.calculateBottomPadding())
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (vm.idBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
            Text(
                "Put the front and back of an ID card on one page, like a photocopy. The card is printed at its real size (85.6 × 54 mm).",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            FilledTonalButton(onClick = onScanBoth, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Filled.CameraAlt, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text("Scan front and back with the camera")
            }
            SideCard(vm, vm.front, onScanSide, onPickPhoto, onEditCorners)
            SideCard(vm, vm.back, onScanSide, onPickPhoto, onEditCorners)

            if (vm.idPreview.isNotEmpty()) {
                Text(if (separate) "Preview" else "Page preview", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                for (picture in vm.idPreview) {
                    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                        Image(
                            bitmap = picture.asImageBitmap(),
                            contentDescription = if (separate) "Preview of a saved picture" else "Preview of the saved page",
                            modifier = Modifier
                                .fillMaxWidth(0.7f)
                                .aspectRatio(picture.width.toFloat() / picture.height)
                                .background(Color.White)
                                .border(1.dp, MaterialTheme.colorScheme.outline),
                            contentScale = ContentScale.Fit,
                        )
                    }
                }
            }

            Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Column(Modifier.padding(14.dp)) {
                    if (!separate) {   // separate pictures have no page
                        Choice("Page", listOf("a4" to "A4", "letter" to "US Letter"), s.idPage) { vm.updateSettings(vm.settings.copy(idPage = it)) }
                        Choice("Card size", listOf("actual" to "Actual size", "large" to "Large"), s.idCardSize) { vm.updateSettings(vm.settings.copy(idCardSize = it)) }
                    }
                    // short labels: three segments share one row on a phone
                    Choice("Save as", listOf("pdf" to "PDF", "jpg" to "JPG", "separate" to "Separate"), s.idOutput) { vm.updateSettings(vm.settings.copy(idOutput = it)) }
                    if (separate) {
                        Text(
                            "The front and the back are saved as two JPG pictures, each with just the card.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }

            WatermarkCard(vm)

            if (vm.idSaved.isNotEmpty()) {
                val saved = vm.idSaved
                Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)) {
                    Column(Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(Icons.Filled.Check, contentDescription = null, tint = MaterialTheme.colorScheme.tertiary)
                            Spacer(Modifier.width(8.dp))
                            Text("Saved", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                        }
                        for (file in saved) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(file.name, modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                                TextButton(onClick = { onOpen(file) }, modifier = Modifier.semantics { contentDescription = "Open ${file.name}" }) { Text("Open") }
                            }
                        }
                        Text(saved[0].location, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Spacer(Modifier.height(8.dp))
                        OutlinedButton(onClick = { onShare(saved) }) {
                            Icon(Icons.Filled.Share, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(6.dp))
                            Text("Share")
                        }
                    }
                }
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}

/** Optional text printed diagonally across both card pictures of the saved copy (see [Watermark]). */
@Composable
private fun WatermarkCard(vm: AppViewModel) {
    val s = vm.settings
    val focus = LocalFocusManager.current
    Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(14.dp)) {
            // the whole row is the switch, so a screen reader reads "Watermark … switch, off" and the touch target is large
            Row(
                Modifier.fillMaxWidth().toggleable(
                    value = s.wmEnabled,
                    role = Role.Switch,
                    onValueChange = { vm.updateSettings(vm.settings.copy(wmEnabled = it)) },
                ),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text("Watermark", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text(
                        "Print a line of text across both pictures, so this soft copy can't be reused for anything else.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Spacer(Modifier.width(12.dp))
                Switch(checked = s.wmEnabled, onCheckedChange = null)
            }
            if (s.wmEnabled) {
                Spacer(Modifier.height(10.dp))
                Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (text in Watermark.SUGGESTIONS) {
                        SuggestionChip(onClick = { vm.updateSettings(vm.settings.copy(wmText = text)) }, label = { Text(text) })
                    }
                }
                Spacer(Modifier.height(6.dp))
                OutlinedTextField(
                    value = s.wmText,
                    onValueChange = { vm.updateSettings(vm.settings.copy(wmText = it.replace('\n', ' ').take(Watermark.MAX_TEXT))) },
                    label = { Text("Watermark text") },
                    singleLine = true,
                    isError = vm.watermarkEmpty,
                    supportingText = {
                        Text(if (vm.watermarkEmpty) "Type the text to print, or turn the date on" else "${s.wmText.length} / ${Watermark.MAX_TEXT}")
                    },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(
                    Modifier.fillMaxWidth().toggleable(
                        value = s.wmDate,
                        role = Role.Switch,
                        onValueChange = { vm.updateSettings(vm.settings.copy(wmDate = it)) },
                    ).padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("Add today's date", modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
                    Switch(checked = s.wmDate, onCheckedChange = null)
                }
                Choice("Strength", listOf("light" to "Light", "normal" to "Normal", "strong" to "Strong"), s.wmStrength) {
                    vm.updateSettings(vm.settings.copy(wmStrength = it))
                }
                Choice("Color", listOf("red" to "Red", "gray" to "Gray", "blue" to "Blue"), s.wmColor) {
                    vm.updateSettings(vm.settings.copy(wmColor = it))
                }
                Text(
                    "The text becomes part of the pictures, so it can't be switched off later by opening the PDF.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun SideCard(
    vm: AppViewModel,
    side: IdSide,
    onScan: (IdSide) -> Unit,
    onPhoto: (IdSide) -> Unit,
    onCorners: (IdSide) -> Unit,
) {
    val card = side.card
    Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(side.label, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.weight(1f))
                if (side.status.isNotEmpty()) {
                    Text(side.status, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(8.dp))
            val shape = RoundedCornerShape(10.dp)
            Box(
                Modifier
                    .fillMaxWidth()
                    .aspectRatio(IdCard.ID1_RATIO)
                    .clip(shape)
                    .background(MaterialTheme.colorScheme.surfaceVariant)
                    .border(1.dp, MaterialTheme.colorScheme.outlineVariant, shape),
                contentAlignment = Alignment.Center,
            ) {
                if (card != null) {
                    Image(
                        bitmap = card.asImageBitmap(),
                        contentDescription = "${side.label} of the card",
                        modifier = Modifier.fillMaxSize(),
                        contentScale = ContentScale.Fit,
                    )
                } else {
                    Text("No picture yet", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilledTonalButton(onClick = { onScan(side) }, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Filled.CameraAlt, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Camera")
                }
                FilledTonalButton(onClick = { onPhoto(side) }, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Filled.PhotoLibrary, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Gallery")
                }
            }
            if (card != null) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly) {
                    IconButton(onClick = { vm.rotateSide(side, -90) }) { Icon(Icons.Filled.Rotate90DegreesCcw, contentDescription = "Rotate left") }
                    IconButton(onClick = { vm.rotateSide(side, 90) }) { Icon(Icons.Filled.Rotate90DegreesCw, contentDescription = "Rotate right") }
                    IconButton(onClick = { onCorners(side) }, enabled = side.original != null) { Icon(Icons.Filled.Crop, contentDescription = "Adjust the corners") }
                    IconButton(onClick = { vm.clearSide(side) }) { Icon(Icons.Filled.Close, contentDescription = "Remove picture") }
                }
            }
        }
    }
}
