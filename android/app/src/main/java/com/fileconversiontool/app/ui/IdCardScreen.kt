@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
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
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.fileconversiontool.app.AppViewModel
import com.fileconversiontool.app.IdSide
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.idcard.IdCard

@Composable
fun IdCardScreen(
    vm: AppViewModel,
    onBack: () -> Unit,
    onScanBoth: () -> Unit,
    onScanSide: (IdSide) -> Unit,
    onPickPhoto: (IdSide) -> Unit,
    onEditCorners: (IdSide) -> Unit,
    onOpen: (SavedFile) -> Unit,
    onShare: (SavedFile) -> Unit,
) {
    val s = vm.settings
    val hasCard = vm.front.card != null || vm.back.card != null
    Scaffold(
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
                    Button(onClick = vm::saveIdCard, enabled = hasCard && !vm.idBusy, modifier = Modifier.fillMaxWidth()) {
                        Text(if (s.idOutput == "pdf") "Save page as PDF" else "Save page as JPG")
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

            vm.idPreview?.let { page ->
                Text("Page preview", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                    Image(
                        bitmap = page.asImageBitmap(),
                        contentDescription = "Preview of the saved page",
                        modifier = Modifier
                            .fillMaxWidth(0.62f)
                            .aspectRatio(page.width.toFloat() / page.height)
                            .background(Color.White)
                            .border(1.dp, MaterialTheme.colorScheme.outline),
                        contentScale = ContentScale.Fit,
                    )
                }
            }

            Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Column(Modifier.padding(14.dp)) {
                    Choice("Page", listOf("a4" to "A4", "letter" to "US Letter"), s.idPage) { vm.updateSettings(vm.settings.copy(idPage = it)) }
                    Choice("Card size", listOf("actual" to "Actual size", "large" to "Large"), s.idCardSize) { vm.updateSettings(vm.settings.copy(idCardSize = it)) }
                    Choice("Save as", listOf("pdf" to "PDF", "jpg" to "JPG picture"), s.idOutput) { vm.updateSettings(vm.settings.copy(idOutput = it)) }
                }
            }

            vm.idSaved?.let { saved ->
                Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)) {
                    Column(Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(Icons.Filled.Check, contentDescription = null, tint = MaterialTheme.colorScheme.tertiary)
                            Spacer(Modifier.width(8.dp))
                            Text("Saved", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                        }
                        Text(saved.name, style = MaterialTheme.typography.bodyMedium)
                        Text(saved.location, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Spacer(Modifier.height(8.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = { onOpen(saved) }) { Text("Open") }
                            OutlinedButton(onClick = { onShare(saved) }) {
                                Icon(Icons.Filled.Share, contentDescription = null, modifier = Modifier.size(16.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Share")
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(8.dp))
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
