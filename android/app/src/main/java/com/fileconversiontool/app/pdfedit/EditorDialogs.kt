@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.pdfedit

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.drag
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.font.FontFamily as UiFontFamily

/** Type or change the text of a text box or a note. */
@Composable
fun TextEntryDialog(title: String, initial: String, confirm: String, onDismiss: () -> Unit, onConfirm: (String) -> Unit) {
    var value by remember { mutableStateOf(initial) }
    val focus = remember { FocusRequester() }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            OutlinedTextField(
                value = value,
                onValueChange = { value = it },
                modifier = Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = "Text to place" },
                minLines = 3,
                maxLines = 8,
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
            )
        },
        confirmButton = { TextButton(onClick = { onConfirm(value) }) { Text(confirm) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
    LaunchedEffect(Unit) { focus.requestFocus() }
}

private val SIGNATURE_COLORS = listOf(0xFF111827.toInt() to "black", 0xFF1D3E9E.toInt() to "blue", 0xFFB91C1C.toInt() to "red")

/** Draw, type or photograph a signature. */
@Composable
fun SignatureDialog(
    onDismiss: () -> Unit,
    onDrawn: (List<List<Pt>>, Int) -> Unit,
    onTyped: (String, Int) -> Unit,
    onPickPhoto: () -> Unit,
) {
    var mode by remember { mutableIntStateOf(0) }
    var color by remember { mutableIntStateOf(SIGNATURE_COLORS[0].first) }
    var name by remember { mutableStateOf("") }
    val strokes = remember { mutableStateListOf<List<Pt>>() }
    var current by remember { mutableStateOf<List<Pt>>(emptyList()) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Signature") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                    listOf("Draw", "Type", "Photo").forEachIndexed { i, label ->
                        SegmentedButton(selected = mode == i, onClick = { mode = i }, shape = SegmentedButtonDefaults.itemShape(i, 3)) { Text(label) }
                    }
                }
                if (mode != 2) {
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        for ((c, label) in SIGNATURE_COLORS) {
                            Box(
                                Modifier.size(28.dp).clip(CircleShape).background(Color(c))
                                    .border(if (color == c) 3.dp else 1.dp, if (color == c) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline, CircleShape)
                                    .clickable { color = c }
                                    .semantics { contentDescription = "Signature colour $label" },
                            )
                        }
                    }
                }
                when (mode) {
                    0 -> Canvas(
                        Modifier
                            .fillMaxWidth()
                            .height(180.dp)
                            .clip(RoundedCornerShape(10.dp))
                            .background(Color.White)
                            .border(1.dp, MaterialTheme.colorScheme.outline, RoundedCornerShape(10.dp))
                            .semantics { contentDescription = "Signature pad" }
                            .pointerInput(Unit) {
                                awaitEachGesture {
                                    val down = awaitFirstDown()
                                    down.consume()
                                    var points = listOf(Pt(down.position.x, down.position.y))
                                    current = points
                                    drag(down.id) { change ->
                                        points = points + Pt(change.position.x, change.position.y)
                                        current = points
                                        change.consume()
                                    }
                                    // drag() does not report the lift itself: the stroke ends where the finger leaves
                                    currentEvent.changes.firstOrNull { it.id == down.id }?.position?.let { lift ->
                                        if (points.last() != Pt(lift.x, lift.y)) points = points + Pt(lift.x, lift.y)
                                    }
                                    strokes.add(points)
                                    current = emptyList()
                                }
                            },
                    ) {
                        for (s in strokes + listOf(current)) {
                            if (s.isEmpty()) continue
                            val path = Path().apply {
                                moveTo(s[0].x, s[0].y)
                                if (s.size == 1) lineTo(s[0].x + 0.1f, s[0].y)
                                for (i in 1 until s.size) lineTo(s[i].x, s[i].y)
                            }
                            drawPath(path, Color(color), style = Stroke(width = 3.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
                        }
                    }
                    1 -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(
                            value = name,
                            onValueChange = { name = it.take(60) },
                            label = { Text("Your name") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth(),
                            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Words),
                        )
                        Text(
                            name.ifBlank { "Your signature" },
                            style = TextStyle(fontFamily = UiFontFamily.Cursive, fontSize = 30.sp),
                            color = if (name.isBlank()) MaterialTheme.colorScheme.onSurfaceVariant else Color(color),
                        )
                    }
                    else -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Photograph your signature on white paper. The paper is removed, only the ink is kept.", style = MaterialTheme.typography.bodyMedium)
                        Button(onClick = onPickPhoto) { Text("Choose photo") }
                    }
                }
                if (mode == 0) {
                    TextButton(onClick = {
                        strokes.clear()
                        current = emptyList()
                    }) { Text("Clear") }
                }
            }
        },
        confirmButton = {
            if (mode != 2) {
                TextButton(
                    enabled = if (mode == 0) strokes.isNotEmpty() else name.isNotBlank(),
                    onClick = { if (mode == 0) onDrawn(strokes.toList(), color) else onTyped(name, color) },
                ) { Text("Add") }
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
fun DiscardChangesDialog(onSave: () -> Unit, onDiscard: () -> Unit, onKeepEditing: () -> Unit) {
    AlertDialog(
        onDismissRequest = onKeepEditing,
        title = { Text("Leave without saving?") },
        text = { Text("Your changes to this PDF have not been saved.") },
        confirmButton = { TextButton(onClick = onSave) { Text("Save a copy") } },
        dismissButton = {
            Row {
                TextButton(onClick = onDiscard) { Text("Discard", color = MaterialTheme.colorScheme.error) }
                Spacer(Modifier.width(4.dp))
                TextButton(onClick = onKeepEditing) { Text("Keep editing") }
            }
        },
    )
}

@Composable
fun SavingDialog(title: String, progress: Float) {
    AlertDialog(
        onDismissRequest = {},
        title = { Text(title) },
        text = { LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) },
        confirmButton = {},
    )
}

@Composable
fun SavedDialog(
    name: String, location: String, count: Int, onOpen: () -> Unit, onShare: () -> Unit, onClose: () -> Unit,
    closeLabel: String = "Keep editing",
) {
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(if (!name.endsWith(".pdf", ignoreCase = true)) "Saved" else if (count > 1) "PDFs saved" else "PDF saved") },
        text = { Text(if (count > 1) "$count files, starting with $name\nin $location" else "$name\nin $location") },
        confirmButton = {
            Row {
                OutlinedButton(onClick = onShare) { Text("Share") }
                Spacer(Modifier.width(8.dp))
                Button(onClick = onOpen) { Text("Open") }
            }
        },
        dismissButton = { Row(verticalAlignment = Alignment.CenterVertically) { TextButton(onClick = onClose) { Text(closeLabel) } } },
    )
}
