package app.richpost.keyboard

import android.content.Context
import android.graphics.PorterDuff
import android.graphics.drawable.Drawable
import android.view.Gravity
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.TextView

/** Векторные иконки (24×24, линейный стиль) вместо эмодзи в интерфейсе. */
object Icons {
    fun drawable(ctx: Context, res: Int, color: Int): Drawable {
        val d = ctx.resources.getDrawable(res, ctx.theme).mutate()
        d.setColorFilter(color, PorterDuff.Mode.SRC_IN)
        return d
    }

    fun view(ctx: Context, res: Int, color: Int, sizeDp: Int = 22): ImageView {
        val v = ImageView(ctx)
        v.setImageDrawable(drawable(ctx, res, color))
        v.scaleType = ImageView.ScaleType.FIT_CENTER
        v.layoutParams = ViewGroup.LayoutParams(ctx.dp(sizeDp), ctx.dp(sizeDp))
        return v
    }

    /** Крупная область нажатия: размер значка = iconDp, вокруг него отступ padDp (итого iconDp + 2·padDp). */
    fun tap(ctx: Context, res: Int, color: Int, iconDp: Int = 24, padDp: Int = 10): ImageView {
        val v = ImageView(ctx)
        v.setImageDrawable(drawable(ctx, res, color))
        v.scaleType = ImageView.ScaleType.FIT_CENTER
        v.setPadding(ctx.dp(padDp), ctx.dp(padDp), ctx.dp(padDp), ctx.dp(padDp))
        val side = ctx.dp(iconDp + 2 * padDp)
        v.layoutParams = ViewGroup.LayoutParams(side, side)
        return v
    }

    /** Кнопка-иконка с фоном, как chip(), но без текста. */
    fun button(ctx: Context, res: Int, theme: KbTheme, accent: Boolean = false, sizeDp: Int = 20, onClick: () -> Unit): ImageView {
        val v = ImageView(ctx)
        v.setImageDrawable(drawable(ctx, res, if (accent) 0xFFFFFFFF.toInt() else theme.text))
        v.scaleType = ImageView.ScaleType.CENTER_INSIDE
        v.background = roundBg(if (accent) theme.accent else theme.key, ctx.dp(10).toFloat())
        v.setPadding(ctx.dp(10), ctx.dp(8), ctx.dp(10), ctx.dp(8))
        v.setOnClickListener { onClick() }
        return v
    }

    /** Кнопка из иконки и подписи. */
    fun labeled(ctx: Context, res: Int, text: String, theme: KbTheme, accent: Boolean = false, sizeSp: Float = 13f, onClick: () -> Unit): TextView {
        val t = chip(ctx, text, theme, accent, sizeSp, onClick)
        val d = drawable(ctx, res, if (accent) 0xFFFFFFFF.toInt() else theme.text)
        val s = ctx.dp(16)
        d.setBounds(0, 0, s, s)
        t.setCompoundDrawables(d, null, null, null)
        t.compoundDrawablePadding = ctx.dp(6)
        return t
    }
}
