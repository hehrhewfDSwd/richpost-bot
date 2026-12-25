package app.richpost.keyboard

/** Стили, которые работают везде (даже без поддержки разметки): красивые Unicode-буквы и комбинируемые линии. */
object UnicodeStyles {
    private fun mapLatin(s: String, upper: Int, lower: Int, digit: Int?): String {
        val sb = StringBuilder()
        for (ch in s) when {
            ch in 'A'..'Z' -> sb.appendCodePoint(upper + (ch - 'A'))
            ch in 'a'..'z' -> sb.appendCodePoint(lower + (ch - 'a'))
            ch in '0'..'9' && digit != null -> sb.appendCodePoint(digit + (ch - '0'))
            else -> sb.append(ch)
        }
        return sb.toString()
    }

    private fun combine(s: String, mark: Char): String {
        val sb = StringBuilder()
        for (ch in s) { sb.append(ch); if (!ch.isWhitespace() && ch != '\n') sb.append(mark) }
        return sb.toString()
    }

    val styles: List<Pair<String, (String) -> String>> = listOf(
        "𝗕 Жирный" to { s -> mapLatin(s, 0x1D5D4, 0x1D5EE, 0x1D7EC) },
        "𝘐 Курсив" to { s -> mapLatin(s, 0x1D608, 0x1D622, null) },
        "𝙄 Жирный курсив" to { s -> mapLatin(s, 0x1D63C, 0x1D656, 0x1D7EC) },
        "𝙼 Моно" to { s -> mapLatin(s, 0x1D670, 0x1D68A, 0x1D7F6) },
        "Ⓑ Круги" to { s -> mapLatin(s, 0x24B6, 0x24D0, null) },
        "U̲ Подчёркнутый" to { s -> combine(s, '\u0332') },
        "S̶ Зачёркнутый" to { s -> combine(s, '\u0336') }
    )
}
