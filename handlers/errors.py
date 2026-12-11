"""
Глобальный обработчик ошибок хендлеров.
Админу в лс уходит полный отчёт, пользователю короткое спокойное сообщение.
"""

import logging

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError
from aiogram.types import ErrorEvent

import error_reporting
from bot_instance import dp
from i18n import get_lang, t

# Безобидные ошибки Telegram: ни админа, ни пользователя дёргать не нужно
_IGNORED_BAD_REQUEST = (
    "message is not modified",
    "query is too old",
    "query id is invalid",
    "message to edit not found",
    "message can't be edited",
)


def user_error_text(lang: str) -> str:
    return t(
        lang,
        "Ошибка, уже отправлена разработчику. Приступаем к фиксу, это займёт от 10 минут. "
        "Попробуйте повторить действие чуть позже.",
        "Something went wrong and it has already been sent to the developer. "
        "We are on it, the fix will take 10 minutes or more. Please try again a bit later.",
    )


# Ошибки Telegram, которые пользователь может исправить сам: показываем их как есть.
# Всё остальное (RICH_MESSAGE_*, прочие Bad Request, сеть) считаем багом: админу отчёт, пользователю спокойный текст.
_USER_FIXABLE = (
    "chat not found", "not enough rights", "have no rights", "bot was kicked",
    "bot is not a member", "bot was blocked", "forbidden", "message is too long",
)


def send_failure_text(lang: str, err: str) -> str:
    low = (err or "").lower()
    if any(s in low for s in _USER_FIXABLE):
        return t(lang, f"❌ Не получилось: {err}", f"❌ Failed: {err}")
    return user_error_text(lang)


def file_too_big_text(lang: str) -> str:
    return t(
        lang,
        "Файл слишком большой: в чате с ботом можно отправлять файлы до 20 МБ. Для больших файлов загрузи их через мини-приложение или сожми файл.",
        "The file is too big: the bot chat accepts files up to 20 MB. Upload larger files through the mini app or compress the file.",
    )


def _extract_context(event: ErrorEvent) -> tuple[int | None, int | None, str]:
    """Возвращает (user_id, chat_id, описание апдейта для админа)."""
    upd = event.update
    if upd.message:
        m = upd.message
        what = (m.text or m.caption or f"[{m.content_type}]")[:200]
        return (m.from_user.id if m.from_user else None, m.chat.id,
                f"message от {_who(m.from_user)}: {what}")
    if upd.callback_query:
        c = upd.callback_query
        chat_id = c.message.chat.id if c.message else (c.from_user.id if c.from_user else None)
        return (c.from_user.id if c.from_user else None, chat_id,
                f"callback от {_who(c.from_user)}: {c.data}")
    return None, None, f"update: {upd.model_dump_json(exclude_none=True)[:300]}"


def _who(user) -> str:
    if user is None:
        return "?"
    return f"id={user.id} @{user.username}" if user.username else f"id={user.id}"


@dp.errors()
async def on_error(event: ErrorEvent) -> bool:
    exc = event.exception

    if isinstance(exc, TelegramBadRequest) and any(s in str(exc).lower() for s in _IGNORED_BAD_REQUEST):
        return True
    if isinstance(exc, TelegramForbiddenError):  # пользователь заблокировал бота
        return True
    # Лимит Bot API на скачивание файла (20 МБ). Это не баг: админа не дёргаем, человеку объясняем
    if isinstance(exc, TelegramBadRequest) and "file is too big" in str(exc).lower():
        _, chat_id, _ = _extract_context(event)
        if chat_id:
            try:
                from bot_instance import bot
                uid = (event.update.message or event.update.callback_query).from_user.id
                await bot.send_message(chat_id, file_too_big_text(get_lang(uid)))
            except Exception:
                pass
        return True

    # Отдельный логгер вне иерархии richpost: в Railway-логи пишем, админу дублем не шлём
    logging.getLogger("handler_errors").error("Необработанная ошибка в хендлере", exc_info=exc)
    user_id, chat_id, context = _extract_context(event)
    await error_reporting.report_exception(exc, context)

    # Сетевой сбой самого Telegram: пользователю писать бессмысленно, всё равно не дойдёт
    if chat_id and not isinstance(exc, TelegramNetworkError):
        try:
            from bot_instance import bot
            await bot.send_message(chat_id, user_error_text(get_lang(user_id) if user_id else "ru"))
        except Exception:
            pass
    return True
