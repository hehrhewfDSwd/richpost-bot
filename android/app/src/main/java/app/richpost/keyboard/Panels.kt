package app.richpost.keyboard

import android.content.Context
import android.graphics.Color
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.BaseAdapter
import android.widget.FrameLayout
import android.widget.GridView
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/** Общая рамка панели: заголовок + кнопка «ABC» (назад к клавишам) + содержимое. */
abstract class PanelBase(protected val ime: RichIME, title: String, showHeader: Boolean = true) : LinearLayout(ime) {
    protected val th: KbTheme = ime.theme
    protected val content = LinearLayout(ime)

    init {
        orientation = VERTICAL
        setBackgroundColor(th.bg)
        if (showHeader) {
        val head = LinearLayout(ime)
        head.orientation = HORIZONTAL
        head.setGravity(Gravity.CENTER_VERTICAL)
        head.setPadding(ime.dp(10), ime.dp(4), ime.dp(6), ime.dp(4))
        val t = label(ime, title, th, 15f)
        t.setTypeface(null, android.graphics.Typeface.BOLD)
        head.addView(t, LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        val back = chip(ime, "ABC", th, true, 16f) { ime.closePanel() }
        back.setPadding(ime.dp(20), ime.dp(12), ime.dp(20), ime.dp(12))
        head.addView(back)
        addView(head, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        }
        content.orientation = VERTICAL
        addView(content, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
    }
}

// ───────────────────────── эмодзи (обычные + премиум) ─────────────────────────

class EmojiPanel(ime: RichIME) : PanelBase(ime, "Эмодзи", false) {
    private class Cell(val text: String, val id: String? = null, val thumb: String? = null)

    private val grid = GridView(ime)
    private val status = label(ime, "", th, 12f, true)
    private val tabsWrap = LinearLayout(ime)
    private val tabs = LinearLayout(ime)
    private val tabScroll = HorizontalScrollView(ime)
    private val tabViews = ArrayList<View>()
    private val tabIcons = ArrayList<Int>()
    private var items: List<Cell> = emptyList()
    private var selected = 0
    private val tabsH = ime.dp(42)
    private var tabsHidden = false
    private var lastY = 0
    private val packNames = Prefs.packs.split(",").filter { it.isNotEmpty() }
    private val catIcons = listOf(R.drawable.ic_smile, R.drawable.ic_hand, R.drawable.ic_heart, R.drawable.ic_leaf,
        R.drawable.ic_coffee, R.drawable.ic_ball, R.drawable.ic_car, R.drawable.ic_bulb, R.drawable.ic_star)

    init {
        // вкладки: недавние, категории, паки премиум-эмодзи, «добавить пак»
        tabs.orientation = HORIZONTAL
        tabScroll.isHorizontalScrollBarEnabled = false
        tabScroll.addView(tabs)
        tabsWrap.orientation = VERTICAL
        tabsWrap.addView(tabScroll, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, tabsH))
        content.addView(tabsWrap, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, tabsH))

        addTab(R.drawable.ic_clock) { showRecent() }
        addTab(R.drawable.ic_bookmark) { showLibrary() }
        for ((i, cat) in EmojiData.categories.withIndex()) addTab(catIcons[i]) { showList(cat.second.map { Cell(it) }) }
        for (name in packNames) addTab(R.drawable.ic_gem) { showPack(name) }
        addTab(R.drawable.ic_plus) { ime.openPanel("premium") }
        status.setPadding(ime.dp(12), 0, ime.dp(12), 0)
        content.addView(status)

        grid.numColumns = 7
        grid.stretchMode = GridView.STRETCH_COLUMN_WIDTH
        grid.selector = android.graphics.drawable.ColorDrawable(Color.TRANSPARENT)
        grid.adapter = object : BaseAdapter() {
            override fun getCount() = items.size
            override fun getItem(p: Int) = items[p]
            override fun getItemId(p: Int) = p.toLong()
            override fun getView(p: Int, cv: View?, parent: ViewGroup?): View {
                val cell = (cv as? FrameLayout) ?: FrameLayout(ime).also { f ->
                    f.layoutParams = AbsListViewLP(ime.dp(46))
                    val tv = TextView(ime); tv.setGravity(Gravity.CENTER); tv.textSize = 24f; tv.tag = "t"
                    val iv = ImageView(ime); iv.scaleType = ImageView.ScaleType.FIT_CENTER; iv.tag = "i"
                    iv.setPadding(ime.dp(6), ime.dp(6), ime.dp(6), ime.dp(6))
                    f.addView(tv, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
                    f.addView(iv, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
                }
                val it = items[p]
                val tv = cell.findViewWithTag("t") as TextView
                val iv = cell.findViewWithTag("i") as ImageView
                tv.text = it.text
                iv.setImageBitmap(null)
                iv.setTag(R.id.thumb_key, it.thumb)
                val have = it.id?.let { id -> EmojiImages.bitmap(id) }
                if (have != null) { iv.setImageBitmap(have); tv.text = "" }
                else if (!it.thumb.isNullOrEmpty()) Api.thumb(it.thumb) { bmp ->
                    if (bmp != null && iv.getTag(R.id.thumb_key) == it.thumb) { iv.setImageBitmap(bmp); tv.text = "" }
                }
                return cell
            }
        }
        grid.setOnItemClickListener { _, _, p, _ ->
            val c = items[p]
            if (c.id != null) {
                ime.addPremiumEmoji(c.id, c.text)
                ime.addRecentPremium(c.id, c.text, c.thumb ?: "")
            } else { ime.typeText(c.text); ime.addRecent(c.text) }
        }
        // при прокрутке вниз вкладки уезжают вверх, при прокрутке вверх возвращаются
        grid.setOnScrollListener(object : android.widget.AbsListView.OnScrollListener {
            override fun onScrollStateChanged(v: android.widget.AbsListView?, state: Int) {}
            override fun onScroll(v: android.widget.AbsListView, first: Int, visible: Int, total: Int) {
                val c = v.getChildAt(0) ?: return
                val y = (first / 7) * c.height - c.top
                val dy = y - lastY
                if (y <= 0) setTabs(true) else if (dy > 10) setTabs(false) else if (dy < -10) setTabs(true)
                lastY = y
            }
        })
        // сетка эмодзи и справа высокая кнопка стирания (удержание повторяет)
        val area = FrameLayout(ime)
        grid.setPadding(0, 0, ime.dp(66), 0)
        area.addView(grid, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        val bs = Icons.tap(ime, R.drawable.ic_backspace, th.text, 26, 15)
        bs.contentDescription = "Стереть"
        bs.background = roundBg(th.key, ime.dp(14).toFloat())
        val repeat = object : Runnable {
            override fun run() { ime.backspaceOnce(); bs.postDelayed(this, 60) }
        }
        bs.setOnTouchListener { v, e ->
            when (e.actionMasked) {
                android.view.MotionEvent.ACTION_DOWN -> { v.isPressed = true; ime.backspaceOnce(); v.postDelayed(repeat, 380) }
                android.view.MotionEvent.ACTION_UP, android.view.MotionEvent.ACTION_CANCEL -> { v.isPressed = false; v.removeCallbacks(repeat) }
            }
            true
        }
        val lp = FrameLayout.LayoutParams(ime.dp(56), ViewGroup.LayoutParams.MATCH_PARENT, Gravity.END)
        lp.setMargins(0, ime.dp(4), ime.dp(6), ime.dp(6))
        bs.layoutParams = lp
        area.addView(bs)
        content.addView(area, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        selectTab(0)
    }

    private fun addTab(icon: Int, onPick: () -> Unit) {
        val idx = tabViews.size
        val v = Icons.view(ime, icon, th.hint, 22)
        v.setPadding(ime.dp(11), ime.dp(10), ime.dp(11), ime.dp(10))
        v.layoutParams = LayoutParams(ime.dp(46), tabsH)
        v.setOnClickListener { if (icon != R.drawable.ic_plus) selectTab(idx); onPick() }
        tabs.addView(v)
        tabViews.add(v)
        tabIcons.add(icon)
    }

    private fun selectTab(i: Int) {
        selected = i
        for ((k, v) in tabViews.withIndex()) {
            val color = if (k == i) th.accent else th.hint
            (v as ImageView).setColorFilter(color, android.graphics.PorterDuff.Mode.SRC_IN)
        }
        lastY = 0
        setTabs(true)
        if (i == 0) showRecent()
    }

    private fun setTabs(show: Boolean) {
        if (show != tabsHidden) return
        tabsHidden = !show
        val from = tabsWrap.layoutParams.height
        val to = if (show) tabsH else 0
        val va = android.animation.ValueAnimator.ofInt(from, to)
        va.duration = 180
        va.addUpdateListener {
            val h = it.animatedValue as Int
            tabsWrap.layoutParams.height = h
            tabsWrap.requestLayout()
            tabsWrap.alpha = h.toFloat() / tabsH
            tabScroll.translationY = (h - tabsH).toFloat()
        }
        va.start()
    }

    private fun show(list: List<Cell>, note: String = "") {
        items = list
        status.text = note
        (grid.adapter as BaseAdapter).notifyDataSetChanged()
        grid.setSelection(0)
    }

    private fun showList(list: List<Cell>) = show(list)

    private fun showRecent() {
        val cells = ArrayList<Cell>()
        for (e in Prefs.recentEmoji.split("|").filter { it.isNotEmpty() }) {
            if (e.startsWith("p:")) {
                val parts = e.substring(2).split("~")
                if (parts.size >= 2) cells.add(Cell(parts[1], parts[0], parts.getOrNull(2)))
            } else cells.add(Cell(if (e.startsWith("s:")) e.substring(2) else e))
        }
        show(cells, if (cells.isEmpty()) "Здесь появятся недавно использованные эмодзи, в том числе премиум" else "")
    }

    /** «Мои»: премиум-эмодзи из сообщений, сохранённых через бота. */
    private fun showLibrary() {
        fun render() {
            val em = Library.emoji()
            show(em.map { Cell(it.second, it.first, EmojiImages.thumbIds[it.first]) },
                if (em.isEmpty()) "Пока пусто. В настройках клавиатуры, блок «Библиотека из Telegram»: подключите Telegram и отправьте боту сообщения с премиум-эмодзи"
                else "Сохранённые премиум-эмодзи: нажмите, чтобы добавить в rich-черновик")
            EmojiImages.ensure(em.map { it.first }) { (grid.adapter as BaseAdapter).notifyDataSetChanged() }
        }
        render()
        if (Prefs.deviceToken.isNotEmpty()) Library.sync { ok, _ -> if (ok && selected == 1) render() }
    }

    private fun showPack(name: String) {
        val cached = Api.cachedPack(name)
        if (cached != null) { fill(cached); return }
        show(emptyList(), "Загружаю пак…")
        Api.loadPack(name) { p, err -> if (p != null) fill(p) else status.text = Api.humanError(err) }
    }

    private fun fill(p: Api.Pack) {
        for (it in p.items) if (it.thumb.isNotEmpty()) EmojiImages.thumbIds[it.id] = it.thumb
        show(p.items.map { Cell(it.emoji, it.id, it.thumb) }, p.title + ": нажмите, чтобы добавить в rich-черновик")
    }
}

@Suppress("FunctionName")
private fun AbsListViewLP(h: Int) = android.widget.AbsListView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, h)

// ───────────────────────── премиум-эмодзи ─────────────────────────

class PremiumPanel(ime: RichIME) : PanelBase(ime, "Премиум-эмодзи: паки") {
    private val chips = LinearLayout(ime)
    private val status = label(ime, "", th, 12f, true)
    private val grid = GridView(ime)
    private var items: List<Api.EmojiItem> = emptyList()

    init {
        chips.orientation = HORIZONTAL
        val sc = HorizontalScrollView(ime)
        sc.isHorizontalScrollBarEnabled = false
        sc.addView(chips)
        content.addView(sc, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ime.dp(44)))
        status.setPadding(ime.dp(12), 0, ime.dp(12), ime.dp(2))
        content.addView(status)

        grid.numColumns = 7
        grid.stretchMode = GridView.STRETCH_COLUMN_WIDTH
        grid.selector = android.graphics.drawable.ColorDrawable(Color.TRANSPARENT)
        grid.adapter = object : BaseAdapter() {
            override fun getCount() = items.size
            override fun getItem(p: Int) = items[p]
            override fun getItemId(p: Int) = p.toLong()
            override fun getView(p: Int, cv: View?, parent: ViewGroup?): View {
                val cell = (cv as? FrameLayout) ?: FrameLayout(ime).also { f ->
                    f.layoutParams = AbsListViewLP(ime.dp(48))
                    val tv = TextView(ime); tv.gravity = Gravity.CENTER; tv.textSize = 22f; tv.tag = "t"
                    val iv = ImageView(ime); iv.scaleType = ImageView.ScaleType.FIT_CENTER; iv.tag = "i"
                    iv.setPadding(ime.dp(6), ime.dp(6), ime.dp(6), ime.dp(6))
                    f.addView(tv, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
                    f.addView(iv, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
                }
                val it = items[p]
                val tv = cell.findViewWithTag("t") as TextView
                val iv = cell.findViewWithTag("i") as ImageView
                tv.text = it.emoji
                iv.setImageBitmap(null)
                iv.setTag(R.id.thumb_key, it.thumb)
                if (it.thumb.isNotEmpty()) Api.thumb(it.thumb) { bmp ->
                    if (bmp != null && iv.getTag(R.id.thumb_key) == it.thumb) { iv.setImageBitmap(bmp); tv.text = "" }
                }
                return cell
            }
        }
        grid.setOnItemClickListener { _, _, p, _ -> ime.addPremiumEmoji(items[p].id, items[p].emoji) }
        content.addView(grid, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        refreshChips()
        val first = Prefs.packs.split(",").firstOrNull { it.isNotEmpty() }
        if (first != null) openPack(first)
        else status.text = "Скопируйте ссылку t.me/addemoji/… и нажмите «Из буфера»"
    }

    private fun refreshChips() {
        chips.removeAllViews()
        for (name in Prefs.packs.split(",").filter { it.isNotEmpty() }) {
            val title = Api.cachedPack(name)?.title?.take(14) ?: name.take(14)
            val c = chip(ime, title, th, false, 13f) { openPack(name) }
            c.setOnLongClickListener {
                Prefs.packs = Prefs.packs.split(",").filter { it != name && it.isNotEmpty() }.joinToString(",")
                refreshChips(); ime.toast("Пак убран"); true
            }
            val lp = LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.setMargins(ime.dp(6), ime.dp(4), 0, ime.dp(4))
            chips.addView(c, lp)
        }
        val add = Icons.labeled(ime, R.drawable.ic_plus, "Из буфера", th, true, 13f) { addFromClipboard() }
        val lp = LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        lp.setMargins(ime.dp(6), ime.dp(4), ime.dp(6), ime.dp(4))
        chips.addView(add, lp)
    }

    private fun show(p: Api.Pack) {
        items = p.items
        for (it in p.items) if (it.thumb.isNotEmpty()) EmojiImages.thumbIds[it.id] = it.thumb
        (grid.adapter as BaseAdapter).notifyDataSetChanged()
        status.text = "${p.title}: ${p.items.size} эмодзи. Нажмите, чтобы добавить в rich-черновик"
    }

    private fun openPack(name: String) {
        val cached = Api.cachedPack(name)
        if (cached != null) { show(cached); return }
        status.text = "Загружаю пак…"
        Api.loadPack(name) { p, err -> if (p != null) { show(p); refreshChips() } else status.text = Api.humanError(err) }
    }

    private fun addFromClipboard() {
        val name = ime.clipText()?.let { Api.parsePackName(it) }
        if (name == null) { ime.toast("В буфере нет ссылки на пак эмодзи (t.me/addemoji/…)"); return }
        status.text = "Загружаю пак…"
        Api.loadPack(name) { p, err ->
            if (p == null) status.text = Api.humanError(err) else {
                val list = Prefs.packs.split(",").filter { it.isNotEmpty() && it != p.name }.toMutableList()
                list.add(0, p.name)
                Prefs.packs = list.joinToString(",")
                refreshChips(); show(p)
            }
        }
    }
}

// ───────────────────────── формат и копирование ─────────────────────────

class FormatPanel(ime: RichIME) : PanelBase(ime, "Формат и копирование") {
    init {
        val sv = ScrollView(ime)
        val col = LinearLayout(ime)
        col.orientation = VERTICAL
        col.setPadding(ime.dp(10), 0, ime.dp(10), ime.dp(8))
        sv.addView(col)

        fun section(title: String, hint: String?, build: (FlowLayout) -> Unit) {
            val t = label(ime, title, th, 13f)
            t.setTypeface(null, android.graphics.Typeface.BOLD)
            t.setPadding(0, ime.dp(8), 0, ime.dp(2))
            col.addView(t)
            if (hint != null) col.addView(label(ime, hint, th, 11f, true))
            val f = FlowLayout(ime)
            f.setPadding(0, ime.dp(4), 0, 0)
            build(f)
            col.addView(f)
        }

        section("Разметка Telegram", "Выделите текст (или поставьте курсор). Telegram превратит её в форматирование при отправке.") { f ->
            f.addView(chip(ime, "Жирный", th) { ime.wrapSelection("**", "**") })
            f.addView(chip(ime, "Курсив", th) { ime.wrapSelection("__", "__") })
            f.addView(chip(ime, "Зачёркнутый", th) { ime.wrapSelection("~~", "~~") })
            f.addView(chip(ime, "Спойлер", th) { ime.wrapSelection("||", "||") })
            f.addView(chip(ime, "Моно", th) { ime.wrapSelection("`", "`") })
            f.addView(chip(ime, "Блок кода", th) { ime.wrapSelection("```\n", "\n```") })
        }
        section("Стили Unicode", "Работают везде, даже где нет форматирования. Латиница; подчёркивание и зачёркивание подходят и для кириллицы.") { f ->
            for ((name, fn) in UnicodeStyles.styles) f.addView(chip(ime, name, th) { ime.styleSelection(fn) })
        }
        section("Копирование", null) { f ->
            f.addView(chip(ime, "Копировать", th) { ime.copySelection() })
            f.addView(chip(ime, "Копировать всё", th) { ime.copyAll() })
            f.addView(chip(ime, "Вырезать", th) { ime.cutSelection() })
            f.addView(chip(ime, "Вставить", th) { ime.pasteClip() })
            f.addView(chip(ime, "Выделить всё", th) { ime.selectAllField() })
            f.addView(chip(ime, "Копировать с форматом", th) { ime.copyFormatted() })
        }
        section("Rich-пост", "Композер внутри клавиатуры: заголовки, списки, цитаты, ссылки, премиум-эмодзи. Отправка через @richpostapp.") { f ->
            f.addView(Icons.labeled(ime, R.drawable.ic_pen, "Открыть композер", th, true) { ime.enterCompose(true) })
        }
        content.addView(sv, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
    }
}

// ───────────────────────── буфер обмена ─────────────────────────

class ClipPanel(ime: RichIME) : PanelBase(ime, "Буфер обмена") {
    private val list = LinearLayout(ime)

    init {
        val sv = ScrollView(ime)
        list.orientation = VERTICAL
        list.setPadding(ime.dp(8), 0, ime.dp(8), ime.dp(8))
        sv.addView(list)
        content.addView(sv, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        val bottom = LinearLayout(ime)
        bottom.setGravity(Gravity.END)
        bottom.setPadding(ime.dp(8), ime.dp(2), ime.dp(8), ime.dp(4))
        val trash = Icons.tap(ime, R.drawable.ic_trash, th.text, 26, 13)
        trash.contentDescription = "Очистить историю (закреплённые останутся)"
        trash.background = roundBg(th.key, ime.dp(14).toFloat())
        trash.setOnClickListener { ClipStore.clearUnpinned(); render() }
        bottom.addView(trash)
        content.addView(bottom)
        render()
        if (Prefs.deviceToken.isNotEmpty()) Library.sync { ok, _ -> if (ok) render() }
    }

    private fun bind(tv: TextView, item: ClipStore.Item) = RichText.bind(tv, item.text, item.marks(), th.accent)

    private fun renderLibrary() {
        val lib = Library.items().take(20)
        if (lib.isEmpty()) return
        val h = label(ime, "Из Telegram", th, 12f, true)
        h.setPadding(ime.dp(4), ime.dp(6), 0, ime.dp(2))
        list.addView(h)
        for (it in lib) {
            val row = LinearLayout(ime)
            row.orientation = HORIZONTAL
            row.setGravity(Gravity.CENTER_VERTICAL)
            row.background = roundBg(th.key, ime.dp(10).toFloat())
            row.setPadding(ime.dp(10), ime.dp(6), ime.dp(4), ime.dp(6))
            val tv = label(ime, it.text, th, 14f)
            tv.maxLines = 3
            tv.ellipsize = android.text.TextUtils.TruncateAt.END
            RichText.bind(tv, it.text, it.marks, th.accent)
            tv.setOnClickListener { _ -> ime.pasteRichSmart(it.text, it.marks) }
            row.addView(tv, LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            val del = Icons.tap(ime, R.drawable.ic_x, th.hint, 24, 10)
            del.contentDescription = "Удалить"
            del.setOnClickListener { _ -> Library.delete(it.id) { render() } }
            row.addView(del)
            val lp = LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.setMargins(0, ime.dp(3), 0, ime.dp(3))
            list.addView(row, lp)
        }
        val h2 = label(ime, "Буфер обмена", th, 12f, true)
        h2.setPadding(ime.dp(4), ime.dp(10), 0, ime.dp(2))
        list.addView(h2)
    }

    private fun render() {
        list.removeAllViews()
        renderLibrary()
        val items = ClipStore.load()
        if (!Prefs.clipHistory) list.addView(label(ime, "История буфера выключена в настройках", th, 13f, true))
        else if (items.isEmpty()) list.addView(label(ime, "Пока пусто. Скопируйте что-нибудь, и оно появится здесь", th, 13f, true))
        for (it in items) {
            val rich = it.marks().isNotEmpty()
            val row = LinearLayout(ime)
            row.orientation = HORIZONTAL
            row.setGravity(Gravity.CENTER_VERTICAL)
            row.background = roundBg(th.key, ime.dp(10).toFloat())
            row.setPadding(ime.dp(10), ime.dp(6), ime.dp(4), ime.dp(6))
            val tv = label(ime, it.text, th, 14f)
            tv.maxLines = 3
            tv.ellipsize = android.text.TextUtils.TruncateAt.END
            bind(tv, it)
            tv.setOnClickListener { _ ->
                if (rich) ime.pasteRichSmart(it.text, it.marks()) else ime.typeText(it.text)
            }
            row.addView(tv, LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            if (rich && !ime.composing) {
                val rb = Icons.tap(ime, R.drawable.ic_file_text, th.accent, 24, 10)
                rb.contentDescription = "В rich-композер с форматом и эмодзи"
                rb.setOnClickListener { _ -> ime.pasteRich(it.text, it.marks()) }
                row.addView(rb)
            }
            val pin = Icons.tap(ime, if (it.pinned) R.drawable.ic_pin_fill else R.drawable.ic_pin, if (it.pinned) th.accent else th.hint, 24, 10)
            pin.contentDescription = "Закрепить"
            pin.setOnClickListener { _ -> ClipStore.togglePin(it.text); render() }
            row.addView(pin)
            val del = Icons.tap(ime, R.drawable.ic_x, th.hint, 24, 10)
            del.contentDescription = "Удалить"
            del.setOnClickListener { _ -> ClipStore.remove(it.text); render() }
            row.addView(del)
            val lp = LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.setMargins(0, ime.dp(3), 0, ime.dp(3))
            list.addView(row, lp)
        }
    }
}

// ───────────────────────── быстрые фразы ─────────────────────────

class SnippetPanel(ime: RichIME) : PanelBase(ime, "Быстрые фразы") {
    init {
        val sv = ScrollView(ime)
        val col = LinearLayout(ime)
        col.orientation = VERTICAL
        col.setPadding(ime.dp(10), ime.dp(4), ime.dp(10), ime.dp(8))
        sv.addView(col)
        val items = Snippets.load()
        if (items.isEmpty()) {
            col.addView(label(ime, "Фраз пока нет. Добавьте их в настройках: сокращение разворачивается в текст при вводе пробела.", th, 13f, true))
        } else {
            val f = FlowLayout(ime)
            for (s in items) f.addView(chip(ime, (if (s.abbr.isNotEmpty()) s.abbr + " → " else "") + s.text.take(28), th) { ime.typeText(s.text) })
            col.addView(f)
        }
        val b = Icons.labeled(ime, R.drawable.ic_sliders, "Редактировать фразы", th, false, 13f) { ime.openSettings() }
        val lp = LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        lp.topMargin = ime.dp(10)
        col.addView(b, lp)
        content.addView(sv, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
    }
}


// ───────────────────────── быстрые настройки ─────────────────────────

class SettingsPanel(ime: RichIME) : PanelBase(ime, "Настройки клавиатуры") {
    private val col = LinearLayout(ime)

    init {
        val sv = ScrollView(ime)
        col.orientation = VERTICAL
        col.setPadding(ime.dp(10), 0, ime.dp(10), ime.dp(10))
        sv.addView(col)
        content.addView(sv, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        build()
    }

    private fun title(t: String) {
        val v = label(ime, t, th, 13f)
        v.setTypeface(null, android.graphics.Typeface.BOLD)
        v.setPadding(0, ime.dp(10), 0, ime.dp(2))
        col.addView(v)
    }

    private fun chips(names: List<String>, selected: () -> Int, onPick: (Int) -> Unit) {
        val f = FlowLayout(ime)
        f.setPadding(0, ime.dp(4), 0, ime.dp(2))
        fun paint() {
            for (i in 0 until f.childCount) {
                val v = f.getChildAt(i) as TextView
                val on = i == selected()
                v.background = roundBg(if (on) th.accent else th.key, ime.dp(10).toFloat())
                v.setTextColor(if (on) Color.WHITE else th.text)
            }
        }
        for ((i, n) in names.withIndex()) f.addView(chip(ime, n, th, false, 13f) { onPick(i); paint() })
        paint()
        col.addView(f)
    }

    private fun flag(name: String, get: () -> Boolean, set: (Boolean) -> Unit) {
        val f = FlowLayout(ime)
        val c = chip(ime, "", th, false, 13f) {}
        fun paint() {
            c.text = name
            c.background = roundBg(if (get()) th.accent else th.key, ime.dp(10).toFloat())
            c.setTextColor(if (get()) Color.WHITE else th.text)
        }
        c.setOnClickListener { set(!get()); paint(); ime.liveRefresh() }
        paint()
        f.addView(c)
        col.addView(f)
    }

    private fun slider(name: String, min: Int, max: Int, get: () -> Int, unit: String, set: (Int) -> Unit) {
        val head = LinearLayout(ime)
        head.orientation = HORIZONTAL
        head.addView(label(ime, name, th, 13f), LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        val value = label(ime, "${get()}$unit", th, 12f, true)
        head.addView(value)
        col.addView(head)
        val sb = android.widget.SeekBar(ime)
        sb.max = max - min
        sb.progress = get() - min
        sb.setOnSeekBarChangeListener(object : android.widget.SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: android.widget.SeekBar?, p: Int, fromUser: Boolean) {
                if (!fromUser) return
                set(p + min); value.text = "${p + min}$unit"; ime.liveRefresh()
            }
            override fun onStartTrackingTouch(s: android.widget.SeekBar?) {}
            override fun onStopTrackingTouch(s: android.widget.SeekBar?) {}
        })
        col.addView(sb)
    }

    private fun build() {
        title("Тема")
        val ids = Themes.presets.keys.toList() + "custom"
        val names = Themes.presets.values.map { it.first } + "Своя"
        chips(names, { ids.indexOf(Prefs.theme).coerceAtLeast(0) }) {
            Prefs.theme = ids[it]
            ime.liveRefresh()
            ime.openPanel("settings")   // перерисовать панель в новых цветах
        }
        col.addView(Icons.labeled(ime, R.drawable.ic_image, "Фон и свои цвета…", th, false, 13f) { ime.openSettings() }.also {
            it.layoutParams = LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).also { lp -> lp.topMargin = ime.dp(6) }
        })

        title("Раскладка: русская")
        chips(Layouts.ruFormats.map { it.title }, { Layouts.ruFormats.indexOfFirst { f -> f.id == Prefs.ruLayout }.coerceAtLeast(0) }) {
            Prefs.ruLayout = Layouts.ruFormats[it].id; ime.liveRefresh()
        }
        title("Раскладка: английская")
        chips(Layouts.enFormats.map { it.title }, { Layouts.enFormats.indexOfFirst { f -> f.id == Prefs.enLayout }.coerceAtLeast(0) }) {
            Prefs.enLayout = Layouts.enFormats[it].id; ime.liveRefresh()
        }
        flag("Ряд цифр сверху", { Prefs.numberRow }) { Prefs.numberRow = it }

        title("Размер")
        slider("Высота клавиш", 38, 66, { Prefs.keyHeight }, " dp") { Prefs.keyHeight = it }
        slider("Размер букв", 70, 140, { Prefs.textScale }, "%") { Prefs.textScale = it }
        slider("Промежутки", 0, 10, { Prefs.keyGap }, " dp") { Prefs.keyGap = it }
        slider("Скругление", 0, 24, { Prefs.radius }, " dp") { Prefs.radius = it }
        title("Одна рука")
        chips(listOf("Выкл", "Слева", "Справа"), { Prefs.oneHand }) { Prefs.oneHand = it; ime.liveRefresh() }

        title("Жесты и ввод")
        flag("Ввод свайпом по буквам", { Prefs.glide }) { Prefs.glide = it }
        flag("Свайп вверх по клавише: цифра", { Prefs.swipeUp }) { Prefs.swipeUp = it }
        flag("Свайп влево по ⌫: удалить слово", { Prefs.delSwipe }) { Prefs.delSwipe = it }
        flag("Подсказки слов", { Prefs.suggestions }) { Prefs.suggestions = it }
        flag("Премиум-эмодзи сразу в поле (иначе в композер)", { Prefs.premiumDirect }) { Prefs.premiumDirect = it }
        flag("Автозамена опечаток", { Prefs.autoCorrect }) { Prefs.autoCorrect = it }
        title("Вибрация")
        chips(listOf("Выкл", "Лёгкая", "Средняя", "Сильная"), { Prefs.haptic }) { Prefs.haptic = it }

        title("Отправка rich-поста")
        chips(listOf("Через инлайн (@бот)", "Business (без «via»)"), { if (Prefs.sendMode == "business") 1 else 0 }) {
            Prefs.sendMode = if (it == 1) "business" else "inline"
        }
        col.addView(chip(ime, "Все настройки…", th, true, 13f) { ime.openSettings() }.also {
            it.layoutParams = LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).also { lp -> lp.topMargin = ime.dp(12) }
        })
    }
}
