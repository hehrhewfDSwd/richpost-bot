"""
Режим Business (без пометки «via @бот»).

Как работает: пользователь с Telegram Premium подключает бота в Настройки → Business → Чат-боты.
Клавиатура вставляет в поле «.rp <код>»; бот получает это сообщение как business_message,
отправляет в тот же чат rich-пост от имени пользователя (business_connection_id) и удаляет сообщение-триггер.

Работает только для сообщений владельца аккаунта и только если у бота есть права отвечать на сообщения.
Без подключения Business клавиатура использует инлайн-режим (handlers/inline.py).
"""

import re

import httpx
from aiogram import Bot, Dispatcher

from bot_instance import bot, dp
from config import logger
from kb_api import get_draft

_TRIGGER = re.compile(r"^\.?rp\s+([0-9a-f]{10})$", re.IGNORECASE)
_owners: dict[tuple[int, str], int] = {}   # (id бота, business_connection_id) -> id владельца аккаунта


async def _call(bot: Bot, method: str, payload: dict) -> dict:
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
        resp = await client.post(f"https://api.telegram.org/bot{bot.token}/{method}", json=payload)
    return resp.json()


async def _owner_of(bot: Bot, connection_id: str) -> int | None:
    key = (bot.id, connection_id)
    if key in _owners:
        return _owners[key]
    try:
        conn = await bot.get_business_connection(connection_id)
        _owners[key] = conn.user.id
        return conn.user.id
    except Exception:
        logger.exception("business: не удалось получить подключение %s", connection_id)
        return None


async def on_business_connection(conn, bot: Bot):
    try:
        key = (bot.id, conn.id)
        if getattr(conn, "is_enabled", True):
            _owners[key] = conn.user.id
        else:
            _owners.pop(key, None)
    except Exception:
        logger.exception("business_connection: ошибка")


async def on_business_message(msg, bot: Bot):
    try:
        m = _TRIGGER.match((msg.text or "").strip())
        if not m or not msg.business_connection_id:
            return
        owner = await _owner_of(bot, msg.business_connection_id)
        if owner is None or not msg.from_user or msg.from_user.id != owner:
            return  # реагируем только на сообщения самого владельца аккаунта
        draft = get_draft(m.group(1).lower())
        if not draft:
            logger.info("business: черновик %s не найден или устарел", m.group(1))
            return
        res = await _call(bot, "sendRichMessage", {
            "business_connection_id": msg.business_connection_id,
            "chat_id": msg.chat.id,
            "rich_message": {"html": draft["html"]},
        })
        if not res.get("ok"):
            logger.warning("business sendRichMessage: %s", res.get("description"))
            return
        await _call(bot, "deleteBusinessMessages", {
            "business_connection_id": msg.business_connection_id,
            "message_ids": [msg.message_id],
        })
    except Exception:
        logger.exception("business_message: ошибка")


def register(d: Dispatcher) -> None:
    """Регистрирует обработчики Business в диспетчере (основной бот и боты пользователей)."""
    if hasattr(d, "business_connection") and hasattr(d, "business_message"):
        d.business_connection.register(on_business_connection)
        d.business_message.register(on_business_message)


register(dp)
