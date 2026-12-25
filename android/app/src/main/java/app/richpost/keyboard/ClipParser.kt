package app.richpost.keyboard

import android.content.ClipData
import android.content.Context
import android.graphics.Typeface
import android.text.Html
import android.text.Spanned
import android.text.style.StrikethroughSpan
import android.text.style.StyleSpan
import android.text.style.TypefaceSpan
import android.text.style.URLSpan
import android.text.style.UnderlineSpan
import org.json.JSONArray
import org.json.JSONObject

/**
 * Разбор системного буфера обмена: берём то, что приложение положило вместе с текстом
 * (жирный, курсив, ссылки, премиум-эмодзи в виде ссылок tg://emoji?id=… или тегов <tg-emoji>).
 * Что именно кладёт Telegram, зависит от его версии, поэтому в настройках есть диагностика буфера.
 */
object ClipParser {
    class Parsed(val text: String, val marks: List<Mark>, val diag: String)

    private val emojiLink = Regex("tg://emoji\\?id=(\\d+)")
    private val emojiTag = Regex("<tg-emoji\\s+emoji-id=\"(\\d+)\"\\s*>(.*?)</tg-emoji>", RegexOption.DOT_MATCHES_ALL)
    private val okLink = Regex("^(https?://|tg://|mailto:).+", RegexOption.IGNORE_CASE)

    /** Android 13+ помечает скопированное из менеджеров паролей как чувствительное: такое не сохраняем и не показываем. */
    fun isSensitive(clip: ClipData?): Boolean {
        if (clip == null) return false
        return try {
            val m = clip.description.javaClass.getMethod("getExtras")
            val b = m.invoke(clip.description) as? android.os.PersistableBundle
            b?.getBoolean("android.content.extra.IS_SENSITIVE", false) == true
        } catch (_: Throwable) { false }
    }

    fun parse(ctx: Context, clip: ClipData?): Parsed? {
        if (clip == null || clip.itemCount == 0) return null
        val item = clip.getItemAt(0)
        val cs: CharSequence? = item.text
        val html: String? = item.htmlText
        val mimes = (0 until clip.description.mimeTypeCount).joinToString(",") { clip.description.getMimeType(it) }

        var text = ""
        val marks = ArrayList<Mark>()
        val unknown = LinkedHashMap<String, Int>()
        var source = "plain"

        // Telegram кладёт в буфер HTML (<animated-emoji data-document-id=…>, <b>, <spoiler> и т.д.): это главный источник
        if (html != null) {
            try {
                val r = HtmlClip.parse(html)
                if (r.text.isNotBlank()) { text = r.text; marks.addAll(r.marks); source = "html" }
            } catch (_: Throwable) {
            }
        }
        if (source == "plain") {
            if (cs is Spanned) {
                text = cs.toString()
                collect(cs, marks, unknown)
                if (marks.isNotEmpty()) source = "spans"
            } else if (cs != null) text = cs.toString()
        }

        if (text.isBlank()) return null
        val clipped = marks.mapNotNull {
            val s = it.s.coerceIn(0, text.length); val e = it.e.coerceIn(0, text.length)
            if (e > s) Mark(it.kind, s, e, it.v) else null
        }
        val emojiCount = clipped.count { it.kind == "e" }
        val diag = "тип: $mimes; источник форматирования: $source; html: ${if (html != null) "есть" else "нет"}; " +
            "метки: ${clipped.size} (премиум-эмодзи: $emojiCount)" +
            if (unknown.isNotEmpty()) "; прочие spans: " + unknown.entries.joinToString(",") { "${it.key}×${it.value}" } else ""
        return Parsed(text, clipped, diag)
    }

    private fun collect(sp: Spanned, out: MutableList<Mark>, unknown: MutableMap<String, Int>) {
        for (span in sp.getSpans(0, sp.length, Any::class.java)) {
            val s = sp.getSpanStart(span)
            val e = sp.getSpanEnd(span)
            if (e <= s) continue
            when (span) {
                is StyleSpan -> {
                    if (span.style and Typeface.BOLD != 0) out.add(Mark("b", s, e))
                    if (span.style and Typeface.ITALIC != 0) out.add(Mark("i", s, e))
                }
                is UnderlineSpan -> out.add(Mark("u", s, e))
                is StrikethroughSpan -> out.add(Mark("s", s, e))
                is TypefaceSpan -> if (span.family == "monospace") out.add(Mark("c", s, e))
                is URLSpan -> {
                    val u = span.url ?: ""
                    val m = emojiLink.find(u)
                    if (m != null) out.add(Mark("e", s, e, m.groupValues[1]))
                    else if (okLink.matches(u)) out.add(Mark("a", s, e, u))
                }
                else -> { val n = span.javaClass.simpleName; unknown[n] = (unknown[n] ?: 0) + 1 }
            }
        }
    }

    fun toJson(marks: List<Mark>): String {
        if (marks.isEmpty()) return ""
        val a = JSONArray()
        for (m in marks) a.put(JSONObject().put("k", m.kind).put("s", m.s).put("e", m.e).put("v", m.v))
        return a.toString()
    }

    fun fromJson(s: String): List<Mark> {
        if (s.isEmpty()) return emptyList()
        val out = ArrayList<Mark>()
        try {
            val a = JSONArray(s)
            for (i in 0 until a.length()) {
                val o = a.getJSONObject(i)
                out.add(Mark(o.getString("k"), o.getInt("s"), o.getInt("e"), o.optString("v")))
            }
        } catch (_: Throwable) {
        }
        return out
    }
}
