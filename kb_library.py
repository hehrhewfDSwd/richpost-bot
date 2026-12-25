"""
Библиотека клавиатуры: сообщения с премиум-эмодзи и форматированием, которые пользователь
отправил боту. Системный буфер Android не переносит id премиум-эмодзи, а сообщение, пришедшее боту,
содержит их в entities, поэтому так их можно сохранить надёжно.

Связка устройства с аккаунтом: клавиатура создаёт случайный токен и открывает
https://t.me/<бот>?start=kb_<токен>. Бот запоминает хэш токена и id пользователя.
Дальше клавиатура получает библиотеку по токену (GET /api/kb/library).
"""

import hashlib
import json
import re
import time

import aiosqlite

from config import DB_PATH

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
ITEMS_LIMIT = 200

_ready = False

_ENTITY_MARKS = {
    "bold": "b", "italic": "i", "underline": "u", "strikethrough": "s",
    "spoiler": "sp", "code": "c", "pre": "c",
}


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def _db() -> aiosqlite.Connection:
    global _ready
    db = await aiosqlite.connect(DB_PATH)
    if not _ready:
        await db.execute("CREATE TABLE IF NOT EXISTS kb_links (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at REAL NOT NULL)")
        await db.execute("CREATE INDEX IF NOT EXISTS kb_links_user ON kb_links(user_id)")
        await db.execute("CREATE TABLE IF NOT EXISTS kb_items (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL, marks TEXT NOT NULL, created_at REAL NOT NULL)")
        await db.execute("CREATE INDEX IF NOT EXISTS kb_items_user ON kb_items(user_id, id)")
        await db.commit()
        _ready = True
    return db


def entities_to_marks(text: str, entities) -> list[dict]:
    """Entities Telegram (UTF-16, как и в клавиатуре) -> метки клавиатуры."""
    marks: list[dict] = []
    for e in entities or []:
        s, n = int(e.offset), int(e.length)
        if n <= 0:
            continue
        t = e.type
        if t in _ENTITY_MARKS:
            marks.append({"k": _ENTITY_MARKS[t], "s": s, "e": s + n})
        elif t == "text_link" and getattr(e, "url", None):
            marks.append({"k": "a", "s": s, "e": s + n, "v": e.url})
        elif t == "custom_emoji" and getattr(e, "custom_emoji_id", None):
            marks.append({"k": "e", "s": s, "e": s + n, "v": str(e.custom_emoji_id)})
    return marks


async def link(token: str, user_id: int) -> None:
    db = await _db()
    try:
        await db.execute("INSERT OR REPLACE INTO kb_links (token_hash, user_id, created_at) VALUES (?, ?, ?)", (token_hash(token), user_id, time.time()))
        await db.commit()
    finally:
        await db.close()


async def user_for(token: str) -> int | None:
    if not TOKEN_RE.match(token or ""):
        return None
    db = await _db()
    try:
        cur = await db.execute("SELECT user_id FROM kb_links WHERE token_hash = ?", (token_hash(token),))
        row = await cur.fetchone()
        return row[0] if row else None
    finally:
        await db.close()


async def is_linked(user_id: int) -> bool:
    db = await _db()
    try:
        cur = await db.execute("SELECT 1 FROM kb_links WHERE user_id = ? LIMIT 1", (user_id,))
        return await cur.fetchone() is not None
    finally:
        await db.close()


async def add_item(user_id: int, text: str, marks: list[dict]) -> int:
    db = await _db()
    try:
        cur = await db.execute("INSERT INTO kb_items (user_id, text, marks, created_at) VALUES (?, ?, ?, ?)", (user_id, text[:4000], json.dumps(marks, ensure_ascii=False), time.time()))
        await db.execute(
            "DELETE FROM kb_items WHERE user_id = ? AND id NOT IN (SELECT id FROM kb_items WHERE user_id = ? ORDER BY id DESC LIMIT ?)",
            (user_id, user_id, ITEMS_LIMIT))
        await db.commit()
        return cur.lastrowid
    finally:
        await db.close()


async def list_items(user_id: int, limit: int = 100) -> list[dict]:
    db = await _db()
    try:
        cur = await db.execute("SELECT id, text, marks, created_at FROM kb_items WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit))
        rows = await cur.fetchall()
    finally:
        await db.close()
    return [{"id": r[0], "text": r[1], "marks": json.loads(r[2]), "ts": int(r[3])} for r in rows]


async def delete_item(user_id: int, item_id: int) -> None:
    db = await _db()
    try:
        await db.execute("DELETE FROM kb_items WHERE user_id = ? AND id = ?", (user_id, item_id))
        await db.commit()
    finally:
        await db.close()
