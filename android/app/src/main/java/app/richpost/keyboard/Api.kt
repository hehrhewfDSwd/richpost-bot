package app.richpost.keyboard

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.util.LruCache
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

/** Сеть: черновики rich-постов, паки премиум-эмодзи, превью. Все колбэки приходят в главном потоке. */
object Api {
    class EmojiItem(val id: String, val emoji: String, val thumb: String)
    class Pack(val name: String, val title: String, val items: List<EmojiItem>)

    private val main = Handler(Looper.getMainLooper())
    private val pool = Executors.newFixedThreadPool(3)
    private val thumbs = object : LruCache<String, Bitmap>(220) {}

    fun base(): String = Prefs.serverUrl.trim().trimEnd('/')

    fun humanError(code: String?): String = when (code) {
        "too_many_requests" -> "Слишком часто, подождите минуту"
        "pack_not_found" -> "Пак не найден. Проверьте ссылку"
        "not_an_emoji_pack" -> "Это не пак премиум-эмодзи"
        "bad_pack_link" -> "Это не ссылка на пак эмодзи (t.me/addemoji/…)"
        "empty_text" -> "Черновик пуст"
        "text_too_long" -> "Текст слишком длинный"
        "bad_bot_token" -> "Токен бота выглядит неверно. Он должен быть вида 123456789:AA…"
        "main_bot" -> "Это токен основного бота Rich Post. Нужен токен вашего собственного бота"
        "bot_check_failed" -> "Telegram не принял токен. Проверьте его в @BotFather"
        "no_public_url" -> "На сервере не настроен публичный адрес (PUBLIC_URL): вебхуки недоступны"
        "too_many_bots" -> "К одному устройству можно подключить не больше трёх ботов"
        "webhook_failed" -> "Не удалось включить приём обновлений для бота. Попробуйте позже"
        "network" -> "Нет связи с сервером. Проверьте интернет и адрес в настройках"
        else -> "Ошибка сервера ($code)"
    }

    private fun request(path: String, body: JSONObject?): Pair<JSONObject?, String?> {
        var conn: HttpURLConnection? = null
        try {
            conn = URL(base() + path).openConnection() as HttpURLConnection
            conn.connectTimeout = 8000
            conn.readTimeout = 15000
            conn.setRequestProperty("User-Agent", "RichPostKeyboard/1")
            if (body != null) {
                conn.requestMethod = "POST"
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            val json = try { JSONObject(text) } catch (_: Throwable) { null }
            if (json == null) return Pair(null, "http_$code")
            return if (json.optBoolean("ok", false)) Pair(json, null) else Pair(null, json.optString("error", "http_$code"))
        } catch (_: Throwable) {
            return Pair(null, "network")
        } finally {
            conn?.disconnect()
        }
    }

    fun postJson(path: String, body: JSONObject, cb: (JSONObject?, String?) -> Unit) {
        pool.execute { val r = request(path, body); main.post { cb(r.first, r.second) } }
    }

    fun getJson(path: String, cb: (JSONObject?, String?) -> Unit) {
        pool.execute { val r = request(path, null); main.post { cb(r.first, r.second) } }
    }

    private fun parsePack(j: JSONObject): Pack {
        val arr: JSONArray = j.getJSONArray("items")
        val items = ArrayList<EmojiItem>()
        for (i in 0 until arr.length()) {
            val o = arr.getJSONObject(i)
            items.add(EmojiItem(o.getString("id"), o.optString("emoji", "🙂"), o.optString("thumb")))
        }
        return Pack(j.optString("name"), j.optString("title"), items)
    }

    fun cachedPack(name: String): Pack? = try {
        Prefs.raw().getString("pack_$name", null)?.let { parsePack(JSONObject(it)) }
    } catch (_: Throwable) { null }

    fun loadPack(link: String, cb: (Pack?, String?) -> Unit) {
        postJson("/api/kb/emoji_pack", JSONObject().put("pack", link)) { json, err ->
            if (json == null) cb(null, err) else {
                try {
                    val p = parsePack(json)
                    Prefs.raw().edit().putString("pack_${p.name}", json.toString()).apply()
                    cb(p, null)
                } catch (_: Throwable) { cb(null, "bad_response") }
            }
        }
    }

    /** id премиум-эмодзи -> file_id превью (и запасной символ). */
    fun emojiInfo(ids: List<String>, cb: (Map<String, String>?) -> Unit) {
        postJson("/api/kb/emoji_info", JSONObject().put("ids", JSONArray(ids.take(50)))) { j, _ ->
            if (j == null) { cb(null); return@postJson }
            val out = HashMap<String, String>()
            val items = j.optJSONObject("items")
            if (items != null) for (k in items.keys()) out[k] = items.getJSONObject(k).optString("thumb")
            cb(out)
        }
    }

    fun parsePackName(raw: String): String? {
        val m = Regex("(?:https?://)?(?:t|telegram)\\.me/addemoji/([A-Za-z0-9_]{3,64})").find(raw.trim())
        if (m != null) return m.groupValues[1]
        val t = raw.trim().removePrefix("@")
        return if (Regex("[A-Za-z0-9_]{3,64}").matches(t)) t else null
    }

    fun thumb(fileId: String, cb: (Bitmap?) -> Unit) {
        thumbs.get(fileId)?.let { cb(it); return }
        pool.execute {
            var bmp: Bitmap? = null
            var conn: HttpURLConnection? = null
            try {
                conn = URL(base() + "/api/kb/emoji_thumb/" + fileId).openConnection() as HttpURLConnection
                conn.connectTimeout = 8000
                conn.readTimeout = 15000
                if (conn.responseCode == 200) bmp = BitmapFactory.decodeStream(conn.inputStream)
            } catch (_: Throwable) {
            } finally { conn?.disconnect() }
            if (bmp != null) thumbs.put(fileId, bmp)
            main.post { cb(bmp) }
        }
    }
}
