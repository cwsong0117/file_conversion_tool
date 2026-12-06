package com.fileconversiontool.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import androidx.activity.ComponentActivity
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.fileconversiontool.app.core.AppSettings
import com.fileconversiontool.app.core.SavedFile
import com.fileconversiontool.app.core.SettingsStore
import com.fileconversiontool.app.ui.IdCardScreen
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** ID card copy with "Save as: Separate": the front and the back each become their own JPG picture. */
@RunWith(AndroidJUnit4::class)
class IdCardSaveInstrumentedTest {
    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val ctx get() = rule.activity.applicationContext
    private lateinit var before: AppSettings
    private lateinit var vm: AppViewModel

    @Before
    fun setUp() {
        before = SettingsStore.load(ctx)
        rule.runOnUiThread { vm = AppViewModel(rule.activity.application) }
    }

    @After
    fun tearDown() {
        val saved = vm.idSaved
        rule.runOnUiThread { saved.forEach(vm::forgetRecent) }
        saved.forEach { runCatching { ctx.contentResolver.delete(it.uri, null, null) } }
        SettingsStore.save(ctx, before)
    }

    /** A straightened card, bluish white so a red watermark stands out on it. */
    private fun card(w: Int, h: Int) = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.rgb(236, 240, 248)) }

    private fun decode(file: SavedFile): Bitmap = ctx.contentResolver.openInputStream(file.uri)!!.use { BitmapFactory.decodeStream(it) }

    /** Share of the pixels tinted red: only the watermark can do that (the card is bluish white, its corners white). */
    private fun redShare(b: Bitmap): Float {
        val px = IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }
        return px.count { Color.red(it) - Color.blue(it) > 20 }.toFloat() / px.size
    }

    @Test
    fun separatePicturesSaveEachSideAsItsOwnJpg() {
        rule.runOnUiThread {
            vm.updateSettings(
                vm.settings.copy(idOutput = "separate", wmEnabled = true, wmText = "For verification only", wmDate = false, wmStrength = "normal", wmColor = "red"),
            )
            vm.front.card = card(1011, 638)
            vm.back.card = card(900, 568)   // another size, so the two pictures can be told apart
            vm.saveIdCard()
        }
        rule.waitUntil(20_000) { !vm.idBusy && vm.idSaved.isNotEmpty() }
        val files = vm.idSaved
        assertEquals(2, files.size)
        assertTrue(files[0].name, Regex("""ID card copy \d{4}-\d\d-\d\d \d\d\.\d\d - front( \(\d+\))?\.jpg""").matches(files[0].name))
        assertTrue(files[1].name, Regex("""ID card copy \d{4}-\d\d-\d\d \d\d\.\d\d - back( \(\d+\))?\.jpg""").matches(files[1].name))
        assertTrue(files.all { it.mime == "image/jpeg" })
        val front = decode(files[0])
        val back = decode(files[1])
        assertEquals("the front picture is just the front of the card, no page", 1011 to 638, front.width to front.height)
        assertEquals("the back picture is just the back", 900 to 568, back.width to back.height)
        for ((name, picture) in listOf("front" to front, "back" to back)) {
            val share = redShare(picture)
            assertTrue("the watermark is on the $name too, share was $share", share > 0.01f)
        }
        assertEquals("both are in Recent files", files.toSet(), vm.recents.take(2).toSet())
    }

    @Test
    fun theScreenOffersSeparatePicturesAndListsBothFiles() {
        var opened: SavedFile? = null
        var shared: List<SavedFile>? = null
        rule.runOnUiThread {
            vm.updateSettings(vm.settings.copy(idOutput = "pdf", wmEnabled = false))
            vm.front.card = card(1011, 638)
            vm.back.card = card(1011, 638)
            vm.refreshIdPreview()
        }
        rule.setContent {
            MaterialTheme {
                IdCardScreen(
                    vm, onBack = {}, onScanBoth = {}, onScanSide = {}, onPickPhoto = {}, onEditCorners = {},
                    onOpen = { opened = it }, onShare = { shared = it },
                )
            }
        }
        rule.waitUntil(5_000) { vm.idPreview.size == 1 }   // the page with both sides
        rule.onNodeWithText("Save page as PDF").assertExists()

        rule.onNodeWithText("Separate").performScrollTo().performClick()
        assertEquals("separate", vm.settings.idOutput)
        assertEquals("the choice is kept for next time", "separate", SettingsStore.load(ctx).idOutput)
        rule.onNodeWithText("Card size").assertDoesNotExist()   // there is no page, so no page options
        rule.waitUntil(5_000) { vm.idPreview.size == 2 }   // each picture on its own
        rule.onAllNodesWithContentDescription("Preview of a saved picture").assertCountEquals(2)

        rule.onNodeWithText("Save 2 pictures").performClick()
        rule.waitUntil(20_000) { vm.idSaved.size == 2 }
        rule.onAllNodesWithText("Open").assertCountEquals(2)
        rule.onAllNodesWithText("Open")[1].performScrollTo().performClick()
        assertEquals(vm.idSaved[1], opened)
        rule.onNodeWithText("Share").performScrollTo().performClick()
        assertEquals(vm.idSaved, shared)
    }
}
