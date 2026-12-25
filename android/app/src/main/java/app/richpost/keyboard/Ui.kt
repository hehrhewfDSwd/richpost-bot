package app.richpost.keyboard

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.TextView

fun Context.dp(v: Float): Int = (v * resources.displayMetrics.density + 0.5f).toInt()
fun Context.dp(v: Int): Int = dp(v.toFloat())

fun roundBg(color: Int, radiusPx: Float, strokeColor: Int = 0, strokePx: Int = 0): GradientDrawable =
    GradientDrawable().apply {
        setColor(color)
        setCornerRadius(radiusPx)
        if (strokePx > 0) setStroke(strokePx, strokeColor)
    }

/** Небольшая «таблетка»-кнопка в стиле клавиатуры. */
fun chip(ctx: Context, text: String, theme: KbTheme, accent: Boolean = false, sizeSp: Float = 14f, onClick: () -> Unit): TextView {
    val t = TextView(ctx)
    t.text = text
    t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
    t.gravity = Gravity.CENTER
    t.setTextColor(if (accent) Color.WHITE else theme.text)
    t.background = roundBg(if (accent) theme.accent else theme.key, ctx.dp(10).toFloat())
    t.setPadding(ctx.dp(12), ctx.dp(8), ctx.dp(12), ctx.dp(8))
    t.setOnClickListener { onClick() }
    return t
}

fun label(ctx: Context, text: String, theme: KbTheme, sizeSp: Float = 13f, hint: Boolean = false): TextView {
    val t = TextView(ctx)
    t.text = text
    t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
    t.setTextColor(if (hint) theme.hint else theme.text)
    return t
}

/** Простой перенос по строкам: дочерние View идут слева направо, затем на новую строку. */
class FlowLayout(ctx: Context) : ViewGroup(ctx) {
    var spacing = ctx.dp(6)

    override fun onMeasure(wSpec: Int, hSpec: Int) {
        val maxW = MeasureSpec.getSize(wSpec) - paddingLeft - paddingRight
        var x = 0; var y = 0; var rowH = 0
        for (i in 0 until childCount) {
            val c = getChildAt(i)
            if (c.visibility == GONE) continue
            c.measure(MeasureSpec.makeMeasureSpec(maxW, MeasureSpec.AT_MOST), MeasureSpec.UNSPECIFIED)
            if (x > 0 && x + c.measuredWidth > maxW) { x = 0; y += rowH + spacing; rowH = 0 }
            x += c.measuredWidth + spacing
            rowH = maxOf(rowH, c.measuredHeight)
        }
        setMeasuredDimension(MeasureSpec.getSize(wSpec), y + rowH + paddingTop + paddingBottom)
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        val maxW = r - l - paddingLeft - paddingRight
        var x = 0; var y = 0; var rowH = 0
        for (i in 0 until childCount) {
            val c = getChildAt(i)
            if (c.visibility == GONE) continue
            if (x > 0 && x + c.measuredWidth > maxW) { x = 0; y += rowH + spacing; rowH = 0 }
            c.layout(paddingLeft + x, paddingTop + y, paddingLeft + x + c.measuredWidth, paddingTop + y + c.measuredHeight)
            x += c.measuredWidth + spacing
            rowH = maxOf(rowH, c.measuredHeight)
        }
    }
}

fun View.lp(w: Int, h: Int): ViewGroup.LayoutParams = ViewGroup.LayoutParams(w, h)
