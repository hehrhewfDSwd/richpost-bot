package app.richpost.keyboard

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import android.util.TypedValue
import android.view.MotionEvent
import android.view.View
import kotlin.math.abs

/** Окно предпросмотра rich-черновика прямо в клавиатуре: стили, курсор, выделение. */
class DraftView(ctx: Context) : View(ctx) {
    var draft: Draft? = null
    var theme: KbTheme = Themes.current()
    var onCursorChanged: (() -> Unit)? = null

    private val tp = TextPaint(Paint.ANTI_ALIAS_FLAG)
    private val p = Paint(Paint.ANTI_ALIAS_FLAG)
    private val selPath = Path()
    private var layout: StaticLayout? = null
    private var scroll = 0f
    private var downOffset = 0
    private var downX = 0f
    private var downY = 0f
    private var dragging = false

    init {
        tp.textSize = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, 15f, ctx.resources.displayMetrics)
    }

    fun refresh() {
        rebuild()
        invalidate()
    }

    private fun rebuild() {
        val d = draft ?: return
        val w = width - paddingLeft - paddingRight
        if (w <= 0) return
        tp.color = theme.text
        val text = d.toSpannable(theme.accent)
        val ids = d.marks.filter { it.kind == "e" }.map { it.v }
        if (ids.isNotEmpty()) {
            EmojiImages.apply(text, d.marks, (tp.textSize * 1.3f).toInt())
            EmojiImages.ensure(ids) { post { refresh() } }
        }
        layout = StaticLayout(text, tp, w, Layout.Alignment.ALIGN_NORMAL, 1.1f, 0f, false)
        val l = layout ?: return
        val line = l.getLineForOffset(d.cursor.coerceIn(0, text.length))
        val top = l.getLineTop(line).toFloat()
        val bottom = l.getLineBottom(line).toFloat()
        val viewH = (height - paddingTop - paddingBottom).toFloat()
        if (top < scroll) scroll = top
        if (bottom > scroll + viewH) scroll = bottom - viewH
        if (scroll < 0f) scroll = 0f
    }

    override fun onSizeChanged(w: Int, h: Int, ow: Int, oh: Int) { rebuild() }

    override fun onDraw(c: Canvas) {
        val d = draft ?: return
        val r = RectF(0f, 0f, width.toFloat(), height.toFloat())
        p.color = theme.special
        p.style = Paint.Style.FILL
        c.drawRoundRect(r, 10f * resources.displayMetrics.density, 10f * resources.displayMetrics.density, p)
        val l = layout
        if (d.isEmpty || l == null) {
            tp.color = theme.hint
            val hint = StaticLayout("Rich-черновик: печатайте на клавиатуре ниже, форматируйте кнопками", tp, width - paddingLeft - paddingRight, Layout.Alignment.ALIGN_NORMAL, 1.1f, 0f, false)
            c.save(); c.translate(paddingLeft.toFloat(), paddingTop.toFloat()); hint.draw(c); c.restore()
            return
        }
        c.save()
        c.clipRect(0f, paddingTop.toFloat(), width.toFloat(), (height - paddingBottom).toFloat())
        c.translate(paddingLeft.toFloat(), paddingTop - scroll)
        if (d.hasSelection) {
            selPath.reset()
            l.getSelectionPath(d.selStart, d.selEnd, selPath)
            p.color = (theme.accent and 0x00FFFFFF) or 0x66000000
            c.drawPath(selPath, p)
        }
        l.draw(c)
        val cur = d.cursor.coerceIn(0, d.length)
        val line = l.getLineForOffset(cur)
        val x = l.getPrimaryHorizontal(cur)
        p.color = theme.accent
        c.drawRect(x - 1f, l.getLineTop(line).toFloat(), x + 2f, l.getLineBottom(line).toFloat(), p)
        c.restore()
    }

    private fun offsetAt(x: Float, y: Float): Int {
        val l = layout ?: return 0
        val yy = (y - paddingTop + scroll).toInt().coerceIn(0, l.height)
        val line = l.getLineForVertical(yy)
        return l.getOffsetForHorizontal(line, x - paddingLeft)
    }

    override fun onTouchEvent(e: MotionEvent): Boolean {
        val d = draft ?: return false
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                parent?.requestDisallowInterceptTouchEvent(true)
                downX = e.x; downY = e.y; dragging = false
                downOffset = offsetAt(e.x, e.y)
                d.placeCursor(downOffset)
            }
            MotionEvent.ACTION_MOVE -> {
                if (abs(e.x - downX) > 12 || abs(e.y - downY) > 12) dragging = true
                if (dragging) d.select(downOffset, offsetAt(e.x, e.y))
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {}
        }
        refresh()
        onCursorChanged?.invoke()
        return true
    }
}
