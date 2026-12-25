package app.richpost.keyboard

import android.app.Application

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Prefs.init(this)
        val prev = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { t, e ->
            CrashLog.record("необработанное исключение в потоке ${t.name}", e)
            prev?.uncaughtException(t, e)
        }
    }
}
