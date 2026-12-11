"""
Хендлеры сборки поста. Каждый блок — dict в data["blocks"] (или
data["details_blocks"], пока пользователь внутри «Деталей» — см. _blocks_key).

Политика pending_*/редактирования (см. pending.py и blocks.EDITABLE_BLOCK_TYPES):
  • одноразовые блоки (фото/видео/коллаж/слайдшоу/разделитель/формула/аудио)
    — после сохранения их pending_*-черновик удаляется (clear_pending),
    в менеджере блоков доступно только перемещение/удаление;
  • editable-блоки (текст/цитата/заголовок/список/таблица) — в менеджере
    блоков есть кнопка «✏️», которая переоткрывает тот же ввод, но с
    editing_block_index → на «Готово» блок заменяется на месте
    (replace_or_append_block), а не дублируется.

Обычный текст ВСЕГДА становится текстовым блоком (см. got_text) — автодетект
"это похоже на HTML" был убран: он ошибочно превращал в HTML-блок обычные
сообщения, которые просто содержали символы `<`/`>`. Явный импорт готового
HTML-поста остаётся отдельной функцией — команда /post (handlers/preview.py).
"""

from aiogram import F
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from blocks import EDITABLE_BLOCK_TYPES, block_type_label, blocks_summary
from bot_instance import bot, dp
from config import AUDIO_DAILY_LIMIT, PHOTO_DAILY_LIMIT
from db import db_get_daily_upload_count, db_increment_daily_upload
from handlers.errors import file_too_big_text, user_error_text
from handlers.premium import apply_premium_buffer, start_premium_emoji_flow
from i18n import get_lang, t
from keyboards import (
    STYLE_MAP, STYLE_OPTIONS, TABLE_STYLE_MAP, back_button, block_manager_keyboard,
    block_manager_text, build_keyboard, caption_keyboard, collect_keyboard,
    confirm_cancel_keyboard, details_keyboard, format_keyboard, heading_level_keyboard,
    list_type_keyboard, photo_style_keyboard, quote_author_keyboard, style_keyboard,
    table_style_keyboard, text_input_keyboard,
)
from media import (
    download_and_upload_audio, download_and_upload_photo, download_and_upload_video,
    sniff_audio_format, upload_to_host, AUDIO_UPLOAD_MIME,
)
from media import prepare_audio
from pending import clear_pending, replace_or_append_block, seed_pending_for_edit
from states import PostStates
from text_utils import entities_to_html

MAX_HTML_IMPORT_SIZE = 200_000


# ─── Общие хелперы ───────────────────────────────────────────────────────────

async def _upload_quota_ok(user_id: int, kind: str, lang: str) -> tuple[bool, str]:
    """
    Дневной лимит на дорогие операции (скачать с Telegram + залить на
    файлхостинг): kind='photo' -> PHOTO_DAILY_LIMIT/день, kind='audio' ->
    AUDIO_DAILY_LIMIT/день, на пользователя. Квота тратится ТОЛЬКО на
    успешные загрузки (см. вызовы db_increment_daily_upload ниже) — неудачные
    попытки лимит не расходуют. Возвращает (можно_грузить, текст_отказа).
    """
    limit = PHOTO_DAILY_LIMIT if kind == "photo" else AUDIO_DAILY_LIMIT
    count = await db_get_daily_upload_count(user_id, kind)
    if count < limit:
        return True, ""
    kind_ru = "фото" if kind == "photo" else "аудио"
    kind_en = "photo" if kind == "photo" else "audio"
    text = t(lang,
             f"🚫 Дневной лимит на {kind_ru} исчерпан: {limit}/день (уже загружено {count}). Возвращайся завтра!",
             f"🚫 Daily {kind_en} limit reached: {limit}/day (already uploaded {count}). Come back tomorrow!")
    return False, text


async def _blocks_key(state: FSMContext) -> tuple[dict, str]:
    """Пока мы внутри блока «Детали», элементы дописываются в details_blocks,
    а не в основной data['blocks'] — см. модульный докстринг."""
    data = await state.get_data()
    key = "details_blocks" if data.get("in_details") else "blocks"
    return data, key


async def _send_or_edit(target, text: str, kb: InlineKeyboardMarkup):
    if isinstance(target, Message):
        await target.answer(text, reply_markup=kb)
    else:
        await target.edit_text(text, reply_markup=kb)


async def finish_and_show_menu(target, state: FSMContext, lang: str):
    """После добавления/удаления/редактирования элемента — возвращает в
    верхнеуровневое меню сборки поста, либо, если мы внутри «Деталей», в меню
    сборки деталей."""
    data = await state.get_data()
    if data.get("in_details"):
        await state.set_state(PostStates.details_building)
        sub_blocks = data.get("details_blocks", [])
        summary = blocks_summary(sub_blocks, lang) if sub_blocks else t(lang, "(пока пусто)", "(empty so far)")
        await _send_or_edit(
            target,
            t(lang,
                f"📂 Блок «Детали»: {data.get('details_title_plain', '')}\n\nСодержимое:\n{summary}\n\n"
                "Отправь текст или фото, либо добавь таблицу кнопкой ниже. Когда закончишь — нажми «Готово».",
                f"📂 \"Details\" block: {data.get('details_title_plain', '')}\n\nContent:\n{summary}\n\n"
                "Send text or a photo, or add a table with the button below. When done — tap \"Done\"."),
            details_keyboard(lang)
        )
    else:
        await state.set_state(PostStates.building)
        blocks = data.get("blocks", [])
        await _send_or_edit(
            target,
            t(lang, f"Структура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                    f"Post structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
            build_keyboard(lang)
        )


async def ask_block_style(target, state: FSMContext, block_name: str, lang: str = "ru"):
    """Переводит в состояние выбора стиля для последнего блока."""
    await state.set_state(PostStates.block_style)
    text = t(lang, f"Выбери стиль для блока <b>{block_name}</b>:", f"Choose a style for the <b>{block_name}</b> block:")
    kb = style_keyboard(lang)
    if isinstance(target, Message):
        await target.answer(text, parse_mode="HTML", reply_markup=kb)
    else:
        await target.edit_text(text, parse_mode="HTML", reply_markup=kb)


async def start_new_post_flow(target: Message, state: FSMContext, lang: str):
    """Общая логика запуска сборки нового поста — используется и /new, и кнопкой «Создать пост» в главном меню."""
    await state.set_state(PostStates.building)
    await state.update_data(blocks=[])
    await target.answer(
        t(lang,
            "📝 <b>Новый пост</b>\n\n"
            "Отправляй блоки по одному:\n"
            "— Текст → выберешь формат\n"
            "— Фото / видео → сразу добавляется\n"
            "— Коллаж → несколько фото сеткой\n"
            "— Слайдшоу → листающиеся фото/видео\n"
            "— Цитата → блок цитирования\n\n"
            "💎 <b>Премиум эмодзи:</b> вставляй прямо в текст с клавиатуры Telegram — бот сохранит их автоматически.\n\n"
            "Когда закончишь — нажми <b>Готово</b>.",
            "📝 <b>New post</b>\n\n"
            "Send blocks one at a time:\n"
            "— Text → choose formatting\n"
            "— Photo / video → added right away\n"
            "— Collage → several photos in a grid\n"
            "— Slideshow → swipeable photos/videos\n"
            "— Quote → a quoted block\n\n"
            "💎 <b>Premium emoji:</b> paste them straight into the text from the Telegram keyboard — the bot saves them automatically.\n\n"
            "When you're done — tap <b>Done</b>."),
        parse_mode="HTML",
        reply_markup=build_keyboard(lang)
    )


# ─── Финализация значений, пришедших из композера премиум-эмодзи ───────────
# Используется handlers/premium.py::done_premium_emoji, чтобы не тянуть
# builder.py в premium.py на уровне модуля (только внутри функции — см. там).

async def finalize_premium_target(call: CallbackQuery, state: FSMContext, lang: str, compose_text: str, compose_html: str):
    data = await state.get_data()
    target_kind = data.get("prem_target_block", "text")

    if target_kind == "heading":
        blocks = data.get("blocks", [])
        new_block = {"type": "heading", "text": compose_html or compose_text, "level": data.get("prem_heading_level", 1)}
        replace_or_append_block(blocks, new_block, data.get("editing_block_index"))
        await state.update_data(blocks=blocks)
        await clear_pending(state)
        await state.set_state(PostStates.block_style)
        await ask_block_style(call.message, state, f"H{new_block['level']} " + t(lang, "заголовок", "heading"), lang)
        return

    if target_kind == "details_title":
        await state.update_data(
            details_title=compose_html or compose_text,
            details_title_plain=compose_text.strip(),
            in_details=True,
            details_blocks=[],
        )
        await clear_pending(state)
        await state.set_state(PostStates.details_building)
        await call.message.edit_text(
            t(lang,
                f"📂 Блок «Детали»: {compose_text.strip()}\n\nСодержимое:\n(пока пусто)\n\n"
                "Отправь текст или фото — они добавятся как элементы внутри деталей, либо добавь таблицу кнопкой ниже. "
                "Когда закончишь — нажми «Готово».",
                f"📂 \"Details\" block: {compose_text.strip()}\n\nContent:\n(empty so far)\n\n"
                "Send text or a photo — they'll be added as items inside the details block, or add a table with the button below. "
                "When done — tap \"Done\"."),
            reply_markup=details_keyboard(lang)
        )
        return

    if compose_text or compose_html:
        data2, key = await _blocks_key(state)
        blocks = data2.get(key, [])
        new_block = {"type": "text", "content": compose_text, "html": compose_html, "format": "plain"}
        replace_or_append_block(blocks, new_block, data.get("editing_block_index"))
        await state.update_data(**{key: blocks})
        await clear_pending(state)
        await finish_and_show_menu(call.message, state, lang)
        return

    await clear_pending(state)
    await finish_and_show_menu(call.message, state, lang)


# ─── Текст ───────────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building, PostStates.details_building), F.data == "start_text")
async def start_text(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.update_data(prem_target_block="text")
    await start_premium_emoji_flow(call.message, state, lang, require_pack=False)


@dp.message(StateFilter(PostStates.building, PostStates.details_building), F.text)
async def got_text(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    text = message.text.strip()

    text = await apply_premium_buffer(state, text)
    html = entities_to_html(text, message.entities)
    await state.update_data(pending_text=text, pending_html=html)
    await state.set_state(PostStates.formatting)
    await message.answer(
        t(lang, f"Текст принят:\n{text[:80]}{'…' if len(text) > 80 else ''}\n\nВыбери форматирование:",
                f"Text accepted:\n{text[:80]}{'…' if len(text) > 80 else ''}\n\nChoose formatting:"),
        reply_markup=format_keyboard(lang)
    )


@dp.callback_query(StateFilter(PostStates.formatting), F.data.startswith("fmt_"))
async def got_format(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    fmt_map = {"fmt_plain": "plain", "fmt_bold": "bold", "fmt_italic": "italic", "fmt_bold_italic": "bold_italic"}
    fmt = fmt_map[call.data]
    data, key = await _blocks_key(state)
    blocks = data.get(key, [])
    new_block = {"type": "text", "content": data["pending_text"], "html": data.get("pending_html", data["pending_text"]), "format": fmt}
    replace_or_append_block(blocks, new_block, data.get("editing_block_index"))
    await state.update_data(**{key: blocks})
    await clear_pending(state)
    await finish_and_show_menu(call.message, state, lang)


# ─── Цитата ──────────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building), F.data == "start_quote")
async def start_quote(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.set_state(PostStates.quote_text)
    await call.message.edit_text(t(lang, "💬 Введи текст цитаты:", "💬 Enter the quote text:"), reply_markup=text_input_keyboard(lang))


@dp.message(StateFilter(PostStates.quote_text), F.text)
async def got_quote_text(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    text = await apply_premium_buffer(state, message.text)
    html = entities_to_html(text, message.entities)
    await state.update_data(pending_quote=text, pending_quote_html=html)
    await state.set_state(PostStates.quote_author)
    await message.answer(
        t(lang, "Введи автора цитаты или нажми «Без автора»:", "Enter the quote's author, or tap \"No author\":"),
        reply_markup=quote_author_keyboard(lang)
    )


@dp.message(StateFilter(PostStates.quote_author), F.text)
async def got_quote_author(message: Message, state: FSMContext):
    await _save_quote(message, state, author=message.text.strip(), user_id=message.from_user.id)


@dp.callback_query(StateFilter(PostStates.quote_author), F.data == "quote_no_author")
async def got_quote_no_author(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await _save_quote(call.message, state, author=None, user_id=call.from_user.id)


async def _save_quote(message: Message, state: FSMContext, author: str | None, user_id: int):
    data = await state.get_data()
    blocks = data.get("blocks", [])
    new_block = {"type": "quote", "text": data["pending_quote"], "html": data.get("pending_quote_html", data["pending_quote"]), "author": author}
    replace_or_append_block(blocks, new_block, data.get("editing_block_index"))
    await state.update_data(blocks=blocks)
    await clear_pending(state, "pending_quote", "pending_quote_html")
    lang = get_lang(user_id)
    await ask_block_style(message, state, t(lang, "цитата", "quote"), lang)


# ─── Одиночное фото ──────────────────────────────────────────────────────────

@dp.message(StateFilter(PostStates.building, PostStates.details_building), F.photo)
async def got_photo(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    ok, quota_text = await _upload_quota_ok(message.from_user.id, "photo", lang)
    if not ok:
        await message.answer(quota_text)
        return
    msg = await message.answer(t(lang, "⏳ Загружаю фото...", "⏳ Uploading photo..."))
    url = await download_and_upload_photo(bot, message.photo[-1].file_id)
    if not url:
        await msg.edit_text(user_error_text(lang))
        return
    await db_increment_daily_upload(message.from_user.id, "photo")
    await state.update_data(pending_photo_url=url)
    await state.set_state(PostStates.photo_style)
    await msg.edit_text(
        t(lang, "🖼 Фото загружено! Как добавить его в пост?", "🖼 Photo uploaded! How should it be added to the post?"),
        reply_markup=photo_style_keyboard(lang)
    )


@dp.callback_query(StateFilter(PostStates.photo_style), F.data.in_({"photo_normal", "photo_spoiler"}))
async def got_photo_style(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    spoiler = call.data == "photo_spoiler"
    await state.update_data(pending_photo_spoiler=spoiler, pending_caption_for="photo")
    await state.set_state(PostStates.awaiting_caption)
    await call.message.edit_text(
        t(lang, "Хочешь добавить подпись к фото? Пришли текст подписи, либо нажми «Без подписи».",
                "Want to add a caption to the photo? Send the caption text, or tap \"No caption\"."),
        reply_markup=caption_keyboard(lang)
    )


# ─── Подпись к фото/аудио (одноразовые блоки — pending удаляется после сохранения) ─

async def _finalize_captioned_block(target, state: FSMContext, lang: str, caption_html: str | None):
    data, key = await _blocks_key(state)
    blocks = data.get(key, [])
    kind = data.get("pending_caption_for")
    if kind == "photo":
        blocks.append({"type": "photo", "url": data["pending_photo_url"], "spoiler": data.get("pending_photo_spoiler", False), "caption": caption_html})
    elif kind == "audio":
        blocks.append({"type": "audio", "url": data["pending_audio_url"], "caption": caption_html})
    await state.update_data(**{key: blocks})
    await clear_pending(state, "pending_photo_url", "pending_photo_spoiler", "pending_audio_url", "pending_caption_for")
    await finish_and_show_menu(target, state, lang)


@dp.message(StateFilter(PostStates.awaiting_caption), F.text)
async def got_caption_text(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    caption_text = await apply_premium_buffer(state, message.text)
    caption_html = entities_to_html(caption_text, message.entities)
    await _finalize_captioned_block(message, state, lang, caption_html)


@dp.callback_query(StateFilter(PostStates.awaiting_caption), F.data == "skip_caption")
async def skip_caption(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await _finalize_captioned_block(call.message, state, get_lang(call.from_user.id), None)


# ─── Аудио / голосовое ────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building, PostStates.details_building), F.data == "start_audio")
async def start_audio(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.set_state(PostStates.audio_upload)
    await call.message.edit_text(
        t(lang, "🎵 Пришли аудиофайл (музыку) или голосовое сообщение.", "🎵 Send an audio file (music) or a voice message."),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[back_button(lang)]])
    )


@dp.message(StateFilter(PostStates.audio_upload), F.audio | F.voice)
async def got_audio(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    ok, quota_text = await _upload_quota_ok(message.from_user.id, "audio", lang)
    if not ok:
        await message.answer(quota_text)
        return
    is_voice = message.voice is not None
    # Bot API не отдаёт файлы больше 20 МБ (get_file падает с "file is too big")
    if ((message.voice or message.audio).file_size or 0) > 20 * 1024 * 1024:
        await message.answer(file_too_big_text(lang))
        return
    kind = t(lang, "голосовое", "voice message") if is_voice else t(lang, "аудио", "audio")
    msg = await message.answer(t(lang, f"⏳ Загружаю {kind}...", f"⏳ Uploading {kind}..."))

    if is_voice:
        url = await download_and_upload_audio(bot, message.voice.file_id, is_voice=True)
    else:
        file = await bot.get_file(message.audio.file_id)
        data_bytes = (await bot.download_file(file.file_path)).read()
        # Всегда пропускаем через ffmpeg (в т.ч. mp3): у mp3 без Xing-заголовка
        # Telegram/плееры неверно считают длительность (3-4 мин -> 20+ мин).
        if sniff_audio_format(data_bytes) != "mp3":
            await msg.edit_text(t(lang, "⏳ Конвертирую аудио в mp3...", "⏳ Converting audio to mp3..."))
        else:
            await msg.edit_text(t(lang, "⏳ Обрабатываю аудио...", "⏳ Processing audio..."))
        prepared = await prepare_audio(data_bytes)
        if prepared is None:
            await msg.edit_text(t(lang, "❌ Не удалось сконвертировать аудио. Попробуй прислать файл в формате mp3.",
                                        "❌ Couldn't convert the audio. Try sending it as an mp3 file."))
            return
        data_bytes, filename, mime = prepared
        url = await upload_to_host(data_bytes, filename, mime)

    if not url:
        await msg.edit_text(user_error_text(lang))
        return
    await db_increment_daily_upload(message.from_user.id, "audio")
    await state.update_data(pending_audio_url=url, pending_caption_for="audio")
    await state.set_state(PostStates.awaiting_caption)
    await msg.edit_text(
        t(lang, "🎵 Загружено! Хочешь добавить подпись? Пришли текст, либо нажми «Без подписи».",
                "🎵 Uploaded! Want to add a caption? Send the text, or tap \"No caption\"."),
        reply_markup=caption_keyboard(lang)
    )


# ─── Одиночное видео ─────────────────────────────────────────────────────────

@dp.message(StateFilter(PostStates.building), F.video)
async def got_video(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    msg = await message.answer(t(lang, "⏳ Загружаю видео...", "⏳ Uploading video..."))
    url = await download_and_upload_video(bot, message.video.file_id)
    if not url:
        await msg.edit_text(user_error_text(lang))
        return
    data = await state.get_data()
    blocks = data.get("blocks", [])
    blocks.append({"type": "video", "url": url})
    await state.update_data(blocks=blocks)
    await msg.edit_text(
        t(lang, f"🎬 Видео добавлено!\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                f"🎬 Video added!\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
        reply_markup=build_keyboard(lang)
    )


# ─── Коллаж ──────────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building), F.data == "start_collage")
async def start_collage(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.set_state(PostStates.collage_collect)
    await state.update_data(collecting=[])
    await call.message.edit_text(
        t(lang, "Отправляй фото для коллажа (сеткой).\nКогда добавишь все — нажми Завершить.",
                "Send photos for the collage (grid layout).\nWhen you've added them all — tap Finish."),
        reply_markup=collect_keyboard("collage", lang)
    )


@dp.message(StateFilter(PostStates.collage_collect), F.photo)
async def collage_photo(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    ok, quota_text = await _upload_quota_ok(message.from_user.id, "photo", lang)
    if not ok:
        await message.answer(quota_text)
        return
    msg = await message.answer(t(lang, "⏳ Загружаю фото...", "⏳ Uploading photo..."))
    url = await download_and_upload_photo(bot, message.photo[-1].file_id)
    if not url:
        await msg.edit_text(user_error_text(lang))
        return
    await db_increment_daily_upload(message.from_user.id, "photo")
    data = await state.get_data()
    collecting = data.get("collecting", [])
    collecting.append(("photo", url))
    await state.update_data(collecting=collecting)
    await msg.edit_text(t(lang, f"🖼 Фото {len(collecting)} добавлено в коллаж.", f"🖼 Photo {len(collecting)} added to the collage."),
                        reply_markup=collect_keyboard("collage", lang))


@dp.callback_query(StateFilter(PostStates.collage_collect), F.data == "finish_collage")
async def finish_collage(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    collecting = data.get("collecting", [])
    if not collecting:
        await call.answer(t(lang, "Добавь хотя бы одно фото!", "Add at least one photo!"), show_alert=True)
        return
    blocks = data.get("blocks", [])
    blocks.append({"type": "collage", "items": collecting})
    await state.update_data(blocks=blocks, collecting=[])
    await state.set_state(PostStates.building)
    await call.message.edit_text(
        t(lang, f"Коллаж добавлен ({len(collecting)} фото)!\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                f"Collage added ({len(collecting)} photos)!\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
        reply_markup=build_keyboard(lang)
    )


# ─── Слайдшоу ────────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building), F.data == "start_slideshow")
async def start_slideshow(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.set_state(PostStates.slide_collect)
    await state.update_data(collecting=[])
    await call.message.edit_text(
        t(lang, "Отправляй фото и видео для слайдшоу (листающиеся).\nКогда добавишь все — нажми Завершить.",
                "Send photos and videos for the slideshow (swipeable).\nWhen you've added them all — tap Finish."),
        reply_markup=collect_keyboard("slideshow", lang)
    )


@dp.message(StateFilter(PostStates.slide_collect), F.photo)
async def slideshow_photo(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    ok, quota_text = await _upload_quota_ok(message.from_user.id, "photo", lang)
    if not ok:
        await message.answer(quota_text)
        return
    msg = await message.answer(t(lang, "⏳ Загружаю фото...", "⏳ Uploading photo..."))
    url = await download_and_upload_photo(bot, message.photo[-1].file_id)
    if not url:
        await msg.edit_text(user_error_text(lang))
        return
    await db_increment_daily_upload(message.from_user.id, "photo")
    data = await state.get_data()
    collecting = data.get("collecting", [])
    collecting.append(("photo", url))
    await state.update_data(collecting=collecting)
    await msg.edit_text(t(lang, f"🖼 Фото {len(collecting)} добавлено в слайдшоу.", f"🖼 Photo {len(collecting)} added to the slideshow."),
                        reply_markup=collect_keyboard("slideshow", lang))


@dp.message(StateFilter(PostStates.slide_collect), F.video)
async def slideshow_video(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    msg = await message.answer(t(lang, "⏳ Загружаю видео...", "⏳ Uploading video..."))
    url = await download_and_upload_video(bot, message.video.file_id)
    if not url:
        await msg.edit_text(user_error_text(lang))
        return
    data = await state.get_data()
    collecting = data.get("collecting", [])
    collecting.append(("video", url))
    await state.update_data(collecting=collecting)
    await msg.edit_text(t(lang, f"🎬 Видео {len(collecting)} добавлено в слайдшоу.", f"🎬 Video {len(collecting)} added to the slideshow."),
                        reply_markup=collect_keyboard("slideshow", lang))


@dp.callback_query(StateFilter(PostStates.slide_collect), F.data == "finish_slideshow")
async def finish_slideshow(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    collecting = data.get("collecting", [])
    if not collecting:
        await call.answer(t(lang, "Добавь хотя бы один элемент!", "Add at least one item!"), show_alert=True)
        return
    blocks = data.get("blocks", [])
    blocks.append({"type": "slideshow", "items": collecting})
    await state.update_data(blocks=blocks, collecting=[])
    await state.set_state(PostStates.building)
    await call.message.edit_text(
        t(lang, f"Слайдшоу добавлено ({len(collecting)} элементов)!\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                f"Slideshow added ({len(collecting)} items)!\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
        reply_markup=build_keyboard(lang)
    )


# ─── Возврат / отмена сбора ──────────────────────────────────────────────────

@dp.callback_query(F.data == "back_to_build")
async def back_to_build(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    # details_title НЕ трогаем — он живёт всю сессию «Деталей»
    await clear_pending(state)
    await finish_and_show_menu(call.message, state, lang)


@dp.callback_query(F.data == "cancel_collect")
async def cancel_collect(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    blocks = data.get("blocks", [])
    await state.set_state(PostStates.building)
    await state.update_data(collecting=[])
    await call.message.edit_text(
        t(lang, f"Отменено.\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}", f"Cancelled.\n\nPost structure:\n{blocks_summary(blocks, lang)}"),
        reply_markup=build_keyboard(lang)
    )


# ─── Настройки блоков (перенос / редактирование / удаление любого блока) ────

@dp.callback_query(F.data == "noop")
async def cb_noop(call: CallbackQuery, state: FSMContext):
    await call.answer()


@dp.callback_query(StateFilter(PostStates.building), F.data == "block_settings")
async def cb_block_settings(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    blocks = data.get("blocks", [])
    if not blocks:
        await call.answer(t(lang, "Пост пока пуст, нечего настраивать.", "The post is empty, nothing to manage yet."), show_alert=True)
        return
    await call.message.edit_text(block_manager_text(lang, blocks), parse_mode="HTML", reply_markup=block_manager_keyboard(lang, blocks))


@dp.callback_query(StateFilter(PostStates.building), F.data.startswith("blk_up_"))
async def cb_block_up(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    idx = int(call.data.removeprefix("blk_up_"))
    data = await state.get_data()
    blocks = data.get("blocks", [])
    if 0 < idx < len(blocks):
        blocks[idx - 1], blocks[idx] = blocks[idx], blocks[idx - 1]
        await state.update_data(blocks=blocks)
    await call.message.edit_text(block_manager_text(lang, blocks), parse_mode="HTML", reply_markup=block_manager_keyboard(lang, blocks))


@dp.callback_query(StateFilter(PostStates.building), F.data.startswith("blk_down_"))
async def cb_block_down(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    idx = int(call.data.removeprefix("blk_down_"))
    data = await state.get_data()
    blocks = data.get("blocks", [])
    if 0 <= idx < len(blocks) - 1:
        blocks[idx + 1], blocks[idx] = blocks[idx], blocks[idx + 1]
        await state.update_data(blocks=blocks)
    await call.message.edit_text(block_manager_text(lang, blocks), parse_mode="HTML", reply_markup=block_manager_keyboard(lang, blocks))


@dp.callback_query(StateFilter(PostStates.building), F.data.startswith("blk_del_"))
async def cb_block_delete(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    idx = int(call.data.removeprefix("blk_del_"))
    data = await state.get_data()
    blocks = data.get("blocks", [])
    if 0 <= idx < len(blocks):
        blocks.pop(idx)
        await state.update_data(blocks=blocks)

    if not blocks:
        await call.message.edit_text(
            t(lang, "Блок удалён. Пост теперь пуст.", "Block deleted. The post is now empty."),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[back_button(lang)]])
        )
        return
    await call.message.edit_text(block_manager_text(lang, blocks), parse_mode="HTML", reply_markup=block_manager_keyboard(lang, blocks))


@dp.callback_query(StateFilter(PostStates.building), F.data.startswith("blk_edit_"))
async def cb_block_edit(call: CallbackQuery, state: FSMContext):
    """«Изменение»: переоткрывает editable-блок на редактирование вместо удаления.
    См. blocks.EDITABLE_BLOCK_TYPES и pending.seed_pending_for_edit."""
    await call.answer()
    lang = get_lang(call.from_user.id)
    idx = int(call.data.removeprefix("blk_edit_"))
    data = await state.get_data()
    blocks = data.get("blocks", [])
    if not (0 <= idx < len(blocks)):
        return
    block = blocks[idx]
    if block["type"] not in EDITABLE_BLOCK_TYPES:
        await call.answer(t(lang, "Этот тип блока нельзя редактировать, только удалить.",
                                  "This block type can't be edited, only deleted."), show_alert=True)
        return

    await seed_pending_for_edit(state, block, idx)
    label = block_type_label(block, lang)

    if block["type"] == "text":
        await state.set_state(PostStates.building)
        await call.message.edit_text(
            t(lang, f"✏️ Редактируешь блок «{label}». Пришли новый текст:", f"✏️ Editing the \"{label}\" block. Send the new text:"),
            reply_markup=text_input_keyboard(lang, include_back=True)
        )
    elif block["type"] == "quote":
        await state.set_state(PostStates.quote_text)
        await call.message.edit_text(
            t(lang, f"✏️ Редактируешь цитату. Пришли новый текст цитаты:", "✏️ Editing the quote. Send the new quote text:"),
            reply_markup=text_input_keyboard(lang)
        )
    elif block["type"] == "heading":
        await call.message.edit_text(
            t(lang, "✏️ Редактируешь заголовок. Выбери новый уровень:", "✏️ Editing the heading. Choose a new level:"),
            reply_markup=heading_level_keyboard(lang)
        )
    elif block["type"] == "list":
        await call.message.edit_text(
            t(lang, "✏️ Редактируешь список. Выбери тип списка:", "✏️ Editing the list. Choose the list type:"),
            reply_markup=list_type_keyboard(lang)
        )
    elif block["type"] == "table":
        await state.set_state(PostStates.table_style_sel)
        await call.message.edit_text(
            t(lang, "✏️ Редактируешь таблицу. Выбери стиль таблицы:", "✏️ Editing the table. Choose the table style:"),
            reply_markup=table_style_keyboard(lang)
        )


# ─── Разделитель ─────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building), F.data == "add_hr")
async def add_hr(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    blocks = data.get("blocks", [])
    blocks.append({"type": "hr"})
    await state.update_data(blocks=blocks)
    await call.message.edit_text(
        t(lang, f"─── Разделитель добавлен.\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                f"─── Divider added.\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
        reply_markup=build_keyboard(lang)
    )


# ─── Список ──────────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building), F.data == "start_list")
async def start_list(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await call.message.edit_text(t(lang, "Выбери тип списка:", "Choose the list type:"), reply_markup=list_type_keyboard(lang))


@dp.callback_query(F.data.in_({"list_ordered", "list_unordered"}))
async def got_list_type(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    ordered = call.data == "list_ordered"
    await state.update_data(list_ordered=ordered)
    await state.set_state(PostStates.list_input)
    kind = t(lang, "нумерованного", "a numbered") if ordered else t(lang, "маркированного", "a bulleted")
    await call.message.edit_text(
        t(lang, f"Отправь пункты {kind} списка — каждый с новой строки.\n\nПример:\nПервый пункт\nВторой пункт\nТретий пункт",
                f"Send the items of {kind} list — one per line.\n\nExample:\nFirst item\nSecond item\nThird item")
    )


@dp.message(StateFilter(PostStates.list_input), F.text)
async def got_list_items(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    full_html = entities_to_html(message.text, message.entities)
    items = [line.strip() for line in full_html.splitlines() if line.strip()]
    if not items:
        await message.answer(t(lang, "Список пустой. Отправь хотя бы один пункт.", "The list is empty. Send at least one item."))
        return
    data = await state.get_data()
    blocks = data.get("blocks", [])
    new_block = {"type": "list", "items": items, "ordered": data.get("list_ordered", False)}
    replace_or_append_block(blocks, new_block, data.get("editing_block_index"))
    await state.update_data(blocks=blocks)
    await clear_pending(state, "list_ordered")
    await ask_block_style(message, state, t(lang, "список", "list"), lang)


# ─── Таблица ─────────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building, PostStates.details_building), F.data == "start_table")
async def start_table(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.set_state(PostStates.table_style_sel)
    await call.message.edit_text(t(lang, "Выбери стиль таблицы:", "Choose the table style:"), reply_markup=table_style_keyboard(lang))


@dp.callback_query(StateFilter(PostStates.table_style_sel), F.data.in_(TABLE_STYLE_MAP.keys()))
async def got_table_style(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.update_data(pending_table_style=TABLE_STYLE_MAP[call.data])
    await state.set_state(PostStates.table_input)
    await call.message.edit_text(
        t(lang,
            "Отправь таблицу — каждая строка с новой строки, ячейки разделяй символом <code>|</code>.\n\n"
            "Пример:\n<code>Имя | Возраст | Город\nАлексей | 25 | Москва\nМария | 30 | Питер</code>\n\n"
            "Первая строка станет заголовком таблицы.",
            "Send the table — each row on a new line, separate cells with <code>|</code>.\n\n"
            "Example:\n<code>Name | Age | City\nAlex | 25 | London\nMaria | 30 | Berlin</code>\n\n"
            "The first row becomes the table header."),
        parse_mode="HTML"
    )


@dp.message(StateFilter(PostStates.table_input), F.text)
async def got_table(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    text = await apply_premium_buffer(state, message.text)
    full_html = entities_to_html(text, message.entities)
    rows = []
    for line in full_html.splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append([c.strip() for c in line.split("|")])
    if len(rows) < 1:
        await message.answer(t(lang, "Таблица пустая. Попробуй ещё раз.", "The table is empty. Try again."))
        return
    data, key = await _blocks_key(state)
    blocks = data.get(key, [])
    new_block = {"type": "table", "rows": rows, "table_style": data.get("pending_table_style", "plain")}
    replace_or_append_block(blocks, new_block, data.get("editing_block_index"))
    await state.update_data(**{key: blocks})
    await clear_pending(state, "pending_table_style")
    await ask_block_style(message, state, t(lang, "таблица", "table"), lang)


# ─── Детали (details/summary) ─────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building), F.data == "start_details")
async def start_details(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.update_data(prem_target_block="details_title")
    await start_premium_emoji_flow(call.message, state, lang, require_pack=False)


@dp.callback_query(StateFilter(PostStates.details_building), F.data == "details_remove_last")
async def details_remove_last(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    sub_blocks = data.get("details_blocks", [])
    if sub_blocks:
        sub_blocks.pop()
        await state.update_data(details_blocks=sub_blocks)
    await finish_and_show_menu(call.message, state, lang)


@dp.callback_query(StateFilter(PostStates.details_building), F.data == "cancel_details")
async def cancel_details(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.update_data(in_details=False, details_blocks=[], details_title=None, details_title_plain=None)
    await state.set_state(PostStates.building)
    data = await state.get_data()
    blocks = data.get("blocks", [])
    await call.message.edit_text(
        t(lang, f"Блок «Детали» отменён.\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                f"\"Details\" block cancelled.\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
        reply_markup=build_keyboard(lang)
    )


@dp.callback_query(StateFilter(PostStates.details_building), F.data == "finish_details")
async def finish_details(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    sub_blocks = data.get("details_blocks", [])
    if not sub_blocks:
        await call.answer(t(lang, "Добавь хотя бы один элемент в детали.", "Add at least one item to the details block."), show_alert=True)
        return
    blocks = data.get("blocks", [])
    blocks.append({"type": "details", "title": data.get("details_title", data.get("details_title_plain", "")), "content_blocks": sub_blocks})
    await state.update_data(blocks=blocks, in_details=False, details_blocks=[], details_title=None, details_title_plain=None)
    await state.set_state(PostStates.building)
    await call.message.edit_text(
        t(lang, f"📂 Блок «Детали» добавлен ({len(sub_blocks)} эл.)\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                f"📂 \"Details\" block added ({len(sub_blocks)} items)\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
        reply_markup=build_keyboard(lang)
    )


# ─── Формула ─────────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building), F.data == "start_formula")
async def start_formula(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.set_state(PostStates.formula_input)
    await call.message.edit_text(
        t(lang,
            "Введи математическую формулу в формате LaTeX:\n\nПримеры:\n<code>E = mc^2</code>\n<code>x^2 + y^2 = z^2</code>\n<code>\\frac{a}{b} + \\sqrt{c}</code>",
            "Enter a math formula in LaTeX format:\n\nExamples:\n<code>E = mc^2</code>\n<code>x^2 + y^2 = z^2</code>\n<code>\\frac{a}{b} + \\sqrt{c}</code>"),
        parse_mode="HTML"
    )


@dp.message(StateFilter(PostStates.formula_input), F.text)
async def got_formula(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    formula = message.text.strip()
    data = await state.get_data()
    blocks = data.get("blocks", [])
    blocks.append({"type": "formula", "formula": formula})
    await state.update_data(blocks=blocks)
    await state.set_state(PostStates.building)
    await message.answer(
        t(lang, f"Формула добавлена.\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                f"Formula added.\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
        reply_markup=build_keyboard(lang)
    )


# ─── Заголовок ───────────────────────────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.building), F.data == "start_heading")
async def start_heading(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await call.message.edit_text(
        t(lang, "Выбери уровень заголовка:\n\nH1 — самый крупный\nH6 — самый мелкий",
                "Choose the heading level:\n\nH1 — largest\nH6 — smallest"),
        reply_markup=heading_level_keyboard(lang)
    )


@dp.callback_query(F.data.startswith("heading_"))
async def got_heading_level(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    level = int(call.data.split("_")[1])
    await state.update_data(heading_level=level, prem_target_block="heading", prem_heading_level=level)
    await start_premium_emoji_flow(call.message, state, lang, require_pack=False)


# ─── Универсальный выбор стиля блока ─────────────────────────────────────────

@dp.callback_query(StateFilter(PostStates.block_style), F.data.in_(STYLE_OPTIONS))
async def got_block_style(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    style = STYLE_MAP[call.data]
    data, key = await _blocks_key(state)
    blocks = data.get(key, [])
    if blocks:
        blocks[-1]["style"] = style
    await state.update_data(**{key: blocks})
    await finish_and_show_menu(call.message, state, lang)


# ─── Отмена (с подтверждением) ───────────────────────────────────────────────

@dp.callback_query(F.data == "cancel")
async def ask_cancel_confirm(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await call.message.edit_text(t(lang, "❓ Точно отменить пост?", "❓ Are you sure you want to cancel the post?"),
                                 reply_markup=confirm_cancel_keyboard(lang))


@dp.callback_query(F.data == "confirm_cancel")
async def do_confirm_cancel(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await state.clear()
    await call.message.edit_text(
        t(lang, "Пост отменён.", "Post cancelled."),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "Начать новый", "Start a new one"), callback_data="menu_new_post",
                                  icon_custom_emoji_id="5199750217586459631")],
        ])
    )


@dp.callback_query(F.data == "abort_cancel")
async def do_abort_cancel(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    current = await state.get_state()
    data = await state.get_data()
    blocks = data.get("blocks", [])

    if current == PostStates.preview.state:
        from keyboards import html_import_target_keyboard, preview_keyboard
        if data.get("raw_html"):
            await call.message.edit_text(t(lang, "Куда отправить пост?", "Where should the post go?"), reply_markup=html_import_target_keyboard(lang))
        else:
            summary_text = t(lang, f"Предпросмотр поста\nБлоков: {len(blocks)}\n\nСтруктура:\n{blocks_summary(blocks, lang)}",
                                   f"Post preview\nBlocks: {len(blocks)}\n\nStructure:\n{blocks_summary(blocks, lang)}")
            await call.message.edit_text(summary_text, reply_markup=preview_keyboard(lang))
    else:
        summary = blocks_summary(blocks, lang) if blocks else t(lang, "Пока пусто", "Empty so far")
        await call.message.edit_text(
            t(lang, f"Структура поста:\n{summary}\n\nДобавь следующий блок:", f"Post structure:\n{summary}\n\nAdd the next block:"),
            reply_markup=build_keyboard(lang)
        )
