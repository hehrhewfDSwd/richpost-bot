package app.richpost.keyboard

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.graphics.Color
import android.graphics.Typeface
import android.inputmethodservice.InputMethodService
import android.media.AudioManager
import android.os.Handler
import android.os.Looper
import android.os.Vibrator
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.FrameLayout
import android.view.inputmethod.ExtractedTextRequest
import android.graphics.PorterDuff
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast

/**
 * Сервис клавиатуры RichPost.
 *
 * Два режима ввода:
 *  • обычный — печатаем прямо в поле Telegram (подсказки, автозамена, быстрые фразы, форматирование
 *    разметкой Telegram и Unicode-стилями, копирование);
 *  • rich-композер — печатаем в черновик внутри клавиатуры (настоящие стили, заголовки, списки,
 *    цитаты, ссылки, премиум-эмодзи), затем кнопка «➤ В чат» отправляет черновик боту и вставляет
 *    в поле «@richpostapp <код>»: остаётся выбрать результат над клавиатурой.
 */
class RichIME : InputMethodService(), KeyboardView.Listener {

    var theme: KbTheme = Themes.current()
        private set
    val draft = Draft()
    var composing = false
        private set

    private lateinit var suggest: Suggest
    private val handler = Handler(Looper.getMainLooper())

    private var root: LinearLayout? = null
    private var kb: KeyboardView? = null
    private var body: FrameLayout? = null
    private var composeBar: LinearLayout? = null
    private var draftView: DraftView? = null
    private var wordsRow: LinearLayout? = null
    private var toolsWrap: LinearLayout? = null
    private var formatWrap: LinearLayout? = null
    private var arrowBtn: ImageView? = null
    private var panelOpen = false
    private var wordsHidden = false     // слова скрыты двойным пробелом до следующего набранного символа
    private var toolsScroll: HorizontalScrollView? = null
    private var composerBtn: ImageView? = null
    private val selViews = ArrayList<View>()
    private var stripMode = 0            // 0: слова Т9, 1: список кнопок, 2: список форматирования (карандаш)
    private var selectionActive = false
    private var forceSentenceStart = false
    private var lastShiftWasLock = false
    private var lastGlide: String? = null
    private var glideAlts: List<String> = emptyList()
    private val sugViews = ArrayList<TextView>()
    private val fmtButtons = ArrayList<Pair<String, View>>()
    private var freshClip: ClipStore.Item? = null
    private var freshClipAt = 0L
    private var suppressClipUntil = 0L
    private var lastKbH = 0

    private var layoutId = "ru"
    private var curLang = "ru"
    private var shift = 0
    private var lastShiftTap = 0L
    private var lastSpaceAt = 0L
    private var spaceAfterSuggestion = false
    private var lastCorrection: Pair<String, String>? = null
    private var sensitive = false
    private var numericField = false
    private var needRebuild = false
    private var suggestions: List<String> = emptyList()

    /** Настройки, после которых нужно пересобрать интерфейс (остальные меняются без перестройки). */
    private val rebuildKeys = setOf("theme", "c_bg", "c_key", "c_special", "c_text", "c_accent", "c_hint", "key_h", "key_gap", "radius",
        "text_scale", "bottom_pad", "one_hand", "bg_image", "bg_dim", "hints", "popup", "number_row", "ru_layout", "en_layout", "langs")

    private val prefListener = SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
        if (key in rebuildKeys) needRebuild = true
    }

    private var lastToast = 0L

    /** Любой сбой внутри клавиатуры записывается в журнал, а сама клавиатура продолжает работать. */
    private inline fun guard(where: String, block: () -> Unit) {
        try { block() } catch (t: Throwable) {
            CrashLog.record(where, t)
            val now = System.currentTimeMillis()
            if (now - lastToast > 4000) { lastToast = now; toast("Сбой клавиатуры (${t.javaClass.simpleName}). Подробности: настройки, блок «Диагностика»") }
        }
    }
    private var clipListener: ClipboardManager.OnPrimaryClipChangedListener? = null
    private val updRun = Runnable { guard("update") { updateShift(); updateSuggestions() } }

    // ───────────── жизненный цикл ─────────────

    override fun onCreate() {
        super.onCreate()
        Prefs.init(this)
        suggest = Suggest(filesDir)
        suggest.preload(Prefs.langList())
        curLang = Prefs.lastLang.takeIf { it in Prefs.langList() } ?: Prefs.langList()[0]
        layoutId = curLang
        Prefs.raw().registerOnSharedPreferenceChangeListener(prefListener)
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val l = ClipboardManager.OnPrimaryClipChangedListener {
            if (!Prefs.clipHistory || sensitive || System.currentTimeMillis() < suppressClipUntil || ClipParser.isSensitive(cm.primaryClip)) return@OnPrimaryClipChangedListener
            try {
                val p = ClipParser.parse(this, cm.primaryClip)
                if (p != null) {
                    ClipStore.add(p.text, ClipParser.toJson(p.marks))
                    Prefs.clipDiag = p.diag
                    freshClip = ClipStore.Item(p.text, false, System.currentTimeMillis(), ClipParser.toJson(p.marks))
                    freshClipAt = System.currentTimeMillis()
                    updateSuggestions()
                    handler.postDelayed({ updateSuggestions() }, 60500)
                }
            } catch (_: Throwable) {
            }
        }
        clipListener = l
        cm.addPrimaryClipChangedListener(l)
    }

    override fun onDestroy() {
        suggest.flush(true)
        Prefs.raw().unregisterOnSharedPreferenceChangeListener(prefListener)
        clipListener?.let { (getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).removePrimaryClipChangedListener(it) }
        super.onDestroy()
    }

    override fun onEvaluateFullscreenMode(): Boolean = false

    override fun onCreateInputView(): View {
        theme = Themes.current()
        needRebuild = false
        fmtButtons.clear()
        sugViews.clear()
        val r = LinearLayout(this)
        r.orientation = LinearLayout.VERTICAL
        r.setBackgroundColor(theme.bg)

        val keyboard = KeyboardView(this)
        keyboard.listener = this
        keyboard.addOnLayoutChangeListener { v, _, _, _, _, _, _, _, _ -> if (v.height > 0) lastKbH = v.height }
        kb = keyboard

        val b = FrameLayout(this)
        b.addView(keyboard, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        body = b

        r.addView(buildStrip())
        val cb = buildComposeBar()
        composeBar = cb
        r.addView(cb)
        r.addView(b)
        root = r

        keyboard.reload()
        setLayout(if (numericField) "sym1" else layoutId)
        applyComposeVisibility()
        updateStripMode()
        return r
    }

    override fun onStartInputView(info: EditorInfo?, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        guard("onStartInputView") { startInput(info, restarting) }
    }

    private fun startInput(info: EditorInfo?, restarting: Boolean) {
        if (needRebuild || root == null) setInputView(onCreateInputView())
        val t = info?.inputType ?: 0
        val cls = t and InputType.TYPE_MASK_CLASS
        val v = t and InputType.TYPE_MASK_VARIATION
        sensitive = (cls == InputType.TYPE_CLASS_TEXT && (v == InputType.TYPE_TEXT_VARIATION_PASSWORD ||
                v == InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD || v == InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD)) ||
                (cls == InputType.TYPE_CLASS_NUMBER && v == InputType.TYPE_NUMBER_VARIATION_PASSWORD)
        numericField = cls == InputType.TYPE_CLASS_NUMBER || cls == InputType.TYPE_CLASS_PHONE || cls == InputType.TYPE_CLASS_DATETIME
        if (!restarting) {
            closePanel()
            if (numericField) setLayout("sym1") else if (layoutId == "sym1" || layoutId == "sym2") setLayout(curLang)
        }
        scheduleUpdate()
    }

    override fun onFinishInputView(finishingInput: Boolean) {
        suggest.flush()
        super.onFinishInputView(finishingInput)
    }

    override fun onUpdateSelection(os: Int, oe: Int, ns: Int, ne: Int, cs: Int, ce: Int) {
        super.onUpdateSelection(os, oe, ns, ne, cs, ce)
        if (!composing) {
            guard("onUpdateSelection") { setSelectionUi(ns != ne) }
            scheduleUpdate()
        }
    }

    private fun scheduleUpdate() {
        handler.removeCallbacks(updRun)
        handler.postDelayed(updRun, 25)
    }

    // ───────────── сборка интерфейса ─────────────

    private fun buildStrip(): FrameLayout {
        val frame = FrameLayout(this)
        frame.setBackgroundColor(theme.bg)
        val h = dp(52)
        val match = ViewGroup.LayoutParams.MATCH_PARENT

        fun sideBtn(res: Int, desc: String, color: Int, onClick: () -> Unit): ImageView {
            val v = Icons.tap(this, res, color, 24, 12)
            v.contentDescription = desc
            v.setOnClickListener { guard("strip:$desc") { onClick() } }
            return v
        }

        // режим 0: четыре квадратика, три слова Т9, стрелка (только когда есть слова; при открытой панели закрывает её)
        val wr = LinearLayout(this)
        wr.orientation = LinearLayout.HORIZONTAL
        wr.addView(sideBtn(R.drawable.ic_grid, "Меню кнопок", theme.text) { stripMode = 1; updateStripMode() }, LinearLayout.LayoutParams(dp(48), match))
        for (i in 0 until 3) {
            val t = TextView(this)
            t.setGravity(Gravity.CENTER)
            t.maxLines = 1
            t.ellipsize = android.text.TextUtils.TruncateAt.END
            t.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17f)
            t.setTextColor(theme.text)
            t.setPadding(dp(6), 0, dp(6), 0)
            t.setOnClickListener { onSuggestionTap(i) }
            t.setOnLongClickListener {
                if (t.tag == "clip") { freshClip = null; updateSuggestions(); true } else false
            }
            sugViews.add(t)
            wr.addView(t, LinearLayout.LayoutParams(0, match, 1f))
        }
        val arrow = sideBtn(R.drawable.ic_chevron_right, "Убрать слова, показать кнопки / закрыть панель", theme.hint) { onArrow() }
        arrowBtn = arrow
        wr.addView(arrow, LinearLayout.LayoutParams(dp(48), match))
        wordsRow = wr
        frame.addView(wr, FrameLayout.LayoutParams(match, h))

        // режим 1: назад + прокручиваемый список кнопок
        val tw = LinearLayout(this)
        tw.orientation = LinearLayout.HORIZONTAL
        tw.addView(sideBtn(R.drawable.ic_chevron_left, "Назад к словам", theme.text) { stripMode = 0; updateStripMode() }, LinearLayout.LayoutParams(dp(48), match))
        val sc = HorizontalScrollView(this)
        sc.isHorizontalScrollBarEnabled = false
        sc.overScrollMode = View.OVER_SCROLL_NEVER
        val row = LinearLayout(this)
        row.orientation = LinearLayout.HORIZONTAL
        row.setGravity(Gravity.CENTER_VERTICAL)
        selViews.clear()
        fun tool(res: Int, desc: String, selection: Boolean = false, action: () -> Unit): ImageView {
            val v = Icons.tap(this, res, theme.text, 26, 13)
            v.contentDescription = desc
            v.setOnClickListener { guard("button:$desc") { action() } }
            row.addView(v, LinearLayout.LayoutParams(dp(52), match))
            if (selection) selViews.add(v)
            return v
        }
        tool(R.drawable.ic_copy, "Копировать", true) { copySelection() }
        tool(R.drawable.ic_cut, "Вырезать", true) { cutSelection() }
        tool(R.drawable.ic_case, "Регистр: Первая буква, ВСЕ, строчные", true) { cycleSelectionCase() }
        tool(R.drawable.ic_clipboard, "Буфер обмена") { openPanel("clip") }
        tool(R.drawable.ic_paste, "Вставить") { pasteClip() }
        tool(R.drawable.ic_select, "Выделить всё") { selectAllField() }
        tool(R.drawable.ic_pen, "Форматирование") { stripMode = 2; updateStripMode() }
        tool(R.drawable.ic_bolt, "Быстрые фразы") { openPanel("snip") }
        tool(R.drawable.ic_smile, "Эмодзи") { openPanel("emoji") }
        tool(R.drawable.ic_gem, "Премиум-эмодзи") { openPanel("premium") }
        composerBtn = tool(R.drawable.ic_file_text, "Rich-пост") { if (composing) exitCompose() else enterCompose(true) }
        tool(R.drawable.ic_sliders, "Настройки") { openPanel("settings") }
        sc.addView(row)
        toolsScroll = sc
        tw.addView(sc, LinearLayout.LayoutParams(0, match, 1f))
        tw.visibility = View.GONE
        toolsWrap = tw
        frame.addView(tw, FrameLayout.LayoutParams(match, h))
        for (v in selViews) v.visibility = if (selectionActive) View.VISIBLE else View.GONE

        // режим 2: назад (к кнопкам) + прокручиваемый список форматирования
        val fw = LinearLayout(this)
        fw.orientation = LinearLayout.HORIZONTAL
        fw.addView(sideBtn(R.drawable.ic_chevron_left, "Назад к кнопкам", theme.text) { stripMode = 1; updateStripMode() }, LinearLayout.LayoutParams(dp(48), match))
        val fsc = HorizontalScrollView(this)
        fsc.isHorizontalScrollBarEnabled = false
        fsc.overScrollMode = View.OVER_SCROLL_NEVER
        val frow = LinearLayout(this)
        frow.orientation = LinearLayout.HORIZONTAL
        frow.setGravity(Gravity.CENTER_VERTICAL)
        fun fmt(label: String, style: Int = Typeface.NORMAL, flags: Int = 0, action: () -> Unit) {
            val c = chip(this, label, theme, false, 18f) { guard("format:$label") { action() } }
            c.setTypeface(null, style)
            c.paintFlags = c.paintFlags or flags
            c.setPadding(dp(16), dp(8), dp(16), dp(8))
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(40))
            lp.setMargins(dp(3), 0, dp(3), 0)
            frow.addView(c, lp)
        }
        // разметка Telegram (в композере то же самое делают стили черновика)
        fmt("B", Typeface.BOLD) { if (composing) { draft.toggle("b"); draftChanged() } else wrapSelection("**", "**") }
        fmt("I", Typeface.ITALIC) { if (composing) { draft.toggle("i"); draftChanged() } else wrapSelection("__", "__") }
        fmt("S", 0, android.graphics.Paint.STRIKE_THRU_TEXT_FLAG) { if (composing) { draft.toggle("s"); draftChanged() } else wrapSelection("~~", "~~") }
        fmt("||") { if (composing) { draft.toggle("sp"); draftChanged() } else wrapSelection("||", "||") }
        fmt("</>") { if (composing) { draft.toggle("c"); draftChanged() } else wrapSelection("`", "`") }
        fmt("```") { wrapSelection("```\n", "\n```") }
        // стили Unicode (работают везде)
        for ((name, fn) in UnicodeStyles.styles) fmt(name.substringBefore(' ')) { styleSelection(fn) }
        fsc.addView(frow)
        fw.addView(fsc, LinearLayout.LayoutParams(0, match, 1f))
        val more = sideBtn(R.drawable.ic_copy, "Копирование и ещё", theme.text) { openPanel("format") }
        fw.addView(more, LinearLayout.LayoutParams(dp(48), match))
        fw.visibility = View.GONE
        formatWrap = fw
        frame.addView(fw, FrameLayout.LayoutParams(match, h))
        return frame
    }

    /** Стрелка справа: при открытой панели закрывает её, иначе убирает слова и показывает кнопки. */
    private fun onArrow() {
        if (panelOpen) { closePanel(); return }
        stripMode = 1
        updateStripMode()
    }

    private fun clipIsFresh() = freshClip != null && !sensitive && System.currentTimeMillis() - freshClipAt < 60000

    private fun pasteFreshClip(rich: Boolean) {
        val c = freshClip ?: return
        if (rich) pasteRich(c.text, c.marks()) else pasteRichSmart(c.text, c.marks())
        freshClip = null
        updateSuggestions()
    }

    private fun updateStripMode() {
        wordsRow?.visibility = if (stripMode == 0) View.VISIBLE else View.GONE
        toolsWrap?.visibility = if (stripMode == 1) View.VISIBLE else View.GONE
        formatWrap?.visibility = if (stripMode == 2) View.VISIBLE else View.GONE
        // стрелка нужна, только когда есть что убирать; при открытой панели она закрывает панель
        val hasWords = !wordsHidden && (suggestions.any { it.isNotEmpty() } || sugViews.any { it.tag == "clip" })
        arrowBtn?.visibility = if (panelOpen || hasWords) View.VISIBLE else View.GONE
        composerBtn?.setColorFilter(if (composing) theme.accent else theme.text, PorterDuff.Mode.SRC_IN)
    }

    /** Выделение текста: в списке кнопок появляются действия над выделением. Режим строки сам не меняется. */
    private fun setSelectionUi(has: Boolean) {
        if (has == selectionActive) return
        selectionActive = has
        for (v in selViews) v.visibility = if (has) View.VISIBLE else View.GONE
        if (has) toolsScroll?.scrollTo(0, 0)
        updateStripMode()
    }

    private fun buildComposeBar(): LinearLayout {
        val bar = LinearLayout(this)
        bar.orientation = LinearLayout.VERTICAL
        bar.setPadding(dp(6), 0, dp(6), dp(4))

        val top = LinearLayout(this)
        top.orientation = LinearLayout.HORIZONTAL
        val dv = DraftView(this)
        dv.theme = theme
        dv.draft = draft
        dv.setPadding(dp(10), dp(6), dp(10), dp(6))
        dv.onCursorChanged = { updateFormatBar(); updateSuggestions(); setSelectionUi(draft.hasSelection) }
        draftView = dv
        top.addView(dv, LinearLayout.LayoutParams(0, dp(78), 1f))

        val side = LinearLayout(this)
        side.orientation = LinearLayout.VERTICAL
        val send = Icons.labeled(this, R.drawable.ic_send, "В поле", theme, true, 13f) { insertDraftIntoField() }
        val exit = Icons.labeled(this, R.drawable.ic_link, "Через бота", theme, false, 12f) { sendDraft() }
        val sp = LinearLayout.LayoutParams(dp(78), 0, 1f)
        sp.setMargins(dp(6), 0, 0, dp(4))
        side.addView(send, sp)
        val sp2 = LinearLayout.LayoutParams(dp(78), 0, 1f)
        sp2.setMargins(dp(6), 0, 0, 0)
        side.addView(exit, sp2)
        top.addView(side, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(78)))
        bar.addView(top)

        val scroll = HorizontalScrollView(this)
        scroll.isHorizontalScrollBarEnabled = false
        val row = LinearLayout(this)
        row.orientation = LinearLayout.HORIZONTAL
        fun fb(text: String?, icon: Int, kind: String?, action: () -> Unit) {
            val t: View
            if (icon != 0) {
                val iv = Icons.tap(this, icon, theme.text, 22, 11)
                iv.background = roundBg(theme.key, dp(10).toFloat())
                iv.setOnClickListener { action(); draftChanged() }
                t = iv
            } else {
                val tx = chip(this, text ?: "", theme, false, 17f) { action(); draftChanged() }
                tx.setPadding(dp(16), dp(8), dp(16), dp(8))
                when (kind) {
                    "b" -> tx.setTypeface(null, Typeface.BOLD)
                    "i" -> tx.setTypeface(null, Typeface.ITALIC)
                    "u" -> tx.paintFlags = tx.paintFlags or android.graphics.Paint.UNDERLINE_TEXT_FLAG
                    "s" -> tx.paintFlags = tx.paintFlags or android.graphics.Paint.STRIKE_THRU_TEXT_FLAG
                }
                t = tx
            }
            if (kind != null) fmtButtons.add(Pair(kind, t))
            val lp = LinearLayout.LayoutParams(if (icon != 0) dp(48) else ViewGroup.LayoutParams.WRAP_CONTENT, dp(44))
            lp.setMargins(0, dp(4), dp(5), 0)
            row.addView(t, lp)
        }
        fb(null, R.drawable.ic_x, null) { exitCompose() }
        fb("B", 0, "b") { draft.toggle("b") }
        fb("I", 0, "i") { draft.toggle("i") }
        fb("U", 0, "u") { draft.toggle("u") }
        fb("S", 0, "s") { draft.toggle("s") }
        fb("||", 0, "sp") { draft.toggle("sp") }
        fb("</>", 0, "c") { draft.toggle("c") }
        fb(null, R.drawable.ic_link, "a") { applyLink() }
        fb("H", 0, null) { draft.toggleLinePrefix("# ") }
        fb(null, R.drawable.ic_quote, null) { draft.toggleLinePrefix("> ") }
        fb(null, R.drawable.ic_list, null) { draft.toggleLinePrefix("- ") }
        fb("1.", 0, null) { draft.toggleLinePrefix("1. ") }
        fb(null, R.drawable.ic_minus, null) { draft.insertDivider() }
        fb(null, R.drawable.ic_smile, null) { openPanel("emoji") }
        fb(null, R.drawable.ic_gem, null) { openPanel("premium") }
        fb(null, R.drawable.ic_undo, null) { if (!draft.undo()) toast("Нечего отменять") }
        fb(null, R.drawable.ic_redo, null) { if (!draft.redo()) toast("Нечего повторять") }
        fb("Все", 0, null) { draft.selectAll() }
        fb(null, R.drawable.ic_trash, null) { if (draft.isEmpty) toast("Черновик пуст") else { draft.clear(); toast("Черновик очищен") } }
        scroll.addView(row)
        bar.addView(scroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(52)))
        return bar
    }

    private fun applyComposeVisibility() {
        composeBar?.visibility = if (composing) View.VISIBLE else View.GONE
        draftView?.refresh()
        updateFormatBar()
    }

    private fun updateFormatBar() {
        for ((kind, v) in fmtButtons) {
            val on = if (kind == "a") draft.marks.any { it.kind == "a" && it.s <= draft.selStart && it.e >= draft.selEnd && draft.hasSelection } else draft.isActive(kind)
            v.background = roundBg(if (on) theme.accent else theme.key, dp(10).toFloat())
            val ink = if (on) Color.WHITE else theme.text
            if (v is TextView) v.setTextColor(ink) else if (v is ImageView) v.setColorFilter(ink, PorterDuff.Mode.SRC_IN)
        }
    }

    private fun draftChanged() {
        setSelectionUi(draft.hasSelection)
        draftView?.refresh()
        updateFormatBar()
        updateShift()
        updateSuggestions()
    }

    // ───────────── панели ─────────────

    fun panelHeight(): Int = if (lastKbH > 0) lastKbH else dp(((Prefs.keyHeight + Prefs.keyGap) * 4 + 8))

    fun openPanel(kind: String) { guard("openPanel:$kind") { openPanel0(kind) } }

    private fun openPanel0(kind: String) {
        val view: View = when (kind) {
            "emoji" -> EmojiPanel(this)
            "premium" -> PremiumPanel(this)
            "format" -> FormatPanel(this)
            "clip" -> ClipPanel(this)
            "snip" -> SnippetPanel(this)
            "settings" -> SettingsPanel(this)
            else -> return
        }
        val b = body ?: return
        val h = panelHeight()
        b.removeAllViews()
        b.addView(view, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, h))
        panelOpen = true
        updateStripMode()
    }

    fun closePanel() {
        val b = body ?: return
        val k = kb ?: return
        panelOpen = false
        if (k.parent === b) { updateStripMode(); return }
        b.removeAllViews()
        b.addView(k, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        if (needRebuild) setInputView(onCreateInputView())
        updateStripMode()
    }

    /** Применяет изменения из быстрых настроек сразу, не закрывая панель. */
    fun liveRefresh() {
        theme = Themes.current()
        kb?.rows = Layouts.byId(layoutId)
        kb?.reload()
    }

    fun openSettings() {
        startActivity(Intent(this, SettingsActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    fun toast(msg: String) { Toast.makeText(this, msg, Toast.LENGTH_SHORT).show() }

    // ───────────── раскладки и регистр ─────────────

    private fun langName(id: String) = if (id == "ru") "Русский" else if (id == "en") "English" else ""

    private fun setLayout(id: String) {
        layoutId = id
        if (id == "ru" || id == "en") curLang = id
        kb?.rows = Layouts.byId(id)
        kb?.spaceLabel = langName(id)
        kb?.shift = shift
    }

    private fun nextLang() {
        val list = Prefs.langList()
        val next = list[(list.indexOf(curLang) + 1) % list.size]
        curLang = next
        Prefs.lastLang = next
        setLayout(next)
        scheduleUpdate()
    }

    private fun updateShift() {
        if (!Prefs.autoCap || shift == 2) return
        if (layoutId != "ru" && layoutId != "en") return
        val want: Boolean = if (composing) {
            val b = textBefore(3)
            b.isEmpty() || b.endsWith("\n") || Regex("[.!?] $").containsMatchIn(b)
        } else {
            val ei = currentInputEditorInfo
            val ic = currentInputConnection
            ei != null && ic != null && ic.getCursorCapsMode(ei.inputType) != 0
        }
        val ns = if (want) 1 else 0
        if (ns != shift) { shift = ns; kb?.shift = shift }
    }

    // ───────────── ввод ─────────────

    private fun textBefore(n: Int): String =
        if (composing) draft.sb.substring(maxOf(0, draft.cursor - n), draft.cursor)
        else currentInputConnection?.getTextBeforeCursor(n, 0)?.toString() ?: ""

    private fun commit(s: String) {
        if (composing) { draft.insert(s); draftChanged() } else currentInputConnection?.commitText(s, 1)
    }

    private fun deleteBefore(n: Int) {
        if (composing) {
            val c = draft.cursor
            draft.select(maxOf(0, c - n), c)
            draft.backspace()
            draftChanged()
        } else currentInputConnection?.deleteSurroundingText(n, 0)
    }

    private fun trailingWord(before: String): String = TextCtx.trailingWord(before)

    private fun contextOf(before: String, current: String): TextCtx.Ctx = TextCtx.contextOf(before, current)

    private fun wordEnd(before: String) {
        val w = trailingWord(before)
        if (w.isEmpty()) return
        val cx = contextOf(textBefore(200), w)   // до замены слова: после автозамены длина текста уже другая
        if (Prefs.snippetsExpand) {
            val exp = Snippets.find(w)
            if (exp != null) { deleteBefore(w.length); commit(exp); return }
        }
        if (sensitive && !composing) return
        if (layoutId != "ru" && layoutId != "en") return
        var finalWord = w
        if (Prefs.autoCorrect && !numericField) {
            val c = suggest.correct(curLang, w)
            if (c != null) { deleteBefore(w.length); commit(c); lastCorrection = Pair(w, c); finalWord = c }
        }
        if (Prefs.learn) suggest.learn(curLang, finalWord, cx.prev, cx.prev2, cx.words)
    }

    private fun typeChar(text: String) {
        lastCorrection = null
        lastGlide = null
        forceSentenceStart = false
        wordsHidden = false
        val ch = text[0]
        val sep = !(text.length > 1 || ch.isLetterOrDigit() || ch == '\'' || ch == '’')
        if (sep) {
            wordEnd(textBefore(40))
            if (spaceAfterSuggestion && ch in ".,!?:;)") deleteBefore(1)
        }
        spaceAfterSuggestion = false
        commit(text)
        if (shift == 1) { shift = 0; kb?.shift = 0 }
        scheduleUpdate()
    }

    private fun spaceKey() {
        val before = textBefore(40)
        val now = System.currentTimeMillis()
        val quick = before.length >= 2 && before.endsWith(" ") && now - lastSpaceAt < 450 && before[before.length - 2].isLetterOrDigit()
        if (quick && Prefs.doubleSpace && !sensitive) {
            deleteBefore(1); commit(". "); lastSpaceAt = 0; wordsHidden = true; scheduleUpdate(); return
        }
        if (quick) {
            // двойной пробел без точки: строка подсказок начинается заново
            lastGlide = null; glideAlts = emptyList(); forceSentenceStart = true; wordsHidden = true
        }
        wordEnd(before)
        commit(" ")
        lastSpaceAt = now
        spaceAfterSuggestion = false
        scheduleUpdate()
    }

    private fun backspaceKey() {
        // сразу после слова, введённого свайпом, Backspace убирает слово целиком
        val g = lastGlide
        lastGlide = null
        if (g != null && textBefore(g.length + 1) == "$g ") {
            deleteBefore(g.length + 1)
            lastCorrection = null
            scheduleUpdate()
            return
        }
        forceSentenceStart = false
        wordsHidden = false
        val lc = lastCorrection
        if (lc != null) {
            lastCorrection = null
            val b = textBefore(lc.second.length + 1)
            if (b == lc.second + " ") {
                deleteBefore(b.length); commit(lc.first)
                suggest.accept(curLang, lc.first)   // это слово пользователя: больше не исправляем
                scheduleUpdate(); return
            }
        }
        spaceAfterSuggestion = false
        if (composing) { draft.backspace(); draftChanged() }
        else sendDownUpKeyEvents(KeyEvent.KEYCODE_DEL)
        scheduleUpdate()
    }

    private fun enterKey() {
        lastCorrection = null
        if (composing) { wordEnd(textBefore(40)); commit("\n"); return }
        wordEnd(textBefore(40))
        val ei = currentInputEditorInfo
        val action = (ei?.imeOptions ?: 0) and EditorInfo.IME_MASK_ACTION
        val noAction = ei != null && (ei.imeOptions and EditorInfo.IME_FLAG_NO_ENTER_ACTION) != 0
        if (ei == null || noAction || action == EditorInfo.IME_ACTION_NONE || action == EditorInfo.IME_ACTION_UNSPECIFIED)
            sendDownUpKeyEvents(KeyEvent.KEYCODE_ENTER)
        else currentInputConnection?.performEditorAction(action)
    }

    // ───────────── KeyboardView.Listener ─────────────

    override fun onKey(key: Key) { guard("onKey") { handleKey(key) } }

    private fun handleKey(key: Key) {
        when (key.code) {
            C.SHIFT -> {
                if (cycleSelectionCase()) return
                val now = System.currentTimeMillis()
                // два быстрых нажатия включают капслок в любом состоянии (в том числе в пустом поле, где шифт уже включён сам)
                if (now - lastShiftTap < 400 && !lastShiftWasLock) { shift = 2; lastShiftWasLock = true }
                else { shift = if (shift == 0) 1 else 0; lastShiftWasLock = false }
                lastShiftTap = now
                kb?.shift = shift
            }
            C.DEL -> backspaceKey()
            C.ENTER -> enterKey()
            C.SYM -> setLayout("sym1")
            C.SYM2 -> setLayout("sym2")
            C.ABC -> setLayout(curLang)
            C.LANG -> nextLang()
            C.EMOJI -> openPanel("emoji")
            C.SPACE -> spaceKey()
            else -> typeChar(if (shift > 0 && key.isChar) key.label.uppercase() else key.label)
        }
    }

    override fun onGlide(seq: String, corners: String, path: FloatArray, centers: Map<String, FloatArray>, unit: Float) { guard("onGlide") { glide(seq, corners, path, centers, unit) } }

    private fun glide(seq: String, corners: String, path: FloatArray, centers: Map<String, FloatArray>, unit: Float) {
        if (!Prefs.glide || (layoutId != "ru" && layoutId != "en")) return
        val before0 = textBefore(200)
        val cx = contextOf(before0, "")
        val list = suggest.glide(curLang, seq, corners, 5, cx.words, cx.prev, cx.prev2, path, centers, unit)
        if (list.isEmpty()) return
        var w = list[0]
        val cap = shift > 0
        if (cap) w = w.replaceFirstChar { it.uppercase() }
        val before = textBefore(2)
        if (before.isNotEmpty() && !before.last().isWhitespace() && before.last() !in "([{«\"'") commit(" ")
        commit("$w ")
        if (shift == 1) { shift = 0; kb?.shift = 0 }
        lastCorrection = null
        lastGlide = w
        glideAlts = list.drop(1).take(3).map { if (cap || w[0].isUpperCase()) it.replaceFirstChar { c -> c.uppercase() } else it }
        spaceAfterSuggestion = true
        if (Prefs.learn && !sensitive) suggest.learn(curLang, w, cx.prev, cx.prev2, cx.words)
        scheduleUpdate()
    }

    override fun onDeleteWord() { guard("onDeleteWord") { deleteWord() } }

    private fun deleteWord() {
        lastCorrection = null
        lastGlide = null
        val b = textBefore(60)
        if (b.isEmpty()) return
        var i = b.length
        while (i > 0 && b[i - 1].isWhitespace()) i--
        while (i > 0 && !b[i - 1].isWhitespace()) i--
        val n = b.length - i
        if (n > 0) deleteBefore(n)
        scheduleUpdate()
    }

    // ───────────── регистр выделенного текста ─────────────

    private fun titleCase(s: String): String {
        val sb = StringBuilder()
        var newWord = true
        for (ch in s) {
            if (ch.isLetter()) { sb.append(if (newWord) ch.uppercaseChar() else ch.lowercaseChar()); newWord = false }
            else { sb.append(ch); if (ch != '\'' && ch != '’' && !ch.isDigit()) newWord = true }
        }
        return sb.toString()
    }

    /** Шифт при выделении: Первая буква → ВСЕ ЗАГЛАВНЫЕ → все строчные → снова с заглавной. */
    fun cycleSelectionCase(): Boolean {
        val sel = selectedText()
        if (sel.isBlank() || !sel.any { it.isLetter() }) return false
        val up = sel.uppercase()
        val low = sel.lowercase()
        val title = titleCase(sel)
        val next = when { sel == up -> low; sel == title -> up; else -> title }
        if (next == sel || next.length != sel.length) return false
        if (composing) { draft.replaceSelectionText(next); draftChanged(); return true }
        val ic = currentInputConnection ?: return false
        var start = -1
        try {
            val et = ic.getExtractedText(ExtractedTextRequest(), 0)
            if (et != null) start = et.startOffset + minOf(et.selectionStart, et.selectionEnd)
        } catch (_: Throwable) {
        }
        if (start < 0) start = ic.getTextBeforeCursor(100000, 0)?.length ?: return false
        ic.beginBatchEdit()
        ic.commitText(next, 1)
        ic.setSelection(start, start + next.length)
        ic.endBatchEdit()
        return true
    }

    override fun onAlt(text: String) { guard("onAlt") { typeChar(if (shift > 0) text.uppercase() else text) } }

    override fun onRepeat(key: Key) { guard("onRepeat") { if (key.code == C.DEL) { backspaceKey(); onPressFeedback(key) } } }

    override fun onSpaceSwipe(steps: Int) { guard("onSpaceSwipe") { spaceSwipe(steps) } }

    private fun spaceSwipe(steps: Int) {
        val n = kotlin.math.abs(steps)
        if (composing) { draft.moveCursor(steps); draftChanged(); return }
        val code = if (steps < 0) KeyEvent.KEYCODE_DPAD_LEFT else KeyEvent.KEYCODE_DPAD_RIGHT
        for (i in 0 until n) sendDownUpKeyEvents(code)
    }

    override fun onLongPress(key: Key): Boolean {
        if (key.code == C.LANG) {
            (getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager).showInputMethodPicker()
            return true
        }
        if (key.code == ','.code) { openPanel("emoji"); return true }
        return false
    }

    override fun onPressFeedback(key: Key) {
        when (Prefs.haptic) {
            1 -> kb?.haptic(1)
            2, 3 -> try {
                val v = getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
                if (v.hasVibrator()) v.vibrate(if (Prefs.haptic == 2) 12L else 24L)
            } catch (_: Throwable) {
            }
        }
        if (Prefs.sound) {
            val am = getSystemService(Context.AUDIO_SERVICE) as AudioManager
            am.playSoundEffect(when (key.code) {
                C.DEL -> AudioManager.FX_KEYPRESS_DELETE
                C.SPACE -> AudioManager.FX_KEYPRESS_SPACEBAR
                C.ENTER -> AudioManager.FX_KEYPRESS_RETURN
                else -> AudioManager.FX_KEYPRESS_STANDARD
            })
        }
    }

    // ───────────── подсказки ─────────────

    private fun updateSuggestions() {
        if (sugViews.isEmpty()) return
        suggestions = emptyList()
        val letters = layoutId == "ru" || layoutId == "en"
        var typing = false
        if (wordsHidden) {
            // слова убраны двойным пробелом: до следующего набранного символа
        } else if (lastGlide != null) {
            suggestions = glideAlts
        } else if (Prefs.suggestions && letters && !(sensitive && !composing) && !(numericField && !composing)) {
            val before = textBefore(200)
            val w = trailingWord(before)
            typing = w.isNotEmpty()
            val cx = if (forceSentenceStart) TextCtx.Ctx(null, null, emptyList(), true) else contextOf(before, w)
            var list = suggest.complete(curLang, w, cx.prev, cx.prev2, cx.words, 3, cx.prev == null)
            if (w.isNotEmpty() && list.isEmpty()) list = listOf(w)
            suggestions = list
        }
        // только что скопированное: по центру, пока вы не набираете слово
        val clipSlot = !wordsHidden && !typing && lastGlide == null && clipIsFresh()
        for ((i, v) in sugViews.withIndex()) {
            if (clipSlot && i == 1) {
                val c = freshClip!!
                RichText.bind(v, c.text.replace('\n', ' '), c.marks(), theme.accent)
                val ic = Icons.drawable(this, R.drawable.ic_clipboard, theme.accent)
                ic.setBounds(0, 0, dp(18), dp(18))
                v.setCompoundDrawables(ic, null, null, null)
                v.compoundDrawablePadding = dp(6)
                v.tag = "clip"
                v.setTypeface(null, Typeface.NORMAL)
            } else {
                v.tag = null
                v.setCompoundDrawables(null, null, null, null)
                v.text = suggestions.getOrNull(i) ?: ""
                v.setTypeface(null, if (i == 0 && suggestions.isNotEmpty() && lastGlide == null) Typeface.BOLD else Typeface.NORMAL)
            }
        }
        updateStripMode()
    }

    private fun onSuggestionTap(i: Int) {
        if (sugViews.getOrNull(i)?.tag == "clip") { pasteFreshClip(false); return }
        val s = suggestions.getOrNull(i)?.takeIf { it.isNotEmpty() } ?: return
        forceSentenceStart = false
        val g = lastGlide
        if (g != null && textBefore(g.length + 1) == "$g ") {
            deleteBefore(g.length + 1)
            val w = if (g[0].isUpperCase()) s.replaceFirstChar { it.uppercase() } else s
            commit("$w ")
            lastGlide = w
            scheduleUpdate()
            return
        }
        val before = textBefore(200)
        val w = trailingWord(before)
        val cx = contextOf(before, w)
        if (w.isNotEmpty()) deleteBefore(w.length)
        commit("$s ")
        if (Prefs.learn && !sensitive && (layoutId == "ru" || layoutId == "en")) suggest.learn(curLang, s, cx.prev, cx.prev2, cx.words)
        spaceAfterSuggestion = true
        lastCorrection = null
        scheduleUpdate()
    }

    // ───────────── API для панелей ─────────────

    fun typeText(s: String) { lastCorrection = null; commit(s); scheduleUpdate() }

    fun backspaceOnce() { backspaceKey() }

    private fun pushRecent(v: String) {
        val list = Prefs.recentEmoji.split("|").filter { it.isNotEmpty() && it != v }.toMutableList()
        list.add(0, v)
        Prefs.recentEmoji = list.take(40).joinToString("|")
    }

    fun addRecent(e: String) = pushRecent("s:$e")

    fun addRecentPremium(id: String, glyph: String, thumb: String) = pushRecent("p:$id~$glyph~$thumb")

    /**
     * Вставка в поле Telegram с форматированием и премиум-эмодзи: кладём в буфер text/html в формате Telegram
     * и вызываем «Вставить». Поле Telegram читает этот HTML (CopyUtilities.fromHTML), поэтому эмодзи вставляются
     * настоящими. Прежний буфер возвращаем на место, а наше временное копирование в историю не пишем.
     */
    fun insertHtmlIntoField(html: String, plain: String) {
        val ic = currentInputConnection
        if (ic == null) { toast("Поле ввода недоступно. Нажмите на поле и повторите"); return }
        val cm = clipboard()
        val prev = try { cm.primaryClip } catch (_: Throwable) { null }
        suppressClipUntil = System.currentTimeMillis() + 2500
        try {
            cm.primaryClip = ClipData.newHtmlText("RichPost", plain, html)
            ic.performContextMenuAction(android.R.id.paste)
        } catch (_: Throwable) {
            toast("Не удалось вставить"); return
        }
        handler.postDelayed({
            try { cm.primaryClip = prev ?: ClipData.newPlainText("", "") } catch (_: Throwable) { }
            suppressClipUntil = System.currentTimeMillis() + 600
        }, 900)
    }

    /** Умная вставка: в композере кладёт в черновик, в обычном поле вставляет сразу с форматом и эмодзи. */
    fun pasteRichSmart(text: String, marks: List<Mark>) {
        if (composing) { pasteRich(text, marks); return }
        if (marks.isEmpty()) { typeText(text); return }
        insertHtmlIntoField(TelegramHtml.build(text, marks), text)
    }

    /** Кнопка «В поле» в композере: черновик целиком вставляется в поле Telegram, без бота. */
    fun insertDraftIntoField() {
        if (draft.isEmpty || draft.sb.isBlank()) { toast("Черновик пуст"); return }
        val text = draft.sb.toString()
        val html = TelegramHtml.build(text, draft.marks)
        exitCompose()
        insertHtmlIntoField(html, text)
    }

    fun pasteRich(text: String, marks: List<Mark>) {
        if (!composing) enterCompose(false)
        draft.insertRich(text, marks)
        draftChanged()
        closePanel()
    }

    fun addPremiumEmoji(id: String, glyph: String) {
        if (!composing && Prefs.premiumDirect) {
            insertHtmlIntoField("<animated-emoji data-document-id=\"$id\">$glyph</animated-emoji>", glyph)
            return
        }
        if (!composing) enterCompose(false)
        draft.insertEmoji(id, glyph)
        draftChanged()
    }

    fun enterCompose(importFromField: Boolean) {
        if (!composing) {
            composing = true
            if (importFromField && draft.isEmpty) {
                val text = fieldText()
                if (text.isNotBlank()) { draft.importMarkdown(text); toast("Текст из поля перенесён в rich-черновик") }
            }
            applyComposeVisibility()
            if (layoutId == "sym1" && !numericField) setLayout(curLang)
            scheduleUpdate()
            draftChanged()
        }
        closePanel()
        updateStripMode()
    }

    fun exitCompose() {
        composing = false
        applyComposeVisibility()
        scheduleUpdate()
    }

    private fun applyLink() {
        val clip = clipText()
        if (draft.hasSelection && draft.marks.any { it.kind == "a" && it.s <= draft.selStart && it.e >= draft.selEnd }) {
            draft.removeLink(); toast("Ссылка снята"); return
        }
        if (!draft.hasSelection) { toast("Выделите текст, скопируйте ссылку и нажмите кнопку ссылки"); return }
        if (clip != null && Regex("^(https?://|tg://|mailto:)\\S+$", RegexOption.IGNORE_CASE).matches(clip.trim())) {
            draft.setLink(clip.trim()); toast("Ссылка добавлена")
        } else toast("В буфере нет ссылки. Скопируйте адрес вида https://…")
    }

    fun sendDraft() {
        if (draft.isEmpty || draft.sb.isBlank()) { toast("Черновик пуст"); return }
        toast("Отправляю черновик…")
        Api.postJson("/api/kb/draft", draft.toJson()) { res, err ->
            if (res == null) toast(Api.humanError(err)) else insertInlineQuery(res.optString("code"))
        }
    }

    private fun insertInlineQuery(code: String) {
        val ic = currentInputConnection
        if (ic == null || code.isEmpty()) { toast("Поле ввода недоступно. Нажмите на поле и повторите"); return }
        val before = ic.getTextBeforeCursor(20000, 0)?.toString() ?: ""
        val after = ic.getTextAfterCursor(20000, 0)?.toString() ?: ""
        ic.beginBatchEdit()
        if (before.isNotEmpty() || after.isNotEmpty()) {
            ClipStore.add(before + after)   // чтобы старый текст из поля не потерялся
            ic.deleteSurroundingText(before.length, after.length)
        }
        if (Prefs.sendMode == "business") {
            ic.commitText(".rp $code", 1)
            ic.endBatchEdit()
            toast("Отправьте сообщение: бот заменит его на rich-пост")
        } else {
            ic.commitText("@" + Prefs.botUsername + " " + code, 1)
            ic.endBatchEdit()
            toast("Выберите результат над клавиатурой")
        }
    }

    // буфер и поле

    private fun clipboard() = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager

    fun clipText(): String? = try { clipboard().primaryClip?.getItemAt(0)?.coerceToText(this)?.toString() } catch (_: Throwable) { null }

    fun setClip(text: String, html: String? = null) {
        clipboard().primaryClip = if (html == null) ClipData.newPlainText("RichPost", text) else ClipData.newHtmlText("RichPost", text, html)
    }

    fun fieldText(): String {
        if (composing) return draft.sb.toString()
        val ic = currentInputConnection ?: return ""
        return (ic.getTextBeforeCursor(20000, 0)?.toString() ?: "") + (ic.getTextAfterCursor(20000, 0)?.toString() ?: "")
    }

    fun selectedText(): String =
        if (composing) draft.selectedText() else currentInputConnection?.getSelectedText(0)?.toString() ?: ""

    fun copySelection() {
        val s = selectedText()
        if (s.isEmpty()) { toast("Сначала выделите текст"); return }
        setClip(s); toast("Скопировано")
    }

    fun copyAll() {
        val s = fieldText()
        if (s.isEmpty()) { toast("Поле пустое"); return }
        setClip(s); toast("Весь текст скопирован")
    }

    fun cutSelection() {
        val s = selectedText()
        if (s.isEmpty()) { toast("Сначала выделите текст"); return }
        setClip(s)
        if (composing) { draft.backspace(); draftChanged() } else currentInputConnection?.commitText("", 1)
        toast("Вырезано")
    }

    fun pasteClip() {
        val t = clipText()
        if (t.isNullOrEmpty()) { toast("Буфер пуст"); return }
        commit(t)
    }

    fun selectAllField() {
        if (composing) { draft.selectAll(); draftChanged(); return }
        val ic = currentInputConnection ?: return
        val b = ic.getTextBeforeCursor(20000, 0)?.length ?: 0
        val a = ic.getTextAfterCursor(20000, 0)?.length ?: 0
        ic.setSelection(0, b + a)
    }

    fun copyFormatted() {
        val src = selectedText().ifEmpty { fieldText() }
        if (src.isEmpty()) { toast("Нечего копировать"); return }
        val d = Draft()
        d.importMarkdown(src)
        setClip(d.sb.toString(), d.toClipboardHtml())
        toast("Скопировано с форматированием")
    }

    fun wrapSelection(pre: String, suf: String) {
        if (composing) { toast("В композере форматируйте кнопками над клавиатурой"); return }
        val ic = currentInputConnection ?: return
        val sel = ic.getSelectedText(0)?.toString() ?: ""
        if (sel.isNotEmpty()) ic.commitText(pre + sel + suf, 1)
        else {
            ic.commitText(pre + suf, 1)
            for (i in 0 until suf.length) sendDownUpKeyEvents(KeyEvent.KEYCODE_DPAD_LEFT)
        }
    }

    fun styleSelection(fn: (String) -> String) {
        if (composing) { toast("В композере используйте кнопки форматирования"); return }
        val ic = currentInputConnection ?: return
        val sel = ic.getSelectedText(0)?.toString() ?: ""
        if (sel.isNotEmpty()) { ic.commitText(fn(sel), 1); return }
        val before = ic.getTextBeforeCursor(60, 0)?.toString() ?: ""
        var i = before.length
        while (i > 0 && !before[i - 1].isWhitespace()) i--
        val w = before.substring(i)
        if (w.isEmpty()) { toast("Выделите текст или поставьте курсор после слова"); return }
        ic.deleteSurroundingText(w.length, 0)
        ic.commitText(fn(w), 1)
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density + 0.5f).toInt()
}
