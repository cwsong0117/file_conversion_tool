package com.fileconversiontool.app.core

/** The Theme setting: follow the phone ("system"), or always light or dark. */
object ThemeChoice {
    const val SYSTEM = "system"
    const val LIGHT = "light"
    const val DARK = "dark"
    val ALL = listOf(SYSTEM, LIGHT, DARK)

    fun isDark(choice: String, systemDark: Boolean): Boolean = when (choice) {
        LIGHT -> false
        DARK -> true
        else -> systemDark
    }
}
