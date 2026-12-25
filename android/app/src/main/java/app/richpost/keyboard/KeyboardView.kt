package app.richpost.keyboard

import android.content.Context
import android.graphics.*
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import java.io.File
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min

/**
 * Клавиатура, нарисованная на Canvas: быстро, без сотен View.
 * Поддерживает мультитач, долгое нажатие (альтернативные символы), повтор Backspace,
 * движение пальцем по пробелу (перемещение курсора), увеличенный предпросмотр клавиши.
 */
class KeyboardView(ctx: Context) : View(ctx) {

    interface Listener {
        fun onKey(key: Key)
        fun onAlt(text: String)
        fun onRepeat(key: Key)
        fun onSpaceSwipe(steps: Int)
        /** true — долгое нажатие обработано снаружи (переключатель языков и т.п.). */
        fun onLongPress(key: Key): Boolean
        fun onPressFeedback(key: Key)
        /** Ввод свайпом: буквы клавиш по пути пальца и буквы в точках поворота. */
        fun onGlide(seq: String, corners: String, path: FloatArray, centers: Map<String, FloatArray>, unit: Float)
        /** Свайп влево по Backspace: удалить слово. */
        fun onDeleteWord()
    }

    var listener: Listener? = null
    var rows: List<KRow> = emptyList()
        set(v) { field = v; layoutDirty = true; requestLayout(); invalidate() }
    var shift = 0
        set(v) { if (field != v) { field = v; invalidate() } }
    var spaceLabel = ""
        set(v) { field = v; invalidate() }

    private var theme = Themes.current()
    private val d = ctx.resources.displayMetrics.density
    private var layoutDirty = true
    private var bg: Bitmap? = null

    private class KR(val key: Key, val r: RectF, val row: Int)
    private val krs = ArrayList<KR>()

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val txt = Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER; typeface = Typeface.DEFAULT }
    private val hintP = Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.RIGHT }
    private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND }
    private val path = Path()

    private inner class T(val id: Int, var kr: KR?, val downX: Float, val downY: Float) {
        val firstKey: Key? = kr?.key
        var glide = false
        val pts = ArrayList<PointF>()
        var delAnchor = downX
        var delStep = 36f
        var alts: List<String>? = null
        var altIdx = 0
        var altLeft = 0f
        var altItemW = 0f
        var altTop = 0f
        var longDone = false
        var spaceX = downX
        var spaceMoved = false
        val longRun = Runnable { onLong(this) }
        val repRun = object : Runnable {
            override fun run() {
                kr?.let { listener?.onRepeat(it.key) }
                postDelayed(this, 45)
            }
        }
    }
    private val touches = HashMap<Int, T>()

    /** Высота клавиши в пикселях: не больше настройки и не больше ~42% высоты экрана на всю клавиатуру (альбомная ориентация). */
    private fun keyHpx(): Float {
        val pref = Prefs.keyHeight * d
        if (rows.isEmpty()) return pref
        val cap = resources.displayMetrics.heightPixels * 0.42f / rows.size - Prefs.keyGap * d
        return minOf(pref, maxOf(cap, 30f * d))
    }

    fun reload() {
        theme = Themes.current()
        loadBg()
        layoutDirty = true
        requestLayout()
        invalidate()
    }

    private fun loadBg() {
        bg = null
        if (!Prefs.bgImage || width <= 0 || height <= 0) return
        val f = File(context.filesDir, "kb_bg.jpg")
        if (!f.exists()) return
        try {
            val src = BitmapFactory.decodeFile(f.absolutePath) ?: return
            val scale = max(width.toFloat() / src.width, height.toFloat() / src.height)
            val w = (src.width * scale).toInt()
            val h = (src.height * scale).toInt()
            val scaled = Bitmap.createScaledBitmap(src, w, h, true)
            bg = Bitmap.createBitmap(scaled, (w - width) / 2, (h - height) / 2, width, height)
        } catch (_: Throwable) {
            bg = null
        }
    }

    override fun onMeasure(wSpec: Int, hSpec: Int) {
        val w = MeasureSpec.getSize(wSpec)
        val cell = keyHpx() + Prefs.keyGap * d
        val h = (rows.size * cell + Prefs.keyGap * d + Prefs.bottomPad * d).toInt()
        setMeasuredDimension(w, h)
    }

    override fun onSizeChanged(w: Int, h: Int, ow: Int, oh: Int) {
        layoutDirty = true
        loadBg()
    }

    private fun buildGeometry() {
        krs.clear()
        layoutDirty = false
        if (rows.isEmpty() || width == 0) return
        val total = width.toFloat()
        val usable = if (Prefs.oneHand == 0) total else total * 0.82f
        val xOff = if (Prefs.oneHand == 2) total - usable else 0f
        val keyH = keyHpx()
        val gap = Prefs.keyGap * d
        val cell = keyH + gap
        var maxSum = 0f
        for (r in rows) if (!r.fill) { var s = 0f; for (k in r.keys) s += k.weight; maxSum = max(maxSum, s) }
        if (maxSum == 0f) maxSum = 10f
        for ((ri, r) in rows.withIndex()) {
            var sum = 0f
            for (k in r.keys) sum += k.weight
            val unit = if (r.fill) usable / sum else usable / maxSum
            var x = xOff + (usable - sum * unit) / 2f
            val top = gap + ri * cell
            for (k in r.keys) {
                val kw = k.weight * unit
                krs.add(KR(k, RectF(x + gap / 2f, top, x + kw - gap / 2f, top + keyH), ri))
                x += kw
            }
        }
    }

    private fun hit(x: Float, y: Float): KR? {
        if (layoutDirty) buildGeometry()
        if (krs.isEmpty()) return null
        val cell = keyHpx() + Prefs.keyGap * d
        val row = (y / cell).toInt().coerceIn(0, rows.size - 1)
        var best: KR? = null
        var bestD = Float.MAX_VALUE
        for (kr in krs) {
            if (kr.row != row) continue
            val dx = if (x < kr.r.left) kr.r.left - x else if (x > kr.r.right) x - kr.r.right else 0f
            if (dx < bestD) { bestD = dx; best = kr }
        }
        return best
    }

    // ───────────── рисование ─────────────

    override fun onDraw(c: Canvas) {
        try { draw0(c) } catch (t: Throwable) { CrashLog.record("KeyboardView.onDraw", t) }
    }

    private fun draw0(c: Canvas) {
        c.drawColor(theme.bg)
        bg?.let {
            c.drawBitmap(it, 0f, 0f, null)
            c.drawColor(Color.argb((Prefs.bgDim * 2.55f).toInt().coerceIn(0, 255), 0, 0, 0))
        }
        if (layoutDirty) buildGeometry()
        val pressedKeys = HashSet<Key>()
        for (t in touches.values) t.kr?.let { pressedKeys.add(it.key) }
        for (kr in krs) drawKey(c, kr, kr.key in pressedKeys)
        for (t in touches.values) {
            if (t.glide) { drawTrail(c, t); continue }
            val kr = t.kr ?: continue
            val alts = t.alts
            if (alts != null) drawAltBar(c, t, alts)
            else if (Prefs.popup && kr.key.isChar) drawPopup(c, kr)
        }
    }

    private fun labelOf(k: Key): String = when {
        k.code == C.SPACE -> spaceLabel
        k.isChar && shift > 0 && k.label.length <= 2 -> k.label.uppercase()
        else -> k.label
    }

    private fun drawKey(c: Canvas, kr: KR, pressed: Boolean) {
        val k = kr.key
        val rad = Prefs.radius * d
        fill.color = when {
            pressed -> theme.pressed
            k.code == C.ENTER -> theme.accent
            k.special -> theme.special
            else -> theme.key
        }
        c.drawRoundRect(kr.r, rad, rad, fill)
        val cx = kr.r.centerX()
        val cy = kr.r.centerY()
        val ink = if (k.code == C.ENTER) Color.WHITE else theme.text
        val ts = Prefs.textScale / 100f
        when (k.code) {
            C.SHIFT, C.DEL, C.ENTER -> drawIcon(c, k.code, cx, cy, kr.r.height() * 0.2f * ts.coerceIn(0.8f, 1.3f), ink)
            C.LANG -> drawVec(c, R.drawable.ic_globe, cx, cy, kr.r.height() * 0.22f, ink)
            C.EMOJI -> drawVec(c, R.drawable.ic_smile, cx, cy, kr.r.height() * 0.22f, ink)
            else -> {
                val label = labelOf(k)
                txt.color = if (k.code == C.SPACE) theme.hint else ink
                txt.textSize = when {
                    k.code == C.SPACE -> kr.r.height() * 0.28f * ts
                    label.length > 2 -> kr.r.height() * 0.30f * ts
                    k.special -> kr.r.height() * 0.36f * ts
                    else -> kr.r.height() * 0.46f * ts
                }
                val ty = cy - (txt.descent() + txt.ascent()) / 2f
                c.drawText(label, cx, ty, txt)
            }
        }
        if (Prefs.showHints && k.isChar && k.alts.isNotEmpty() && k.alts[0].length == 1 && k.alts[0][0].isDigit()) {
            hintP.color = theme.hint
            hintP.textSize = kr.r.height() * 0.22f
            c.drawText(k.alts[0], kr.r.right - kr.r.width() * 0.1f, kr.r.top + kr.r.height() * 0.3f, hintP)
        } else if (Prefs.showHints && k.isChar && k.alts.isNotEmpty() && (k.code == '.'.code)) {
            hintP.color = theme.hint
            hintP.textSize = kr.r.height() * 0.24f
            c.drawText("…", kr.r.right - kr.r.width() * 0.1f, kr.r.top + kr.r.height() * 0.3f, hintP)
        }
    }

    private val vecCache = HashMap<Int, android.graphics.drawable.Drawable>()

    private fun drawVec(c: Canvas, res: Int, cx: Float, cy: Float, half: Float, color: Int) {
        val dr = vecCache.getOrPut(res) { context.resources.getDrawable(res, context.theme).mutate() }
        dr.setColorFilter(color, PorterDuff.Mode.SRC_IN)
        dr.setBounds((cx - half).toInt(), (cy - half).toInt(), (cx + half).toInt(), (cy + half).toInt())
        dr.draw(c)
    }

    private fun drawIcon(c: Canvas, code: Int, cx: Float, cy: Float, s: Float, color: Int) {
        stroke.color = color
        stroke.strokeWidth = max(2f, s * 0.22f)
        fill.color = color
        path.reset()
        when (code) {
            C.SHIFT -> {
                path.moveTo(cx, cy - s)
                path.lineTo(cx + s, cy)
                path.lineTo(cx + s * 0.45f, cy)
                path.lineTo(cx + s * 0.45f, cy + s * 0.9f)
                path.lineTo(cx - s * 0.45f, cy + s * 0.9f)
                path.lineTo(cx - s * 0.45f, cy)
                path.lineTo(cx - s, cy)
                path.close()
                if (shift > 0) {
                    c.drawPath(path, fill)
                    if (shift == 2) {
                        stroke.color = theme.bg
                        c.drawLine(cx - s * 0.25f, cy + s * 0.55f, cx + s * 0.25f, cy + s * 0.55f, stroke)
                    }
                } else c.drawPath(path, stroke)
            }
            C.DEL -> {
                path.moveTo(cx - s * 1.1f, cy)
                path.lineTo(cx - s * 0.5f, cy - s * 0.8f)
                path.lineTo(cx + s * 1.1f, cy - s * 0.8f)
                path.lineTo(cx + s * 1.1f, cy + s * 0.8f)
                path.lineTo(cx - s * 0.5f, cy + s * 0.8f)
                path.close()
                c.drawPath(path, stroke)
                c.drawLine(cx - s * 0.1f, cy - s * 0.3f, cx + s * 0.6f, cy + s * 0.3f, stroke)
                c.drawLine(cx + s * 0.6f, cy - s * 0.3f, cx - s * 0.1f, cy + s * 0.3f, stroke)
            }
            C.ENTER -> {
                path.moveTo(cx + s, cy - s * 0.8f)
                path.lineTo(cx + s, cy + s * 0.2f)
                path.lineTo(cx - s * 0.8f, cy + s * 0.2f)
                c.drawPath(path, stroke)
                path.reset()
                path.moveTo(cx - s * 0.25f, cy - s * 0.4f)
                path.lineTo(cx - s * 0.85f, cy + s * 0.2f)
                path.lineTo(cx - s * 0.25f, cy + s * 0.8f)
                c.drawPath(path, stroke)
            }
        }
    }

    private fun drawTrail(c: Canvas, t: T) {
        if (t.pts.size < 2) return
        path.reset()
        path.moveTo(t.pts[0].x, t.pts[0].y)
        for (i in 1 until t.pts.size) path.lineTo(t.pts[i].x, t.pts[i].y)
        stroke.color = (theme.accent and 0x00FFFFFF) or 0xC8000000.toInt()
        stroke.strokeWidth = 5f * d
        c.drawPath(path, stroke)
    }

    private fun drawPopup(c: Canvas, kr: KR) {
        val w = kr.r.width() * 1.35f
        val h = kr.r.height() * 1.25f
        val r = RectF(kr.r.centerX() - w / 2f, kr.r.top - h * 0.85f, kr.r.centerX() + w / 2f, kr.r.top + h * 0.15f)
        if (r.left < 0) r.offset(-r.left, 0f)
        if (r.right > width) r.offset(width - r.right, 0f)
        if (r.top < 0) r.offset(0f, -r.top)
        fill.color = blend(theme.key, theme.accent, 0.25f)
        val rad = Prefs.radius * d * 1.2f
        c.drawRoundRect(r, rad, rad, fill)
        txt.color = theme.text
        txt.textSize = h * 0.5f
        c.drawText(labelOf(kr.key), r.centerX(), r.centerY() - (txt.descent() + txt.ascent()) / 2f, txt)
    }

    private fun drawAltBar(c: Canvas, t: T, alts: List<String>) {
        val kr = t.kr ?: return
        val h = kr.r.height()
        val rr = RectF(t.altLeft, t.altTop, t.altLeft + t.altItemW * alts.size, t.altTop + h)
        fill.color = theme.special
        val rad = Prefs.radius * d * 1.2f
        c.drawRoundRect(rr, rad, rad, fill)
        for ((i, a) in alts.withIndex()) {
            val l = t.altLeft + i * t.altItemW
            if (i == t.altIdx) {
                fill.color = theme.accent
                c.drawRoundRect(RectF(l + 2 * d, t.altTop + 2 * d, l + t.altItemW - 2 * d, t.altTop + h - 2 * d), rad, rad, fill)
            }
            txt.color = if (i == t.altIdx) Color.WHITE else theme.text
            txt.textSize = h * 0.42f
            val shown = if (shift > 0 && a.length <= 2) a.uppercase() else a
            c.drawText(shown, l + t.altItemW / 2f, t.altTop + h / 2f - (txt.descent() + txt.ascent()) / 2f, txt)
        }
    }

    // ───────────── касания ─────────────

    override fun onTouchEvent(e: MotionEvent): Boolean {
        try { touch0(e) } catch (t: Throwable) { CrashLog.record("KeyboardView.onTouchEvent", t); touches.clear() }
        invalidate()
        return true
    }

    private fun touch0(e: MotionEvent) {
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN, MotionEvent.ACTION_POINTER_DOWN -> {
                val i = e.actionIndex
                down(e.getPointerId(i), e.getX(i), e.getY(i))
            }
            MotionEvent.ACTION_MOVE -> for (i in 0 until e.pointerCount) move(e.getPointerId(i), e.getX(i), e.getY(i))
            MotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP -> {
                val i = e.actionIndex
                up(e.getPointerId(i), e.getX(i), e.getY(i))
            }
            MotionEvent.ACTION_CANCEL -> for (t in touches.values.toList()) { stop(t); touches.remove(t.id) }
        }
    }

    private fun down(id: Int, x: Float, y: Float) {
        val kr = hit(x, y) ?: return
        val t = T(id, kr, x, y)
        t.pts.add(PointF(x, y))
        touches[id] = t
        listener?.onPressFeedback(kr.key)
        schedule(t)
        if (kr.key.code == C.DEL) listener?.onKey(kr.key)
    }

    private fun schedule(t: T) {
        val k = t.kr?.key ?: return
        if (k.code == C.DEL) postDelayed(t.repRun, 380)
        else if (k.alts.isNotEmpty() || k.code == C.LANG || k.code == C.SPACE || k.code == C.EMOJI || k.code == C.ENTER)
            postDelayed(t.longRun, 380)
    }

    private fun stop(t: T) {
        removeCallbacks(t.longRun)
        removeCallbacks(t.repRun)
    }

    private fun onLong(t: T) {
        val k = t.kr?.key ?: return
        if (listener?.onLongPress(k) == true) { t.longDone = true; invalidate(); return }
        if (k.alts.isNotEmpty() && k.isChar) {
            val kr = t.kr ?: return
            t.alts = k.alts
            t.altItemW = max(kr.r.width(), 38f * d)
            val total = t.altItemW * k.alts.size
            t.altLeft = (kr.r.centerX() - total / 2f).coerceIn(0f, max(0f, width - total))
            t.altTop = if (kr.row == 0) kr.r.top else kr.r.top - kr.r.height() - Prefs.keyGap * d
            t.altIdx = 0
            t.longDone = true
            listener?.onPressFeedback(k)
        }
        invalidate()
    }

    private fun isLetterKey(k: Key) = k.isChar && k.label.isNotEmpty() && k.label[0].isLetter()

    private fun move(id: Int, x: Float, y: Float) {
        val t = touches[id] ?: return
        t.pts.add(PointF(x, y))
        if (t.alts != null) {
            t.altIdx = ((x - t.altLeft) / t.altItemW).toInt().coerceIn(0, t.alts!!.size - 1)
            return
        }
        val cur = t.kr ?: return
        if (cur.key.code == C.DEL) {
            if (Prefs.delSwipe && !t.glide) {
                val dx = x - t.delAnchor
                if (dx < -t.delStep * d) {
                    stop(t)
                    t.longDone = true
                    listener?.onDeleteWord()
                    t.delAnchor = x
                    t.delStep = 60f
                }
            }
            return
        }
        if (cur.key.code == C.SPACE && !t.longDone) {
            val step = 16f * d
            val dx = x - t.spaceX
            if (abs(dx) > step) {
                t.spaceMoved = true
                removeCallbacks(t.longRun)
                val steps = (dx / step).toInt()
                if (steps != 0) { listener?.onSpaceSwipe(steps); t.spaceX += steps * step }
            }
            return
        }
        val first = t.firstKey
        if (!t.glide && Prefs.glide && first != null && isLetterKey(first) && !t.longDone) {
            val nk = hit(x, y)
            if (nk != null && nk.key !== first && isLetterKey(nk.key) &&
                hypot(x - t.downX, y - t.downY) > cur.r.width() * 0.9f) {
                t.glide = true
                stop(t)
            }
        }
        if (t.glide) { hit(x, y)?.let { t.kr = it }; return }
        val nk = hit(x, y) ?: return
        if (nk.key !== cur.key && !t.longDone) {
            stop(t)
            t.kr = nk
            listener?.onPressFeedback(nk.key)
            schedule(t)
        }
    }

    /** Превращает путь пальца в последовательность букв и буквы в точках поворота. */
    private fun analyze(pts: List<PointF>): Pair<String, String> {
        val step = 5f * d
        val s = ArrayList<PointF>()
        for (i in pts.indices) {
            if (i > 0) {
                val a = pts[i - 1]; val b = pts[i]
                val n = (hypot(b.x - a.x, b.y - a.y) / step).toInt()
                for (k in 1..n) s.add(PointF(a.x + (b.x - a.x) * k / (n + 1), a.y + (b.y - a.y) * k / (n + 1)))
            }
            s.add(pts[i])
        }
        val seq = StringBuilder()
        var lastKr: KR? = null
        for (p in s) {
            val kr = hit(p.x, p.y) ?: continue
            if (!isLetterKey(kr.key)) continue
            if (kr !== lastKr) { seq.append(kr.key.label); lastKr = kr }
        }
        val corners = StringBuilder()
        val w = 3
        for (i in w until s.size - w) {
            val v1x = s[i].x - s[i - w].x; val v1y = s[i].y - s[i - w].y
            val v2x = s[i + w].x - s[i].x; val v2y = s[i + w].y - s[i].y
            val l1 = hypot(v1x, v1y); val l2 = hypot(v2x, v2y)
            if (l1 < 1f || l2 < 1f) continue
            val cos = ((v1x * v2x + v1y * v2y) / (l1 * l2)).coerceIn(-1f, 1f)
            if (acos(cos) > 1.0f) {   // поворот больше ~57°
                val kr = hit(s[i].x, s[i].y) ?: continue
                if (isLetterKey(kr.key) && (corners.isEmpty() || corners[corners.length - 1].toString() != kr.key.label)) corners.append(kr.key.label)
            }
        }
        return Pair(seq.toString(), corners.toString())
    }

    private fun up(id: Int, x: Float, y: Float) {
        val t = touches.remove(id) ?: return
        stop(t)
        val k = t.kr?.key ?: return
        val alts = t.alts
        val keyH = keyHpx()
        when {
            t.glide -> {
                val (seq, corners) = analyze(t.pts)
                if (seq.length >= 2) {
                    val flat = FloatArray(t.pts.size * 2)
                    for ((i, p) in t.pts.withIndex()) { flat[2 * i] = p.x; flat[2 * i + 1] = p.y }
                    val centers = HashMap<String, FloatArray>()
                    var unit = 0f
                    for (kr in krs) if (isLetterKey(kr.key)) {
                        centers[kr.key.label.lowercase()] = floatArrayOf(kr.r.centerX(), kr.r.centerY())
                        if (unit == 0f) unit = kr.r.width() + Prefs.keyGap * d
                    }
                    listener?.onGlide(seq, corners, flat, centers, unit)
                }
            }
            Prefs.swipeUp && alts == null && k.isChar && k.alts.isNotEmpty() && !t.longDone &&
                (t.downY - y) > keyH * 0.55f && abs(x - t.downX) < keyH * 0.7f -> listener?.onAlt(k.alts[0])
            alts != null -> listener?.onAlt(alts[t.altIdx])
            t.longDone -> Unit
            k.code == C.DEL -> Unit
            k.code == C.SPACE && t.spaceMoved -> Unit
            else -> listener?.onKey(k)
        }
    }

    override fun onDetachedFromWindow() {
        for (t in touches.values) stop(t)
        touches.clear()
        super.onDetachedFromWindow()
    }

    fun haptic(strength: Int) {
        if (strength <= 0) return
        performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP, HapticFeedbackConstants.FLAG_IGNORE_GLOBAL_SETTING)
    }
}
