package app.richpost.keyboard

import java.io.File
import java.io.PrintWriter
import java.io.StringWriter
import java.util.Date

/** Последняя ошибка клавиатуры: пишется в файл и показывается в настройках, чтобы её можно было прислать разработчику. */
object CrashLog {
    private fun file(): File = File(Prefs.appCtx.filesDir, "last_error.txt")

    fun record(where: String, t: Throwable) {
        try {
            val sw = StringWriter()
            t.printStackTrace(PrintWriter(sw))
            val ver = try { Prefs.appCtx.packageManager.getPackageInfo(Prefs.appCtx.packageName, 0).versionName } catch (_: Throwable) { "?" }
            val text = "${Date()}  v$ver  [$where]\n$sw"
            file().writeText(if (text.length > 6000) text.substring(0, 6000) else text)
        } catch (_: Throwable) {
        }
    }

    fun last(): String = try { if (file().exists()) file().readText() else "" } catch (_: Throwable) { "" }

    fun clear() { try { file().delete() } catch (_: Throwable) { } }
}
