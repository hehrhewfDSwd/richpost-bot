#!/usr/bin/env python3
"""
Rich Post Bot — публикация Rich Message постов в Telegram каналы.
Требования: pip install aiogram httpx python-dotenv aiosqlite pillow aiohttp

Точка входа. Вся логика разбита по модулям:
  config.py        — переменные окружения / константы / логирование
  i18n.py           — переводы + in-memory настройки пользователя
  db.py             — SQLite: пользователи + история постов
  media.py          — скачивание/сжатие/хостинг файлов
  text_utils.py     — entities → HTML
  blocks.py         — модель блока поста → HTML / summary
  premium_emoji.py  — логика композера премиум-эмодзи (без Telegram-хендлеров)
  pending.py        — политика pending_*-полей: удаление vs редактирование
  keyboards.py       — инлайн-клавиатуры
  states.py          — FSM-состояния
  bot_instance.py     — единственное место создания Bot/Dispatcher
  rich_send.py         — sendRichMessage + проверки подписки/прав
  handlers/*           — все @dp.message/@dp.callback_query хендлеры
"""

import asyncio
import os

from aiohttp import web
from aiogram.types import BotCommand

import kb_api
import webapp_api
from bot_instance import bot, dp, fsm_storage
from config import BOT_TOKEN, OLD_BOT_TOKEN, PORT, logger
from legacy_bot import build_legacy_bot, run_legacy_bot
import error_reporting
import handlers  # noqa: F401  — импорт регистрирует все хендлеры на dp
from db import db_history_init, db_init, db_load_langs, db_uploads_init
from media import close_http_client
from rich_send import check_admin_in_channel, check_subscription, edit_rich_message, send_rich_message
from db import (
    db_delete_history, db_get_history, db_get_history_item,
    db_pin_history, db_save_history, db_unpin_history,
)
from blocks import blocks_to_html
from media import compress_image, prepare_audio, upload_to_host
from i18n import get_lang
from config import HISTORY_LIMIT, PIN_LIMIT, REQUIRED_CHANNEL

BOT_COMMANDS = [
    BotCommand(command="new", description="Начать новый пост / Start a new post"),
    BotCommand(command="help", description="Как пользоваться ботом / How to use the bot"),
    BotCommand(command="post", description="Заказать личный пост / Order a custom post"),
    BotCommand(command="buy", description="Купить бота / Buy the bot"),
    BotCommand(command="support", description="Поддержать проект / Support the project"),
    BotCommand(command="lang", description="Сменить язык / Change language"),
]


async def main():
    logger.info("Rich Post Bot запущен...")
    await db_init()
    await db_history_init()
    await db_uploads_init()
    await db_load_langs()
    await bot.set_my_commands(BOT_COMMANDS)
    error_reporting.setup(bot)  # баги и логи уровня WARNING+ летят админу в лс
    await error_reporting.announce_start()  # в лс админу: какой коммит сейчас запущен

    webapp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webapp")
    web_runner = None
    if PORT and os.path.isdir(webapp_dir):
        app = webapp_api.build_app({
            "bot_token": BOT_TOKEN,
            "bot": bot,
            "get_lang": get_lang,
            "blocks_to_html": blocks_to_html,
            "upload_to_host": upload_to_host,
            "compress_image": compress_image,
            "prepare_audio": prepare_audio,
            "send_rich_message": send_rich_message,
            "edit_rich_message": edit_rich_message,
            "check_admin_in_channel": check_admin_in_channel,
            "check_subscription": check_subscription,
            "db_save_history": db_save_history,
            "db_get_history": db_get_history,
            "db_get_history_item": db_get_history_item,
            "db_pin_history": db_pin_history,
            "db_unpin_history": db_unpin_history,
            "db_delete_history": db_delete_history,
            "history_limit": HISTORY_LIMIT,
            "pin_limit": PIN_LIMIT,
            "webapp_dir": webapp_dir,
            "required_channel": REQUIRED_CHANNEL,
        })
        kb_api.register(app, {"bot": bot, "webapp_dir": webapp_dir})  # API Android-клавиатуры + страница /keyboard
        web_runner = web.AppRunner(app)
        await web_runner.setup()
        site = web.TCPSite(web_runner, "0.0.0.0", int(PORT))
        await site.start()
        logger.info("Mini App веб-сервер запущен на порту %s", PORT)
    else:
        logger.warning(
            "Mini App веб-сервер не запущен (нет переменной PORT или папки webapp/) — "
            "работает только бот в Telegram."
        )

    legacy_bot = legacy_task = None
    if OLD_BOT_TOKEN:
        legacy_bot, legacy_dp = build_legacy_bot(OLD_BOT_TOKEN)
        legacy_task = asyncio.create_task(run_legacy_bot(legacy_bot, legacy_dp))

    try:
        await dp.start_polling(bot)
    finally:
        if legacy_task:
            legacy_task.cancel()
            try:
                await legacy_task
            except asyncio.CancelledError:
                pass
        if legacy_bot:
            await legacy_bot.session.close()
        if web_runner:
            await web_runner.cleanup()
        await close_http_client()
        await bot.session.close()
        await fsm_storage.close()
        logger.info("Rich Post Bot остановлен.")


if __name__ == "__main__":
    asyncio.run(main())
