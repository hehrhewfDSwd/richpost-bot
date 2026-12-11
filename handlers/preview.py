"""Предпросмотр поста, отправка в диалог/канал, скачивание HTML, импорт готового HTML через /post."""

from aiogram import F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Document, Message

from blocks import blocks_summary, blocks_to_html
from bot_instance import bot, dp
from config import MAX_HTML_IMPORT_SIZE, SUPPORT_USERNAME, logger
from db import db_save_history, db_update_history
from handlers.errors import send_failure_text
from i18n import get_default_channel, get_lang, t
from keyboards import edit_preview_keyboard, html_import_target_keyboard, preview_keyboard, send_target_keyboard
from rich_send import check_admin_in_channel, edit_rich_message, send_rich_message
from states import PostStates


async def _send_real_render_preview(user_id: int, html: str, lang: str) -> str:
    """
    Отправляет пользователю в личку тот же Rich HTML, что уйдёт в канал —
    это и есть "реальный рендер", а не текстовое summary блоков.
    Возвращает строку-примечание для добавления к тексту предпросмотра
    (успех/ошибка), сам факт отправки не критичен для дальнейшего флоу.
    """
    ok, err, _ = await send_rich_message(user_id, html, lang=lang)
    if ok:
        return t(lang, "\n\n👆 Так пост будет выглядеть по-настоящему.",
                       "\n\n👆 This is exactly how the post will look.")
    logger.warning("preview: не удалось показать реальный рендер user_id=%s: %s", user_id, err)
    return t(lang, f"\n\n⚠️ Не удалось показать реальный предпросмотр ({err}) — ниже только структура блоков.",
                   f"\n\n⚠️ Couldn't show a real render preview ({err}) — only the block structure is shown below.")


@dp.callback_query(StateFilter(PostStates.building), F.data == "preview")
async def show_preview(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    blocks = data.get("blocks", [])
    if not blocks:
        await call.answer(t(lang, "Пост пустой! Добавь хотя бы один блок.", "The post is empty! Add at least one block."), show_alert=True)
        return
    await state.set_state(PostStates.preview)

    html = blocks_to_html(blocks)
    render_note = await _send_real_render_preview(call.from_user.id, html, lang)

    summary_text = t(lang, f"Предпросмотр поста\nБлоков: {len(blocks)}\n\nСтруктура:\n{blocks_summary(blocks, lang)}",
                           f"Post preview\nBlocks: {len(blocks)}\n\nStructure:\n{blocks_summary(blocks, lang)}") + render_note

    # Если это правка уже опубликованного поста (см. handlers/history.py::cb_history_update),
    # вместо выбора "куда отправить" показываем кнопку прямого обновления.
    kb = edit_preview_keyboard(lang) if data.get("editing_history_id") else preview_keyboard(lang)
    await call.message.edit_text(summary_text, reply_markup=kb)


@dp.callback_query(StateFilter(PostStates.preview), F.data == "send_html")
async def choose_send_target(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await call.message.edit_text(t(lang, "Куда отправить пост?", "Where should the post go?"), reply_markup=send_target_keyboard(lang))


@dp.callback_query(StateFilter(PostStates.preview), F.data == "send_dm")
async def cb_send_dm(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    html = data.get("raw_html") or blocks_to_html(data.get("blocks", []))

    await call.message.edit_text(t(lang, "Публикую...", "Publishing..."))
    ok, err, message_id = await send_rich_message(call.from_user.id, html, author=call.from_user, lang=lang)
    if ok:
        await db_save_history(call.from_user.id, data.get("blocks", []), html, chat_id=call.from_user.id, message_id=message_id)
        await call.message.edit_text(t(lang, "✅ Пост отправлен в диалог!", "✅ Post sent to DM!"))
        await state.clear()
    else:
        await call.message.edit_text(
            send_failure_text(lang, err),
            reply_markup=(html_import_target_keyboard(lang) if data.get("raw_html") else send_target_keyboard(lang))
        )


@dp.callback_query(StateFilter(PostStates.preview), F.data == "send_channel")
async def cb_send_channel(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    default_channel = get_default_channel(call.from_user.id)
    await state.set_state(PostStates.channel)

    if default_channel:
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
        await call.message.edit_text(
            t(lang, f"Канал по умолчанию: <b>{default_channel}</b>\n\nОтправить туда, или указать другой канал?",
                    f"Default channel: <b>{default_channel}</b>\n\nSend there, or specify a different channel?"),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=t(lang, f"✅ Отправить в {default_channel}", f"✅ Send to {default_channel}"),
                                      callback_data="send_to_default_channel")],
                [InlineKeyboardButton(text=t(lang, "Ввести другой канал", "Enter a different channel"),
                                      callback_data="send_to_other_channel")],
            ])
        )
        return

    await call.message.edit_text(
        t(lang,
            "Введи username канала для публикации:\n\nПример: @MyChannel или -100xxxxxxxxxx\n\n"
            "Бот должен быть администратором канала.\nТы тоже должен быть администратором этого канала.",
            "Enter the channel username to publish to:\n\nExample: @MyChannel or -100xxxxxxxxxx\n\n"
            "The bot must be an admin of the channel.\nYou must be an admin of that channel too.")
    )


@dp.callback_query(StateFilter(PostStates.channel), F.data == "send_to_other_channel")
async def cb_send_to_other_channel(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await call.message.edit_text(
        t(lang,
            "Введи username канала для публикации:\n\nПример: @MyChannel или -100xxxxxxxxxx\n\n"
            "Бот должен быть администратором канала.\nТы тоже должен быть администратором этого канала.",
            "Enter the channel username to publish to:\n\nExample: @MyChannel or -100xxxxxxxxxx\n\n"
            "The bot must be an admin of the channel.\nYou must be an admin of that channel too.")
    )


@dp.callback_query(StateFilter(PostStates.channel), F.data == "send_to_default_channel")
async def cb_send_to_default_channel(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    channel = get_default_channel(call.from_user.id)
    if not channel:
        await call.message.edit_text(t(lang, "Канал по умолчанию не задан.", "No default channel is set."))
        return
    await publish_to_channel(call.message, state, lang, channel, call.from_user)


@dp.message(StateFilter(PostStates.channel), F.text)
async def do_send_channel(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    channel = message.text.strip()
    if not channel.startswith("@") and not channel.lstrip("-").isdigit():
        await message.answer(t(lang, "Неверный формат. Введи @username или числовой ID канала.",
                                     "Invalid format. Enter @username or the channel's numeric ID."))
        return
    await publish_to_channel(message, state, lang, channel, message.from_user)


async def publish_to_channel(target: Message, state: FSMContext, lang: str, channel: str, author):
    """Общая логика публикации: проверка прав администратора + отправка Rich Message."""
    is_admin = await check_admin_in_channel(bot, author.id, channel)
    if not is_admin:
        await target.answer(
            t(lang,
                f"❌ Либо у тебя, либо у меня нет прав администратора в {channel}.\n\n"
                "Публикация доступна только администраторам канала, и бот тоже должен быть админом.",
                f"❌ Either you or the bot isn't an admin in {channel}.\n\n"
                "Publishing is only available to channel admins, and the bot must be an admin too.")
        )
        return

    data = await state.get_data()
    html = data.get("raw_html") or blocks_to_html(data.get("blocks", []))

    await target.answer(t(lang, "Публикую...", "Publishing..."))
    ok, err, message_id = await send_rich_message(channel, html, author=author, lang=lang)
    if ok:
        await db_save_history(author.id, data.get("blocks", []), html, chat_id=channel, message_id=message_id)
        await target.answer(t(lang, f"✅ Пост опубликован в {channel}!", f"✅ Post published to {channel}!"))
        await state.clear()
    else:
        await target.answer(send_failure_text(lang, err))


# ─── Обновление уже опубликованного поста (editRichMessage) ─────────────────
# Флоу запускается из handlers/history.py::cb_history_update, которая кладёт
# editing_history_id/editing_history_chat_id/editing_history_message_id в
# состояние. show_preview() видит editing_history_id и показывает
# edit_preview_keyboard() вместо обычного preview_keyboard().

@dp.callback_query(StateFilter(PostStates.preview), F.data == "update_sent_post")
async def cb_update_sent_post(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    post_id = data.get("editing_history_id")
    chat_id = data.get("editing_history_chat_id")
    message_id = data.get("editing_history_message_id")
    if not (post_id and chat_id and message_id):
        await call.answer(t(lang, "Не найдено, что обновлять — начни заново из истории постов.",
                                  "Nothing to update — start again from post history."), show_alert=True)
        return

    blocks = data.get("blocks", [])
    html = blocks_to_html(blocks)

    await call.message.edit_text(t(lang, "Обновляю...", "Updating..."))
    ok, err = await edit_rich_message(chat_id, message_id, html, lang=lang)
    if ok:
        await db_update_history(post_id, blocks, html)
        await call.message.edit_text(t(lang, "✅ Пост обновлён!", "✅ Post updated!"))
        await state.clear()
    else:
        await call.message.edit_text(
            send_failure_text(lang, err),
            reply_markup=edit_preview_keyboard(lang)
        )


@dp.callback_query(StateFilter(PostStates.preview), F.data == "send_file")
async def send_html_file(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    # pretty=True — только для скачиваемого файла: переносы строк и отступы
    # внутри списков/таблиц/«Деталей», чтобы файл было видно глазами, а не
    # одним слипшимся рядом тегов. То, что реально уходит в Telegram при
    # публикации (cb_send_dm/publish_to_channel), использует blocks_to_html
    # без pretty — компактный вид не менялся.
    html = blocks_to_html(data.get("blocks", []), pretty=True)
    file = BufferedInputFile(html.encode("utf-8"), filename="post.html")
    await call.message.answer_document(file, caption=t(lang, "Готовый HTML-код поста.", "Finished HTML code for the post."))


@dp.callback_query(StateFilter(PostStates.preview), F.data == "edit")
async def back_to_edit(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    blocks = data.get("blocks", [])
    await state.set_state(PostStates.building)
    from keyboards import build_keyboard
    await call.message.edit_text(
        t(lang, f"Продолжаем редактировать.\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nДобавляй блоки или нажми Готово.",
                f"Back to editing.\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nAdd blocks or tap Done."),
        reply_markup=build_keyboard(lang)
    )


# ─── /post: импорт готового HTML-поста от пользователя ──────────────────────

@dp.message(Command("post"))
async def cmd_post(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    await state.set_state(PostStates.html_import)
    await message.answer(
        t(lang,
            f"🎨 <b>Личный HTML-пост под ваш запрос</b>\n\nПрисылайте материалы и обсуждайте условия напрямую: {SUPPORT_USERNAME}",
            f"🎨 <b>Custom HTML post for your request</b>\n\nSend your materials and discuss terms directly: {SUPPORT_USERNAME}"),
        parse_mode="HTML"
    )


def looks_like_html(text: str) -> bool:
    stripped = text.strip()
    return "<" in stripped and ">" in stripped


@dp.message(StateFilter(PostStates.html_import), F.document)
async def html_import_document(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    doc: Document = message.document
    name = (doc.file_name or "").lower()

    if not (name.endswith(".html") or name.endswith(".htm")) and doc.mime_type not in ("text/html", "text/plain"):
        await message.answer(t(lang, "Пришли файл с расширением .html — я работаю только с HTML-постами.",
                                     "Send a file with a .html extension — I only work with HTML posts."))
        return

    if doc.file_size and doc.file_size > MAX_HTML_IMPORT_SIZE:
        await message.answer(t(lang, "Файл слишком большой. Максимум — 200 КБ.", "The file is too large. Max — 200 KB."))
        return

    file = await bot.get_file(doc.file_id)
    buf = await bot.download_file(file.file_path)
    try:
        html = buf.read().decode("utf-8")
    except UnicodeDecodeError:
        await message.answer(t(lang, "Не удалось прочитать файл — убедись, что он в кодировке UTF-8.",
                                     "Couldn't read the file — make sure it's UTF-8 encoded."))
        return

    if not looks_like_html(html):
        await message.answer(t(lang, "В файле не похоже на HTML. Проверь содержимое и пришли снова.",
                                     "This file doesn't look like HTML. Check the content and send it again."))
        return

    await state.update_data(raw_html=html, blocks=None)
    await state.set_state(PostStates.preview)
    render_note = await _send_real_render_preview(message.from_user.id, html, lang)
    await message.answer(
        t(lang, f"✅ Получил HTML-файл ({len(html)} символов).{render_note}\n\nКуда отправить пост?",
                f"✅ Got the HTML file ({len(html)} chars).{render_note}\n\nWhere should the post go?"),
        reply_markup=html_import_target_keyboard(lang)
    )


@dp.message(StateFilter(PostStates.html_import), F.text)
async def html_import_text(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    html = message.text.strip()

    if len(html) > MAX_HTML_IMPORT_SIZE:
        await message.answer(t(lang, "Текст слишком большой. Пришли файлом .html (максимум 200 КБ).",
                                     "The text is too large. Send it as a .html file (max 200 KB)."))
        return

    if not looks_like_html(html):
        await message.answer(t(lang, "Это не похоже на HTML-код. Пришли HTML-файл или вставь сам HTML-код целиком.",
                                     "This doesn't look like HTML code. Send an HTML file or paste the full HTML code."))
        return

    await state.update_data(raw_html=html, blocks=None)
    await state.set_state(PostStates.preview)
    render_note = await _send_real_render_preview(message.from_user.id, html, lang)
    await message.answer(
        t(lang, f"✅ Получил HTML-код ({len(html)} символов).{render_note}\n\nКуда отправить пост?",
                f"✅ Got the HTML code ({len(html)} chars).{render_note}\n\nWhere should the post go?"),
        reply_markup=html_import_target_keyboard(lang)
    )
