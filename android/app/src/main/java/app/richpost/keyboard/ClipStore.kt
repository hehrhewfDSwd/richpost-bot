package app.richpost.keyboard

import org.json.JSONArray
import org.json.JSONObject

/** История буфера обмена и закреплённые фразы. Хранится локально, лимит 40 записей. */
object ClipStore {
    class Item(val text: String, var pinned: Boolean, val ts: Long, val marksJson: String = "") {
        fun marks(): List<Mark> = ClipParser.fromJson(marksJson)
    }

    private const val LIMIT = 40

    fun load(): MutableList<Item> {
        val out = ArrayList<Item>()
        try {
            val a = JSONArray(Prefs.clips)
            for (i in 0 until a.length()) {
                val o = a.getJSONObject(i)
                out.add(Item(o.getString("t"), o.optBoolean("p"), o.optLong("ts"), o.optString("m")))
            }
        } catch (_: Throwable) {
        }
        return out
    }

    private fun save(list: List<Item>) {
        val a = JSONArray()
        for (it in list) a.put(JSONObject().put("t", it.text).put("p", it.pinned).put("ts", it.ts).put("m", it.marksJson))
        Prefs.clips = a.toString()
    }

    fun add(text: String, marksJson: String = "") {
        val t = text.trim()
        if (t.isEmpty() || t.length > 5000) return
        val list = load()
        val old = list.firstOrNull { it.text == t }
        if (old != null) list.remove(old)
        list.add(0, Item(t, old?.pinned ?: false, System.currentTimeMillis(), if (t == text) marksJson else ""))
        while (list.size > LIMIT) {
            val idx = list.indexOfLast { !it.pinned }
            if (idx < 0) break
            list.removeAt(idx)
        }
        save(list)
    }

    fun togglePin(text: String) {
        val list = load()
        list.firstOrNull { it.text == text }?.let { it.pinned = !it.pinned }
        list.sortByDescending { it.pinned }
        save(list)
    }

    fun remove(text: String) { save(load().filter { it.text != text }) }

    /** Удаляет из истории записи с этим текстом (например, токен бота, который только что вставили). */
    fun removeContaining(part: String) { if (part.isNotEmpty()) save(load().filter { !it.text.contains(part) }) }

    fun clearUnpinned() { save(load().filter { it.pinned }) }
}

/** Быстрые фразы: сокращение -> текст. */
object Snippets {
    class S(val abbr: String, val text: String)

    fun load(): MutableList<S> {
        val out = ArrayList<S>()
        try {
            val a = JSONArray(Prefs.snippets)
            for (i in 0 until a.length()) { val o = a.getJSONObject(i); out.add(S(o.getString("a"), o.getString("t"))) }
        } catch (_: Throwable) {
        }
        return out
    }

    fun save(list: List<S>) {
        val a = JSONArray()
        for (s in list) a.put(JSONObject().put("a", s.abbr).put("t", s.text))
        Prefs.snippets = a.toString()
    }

    fun find(abbr: String): String? = load().firstOrNull { it.abbr.equals(abbr, ignoreCase = true) && it.abbr.isNotEmpty() }?.text
}
