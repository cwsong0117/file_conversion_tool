package com.fileconversiontool.app.pdfedit

import android.net.Uri
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.pinch
import androidx.compose.ui.test.swipe
import androidx.compose.ui.test.swipeLeft
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.math.min

/** Real touch gestures on the editor's page view (adb cannot do two fingers, the Compose test clock can). */
@RunWith(AndroidJUnit4::class)
class PageGestureTest {
    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val files = mutableListOf<File>()

    @After
    fun cleanUp() {
        files.forEach { it.delete() }
    }

    private val zoom = ZoomState()

    private fun openEditor(): PdfEditorViewModel {
        val activity = rule.activity
        PDFBoxResourceLoader.init(activity.applicationContext)
        val file = File(activity.cacheDir, "gestures.pdf").also { files += it }
        PDDocument().use { doc ->
            repeat(2) { doc.addPage(PDPage(PDRectangle.A4)) }
            doc.save(file)
        }
        lateinit var vm: PdfEditorViewModel
        rule.runOnUiThread {
            vm = PdfEditorViewModel(activity.application)
            vm.open(Uri.fromFile(file))
        }
        rule.waitUntil(15_000) { vm.document != null || vm.loadError != null }
        assertNotNull("the test PDF opens: ${vm.loadError}", vm.document)
        rule.setContent { PageCanvas(vm, zoom, Modifier.fillMaxSize(), {}, {}, {}) }
        rule.waitForIdle()
        return vm
    }

    private val page get() = rule.onNodeWithContentDescription("Page 1")

    @Test
    fun pinchingZoomsInAndPanningDoesNotTurnThePage() {
        val vm = openEditor()
        page.performTouchInput {
            pinch(
                start0 = center + Offset(-60f, 0f), end0 = center + Offset(-260f, 0f),
                start1 = center + Offset(60f, 0f), end1 = center + Offset(260f, 0f),
            )
        }
        rule.waitForIdle()
        assertTrue("zoomed in, zoom is ${zoom.zoom}", zoom.zoom > 2.5f)
        val panBefore = zoom.panX
        page.performTouchInput { swipeLeft() }
        rule.waitForIdle()
        assertEquals("while zoomed, dragging pans instead of turning the page", 0, vm.pageIndex)
        assertTrue("the view moved left: $panBefore -> ${zoom.panX}", zoom.panX < panBefore - 50f)
    }

    @Test
    fun aSwipeAtFitSizeTurnsThePage() {
        val vm = openEditor()
        page.performTouchInput { swipeLeft() }
        rule.waitForIdle()
        assertEquals(1, vm.pageIndex)
    }

    @Test
    fun draggingAnObjectMovesItByTheDraggedDistance() {
        val vm = openEditor()
        val geo = vm.geometry!!
        // a box in the middle of the page, so it is under the middle of the view
        val box = Box.around(Pt(geo.width / 2f, geo.height / 2f), 120f, 80f)
        rule.runOnUiThread { vm.add(EditObject(newObjectId(), Kind.RECT, box, fill = 0x55FF0000)) }
        rule.waitForIdle()
        var viewWidth = 0
        var viewHeight = 0
        var density = 1f
        page.performTouchInput {
            viewWidth = width
            viewHeight = height
            density = this.density
            swipe(start = center, end = center + Offset(150f, 90f), durationMillis = 600)
        }
        rule.waitForIdle()
        val pad = 12f * density
        val scale = min((viewWidth - 2 * pad) / geo.displayWidth, (viewHeight - 2 * pad) / geo.displayHeight)
        val moved = vm.state.page(0).single().box
        assertEquals("moved right", box.center.x + 150f / scale, moved.center.x, 2f)
        assertEquals("moved down", box.center.y + 90f / scale, moved.center.y, 2f)
        assertTrue("undo is available", vm.canUndo)
    }

    @Test
    fun drawingEndsWhereTheFingerLifts() {
        val vm = openEditor()
        rule.runOnUiThread { vm.selectTool(Tool.DRAW) }
        var end = Offset.Zero
        var start = Offset.Zero
        page.performTouchInput {
            start = center + Offset(-200f, 0f)
            end = center + Offset(200f, 0f)
            swipe(start = start, end = end, durationMillis = 100)
        }
        rule.waitForIdle()
        val stroke = vm.state.page(0).single().points.single()
        val widthPt = stroke.last().x - stroke.first().x
        assertTrue("a stroke was drawn: ${stroke.size} points", stroke.size >= 2)
        // the whole 400 px drag is in the stroke, also its last part
        var viewWidth = 0
        var viewHeight = 0
        var density = 1f
        page.performTouchInput {
            viewWidth = width
            viewHeight = height
            density = this.density
        }
        val geo = vm.geometry!!
        val pad = 12f * density
        val scale = min((viewWidth - 2 * pad) / geo.displayWidth, (viewHeight - 2 * pad) / geo.displayHeight)
        assertEquals(400f / scale, widthPt, 2f)
    }
}
