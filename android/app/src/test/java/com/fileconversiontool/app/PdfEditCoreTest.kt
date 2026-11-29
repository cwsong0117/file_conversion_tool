package com.fileconversiontool.app

import com.fileconversiontool.app.pdfedit.Box
import com.fileconversiontool.app.pdfedit.EditObject
import com.fileconversiontool.app.pdfedit.EditorModel
import com.fileconversiontool.app.pdfedit.FontFamily
import com.fileconversiontool.app.pdfedit.Handle
import com.fileconversiontool.app.pdfedit.Kind
import com.fileconversiontool.app.pdfedit.ObjectOps
import com.fileconversiontool.app.pdfedit.PageGeometry
import com.fileconversiontool.app.pdfedit.Pt
import com.fileconversiontool.app.pdfedit.ViewMap
import com.fileconversiontool.app.pdfedit.newObjectId
import com.fileconversiontool.app.pdfedit.rotateAround
import com.fileconversiontool.app.pdfedit.strokeBounds
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The coordinate maths, hit testing, manipulation, undo/redo and JSON of the PDF editor (no Android needed). */
class PdfEditCoreTest {
    private fun near(expected: Pt, actual: Pt, eps: Float = 0.01f) {
        assertEquals("x", expected.x, actual.x, eps)
        assertEquals("y", expected.y, actual.y, eps)
    }

    private fun box(kind: Kind, x0: Float, y0: Float, x1: Float, y1: Float, rotation: Float = 0f) =
        EditObject(newObjectId(), kind, Box(x0, y0, x1, y1), rotation = rotation)

    // ------------------------------------------------------------------ page geometry
    @Test
    fun displayMappingRoundTripsAndPlacesCornersLikeAPdfViewer() {
        val w = 600f
        val h = 800f
        for (rot in intArrayOf(0, 90, 180, 270)) {
            val g = PageGeometry(0f, 0f, w, h, rot)
            for (p in listOf(Pt(0f, 0f), Pt(w, 0f), Pt(w, h), Pt(12.5f, 700.25f))) near(p, g.fromDisplay(g.toDisplay(p)))
        }
        // rotated clockwise by 90: the unrotated top-left corner is shown at the top-right, the bottom-left at the top-left
        val g90 = PageGeometry(0f, 0f, w, h, 90)
        near(Pt(h, 0f), g90.toDisplay(Pt(0f, 0f)))
        near(Pt(0f, 0f), g90.toDisplay(Pt(0f, h)))
        near(Pt(h, w), g90.toDisplay(Pt(w, 0f)))
        assertEquals(h, g90.displayWidth, 0f)
        val g180 = PageGeometry(0f, 0f, w, h, 180)
        near(Pt(w, h), g180.toDisplay(Pt(0f, 0f)))
        val g270 = PageGeometry(0f, 0f, w, h, 270)
        near(Pt(0f, w), g270.toDisplay(Pt(0f, 0f)))
    }

    @Test
    fun viewMapRoundTripsAtAnyZoom() {
        for (rot in intArrayOf(0, 90, 180, 270)) {
            val map = ViewMap(PageGeometry(0f, 0f, 595.276f, 841.89f, rot), 2.37f, 31f, -17f)
            val p = Pt(123.4f, 567.8f)
            near(p, map.fromScreen(map.toScreen(p)), 0.001f)
        }
        val map = ViewMap(PageGeometry(0f, 0f, 100f, 200f, 0), 2f, 10f, 20f)
        near(Pt(10f + 2f * 30f, 20f + 2f * 40f), map.toScreen(Pt(30f, 40f)))
        assertEquals(5f, map.pxToPt(10f), 0f)
    }

    @Test
    fun rotateAroundTurnsClockwiseOnScreen() {
        near(Pt(0f, 10f), rotateAround(Pt(10f, 0f), Pt(0f, 0f), 90f))
        near(Pt(-10f, 0f), rotateAround(Pt(10f, 0f), Pt(0f, 0f), 180f))
        near(Pt(5f, 5f), rotateAround(Pt(5f, 5f), Pt(5f, 5f), 33f))
    }

    // ------------------------------------------------------------------ hit testing
    @Test
    fun rotatedBoxesAreHitWhereTheyAreDrawn() {
        // 100 x 40 box, turned 90 degrees around its centre (150, 120): now 40 wide and 100 tall
        val o = box(Kind.RECT, 100f, 100f, 200f, 140f, rotation = 90f)
        assertTrue(ObjectOps.hits(o, Pt(150f, 75f), 0f))
        assertTrue(ObjectOps.hits(o, Pt(150f, 165f), 0f))
        assertFalse(ObjectOps.hits(o, Pt(195f, 120f), 0f))
        assertFalse(ObjectOps.hits(o, Pt(105f, 120f), 0f))
        assertTrue("the finger slop widens the target", ObjectOps.hits(o, Pt(175f, 120f), 8f))
    }

    @Test
    fun strokesAreHitNearTheLineOnly() {
        val line = ObjectOps.shape(Kind.LINE, Pt(0f, 0f), Pt(100f, 0f), 0xFF000000.toInt(), null, 2f)
        assertTrue(ObjectOps.hits(line, Pt(50f, 3f), 4f))
        assertFalse(ObjectOps.hits(line, Pt(50f, 20f), 4f))
        assertTrue("beyond the end points", ObjectOps.hits(line, Pt(103f, 0f), 4f))
        assertFalse(ObjectOps.hits(line, Pt(120f, 0f), 4f))
    }

    @Test
    fun theTopmostObjectWins() {
        val back = box(Kind.RECT, 0f, 0f, 100f, 100f)
        val front = box(Kind.RECT, 50f, 50f, 150f, 150f)
        assertEquals(front.id, ObjectOps.topmostAt(listOf(back, front), Pt(75f, 75f), 0f)?.id)
        assertEquals(back.id, ObjectOps.topmostAt(listOf(back, front), Pt(10f, 10f), 0f)?.id)
        assertNull(ObjectOps.topmostAt(listOf(back, front), Pt(400f, 400f), 0f))
    }

    @Test
    fun handlesSitOnTheRotatedCornersAndFindableByTouch() {
        val o = box(Kind.IMAGE, 100f, 100f, 200f, 160f, rotation = 90f)
        // centre (150,130); the unrotated top-left (100,100) turned 90 degrees clockwise lands at (180, 80)
        near(Pt(180f, 80f), ObjectOps.handlePoint(o, Handle.TL, 20f))
        assertEquals(Handle.TL, ObjectOps.handleAt(o, Pt(181f, 81f), 10f, 20f))
        assertEquals(Handle.ROTATE, ObjectOps.handleAt(o, ObjectOps.handlePoint(o, Handle.ROTATE, 20f), 10f, 20f))
        assertNull(ObjectOps.handleAt(o, Pt(150f, 130f), 10f, 20f))
        assertTrue(ObjectOps.handlesOf(ObjectOps.ink(listOf(Pt(0f, 0f), Pt(5f, 5f)), 0, 2f)).isEmpty())
    }

    @Test
    fun textBoxesAreResizedByTheirSidesAndHandlesSitOutsideTheBox() {
        val text = box(Kind.TEXT, 100f, 100f, 250f, 120f)
        assertEquals(listOf(Handle.LEFT, Handle.RIGHT, Handle.ROTATE), ObjectOps.handlesOf(text))
        near(Pt(257f, 110f), ObjectOps.handlePoint(text, Handle.RIGHT, 20f, 7f)) // 7 pt outside the box
        near(Pt(93f, 110f), ObjectOps.handlePoint(text, Handle.LEFT, 20f, 7f))
        for (rot in floatArrayOf(0f, 90f, 137f)) {
            val t = text.copy(rotation = rot)
            val leftBefore = ObjectOps.handlePoint(t, Handle.LEFT, 0f)
            val target = ObjectOps.handlePoint(t, Handle.RIGHT, 0f) + (rotateAround(Pt(40f, 0f), Pt(0f, 0f), rot))
            val wider = ObjectOps.resize(t, Handle.RIGHT, target)
            near(leftBefore, ObjectOps.handlePoint(wider, Handle.LEFT, 0f), 0.05f)
            assertEquals(190f, wider.box.width, 0.05f)
            assertEquals(20f, wider.box.height, 0.05f)
        }
        // dragging a side past the other one stops at the minimum width
        val narrow = ObjectOps.resize(text, Handle.RIGHT, Pt(20f, 110f))
        assertEquals(ObjectOps.MIN_SIZE, narrow.box.width, 0.01f)
        assertEquals(100f, narrow.box.x0, 0.01f)
    }

    // ------------------------------------------------------------------ manipulation
    @Test
    fun resizingKeepsTheOppositeCornerFixedEvenWhenRotated() {
        for (rot in floatArrayOf(0f, 30f, 90f, 200f)) {
            val o = box(Kind.RECT, 100f, 100f, 220f, 180f, rotation = rot)
            val anchorBefore = ObjectOps.handlePoint(o, Handle.TL, 20f)
            val dragTo = ObjectOps.handlePoint(o, Handle.BR, 20f) + Pt(30f, 25f)
            val r = ObjectOps.resize(o, Handle.BR, dragTo)
            near(anchorBefore, ObjectOps.handlePoint(r, Handle.TL, 20f), 0.05f)
            near(dragTo, ObjectOps.handlePoint(r, Handle.BR, 20f), 0.05f)
            assertEquals(rot, r.rotation, 0f)
        }
    }

    @Test
    fun picturesKeepTheirProportionsAndTextOnlyChangesWidth() {
        val pic = box(Kind.IMAGE, 100f, 100f, 200f, 150f).copy(imageKey = "k")
        val grown = ObjectOps.resize(pic, Handle.BR, Pt(300f, 400f))
        assertEquals(pic.box.width / pic.box.height, grown.box.width / grown.box.height, 0.001f)
        assertEquals(100f, grown.box.x0, 0.01f)
        val text = box(Kind.TEXT, 50f, 50f, 150f, 80f)
        val wider = ObjectOps.resize(text, Handle.TR, Pt(260f, 500f))
        assertEquals(210f, wider.box.width, 0.01f)
        assertEquals("the height follows the text, not the finger", text.box.height, wider.box.height, 0.01f)
    }

    @Test
    fun boxesCannotCollapseToNothing() {
        val o = box(Kind.RECT, 100f, 100f, 200f, 200f)
        val r = ObjectOps.resize(o, Handle.BR, Pt(90f, 90f))
        assertTrue(r.box.width >= ObjectOps.MIN_SIZE - 0.01f && r.box.height >= ObjectOps.MIN_SIZE - 0.01f)
    }

    @Test
    fun rotatingFollowsTheFingerAndSnapsToRightAngles() {
        val o = box(Kind.RECT, 100f, 100f, 200f, 200f) // centre (150,150)
        assertEquals(0f, ObjectOps.rotateTo(o, Pt(150f, 20f)).rotation, 0.01f)       // straight above = upright
        assertEquals(90f, ObjectOps.rotateTo(o, Pt(300f, 150f)).rotation, 0.01f)      // to the right = a quarter turn
        assertEquals(180f, ObjectOps.rotateTo(o, Pt(150f, 400f)).rotation, 0.01f)
        assertEquals(270f, ObjectOps.rotateTo(o, Pt(0f, 150f)).rotation, 0.01f)
        assertEquals(45f, ObjectOps.rotateTo(o, Pt(250f, 50f)).rotation, 0.01f)       // diagonal, no snapping
    }

    @Test
    fun movingMovesStrokePointsToo() {
        val ink = ObjectOps.ink(listOf(Pt(10f, 10f), Pt(20f, 30f)), 0xFF112233.toInt(), 4f)
        val moved = ObjectOps.move(ink, 5f, -3f)
        near(Pt(15f, 7f), moved.points[0][0])
        near(Pt(25f, 27f), moved.points[0][1])
        assertEquals(ink.box.translate(5f, -3f), moved.box)
    }

    @Test
    fun lineEndsCanBeDraggedIndependently() {
        val line = ObjectOps.shape(Kind.ARROW, Pt(10f, 10f), Pt(110f, 10f), 0, null, 2f)
        val r = ObjectOps.moveEnd(line, Handle.END, Pt(110f, 60f))
        near(Pt(10f, 10f), r.points[0][0])
        near(Pt(110f, 60f), r.points[0][1])
        assertEquals(60f + 1f, r.box.y1, 0.001f) // bounds include half the line width
        assertEquals(strokeBounds(r.points, 2f), r.box)
        assertEquals("a thicker line grows the bounds by half its width", 7f, ObjectOps.withStrokeWidth(r, 6f).box.x0, 0.001f)
    }

    @Test
    fun objectsAreKeptOnThePage() {
        val page = Box(0f, 0f, 600f, 800f)
        val off = box(Kind.RECT, 900f, 100f, 1000f, 160f)
        val back = ObjectOps.clampInside(off, page)
        assertTrue(back.box.x0 < 600f)
        val fine = box(Kind.RECT, 100f, 100f, 200f, 160f)
        assertEquals(fine, ObjectOps.clampInside(fine, page))
    }

    // ------------------------------------------------------------------ undo / redo
    @Test
    fun undoAndRedoStepThroughEveryChange() {
        val m = EditorModel(3)
        val a = box(Kind.RECT, 0f, 0f, 10f, 10f)
        val b = box(Kind.ELLIPSE, 20f, 20f, 40f, 40f)
        assertFalse(m.canUndo)
        m.add(0, a)
        m.add(0, b)
        m.replace(0, a.copy(color = 0xFFFF0000.toInt()))
        m.remove(0, b.id)
        assertEquals(listOf(a.copy(color = 0xFFFF0000.toInt())), m.state.page(0))
        assertTrue(m.undo()) // the removal
        assertEquals(2, m.state.page(0).size)
        assertTrue(m.undo()) // the colour change
        assertEquals(a, m.find(0, a.id))
        assertTrue(m.canRedo)
        assertTrue(m.redo())
        assertNotEquals(a, m.find(0, a.id))
        m.add(1, box(Kind.RECT, 1f, 1f, 5f, 5f)) // a new edit clears the redo history
        assertFalse(m.canRedo)
        while (m.undo()) Unit
        assertTrue(m.state.isEmpty)
        assertFalse(m.undo())
    }

    @Test
    fun dirtyFlagFollowsTheSavedState() {
        val m = EditorModel(1)
        assertFalse(m.isDirty)
        m.add(0, box(Kind.RECT, 0f, 0f, 10f, 10f))
        assertTrue(m.isDirty)
        m.markSaved()
        assertFalse(m.isDirty)
        m.undo()
        assertTrue("undoing past the saved state is a change again", m.isDirty)
        m.redo()
        assertFalse(m.isDirty)
        assertFalse("an unchanged commit is not a step", m.commit(m.state))
    }

    @Test
    fun arrangingChangesTheZOrder() {
        val m = EditorModel(1)
        val a = box(Kind.RECT, 0f, 0f, 10f, 10f)
        val b = box(Kind.RECT, 0f, 0f, 10f, 10f)
        val c = box(Kind.RECT, 0f, 0f, 10f, 10f)
        listOf(a, b, c).forEach { m.add(0, it) }
        m.arrange(0, a.id, toFront = true)
        assertEquals(listOf(b.id, c.id, a.id), m.state.page(0).map { it.id })
        m.arrange(0, c.id, toFront = false)
        assertEquals(listOf(c.id, b.id, a.id), m.state.page(0).map { it.id })
    }

    @Test
    fun undoHistoryIsBounded() {
        val m = EditorModel(1, maxUndo = 5)
        repeat(20) { m.add(0, box(Kind.RECT, 0f, 0f, it + 1f, 10f)) }
        var steps = 0
        while (m.undo()) steps++
        assertEquals(5, steps)
    }

    // ------------------------------------------------------------------ JSON (autosave / drafts)
    @Test
    fun objectsSurviveJson() {
        val originals = listOf(
            EditObject(newObjectId(), Kind.TEXT, Box(10f, 20f, 210f, 60f), rotation = 12.5f, opacity = 0.8f, color = 0xFF3366CC.toInt(),
                text = "Hello 안녕\nsecond line", font = FontFamily.SERIF, fontSize = 22f, bold = true, italic = true, underline = true, align = 1),
            EditObject(newObjectId(), Kind.RECT, Box(1f, 2f, 3f, 4f), fill = 0x55FFEE00, strokeWidth = 3.5f),
            ObjectOps.ink(listOf(Pt(1f, 2f), Pt(3.5f, 4.25f), Pt(8f, 1f)), 0xFF0000FF.toInt(), 3f),
            ObjectOps.shape(Kind.ARROW, Pt(0f, 0f), Pt(50f, 50f), 0xFFFF0000.toInt(), null, 2f),
            EditObject(newObjectId(), Kind.IMAGE, Box(0f, 0f, 100f, 50f), imageKey = "abc123", keepAspect = false),
        )
        for (o in originals) {
            val back = EditObject.fromJson(JSONObject(o.toJson().toString()))
            assertEquals(o, back)
        }
        assertNotNull(EditObject.fromJson(JSONObject("""{"id":"x","kind":"RECT","box":[0,0,1,1]}""")))
    }

    @Test
    fun strokeBoundsIncludeTheLineWidth() {
        val b = strokeBounds(listOf(listOf(Pt(10f, 20f), Pt(30f, 5f))), 4f)
        assertEquals(Box(8f, 3f, 32f, 22f), b)
    }
}
