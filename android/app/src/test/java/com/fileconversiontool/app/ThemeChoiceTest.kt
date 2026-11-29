package com.fileconversiontool.app

import com.fileconversiontool.app.core.AppSettings
import com.fileconversiontool.app.core.ThemeChoice
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeChoiceTest {
    @Test
    fun systemFollowsThePhone() {
        assertTrue(ThemeChoice.isDark(ThemeChoice.SYSTEM, systemDark = true))
        assertFalse(ThemeChoice.isDark(ThemeChoice.SYSTEM, systemDark = false))
    }

    @Test
    fun lightAndDarkIgnoreThePhone() {
        for (phone in listOf(true, false)) {
            assertFalse(ThemeChoice.isDark(ThemeChoice.LIGHT, phone))
            assertTrue(ThemeChoice.isDark(ThemeChoice.DARK, phone))
        }
    }

    @Test
    fun theAppStartsOutFollowingThePhone() {
        assertEquals(ThemeChoice.SYSTEM, AppSettings().theme)
        assertEquals(listOf("system", "light", "dark"), ThemeChoice.ALL)
    }
}
