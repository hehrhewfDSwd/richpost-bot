package app.richpost.keyboard

import android.content.Context
import android.content.SharedPreferences
import kotlin.reflect.KProperty

/** Все настройки клавиатуры в одном месте. Значения по умолчанию заданы здесь же. */
object Prefs {
    /** Бот, через который работают инлайн, Business и библиотека, пока не подключён свой. */
    const val DEFAULT_BOT = "richpostapp"

    private var sp: SharedPreferences? = null
    lateinit var appCtx: Context

    fun init(ctx: Context) {
        if (sp == null) {
            appCtx = ctx.applicationContext
            sp = appCtx.getSharedPreferences("richpost_kb", Context.MODE_PRIVATE)
        }
    }

    fun raw(): SharedPreferences = sp!!

    // оформление
    var theme by StrPref("theme", "dark")
    var cBg by IntPref("c_bg", 0xFF17181C.toInt())
    var cKey by IntPref("c_key", 0xFF2B2D34.toInt())
    var cSpecial by IntPref("c_special", 0xFF202228.toInt())
    var cText by IntPref("c_text", 0xFFFFFFFF.toInt())
    var cAccent by IntPref("c_accent", 0xFF4D7CF6.toInt())
    var cHint by IntPref("c_hint", 0xFF8B8D94.toInt())
    var keyHeight by IntPref("key_h", 50)      // dp
    var keyGap by IntPref("key_gap", 4)        // dp
    var radius by IntPref("radius", 9)         // dp
    var textScale by IntPref("text_scale", 100) // %
    var bottomPad by IntPref("bottom_pad", 4)  // dp
    var oneHand by IntPref("one_hand", 0)      // 0 выкл, 1 слева, 2 справа
    var bgImage by BoolPref("bg_image", false)
    var bgDim by IntPref("bg_dim", 35)         // %
    var showHints by BoolPref("hints", true)
    var popup by BoolPref("popup", true)

    // ввод
    var numberRow by BoolPref("number_row", false)
    var haptic by IntPref("haptic", 0)         // 0 выкл (по умолчанию), 1 лёгкая, 2 средняя, 3 сильная
    var sound by BoolPref("sound", false)
    var suggestions by BoolPref("suggestions", true)
    var autoCorrect by BoolPref("autocorrect", true)
    var autoCap by BoolPref("autocap", true)
    var doubleSpace by BoolPref("double_space", true)
    var learn by BoolPref("learn", true)
    var snippetsExpand by BoolPref("snippets_expand", true)
    var clipHistory by BoolPref("clip_history", true)
    var ruLayout by StrPref("ru_layout", "jcuken")   // jcuken | alpha
    var enLayout by StrPref("en_layout", "qwerty")   // qwerty | qwertz | azerty | alpha
    var glide by BoolPref("glide", true)            // ввод свайпом по буквам
    var swipeUp by BoolPref("swipe_up", true)       // свайп вверх по клавише = цифра/доп. символ
    var delSwipe by BoolPref("del_swipe", true)     // свайп влево по Backspace удаляет слова
    var premiumDirect by BoolPref("premium_direct", true)  // премиум-эмодзи вставлять сразу в поле Telegram (иначе в композер)
    var sendMode by StrPref("send_mode", "inline")  // inline | business
    var langs by StrPref("langs", "ru,en")
    var lastLang by StrPref("last_lang", "ru")

    // сервер
    var serverUrl by StrPref("server", "https://wwwrichpostapp.up.railway.app")
    var botUsername by StrPref("bot", DEFAULT_BOT)

    // списки (JSON)
    var packs by StrPref("packs", "")           // имена паков через запятую
    var recentEmoji by StrPref("recent_emoji", "")
    var snippets by StrPref("snippets", "[]")
    var clips by StrPref("clips", "[]")
    var clipDiag by StrPref("clip_diag", "")
    var deviceToken by StrPref("device_token", "")   // секрет устройства для связи с вашим аккаунтом Telegram
    var library by StrPref("library", "[]")          // сохранённые через бота сообщения (кэш)
    var libLinked by BoolPref("lib_linked", false)

    fun langList(): List<String> {
        val l = langs.split(",").map { it.trim() }.filter { it == "ru" || it == "en" }
        return if (l.isEmpty()) listOf("en") else l
    }

    fun resetAppearanceAndInput() {
        val keep = mapOf("packs" to packs, "snippets" to snippets, "clips" to clips, "recent_emoji" to recentEmoji,
            "server" to serverUrl, "bot" to botUsername)
        val e = raw().edit().clear()
        for ((k, v) in keep) e.putString(k, v)
        e.apply()
    }
}

class IntPref(private val key: String, private val def: Int) {
    operator fun getValue(thisRef: Any?, p: KProperty<*>): Int = Prefs.raw().getInt(key, def)
    operator fun setValue(thisRef: Any?, p: KProperty<*>, v: Int) { Prefs.raw().edit().putInt(key, v).apply() }
}

class BoolPref(private val key: String, private val def: Boolean) {
    operator fun getValue(thisRef: Any?, p: KProperty<*>): Boolean = Prefs.raw().getBoolean(key, def)
    operator fun setValue(thisRef: Any?, p: KProperty<*>, v: Boolean) { Prefs.raw().edit().putBoolean(key, v).apply() }
}

class StrPref(private val key: String, private val def: String) {
    operator fun getValue(thisRef: Any?, p: KProperty<*>): String = Prefs.raw().getString(key, def) ?: def
    operator fun setValue(thisRef: Any?, p: KProperty<*>, v: String) { Prefs.raw().edit().putString(key, v).apply() }
}
