"""/start, /lang, главное меню, запуск сборки нового поста."""

from aiogram import F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot_instance import bot, dp, send_menu
from config import REQUIRED_CHANNEL
from db import db_ensure_user, db_set_lang
from handlers.builder import start_new_post_flow
from i18n import get_lang, t
from keyboards import lang_keyboard, main_menu_keyboard, main_menu_text, subscribe_keyboard
from rich_send import check_subscription


@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    is_new = await db_ensure_user(message.from_user.id)

    if is_new:
        await send_menu(message.chat.id, message.from_user.id,
                        '<tg-emoji emoji-id="5447410659077661506">🌐</tg-emoji> Выбери язык / Choose language:',
                        lang_keyboard())
        return

    lang = get_lang(message.from_user.id)
    if not await check_subscription(bot, message.from_user.id, REQUIRED_CHANNEL, message.from_user.username):
        await send_menu(
            message.chat.id, message.from_user.id,
            t(lang, '<tg-emoji emoji-id="5235546476486074519">🔒</tg-emoji> Чтобы пользоваться ботом, подпишись на канал:',
                    '<tg-emoji emoji-id="5235546476486074519">🔒</tg-emoji> To use the bot, subscribe to the channel:'),
            subscribe_keyboard(lang, REQUIRED_CHANNEL)
        )
        return

    await send_menu(message.chat.id, message.from_user.id, main_menu_text(lang), main_menu_keyboard(lang))


@dp.message(Command("lang"))
async def cmd_lang(message: Message, state: FSMContext):
    await send_menu(message.chat.id, message.from_user.id,
                    '<tg-emoji emoji-id="5447410659077661506">🌐</tg-emoji> Выбери язык / Choose language:',
                    lang_keyboard())


@dp.callback_query(F.data.in_({"lang_ru", "lang_en"}))
async def cb_set_lang(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = "ru" if call.data == "lang_ru" else "en"
    await db_set_lang(call.from_user.id, lang)

    if not await check_subscription(bot, call.from_user.id, REQUIRED_CHANNEL, call.from_user.username):
        try:
            await call.message.edit_text(
                t(lang, '<tg-emoji emoji-id="5235546476486074519">🔒</tg-emoji> Чтобы пользоваться ботом, подпишись на канал:',
                        '<tg-emoji emoji-id="5235546476486074519">🔒</tg-emoji> To use the bot, subscribe to the channel:'),
                reply_markup=subscribe_keyboard(lang, REQUIRED_CHANNEL),
                parse_mode="HTML"
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc):
                raise
        return

    try:
        await call.message.edit_text(main_menu_text(lang), reply_markup=main_menu_keyboard(lang), parse_mode="HTML")
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@dp.callback_query(F.data == "menu_new_post")
async def cb_menu_new_post(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    if not await check_subscription(bot, call.from_user.id, REQUIRED_CHANNEL, call.from_user.username):
        await call.message.answer(
            t(lang, '<tg-emoji emoji-id="5235546476486074519">🔒</tg-emoji> Чтобы пользоваться ботом, подпишись на канал:',
                    '<tg-emoji emoji-id="5235546476486074519">🔒</tg-emoji> To use the bot, subscribe to the channel:'),
            reply_markup=subscribe_keyboard(lang, REQUIRED_CHANNEL),
            parse_mode="HTML"
        )
        return
    await start_new_post_flow(call.message, state, lang)


@dp.callback_query(F.data == "menu_main")
async def cb_menu_main(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await call.message.edit_text(main_menu_text(lang), reply_markup=main_menu_keyboard(lang), parse_mode="HTML")


@dp.callback_query(F.data == "check_sub")
async def cb_check_sub(call: CallbackQuery, state: FSMContext):
    lang = get_lang(call.from_user.id)
    if await check_subscription(bot, call.from_user.id, REQUIRED_CHANNEL, call.from_user.username):
        await call.answer(t(lang, "✅ Подписка подтверждена!", "✅ Subscription confirmed!"))
        await call.message.edit_text(main_menu_text(lang), reply_markup=main_menu_keyboard(lang), parse_mode="HTML")
    else:
        await call.answer(t(lang, "❌ Подписка не найдена. Подпишись и попробуй снова.",
                                  "❌ Subscription not found. Subscribe and try again."), show_alert=True)


def how_to_use_text(lang: str) -> str:
    return t(lang,
        "📖 <b>Как пользоваться ботом</b>\n\n"
        "Пост собирается из блоков — присылай их по одному, каждый добавляется в конец поста.\n\n"
        "<b>Как вводить контент:</b>\n"
        "— Просто напиши текст сообщением — бот предложит выбрать формат (обычный / жирный / курсив)\n"
        "— Отправь фото или видео как обычно — добавится сразу как блок, для фото бот ещё спросит подпись\n"
        "— Готовую HTML-разметку Rich Message целиком можно прислать отдельно, командой /post\n"
        "— 💎 Премиум-эмодзи вставляй прямо в текст с клавиатуры Telegram — сохранятся автоматически\n\n"
        "<b>Кнопки под сообщением:</b>\n"
        "🖼 <b>Коллаж</b> — собрать несколько фото в сетку\n"
        "🎞 <b>Слайдшоу</b> — собрать листающиеся фото/видео\n"
        "❝ <b>Цитата</b> — блок цитирования, с автором или без\n"
        "📊 <b>Таблица</b> — вставить таблицу (заполняется по клеточкам)\n"
        "📋 <b>Список</b> — маркированный/нумерованный список\n"
        "🔽 <b>Детали</b> — раскрывающийся блок (спойлер) со своим заголовком; внутри можно добавлять текст, фото и таблицы — так же, как в основном посте\n"
        "∑ <b>Формула</b> — математическая формула\n"
        "🔠 <b>Заголовок</b> — заголовок H1–H6\n"
        "➖ <b>Разделитель</b> — горизонтальная линия между блоками\n"
        "🎵 <b>Аудио / Музыка</b> — прикрепить музыкальный файл или голосовое сообщение, с подписью на выбор\n"
        "⚙️ <b>Настройки блоков</b> — посмотреть все добавленные блоки, поменять их местами (⬆️⬇️), отредактировать текстовые/цитаты/заголовки/списки/таблицы на месте (✏️) или удалить любой из них (🗑), не только последний\n"
        "✅ <b>Готово — предпросмотр</b> — завершить сборку и посмотреть итог перед отправкой\n"
        "❌ <b>Отмена</b> — сбросить весь пост и начать заново\n\n"
        "Для большинства блоков (текст, цитата, детали, заголовок, список, таблица) после ввода контента бот ещё предложит выбрать стиль оформления — жирный, курсив, подчёркнутый, зачёркнутый или спойлер.",
        "📖 <b>How to use the bot</b>\n\n"
        "A post is built from blocks — send them one at a time, each is appended to the end of the post.\n\n"
        "<b>How to enter content:</b>\n"
        "— Just type a text message — the bot will ask you to pick a format (plain / bold / italic)\n"
        "— Send a photo or video as usual — it's added right away as a block; for photos the bot will also ask for a caption\n"
        "— A full Rich Message HTML template can be sent separately via the /post command\n"
        "— 💎 Paste premium emoji straight from the Telegram keyboard — they're saved automatically\n\n"
        "<b>Buttons below the message:</b>\n"
        "🖼 <b>Collage</b> — combine several photos into a grid\n"
        "🎞 <b>Slideshow</b> — build swipeable photos/videos\n"
        "❝ <b>Quote</b> — a quoted block, with or without an author\n"
        "📊 <b>Table</b> — insert a table (filled in cell by cell)\n"
        "📋 <b>List</b> — bulleted/numbered list\n"
        "🔽 <b>Details</b> — an expandable block (spoiler) with its own title; inside you can add text, photos and tables — just like in the main post\n"
        "∑ <b>Formula</b> — a math formula\n"
        "🔠 <b>Heading</b> — an H1–H6 heading\n"
        "➖ <b>Divider</b> — a horizontal line between blocks\n"
        "🎵 <b>Audio / Music</b> — attach an audio file or voice message, with an optional caption\n"
        "⚙️ <b>Block settings</b> — see all added blocks, reorder them (⬆️⬇️), edit text/quote/heading/list/table blocks in place (✏️), or delete any of them (🗑), not just the last one\n"
        "✅ <b>Done — preview</b> — finish building and preview before sending\n"
        "❌ <b>Cancel</b> — discard the whole post and start over\n\n"
        "For most blocks (text, quote, details, heading, list, table) the bot will also ask you to pick a style afterwards — bold, italic, underline, strikethrough or spoiler.")


@dp.callback_query(F.data == "menu_how_to")
async def cb_menu_how_to(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    from keyboards import back_button
    from aiogram.types import InlineKeyboardMarkup
    await call.message.edit_text(how_to_use_text(lang), parse_mode="HTML",
                                 reply_markup=InlineKeyboardMarkup(inline_keyboard=[[back_button(lang, "menu_main")]]))


@dp.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext):
    await message.answer(how_to_use_text(get_lang(message.from_user.id)), parse_mode="HTML")


@dp.message(Command("new"))
async def cmd_new(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    if not await check_subscription(bot, message.from_user.id, REQUIRED_CHANNEL, message.from_user.username):
        await message.answer(
            t(lang, '<tg-emoji emoji-id="5235546476486074519">🔒</tg-emoji> Чтобы пользоваться ботом, подпишись на канал:',
                    '<tg-emoji emoji-id="5235546476486074519">🔒</tg-emoji> To use the bot, subscribe to the channel:'),
            reply_markup=subscribe_keyboard(lang, REQUIRED_CHANNEL),
            parse_mode="HTML"
        )
        return
    await start_new_post_flow(message, state, lang)
