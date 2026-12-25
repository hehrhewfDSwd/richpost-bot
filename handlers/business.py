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

from bot_instance import bot, dp
from config import BOT_TOKEN, logger
from kb_api import get_draft

_TRIGGER = re.compile(r"^\.?rp\s+([0-9a-f]{10})$", re.IGNORECASE)
_owners: dict[str, int] = {}   # business_connection_id -> id владельца аккаунта


async def _call(method: str, payload: dict) -> dict:
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
        resp = await client.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload)
    return resp.json()


async def _owner_of(connection_id: str) -> int | None:
    if connection_id in _owners:
        return _owners[connection_id]
    try:
        conn = await bot.get_business_connection(connection_id)
        _owners[connection_id] = conn.user.id
        return conn.user.id
    except Exception:
        logger.exception("business: не удалось получить подключение %s", connection_id)
        return None


if hasattr(dp, "business_connection") and hasattr(dp, "business_message"):

    @dp.business_connection()
    async def on_business_connection(conn):
        try:
            if getattr(conn, "is_enabled", True):
                _owners[conn.id] = conn.user.id
            else:
                _owners.pop(conn.id, None)
        except Exception:
            logger.exception("business_connection: ошибка")

    @dp.business_message()
    async def on_business_message(msg):
        try:
            m = _TRIGGER.match((msg.text or "").strip())
            if not m or not msg.business_connection_id:
                return
            owner = await _owner_of(msg.business_connection_id)
            if owner is None or not msg.from_user or msg.from_user.id != owner:
                return  # реагируем только на сообщения самого владельца аккаунта
            draft = get_draft(m.group(1).lower())
            if not draft:
                logger.info("business: черновик %s не найден или устарел", m.group(1))
                return
            res = await _call("sendRichMessage", {
                "business_connection_id": msg.business_connection_id,
                "chat_id": msg.chat.id,
                "rich_message": {"html": draft["html"]},
            })
            if not res.get("ok"):
                logger.warning("business sendRichMessage: %s", res.get("description"))
                return
            await _call("deleteBusinessMessages", {
                "business_connection_id": msg.business_connection_id,
                "message_ids": [msg.message_id],
            })
        except Exception:
            logger.exception("business_message: ошибка")
