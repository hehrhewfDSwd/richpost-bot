"""Проверка подписки/прав администратора и отправка Rich HTML-сообщений через Bot API."""

import json
import os
import re

import httpx
from aiogram import Bot

from config import BOT_TOKEN, MEDIA_DIR, logger, posts_logger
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


# Медиа из нашего /media/ загружаем в Telegram самим файлом (attach://), а не ссылкой:
# по ссылке Telegram отвечал RICH_MESSAGE_..._NO_MEDIA_FOUND, хотя она отдавала 200.
_LOCAL_SRC_RE = re.compile(r'src="https?://[^"/]+/media/([0-9a-f]{32}\.([a-z0-9]{2,5}))"')

# расширение -> (тип InputMedia, вид ссылки tg://)
_MEDIA_KINDS = {
    "jpg": ("photo", "photo"), "jpeg": ("photo", "photo"), "png": ("photo", "photo"), "webp": ("photo", "photo"),
    "gif": ("animation", "video"),
    "mp4": ("video", "video"), "mov": ("video", "video"), "webm": ("video", "video"),
    "mp3": ("audio", "audio"), "m4a": ("audio", "audio"),
    "ogg": ("voice_note", "audio"),
}


async def _post_rich(method: str, payload: dict, html: str) -> dict:
    """Вызывает метод Bot API с rich_message; локальные файлы прикладывает в multipart."""
    media: dict[str, dict] = {}
    paths: dict[str, str] = {}
    ids: dict[str, str] = {}

    def _swap(m: re.Match) -> str:
        name, ext = m.group(1), m.group(2)
        path = os.path.join(MEDIA_DIR, name)
        if ext not in _MEDIA_KINDS or not os.path.isfile(path):
            return m.group(0)  # файла на диске нет: оставляем ссылку как было
        kind, link = _MEDIA_KINDS[ext]
        if name not in ids:
            ids[name] = mid = f"m{len(ids)}"
            media[mid] = {"id": mid, "media": {"type": kind, "media": f"attach://{mid}"}}
            paths[mid] = path
        return f'src="tg://{link}?id={ids[name]}"'

    rich = {"html": _LOCAL_SRC_RE.sub(_swap, html)}
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    timeout = httpx.Timeout(180.0, connect=10.0)
    # retries повторяет только неудачное подключение (TCP/TLS): запрос ещё не ушёл, дубля поста не будет
    transport = httpx.AsyncHTTPTransport(retries=3)
    async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
        if not media:
            resp = await client.post(url, json={**payload, "rich_message": rich})
            return resp.json()
        rich["media"] = list(media.values())
        data = {k: str(v) for k, v in payload.items()}
        data["rich_message"] = json.dumps(rich, ensure_ascii=False)
        files = {}
        try:
            for mid, path in paths.items():
                files[mid] = (os.path.basename(path), open(path, "rb"))
            resp = await client.post(url, data=data, files=files)
        finally:
            for _, f in files.values():
                f.close()
        return resp.json()


async def send_rich_message(chat_id, html: str, author=None, lang: str = "ru") -> tuple[bool, str, int | None]:
    """
    Отправляет Rich HTML-сообщение через sendRichMessage.
    Возвращает (успех, текст_ошибки_или_пусто, message_id_или_None) —
    message_id нужен, чтобы потом отредактировать этот же пост на месте
    через edit_rich_message() (см. handlers/preview.py::cb_update_sent_post).
    """
    try:
        result = await _post_rich("sendRichMessage", {"chat_id": chat_id}, html)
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
    try:
        result = await _post_rich("editMessageText", {"chat_id": chat_id, "message_id": message_id}, html)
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
