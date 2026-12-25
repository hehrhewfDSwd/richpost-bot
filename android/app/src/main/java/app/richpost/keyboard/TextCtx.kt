package app.richpost.keyboard

/** Разбор текста перед курсором: текущее слово, предыдущие слова, тема. Без Android, поэтому покрыто тестами. */
object TextCtx {
    class Ctx(val prev: String?, val prev2: String?, val words: List<String>, val sentenceStart: Boolean)

    private val wordRe = Regex("[\\p{L}'’]+")

    fun isWordChar(c: Char) = c.isLetter() || c == '\'' || c == '’'

    fun wordsIn(s: String): List<String> = wordRe.findAll(s).map { it.value.lowercase() }.toList()

    fun trailingWord(before: String): String {
        var i = before.length
        while (i > 0 && isWordChar(before[i - 1])) i--
        return before.substring(i)
    }

    /**
     * before — текст перед курсором, current — слово, которое сейчас набирается (может быть пустым).
     * Если current не является концом before (например, слово только что заменили автозаменой),
     * контекст считается по всему тексту, а не падает на неверной длине.
     */
    fun contextOf(before: String, current: String): Ctx {
        val cur = if (current.isNotEmpty() && before.endsWith(current)) current else ""
        val head = before.substring(0, before.length - cur.length)
        val done = wordsIn(head)
        val sentenceStart = head.trimEnd().let { it.isEmpty() || it.last() in ".!?\n" }
        val prev = if (sentenceStart) null else done.lastOrNull()?.takeIf { it.length >= 2 }
        val prev2 = if (sentenceStart) null else done.getOrNull(done.size - 2)?.takeIf { it.length >= 2 }
        return Ctx(prev, prev2, done.takeLast(8).filter { it.length >= 3 }, sentenceStart)
    }
}
