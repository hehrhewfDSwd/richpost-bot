"""Прочие команды верхнего уровня: /buy, /support."""

from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot_instance import dp
from config import REQUIRED_CHANNEL, SUPPORT_USERNAME
from i18n import get_lang, t


@dp.message(Command("buy"))
async def cmd_buy(message: Message):
    lang = get_lang(message.from_user.id)
    await message.answer(
        t(lang,
            f"🤖 <b>Купить бота</b>\n\nЧтобы купить исходный код или готового бота под ключ, напишите: {SUPPORT_USERNAME}",
            f"🤖 <b>Buy the bot</b>\n\nTo buy the source code or a ready-made bot, write to: {SUPPORT_USERNAME}"),
        parse_mode="HTML"
    )


@dp.message(Command("support"))
async def cmd_support(message: Message):
    lang = get_lang(message.from_user.id)
    await message.answer(
        t(lang,
            f"💛 <b>Поддержать проект</b>\n\nСпасибо, что хотите поддержать бота! Лучшая поддержка — "
            f"подписка и активность на канале:\n{REQUIRED_CHANNEL}",
            f"💛 <b>Support the project</b>\n\nThanks for wanting to support the bot! The best support is "
            f"subscribing and staying active on the channel:\n{REQUIRED_CHANNEL}"),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "Открыть канал", "Open channel"), url=f"https://t.me/{REQUIRED_CHANNEL.lstrip('@')}")]
        ])
    )
