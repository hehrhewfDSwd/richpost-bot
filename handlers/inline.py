"""
Инлайн-режим: @richpostapp <запрос> в любом чате.

Что отвечает бот:
  • код черновика (10 символов a-f/0-9) от Android-клавиатуры RichPost -> готовый rich-пост;
  • любой другой текст -> rich-пост из Markdown (**жирный**, *курсив*, # заголовок и т.д.);
  • пустой запрос -> подсказка и последние посты из истории.

Результаты уходят как InputRichMessageContent (Bot API 10.1+). Метод answerInlineQuery
вызывается напрямую по HTTP, как и sendRichMessage в rich_send.py: типы библиотеки
могут отставать от Bot API.

Не забудь включить инлайн-режим у бота: @BotFather -> /setinline (и /setinlinefeedback по желанию).
"""

import asyncio
import html as html_lib
import re

import httpx
from aiogram import Bot, Dispatcher
from aiogram.types import InlineQuery

from bot_instance import bot, dp
from config import BOT_TOKEN, PUBLIC_URL, REQUIRED_CHANNEL, logger
from db import db_get_history
from kb_api import DRAFT_CODE_RE, get_draft
from rich_send import check_subscription

_TAG_RE = re.compile(r"<[^>]+>")


def _plain(html: str, limit: int = 60) -> str:
    text = html_lib.unescape(_TAG_RE.sub(" ", html.replace("<br>", " ")))
    return " ".join(text.split())[:limit]


def _article(result_id: str, title: str, description: str, rich: dict) -> dict:
    return {
        "type": "article",
        "id": result_id,
        "title": title,
        "description": description,
        "input_message_content": {"rich_message": rich},
    }


def _text_article(result_id: str, title: str, description: str, text: str) -> dict:
    return {
        "type": "article",
        "id": result_id,
        "title": title,
        "description": description,
        "input_message_content": {"message_text": text},
    }


async def _answer(bot: Bot, query_id: str, results: list[dict], button: dict | None = None, cache_time: int = 0) -> None:
    payload = {"inline_query_id": query_id, "results": results, "cache_time": cache_time, "is_personal": True}
    if button:
        payload["button"] = button
    url = f"https://api.telegram.org/bot{bot.token}/answerInlineQuery"
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
        resp = await client.post(url, json=payload)
    data = resp.json()
    if not data.get("ok"):
        logger.warning("answerInlineQuery: %s", data.get("description"))


async def _subscribed(bot: Bot, user) -> bool:
    """Инлайн должен отвечать быстро: если чекер завис, пускаем пользователя, а не блокируем.
    Подписка проверяется только у основного бота; боты пользователей работают без неё."""
    if bot.token != BOT_TOKEN:
        return True
    try:
        return await asyncio.wait_for(
            check_subscription(bot, user.id, REQUIRED_CHANNEL, username=user.username), timeout=2.5
        )
    except asyncio.TimeoutError:
        logger.warning("inline: чекер подписок не ответил за 2.5с, пропускаю user_id=%s", user.id)
        return True


async def on_inline_query(q: InlineQuery, bot: Bot):
    text = (q.query or "").strip()
    try:
        if not await _subscribed(bot, q.from_user):
            await _answer(bot, q.id, [_text_article(
                "subscribe", "Подпишитесь на канал",
                f"Чтобы пользоваться ботом, подпишитесь на {REQUIRED_CHANNEL}",
                f"Чтобы пользоваться Rich Post, подпишитесь на {REQUIRED_CHANNEL} и повторите.",
            )])
            return

        results: list[dict] = []

        if DRAFT_CODE_RE.match(text):
            draft = get_draft(text)
            if draft:
                results.append(_article(
                    f"d{text}", draft["title"], "Нажмите, чтобы отправить rich-пост",
                    {"html": draft["html"]},
                ))
            else:
                results.append(_text_article(
                    "expired", "Черновик устарел",
                    "Откройте клавиатуру и нажмите «В чат» ещё раз",
                    "Черновик живёт 15 минут. Создайте rich-пост на клавиатуре заново.",
                ))
        elif text:
            results.append(_article(
                "md", _plain(text, 50) or "Rich-пост", "Rich-пост из вашего текста (Markdown)",
                {"markdown": text},
            ))
        else:
            for item in (await db_get_history(q.from_user.id))[:5]:
                html = item.get("html")
                if html:
                    results.append(_article(
                        f"h{item.get('id')}", _plain(html, 50) or "Пост из истории",
                        "Из вашей истории", {"html": html},
                    ))
            if not results:
                results.append(_text_article(
                    "help", "Rich-пост из текста",
                    "Напишите текст в Markdown: **жирный**, *курсив*, # заголовок",
                    "Rich Post: создавайте красивые посты прямо в чате с клавиатуры RichPost для Android"
                    + (f": {PUBLIC_URL}" if PUBLIC_URL else "."),
                ))

        await _answer(bot, q.id, results[:20])
    except Exception:
        logger.exception("inline_query: ошибка user_id=%s query=%r", q.from_user.id, text[:80])


def register(d: Dispatcher) -> None:
    """Регистрирует инлайн-обработчик в диспетчере (основной бот и боты пользователей)."""
    d.inline_query.register(on_inline_query)


register(dp)
