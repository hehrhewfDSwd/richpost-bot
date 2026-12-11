"""
Единственное место, где создаются Bot/Dispatcher/FSM-storage.
handlers/* импортируют `bot` и `dp` отсюда — это устраняет циклический
импорт, который был бы неизбежен, если бы `bot` жил в main.py и хендлеры
пытались бы импортировать его из main.
"""

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config import BOT_TOKEN, REDIS_URL, THROTTLE_RATE_LIMIT_SECONDS, logger
from middleware import ThrottlingMiddleware

bot = Bot(token=BOT_TOKEN)

if REDIS_URL:
    # Импортируется лениво: пакет `redis` нужен только тем, кто реально
    # настроил REDIS_URL — без него MemoryStorage работает без лишней зависимости.
    from aiogram.fsm.storage.redis import RedisStorage
    fsm_storage = RedisStorage.from_url(REDIS_URL)
    logger.info("FSM storage: Redis (состояние переживёт редеплой)")
else:
    fsm_storage = MemoryStorage()
    logger.warning(
        "REDIS_URL не задан — используется MemoryStorage. "
        "Прогресс пользователей будет теряться при каждом рестарте/редеплое."
    )

dp = Dispatcher(storage=fsm_storage)

# Общий инстанс — один "последний тайм-штамп" на пользователя для обоих
# типов апдейтов, см. middleware.py.
_throttling = ThrottlingMiddleware(rate_limit=THROTTLE_RATE_LIMIT_SECONDS)
dp.message.middleware(_throttling)
dp.callback_query.middleware(_throttling)

# Последнее «экранное» сообщение (меню/выбор языка и т.п.), отправленное каждому
# пользователю НОВЫМ сообщением (не редактированием) — чтобы при повторных
# /start и /lang не копились старые меню в чате.
last_menu_message: dict[int, int] = {}


async def send_menu(chat_id: int, user_id: int, text: str, kb=None, parse_mode: str = "HTML"):
    """Отправляет новое меню-сообщение, предварительно удаляя предыдущее такое же у этого пользователя."""
    old_id = last_menu_message.get(user_id)
    if old_id:
        try:
            await bot.delete_message(chat_id, old_id)
        except Exception:
            pass  # старое сообщение уже удалено/недоступно — не страшно
    msg = await bot.send_message(chat_id, text, parse_mode=parse_mode, reply_markup=kb)
    last_menu_message[user_id] = msg.message_id
    return msg
