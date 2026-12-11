"""
Работа с SQLite (aiosqlite): таблица пользователей и история постов.
Ничего не знает про Telegram/aiogram — чистый слой данных.
"""

import json
from datetime import datetime

import aiosqlite

from config import DB_PATH, HISTORY_LIMIT, PIN_LIMIT
from i18n import user_default_channels, user_default_styles, user_langs

# ─── Пользователи ───────────────────────────────────────────────────────────

async def db_init():
    """Создаёт таблицу users если её нет, добавляет колонки если их не было."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id          INTEGER PRIMARY KEY,
                first_seen       TEXT NOT NULL,
                lang             TEXT NOT NULL DEFAULT 'ru'
            )
        """)
        for stmt in (
            "ALTER TABLE users ADD COLUMN lang TEXT NOT NULL DEFAULT 'ru'",
            "ALTER TABLE users ADD COLUMN default_channel TEXT",
            "ALTER TABLE users ADD COLUMN default_style TEXT NOT NULL DEFAULT 'none'",
        ):
            try:
                await db.execute(stmt)
            except Exception:
                pass  # колонка уже есть
        await db.commit()


async def db_load_langs():
    """Прогружает настройки всех пользователей в память при старте."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id, lang, default_channel, default_style FROM users") as cur:
            async for row in cur:
                user_langs[row[0]] = row[1] or "ru"
                if row[2]:
                    user_default_channels[row[0]] = row[2]
                user_default_styles[row[0]] = row[3] or "none"


async def db_ensure_user(user_id: int) -> bool:
    """Добавляет пользователя если его ещё нет. Возвращает True, если пользователь новый."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,))
        if await cur.fetchone():
            return False
        await db.execute(
            "INSERT INTO users (user_id, first_seen, lang) VALUES (?, ?, ?)",
            (user_id, datetime.now().isoformat(), "ru"),
        )
        await db.commit()
        user_langs[user_id] = "ru"
        return True


async def db_set_lang(user_id: int, lang: str):
    user_langs[user_id] = lang
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang, user_id))
        await db.commit()


async def db_set_default_channel(user_id: int, channel: str | None):
    if channel:
        user_default_channels[user_id] = channel
    else:
        user_default_channels.pop(user_id, None)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET default_channel = ? WHERE user_id = ?", (channel, user_id))
        await db.commit()


async def db_set_default_style(user_id: int, style: str):
    user_default_styles[user_id] = style
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET default_style = ? WHERE user_id = ?", (style, user_id))
        await db.commit()


# ─── История постов ─────────────────────────────────────────────────────────

async def db_history_init():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS post_history (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL,
                created_at  TEXT NOT NULL,
                blocks_json TEXT,
                html        TEXT NOT NULL,
                pinned      INTEGER NOT NULL DEFAULT 0
            )
        """)
        # chat_id/message_id — куда и каким сообщением фактически ушёл пост.
        # Нужны, чтобы потом отредактировать уже опубликованное сообщение
        # через editRichMessage вместо публикации нового поста (см.
        # rich_send.edit_rich_message и handlers/preview.py::cb_update_sent_post).
        for stmt in (
            "ALTER TABLE post_history ADD COLUMN chat_id TEXT",
            "ALTER TABLE post_history ADD COLUMN message_id INTEGER",
        ):
            try:
                await db.execute(stmt)
            except Exception:
                pass  # колонка уже есть
        await db.commit()


async def db_save_history(user_id: int, blocks: list, html: str,
                          chat_id: str | int | None = None, message_id: int | None = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO post_history (user_id, created_at, blocks_json, html, pinned, chat_id, message_id) "
            "VALUES (?, ?, ?, ?, 0, ?, ?)",
            (user_id, datetime.now().isoformat(), json.dumps(blocks) if blocks else None, html,
             str(chat_id) if chat_id is not None else None, message_id)
        )
        await db.commit()
    await db_evict_old_history(user_id)


async def db_update_history(post_id: int, blocks: list, html: str) -> None:
    """
    Перезаписывает содержимое уже существующей записи истории на месте
    (используется после editRichMessage — пост в канале/диалоге тот же самый
    message_id, просто с новым содержимым). chat_id/message_id/pinned не
    трогаем — они не меняются при редактировании уже отправленного поста.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE post_history SET blocks_json = ?, html = ?, created_at = ? WHERE id = ?",
            (json.dumps(blocks) if blocks else None, html, datetime.now().isoformat(), post_id)
        )
        await db.commit()


async def db_evict_old_history(user_id: int):
    """Оставляет только HISTORY_LIMIT самых свежих незакреплённых постов, остальные удаляет."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id FROM post_history WHERE user_id = ? AND pinned = 0 ORDER BY created_at DESC",
            (user_id,)
        )
        rows = await cur.fetchall()
        stale_ids = [r[0] for r in rows[HISTORY_LIMIT:]]
        if stale_ids:
            qmarks = ",".join("?" * len(stale_ids))
            await db.execute(f"DELETE FROM post_history WHERE id IN ({qmarks})", stale_ids)
            await db.commit()


def _row_to_history_item(r) -> dict:
    return {
        "id": r[0], "created_at": r[1], "blocks": json.loads(r[2]) if r[2] else [], "html": r[3],
        "pinned": bool(r[4]), "chat_id": r[5], "message_id": r[6],
    }


async def db_get_history(user_id: int) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, created_at, blocks_json, html, pinned, chat_id, message_id FROM post_history "
            "WHERE user_id = ? ORDER BY pinned DESC, created_at DESC",
            (user_id,)
        )
        rows = await cur.fetchall()
    return [_row_to_history_item(r) for r in rows]


async def db_get_history_item(user_id: int, post_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, created_at, blocks_json, html, pinned, chat_id, message_id "
            "FROM post_history WHERE user_id = ? AND id = ?",
            (user_id, post_id)
        )
        r = await cur.fetchone()
    return _row_to_history_item(r) if r else None


async def db_pin_history(user_id: int, post_id: int) -> bool:
    """Возвращает False, если уже закреплено PIN_LIMIT постов."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM post_history WHERE user_id = ? AND pinned = 1", (user_id,))
        (count,) = await cur.fetchone()
        if count >= PIN_LIMIT:
            return False
        await db.execute("UPDATE post_history SET pinned = 1 WHERE user_id = ? AND id = ?", (user_id, post_id))
        await db.commit()
    return True


async def db_unpin_history(user_id: int, post_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE post_history SET pinned = 0 WHERE user_id = ? AND id = ?", (user_id, post_id))
        await db.commit()
    await db_evict_old_history(user_id)


async def db_delete_history(user_id: int, post_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM post_history WHERE user_id = ? AND id = ?", (user_id, post_id))
        await db.commit()


# ─── Дневные лимиты на загрузку фото/аудио ─────────────────────────────────
# Отдельно от общего антифлуда (middleware.ThrottlingMiddleware): здесь
# ограничивается число дорогих операций (скачать с Telegram + залить на
# файлхостинг) в сутки на пользователя, а не частота действий вообще.

_UPLOAD_COLUMNS = {"photo": "photo_count", "audio": "audio_count"}


async def db_uploads_init():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS daily_uploads (
                user_id     INTEGER NOT NULL,
                day         TEXT NOT NULL,
                photo_count INTEGER NOT NULL DEFAULT 0,
                audio_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, day)
            )
        """)
        await db.commit()


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


async def db_get_daily_upload_count(user_id: int, kind: str) -> int:
    """kind: 'photo' | 'audio'. Возвращает, сколько уже загружено сегодня."""
    column = _UPLOAD_COLUMNS[kind]
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(f"SELECT {column} FROM daily_uploads WHERE user_id = ? AND day = ?", (user_id, _today()))
        row = await cur.fetchone()
    return row[0] if row else 0


async def db_increment_daily_upload(user_id: int, kind: str) -> None:
    """Учитывает одну успешную загрузку. Вызывать ПОСЛЕ успешной заливки на
    хостинг — неудачные попытки квоту не тратят."""
    column = _UPLOAD_COLUMNS[kind]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"INSERT INTO daily_uploads (user_id, day, {column}) VALUES (?, ?, 1) "
            f"ON CONFLICT(user_id, day) DO UPDATE SET {column} = {column} + 1",
            (user_id, _today())
        )
        await db.commit()
