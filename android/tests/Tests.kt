import app.richpost.keyboard.HtmlClip
import app.richpost.keyboard.Mark
import app.richpost.keyboard.Suggest
import app.richpost.keyboard.TextCtx
import app.richpost.keyboard.TelegramHtml
import java.io.File
import java.util.Random
import kotlin.math.acos
import kotlin.math.hypot
import kotlin.math.max

var failures = 0
fun check(ok: Boolean, what: String) { if (ok) println("  ok   $what") else { failures++; println("  FAIL $what") } }

fun main(args: Array<String>) {
    val assets = File(args[0])
    val dir = File.createTempFile("t9test", "").also { it.delete(); it.mkdirs() }
    val s = Suggest(dir) { l -> File(assets, "words_$l.txt").readLines() }

    println("Т9: следующее слово")
    check(s.complete("ru", "", "привет", null, listOf(), 3).first() == "как", "после «привет» первым идёт «как»")
    check(s.complete("ru", "", "дела", "как", listOf("привет"), 3).contains("что"), "после «как дела» есть «что»")
    check(s.complete("ru", "", "что", "дела", listOf("привет", "как", "дела"), 3).take(2).contains("делаешь"),
        "после «привет как дела что» среди первых двух «делаешь»")
    check(!s.complete("ru", "", "что", "дела", listOf("привет", "как", "дела"), 5).contains("как"), "уже написанные слова не предлагаются")
    check(s.complete("ru", "де", "что", "дела", listOf("привет"), 3).first() == "делаешь", "«де» после «что» → «делаешь»")

    println("Т9: всегда три слова")
    check(s.complete("ru", "", null, null, listOf(), 3, true).size == 3, "в начале фразы три слова")
    check(s.complete("ru", "", null, null, listOf(), 3, true).all { it.first().isUpperCase() }, "в начале фразы они с заглавной")
    check(s.complete("ru", "", "хмм", null, listOf(), 3, false).size == 3, "в середине фразы без пар всё равно три слова")

    println("Контекст текста (регрессия: сбой после автозамены)")
    val short = try { TextCtx.contextOf("the", "thee"); true } catch (e: Throwable) { false }
    check(short, "слово длиннее текста (после автозамены) не вызывает исключение")
    check(TextCtx.contextOf("привет как дела что", "что").prev == "дела", "предыдущее слово найдено")
    check(TextCtx.contextOf("Привет. Как", "Как").sentenceStart, "после точки начало предложения")
    check(TextCtx.contextOf("", "").sentenceStart, "пустое поле: начало предложения")

    println("Т9: обучение и автозамена")
    check(s.correct("en", "teh") == "the", "«teh» → «the»")
    s.accept("en", "teh")
    check(s.correct("en", "teh") == null, "после отката слово больше не исправляется")
    s.learn("en", "zorbfly", "the", null, listOf())
    check(!s.isKnown("en", "zorbfly"), "новое слово не запоминается с первого раза")
    s.learn("en", "zorbfly", "the", null, listOf())
    check(s.isKnown("en", "zorbfly"), "запоминается со второго")

    println("Ввод свайпом (симуляция, ЙЦУКЕН)")
    val w = 1080f; val u = w / 11.5f; val keyH = 150f; val cell = keyH + 12f
    val rows = listOf("йцукенгшщзх", "фывапролджэ", "ячсмитьбю")
    val centers = HashMap<String, FloatArray>()
    for ((ri, r) in rows.withIndex()) {
        val x0 = if (ri < 2) (w - 11 * u) / 2 else (w - 11.5f * u) / 2 + 1.25f * u
        for ((i, ch) in r.withIndex()) centers[ch.toString()] = floatArrayOf(x0 + (i + 0.5f) * u, 12f + ri * cell + keyH / 2)
    }
    fun nearest(x: Float, y: Float): String = centers.minByOrNull { hypot(x - it.value[0], y - it.value[1]) }!!.key
    val rnd = Random(7)
    fun simulate(word: String, noise: Float): Triple<String, String, FloatArray> {
        val ctrl = ArrayList<FloatArray>()
        for (ch in word) { val c = centers[ch.toString()] ?: continue; if (ctrl.isEmpty() || ctrl.last()[0] != c[0] || ctrl.last()[1] != c[1]) ctrl.add(c) }
        val pts = ArrayList<FloatArray>()
        for (i in 0 until ctrl.size - 1) {
            val a = ctrl[i]; val b = ctrl[i + 1]
            val n = max(2, (hypot(b[0] - a[0], b[1] - a[1]) / 12f).toInt())
            for (k in 0 until n) pts.add(floatArrayOf(a[0] + (b[0] - a[0]) * k / n + rnd.nextGaussian().toFloat() * noise, a[1] + (b[1] - a[1]) * k / n + rnd.nextGaussian().toFloat() * noise))
        }
        pts.add(ctrl.last())
        val seq = StringBuilder(); var last = ""
        for (p in pts) { val k = nearest(p[0], p[1]); if (k != last) { seq.append(k); last = k } }
        val corners = StringBuilder()
        for (i in 3 until pts.size - 3) {
            val v1x = pts[i][0] - pts[i - 3][0]; val v1y = pts[i][1] - pts[i - 3][1]
            val v2x = pts[i + 3][0] - pts[i][0]; val v2y = pts[i + 3][1] - pts[i][1]
            val l1 = hypot(v1x, v1y); val l2 = hypot(v2x, v2y); if (l1 < 1f || l2 < 1f) continue
            if (acos(((v1x * v2x + v1y * v2y) / (l1 * l2)).coerceIn(-1f, 1f)) > 1.0f) { val k = nearest(pts[i][0], pts[i][1]); if (corners.isEmpty() || corners.last().toString() != k) corners.append(k) }
        }
        val flat = FloatArray(pts.size * 2); for ((i, p) in pts.withIndex()) { flat[2 * i] = p[0]; flat[2 * i + 1] = p[1] }
        return Triple(seq.toString(), corners.toString(), flat)
    }
    val words = listOf("привет", "как", "дела", "делаешь", "пакет", "спасибо", "хорошо", "сегодня", "работа", "сейчас", "пока", "увидимся", "что", "нового", "давай", "завтра", "вечером", "позвони", "люблю", "скучаю")
    for ((noise, need) in listOf(0.10f to 95, 0.25f to 85)) {
        var ok = 0; var tot = 0; var inTop5 = 0
        for (word in words) for (rep in 0 until 5) {
            val (seq, cor, path) = simulate(word, noise * u)
            val list = s.glide("ru", seq, cor, 5, path = path, centers = centers, unit = u)
            tot++; if (list.firstOrNull() == word) ok++; if (word in list) inTop5++
        }
        check(ok * 100 / tot >= need, "шум ${noise}: первый вариант верен в $ok/$tot (нужно ≥$need%), в пятёрке $inTop5/$tot")
    }
    check(s.glide("ru", "ъъ", "", 5).isNotEmpty(), "жест без словарных совпадений всё равно что-то возвращает")

    println("Разбор HTML буфера (формат Telegram)")
    val r = HtmlClip.parse("Привет <animated-emoji data-document-id=\"5368324170671202286\">😀</animated-emoji> <b>жирный</b> и <spoiler>секрет</spoiler><br>вторая <i>строка</i>")
    check(r.text == "Привет 😀 жирный и секрет\nвторая строка", "текст собран")
    check(r.marks.any { it.kind == "e" && it.v == "5368324170671202286" && it.s == 7 && it.e == 9 }, "премиум-эмодзи с id и позицией")
    check(r.marks.any { it.kind == "b" } && r.marks.any { it.kind == "sp" } && r.marks.any { it.kind == "i" }, "жирный, спойлер, курсив")
    val q = HtmlClip.parse("<blockquote>цитата<br>две строки</blockquote><br>после &amp; &lt;тег&gt;")
    check(q.text == "> цитата\n> две строки\nпосле & <тег>", "цитата и сущности без лишней пустой строки")

    println("Клавиатура → HTML для вставки в Telegram → обратно")
    val text = "Привет 😀 жирный\n> цитата\n- пункт\n# Заголовок\nконец"
    val e = text.indexOf("😀")
    val marks = listOf(Mark("e", e, e + 2, "5368324170671202286"), Mark("b", e + 3, e + 9), Mark("sp", text.indexOf("конец"), text.length))
    val html = TelegramHtml.build(text, marks)
    check(html.contains("<animated-emoji data-document-id=\"5368324170671202286\">😀</animated-emoji>"), "эмодзи в формате Telegram")
    check(html.contains("<spoiler>конец</spoiler>") && html.contains("<blockquote>цитата</blockquote>"), "спойлер и цитата")
    val back = HtmlClip.parse(html)
    check(back.marks.any { it.kind == "e" && it.v == "5368324170671202286" }, "id эмодзи переживает круг туда и обратно")

    println(if (failures == 0) "\nВсе проверки пройдены" else "\nПровалено проверок: $failures")
    if (failures > 0) System.exit(1)
}
