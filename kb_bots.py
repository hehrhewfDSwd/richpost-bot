"""
Свои боты для клавиатуры.

Пользователь может подключить в клавиатуре собственного бота, чтобы инлайн-режим, Business и библиотека
эмодзи работали через него, а не через @richpostapp. Для этого сервер принимает обновления такого бота
по вебхуку (POST /kbbot/<id бота>) и обрабатывает их отдельным диспетчером `kb_dp`: только клавиатурные
функции (инлайн, Business, сбор эмодзи) и «/start» с пояснением. Остальной функционал Rich Post в таких
ботах не работает.

Токен бота нужен серверу, чтобы отвечать от его имени. Он хранится в базе; если задана переменная
KB_BOT_KEY (ключ Fernet), токены шифруются:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
Отключение бота в клавиатуре удаляет токен из базы и снимает вебхук.
"""

import asyncio
import hmac
import os
import re
import secrets
import time
from collections import OrderedDict

import aiosqlite
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message
from aiohttp import web

import kb_library
from config import BOT_TOKEN, DB_PATH, OLD_BOT_TOKEN, PUBLIC_URL, REQUIRED_CHANNEL, logger

KB_NOTICE = f"Этот бот используется для клавиатуры {REQUIRED_CHANNEL}"
BOT_TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,50}$")
MAX_BOTS_PER_DEVICE = 3
ALLOWED_UPDATES = ["message", "inline_query", "business_connection", "business_message"]

kb_dp = Dispatcher()
_ready_dispatcher = False
_bots: "OrderedDict[int, tuple[Bot, str]]" = OrderedDict()   # кэш Bot по id (токен для проверки подмены)
_db_ready = False


class BotError(Exception):
    """Ошибка подключения бота; code уходит в клавиатуру и переводится там в понятный текст."""
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ─── шифрование токена (необязательное) ──────────────────────────────────────

def _fernet():
    key = os.getenv("KB_BOT_KEY", "").strip()
    if not key:
        return None
    try:
        from cryptography.fernet import Fernet
        return Fernet(key.encode())
    except Exception:
        logger.warning("KB_BOT_KEY задан, но не подходит как ключ Fernet: токены хранятся без шифрования")
        return None


def _enc(token: str) -> str:
    f = _fernet()
    return "enc:" + f.encrypt(token.encode()).decode() if f else token


def _dec(stored: str) -> str:
    if stored.startswith("enc:"):
        f = _fernet()
        if not f:
            raise RuntimeError("токен зашифрован, но KB_BOT_KEY не задан")
        return f.decrypt(stored[4:].encode()).decode()
    return stored


# ─── база ────────────────────────────────────────────────────────────────────

async def _db() -> aiosqlite.Connection:
    global _db_ready
    db = await aiosqlite.connect(DB_PATH)
    if not _db_ready:
        await db.execute("CREATE TABLE IF NOT EXISTS kb_bots (bot_id INTEGER PRIMARY KEY, username TEXT NOT NULL, token TEXT NOT NULL, secret TEXT NOT NULL, owner_hash TEXT NOT NULL, created_at REAL NOT NULL)")
        await db.execute("CREATE INDEX IF NOT EXISTS kb_bots_owner ON kb_bots(owner_hash)")
        await db.commit()
        _db_ready = True
    return db


async def _rows_for_owner(owner_hash: str):
    db = await _db()
    try:
        cur = await db.execute("SELECT bot_id, username, token, secret FROM kb_bots WHERE owner_hash = ?", (owner_hash,))
        return await cur.fetchall()
    finally:
        await db.close()


async def status(device_token: str) -> str | None:
    """Имя подключённого бота этого устройства (без @) или None."""
    if not kb_library.TOKEN_RE.match(device_token or ""):
        return None
    rows = await _rows_for_owner(kb_library.token_hash(device_token))
    return rows[0][1] if rows else None


# ─── подключение / отключение ────────────────────────────────────────────────

async def connect(device_token: str, bot_token: str) -> dict:
    if not kb_library.TOKEN_RE.match(device_token or ""):
        raise BotError("bad_token")
    bot_token = (bot_token or "").strip()
    if not BOT_TOKEN_RE.match(bot_token):
        raise BotError("bad_bot_token")
    if bot_token in (BOT_TOKEN, OLD_BOT_TOKEN):
        raise BotError("main_bot")
    if not PUBLIC_URL.startswith("https://"):
        raise BotError("no_public_url")
    owner = kb_library.token_hash(device_token)

    bot = Bot(token=bot_token)
    try:
        try:
            me = await bot.get_me()
        except Exception:
            raise BotError("bot_check_failed")
        existing = await _rows_for_owner(owner)
        if len([r for r in existing if r[0] != me.id]) >= MAX_BOTS_PER_DEVICE:
            raise BotError("too_many_bots")
        secret = secrets.token_urlsafe(32)
        try:
            await bot.set_webhook(url=f"{PUBLIC_URL}/kbbot/{me.id}", secret_token=secret,
                                  allowed_updates=ALLOWED_UPDATES, drop_pending_updates=True)
        except Exception:
            logger.exception("kb_bots: setWebhook не удался для бота %s", me.id)
            raise BotError("webhook_failed")
        db = await _db()
        try:
            await db.execute("INSERT OR REPLACE INTO kb_bots (bot_id, username, token, secret, owner_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                             (me.id, me.username or str(me.id), _enc(bot_token), secret, owner, time.time()))
            await db.commit()
        finally:
            await db.close()
        await _forget(me.id)
        return {"id": me.id, "username": me.username}
    finally:
        await bot.session.close()


async def disconnect(device_token: str) -> int:
    """Снимает вебхуки и удаляет токены ботов этого устройства. Возвращает, сколько ботов отключено."""
    if not kb_library.TOKEN_RE.match(device_token or ""):
        raise BotError("bad_token")
    owner = kb_library.token_hash(device_token)
    rows = await _rows_for_owner(owner)
    for bot_id, _name, stored, _secret in rows:
        try:
            b = Bot(token=_dec(stored))
            try:
                await b.delete_webhook(drop_pending_updates=False)
            finally:
                await b.session.close()
        except Exception:
            logger.warning("kb_bots: не удалось снять вебхук бота %s", bot_id, exc_info=True)
        await _forget(bot_id)
    db = await _db()
    try:
        await db.execute("DELETE FROM kb_bots WHERE owner_hash = ?", (owner,))
        await db.commit()
    finally:
        await db.close()
    return len(rows)


async def _forget(bot_id: int) -> None:
    item = _bots.pop(bot_id, None)
    if item:
        try:
            await item[0].session.close()
        except Exception:
            pass


# ─── диспетчер ботов пользователей ───────────────────────────────────────────

async def _custom_start(message: Message):
    await message.answer(KB_NOTICE)


def ensure_dispatcher() -> Dispatcher:
    """Регистрирует обработчики один раз. Импорт ленивый: handlers тянут kb_api, а тот этот модуль."""
    global _ready_dispatcher
    if _ready_dispatcher:
        return kb_dp
    from handlers import business, inline, kb_library as lib_handlers
    lib_handlers.register(kb_dp)        # «/start kb_…» (подключение клавиатуры), /kbsave, /kbdone, сбор сообщений
    kb_dp.message.register(_custom_start, Command("start"))   # любой другой /start
    inline.register(kb_dp)
    business.register(kb_dp)
    _ready_dispatcher = True
    return kb_dp


async def _bot_for(bot_id: int):
    db = await _db()
    try:
        cur = await db.execute("SELECT token, secret FROM kb_bots WHERE bot_id = ?", (bot_id,))
        row = await cur.fetchone()
    finally:
        await db.close()
    if not row:
        return None, None
    token = _dec(row[0])
    cached = _bots.get(bot_id)
    if cached and cached[1] == token:
        _bots.move_to_end(bot_id)
        return cached[0], row[1]
    bot = Bot(token=token)
    _bots[bot_id] = (bot, token)
    while len(_bots) > 50:
        _, (old, _t) = _bots.popitem(last=False)
        asyncio.create_task(old.session.close())
    return bot, row[1]


async def webhook(request: web.Request) -> web.Response:
    try:
        bot_id = int(request.match_info["bot_id"])
    except ValueError:
        return web.Response(status=404)
    bot, secret = await _bot_for(bot_id)
    if bot is None:
        return web.Response(status=404)
    got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(got.encode(), secret.encode()):
        return web.Response(status=403)
    try:
        data = await request.json()
        await ensure_dispatcher().feed_raw_update(bot, data)
    except Exception:
        logger.exception("kb_bots: ошибка обработки обновления бота %s", bot_id)
    return web.Response(text="ok")   # всегда 200, чтобы Telegram не повторял обновление


def register(app: web.Application) -> None:
    app.router.add_post("/kbbot/{bot_id}", webhook)
