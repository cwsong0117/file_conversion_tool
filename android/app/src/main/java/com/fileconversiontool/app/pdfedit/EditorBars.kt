@file:OptIn(ExperimentalMaterial3Api::class)

package com.fileconversiontool.app.pdfedit

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.EditNote
import androidx.compose.material.icons.filled.GridView
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.Link
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.FormatAlignLeft
import androidx.compose.material.icons.automirrored.filled.FormatAlignRight
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.filled.Redo
import androidx.compose.material.icons.automirrored.filled.StickyNote2
import androidx.compose.material.icons.automirrored.filled.Undo
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.BorderColor
import androidx.compose.material.icons.filled.Brush
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.CropSquare
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.FlipToBack
import androidx.compose.material.icons.filled.FlipToFront
import androidx.compose.material.icons.filled.FormatAlignCenter
import androidx.compose.material.icons.filled.FormatColorReset
import androidx.compose.material.icons.filled.FormatUnderlined
import androidx.compose.material.icons.filled.Gesture
import androidx.compose.material.icons.filled.HorizontalRule
import androidx.compose.material.icons.filled.Image
import androidx.compose.material.icons.filled.NearMe
import androidx.compose.material.icons.filled.NorthEast
import androidx.compose.material.icons.filled.RadioButtonUnchecked
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.Save
import androidx.compose.material.icons.filled.StrikethroughS
import androidx.compose.material.icons.filled.TextFields
import androidx.compose.material3.AssistChip
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Colours for pens, shapes and text. */
val INK_COLORS = listOf(0xFF111827, 0xFF1D4ED8, 0xFFDC2626, 0xFF16A34A, 0xFFEA580C, 0xFF7C3AED, 0xFFFFFFFF).map { it.toInt() }

/** Colours for highlighting, underlining and notes. */
val MARKER_COLORS = listOf(0xFFFFEB3B, 0xFF86EFAC, 0xFF67E8F9, 0xFFF9A8D4, 0xFFFDBA74, 0xFFDC2626, 0xFF1D4ED8).map { it.toInt() }

private val COLOR_NAMES = mapOf(
    0xFF111827.toInt() to "black", 0xFF1D4ED8.toInt() to "blue", 0xFFDC2626.toInt() to "red", 0xFF16A34A.toInt() to "green",
    0xFFEA580C.toInt() to "orange", 0xFF7C3AED.toInt() to "purple", 0xFFFFFFFF.toInt() to "white", 0xFFFFEB3B.toInt() to "yellow",
    0xFF86EFAC.toInt() to "light green", 0xFF67E8F9.toInt() to "light blue", 0xFFF9A8D4.toInt() to "pink", 0xFFFDBA74.toInt() to "light orange",
)

private fun paletteFor(kind: Kind): List<Int> =
    if (kind == Kind.HIGHLIGHT || kind == Kind.UNDERLINE || kind == Kind.STRIKEOUT || kind == Kind.NOTE) MARKER_COLORS else INK_COLORS

private const val SIZE_STEP = 2f

@Composable
fun EditorTopBar(
    title: String,
    canUndo: Boolean,
    canRedo: Boolean,
    canSave: Boolean,
    onBack: () -> Unit,
    onUndo: () -> Unit,
    onRedo: () -> Unit,
    onSave: () -> Unit,
    menu: List<Pair<String, () -> Unit>> = emptyList(),
) {
    TopAppBar(
        navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") } },
        title = { Text(title, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis) },
        actions = {
            IconButton(onClick = onUndo, enabled = canUndo) { Icon(Icons.AutoMirrored.Filled.Undo, contentDescription = "Undo") }
            IconButton(onClick = onRedo, enabled = canRedo) { Icon(Icons.AutoMirrored.Filled.Redo, contentDescription = "Redo") }
            FilledTonalButton(onClick = onSave, enabled = canSave, contentPadding = PaddingValues(horizontal = 12.dp)) {
                Icon(Icons.Filled.Save, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("Save")
            }
            if (menu.isNotEmpty()) {
                var open by remember { mutableStateOf(false) }
                Box {
                    IconButton(onClick = { open = true }) { Icon(Icons.Filled.MoreVert, contentDescription = "More") }
                    DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                        for ((label, action) in menu) {
                            DropdownMenuItem(text = { Text(label) }, onClick = {
                                open = false
                                action()
                            })
                        }
                    }
                }
            }
        },
    )
}

/** The bar for finding text: type, press search, step through the matches. */
@Composable
fun SearchBar(state: SearchState, onFind: (String) -> Unit, onStep: (Int) -> Unit, onClose: () -> Unit) {
    var query by remember { mutableStateOf(state.query) }
    val focus = remember { FocusRequester() }
    fun step(delta: Int) = if (query.trim() != state.query) onFind(query) else onStep(delta)
    Surface(tonalElevation = 3.dp) {
        Column(Modifier.fillMaxWidth().statusBarsPadding().padding(horizontal = 4.dp, vertical = 4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onClose) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Close search") }
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it.take(100) },
                    placeholder = { Text("Find in this PDF") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { onFind(query) }),
                    modifier = Modifier.weight(1f).focusRequester(focus).semantics { contentDescription = "Search words" },
                )
                IconButton(onClick = { step(-1) }, enabled = query.isNotBlank()) { Icon(Icons.Filled.KeyboardArrowUp, contentDescription = "Previous match") }
                IconButton(onClick = { step(1) }, enabled = query.isNotBlank()) { Icon(Icons.Filled.KeyboardArrowDown, contentDescription = "Next match") }
            }
            val status = when {
                state.query.isEmpty() -> "Press search on the keyboard"
                state.hits.isEmpty() -> if (state.running) "Searching…" else "No matches"
                else -> "${state.current + 1} of ${state.hits.size}" + if (state.running) " (still searching)" else ""
            }
            Text(status, Modifier.padding(start = 56.dp, bottom = 2.dp), style = MaterialTheme.typography.bodySmall)
        }
    }
    LaunchedEffect(Unit) { focus.requestFocus() }
}

private class ToolEntry(val label: String, val icon: ImageVector, val tool: Tool?, val action: String = "")

private val TOOL_ENTRIES = listOf(
    ToolEntry("Select", Icons.Filled.NearMe, Tool.SELECT),
    ToolEntry("Edit", Icons.Filled.EditNote, Tool.EDIT),
    ToolEntry("Text", Icons.Filled.TextFields, Tool.TEXT),
    ToolEntry("Picture", Icons.Filled.Image, null, "picture"),
    ToolEntry("Sign", Icons.Filled.Gesture, null, "signature"),
    ToolEntry("Draw", Icons.Filled.Brush, Tool.DRAW),
    ToolEntry("Highlight", Icons.Filled.BorderColor, Tool.HIGHLIGHT),
    ToolEntry("Underline", Icons.Filled.FormatUnderlined, Tool.UNDERLINE),
    ToolEntry("Strike", Icons.Filled.StrikethroughS, Tool.STRIKEOUT),
    ToolEntry("Box", Icons.Filled.CropSquare, Tool.RECT),
    ToolEntry("Oval", Icons.Filled.RadioButtonUnchecked, Tool.ELLIPSE),
    ToolEntry("Line", Icons.Filled.HorizontalRule, Tool.LINE),
    ToolEntry("Arrow", Icons.Filled.NorthEast, Tool.ARROW),
    ToolEntry("Whiteout", Icons.Filled.FormatColorReset, Tool.WHITEOUT),
    ToolEntry("Note", Icons.AutoMirrored.Filled.StickyNote2, Tool.NOTE),
    ToolEntry("Link", Icons.Filled.Link, Tool.LINK),
    ToolEntry("Redact", Icons.Filled.VisibilityOff, Tool.REDACT),
)

@Composable
fun ToolRow(current: Tool, onTool: (Tool) -> Unit, onPicture: () -> Unit, onSignature: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 6.dp, vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        for (entry in TOOL_ENTRIES) {
            val selected = entry.tool != null && entry.tool == current
            Column(
                Modifier
                    .clip(RoundedCornerShape(12.dp))
                    .background(if (selected) MaterialTheme.colorScheme.primaryContainer else Color.Transparent)
                    .clickable {
                        when {
                            entry.tool != null -> onTool(entry.tool)
                            entry.action == "picture" -> onPicture()
                            else -> onSignature()
                        }
                    }
                    .widthIn(min = 60.dp)
                    .padding(horizontal = 6.dp, vertical = 6.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                val tint = if (selected) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurface
                Icon(entry.icon, contentDescription = null, tint = tint)
                Text(entry.label, fontSize = 11.sp, color = tint, textAlign = TextAlign.Center, maxLines = 1)
            }
        }
    }
}

@Composable
fun PageNavigation(page: Int, count: Int, zoomed: Boolean, onPage: (Int) -> Unit, onFit: () -> Unit, onPages: () -> Unit) {
    Row(Modifier.fillMaxWidth().height(40.dp).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.width(56.dp)) {
            IconButton(onClick = onPages) { Icon(Icons.Filled.GridView, contentDescription = "All pages") }
        }
        Row(Modifier.weight(1f), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = { onPage(page - 1) }, enabled = page > 0) {
                Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, contentDescription = "Previous page")
            }
            Text("Page ${page + 1} of $count", style = MaterialTheme.typography.bodyMedium)
            IconButton(onClick = { onPage(page + 1) }, enabled = page < count - 1) {
                Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = "Next page")
            }
        }
        Box(Modifier.width(56.dp)) {
            if (zoomed) TextButton(onClick = onFit) { Text("Fit") }
        }
    }
}

@Composable
private fun ColorDot(color: Int, selected: Boolean, onClick: () -> Unit) {
    val name = COLOR_NAMES[color] ?: "colour"
    Box(
        Modifier
            .size(34.dp)
            .clip(CircleShape)
            .clickable(onClick = onClick)
            .semantics { contentDescription = "Colour $name" }
            .padding(if (selected) 2.dp else 5.dp),
    ) {
        Box(
            Modifier
                .size(30.dp)
                .clip(CircleShape)
                .background(Color(color))
                .border(
                    if (selected) 3.dp else 1.dp,
                    if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline,
                    CircleShape,
                ),
        )
    }
}

@Composable
private fun Stepper(label: String, value: Float, step: Float, range: ClosedFloatingPointRange<Float>, onChange: (Float) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = { onChange((value - step).coerceIn(range)) }, enabled = value > range.start) {
            Icon(Icons.Filled.Remove, contentDescription = "Smaller $label")
        }
        Text("$label ${if (value % 1f == 0f) value.toInt().toString() else "%.1f".format(value)}", style = MaterialTheme.typography.labelLarge)
        IconButton(onClick = { onChange((value + step).coerceIn(range)) }, enabled = value < range.endInclusive) {
            Icon(Icons.Filled.Add, contentDescription = "Bigger $label")
        }
    }
}

@Composable
private fun FontMenu(font: FontFamily, onPick: (FontFamily) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        AssistChip(onClick = { open = true }, label = { Text(font.label) })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            for (f in FontFamily.entries) {
                DropdownMenuItem(text = { Text(f.label) }, onClick = {
                    open = false
                    onPick(f)
                })
            }
        }
    }
}

@Composable
private fun BarRow(content: @Composable () -> Unit) {
    Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp, vertical = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) { content() }
    }
}

private val OPACITIES = listOf(1f, 0.75f, 0.5f, 0.25f)

/** Everything that can be changed about the selected object. */
@Composable
fun SelectionBar(vm: PdfEditorViewModel, o: EditObject, onEditObject: (EditObject) -> Unit) {
    BarRow {
        IconButton(onClick = vm::deleteSelected) { Icon(Icons.Filled.Delete, contentDescription = "Delete", tint = MaterialTheme.colorScheme.error) }
        if (o.kind == Kind.TEXT || o.kind == Kind.NOTE) {
            IconButton(onClick = { onEditObject(o) }) { Icon(Icons.Filled.Edit, contentDescription = "Edit text") }
        }
        if (o.kind == Kind.LINK) {
            AssistChip(onClick = { onEditObject(o) }, label = { Text("Change link") })
        }
        if (o.kind == Kind.REDACT) {
            Text("This area is removed from the saved copy", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(vertical = 12.dp))
        }
        if (o.kind == Kind.TEXT) Stepper("Size", o.fontSize, SIZE_STEP, 6f..96f) { v -> vm.updateSelected { it.copy(fontSize = v) } }
        if (o.kind.isStroke || o.kind == Kind.RECT || o.kind == Kind.ELLIPSE) {
            Stepper("Line", o.strokeWidth, 0.5f, 0.5f..20f) { v -> vm.updateSelected { ObjectOps.withStrokeWidth(it, v) } }
        }
        if (o.kind != Kind.IMAGE && o.kind != Kind.WHITEOUT && o.kind != Kind.LINK && o.kind != Kind.REDACT) {
            for (c in paletteFor(o.kind)) ColorDot(c, o.color == c) { vm.updateSelected { it.copy(color = c) } }
        }
        when (o.kind) {
            Kind.TEXT -> {
                FilterChip(selected = o.bold, onClick = { vm.updateSelected { it.copy(bold = !it.bold) } }, label = { Text("B", fontWeight = FontWeight.Bold) })
                FilterChip(selected = o.italic, onClick = { vm.updateSelected { it.copy(italic = !it.italic) } }, label = { Text("I") })
                FilterChip(selected = o.underline, onClick = { vm.updateSelected { it.copy(underline = !it.underline) } }, label = { Text("U") })
                FontMenu(o.font) { f -> vm.updateSelected { it.copy(font = f) } }
                IconButton(onClick = { vm.updateSelected { it.copy(align = (it.align + 1) % 3) } }) {
                    val icon = when (o.align) {
                        ALIGN_CENTER -> Icons.Filled.FormatAlignCenter
                        ALIGN_RIGHT -> Icons.AutoMirrored.Filled.FormatAlignRight
                        else -> Icons.AutoMirrored.Filled.FormatAlignLeft
                    }
                    Icon(icon, contentDescription = "Alignment")
                }
            }
            Kind.RECT, Kind.ELLIPSE -> FilterChip(
                selected = o.fill != null,
                onClick = { vm.updateSelected { it.copy(fill = if (it.fill == null) (it.color and 0x00FFFFFF) or 0x40000000 else null) } },
                label = { Text("Fill") },
            )
            else -> Unit
        }
        if (o.kind != Kind.NOTE && o.kind != Kind.HIGHLIGHT && o.kind != Kind.LINK && o.kind != Kind.REDACT) {
            val nextOpacity = OPACITIES[(OPACITIES.indexOfFirst { o.opacity >= it - 0.01f }.coerceAtLeast(0) + 1) % OPACITIES.size]
            AssistChip(onClick = { vm.updateSelected { it.copy(opacity = nextOpacity) } }, label = { Text("Opacity ${(o.opacity * 100).toInt()}%") })
        }
        IconButton(onClick = vm::duplicateSelected) { Icon(Icons.Filled.ContentCopy, contentDescription = "Duplicate") }
        IconButton(onClick = { vm.arrangeSelected(true) }) { Icon(Icons.Filled.FlipToFront, contentDescription = "Bring to front") }
        IconButton(onClick = { vm.arrangeSelected(false) }) { Icon(Icons.Filled.FlipToBack, contentDescription = "Send to back") }
    }
}

/** Colour, size and width for the next object of the active tool (or a hint what to do). */
@Composable
fun ToolOptions(vm: PdfEditorViewModel) {
    val tool = vm.tool
    val kind = tool.kind
    val style = vm.style
    val hint = when (tool) {
        Tool.SELECT -> "Tap an object to select it. Pinch to zoom; swipe to change page."
        Tool.TEXT -> "Tap where the text should go."
        Tool.NOTE -> "Tap where the note should go."
        Tool.HIGHLIGHT, Tool.UNDERLINE, Tool.STRIKEOUT -> "Drag across the words."
        Tool.DRAW -> "Draw with your finger."
        Tool.WHITEOUT -> "Drag over what should be covered. (It stays inside the file.)"
        Tool.EDIT -> "Tap a line of text to change it, or a picture to move or delete it."
        Tool.LINK -> "Drag over the words or area that should become a link."
        Tool.REDACT -> "Drag over what must be removed. That page is saved as a picture, so it can't be recovered."
        else -> "Drag on the page to draw."
    }
    if (kind == null || kind == Kind.WHITEOUT || kind == Kind.LINK || kind == Kind.REDACT) {
        Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
            Text(
                hint,
                Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        return
    }
    BarRow {
        Text(hint, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(vertical = 12.dp, horizontal = 4.dp))
        for (c in paletteFor(kind)) {
            ColorDot(c, style.colorFor(kind) == c) {
                vm.setStyle { s ->
                    when (kind) {
                        Kind.TEXT -> s.copy(textColor = c)
                        Kind.INK -> s.copy(penColor = c)
                        Kind.HIGHLIGHT -> s.copy(highlightColor = c)
                        Kind.UNDERLINE -> s.copy(underlineColor = c)
                        Kind.STRIKEOUT -> s.copy(strikeColor = c)
                        Kind.NOTE -> s.copy(noteColor = c)
                        else -> s.copy(shapeColor = c)
                    }
                }
            }
        }
        when (kind) {
            Kind.TEXT -> Stepper("Size", style.textSize, SIZE_STEP, 6f..96f) { v -> vm.setStyle { it.copy(textSize = v) } }
            Kind.INK -> Stepper("Line", style.penWidth, 0.5f, 0.5f..20f) { v -> vm.setStyle { it.copy(penWidth = v) } }
            Kind.RECT, Kind.ELLIPSE, Kind.LINE, Kind.ARROW -> Stepper("Line", style.shapeWidth, 0.5f, 0.5f..20f) { v -> vm.setStyle { it.copy(shapeWidth = v) } }
            else -> Unit
        }
    }
}
