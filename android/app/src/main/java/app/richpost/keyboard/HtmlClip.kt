package app.richpost.keyboard

/**
 * Разбор HTML из буфера обмена в текст + метки клавиатуры.
 * Telegram для Android кладёт в буфер при копировании HTML вида
 *   <animated-emoji data-document-id="ID">🙂</animated-emoji>, <spoiler>, <b>, <i>, <u>, <s>, <code>, <pre>,
 *   <blockquote>, <a href>, <br>
 * (исходники: AndroidUtilities.addToClipboard и CustomHtml.toHtml). Остальной HTML (из браузера и т.п.)
 * разбирается как обычный: абзацы, списки, заголовки.
 */
object HtmlClip {
    class Result(val text: String, val marks: List<Mark>)

    private val tagRe = Regex("<!--.*?-->|<(/?)([a-zA-Z][a-zA-Z0-9:-]*)((?:\\s[^<>]*?)?)\\s*(/?)>", RegexOption.DOT_MATCHES_ALL)
    private val attrRe = Regex("([a-zA-Z_:][-a-zA-Z0-9_:.]*)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'>]+))")
    private val entityRe = Regex("&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z]+);")
    private val emojiHref = Regex("^tg://emoji\\?id=(\\d+)")
    private val okLink = Regex("^(https?://|tg://|mailto:).+", RegexOption.IGNORE_CASE)

    private val kindOf = mapOf(
        "b" to "b", "strong" to "b", "i" to "i", "em" to "i", "u" to "u", "ins" to "u",
        "s" to "s", "strike" to "s", "del" to "s", "code" to "c", "tt" to "c", "kbd" to "c", "samp" to "c",
        "spoiler" to "sp", "tg-spoiler" to "sp", "a" to "a", "animated-emoji" to "e", "tg-emoji" to "e"
    )
    private val voidTags = setOf("br", "hr", "img", "meta", "link", "input", "wbr")

    private fun decode(s: String): String {
        if (s.indexOf('&') < 0) return s
        return entityRe.replace(s) { m ->
            val g = m.groupValues[1]
            when {
                g.startsWith("#x") -> g.substring(2).toIntOrNull(16)?.let { String(Character.toChars(it)) } ?: m.value
                g.startsWith("#") -> g.substring(1).toIntOrNull()?.let { String(Character.toChars(it)) } ?: m.value
                else -> when (g) {
                    "amp" -> "&"; "lt" -> "<"; "gt" -> ">"; "quot" -> "\""; "apos" -> "'"; "nbsp" -> " "
                    else -> m.value
                }
            }
        }
    }

    private fun attrs(s: String): Map<String, String> {
        val out = HashMap<String, String>()
        for (m in attrRe.findAll(s)) out[m.groupValues[1].lowercase()] = decode(m.groupValues[2].ifEmpty { m.groupValues[3].ifEmpty { m.groupValues[4] } })
        return out
    }

    private class Open(val tag: String, val kind: String?, val start: Int, val v: String)

    fun parse(html: String): Result {
        val sb = StringBuilder()
        val marks = ArrayList<Mark>()
        val stack = ArrayList<Open>()
        val lists = ArrayList<IntArray>()   // [0 = ul / 1 = ol, счётчик]
        var pre = 0
        var quote = 0
        var skip = 0
        var afterBlock = false   // сразу после закрытия блока <br> не нужен: перенос уже есть

        fun newline() { sb.append('\n'); if (quote > 0) sb.append("> ") }
        fun lineStart() { if (sb.isNotEmpty() && sb[sb.length - 1] != '\n') sb.append('\n') }

        fun addText(raw: String) {
            if (skip > 0 || raw.isEmpty()) return
            val t = decode(raw)
            if (pre > 0) {
                for (ch in t) if (ch == '\n') newline() else if (ch != '\r') sb.append(ch)
                return
            }
            val collapsed = t.replace(Regex("[ \\t\\r\\n]+"), " ")
            val atStart = sb.isEmpty() || sb[sb.length - 1] == '\n' || sb[sb.length - 1] == ' ' ||
                (quote > 0 && sb.length >= 2 && sb.substring(sb.length - 2) == "> ")
            sb.append(if (atStart && collapsed.startsWith(" ")) collapsed.substring(1) else collapsed)
        }

        fun closeOpen(o: Open) {
            if (o.kind != null && sb.length > o.start) marks.add(Mark(o.kind, o.start, sb.length, o.v))
        }

        var pos = 0
        for (m in tagRe.findAll(html)) {
            val gap = html.substring(pos, m.range.first)
            if (gap.isNotEmpty()) afterBlock = false
            addText(gap)
            pos = m.range.last + 1
            if (m.value.startsWith("<!--")) continue
            val closing = m.groupValues[1] == "/"
            val tag = m.groupValues[2].lowercase()
            val a = if (closing) emptyMap() else attrs(m.groupValues[3])
            val selfClose = m.groupValues[4] == "/" || tag in voidTags

            if (tag == "script" || tag == "style" || tag == "head" || tag == "title") { if (!selfClose) skip += if (closing) -1 else 1; if (skip < 0) skip = 0; continue }
            if (skip > 0) continue

            if (!closing) {
                val wasAfter = afterBlock
                afterBlock = false
                when (tag) {
                    "br" -> { if (!wasAfter) newline(); continue }
                    "hr" -> { lineStart(); sb.append("---"); lineStart(); continue }
                    "p", "div", "section", "article", "tr", "details", "summary" -> lineStart()
                    "h1", "h2", "h3", "h4", "h5", "h6" -> { lineStart(); sb.append("#".repeat(minOf(3, tag[1] - '0'))).append(' ') }
                    "ul" -> { lineStart(); lists.add(intArrayOf(0, 0)) }
                    "ol" -> { lineStart(); lists.add(intArrayOf(1, 0)) }
                    "li" -> {
                        lineStart()
                        val l = lists.lastOrNull()
                        if (l != null && l[0] == 1) { l[1]++; sb.append(l[1]).append(". ") } else sb.append("- ")
                    }
                    "blockquote" -> { lineStart(); quote++; sb.append("> ") }
                    "pre" -> { lineStart(); pre++ }
                }
                if (selfClose) continue
                var kind: String? = if (tag == "pre") "c" else kindOf[tag]
                var v = ""
                when (tag) {
                    "a" -> {
                        val href = a["href"] ?: ""
                        val em = emojiHref.find(href)
                        if (em != null) { kind = "e"; v = em.groupValues[1] }
                        else if (okLink.matches(href)) v = href else kind = null
                    }
                    "animated-emoji", "tg-emoji" -> {
                        v = (a["data-document-id"] ?: a["document-id"] ?: a["emoji-id"] ?: a["data-emoji-id"] ?: "").trim()
                        if (!v.all { it.isDigit() } || v.isEmpty()) kind = null
                    }
                }
                stack.add(Open(tag, kind, sb.length, v))
            } else {
                val idx = stack.indexOfLast { it.tag == tag }
                if (idx >= 0) {
                    while (stack.size > idx) closeOpen(stack.removeAt(stack.size - 1))
                }
                afterBlock = false
                when (tag) {
                    "p", "div", "section", "article", "tr", "details", "summary", "h1", "h2", "h3", "h4", "h5", "h6", "li" -> { lineStart(); afterBlock = true }
                    "ul", "ol" -> { if (lists.isNotEmpty()) lists.removeAt(lists.size - 1); lineStart(); afterBlock = true }
                    "blockquote" -> { if (quote > 0) quote--; lineStart(); afterBlock = true }
                    "pre" -> { if (pre > 0) pre--; lineStart(); afterBlock = true }
                }
            }
        }
        addText(html.substring(pos))
        while (stack.isNotEmpty()) closeOpen(stack.removeAt(stack.size - 1))

        val text = sb.toString().trimEnd()
        val clipped = marks.mapNotNull {
            val e = minOf(it.e, text.length)
            if (e > it.s) Mark(it.kind, it.s, e, it.v) else null
        }
        return Result(text, clipped)
    }
}
