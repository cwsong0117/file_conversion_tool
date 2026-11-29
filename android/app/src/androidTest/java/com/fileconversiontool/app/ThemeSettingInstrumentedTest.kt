package com.fileconversiontool.app

import android.content.Context
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.fileconversiontool.app.core.SettingsStore
import com.fileconversiontool.app.core.ThemeChoice
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ThemeSettingInstrumentedTest {
    private val context: Context get() = InstrumentationRegistry.getInstrumentation().targetContext
    private lateinit var before: com.fileconversiontool.app.core.AppSettings

    @Before
    fun remember() {
        before = SettingsStore.load(context)
    }

    @After
    fun restore() {
        SettingsStore.save(context, before)
    }

    @Test
    fun eachChoiceIsSavedAndReadBack() {
        for (choice in ThemeChoice.ALL) {
            SettingsStore.save(context, before.copy(theme = choice))
            assertEquals(choice, SettingsStore.load(context).theme)
        }
    }

    @Test
    fun anUnknownSavedValueFallsBackToSystem() {
        context.getSharedPreferences("settings", Context.MODE_PRIVATE).edit().putString("theme", "purple").commit()
        assertEquals(ThemeChoice.SYSTEM, SettingsStore.load(context).theme)
    }
}
