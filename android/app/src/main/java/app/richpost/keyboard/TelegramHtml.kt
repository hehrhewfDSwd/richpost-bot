package app.richpost.keyboard

/**
 * HTML для вставки в поле Telegram. Поле ввода Telegram при «Вставить» читает из буфера text/html
 * (EditTextCaption.onTextContextMenuItem, CopyUtilities.fromHTML), поэтому так можно вставить
 * форматирование и премиум-эмодзи сразу в сообщение: <animated-emoji data-document-id="…">.
 * Блоки из композера: «# » → жирная строка, «> » → цитата, «- » → «•», «---» → линия.
 */
object TelegramHtml {
    private fun esc(s: String) = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    private fun attr(s: String) = esc(s).replace("\"", "&quot;")

    private fun open(m: Mark): String = when (m.kind) {
        "b" -> "<b>"; "i" -> "<i>"; "u" -> "<u>"; "s" -> "<s>"; "sp" -> "<spoiler>"; "c" -> "<code>"
        "a" -> "<a href=\"" + attr(m.v) + "\">"
        "e" -> "<animated-emoji data-document-id=\"" + attr(m.v) + "\">"
        else -> ""
    }

    private fun close(m: Mark): String = when (m.kind) {
        "b" -> "</b>"; "i" -> "</i>"; "u" -> "</u>"; "s" -> "</s>"; "sp" -> "</spoiler>"; "c" -> "</code>"
        "a" -> "</a>"; "e" -> "</animated-emoji>"
        else -> ""
    }

    /** Одна строка (без префикса блока) с метками → HTML. */
    private fun inline(line: String, lineStart: Int, skip: Int, marks: List<Mark>): String {
        val content = line.substring(skip)
        val cs = lineStart + skip
        val ce = cs + content.length
        class L(val m: Mark, val s: Int, val e: Int, val idx: Int)
        val local = ArrayList<L>()
        for ((i, m) in marks.withIndex()) {
            val s = maxOf(m.s, cs)
            val e = minOf(m.e, ce)
            if (e > s && open(m).isNotEmpty()) local.add(L(m, s - cs, e - cs, i))
        }
        if (local.isEmpty()) return esc(content)
        val points = java.util.TreeSet<Int>()
        points.add(0); points.add(content.length)
        for (l in local) { points.add(l.s); points.add(l.e) }
        val pts = points.toList()
        val out = StringBuilder()
        val stack = ArrayList<L>()
        for (k in 0 until pts.size - 1) {
            val a = pts[k]
            val b = pts[k + 1]
            if (b <= a) continue
            val active = local.filter { it.s <= a && it.e >= b }.sortedWith(compareBy({ it.s }, { if (it.m.kind == "e") 1 else 0 }, { it.idx }))
            var keep = 0
            while (keep < stack.size && active.contains(stack[keep])) keep++
            while (stack.size > keep) out.append(close(stack.removeAt(stack.size - 1).m))
            for (l in active) if (!stack.contains(l)) { out.append(open(l.m)); stack.add(l) }
            out.append(esc(content.substring(a, b)))
        }
        while (stack.isNotEmpty()) out.append(close(stack.removeAt(stack.size - 1).m))
        return out.toString()
    }

    fun build(text: String, marks: List<Mark>): String {
        val lines = text.replace("\r\n", "\n").split("\n")
        val out = StringBuilder()
        var off = 0
        val quote = ArrayList<String>()
        fun flushQuote(more: Boolean) {
            if (quote.isEmpty()) return
            out.append("<blockquote>").append(quote.joinToString("<br>")).append("</blockquote>")
            if (more) out.append("<br>")
            quote.clear()
        }
        for ((i, ln) in lines.withIndex()) {
            val more = i < lines.size - 1
            if (ln.startsWith("> ")) {
                quote.add(inline(ln, off, 2, marks))
                off += ln.length + 1
                if (!more) flushQuote(false)
                continue
            }
            flushQuote(true)
            val h = Regex("^(#{1,3}) ").find(ln)
            val body = when {
                h != null -> "<b>" + inline(ln, off, h.value.length, marks) + "</b>"
                ln.startsWith("- ") -> "• " + inline(ln, off, 2, marks)
                ln.trim().matches(Regex("^(-{3,}|\\*{3,}|_{3,})$")) -> "――――――"
                else -> inline(ln, off, 0, marks)
            }
            out.append(body)
            if (more) out.append("<br>")
            off += ln.length + 1
        }
        return out.toString()
    }
}
