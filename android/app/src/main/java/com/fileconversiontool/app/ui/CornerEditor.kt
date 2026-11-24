package com.fileconversiontool.app.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.drag
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.fileconversiontool.app.idcard.Perspective
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.roundToInt

private class Fit(val scale: Float, val ox: Float, val oy: Float) {
    fun toScreen(p: Offset) = Offset(ox + p.x * scale, oy + p.y * scale)
}

private fun fit(canvas: IntSize, w: Float, h: Float, pad: Float): Fit {
    val s = min((canvas.width - 2 * pad) / w, (canvas.height - 2 * pad) / h).coerceAtLeast(0.01f)
    return Fit(s, (canvas.width - w * s) / 2f, (canvas.height - h * s) / 2f)
}

/** Full-screen editor: drag four handles onto the corners of the card in the picture. */
@Composable
fun CornerEditorDialog(
    bitmap: Bitmap,
    initial: List<Pair<Float, Float>>?,
    onDone: (List<Pair<Float, Float>>) -> Unit,
    onWholePicture: () -> Unit,
    onDismiss: () -> Unit,
) {
    val w = bitmap.width.toFloat()
    val h = bitmap.height.toFloat()
    fun defaults() = listOf(Offset(w * 0.1f, h * 0.1f), Offset(w * 0.9f, h * 0.1f), Offset(w * 0.9f, h * 0.9f), Offset(w * 0.1f, h * 0.9f))
    val points = remember(bitmap) {
        mutableStateListOf<Offset>().apply { addAll(initial?.map { Offset(it.first, it.second) } ?: defaults()) }
    }
    val image = remember(bitmap) { bitmap.asImageBitmap() }
    var canvasSize by remember { mutableStateOf(IntSize.Zero) }
    val primary = MaterialTheme.colorScheme.primary

    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = Color(0xFF0B0D12)) {
            Column(Modifier.fillMaxSize()) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = onDismiss) { Text("Cancel", color = Color.White) }
                    Text(
                        "Adjust the corners",
                        color = Color.White,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.weight(1f),
                        style = MaterialTheme.typography.titleMedium,
                        textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                    )
                    Button(onClick = { onDone(points.map { it.x to it.y }) }) { Text("Apply") }
                }
                Canvas(
                    Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .onSizeChanged { canvasSize = it }
                        .pointerInput(bitmap) {
                            val grab = 64.dp.toPx()
                            awaitEachGesture {
                                val down = awaitFirstDown(requireUnconsumed = false)
                                val f = fit(canvasSize, w, h, 24.dp.toPx())
                                var best = -1
                                var bestDist = Float.MAX_VALUE
                                points.forEachIndexed { i, p ->
                                    val s = f.toScreen(p)
                                    val d = hypot(s.x - down.position.x, s.y - down.position.y)
                                    if (d < bestDist) {
                                        best = i
                                        bestDist = d
                                    }
                                }
                                if (best < 0 || bestDist > grab) return@awaitEachGesture
                                down.consume()
                                // Follow the finger exactly (no touch-slop lag), keeping the grab offset so the handle doesn't jump.
                                val offset = f.toScreen(points[best]) - down.position
                                drag(down.id) { change ->
                                    val target = change.position + offset
                                    points[best] = Offset(((target.x - f.ox) / f.scale).coerceIn(0f, w), ((target.y - f.oy) / f.scale).coerceIn(0f, h))
                                    change.consume()
                                }
                            }
                        },
                ) {
                    val f = fit(size.let { IntSize(it.width.toInt(), it.height.toInt()) }, w, h, 24.dp.toPx())
                    drawImage(
                        image = image,
                        dstOffset = IntOffset(f.ox.roundToInt(), f.oy.roundToInt()),
                        dstSize = IntSize((w * f.scale).roundToInt(), (h * f.scale).roundToInt()),
                        filterQuality = FilterQuality.Medium,
                    )
                    val ordered = Perspective.order(points.map { it.x to it.y }).map { f.toScreen(Offset(it.first, it.second)) }
                    val quad = Path().apply {
                        moveTo(ordered[0].x, ordered[0].y)
                        for (i in 1 until 4) lineTo(ordered[i].x, ordered[i].y)
                        close()
                    }
                    val shade = Path().apply {
                        fillType = PathFillType.EvenOdd
                        addRect(Rect(f.ox, f.oy, f.ox + w * f.scale, f.oy + h * f.scale))
                        addPath(quad)
                    }
                    drawPath(shade, Color.Black.copy(alpha = 0.55f))
                    drawPath(quad, primary, style = Stroke(width = 2.5.dp.toPx()))
                    points.forEach { p ->
                        val c = f.toScreen(p)
                        drawCircle(Color.White, radius = 12.dp.toPx(), center = c)
                        drawCircle(primary, radius = 12.dp.toPx(), center = c, style = Stroke(width = 3.dp.toPx()))
                    }
                }
                Text(
                    "Drag each round handle onto a corner of the card.",
                    color = Color.White.copy(alpha = 0.8f),
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                )
                Row(
                    Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, bottom = 12.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    OutlinedButton(onClick = onWholePicture, modifier = Modifier.weight(1f)) { Text("Use whole picture", color = Color.White) }
                    OutlinedButton(
                        onClick = {
                            points.clear()
                            points.addAll(defaults())
                        },
                        modifier = Modifier.weight(1f),
                    ) { Text("Reset", color = Color.White) }
                }
            }
        }
    }
}
