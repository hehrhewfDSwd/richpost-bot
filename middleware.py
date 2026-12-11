"""
Антифлуд: не даёт одному пользователю засыпать бота сообщениями/кликами
чаще, чем раз в THROTTLE_RATE_LIMIT_SECONDS. Один общий инстанс применяется
и к message, и к callback_query (регистрируется в bot_instance.py) — так что
быстрый месседж сразу после клика тоже попадёт под throttling, у обоих типов
общий "последний тайм-штамп" на пользователя.

Это отдельная защита от дневных лимитов на загрузку фото/аудио (см.
db.db_get_daily_upload_count/db_increment_daily_upload) — та ограничивает
число дорогих операций в сутки, а это ограничивает частоту любых действий
вообще (защита от спам-кликов и флуд-атак).
"""

import time

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from i18n import get_lang, t


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self, rate_limit: float = 0.7, warn_cooldown: float = 3.0):
        self.rate_limit = rate_limit
        self.warn_cooldown = warn_cooldown
        self._last_call: dict[int, float] = {}
        self._last_warn: dict[int, float] = {}

    async def __call__(self, handler, event: TelegramObject, data: dict):
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)

        now = time.monotonic()
        elapsed = now - self._last_call.get(user.id, 0.0)

        if elapsed < self.rate_limit:
            # Флудит — хендлер не вызываем, событие "проглатывается".
            # Предупреждение шлём не чаще раза в warn_cooldown секунд, чтобы
            # само предупреждение не превращалось в дополнительный флуд.
            if now - self._last_warn.get(user.id, 0.0) > self.warn_cooldown:
                self._last_warn[user.id] = now
                lang = get_lang(user.id)
                text = t(lang, "⏳ Слишком быстро — подожди секунду.", "⏳ Too fast — wait a second.")
                try:
                    if isinstance(event, CallbackQuery):
                        await event.answer(text)
                    elif isinstance(event, Message):
                        await event.answer(text)
                except Exception:
                    pass
            return

        self._last_call[user.id] = now
        return await handler(event, data)
