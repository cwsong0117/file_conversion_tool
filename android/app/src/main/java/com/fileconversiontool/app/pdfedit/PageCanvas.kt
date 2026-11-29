package com.fileconversiontool.app.pdfedit

import android.graphics.Bitmap
import android.graphics.Paint
import android.os.SystemClock
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.PointerInputScope
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** Zoom (1 = whole page fits) and pan in screen pixels away from the centred position. */
@Stable
class ZoomState {
    var zoom by mutableFloatStateOf(1f)
    var panX by mutableFloatStateOf(0f)
    var panY by mutableFloatStateOf(0f)

    fun reset() {
        zoom = 1f
        panX = 0f
        panY = 0f
    }
}

private const val MAX_ZOOM = 8f

/** Where the page sits in the view. */
private class PageLayout(val view: () -> IntSize, val pad: Float, val geo: PageGeometry, val zoom: ZoomState) {
    private val fit: Float
        get() {
            val s = view()
            return max(0.01f, min((s.width - 2 * pad) / geo.displayWidth, (s.height - 2 * pad) / geo.displayHeight))
        }

    fun map(): ViewMap {
        val v = view()
        val s = fit * zoom.zoom
        return ViewMap(geo, s, (v.width - geo.displayWidth * s) / 2f + zoom.panX, (v.height - geo.displayHeight * s) / 2f + zoom.panY)
    }

    fun clampPan() {
        val v = view()
        val s = fit * zoom.zoom
        val maxX = max(0f, (geo.displayWidth * s - v.width) / 2f + pad)
        val maxY = max(0f, (geo.displayHeight * s - v.height) / 2f + pad)
        zoom.panX = zoom.panX.coerceIn(-maxX, maxX)
        zoom.panY = zoom.panY.coerceIn(-maxY, maxY)
    }

    /** Two-finger zoom and pan: the page point under the fingers stays under them. */
    fun pinch(centroid: Offset, pan: Offset, factor: Float) {
        val before = map()
        val previous = centroid - pan
        val dx = (previous.x - before.ox) / before.scale
        val dy = (previous.y - before.oy) / before.scale
        zoom.zoom = (zoom.zoom * factor).coerceIn(1f, MAX_ZOOM)
        val v = view()
        val s = fit * zoom.zoom
        zoom.panX = centroid.x - dx * s - (v.width - geo.displayWidth * s) / 2f
        zoom.panY = centroid.y - dy * s - (v.height - geo.displayHeight * s) / 2f
        clampPan()
    }
}

/** The bitmap of the visible part of a page ([page] = its uid and turn), with the view it was rendered for. */
private class Shot(val page: String, val session: Long, val bitmap: Bitmap, val scale: Float, val ox: Float, val oy: Float)

/** Page space -> screen: the page's /Rotate, the zoom scale and the position of the page. */
internal fun pageMatrix(m: ViewMap): android.graphics.Matrix {
    val g = m.geo
    val mx = android.graphics.Matrix()
    when (g.rotation) {
        90 -> {
            mx.setRotate(90f)
            mx.postTranslate(g.height, 0f)
        }
        180 -> {
            mx.setRotate(180f)
            mx.postTranslate(g.width, g.height)
        }
        270 -> {
            mx.setRotate(270f)
            mx.postTranslate(0f, g.width)
        }
    }
    mx.postScale(m.scale, m.scale)
    mx.postTranslate(m.ox, m.oy)
    return mx
}

private fun Pt.toOffset() = Offset(x, y)

/** One page with everything on it. All touches go to [pageGestures]. */
@Composable
fun PageCanvas(
    vm: PdfEditorViewModel,
    zoom: ZoomState,
    modifier: Modifier,
    onNewText: (Pt) -> Unit,
    onNewNote: (Pt) -> Unit,
    onEditObject: (EditObject) -> Unit,
) {
    val doc = vm.document ?: return
    val index = vm.pageIndex
    val page = vm.currentPage ?: return
    val geo = vm.geometryOf(page)
    val key = "${page.uid}:${page.turn}"
    val viewSize = remember { mutableStateOf(IntSize.Zero) }
    var size by viewSize
    var shot by remember(doc.session) { mutableStateOf<Shot?>(null) }
    val newText by rememberUpdatedState(onNewText)
    val newNote by rememberUpdatedState(onNewNote)
    val editObject by rememberUpdatedState(onEditObject)
    val selectionColor = MaterialTheme.colorScheme.primary
    val taps = remember(doc.session, key) { TapMemory() }
    val padPx = PAGE_PADDING_DP * LocalDensity.current.density
    val layout = remember(doc.session, key, padPx) { PageLayout({ viewSize.value }, padPx, geo, zoom) }

    // render the visible part at the current zoom, a moment after the view stops changing
    LaunchedEffect(doc.session, key, size, zoom.zoom, zoom.panX, zoom.panY) {
        if (size.width <= 0 || size.height <= 0) return@LaunchedEffect
        if (shot?.page == key) delay(120)
        val m = layout.map()
        val bmp = vm.renderViewport(page, m.scale, m.ox, m.oy, size.width, size.height)
        if (bmp != null) shot = Shot(key, doc.session, bmp, m.scale, m.ox, m.oy)
    }

    Canvas(
        modifier
            .onSizeChanged { size = it }
            .semantics { contentDescription = "Page ${index + 1}" }
            .pointerInput(layout) { pageGestures(vm, layout, taps, newText, newNote, editObject) },
    ) {
        val m = layout.map()
        val pageW = geo.displayWidth * m.scale
        val pageH = geo.displayHeight * m.scale
        drawRect(Color.Black.copy(alpha = 0.25f), topLeft = Offset(m.ox + 2.dp.toPx(), m.oy + 3.dp.toPx()), size = Size(pageW, pageH))
        drawRect(Color.White, topLeft = Offset(m.ox, m.oy), size = Size(pageW, pageH))
        val s = shot
        if (s != null && s.page == key && s.session == doc.session) {
            // while zooming, the last bitmap is stretched to follow; a sharp one replaces it shortly after
            val k = m.scale / s.scale
            val mx = android.graphics.Matrix().apply {
                setScale(k, k)
                postTranslate(m.ox - s.ox * k, m.oy - s.oy * k)
            }
            drawIntoCanvas { it.nativeCanvas.drawBitmap(s.bitmap, mx, Paint(Paint.FILTER_BITMAP_FLAG)) }
        }
        val objects = vm.visibleObjects()
        drawIntoCanvas { canvas ->
            val native = canvas.nativeCanvas
            native.save()
            native.clipRect(m.ox, m.oy, m.ox + pageW, m.oy + pageH)
            native.concat(pageMatrix(m))
            vm.paintPage(native, page, index, geo, objects)
            native.restore()
        }
        vm.search?.let { drawHits(it, page.uid, m) }
        vm.selected?.let { drawSelection(it, m, selectionColor) }
    }
}

private fun DrawScope.drawHits(search: SearchState, uid: String, m: ViewMap) {
    search.hits.forEachIndexed { i, hit ->
        if (hit.pageUid != uid) return@forEachIndexed
        val b = hit.box.inflate(1.5f)
        val corners = listOf(Pt(b.x0, b.y0), Pt(b.x1, b.y0), Pt(b.x1, b.y1), Pt(b.x0, b.y1)).map { m.toScreen(it).toOffset() }
        val path = Path().apply {
            moveTo(corners[0].x, corners[0].y)
            corners.drop(1).forEach { lineTo(it.x, it.y) }
            close()
        }
        val current = i == search.current
        drawPath(path, Color(0xFFFF9800).copy(alpha = if (current) 0.45f else 0.22f))
        if (current) drawPath(path, Color(0xFFE65100), style = Stroke(width = 2.dp.toPx()))
    }
}

private const val PAGE_PADDING_DP = 12f

private fun DrawScope.drawSelection(o: EditObject, m: ViewMap, color: Color) {
    val gapPt = m.pxToPt(ROTATE_GAP_DP * density)
    val padPt = m.pxToPt(HANDLE_PAD_DP * density)
    fun screen(h: Handle) = m.toScreen(ObjectOps.handlePoint(o, h, gapPt, padPt)).toOffset()
    val line = 1.5.dp.toPx()
    val handles = ObjectOps.handlesOf(o)
    if (o.kind == Kind.LINE || o.kind == Kind.ARROW) {
        for (h in handles) handleDot(screen(h), color)
        return
    }
    val corners = listOf(Handle.TL, Handle.TR, Handle.BR, Handle.BL).map { screen(it) }
    val outline = Path().apply {
        moveTo(corners[0].x, corners[0].y)
        corners.drop(1).forEach { lineTo(it.x, it.y) }
        close()
    }
    val dashed = o.kind == Kind.INK || o.kind == Kind.NOTE
    drawPath(outline, color, style = Stroke(width = line, pathEffect = if (dashed) PathEffect.dashPathEffect(floatArrayOf(12f, 9f)) else null))
    if (Handle.ROTATE in handles) {
        val rotate = screen(Handle.ROTATE)
        val top = Offset((corners[0].x + corners[1].x) / 2f, (corners[0].y + corners[1].y) / 2f)
        drawLine(color, top, rotate, strokeWidth = line)
    }
    for (h in handles) handleDot(screen(h), color)
}

private fun DrawScope.handleDot(at: Offset, color: Color) {
    drawCircle(Color.White, radius = 7.dp.toPx(), center = at)
    drawCircle(color, radius = 7.dp.toPx(), center = at, style = Stroke(width = 2.5.dp.toPx()))
}

private const val ROTATE_GAP_DP = 30f
private const val HANDLE_PAD_DP = 11f
private const val GRAB_DP = 24f
private const val HIT_SLOP_DP = 9f

private class TapMemory {
    var id: String? = null
    var time = 0L
}

/** One finger-drag: what to do as the finger moves and when it lifts. */
private class DragOp(val move: (page: Pt, screen: Offset) -> Unit, val end: () -> Unit)

private suspend fun PointerInputScope.pageGestures(
    vm: PdfEditorViewModel,
    layout: PageLayout,
    taps: TapMemory,
    onNewText: (Pt) -> Unit,
    onNewNote: (Pt) -> Unit,
    onEditObject: (EditObject) -> Unit,
) {
    awaitEachGesture {
        val down = awaitFirstDown(requireUnconsumed = false)
        val start = down.position
        val startMap = layout.map()
        val startPage = startMap.fromScreen(Pt(start.x, start.y))
        var op: DragOp? = null
        var moved = false
        var pinched = false
        while (true) {
            val event = awaitPointerEvent()
            val pressed = event.changes.count { it.pressed }
            if (pressed >= 2) {
                if (!pinched) {
                    pinched = true
                    vm.cancelPreview() // a second finger means zooming, not drawing
                    op = null
                }
                layout.pinch(event.calculateCentroid(useCurrent = true), event.calculatePan(), event.calculateZoom())
                event.changes.forEach { if (it.positionChanged()) it.consume() }
                continue
            }
            if (pinched) {
                if (pressed == 0) break else continue // ignore the finger left over after zooming
            }
            val change = event.changes.firstOrNull { it.id == down.id } ?: break
            if (!change.pressed) {
                // where the finger lifts is the end of the stroke, shape or move
                if (moved) op?.move?.invoke(layout.map().fromScreen(Pt(change.position.x, change.position.y)), change.position)
                break
            }
            val pos = change.position
            if (!moved && (pos - start).getDistance() > viewConfiguration.touchSlop) {
                moved = true
                op = beginDrag(vm, layout, startMap, startPage, start, DragSizes(GRAB_DP * density, HIT_SLOP_DP * density, ROTATE_GAP_DP * density, HANDLE_PAD_DP * density), size)
            }
            if (moved) {
                val p = layout.map().fromScreen(Pt(pos.x, pos.y))
                op?.move?.invoke(p, pos)
                change.consume()
            }
        }
        if (!pinched) {
            if (moved) {
                op?.end?.invoke()
            } else {
                tap(vm, layout, start, HIT_SLOP_DP * density, taps, onNewText, onNewNote, onEditObject)
            }
        }
    }
}

/** Touch sizes in screen pixels. */
private class DragSizes(val grab: Float, val slop: Float, val rotateGap: Float, val handlePad: Float)

private fun beginDrag(
    vm: PdfEditorViewModel,
    layout: PageLayout,
    m: ViewMap,
    startPage: Pt,
    start: Offset,
    sizes: DragSizes,
    view: IntSize,
): DragOp {
    val geo = m.geo
    val slop = m.pxToPt(sizes.slop)
    val tool = vm.tool

    fun panOrSwipe(allowSwipe: Boolean): DragOp {
        val x0 = layout.zoom.panX
        val y0 = layout.zoom.panY
        val swipe = allowSwipe && layout.zoom.zoom <= 1.02f
        var lastDx = 0f
        return DragOp(
            move = { _, screen ->
                lastDx = screen.x - start.x
                if (!swipe) {
                    layout.zoom.panX = x0 + screen.x - start.x
                    layout.zoom.panY = y0 + screen.y - start.y
                    layout.clampPan()
                }
            },
            end = {
                if (swipe && abs(lastDx) > view.width * 0.18f) {
                    layout.zoom.reset()
                    vm.goToPage(vm.pageIndex + if (lastDx < 0) 1 else -1)
                }
            },
        )
    }

    /** Draw a new object while dragging and hand it over on release when it is big enough. */
    fun create(
        build: (Pt) -> EditObject,
        bigEnough: (EditObject) -> Boolean,
        finish: (EditObject) -> EditObject = { it },
        deliver: (EditObject) -> Unit = vm::add,
    ): DragOp {
        val id = newObjectId()
        return DragOp(
            move = { p, _ -> vm.showPreview(build(p).copy(id = id)) },
            end = {
                val o = vm.preview
                vm.cancelPreview()
                if (o != null && bigEnough(o)) deliver(finish(o))
            },
        )
    }

    return when (tool) {
        Tool.SELECT -> {
            val selected = vm.selected
            val gap = m.pxToPt(sizes.rotateGap)
            val handle = selected?.let { ObjectOps.handleAt(it, startPage, m.pxToPt(sizes.grab), gap, m.pxToPt(sizes.handlePad)) }
            if (selected != null && handle != null) {
                // the grabbed point (corner, side or end) moves exactly as far as the finger, so it never jumps
                val grabbed = ObjectOps.handlePoint(selected, handle, gap, if (handle == Handle.ROTATE) m.pxToPt(sizes.handlePad) else 0f)
                DragOp(
                    move = { p, _ ->
                        val target = grabbed + (p - startPage)
                        vm.showPreview(
                            when (handle) {
                                Handle.ROTATE -> ObjectOps.rotateTo(selected, target)
                                Handle.START, Handle.END -> ObjectOps.moveEnd(selected, handle, target)
                                else -> ObjectOps.resize(selected, handle, target)
                            },
                        )
                    },
                    end = { vm.commitPreview() },
                )
            } else {
                val hit = selected?.takeIf { ObjectOps.hits(it, startPage, slop) } ?: ObjectOps.topmostAt(vm.visibleObjects(), startPage, slop)
                if (hit != null) {
                    vm.select(hit.id)
                    DragOp(
                        move = { p, _ -> vm.showPreview(ObjectOps.clampInside(ObjectOps.move(hit, p.x - startPage.x, p.y - startPage.y), geo.pageBox)) },
                        end = { vm.commitPreview() },
                    )
                } else {
                    panOrSwipe(allowSwipe = true)
                }
            }
        }
        Tool.DRAW -> {
            val points = mutableListOf(startPage)
            val style = vm.style
            val id = newObjectId()
            DragOp(
                move = { p, _ ->
                    if (points.last().dist(p) >= layout.map().pxToPt(2.5f)) points.add(p)
                    vm.showPreview(ObjectOps.ink(points.toList(), style.penColor, style.penWidth).copy(id = id))
                },
                end = {
                    val o = vm.preview
                    vm.cancelPreview()
                    if (o != null) vm.add(o)
                },
            )
        }
        Tool.HIGHLIGHT, Tool.UNDERLINE, Tool.STRIKEOUT, Tool.WHITEOUT -> {
            val kind = tool.kind!!
            create(
                build = { p -> vm.upright(geo, ObjectOps.area(kind, startPage, p, vm.style.colorFor(kind))) },
                bigEnough = { it.box.width >= 4f || it.box.height >= 4f },
                finish = { o -> if (kind == Kind.WHITEOUT) o else withMinimumHeight(o, 11f) },
            )
        }
        Tool.RECT, Tool.ELLIPSE -> {
            val style = vm.style
            create(
                build = { p -> vm.upright(geo, ObjectOps.shape(tool.kind!!, startPage, p, style.shapeColor, style.shapeFill, style.shapeWidth)) },
                bigEnough = { it.box.width >= 6f && it.box.height >= 6f },
            )
        }
        Tool.LINE, Tool.ARROW -> {
            val style = vm.style
            create(
                build = { p -> ObjectOps.shape(tool.kind!!, startPage, p, style.shapeColor, null, style.shapeWidth) },
                bigEnough = { it.points.first().let { s -> s.first().dist(s.last()) >= 8f } },
            )
        }
        Tool.LINK -> create(
            build = { p -> vm.upright(geo, ObjectOps.area(Kind.LINK, startPage, p, vm.style.colorFor(Kind.LINK))) },
            bigEnough = { it.box.width >= 8f || it.box.height >= 8f },
            finish = { o -> withMinimumHeight(o, 11f) },
            deliver = vm::requestLink,
        )
        Tool.REDACT -> create(
            build = { p -> vm.upright(geo, ObjectOps.area(Kind.REDACT, startPage, p, vm.style.colorFor(Kind.REDACT))) },
            bigEnough = { it.box.width >= 4f || it.box.height >= 4f },
            finish = { o -> withMinimumHeight(o, 9f) },
        )
        Tool.TEXT, Tool.NOTE, Tool.EDIT -> panOrSwipe(allowSwipe = false)
    }
}

/** A marker dragged along one line of text is often only a few points tall: give it a comfortable height. */
private fun withMinimumHeight(o: EditObject, min: Float): EditObject =
    if (o.box.height >= min) o else o.copy(box = Box.around(o.box.center, max(o.box.width, 4f), min))

private fun tap(
    vm: PdfEditorViewModel,
    layout: PageLayout,
    at: Offset,
    slopPx: Float,
    taps: TapMemory,
    onNewText: (Pt) -> Unit,
    onNewNote: (Pt) -> Unit,
    onEditObject: (EditObject) -> Unit,
) {
    val m = layout.map()
    val p = m.fromScreen(Pt(at.x, at.y))
    val onPage = m.geo.pageBox.inflate(2f).contains(p)
    val hit = ObjectOps.topmostAt(vm.visibleObjects(), p, m.pxToPt(slopPx))
    val now = SystemClock.uptimeMillis()
    val doubleTap = hit != null && taps.id == hit.id && now - taps.time < 400
    taps.id = hit?.id
    taps.time = now
    when (vm.tool) {
        Tool.SELECT -> {
            val field = if (hit == null) vm.fieldAt(p) else null
            if (field != null) {
                vm.select(null)
                vm.tapField(field.first, field.second)
            } else {
                vm.select(hit?.id)
                if (doubleTap && (hit.kind == Kind.TEXT || hit.kind == Kind.NOTE || hit.kind == Kind.LINK)) onEditObject(hit)
            }
        }
        Tool.EDIT -> if (hit != null) {
            vm.selectTool(Tool.SELECT)
            vm.select(hit.id)
        } else if (onPage) {
            vm.editContentAt(p)
        }
        Tool.TEXT -> if (hit?.kind == Kind.TEXT) onEditObject(hit) else if (onPage) onNewText(p)
        Tool.NOTE -> if (hit?.kind == Kind.NOTE) onEditObject(hit) else if (onPage) onNewNote(p)
        Tool.DRAW -> if (onPage) vm.add(ObjectOps.ink(listOf(p), vm.style.penColor, vm.style.penWidth))
        else -> if (hit != null) {
            vm.selectTool(Tool.SELECT)
            vm.select(hit.id)
        }
    }
}
