package app.richpost.keyboard

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.io.File

/** Экран настроек и мастер включения клавиатуры. Всё построено кодом, без внешних библиотек. */
class SettingsActivity : Activity() {

    private val bgColor = 0xFF17181C.toInt()
    private val cardColor = 0xFF24262C.toInt()
    private val hintColor = 0xFF8B8D94.toInt()
    private val accent = 0xFF4D7CF6.toInt()
    private val ui = KbTheme(bgColor, 0xFF2F3138.toInt(), cardColor, Color.WHITE, accent, hintColor)

    private lateinit var col: LinearLayout
    private lateinit var preview: KeyboardView
    private lateinit var statusText: TextView
    private val reqBg = 17

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Prefs.init(this)
        window.statusBarColor = bgColor
        window.navigationBarColor = bgColor
        build()
    }

    override fun onResume() {
        super.onResume()
        if (::statusText.isInitialized) refreshStatus()
    }

    private fun build() {
        val sv = ScrollView(this)
        sv.setBackgroundColor(bgColor)
        col = LinearLayout(this)
        col.orientation = LinearLayout.VERTICAL
        col.setPadding(dp(14), dp(18), dp(14), dp(30))
        sv.addView(col)
        setContentView(sv)

        val title = TextView(this)
        title.text = "RichPost Keyboard"
        title.textSize = 26f
        title.setTextColor(Color.WHITE)
        title.setTypeface(null, android.graphics.Typeface.BOLD)
        col.addView(title)
        col.addView(text("Клавиатура для Telegram: rich-посты, премиум-эмодзи, умный ввод", 13f, hintColor))

        // ── Подключение
        card("1. Подключение") { c ->
            statusText = text("", 14f, Color.WHITE)
            c.addView(statusText)
            c.addView(button("Включить клавиатуру в системе") { startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS)) })
            c.addView(button("Выбрать RichPost для ввода") { (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).showInputMethodPicker() })
            val test = EditText(this)
            test.hint = "Проверьте ввод здесь"
            test.setHintTextColor(hintColor)
            test.setTextColor(Color.WHITE)
            c.addView(test)
            refreshStatus()
        }

        // ── Предпросмотр
        card("Предпросмотр") { c ->
            preview = KeyboardView(this)
            preview.rows = Layouts.byId(Prefs.langList()[0])
            preview.spaceLabel = if (Prefs.langList()[0] == "ru") "Русский" else "English"
            preview.isEnabled = false
            c.addView(preview, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
            preview.setOnTouchListener { _, _ -> true }
        }

        // ── Внешний вид
        card("Тема") { c ->
            val names = Themes.presets.values.map { it.first } + "Своя"
            val ids = Themes.presets.keys.toList() + "custom"
            choice(c, names, { ids.indexOf(Prefs.theme).coerceAtLeast(0) }) { Prefs.theme = ids[it]; refreshPreview(); rebuild() }
            if (Prefs.theme == "custom") {
                colorRow(c, "Фон", { Prefs.cBg }) { Prefs.cBg = it }
                colorRow(c, "Клавиши", { Prefs.cKey }) { Prefs.cKey = it }
                colorRow(c, "Служебные клавиши", { Prefs.cSpecial }) { Prefs.cSpecial = it }
                colorRow(c, "Текст", { Prefs.cText }) { Prefs.cText = it }
                colorRow(c, "Акцент", { Prefs.cAccent }) { Prefs.cAccent = it }
                colorRow(c, "Подсказки", { Prefs.cHint }) { Prefs.cHint = it }
            }
            c.addView(button("Выбрать фоновое фото") {
                startActivityForResult(Intent(Intent.ACTION_GET_CONTENT).setType("image/*"), reqBg)
            })
            if (Prefs.bgImage) {
                slider(c, "Затемнение фона", 0, 80, { Prefs.bgDim }, "%") { Prefs.bgDim = it }
                c.addView(button("Убрать фон") { Prefs.bgImage = false; File(filesDir, "kb_bg.jpg").delete(); refreshPreview(); rebuild() })
            }
        }
        card("Размеры и форма") { c ->
            slider(c, "Высота клавиш", 38, 66, { Prefs.keyHeight }, " dp") { Prefs.keyHeight = it }
            slider(c, "Промежутки", 0, 10, { Prefs.keyGap }, " dp") { Prefs.keyGap = it }
            slider(c, "Скругление", 0, 24, { Prefs.radius }, " dp") { Prefs.radius = it }
            slider(c, "Размер букв", 70, 140, { Prefs.textScale }, "%") { Prefs.textScale = it }
            slider(c, "Отступ снизу", 0, 40, { Prefs.bottomPad }, " dp") { Prefs.bottomPad = it }
            text("Режим одной руки", 13f, hintColor).also { c.addView(it) }
            choice(c, listOf("Выкл", "Слева", "Справа"), { Prefs.oneHand }) { Prefs.oneHand = it; refreshPreview() }
            toggle(c, "Подсказки на клавишах (цифры)", null, { Prefs.showHints }) { Prefs.showHints = it }
            toggle(c, "Увеличенная клавиша при нажатии", null, { Prefs.popup }) { Prefs.popup = it }
        }

        // ── Ввод
        card("Ввод") { c ->
            text("Раскладка русская", 13f, hintColor).also { c.addView(it) }
            choice(c, Layouts.ruFormats.map { it.title }, { Layouts.ruFormats.indexOfFirst { f -> f.id == Prefs.ruLayout }.coerceAtLeast(0) }) { Prefs.ruLayout = Layouts.ruFormats[it].id; refreshPreview() }
            text("Раскладка английская", 13f, hintColor).also { c.addView(it) }
            choice(c, Layouts.enFormats.map { it.title }, { Layouts.enFormats.indexOfFirst { f -> f.id == Prefs.enLayout }.coerceAtLeast(0) }) { Prefs.enLayout = Layouts.enFormats[it].id; refreshPreview() }
            toggle(c, "Русский", null, { "ru" in Prefs.langList() }) { setLang("ru", it) }
            toggle(c, "English", null, { "en" in Prefs.langList() }) { setLang("en", it) }
            toggle(c, "Ряд цифр", "Цифры над буквами", { Prefs.numberRow }) { Prefs.numberRow = it; refreshPreview() }
            toggle(c, "Ввод свайпом по буквам", "Ведите палец по буквам слова", { Prefs.glide }) { Prefs.glide = it }
            toggle(c, "Свайп вверх по клавише", "Цифра или доп. символ", { Prefs.swipeUp }) { Prefs.swipeUp = it }
            toggle(c, "Свайп влево по ⌫", "Удаляет слова", { Prefs.delSwipe }) { Prefs.delSwipe = it }
            toggle(c, "Премиум-эмодзи сразу в поле", "Вставляются настоящими. Выключено: в rich-композер", { Prefs.premiumDirect }) { Prefs.premiumDirect = it }
            toggle(c, "Умные подсказки", "Слова и следующее слово", { Prefs.suggestions }) { Prefs.suggestions = it }
            toggle(c, "Автозамена опечаток", "Откат: Backspace сразу после исправления", { Prefs.autoCorrect }) { Prefs.autoCorrect = it }
            toggle(c, "Обучаться на моём вводе", "Только на устройстве; пароли не учитываются", { Prefs.learn }) { Prefs.learn = it }
            toggle(c, "Заглавная в начале предложения", null, { Prefs.autoCap }) { Prefs.autoCap = it }
            toggle(c, "Двойной пробел = точка", null, { Prefs.doubleSpace }) { Prefs.doubleSpace = it }
            toggle(c, "Быстрые фразы по пробелу", "Сокращение разворачивается в текст", { Prefs.snippetsExpand }) { Prefs.snippetsExpand = it }
            toggle(c, "История буфера обмена", "Хранится на устройстве, до 40 записей", { Prefs.clipHistory }) { Prefs.clipHistory = it }
            text("Вибрация", 13f, hintColor).also { c.addView(it) }
            choice(c, listOf("Выкл", "Лёгкая", "Средняя", "Сильная"), { Prefs.haptic }) { Prefs.haptic = it }
            toggle(c, "Звук нажатия", "Использует системный звук касаний", { Prefs.sound }) { Prefs.sound = it }
        }

        // ── Быстрые фразы
        card("Быстрые фразы") { c -> snippetsUi(c) }

        // ── Премиум-эмодзи
        card("Премиум-эмодзи") { c -> packsUi(c) }

        // ── Сервер
        card("Сервер Rich Post") { c -> serverUi(c) }

        // ── Библиотека из Telegram
        card("Библиотека из Telegram") { c ->
            c.addView(text("Telegram не передаёт премиум-эмодзи через системный буфер. Подключите бота: ссылка откроется в Telegram, " +
                "затем пересылайте или отправляйте боту сообщения с премиум-эмодзи. Они появятся на клавиатуре: вкладка «Мои» в эмодзи и раздел «Из Telegram» в буфере.", 12f, hintColor))
            val st = text(if (Prefs.libLinked) "Подключено. Сохранено сообщений: ${Library.items().size}, эмодзи: ${Library.emoji().size}" else "Не подключено", 13f, Color.WHITE)
            c.addView(st)
            c.addView(button("Подключить Telegram") {
                try { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(Library.linkUrl()))) } catch (_: Throwable) { toast("Не удалось открыть Telegram") }
            })
            c.addView(button("Обновить список") {
                st.text = "Обновляю…"
                Library.sync { ok, err ->
                    st.text = if (!ok) Api.humanError(err)
                    else if (Prefs.libLinked) "Подключено. Сохранено сообщений: ${Library.items().size}, эмодзи: ${Library.emoji().size}"
                    else "Ещё не подключено: откройте Telegram по ссылке и нажмите Start"
                }
            })
        }

        // ── Свой бот
        card("Свой бот") { c ->
            c.addView(text("По умолчанию клавиатура работает через @" + Prefs.DEFAULT_BOT + ". Можно подключить своего бота: создайте его в @BotFather, " +
                "включите инлайн-режим командой /setinline и вставьте токен ниже. Сервер будет принимать обновления вашего бота и отвечать от его имени " +
                "(инлайн, Business, библиотека эмодзи). На /start такой бот пишет, что он используется для клавиатуры. " +
                "Токен хранится на сервере только для этого; кнопка «Отключить» удаляет его. " +
                "Не подключайте бота, который уже работает у вас в другом месте: у бота может быть только один способ получения обновлений.", 12f, hintColor))
            val st = text("Сейчас: @" + Prefs.botUsername + if (Prefs.botUsername == Prefs.DEFAULT_BOT) " (по умолчанию)" else " (свой бот)", 13f, Color.WHITE)
            c.addView(st)
            val field = EditText(this)
            field.hint = "Токен бота от @BotFather"
            field.setHintTextColor(hintColor)
            field.setTextColor(Color.WHITE)
            field.setSingleLine()
            field.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
            c.addView(field)
            c.addView(button("Подключить") {
                val tok = field.text.toString().trim()
                if (!Regex("^\\d{6,12}:[A-Za-z0-9_-]{30,50}$").matches(tok)) { toast("Токен выглядит неверно. Формат: 123456789:AA…"); return@button }
                st.text = "Подключаю…"
                Api.postJson("/api/kb/custom_bot", JSONObject().put("token", Library.token()).put("bot_token", tok)) { j, err ->
                    if (j == null) st.text = Api.humanError(err)
                    else {
                        Prefs.botUsername = j.optString("username", Prefs.DEFAULT_BOT)
                        field.setText("")
                        ClipStore.removeContaining(tok)   // токен мог попасть в историю буфера при вставке
                        st.text = "Подключён @" + Prefs.botUsername + ". Не забудьте /setinline у бота в @BotFather"
                    }
                }
            })
            if (Prefs.botUsername != Prefs.DEFAULT_BOT) c.addView(button("Отключить и вернуть @" + Prefs.DEFAULT_BOT) {
                st.text = "Отключаю…"
                Api.postJson("/api/kb/custom_bot_remove", JSONObject().put("token", Library.token())) { j, err ->
                    if (j == null) st.text = Api.humanError(err) + ". Бот не отключён"
                    else { Prefs.botUsername = Prefs.DEFAULT_BOT; rebuild() }
                }
            })
        }

        // ── Отправка rich-постов
        card("Отправка rich-постов") { c ->
            c.addView(text("Инлайн работает в любом чате: клавиатура вставляет @бота с кодом, вы выбираете результат. " +
                "Business: бот, подключённый к вашему аккаунту (Telegram Business), сам заменит сообщение «.rp код» на rich-пост без пометки «via».", 12f, hintColor))
            choice(c, listOf("Инлайн (@бот)", "Business (без «via»)"), { if (Prefs.sendMode == "business") 1 else 0 }) { Prefs.sendMode = if (it == 1) "business" else "inline" }
        }

        // ── Диагностика буфера
        card("Буфер обмена из Telegram") { c ->
            c.addView(text("Скопируйте сообщение с форматированием или премиум-эмодзи в Telegram и вернитесь сюда: здесь видно, что Telegram положил в буфер.", 12f, hintColor))
            c.addView(text(if (Prefs.clipDiag.isEmpty()) "Пока ничего не копировали." else Prefs.clipDiag, 13f, Color.WHITE))
            c.addView(button("Обновить") { rebuild() })
        }

        // ── Диагностика
        card("Диагностика") { c ->
            c.addView(text("Версия ${versionName()} (${versionCode()}). Если клавиатура вела себя странно, скопируйте последнюю ошибку и пришлите её.", 12f, hintColor))
            val err = CrashLog.last()
            c.addView(text(if (err.isEmpty()) "Ошибок не было." else err.take(1200), 12f, if (err.isEmpty()) hintColor else Color.WHITE))
            c.addView(button("Скопировать диагностику") {
                val full = "RichPost Keyboard ${versionName()} (${versionCode()}), Android ${android.os.Build.VERSION.RELEASE}\nбуфер: ${Prefs.clipDiag}\nошибка: ${if (err.isEmpty()) "нет" else err}"
                (getSystemService(CLIPBOARD_SERVICE) as android.content.ClipboardManager).primaryClip = android.content.ClipData.newPlainText("RichPost", full)
                toast("Скопировано")
            })
            if (err.isNotEmpty()) c.addView(button("Очистить ошибку") { CrashLog.clear(); rebuild() })
        }

        // ── Данные
        card("Данные") { c ->
            c.addView(button("Забыть выученные слова") { Suggest(filesDir).clearLearned(); toast("Словарь очищен") })
            c.addView(button("Очистить историю буфера") { ClipStore.clearUnpinned(); toast("Готово") })
            c.addView(button("Сбросить настройки оформления и ввода") { Prefs.resetAppearanceAndInput(); toast("Сброшено"); rebuild() })
        }
        col.addView(text("Словари подсказок: FrequencyWords (hermitdave, на основе субтитров OpenSubtitles), лицензия CC BY-SA 4.0.", 11f, hintColor).also { it.gravity = Gravity.CENTER; it.setPadding(0, dp(14), 0, 0) })
        col.addView(text("Rich Post Keyboard · версия ${versionName()}", 12f, hintColor).also { it.gravity = Gravity.CENTER; it.setPadding(0, dp(18), 0, 0) })
    }

    private fun rebuild() { build() }

    // ───────── блоки интерфейса ─────────

    private fun card(title: String, fill: (LinearLayout) -> Unit) {
        val t = text(title, 15f, Color.WHITE)
        t.setTypeface(null, android.graphics.Typeface.BOLD)
        t.setPadding(dp(4), dp(18), 0, dp(6))
        col.addView(t)
        val c = LinearLayout(this)
        c.orientation = LinearLayout.VERTICAL
        c.setPadding(dp(14), dp(10), dp(14), dp(12))
        c.background = roundBg(cardColor, dp(16).toFloat())
        col.addView(c)
        fill(c)
    }

    private fun text(s: String, sp: Float, color: Int): TextView {
        val t = TextView(this)
        t.text = s
        t.textSize = sp
        t.setTextColor(color)
        t.setPadding(0, dp(4), 0, dp(4))
        return t
    }

    private fun button(s: String, onClick: () -> Unit): TextView {
        val b = chip(this, s, ui, false, 14f) { onClick() }
        val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        lp.topMargin = dp(8)
        b.layoutParams = lp
        return b
    }

    private fun toggle(c: LinearLayout, title: String, sub: String?, get: () -> Boolean, set: (Boolean) -> Unit) {
        val row = LinearLayout(this)
        row.orientation = LinearLayout.HORIZONTAL
        row.setGravity(Gravity.CENTER_VERTICAL)
        val tcol = LinearLayout(this)
        tcol.orientation = LinearLayout.VERTICAL
        tcol.addView(text(title, 14f, Color.WHITE))
        if (sub != null) tcol.addView(text(sub, 11f, hintColor).also { it.setPadding(0, 0, 0, 0) })
        row.addView(tcol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        val sw = Switch(this)
        sw.isChecked = get()
        sw.setOnCheckedChangeListener { _, v -> set(v); refreshPreview() }
        row.addView(sw)
        row.setPadding(0, dp(4), 0, dp(4))
        c.addView(row)
    }

    private fun slider(c: LinearLayout, title: String, min: Int, max: Int, get: () -> Int, unit: String, set: (Int) -> Unit) {
        val head = LinearLayout(this)
        head.orientation = LinearLayout.HORIZONTAL
        head.addView(text(title, 14f, Color.WHITE), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        val value = text("${get()}$unit", 13f, hintColor)
        head.addView(value)
        c.addView(head)
        val sb = SeekBar(this)
        sb.max = max - min
        sb.progress = get() - min
        sb.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar?, p: Int, fromUser: Boolean) {
                if (!fromUser) return
                set(p + min); value.text = "${p + min}$unit"; refreshPreview()
            }
            override fun onStartTrackingTouch(s: SeekBar?) {}
            override fun onStopTrackingTouch(s: SeekBar?) {}
        })
        c.addView(sb)
    }

    private fun choice(c: LinearLayout, names: List<String>, get: () -> Int, set: (Int) -> Unit) {
        val f = FlowLayout(this)
        f.setPadding(0, dp(4), 0, dp(6))
        fun paint() {
            for (i in 0 until f.childCount) {
                val v = f.getChildAt(i) as TextView
                val on = i == get()
                v.background = roundBg(if (on) accent else 0xFF2F3138.toInt(), dp(10).toFloat())
                v.setTextColor(Color.WHITE)
            }
        }
        for ((i, n) in names.withIndex()) f.addView(chip(this, n, ui, false, 13f) { set(i); paint() })
        paint()
        c.addView(f)
    }

    private fun colorRow(c: LinearLayout, title: String, get: () -> Int, set: (Int) -> Unit) {
        val row = LinearLayout(this)
        row.orientation = LinearLayout.HORIZONTAL
        row.setGravity(Gravity.CENTER_VERTICAL)
        row.setPadding(0, dp(6), 0, dp(6))
        row.addView(text(title, 14f, Color.WHITE), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        val sw = View(this)
        sw.background = roundBg(get(), dp(8).toFloat(), Color.WHITE, 2)
        row.addView(sw, LinearLayout.LayoutParams(dp(40), dp(28)))
        row.setOnClickListener {
            val e = EditText(this)
            e.setText(String.format("#%06X", get() and 0xFFFFFF))
            e.setSingleLine()
            AlertDialog.Builder(this).setTitle(title).setMessage("Цвет в формате #RRGGBB")
                .setView(e)
                .setPositiveButton("Применить") { _, _ ->
                    try {
                        set(Color.parseColor(e.text.toString().trim()))
                        refreshPreview(); rebuild()
                    } catch (_: Throwable) { toast("Неверный цвет") }
                }.setNegativeButton("Отмена", null).show()
        }
        c.addView(row)
    }

    private fun setLang(l: String, on: Boolean) {
        val s = Prefs.langList().toMutableList()
        if (on && l !in s) s.add(l)
        if (!on) s.remove(l)
        if (s.isEmpty()) { toast("Нужен хотя бы один язык"); s.add(l); rebuild() }
        Prefs.langs = s.joinToString(",")
        refreshPreview()
    }

    private fun snippetsUi(c: LinearLayout) {
        val list = Snippets.load()
        if (list.isEmpty()) c.addView(text("Например: «мой тг» → @username. Напишите сокращение и поставьте пробел.", 12f, hintColor))
        for (s in list) {
            val row = LinearLayout(this)
            row.setGravity(Gravity.CENTER_VERTICAL)
            row.addView(text((if (s.abbr.isNotEmpty()) s.abbr + " → " else "") + s.text, 14f, Color.WHITE), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            val del = Icons.view(this, R.drawable.ic_x, hintColor, 22)
            del.setPadding(dp(8), dp(6), dp(8), dp(6))
            del.setOnClickListener { val l = Snippets.load(); l.removeAll { it.abbr == s.abbr && it.text == s.text }; Snippets.save(l); rebuild() }
            row.addView(del)
            c.addView(row)
        }
        c.addView(button("Добавить фразу") {
            val box = LinearLayout(this)
            box.orientation = LinearLayout.VERTICAL
            box.setPadding(dp(20), dp(8), dp(20), 0)
            val a = EditText(this); a.hint = "Сокращение (можно пусто)"; a.setSingleLine()
            val t = EditText(this); t.hint = "Текст"; t.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
            box.addView(a); box.addView(t)
            AlertDialog.Builder(this).setTitle("Новая фраза").setView(box)
                .setPositiveButton("Сохранить") { _, _ ->
                    val txt = t.text.toString()
                    if (txt.isNotBlank()) { val l = Snippets.load(); l.add(Snippets.S(a.text.toString().trim().replace(" ", ""), txt)); Snippets.save(l); rebuild() }
                }.setNegativeButton("Отмена", null).show()
        })
    }

    private fun packsUi(c: LinearLayout) {
        c.addView(text("Добавьте ссылку на пак (t.me/addemoji/…). Эмодзи из паков вставляются в rich-черновик.", 12f, hintColor))
        for (name in Prefs.packs.split(",").filter { it.isNotEmpty() }) {
            val row = LinearLayout(this)
            row.setGravity(Gravity.CENTER_VERTICAL)
            val title = Api.cachedPack(name)?.title ?: name
            row.addView(text(title, 14f, Color.WHITE), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            val del = Icons.view(this, R.drawable.ic_x, hintColor, 22)
            del.setPadding(dp(8), dp(6), dp(8), dp(6))
            del.setOnClickListener { Prefs.packs = Prefs.packs.split(",").filter { it != name && it.isNotEmpty() }.joinToString(","); rebuild() }
            row.addView(del)
            c.addView(row)
        }
        val e = EditText(this)
        e.hint = "https://t.me/addemoji/…"
        e.setHintTextColor(hintColor)
        e.setTextColor(Color.WHITE)
        e.setSingleLine()
        c.addView(e)
        c.addView(button("Добавить пак") {
            val name = Api.parsePackName(e.text.toString())
            if (name == null) { toast("Это не ссылка на пак эмодзи"); return@button }
            Api.loadPack(name) { p, err ->
                if (p == null) toast(Api.humanError(err)) else {
                    val l = Prefs.packs.split(",").filter { it.isNotEmpty() && it != p.name }.toMutableList()
                    l.add(0, p.name); Prefs.packs = l.joinToString(","); toast("Добавлен: ${p.title}"); rebuild()
                }
            }
        })
    }

    private fun serverUi(c: LinearLayout) {
        c.addView(text("Адрес сайта с ботом. Менять нужно, только если вы подняли свой сервер.", 12f, hintColor))
        val url = EditText(this)
        url.setText(Prefs.serverUrl)
        url.setTextColor(Color.WHITE)
        url.setSingleLine()
        url.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
        c.addView(url)
        val bot = EditText(this)
        bot.setText(Prefs.botUsername)
        bot.hint = "Имя бота без @"
        bot.setTextColor(Color.WHITE)
        bot.setSingleLine()
        c.addView(bot)
        val status = text("", 13f, hintColor)
        c.addView(button("Сохранить и проверить подключение") {
            Prefs.serverUrl = url.text.toString().trim().ifEmpty { "https://wwwrichpostapp.up.railway.app" }
            Prefs.botUsername = bot.text.toString().trim().removePrefix("@").ifEmpty { "richpostapp" }
            status.text = "Проверяю…"
            Api.getJson("/api/kb/version") { j, err ->
                if (j == null) status.text = if (err == "no_apk") "Сервер отвечает" else "Не удалось: " + Api.humanError(err)
                else {
                    val code = j.optInt("version_code", 0)
                    status.text = "Сервер отвечает. Доступна версия ${j.optString("version_name")}" +
                        if (code > versionCode()) " — есть обновление" else " — у вас последняя"
                }
            }
        })
        c.addView(status)
        c.addView(button("Скачать последнюю версию") {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(Api.base() + "/download/richpost-keyboard.apk")))
        })
    }

    // ───────── служебное ─────────

    private fun refreshStatus() {
        val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
        val enabled = imm.enabledInputMethodList.any { it.packageName == packageName }
        val selected = Settings.Secure.getString(contentResolver, Settings.Secure.DEFAULT_INPUT_METHOD)?.startsWith("$packageName/") == true
        statusText.text = when {
            selected -> "Клавиатура включена и выбрана. Откройте любой чат Telegram."
            enabled -> "Включена, осталось выбрать её для ввода (шаг 2)."
            else -> "Шаг 1: включите «RichPost» в списке клавиатур. Шаг 2: выберите её для ввода."
        }
    }

    private fun refreshPreview() {
        if (!::preview.isInitialized) return
        preview.rows = Layouts.byId(Prefs.langList()[0])
        preview.spaceLabel = if (Prefs.langList()[0] == "ru") "Русский" else "English"
        preview.reload()
    }

    private fun toast(s: String) = Toast.makeText(this, s, Toast.LENGTH_SHORT).show()

    private fun versionName(): String = try { packageManager.getPackageInfo(packageName, 0).versionName ?: "" } catch (_: Throwable) { "" }
    @Suppress("DEPRECATION")
    private fun versionCode(): Int = try { packageManager.getPackageInfo(packageName, 0).versionCode } catch (_: Throwable) { 0 }

    private fun dp(v: Int) = (v * resources.displayMetrics.density + 0.5f).toInt()

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != reqBg || resultCode != RESULT_OK) return
        val uri = data?.data ?: return
        try {
            val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
            var sample = 1
            while (opts.outWidth / sample > 1600 || opts.outHeight / sample > 1600) sample *= 2
            val o2 = BitmapFactory.Options().apply { inSampleSize = sample }
            val bmp: Bitmap = contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, o2) } ?: return
            File(filesDir, "kb_bg.jpg").outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 85, it) }
            Prefs.bgImage = true
            refreshPreview(); rebuild()
        } catch (_: Throwable) {
            toast("Не удалось загрузить фото")
        }
    }
}
