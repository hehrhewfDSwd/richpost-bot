package app.richpost.keyboard

import org.json.JSONArray
import org.json.JSONObject
import java.security.SecureRandom

/**
 * Библиотека из Telegram: сообщения с премиум-эмодзи и форматированием, которые вы отправили боту.
 * Системный буфер Android не переносит id премиум-эмодзи, поэтому они приходят через бота
 * (подключение: настройки клавиатуры, блок «Библиотека из Telegram»).
 */
object Library {
    class Item(val id: Long, val text: String, val marks: List<Mark>)

    fun token(): String {
        var t = Prefs.deviceToken
        if (t.length < 16) {
            val b = ByteArray(16)
            SecureRandom().nextBytes(b)
            t = b.joinToString("") { "%02x".format(it) }
            Prefs.deviceToken = t
        }
        return t
    }

    fun linkUrl(): String = "https://t.me/" + Prefs.botUsername + "?start=kb_" + token()

    fun items(): List<Item> {
        val out = ArrayList<Item>()
        try {
            val a = JSONArray(Prefs.library)
            for (i in 0 until a.length()) {
                val o = a.getJSONObject(i)
                val ms = ArrayList<Mark>()
                val ma = o.optJSONArray("marks")
                if (ma != null) for (k in 0 until ma.length()) {
                    val m = ma.getJSONObject(k)
                    ms.add(Mark(m.getString("k"), m.getInt("s"), m.getInt("e"), m.optString("v")))
                }
                out.add(Item(o.getLong("id"), o.getString("text"), ms))
            }
        } catch (_: Throwable) {
        }
        return out
    }

    /** Уникальные премиум-эмодзи из сохранённых сообщений: пары (id, символ-заменитель), новые первыми. */
    fun emoji(): List<Pair<String, String>> {
        val seen = LinkedHashMap<String, String>()
        for (it in items()) for (m in it.marks) {
            if (m.kind != "e" || seen.containsKey(m.v)) continue
            val s = m.s.coerceIn(0, it.text.length)
            val e = m.e.coerceIn(0, it.text.length)
            seen[m.v] = if (e > s) it.text.substring(s, e) else "🙂"
        }
        return seen.map { Pair(it.key, it.value) }
    }

    fun sync(cb: (Boolean, String?) -> Unit) {
        Api.getJson("/api/kb/library?token=" + token()) { j, err ->
            if (j == null) { cb(false, err); return@getJson }
            Prefs.libLinked = j.optBoolean("linked", false)
            Prefs.library = (j.optJSONArray("items") ?: JSONArray()).toString()
            cb(true, null)
        }
    }

    fun delete(id: Long, cb: () -> Unit) {
        Api.postJson("/api/kb/library_delete", JSONObject().put("token", token()).put("id", id)) { _, _ ->
            Prefs.library = try {
                val a = JSONArray(Prefs.library)
                val b = JSONArray()
                for (i in 0 until a.length()) if (a.getJSONObject(i).getLong("id") != id) b.put(a.getJSONObject(i))
                b.toString()
            } catch (_: Throwable) { Prefs.library }
            cb()
        }
    }
}
