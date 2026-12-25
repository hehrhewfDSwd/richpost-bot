package app.richpost.keyboard

/** Служебные коды клавиш. Положительные числа — коды символов. */
object C {
    const val SHIFT = -1
    const val DEL = -2
    const val ENTER = -3
    const val SYM = -4
    const val LANG = -5
    const val ABC = -6
    const val SYM2 = -7
    const val EMOJI = -8
    const val SPACE = 32
}

class Key(
    val label: String,
    val code: Int,
    val weight: Float = 1f,
    val special: Boolean = false,
    val alts: List<String> = emptyList()
) {
    val isChar: Boolean get() = code > 0 && code != C.SPACE
}

class KRow(val keys: List<Key>, val fill: Boolean = false)

fun codePoints(s: String): List<String> {
    val out = ArrayList<String>()
    var i = 0
    while (i < s.length) {
        val cp = s.codePointAt(i)
        val n = Character.charCount(cp)
        out.add(s.substring(i, i + n))
        i += n
    }
    return out
}

object Layouts {
    private const val DIGITS = "1234567890"

    private val ruAlts = mapOf("е" to "ё", "ь" to "ъ", "х" to "ъ", "и" to "і", "г" to "ґ", "э" to "є")
    private val enAlts = mapOf(
        "e" to "èéêëēėę", "u" to "ùúûüū", "i" to "ìíîïī", "o" to "òóôöõøō", "a" to "àáâäãåā",
        "c" to "çćč", "n" to "ñń", "s" to "ßśš", "z" to "žźż", "y" to "ýÿ", "l" to "ł", "d" to "đ"
    )
    private val punctAlts = mapOf(
        "." to "…,?!:;", "," to "…", "-" to "–—•", "'" to "‘’‚", "\"" to "“”«»„", "$" to "€£¥₽",
        "!" to "¡", "?" to "¿", "(" to "<[{", ")" to ">]}", "/" to "\\|", "%" to "‰", "=" to "≠≈±"
    )

    private fun letters(s: String, digitFrom: Int, alts: Map<String, String>, useDigits: Boolean): List<Key> =
        codePoints(s).mapIndexed { i, ch ->
            val a = ArrayList<String>()
            if (useDigits && digitFrom >= 0 && i + digitFrom < DIGITS.length) a.add(DIGITS[i + digitFrom].toString())
            alts[ch]?.let { a.addAll(codePoints(it)) }
            Key(ch, ch.codePointAt(0), 1f, false, a)
        }

    private fun punct(s: String): List<Key> = codePoints(s).map { ch ->
        Key(ch, ch.codePointAt(0), 1f, false, punctAlts[ch]?.let { codePoints(it) } ?: emptyList())
    }

    private fun numberRow(): KRow = KRow(codePoints(DIGITS).map { Key(it, it.codePointAt(0)) })

    private fun bottom(abc: Boolean): KRow {
        val keys = ArrayList<Key>()
        if (abc) keys.add(Key("ABC", C.ABC, 1.3f, true)) else keys.add(Key("?123", C.SYM, 1.3f, true))
        keys.add(Key("🌐", C.LANG, 1f, true))
        keys.add(Key(",", ','.code, 0.9f, false, listOf("…")))
        keys.add(Key(" ", C.SPACE, 3.4f))
        keys.add(Key(".", '.'.code, 0.9f, false, codePoints("…,?!:;")))
        keys.add(Key("😊", C.EMOJI, 1f, true))
        keys.add(Key("↵", C.ENTER, 1.3f, true))
        return KRow(keys, true)
    }

    class Fmt(val id: String, val title: String, val rows: List<String>)

    val ruFormats = listOf(
        Fmt("jcuken", "ЙЦУКЕН", listOf("йцукенгшщзх", "фывапролджэ", "ячсмитьбю")),
        Fmt("alpha", "По алфавиту", listOf("абвгдежзийк", "лмнопрстуфх", "цчшщыьэюя"))
    )
    val enFormats = listOf(
        Fmt("qwerty", "QWERTY", listOf("qwertyuiop", "asdfghjkl", "zxcvbnm")),
        Fmt("qwertz", "QWERTZ", listOf("qwertzuiop", "asdfghjkl", "yxcvbnm")),
        Fmt("azerty", "AZERTY", listOf("azertyuiop", "qsdfghjklm", "wxcvbn")),
        Fmt("alpha", "По алфавиту", listOf("abcdefghij", "klmnopqrs", "tuvwxyz"))
    )

    private fun letterLayout(f: Fmt, alts: Map<String, String>, sw: Float): List<KRow> {
        val nr = Prefs.numberRow
        val rows = ArrayList<KRow>()
        if (nr) rows.add(numberRow())
        rows.add(KRow(letters(f.rows[0], 0, alts, !nr)))
        rows.add(KRow(letters(f.rows[1], -1, alts, false)))
        val r3 = ArrayList<Key>()
        r3.add(Key("⇧", C.SHIFT, sw, true))
        r3.addAll(letters(f.rows[2], -1, alts, false))
        r3.add(Key("⌫", C.DEL, sw, true))
        rows.add(KRow(r3))
        rows.add(bottom(false))
        return rows
    }

    fun ru(): List<KRow> = letterLayout(ruFormats.firstOrNull { it.id == Prefs.ruLayout } ?: ruFormats[0], ruAlts, 1.25f)

    fun en(): List<KRow> = letterLayout(enFormats.firstOrNull { it.id == Prefs.enLayout } ?: enFormats[0], enAlts, 1.5f)

    fun sym1(): List<KRow> {
        val r3 = ArrayList<Key>()
        r3.add(Key("=\\<", C.SYM2, 1.5f, true))
        r3.addAll(punct("*\"':;!?"))
        r3.add(Key("⌫", C.DEL, 1.5f, true))
        return listOf(KRow(punct(DIGITS)), KRow(punct("@#\$_&-+()/")), KRow(r3), bottom(true))
    }

    fun sym2(): List<KRow> {
        val r3 = ArrayList<Key>()
        r3.add(Key("?123", C.SYM, 1.5f, true))
        r3.addAll(punct("%©®™✓[]"))
        r3.add(Key("⌫", C.DEL, 1.5f, true))
        return listOf(KRow(punct("~`|•√π÷×¶∆")), KRow(punct("£¢€¥^°={}\\")), KRow(r3), bottom(true))
    }

    fun byId(id: String): List<KRow> = when (id) {
        "ru" -> ru()
        "en" -> en()
        "sym1" -> sym1()
        else -> sym2()
    }
}
