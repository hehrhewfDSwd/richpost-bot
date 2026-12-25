"""
Подключение клавиатуры и сбор сообщений с премиум-эмодзи (см. kb_library.py).

  /start kb_<токен>   привязать клавиатуру к вашему аккаунту и включить режим сбора на 15 минут
  /kbsave             снова включить режим сбора
  /kbdone             выключить режим сбора

В режиме сбора любое присланное или пересланное сообщение сохраняется в библиотеку клавиатуры
вместе с форматированием и премиум-эмодзи. Вне режима сбора бот работает как обычно.
Модуль импортируется раньше остальных хендлеров, чтобы «/start kb_…» не попал в обычный /start.
"""

import time

from aiogram.filters import Command
from aiogram.types import Message

import kb_library
from bot_instance import dp
from config import logger

COLLECT_SECONDS = 15 * 60
_collect_until: dict[int, float] = {}


def _active(user_id: int) -> bool:
    return _collect_until.get(user_id, 0) > time.time()


@dp.message(Command("start"), lambda m: (m.text or "").startswith("/start kb_"))
async def kb_link_start(m: Message):
    token = (m.text or "").split("kb_", 1)[1].strip()
    if not kb_library.TOKEN_RE.match(token):
        await m.answer("Ссылка подключения повреждена. Откройте её ещё раз из настроек клавиатуры.")
        return
    await kb_library.link(token, m.from_user.id)
    _collect_until[m.from_user.id] = time.time() + COLLECT_SECONDS
    await m.answer(
        "Клавиатура подключена.\n\n"
        "Отправьте или перешлите сюда сообщения с премиум-эмодзи или форматированием, и я сохраню их в вашу клавиатуру "
        "(вкладка «Мои» в эмодзи и раздел «Из Telegram» в буфере).\n\n"
        "Режим сбора включён на 15 минут. Завершить: /kbdone. Включить снова: /kbsave.")


@dp.message(Command("kbsave"))
async def kb_save_on(m: Message):
    if not await kb_library.is_linked(m.from_user.id):
        await m.answer("Сначала подключите клавиатуру: Настройки клавиатуры, блок «Библиотека из Telegram», кнопка «Подключить Telegram».")
        return
    _collect_until[m.from_user.id] = time.time() + COLLECT_SECONDS
    await m.answer("Режим сбора включён на 15 минут. Присылайте или пересылайте сообщения. Завершить: /kbdone.")


@dp.message(Command("kbdone"))
async def kb_save_off(m: Message):
    _collect_until.pop(m.from_user.id, None)
    await m.answer("Готово. Сохранённое появится в клавиатуре после обновления списка.")


@dp.message(lambda m: bool(m.from_user) and _active(m.from_user.id) and bool(m.text or m.caption) and not (m.text or "").startswith("/"))
async def kb_collect(m: Message):
    try:
        text = m.text or m.caption or ""
        entities = m.entities if m.text else m.caption_entities
        marks = kb_library.entities_to_marks(text, entities)
        await kb_library.add_item(m.from_user.id, text, marks)
        emoji = sum(1 for x in marks if x["k"] == "e")
        _collect_until[m.from_user.id] = time.time() + COLLECT_SECONDS
        await m.answer(f"Сохранено в клавиатуру. Премиум-эмодзи: {emoji}. Можно прислать ещё, завершить: /kbdone.")
    except Exception:
        logger.exception("kb_collect: ошибка")
        await m.answer("Не удалось сохранить сообщение.")
