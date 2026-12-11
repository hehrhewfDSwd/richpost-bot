"""Проверка подписки/прав администратора и отправка Rich HTML-сообщений через Bot API."""

import httpx
from aiogram import Bot

import re

from config import BOT_TOKEN, logger, posts_logger
from media import schedule_delete_after_send
from i18n import t
from subscription_checker import is_subscribed as checker_is_subscribed


async def check_subscription(bot: Bot, user_id: int, required_channel: str, username: str | None = None) -> bool:
    try:
        return await checker_is_subscribed(user_id, required_channel, username=username)
    except Exception:
        logger.warning("check_subscription: не удалось проверить подписку user_id=%s", user_id, exc_info=True)
        return False


async def check_admin_in_channel(bot: Bot, user_id: int, channel: str) -> bool:
    """Проверяет, что и пользователь, и сам бот — администраторы канала."""
    try:
        member = await bot.get_chat_member(channel, user_id)
        if member.status not in ("administrator", "creator"):
            return False
        bot_member = await bot.get_chat_member(channel, bot.id)
        if bot_member.status not in ("administrator", "creator"):
            return False
        return True
    except Exception:
        logger.warning("check_admin_in_channel: ошибка проверки channel=%s user_id=%s", channel, user_id, exc_info=True)
        return False


_SRC_RE = re.compile(r'(?:src|href)="(https?://[^"]+)"')


async def _probe_media(html: str) -> str:
    """Проверяет, отвечают ли ссылки на медиа из поста. Нужно, чтобы админ сразу видел причину
    вроде RICH_MESSAGE_AUDIO_NO_MEDIA_FOUND (Telegram не смог скачать файл по ссылке)."""
    urls = list(dict.fromkeys(_SRC_RE.findall(html)))[:6]
    lines = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0), follow_redirects=True) as c:
        for u in urls:
            try:
                r = await c.head(u)
                lines.append(f"{r.status_code} {r.headers.get('content-type', '?')} {u}")
            except Exception as e:
                lines.append(f"НЕДОСТУПНО ({type(e).__name__}) {u}")
    return "\n".join(lines) if lines else "ссылок на медиа в посте нет"


async def _report_failure(kind: str, chat_id, desc: str, html: str, author) -> None:
    """Пишет ERROR в лог: AdminLogHandler перешлёт админу в лс вместе с диагностикой."""
    who = f"user_id={author.id} @{getattr(author, 'username', None)}" if author is not None else "автор неизвестен"
    try:
        media = await _probe_media(html)
    except Exception:
        media = "проверка ссылок не удалась"
    logger.error("%s: chat_id=%s %s\nОшибка Telegram: %s\nМедиа в посте:\n%s", kind, chat_id, who, desc, media)


async def send_rich_message(chat_id, html: str, author=None, lang: str = "ru") -> tuple[bool, str, int | None]:
    """
    Отправляет Rich HTML-сообщение через sendRichMessage.
    Возвращает (успех, текст_ошибки_или_пусто, message_id_или_None) —
    message_id нужен, чтобы потом отредактировать этот же пост на месте
    через edit_rich_message() (см. handlers/preview.py::cb_update_sent_post).
    """
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendRichMessage"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=5.0)) as client:
            resp = await client.post(url, json={"chat_id": chat_id, "rich_message": {"html": html}})
        result = resp.json()
        if result.get("ok"):
            message_id = (result.get("result") or {}).get("message_id")
            if author is not None:
                posts_logger.info("post_sent: chat_id=%s by user_id=%s username=@%s", chat_id, author.id, author.username)
            else:
                posts_logger.info("post_sent: chat_id=%s", chat_id)
            schedule_delete_after_send(html)
            return True, "", message_id
        desc = result.get("description", t(lang, "неизвестная ошибка", "unknown error"))
        await _report_failure("send_rich_message", chat_id, desc, html, author)
        return False, desc, None
    except Exception as e:
        logger.error("send_rich_message: сетевая ошибка chat_id=%s", chat_id, exc_info=True)
        return False, t(lang, f"Сетевая ошибка: {e}", f"Network error: {e}"), None


async def edit_rich_message(chat_id, message_id: int, html: str, lang: str = "ru") -> tuple[bool, str]:
    """
    Редактирует уже отправленное Rich-сообщение на месте.

    Отдельного метода editRichMessage в Bot API нет: по документации (Bot API 10.2+)
    rich-сообщение правится через editMessageText, где вместо `text` передаётся
    `rich_message` (ровно одно из двух).
    """
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=5.0)) as client:
            resp = await client.post(url, json={"chat_id": chat_id, "message_id": message_id, "rich_message": {"html": html}})
        result = resp.json()
        if result.get("ok"):
            posts_logger.info("post_updated: chat_id=%s message_id=%s", chat_id, message_id)
            schedule_delete_after_send(html)
            return True, ""
        desc = result.get("description", t(lang, "неизвестная ошибка", "unknown error"))
        if "message is not modified" in desc:
            return True, ""  # содержимое не изменилось — для пользователя это не ошибка
        await _report_failure(f"edit_rich_message message_id={message_id}", chat_id, desc, html, None)
        return False, desc
    except Exception as e:
        logger.error("edit_rich_message: сетевая ошибка chat_id=%s message_id=%s", chat_id, message_id, exc_info=True)
        return False, t(lang, f"Сетевая ошибка: {e}", f"Network error: {e}")
