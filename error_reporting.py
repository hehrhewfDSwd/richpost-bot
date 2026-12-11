"""
Отправка багов и логов админам в личные сообщения.

Два источника:
  1. Необработанные исключения в хендлерах бота (dp.errors, см. handlers/errors.py).
  2. Любые записи уровня WARNING и выше из логгера "richpost" (AdminLogHandler):
     ошибки загрузки файлов, webapp_api, ffmpeg и так далее.

Чтобы лс админа не превращалась в спам, одинаковые ошибки склеиваются:
одна и та же ошибка уходит не чаще раза в DEDUP_SECONDS, остальные считаются.
"""

import asyncio
import html
import logging
import os
import time
import traceback

from aiogram import Bot

from config import ADMIN_IDS, DB_PATH, logger

DEDUP_SECONDS = 300
MAX_TEXT = 3800  # лимит Telegram 4096, оставляем запас на разметку

_last_sent: dict[str, float] = {}
_suppressed: dict[str, int] = {}

_bot: Bot | None = None
_loop: asyncio.AbstractEventLoop | None = None


def setup(bot: Bot) -> None:
    """Вызывается один раз при старте, до запуска polling."""
    global _bot, _loop
    _bot = bot
    _loop = asyncio.get_running_loop()
    if not ADMIN_IDS:
        logger.warning("ADMIN_IDS не задан: баги и логи в лс админу отправляться не будут")
        return
    handler = AdminLogHandler(level=logging.WARNING)
    logging.getLogger("richpost").addHandler(handler)


def _should_send(key: str) -> tuple[bool, int]:
    """Возвращает (отправлять ли, сколько таких же было пропущено с прошлой отправки)."""
    now = time.monotonic()
    last = _last_sent.get(key)
    if last is not None and now - last < DEDUP_SECONDS:
        _suppressed[key] = _suppressed.get(key, 0) + 1
        return False, 0
    _last_sent[key] = now
    skipped = _suppressed.pop(key, 0)
    if len(_last_sent) > 500:
        _last_sent.clear()
    return True, skipped


async def notify_admins(text_html: str, key: str | None = None) -> None:
    if _bot is None or not ADMIN_IDS:
        return
    skipped = 0
    if key:
        ok, skipped = _should_send(key)
        if not ok:
            return
    if skipped:
        text_html += f"\n\n(такая же ошибка повторилась ещё {skipped} раз)"
    for admin_id in ADMIN_IDS:
        try:
            await _bot.send_message(admin_id, text_html[:4096], parse_mode="HTML",
                                    disable_web_page_preview=True)
        except Exception:
            # админ не нажал /start или заблокировал бота: не роняем основной код
            pass


def _pre(text: str, limit: int = MAX_TEXT) -> str:
    """Хвост текста (самое важное в traceback внизу) в блоке <pre>."""
    if len(text) > limit:
        text = "..." + text[-limit:]
    return f"<pre>{html.escape(text)}</pre>"


async def report_exception(exc: BaseException, context: str = "") -> None:
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    key = f"exc:{type(exc).__name__}:{str(exc)[:80]}"
    head = f"<b>Ошибка в боте</b>\n{html.escape(context)}\n" if context else "<b>Ошибка в боте</b>\n"
    await notify_admins(head + _pre(tb, MAX_TEXT - len(head)), key=key)


class AdminLogHandler(logging.Handler):
    """Пересылает записи логгера richpost (WARNING и выше) админам."""

    def emit(self, record: logging.LogRecord) -> None:
        if _loop is None or _bot is None:
            return
        try:
            level = "ОШИБКА" if record.levelno >= logging.ERROR else "Предупреждение"
            msg = record.getMessage()
            body = f"<b>{level}</b> ({html.escape(record.name)})\n{html.escape(msg)}"
            key = f"log:{record.name}:{msg[:120]}"
            if record.exc_info:
                exc = record.exc_info[1]
                key += f":{type(exc).__name__}"
                if record.levelno >= logging.ERROR:
                    tb = "".join(traceback.format_exception(*record.exc_info))
                    body += "\n" + _pre(tb, MAX_TEXT - len(body) - 20)
                else:
                    # у предупреждений обычно длинный traceback, нужна только суть
                    body += f"\n<code>{html.escape(type(exc).__name__)}: {html.escape(str(exc))[:300]}</code>"
            # emit вызывается из любого потока/контекста, поэтому безопасно кидаем задачу в основной loop
            _loop.call_soon_threadsafe(lambda: asyncio.ensure_future(notify_admins(body, key=key)))
        except Exception:
            self.handleError(record)


# ─── Уведомление о деплое: какой коммит сейчас запущен ──────────────────────

def _git(*args: str) -> str:
    import subprocess
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, timeout=5,
                              cwd=os.path.dirname(os.path.abspath(__file__))).stdout.strip()
    except Exception:
        return ""


def _deploy_info() -> dict:
    """Railway кладёт данные коммита в переменные окружения, если деплой идёт из GitHub.
    Если их нет (запуск локально), пробуем git."""
    env = os.environ
    sha = env.get("RAILWAY_GIT_COMMIT_SHA") or _git("rev-parse", "HEAD")
    msg = env.get("RAILWAY_GIT_COMMIT_MESSAGE") or _git("log", "-1", "--format=%s")
    owner, repo = env.get("RAILWAY_GIT_REPO_OWNER", ""), env.get("RAILWAY_GIT_REPO_NAME", "")
    return {
        "sha": sha,
        "msg": msg,
        "author": env.get("RAILWAY_GIT_AUTHOR") or env.get("RAILWAY_GIT_AUTHOR_NAME") or _git("log", "-1", "--format=%an"),
        "branch": env.get("RAILWAY_GIT_BRANCH") or _git("rev-parse", "--abbrev-ref", "HEAD"),
        "deployment": env.get("RAILWAY_DEPLOYMENT_ID", ""),
        "url": f"https://github.com/{owner}/{repo}/commit/{sha}" if owner and repo and sha else "",
    }


async def announce_start() -> None:
    """Шлёт админам в лс, какой коммит залит и запущен. Вызывать один раз при старте."""
    if not ADMIN_IDS:
        return
    info = _deploy_info()
    if not info["sha"]:
        text = "<b>Бот запущен</b>\nДанные коммита недоступны (нет переменных Railway и git)."
        await notify_admins(text)
        return

    # Помним последний объявленный коммит, чтобы отличать новый деплой от обычного перезапуска
    marker = os.path.join(os.path.dirname(DB_PATH) or ".", "last_deploy.txt")
    previous = ""
    try:
        with open(marker, encoding="utf-8") as f:
            previous = f.read().strip()
    except OSError:
        pass
    is_new = previous != info["sha"]
    try:
        with open(marker, "w", encoding="utf-8") as f:
            f.write(info["sha"])
    except OSError:
        pass

    short = info["sha"][:7]
    commit = f'<a href="{html.escape(info["url"])}">{short}</a>' if info["url"] else f"<code>{short}</code>"
    lines = [f"<b>{'Новый деплой' if is_new else 'Перезапуск бота'}</b>", f"Коммит: {commit}"]
    if info["msg"]:
        lines.append(f"Патч: {html.escape(info['msg'][:300])}")
    if previous and is_new:
        lines.append(f"Предыдущий: <code>{previous[:7]}</code>")
    if info["author"]:
        lines.append(f"Автор: {html.escape(info['author'])}")
    if info["branch"]:
        lines.append(f"Ветка: {html.escape(info['branch'])}")
    if info["deployment"]:
        lines.append(f"Деплой: <code>{html.escape(info['deployment'][:8])}</code>")
    lines.append(time.strftime("Время: %Y-%m-%d %H:%M UTC", time.gmtime()))
    await notify_admins("\n".join(lines))
