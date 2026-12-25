package app.richpost.keyboard

import android.graphics.Bitmap
import android.graphics.drawable.BitmapDrawable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ImageSpan
import android.widget.TextView

/** Картинки премиум-эмодзи по их id: превью берём с сервера, показываем вместо символа-заменителя. */
object EmojiImages {
    /** id эмодзи -> file_id превью. Заполняется паками и запросом /api/kb/emoji_info. */
    val thumbIds = HashMap<String, String>()
    private val bitmaps = HashMap<String, Bitmap>()
    private val pending = HashSet<String>()

    fun bitmap(id: String): Bitmap? = bitmaps[id]

    /** Загружает недостающие картинки. onReady вызывается в главном потоке после каждой загруженной. */
    fun ensure(ids: Collection<String>, onReady: () -> Unit) {
        val need = ids.filter { !bitmaps.containsKey(it) && pending.add(it) }
        if (need.isEmpty()) return
        fun loadThumbs() {
            for (id in need) {
                val t = thumbIds[id]
                if (t == null) { pending.remove(id); continue }
                Api.thumb(t) { bmp ->
                    pending.remove(id)
                    if (bmp != null) { bitmaps[id] = bmp; onReady() }
                }
            }
        }
        val unknown = need.filter { !thumbIds.containsKey(it) }
        if (unknown.isEmpty()) loadThumbs()
        else Api.emojiInfo(unknown) { m ->
            if (m != null) thumbIds.putAll(m)
            loadThumbs()
        }
    }

    /** Заменяет символы эмодзи в тексте картинками (только теми, что уже загружены). */
    fun apply(text: SpannableStringBuilder, marks: List<Mark>, sizePx: Int) {
        for (m in marks) {
            if (m.kind != "e") continue
            val b = bitmaps[m.v] ?: continue
            val s = m.s.coerceIn(0, text.length)
            val e = m.e.coerceIn(0, text.length)
            if (e <= s) continue
            val dr = BitmapDrawable(Prefs.appCtx.resources, b)
            dr.setBounds(0, 0, sizePx, sizePx)
            text.setSpan(ImageSpan(dr, ImageSpan.ALIGN_BOTTOM), s, e, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
    }
}

/** Показывает текст с сохранённым форматом и картинками премиум-эмодзи (для буфера обмена). */
object RichText {
    fun bind(tv: TextView, text: String, marks: List<Mark>, accent: Int) {
        if (marks.isEmpty()) { tv.text = text; return }
        val d = Draft()
        d.sb.append(text)
        d.marks.addAll(marks)
        val ids = marks.filter { it.kind == "e" }.map { it.v }
        fun draw() {
            val sp = d.toSpannable(accent, false)
            EmojiImages.apply(sp, d.marks, (tv.textSize * 1.3f).toInt())
            tv.text = sp
        }
        draw()
        if (ids.isNotEmpty()) EmojiImages.ensure(ids) { draw() }
    }
}
