"""Меню настроек: смена языка, канал по умолчанию."""

from aiogram import F
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot_instance import bot, dp
from db import db_set_default_channel, db_set_lang
from i18n import get_default_channel, get_lang, t
from keyboards import back_button, settings_keyboard
from rich_send import check_admin_in_channel
from states import PostStates


def settings_text(lang: str, user_id: int) -> str:
    channel = get_default_channel(user_id) or t(lang, "не задан", "not set")
    lang_label = "🇷🇺 Русский" if lang == "ru" else "🇬🇧 English"
    return t(lang,
        f'<tg-emoji emoji-id="5341715473882955310">⚙️</tg-emoji> <b>Настройки</b>\n\n'
        f'<tg-emoji emoji-id="5447410659077661506">🌐</tg-emoji> Язык: <b>{lang_label}</b>\n'
        f'<tg-emoji emoji-id="5278528159837348960">📢</tg-emoji> Канал по умолчанию: <b>{channel}</b>\n\n'
        f"Что поменять?",
        f'<tg-emoji emoji-id="5341715473882955310">⚙️</tg-emoji> <b>Settings</b>\n\n'
        f'<tg-emoji emoji-id="5447410659077661506">🌐</tg-emoji> Language: <b>{lang_label}</b>\n'
        f'<tg-emoji emoji-id="5278528159837348960">📢</tg-emoji> Default channel: <b>{channel}</b>\n\n'
        f"What do you want to change?"
    )


@dp.callback_query(F.data == "menu_settings")
async def cb_menu_settings(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await call.message.edit_text(settings_text(lang, call.from_user.id), reply_markup=settings_keyboard(lang), parse_mode="HTML")


@dp.callback_query(F.data == "settings_lang")
async def cb_settings_lang(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    ru_mark = "✅ " if lang == "ru" else ""
    en_mark = "✅ " if lang == "en" else ""
    await call.message.edit_text(
        t(lang, '<tg-emoji emoji-id="5447410659077661506">🌐</tg-emoji> Выбери язык:',
                '<tg-emoji emoji-id="5447410659077661506">🌐</tg-emoji> Choose a language:'),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"{ru_mark}Русский", callback_data="setlang_ru")],
            [InlineKeyboardButton(text=f"{en_mark}English", callback_data="setlang_en")],
            [back_button(lang, "menu_settings")],
        ])
    )


@dp.callback_query(F.data.in_({"setlang_ru", "setlang_en"}))
async def cb_settings_set_lang(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = "ru" if call.data == "setlang_ru" else "en"
    await db_set_lang(call.from_user.id, lang)
    await call.message.edit_text(settings_text(lang, call.from_user.id), reply_markup=settings_keyboard(lang), parse_mode="HTML")


@dp.callback_query(F.data == "settings_channel")
async def cb_settings_channel(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    current = get_default_channel(call.from_user.id)
    rows = []
    if current:
        rows.append([InlineKeyboardButton(text=t(lang, "🗑 Убрать канал по умолчанию", "🗑 Clear default channel"),
                                          callback_data="clear_default_channel")])
    rows.append([back_button(lang, "menu_settings")])
    await state.set_state(PostStates.settings_channel_input)
    await call.message.edit_text(
        t(lang,
            "📢 Пришли username канала, который использовать по умолчанию при публикации.\n\n"
            "Пример: @MyChannel или -100xxxxxxxxxx\n\n"
            "Бот и ты должны быть администраторами этого канала.",
            "📢 Send the channel username to use as default when publishing.\n\n"
            "Example: @MyChannel or -100xxxxxxxxxx\n\n"
            "The bot and you must both be admins of that channel."),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@dp.callback_query(F.data == "clear_default_channel")
async def cb_clear_default_channel(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await db_set_default_channel(call.from_user.id, None)
    await call.message.edit_text(settings_text(lang, call.from_user.id), reply_markup=settings_keyboard(lang), parse_mode="HTML")


@dp.message(StateFilter(PostStates.settings_channel_input), F.text)
async def got_settings_channel(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    channel = message.text.strip()
    if not channel.startswith("@") and not channel.lstrip("-").isdigit():
        await message.answer(t(lang, "Неверный формат. Введи @username или числовой ID канала.",
                                     "Invalid format. Enter @username or the channel's numeric ID."))
        return
    msg = await message.answer(t(lang, "⏳ Проверяю права администратора...", "⏳ Checking admin rights..."))
    is_admin = await check_admin_in_channel(bot, message.from_user.id, channel)
    if not is_admin:
        await msg.edit_text(t(lang, f"❌ Либо у тебя, либо у меня нет прав администратора в {channel}. Канал не сохранён.",
                                    f"❌ Either you or the bot isn't an admin in {channel}. Channel not saved."))
        return
    await db_set_default_channel(message.from_user.id, channel)
    await state.set_state(None)
    await msg.edit_text(t(lang, f"✅ Канал по умолчанию: {channel}", f"✅ Default channel: {channel}"))
    await message.answer(settings_text(lang, message.from_user.id), reply_markup=settings_keyboard(lang), parse_mode="HTML")
