"""
Старый бот: второй токен в том же сервисе. На /start пишет, что бот переехал.
Никаких общих состояний с основным ботом — отдельные Bot и Dispatcher.
"""

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

from config import NEW_BOT_USERNAME, logger


def build_legacy_bot(token: str) -> tuple[Bot, Dispatcher]:
    legacy_bot = Bot(token=token)
    legacy_dp = Dispatcher()
    text = "\n".join([f"Бот перешел в {NEW_BOT_USERNAME}"] * 3)

    @legacy_dp.message(Command("start"))
    async def _start(message: Message):
        await message.answer(text)

    return legacy_bot, legacy_dp


async def run_legacy_bot(legacy_bot: Bot, legacy_dp: Dispatcher) -> None:
    """Ошибка старого бота (например, неверный токен) не должна ронять основного."""
    try:
        logger.info("Старый бот запущен (отвечает только на /start)")
        await legacy_dp.start_polling(legacy_bot, handle_signals=False)
    except Exception:
        logger.exception("Старый бот остановился из-за ошибки")
