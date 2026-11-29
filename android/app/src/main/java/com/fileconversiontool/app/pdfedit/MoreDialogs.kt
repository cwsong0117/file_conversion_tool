package com.fileconversiontool.app.pdfedit

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import kotlin.math.roundToInt

/** A dialog whose content scrolls when the keyboard leaves little room. */
@Composable
private fun FormDialog(
    title: String,
    confirm: String,
    confirmEnabled: Boolean = true,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
    extra: (@Composable () -> Unit)? = null,
    content: @Composable () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = { Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) { content() } },
        confirmButton = { TextButton(onClick = onConfirm, enabled = confirmEnabled) { Text(confirm) } },
        dismissButton = {
            Row {
                extra?.invoke()
                TextButton(onClick = onDismiss) { Text("Cancel") }
            }
        },
    )
}

@Composable
private fun SwitchRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().toggleable(value = checked, role = Role.Switch, onValueChange = onChange).padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, Modifier.weight(1f))
        Switch(checked = checked, onCheckedChange = null)
    }
}

@Composable
private fun <T> Dropdown(label: String, selected: T, options: List<Pair<T, String>>, onPick: (T) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f))
        Box {
            OutlinedButton(onClick = { open = true }) { Text(options.firstOrNull { it.first == selected }?.second.orEmpty()) }
            DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                for ((value, text) in options) {
                    DropdownMenuItem(text = { Text(text) }, onClick = {
                        open = false
                        onPick(value)
                    })
                }
            }
        }
    }
}

@Composable
private fun PasswordField(value: String, label: String, focus: FocusRequester? = null, onChange: (String) -> Unit) {
    var shown by remember { mutableStateOf(false) }
    OutlinedTextField(
        value = value,
        onValueChange = { onChange(it.take(127)) },
        label = { Text(label) },
        singleLine = true,
        visualTransformation = if (shown) VisualTransformation.None else PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
        trailingIcon = { TextButton(onClick = { shown = !shown }) { Text(if (shown) "Hide" else "Show") } },
        modifier = if (focus == null) Modifier.fillMaxWidth() else Modifier.fillMaxWidth().focusRequester(focus),
    )
}

/** Ask for the password of a protected PDF. */
@Composable
fun PasswordPromptDialog(fileName: String, wrong: Boolean, onSubmit: (String) -> Unit, onCancel: () -> Unit) {
    var password by remember { mutableStateOf("") }
    val focus = remember { FocusRequester() }
    FormDialog("Password needed", "Open", password.isNotEmpty(), onConfirm = { onSubmit(password) }, onDismiss = onCancel) {
        Text("$fileName is protected with a password.")
        PasswordField(password, "Password", focus) { password = it }
        if (wrong) Text("That password is not right. Try again.", color = MaterialTheme.colorScheme.error)
    }
    LaunchedEffect(Unit) { focus.requestFocus() }
}

/** Protect the saved copy with a password (or remove that). */
@Composable
fun SetPasswordDialog(current: String?, onDone: (String?) -> Unit, onCancel: () -> Unit) {
    var first by remember { mutableStateOf(current.orEmpty()) }
    var second by remember { mutableStateOf(current.orEmpty()) }
    val matches = first.length >= 4 && first == second
    FormDialog(
        "Password for the saved PDF", "Use password", matches, onConfirm = { onDone(first) }, onDismiss = onCancel,
        extra = if (current != null) ({ TextButton(onClick = { onDone(null) }) { Text("Remove") } }) else null,
    ) {
        Text("The next copy you save is encrypted (AES-256); it can only be opened with this password. Keep it safe: it can't be recovered.")
        PasswordField(first, "New password (at least 4 characters)") { first = it }
        PasswordField(second, "Type it again") { second = it }
        if (second.isNotEmpty() && first != second) Text("The two are not the same.", color = MaterialTheme.colorScheme.error)
    }
}

/** Where a link goes: a web address, or a page of this document. */
@Composable
fun LinkDialog(initial: String, pageUids: List<String>, onDone: (String) -> Unit, onCancel: () -> Unit) {
    val startsOnPage = initial.startsWith(PAGE_LINK)
    var toPage by remember { mutableStateOf(startsOnPage) }
    var address by remember { mutableStateOf(if (startsOnPage) "" else initial) }
    var number by remember {
        mutableStateOf(if (startsOnPage) (pageUids.indexOf(initial.removePrefix(PAGE_LINK)) + 1).takeIf { it > 0 }?.toString().orEmpty() else "")
    }
    val page = number.toIntOrNull()?.takeIf { it in 1..pageUids.size }
    val valid = if (toPage) page != null else address.isNotBlank()
    FormDialog("Link", "OK", valid, onConfirm = { onDone(if (toPage) PAGE_LINK + pageUids[page!! - 1] else address.trim()) }, onDismiss = onCancel) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = !toPage, onClick = { toPage = false }, label = { Text("Web address") })
            FilterChip(selected = toPage, onClick = { toPage = true }, label = { Text("A page") })
        }
        if (toPage) {
            OutlinedTextField(
                value = number, onValueChange = { number = it.filter(Char::isDigit).take(5) }, singleLine = true,
                label = { Text("Page number (1–${pageUids.size})") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth(),
            )
        } else {
            OutlinedTextField(
                value = address, onValueChange = { address = it.take(500) }, singleLine = true, label = { Text("e.g. example.com or a mail address") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri), modifier = Modifier.fillMaxWidth().semantics { contentDescription = "Web address" },
            )
        }
    }
}

/** Fill in a text field or pick from a list. */
@Composable
fun FieldDialog(field: FormField, value: String, onDone: (String) -> Unit, onCancel: () -> Unit) {
    var current by remember { mutableStateOf(value) }
    val focus = remember { FocusRequester() }
    FormDialog(field.name.substringAfterLast('.'), "OK", onConfirm = { onDone(current) }, onDismiss = onCancel) {
        if (field.type == FieldType.CHOICE) {
            for (option in field.options) {
                Row(
                    Modifier.fillMaxWidth().selectable(selected = current == option, role = Role.RadioButton) { current = option }.padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    RadioButton(selected = current == option, onClick = null)
                    Text(option, Modifier.padding(start = 8.dp))
                }
            }
        } else {
            OutlinedTextField(
                value = current,
                onValueChange = { v -> current = if (field.maxLength > 0) v.take(field.maxLength) else v },
                singleLine = !field.multiline,
                minLines = if (field.multiline) 3 else 1,
                modifier = Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = "Field value" },
            )
        }
    }
    if (field.type == FieldType.TEXT) LaunchedEffect(Unit) { focus.requestFocus() }
}

@Composable
fun PageNumbersDialog(current: PageNumbering?, onDone: (PageNumbering?) -> Unit, onCancel: () -> Unit) {
    var value by remember { mutableStateOf(current ?: PageNumbering()) }
    var start by remember { mutableStateOf(value.startAt.toString()) }
    FormDialog(
        "Page numbers", if (current == null) "Add" else "Update", start.toIntOrNull() != null,
        onConfirm = { onDone(value.copy(startAt = start.toIntOrNull() ?: 1)) }, onDismiss = onCancel,
        extra = if (current != null) ({ TextButton(onClick = { onDone(null) }) { Text("Remove") } }) else null,
    ) {
        Dropdown("Position", value.position, PageNumbering.Position.entries.map { it to it.label }) { value = value.copy(position = it) }
        Dropdown("Style", value.style, PageNumbering.Style.entries.map { it to it.label }) { value = value.copy(style = it) }
        OutlinedTextField(
            value = start, onValueChange = { start = it.filter(Char::isDigit).take(5) }, label = { Text("First number") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth(),
        )
        SwitchRow("No number on the first page", value.skipFirst) { value = value.copy(skipFirst = it) }
    }
}

private val WATERMARK_COLOURS = listOf(0xFF6B7280.toInt() to "gray", 0xFFDC2626.toInt() to "red", 0xFF1D4ED8.toInt() to "blue")

@Composable
fun DocumentWatermarkDialog(current: DocWatermark?, onDone: (DocWatermark?) -> Unit, onCancel: () -> Unit) {
    var value by remember { mutableStateOf(current ?: DocWatermark("CONFIDENTIAL")) }
    var strength by remember { mutableFloatStateOf(value.opacity) }
    FormDialog(
        "Watermark on every page", if (current == null) "Add" else "Update", value.text.isNotBlank(),
        onConfirm = { onDone(value.copy(opacity = strength)) }, onDismiss = onCancel,
        extra = if (current != null) ({ TextButton(onClick = { onDone(null) }) { Text("Remove") } }) else null,
    ) {
        OutlinedTextField(
            value = value.text, onValueChange = { value = value.copy(text = it.replace('\n', ' ').take(80)) }, singleLine = true,
            label = { Text("Watermark text") }, modifier = Modifier.fillMaxWidth(),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            for ((colour, name) in WATERMARK_COLOURS) {
                Box(
                    Modifier.size(30.dp).clip(CircleShape).background(Color(colour))
                        .border(if (value.color == colour) 3.dp else 1.dp, if (value.color == colour) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline, CircleShape)
                        .clickable { value = value.copy(color = colour) }
                        .semantics { contentDescription = "Watermark colour $name" },
                )
            }
        }
        Text("Strength ${(strength * 100).roundToInt()}%")
        Slider(value = strength, onValueChange = { strength = it }, valueRange = 0.08f..0.8f)
        SwitchRow("Diagonal", value.diagonal) { value = value.copy(diagonal = it) }
    }
}

@Composable
fun DocumentInfoDialog(current: DocInfo, onDone: (DocInfo) -> Unit, onCancel: () -> Unit) {
    var value by remember { mutableStateOf(current) }
    FormDialog("Document properties", "OK", onConfirm = { onDone(value) }, onDismiss = onCancel) {
        OutlinedTextField(value.title, { value = value.copy(title = it) }, label = { Text("Title") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value.author, { value = value.copy(author = it) }, label = { Text("Author") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value.subject, { value = value.copy(subject = it) }, label = { Text("Subject") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value.keywords, { value = value.copy(keywords = it) }, label = { Text("Keywords") }, singleLine = true, modifier = Modifier.fillMaxWidth())
    }
}

@Composable
fun ExportDialog(onPick: (ExportType) -> Unit, onCancel: () -> Unit) {
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text("Export as") },
        text = {
            Column(Modifier.heightIn(max = 460.dp).verticalScroll(rememberScrollState())) {
                for (type in ExportType.entries) {
                    Text(type.label, Modifier.fillMaxWidth().clickable { onPick(type) }.padding(vertical = 12.dp))
                }
                Text(
                    "Word and Excel files are rebuilt from the PDF's text, so a complicated page may need touching up.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
        confirmButton = {},
        dismissButton = { TextButton(onClick = onCancel) { Text("Cancel") } },
    )
}

/** What to do with a picture of the PDF that was tapped with the Edit tool. */
@Composable
fun PictureEditDialog(onMove: () -> Unit, onDelete: () -> Unit, onCancel: () -> Unit) {
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text("Picture in the PDF") },
        text = {
            Text(
                "The original is covered with a patch of the background colour. It stays inside the file; use Redact " +
                    "if it must really be removed.",
            )
        },
        confirmButton = { TextButton(onClick = onMove) { Text("Move or resize") } },
        dismissButton = {
            Row {
                TextButton(onClick = onDelete) { Text("Delete", color = MaterialTheme.colorScheme.error) }
                TextButton(onClick = onCancel) { Text("Cancel") }
            }
        },
    )
}

@Composable
fun BusyDialog(title: String) {
    AlertDialog(
        onDismissRequest = {},
        title = { Text(title) },
        text = { Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { CircularProgressIndicator() } },
        confirmButton = {},
    )
}
