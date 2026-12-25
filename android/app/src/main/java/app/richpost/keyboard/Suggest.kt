package app.richpost.keyboard

import java.io.File
import java.util.Locale
import java.util.concurrent.Executors

/**
 * Умные подсказки (Т9), автозамена и ввод свайпом. Всё работает на устройстве.
 *
 * Словарь = большой частотный список + то, что вы печатаете:
 *  • слова с частотой и «свежестью» (недавние слова выше);
 *  • пары и тройки слов («что-то → дальше»);
 *  • контекст: какие слова вы употребляете рядом. Поэтому, если вы пишете на определённую тему, подсказки
 *    подстраиваются под неё;
 *  • правильное написание: новое слово попадает в словарь только после второго употребления,
 *    а слова, которые вы вернули после автозамены, больше не исправляются.
 */
class Suggest(private val dir: File, private val loader: ((String) -> List<String>)? = null) {

    private class LangData(val seed: HashMap<String, Int>) {
        val user = HashMap<String, Int>()
        val last = HashMap<String, Int>()                     // слово -> «время» последнего ввода
        val bi = HashMap<String, HashMap<String, Int>>()      // prev -> next
        val tri = HashMap<String, HashMap<String, Int>>()     // "prev2 prev" -> next
        val ctx = HashMap<String, HashMap<String, Int>>()     // слово контекста -> слова рядом
        val pending = HashMap<String, Int>()                  // слова, которые встретились один раз
        val sbi = HashMap<String, HashMap<String, Int>>()     // встроенные пары слов из разговорных фраз
        val stri = HashMap<String, HashMap<String, Int>>()    // встроенные тройки слов
        val starts = HashMap<String, Int>()                   // слова, с которых начинаются фразы
        val common = ArrayList<String>()                      // самые частые слова (запасной вариант подсказок)
        val byFirst = HashMap<Char, ArrayList<String>>()      // для ввода свайпом
        var tick = 0
        var loaded = false
        var dirty = 0
    }

    private val data = HashMap<String, LangData>()
    private val io = Executors.newSingleThreadExecutor { r -> Thread(r, "suggest-io").also { it.isDaemon = true } }

    private fun norm(w: String) = w.replace('ё', 'е')

    private fun seedWords(l: String): List<String> {
        loader?.let { return it(l) }
        try {
            Prefs.appCtx.assets.open("words_$l.txt").bufferedReader(Charsets.UTF_8).use { r ->
                val list = r.readLines().filter { it.isNotEmpty() }
                if (list.size > 1000) return list
            }
        } catch (_: Throwable) {
        }
        return (if (l == "ru") Seed.RU else Seed.EN).split(" ").filter { it.isNotEmpty() }
    }

    @Synchronized
    private fun lang(l: String): LangData {
        val d = data.getOrPut(l) {
            val words = seedWords(l)
            val m = HashMap<String, Int>(words.size * 2)
            for ((i, w) in words.withIndex()) if (!m.containsKey(w)) m[w] = 100000 / (i + 20)
            LangData(m)
        }
        if (!d.loaded) {
            d.loaded = true
            load(l, d)
            seedPhrases(l, d)
            d.common.addAll(seedWords(l).filter { it.length >= 2 }.take(40))
            for (w in d.seed.keys) d.byFirst.getOrPut(norm(w)[0]) { ArrayList() }.add(w)
            for (w in d.user.keys) if (!d.seed.containsKey(w)) d.byFirst.getOrPut(norm(w)[0]) { ArrayList() }.add(w)
        }
        return d
    }

    private val wordRe = Regex("[\\p{L}'’]+")

    private fun seedPhrases(l: String, d: LangData) {
        for (ph in if (l == "ru") Phrases.RU else Phrases.EN) {
            val w = wordRe.findAll(ph.lowercase(Locale.ROOT)).map { it.value }.toList()
            if (w.isNotEmpty()) d.starts[w[0]] = (d.starts[w[0]] ?: 0) + 1
            for (i in 0 until w.size - 1) {
                d.sbi.getOrPut(w[i]) { HashMap() }.let { it[w[i + 1]] = (it[w[i + 1]] ?: 0) + 1 }
                if (i + 2 < w.size) d.stri.getOrPut(w[i] + " " + w[i + 1]) { HashMap() }.let { it[w[i + 2]] = (it[w[i + 2]] ?: 0) + 1 }
            }
        }
    }

    fun preload(langs: List<String>) {
        Thread { for (l in langs) try { lang(l) } catch (_: Throwable) { } }.start()
    }

    private fun readPairs(f: File, cols: Int, put: (List<String>, Int) -> Unit) {
        if (!f.exists()) return
        f.forEachLine { line ->
            val p = line.split("\t")
            if (p.size == cols + 1) p[cols].toIntOrNull()?.let { put(p.subList(0, cols), it) }
        }
    }

    private fun load(l: String, d: LangData) {
        try {
            readPairs(File(dir, "words_$l.txt"), 1) { k, c -> d.user[k[0]] = c }
            readPairs(File(dir, "bi_$l.txt"), 2) { k, c -> d.bi.getOrPut(k[0]) { HashMap() }[k[1]] = c }
            readPairs(File(dir, "tri_$l.txt"), 2) { k, c -> d.tri.getOrPut(k[0]) { HashMap() }[k[1]] = c }
            readPairs(File(dir, "ctx_$l.txt"), 2) { k, c -> d.ctx.getOrPut(k[0]) { HashMap() }[k[1]] = c }
        } catch (_: Throwable) {
        }
    }

    private fun nestedText(m: HashMap<String, HashMap<String, Int>>, limit: Int): String {
        val sb = StringBuilder()
        var n = 0
        for ((a, inner) in m) for ((b, c) in inner) { if (n++ < limit) sb.append(a).append('\t').append(b).append('\t').append(c).append('\n') }
        return sb.toString()
    }

    /** Снимок данных делаем под блокировкой (быстро), а запись файлов уходит в фоновый поток. */
    fun flush(wait: Boolean = false) {
        val jobs = ArrayList<Pair<File, String>>()
        synchronized(this) {
            for ((l, d) in data) {
                if (d.dirty == 0) continue
                d.dirty = 0
                val top = d.user.entries.sortedByDescending { it.value }.take(6000)
                jobs.add(Pair(File(dir, "words_$l.txt"), top.joinToString("\n") { it.key + "\t" + it.value }))
                jobs.add(Pair(File(dir, "bi_$l.txt"), nestedText(d.bi, 14000)))
                jobs.add(Pair(File(dir, "tri_$l.txt"), nestedText(d.tri, 14000)))
                jobs.add(Pair(File(dir, "ctx_$l.txt"), nestedText(d.ctx, 20000)))
            }
        }
        if (jobs.isEmpty()) return
        val task = Runnable { for ((f, t) in jobs) try { f.writeText(t) } catch (_: Throwable) { } }
        if (wait) task.run() else io.execute(task)
    }

    fun clearLearned() {
        data.clear()
        for (f in dir.listFiles() ?: emptyArray())
            if (f.name.startsWith("words_") || f.name.startsWith("bi_") || f.name.startsWith("tri_") || f.name.startsWith("ctx_")) f.delete()
    }

    fun isKnown(l: String, word: String): Boolean {
        val d = lang(l)
        val w = word.lowercase(Locale.ROOT)
        return d.seed.containsKey(w) || d.user.containsKey(w)
    }

    /** Пользователь вернул своё слово после автозамены: больше его не исправляем. */
    fun accept(l: String, word: String) {
        val w = word.lowercase(Locale.ROOT)
        if (w.length < 2) return
        val d = lang(l)
        val isNew = !d.seed.containsKey(w) && !d.user.containsKey(w)
        d.user[w] = maxOf(d.user[w] ?: 0, 3)
        d.pending.remove(w)
        if (isNew) d.byFirst.getOrPut(norm(w)[0]) { ArrayList() }.add(w)
        d.dirty++
        flush()
    }

    /**
     * Запоминаем слово. prev/prev2 — два слова перед ним, context — слова рядом (о чём пишем).
     * Незнакомое слово попадает в словарь только со второго раза: так опечатки не засоряют подсказки.
     */
    fun learn(l: String, word: String, prev: String?, prev2: String?, context: List<String>) {
        val w = word.lowercase(Locale.ROOT)
        if (w.length < 2 || w.length > 24) return
        val d = lang(l)
        val known = d.seed.containsKey(w) || d.user.containsKey(w)
        if (!known) {
            val c = (d.pending[w] ?: 0) + 1
            if (c < 2) { d.pending[w] = c; return }
            d.pending.remove(w)
            d.byFirst.getOrPut(norm(w)[0]) { ArrayList() }.add(w)
        }
        d.user[w] = (d.user[w] ?: 0) + 1
        d.last[w] = ++d.tick
        val p1 = prev?.lowercase(Locale.ROOT)
        if (p1 != null && p1.length >= 2) {
            d.bi.getOrPut(p1) { HashMap() }.let { it[w] = (it[w] ?: 0) + 1 }
            val p2 = prev2?.lowercase(Locale.ROOT)
            if (p2 != null && p2.length >= 2) d.tri.getOrPut("$p2 $p1") { HashMap() }.let { it[w] = (it[w] ?: 0) + 1 }
        }
        if (w.length >= 3) for (r in context.takeLast(6)) {
            if (r.length >= 3 && r != w) d.ctx.getOrPut(r) { HashMap() }.let { it[w] = (it[w] ?: 0) + 1 }
        }
        d.dirty++
        if (d.dirty >= 40) flush()
    }

    private fun base(d: LangData, w: String): Int {
        var s = (d.seed[w] ?: 0) + 300 * (d.user[w] ?: 0)
        val t = d.last[w]
        if (t != null && d.tick - t < 300) s += 400
        return s
    }

    private fun match(s: String, like: String): String =
        if (like.isNotEmpty() && like[0].isUpperCase()) s.replaceFirstChar { it.uppercase() } else s

    /** Вес слова w после prev2 prev: ваши пары/тройки сильнее встроенных. */
    private class Follow(d: LangData, prev: String?, prev2: String?) {
        val bi = prev?.let { d.bi[it] }
        val sbi = prev?.let { d.sbi[it] }
        val tri = if (prev != null && prev2 != null) d.tri["$prev2 $prev"] else null
        val stri = if (prev != null && prev2 != null) d.stri["$prev2 $prev"] else null
        // встроенные фразы: вес растёт плавно (логарифм), чтобы частые пары не заглушали более точные тройки
        private fun lg(c: Int): Double = Math.log(1.0 + c) / Math.log(2.0)
        fun weight(w: String): Int =
            600 * (tri?.get(w) ?: 0) + (220 * lg(stri?.get(w) ?: 0)).toInt() + 250 * (bi?.get(w) ?: 0) + (90 * lg(sbi?.get(w) ?: 0)).toInt()
    }

    /**
     * Подсказки: дополнение набираемого слова или (если prefix пуст) предсказание следующего.
     * Следующее слово берётся из ваших и встроенных пар и троек слов. Слова, которые вы только что написали,
     * повторно не предлагаются. Тема (context) только уточняет порядок, но не подмешивает случайные слова.
     */
    fun complete(l: String, prefix: String, prev: String?, prev2: String?, context: List<String>, n: Int, sentenceStart: Boolean = false): List<String> {
        val d = lang(l)
        val p = prefix.lowercase(Locale.ROOT)
        val p1 = prev?.lowercase(Locale.ROOT)
        val p2 = prev2?.lowercase(Locale.ROOT)
        val f = Follow(d, p1, p2)
        val ctxMaps = context.takeLast(8).mapNotNull { d.ctx[it] }
        fun ctxBoost(w: String): Int { var s = 0; for (m in ctxMaps) s += 60 * (m[w] ?: 0); return s }
        if (p.isEmpty()) {
            val used = HashSet<String>()
            for (c in context.takeLast(5)) used.add(c)
            p1?.let { used.add(it) }
            p2?.let { used.add(it) }
            val cand = HashSet<String>()
            f.tri?.let { cand.addAll(it.keys) }
            f.stri?.let { cand.addAll(it.keys) }
            f.bi?.let { cand.addAll(it.keys) }
            f.sbi?.let { cand.addAll(it.keys) }
            val scored = ArrayList<Pair<String, Int>>()
            for (w in cand) {
                if (w in used && (f.bi?.get(w) ?: 0) < 3) continue
                scored.add(Pair(w, f.weight(w) + base(d, w) / 80 + ctxBoost(w)))
            }
            scored.sortByDescending { it.second }
            val res = ArrayList<String>(scored.take(n).map { it.first })
            if (res.size < n) {
                // всегда три слова: в начале фразы её частые начала, иначе самые частые слова
                val pool: List<String> = if (sentenceStart) d.starts.entries.sortedByDescending { it.value }.map { it.key } else d.common
                for (w in pool) { if (res.size >= n) break; if (w !in used && w !in res) res.add(w) }
            }
            return if (sentenceStart) res.map { it.replaceFirstChar { c -> c.uppercase() } } else res
        }
        val scored = ArrayList<Pair<String, Int>>()
        val seen = HashSet<String>()
        fun consider(w: String) {
            if (w == p || !w.startsWith(p) || !seen.add(w)) return
            scored.add(Pair(w, base(d, w) + f.weight(w) + ctxBoost(w)))
        }
        for (w in d.seed.keys) consider(w)
        for (w in d.user.keys) consider(w)
        scored.sortByDescending { it.second }
        return scored.take(n).map { match(it.first, prefix) }
    }

    private fun ed1(a: String, b: String): Boolean {
        if (a == b) return false
        val la = a.length
        val lb = b.length
        if (kotlin.math.abs(la - lb) > 1) return false
        if (la == lb) {
            var diff = -1
            var count = 0
            for (i in 0 until la) if (a[i] != b[i]) { if (count == 0) diff = i; count++ }
            if (count == 1) return true
            if (count == 2 && diff + 1 < la && a[diff] == b[diff + 1] && a[diff + 1] == b[diff]) return true
            return false
        }
        val (s, t) = if (la < lb) Pair(a, b) else Pair(b, a)
        var i = 0
        while (i < s.length && s[i] == t[i]) i++
        return s.substring(i) == t.substring(i + 1)
    }

    /** Исправление опечатки: только если слова нет в словаре и вы не писали его раньше. */
    fun correct(l: String, word: String): String? {
        if (word.length < 3) return null
        val d = lang(l)
        val w = word.lowercase(Locale.ROOT)
        if (d.seed.containsKey(w) || d.user.containsKey(w) || d.pending.containsKey(w)) return null
        var best: String? = null
        var bestScore = 0
        for (c in d.seed.keys) if (ed1(w, c)) { val s = base(d, c); if (s > bestScore) { bestScore = s; best = c } }
        for (c in d.user.keys) if (ed1(w, c)) { val s = base(d, c); if (s > bestScore) { bestScore = s; best = c } }
        return best?.let { match(it, word) }
    }

    private fun lcs(a: String, b: String): Int {
        val prev = IntArray(b.length + 1)
        val cur = IntArray(b.length + 1)
        for (i in 1..a.length) {
            for (j in 1..b.length) cur[j] = if (a[i - 1] == b[j - 1]) prev[j - 1] + 1 else maxOf(prev[j], cur[j - 1])
            System.arraycopy(cur, 0, prev, 0, cur.size)
        }
        return prev[b.length]
    }

    /** Равномерно пересэмплирует ломаную [x0,y0,x1,y1,…] в n точек. */
    private fun resample(p: FloatArray, n: Int): FloatArray {
        val m = p.size / 2
        val out = FloatArray(n * 2)
        if (m == 0) return out
        if (m == 1) { for (i in 0 until n) { out[2 * i] = p[0]; out[2 * i + 1] = p[1] }; return out }
        val seg = FloatArray(m - 1)
        var total = 0f
        for (i in 0 until m - 1) { seg[i] = Math.hypot((p[2 * i + 2] - p[2 * i]).toDouble(), (p[2 * i + 3] - p[2 * i + 1]).toDouble()).toFloat(); total += seg[i] }
        var k = 0
        var acc = 0f
        for (j in 0 until n) {
            val target = if (total < 1e-3f) 0f else total * j / (n - 1)
            while (k < m - 2 && acc + seg[k] < target) { acc += seg[k]; k++ }
            val t = if (seg[k] > 1e-3f) ((target - acc) / seg[k]).coerceIn(0f, 1f) else 0f
            out[2 * j] = p[2 * k] + (p[2 * k + 2] - p[2 * k]) * t
            out[2 * j + 1] = p[2 * k + 1] + (p[2 * k + 3] - p[2 * k + 1]) * t
        }
        return out
    }

    /** Насколько путь пальца отличается от «идеального» пути слова по центрам клавиш (в ширинах клавиши). */
    private fun shapeCost(user: FloatArray, word: String, centers: Map<String, FloatArray>, unit: Float): Float? {
        val ctrl = ArrayList<Float>()
        var last: FloatArray? = null
        for (ch in word) {
            val c = centers[ch.toString()] ?: return null
            if (last == null || last[0] != c[0] || last[1] != c[1]) { ctrl.add(c[0]); ctrl.add(c[1]); last = c }
        }
        if (ctrl.size < 4) return null
        val n = user.size / 2
        val ideal = resample(ctrl.toFloatArray(), n)
        var sum = 0.0
        for (i in 0 until n) sum += Math.hypot((user[2 * i] - ideal[2 * i]).toDouble(), (user[2 * i + 1] - ideal[2 * i + 1]).toDouble())
        return (sum / n / unit).toFloat()
    }

    /**
     * Ввод свайпом. seq — буквы клавиш по пути пальца, corners — буквы в точках поворота,
     * path/centers/unit — сам путь и геометрия клавиатуры: слово выбирается по сходству формы пути
     * (как делают клавиатуры со свайпом), а частота слов, ваши фразы и контекст помогают выбрать между похожими.
     * Всегда возвращает несколько вариантов; если словарь ничего не нашёл, вернётся сама последовательность.
     */
    fun glide(
        l: String, seq: String, corners: String, n: Int,
        context: List<String> = emptyList(), prev: String? = null, prev2: String? = null,
        path: FloatArray? = null, centers: Map<String, FloatArray>? = null, unit: Float = 0f
    ): List<String> {
        if (seq.isEmpty()) return emptyList()
        val d = lang(l)
        val s = norm(seq.lowercase(Locale.ROOT))
        val cs = norm(corners.lowercase(Locale.ROOT))
        val first = s[0]
        val last = s[s.length - 1]
        val f = Follow(d, prev?.lowercase(Locale.ROOT), prev2?.lowercase(Locale.ROOT))
        val ctxMaps = context.takeLast(8).mapNotNull { d.ctx[it] }
        fun boost(w: String): Int { var b = f.weight(w); for (m in ctxMaps) b += 60 * (m[w] ?: 0); return b }
        fun collapse(w: String): String {
            val sb = StringBuilder()
            for (ch in norm(w)) if (sb.isEmpty() || sb[sb.length - 1] != ch) sb.append(ch)
            return sb.toString()
        }
        fun subseq(c: String): Boolean {
            var i = 0
            for (ch in s) if (i < c.length && c[i] == ch) i++
            return i == c.length
        }
        val geo = path != null && centers != null && unit > 0f && path.size >= 8
        val user = if (geo) resample(path!!, 24) else null
        val cand = d.byFirst[first] ?: emptyList<String>()
        val scored = ArrayList<Pair<String, Double>>()
        for (w in cand) {
            if (w.length < 2) continue
            val nw = norm(w)
            val c = collapse(w)
            val sub = subseq(c)
            val endOk = nw[nw.length - 1] == last
            if (!sub && !(geo && endOk)) continue
            var missing = 0
            for (ch in cs) if (!c.contains(ch)) missing++
            val freq = 300.0 * Math.log(1.0 + base(d, w) + boost(w))
            var sc = freq - 200.0 * missing
            val cost = if (geo) shapeCost(user!!, nw, centers!!, unit) else null
            sc += if (cost != null) -2500.0 * cost else -6.0 * (s.length - c.length) - 300.0
            if (!sub) sc -= 300.0
            if (!endOk) sc -= 600.0
            scored.add(Pair(w, sc))
        }
        scored.sortByDescending { it.second }
        val out = LinkedHashSet<String>()
        for (p in scored) { if (out.size >= n) break; out.add(p.first) }
        if (out.size < n) {
            // угадываем по наибольшей общей подпоследовательности
            val fuzzy = ArrayList<Pair<String, Int>>()
            for (w in cand) {
                if (w.length < 2 || w in out) continue
                val nw = norm(w)
                val common = lcs(nw, s)
                if (common < 2 || common < nw.length * 0.6) continue
                fuzzy.add(Pair(w, common * 400 - kotlin.math.abs(nw.length - s.length) * 40 + base(d, w) / 8 + boost(w) / 4 + (if (nw[nw.length - 1] == last) 300 else 0)))
            }
            fuzzy.sortByDescending { it.second }
            for (p in fuzzy) { if (out.size >= n) break; out.add(p.first) }
        }
        if (out.isEmpty()) out.add(s)   // словарь не помог: оставляем то, что провели
        return out.toList()
    }
}
