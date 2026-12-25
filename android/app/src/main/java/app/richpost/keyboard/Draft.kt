package app.richpost.keyboard

import android.graphics.Color
import android.graphics.Typeface
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.BackgroundColorSpan
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
import android.text.style.StrikethroughSpan
import android.text.style.StyleSpan
import android.text.style.TypefaceSpan
import android.text.style.UnderlineSpan
import org.json.JSONArray
import org.json.JSONObject

class Mark(val kind: String, var s: Int, var e: Int, val v: String = "")

/**
 * Rich-черновик внутри клавиатуры: текст + разметка (жирный, курсив, подчёркивание, зачёркнутый,
 * спойлер, код, ссылка, премиум-эмодзи). Смещения в UTF-16 — так же считает Telegram,
 * поэтому на сервер уходит ровно то, что здесь.
 */
class Draft {
    val sb = StringBuilder()
    val marks = ArrayList<Mark>()
    var cursor = 0
    var anchor = -1          // начало выделения, -1 — выделения нет
    private val typing = HashSet<String>()

    private class Snap(val text: String, val marks: List<Mark>, val cursor: Int)
    private val undoStack = ArrayList<Snap>()
    private val redoStack = ArrayList<Snap>()

    val length: Int get() = sb.length
    val isEmpty: Boolean get() = sb.isEmpty()
    val hasSelection: Boolean get() = anchor >= 0 && anchor != cursor
    val selStart: Int get() = if (hasSelection) minOf(anchor, cursor) else cursor
    val selEnd: Int get() = if (hasSelection) maxOf(anchor, cursor) else cursor

    private fun snap(): Snap = Snap(sb.toString(), marks.map { Mark(it.kind, it.s, it.e, it.v) }, cursor)

    private fun restore(s: Snap) {
        sb.setLength(0); sb.append(s.text)
        marks.clear(); marks.addAll(s.marks.map { Mark(it.kind, it.s, it.e, it.v) })
        cursor = s.cursor.coerceIn(0, sb.length); anchor = -1
        refreshTyping()
    }

    private fun checkpoint() {
        undoStack.add(snap())
        if (undoStack.size > 80) undoStack.removeAt(0)
        redoStack.clear()
    }

    fun undo(): Boolean {
        if (undoStack.isEmpty()) return false
        redoStack.add(snap()); restore(undoStack.removeAt(undoStack.size - 1)); return true
    }

    fun redo(): Boolean {
        if (redoStack.isEmpty()) return false
        undoStack.add(snap()); restore(redoStack.removeAt(redoStack.size - 1)); return true
    }

    fun clear() {
        checkpoint(); sb.setLength(0); marks.clear(); cursor = 0; anchor = -1; typing.clear()
    }

    // ───────── курсор и выделение ─────────

    fun placeCursor(pos: Int) { cursor = pos.coerceIn(0, sb.length); anchor = -1; refreshTyping() }

    fun select(from: Int, to: Int) {
        anchor = from.coerceIn(0, sb.length); cursor = to.coerceIn(0, sb.length)
        if (anchor == cursor) anchor = -1
        refreshTyping()
    }

    fun selectAll() { select(0, sb.length) }

    fun moveCursor(delta: Int) {
        var p = cursor + delta
        p = p.coerceIn(0, sb.length)
        if (delta < 0 && p > 0 && p < sb.length && Character.isLowSurrogate(sb[p])) p--
        if (delta > 0 && p < sb.length && Character.isLowSurrogate(sb[p])) p++
        placeCursor(p)
    }

    fun selectedText(): String = if (hasSelection) sb.substring(selStart, selEnd) else ""

    private fun refreshTyping() {
        typing.clear()
        if (hasSelection) return
        for (m in marks) if (m.kind != "e" && m.kind != "a" && m.s < cursor && m.e >= cursor) typing.add(m.kind)
    }

    fun isActive(kind: String): Boolean {
        if (hasSelection) {
            val a = selStart; val b = selEnd
            return marks.any { it.kind == kind && it.s <= a && it.e >= b }
        }
        return typing.contains(kind)
    }

    // ───────── правки ─────────

    private fun shiftMarks(at: Int, n: Int) {
        for (m in marks) {
            if (m.s >= at) { m.s += n; m.e += n }
            else if (m.e > at) m.e += n
        }
    }

    private fun cut(kind: String, a: Int, b: Int) {
        val add = ArrayList<Mark>()
        val it = marks.iterator()
        while (it.hasNext()) {
            val m = it.next()
            if (m.kind != kind || m.e <= a || m.s >= b) continue
            if (m.s < a && m.e > b) { add.add(Mark(m.kind, b, m.e, m.v)); m.e = a }
            else if (m.s < a) m.e = a
            else if (m.e > b) m.s = b
            else it.remove()
        }
        marks.addAll(add)
    }

    private fun normalize(kind: String) {
        val list = marks.filter { it.kind == kind && it.kind != "e" }.sortedBy { it.s }
        var prev: Mark? = null
        for (m in list) {
            val p = prev
            if (p != null && m.s <= p.e && m.v == p.v) { p.e = maxOf(p.e, m.e); marks.remove(m) } else prev = m
        }
    }

    private fun applyRange(kind: String, a: Int, b: Int, on: Boolean, v: String = "") {
        if (b <= a) return
        cut(kind, a, b)
        if (on) { marks.add(Mark(kind, a, b, v)); normalize(kind) }
    }

    private fun deleteRaw(a: Int, b: Int) {
        if (b <= a) return
        sb.delete(a, b)
        val n = b - a
        val it = marks.iterator()
        while (it.hasNext()) {
            val m = it.next()
            fun adj(x: Int) = if (x <= a) x else if (x >= b) x - n else a
            m.s = adj(m.s); m.e = adj(m.e)
            if (m.e <= m.s) it.remove()
        }
    }

    fun insert(text: String) {
        if (text.isEmpty()) return
        checkpoint()
        if (hasSelection) { val a = selStart; deleteRaw(a, selEnd); cursor = a; anchor = -1 }
        val p = cursor
        sb.insert(p, text)
        shiftMarks(p, text.length)
        for (kind in listOf("b", "i", "u", "s", "sp", "c")) {
            val want = typing.contains(kind)
            val has = marks.any { it.kind == kind && it.s <= p && it.e >= p + text.length }
            if (want != has) applyRange(kind, p, p + text.length, want)
        }
        cursor = p + text.length
        // ссылки и эмодзи на вставленный текст не распространяются
        for (m in marks) if ((m.kind == "a" || m.kind == "e") && m.s < p && m.e > p) {
            // вставка внутрь ссылки: оставляем ссылку на всём, кроме эмодзи
            if (m.kind == "e") { m.e = p }
        }
    }

    fun insertEmoji(id: String, glyph: String) {
        checkpoint()
        if (hasSelection) { val a = selStart; deleteRaw(a, selEnd); cursor = a; anchor = -1 }
        val p = cursor
        sb.insert(p, glyph)
        shiftMarks(p, glyph.length)
        for (kind in listOf("b", "i", "u", "s", "sp", "c")) cut(kind, p, p + glyph.length)
        marks.add(Mark("e", p, p + glyph.length, id))
        cursor = p + glyph.length
    }

    /** Вставка текста вместе с разметкой (из буфера обмена): стили и премиум-эмодзи сохраняются. */
    fun insertRich(text: String, ms: List<Mark>) {
        if (text.isEmpty()) return
        checkpoint()
        if (hasSelection) { val a = selStart; deleteRaw(a, selEnd); cursor = a; anchor = -1 }
        val p = cursor
        sb.insert(p, text)
        shiftMarks(p, text.length)
        for (kind in listOf("b", "i", "u", "s", "sp", "c", "a")) cut(kind, p, p + text.length)
        for (m in ms) if (m.e > m.s && m.e <= text.length) marks.add(Mark(m.kind, m.s + p, m.e + p, m.v))
        for (kind in listOf("b", "i", "u", "s", "sp", "c")) normalize(kind)
        cursor = p + text.length
        refreshTyping()
    }

    /** Вставка без учёта «набираемого» стиля (для префиксов блоков). */
    private fun insertPlain(p: Int, text: String) {
        sb.insert(p, text)
        for (m in marks) {
            if (m.s >= p) { m.s += text.length; m.e += text.length }
            else if (m.e > p) m.e += text.length
        }
        if (cursor >= p) cursor += text.length
        if (anchor >= p) anchor += text.length
    }

    fun backspace() {
        if (hasSelection) { checkpoint(); val a = selStart; deleteRaw(a, selEnd); cursor = a; anchor = -1; refreshTyping(); return }
        if (cursor == 0) return
        checkpoint()
        val emoji = marks.firstOrNull { it.kind == "e" && it.e == cursor }
        var from = cursor - 1
        if (emoji != null) from = emoji.s
        else if (from > 0 && Character.isLowSurrogate(sb[from])) from--
        deleteRaw(from, cursor)
        cursor = from
        refreshTyping()
    }

    fun toggle(kind: String) {
        if (hasSelection) {
            checkpoint()
            applyRange(kind, selStart, selEnd, !isActive(kind))
        } else {
            if (!typing.add(kind)) typing.remove(kind)
        }
    }

    fun setLink(url: String): Boolean {
        if (!hasSelection) return false
        checkpoint()
        applyRange("a", selStart, selEnd, true, url)
        return true
    }

    /** Замена выделенного текста той же длины (смена регистра): разметка остаётся, выделение тоже. */
    fun replaceSelectionText(next: String) {
        if (!hasSelection || next.length != selEnd - selStart) return
        checkpoint()
        sb.replace(selStart, selEnd, next)
    }

    fun removeLink() { if (hasSelection) { checkpoint(); applyRange("a", selStart, selEnd, false) } }

    // ───────── блоки (по строкам) ─────────

    private fun lineStart(p: Int): Int { var i = p; while (i > 0 && sb[i - 1] != '\n') i--; return i }

    /** Переключает префикс строки: «# », «> », «- », «1. ». */
    fun toggleLinePrefix(prefix: String) {
        checkpoint()
        val ls = lineStart(cursor)
        val others = listOf("### ", "## ", "# ", "> ", "- ", "1. ")
        for (o in others) {
            if (sb.startsWith(o, ls)) {
                deleteRaw(ls, ls + o.length)
                if (cursor > ls) cursor = maxOf(ls, cursor - o.length)
                anchor = -1
                if (o == prefix) return
                break
            }
        }
        insertPlain(ls, prefix)
        anchor = -1
    }

    fun insertDivider() {
        checkpoint()
        val prefix = if (cursor > 0 && sb[cursor - 1] != '\n') "\n" else ""
        insertPlain(cursor, prefix + "---\n")
    }

    // ───────── импорт Markdown из поля Telegram ─────────

    fun importMarkdown(src: String) {
        checkpoint()
        sb.setLength(0); marks.clear(); anchor = -1
        val tokens = listOf("**" to "b", "__" to "i", "~~" to "s", "||" to "sp", "`" to "c")
        val open = HashMap<String, Int>()
        var i = 0
        while (i < src.length) {
            var hit = false
            for ((tok, kind) in tokens) {
                if (src.startsWith(tok, i)) {
                    val st = open[kind]
                    if (st != null) { if (sb.length > st) marks.add(Mark(kind, st, sb.length)); open.remove(kind) }
                    else if (src.indexOf(tok, i + tok.length) > 0) open[kind] = sb.length
                    else sb.append(tok)
                    i += tok.length; hit = true; break
                }
            }
            if (!hit) { sb.append(src[i]); i++ }
        }
        cursor = sb.length
        refreshTyping()
    }

    // ───────── вывод ─────────

    fun toSpannable(accent: Int, emojiBg: Boolean = true): SpannableStringBuilder {
        val out = SpannableStringBuilder(sb.toString())
        for (m in marks) {
            val s = m.s.coerceIn(0, out.length); val e = m.e.coerceIn(0, out.length)
            if (e <= s) continue
            val f = Spanned.SPAN_EXCLUSIVE_EXCLUSIVE
            when (m.kind) {
                "b" -> out.setSpan(StyleSpan(Typeface.BOLD), s, e, f)
                "i" -> out.setSpan(StyleSpan(Typeface.ITALIC), s, e, f)
                "u" -> out.setSpan(UnderlineSpan(), s, e, f)
                "s" -> out.setSpan(StrikethroughSpan(), s, e, f)
                "sp" -> out.setSpan(BackgroundColorSpan(Color.argb(110, 140, 140, 150)), s, e, f)
                "c" -> { out.setSpan(TypefaceSpan("monospace"), s, e, f); out.setSpan(BackgroundColorSpan(Color.argb(60, 128, 128, 128)), s, e, f) }
                "a" -> { out.setSpan(ForegroundColorSpan(accent), s, e, f); out.setSpan(UnderlineSpan(), s, e, f) }
                "e" -> if (emojiBg) out.setSpan(BackgroundColorSpan(Color.argb(70, Color.red(accent), Color.green(accent), Color.blue(accent))), s, e, f)
            }
        }
        // служебные префиксы блоков чуть приглушаем
        var pos = 0
        for (line in sb.split("\n")) {
            for (pre in listOf("### ", "## ", "# ", "> ", "- ", "1. ")) {
                if (line.startsWith(pre)) {
                    out.setSpan(ForegroundColorSpan(accent), pos, pos + pre.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                    if (pre.startsWith("#")) out.setSpan(RelativeSizeSpan(1.15f), pos + pre.length, pos + line.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                    break
                }
            }
            pos += line.length + 1
        }
        return out
    }

    fun toJson(): JSONObject {
        val arr = JSONArray()
        for (m in marks.sortedBy { it.s }) {
            val o = JSONObject()
            o.put("k", m.kind); o.put("s", m.s); o.put("e", m.e)
            if (m.v.isNotEmpty()) o.put("v", m.v)
            arr.put(o)
        }
        return JSONObject().put("text", sb.toString()).put("marks", arr)
    }

    /** Простейший HTML для буфера обмена («копировать с форматом»). */
    fun toClipboardHtml(): String {
        val t = sb.toString()
        val esc = { x: String -> x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>") }
        val tags = mapOf("b" to "b", "i" to "i", "u" to "u", "s" to "s", "c" to "code", "sp" to "span")
        val points = sortedSetOf(0, t.length)
        for (m in marks) { points.add(m.s.coerceIn(0, t.length)); points.add(m.e.coerceIn(0, t.length)) }
        val out = StringBuilder()
        val list = points.toList()
        for (k in 0 until list.size - 1) {
            val a = list[k]; val b = list[k + 1]
            val act = marks.filter { it.s <= a && it.e >= b }
            var seg = esc(t.substring(a, b))
            for (m in act) seg = when (m.kind) {
                "a" -> "<a href=\"${m.v}\">$seg</a>"
                "e" -> seg
                else -> "<${tags[m.kind]}>$seg</${tags[m.kind]}>"
            }
            out.append(seg)
        }
        return out.toString()
    }
}
