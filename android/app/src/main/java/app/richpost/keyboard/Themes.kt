package app.richpost.keyboard

import android.graphics.Color

class KbTheme(val bg: Int, val key: Int, val special: Int, val text: Int, val accent: Int, val hint: Int) {
    val pressed: Int get() = blend(key, accent, 0.45f)
    val isLight: Boolean get() = (Color.red(bg) + Color.green(bg) + Color.blue(bg)) > 382
}

fun blend(a: Int, b: Int, t: Float): Int {
    val r = (Color.red(a) * (1 - t) + Color.red(b) * t).toInt()
    val g = (Color.green(a) * (1 - t) + Color.green(b) * t).toInt()
    val bl = (Color.blue(a) * (1 - t) + Color.blue(b) * t).toInt()
    return Color.rgb(r, g, bl)
}

object Themes {
    private fun c(s: String) = Color.parseColor(s)

    /** id -> (название, тема) */
    val presets: LinkedHashMap<String, Pair<String, KbTheme>> = linkedMapOf(
        "dark" to Pair("Тёмная", KbTheme(c("#17181C"), c("#2B2D34"), c("#202228"), c("#FFFFFF"), c("#4D7CF6"), c("#8B8D94"))),
        "amoled" to Pair("AMOLED", KbTheme(c("#000000"), c("#1A1A1A"), c("#0D0D0D"), c("#FFFFFF"), c("#4D7CF6"), c("#7A7A7A"))),
        "light" to Pair("Светлая", KbTheme(c("#E8EAEE"), c("#FFFFFF"), c("#CDD1D8"), c("#16181D"), c("#3A6EF0"), c("#7C8087"))),
        "blue" to Pair("Синяя", KbTheme(c("#0E1B33"), c("#1B3158"), c("#13264A"), c("#EAF2FF"), c("#5AA2FF"), c("#8FA8CC"))),
        "rose" to Pair("Розовая", KbTheme(c("#2A1620"), c("#4A2536"), c("#3A1D2B"), c("#FFE9F1"), c("#FF6FA3"), c("#C595A8"))),
        "green" to Pair("Зелёная", KbTheme(c("#10211A"), c("#1F3B2E"), c("#173026"), c("#E7FFF2"), c("#38D68A"), c("#86B39D")))
    )

    fun custom() = KbTheme(Prefs.cBg, Prefs.cKey, Prefs.cSpecial, Prefs.cText, Prefs.cAccent, Prefs.cHint)

    fun current(): KbTheme = if (Prefs.theme == "custom") custom() else (presets[Prefs.theme] ?: presets["dark"]!!).second
}
