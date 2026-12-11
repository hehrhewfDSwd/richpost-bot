"""Хендлеры композера премиум-эмодзи (💎). Логика разбора текста — в premium_emoji.py."""

from aiogram import F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot_instance import bot, dp
from config import (
    ICON_ARROW_LEFT, ICON_ARROW_RIGHT, ICON_CANCEL, ICON_CHANGE_PACK,
    ICON_DONE, ICON_INFO, ICON_USE_TEMPLATE, ICON_WORD_LEFT, ICON_WORD_RIGHT,
)
from i18n import get_lang, t
from pending import clear_premium
from premium_emoji import (
    apply_placeholder_assignment, build_premium_placeholder_summary,
    build_premium_preview, build_premium_text_and_html, delete_premium_char,
    delete_premium_text, delete_premium_word, extract_pack_name, fetch_pack,
    insert_premium_parts, move_premium_cursor_left, move_premium_cursor_right,
    move_premium_cursor_word_left, move_premium_cursor_word_right,
    premium_text_parts,
)
from states import PostStates


async def apply_premium_buffer(state: FSMContext, text: str) -> str:
    data = await state.get_data()
    prefix = data.get("prem_insert_text")
    if prefix:
        await state.update_data(prem_insert_text=None)
        return f"{prefix}{text}"
    return text


async def _render_premium_message(target, state: FSMContext, text: str, markup: InlineKeyboardMarkup | None = None):
    data = await state.get_data()
    chat_id = None
    message_id = None

    if hasattr(target, "chat") and getattr(target, "chat", None):
        chat_id = target.chat.id
    elif hasattr(target, "message") and getattr(target, "message", None):
        chat_id = target.message.chat.id

    if chat_id is None:
        if hasattr(target, "answer"):
            await target.answer(text, parse_mode="HTML", reply_markup=markup)
        return

    if hasattr(target, "message") and getattr(target, "message", None):
        message_id = getattr(target.message, "message_id", None)
    elif hasattr(target, "message_id"):
        message_id = target.message_id

    if message_id is None:
        message_id = data.get("prem_message_id")
    if chat_id is None:
        chat_id = data.get("prem_chat_id")

    if message_id is not None and chat_id is not None:
        try:
            await bot.edit_message_text(chat_id=chat_id, message_id=message_id, text=text,
                                        parse_mode="HTML", reply_markup=markup)
            return
        except TelegramBadRequest:
            pass

    if hasattr(target, "answer"):
        sent = await target.answer(text, parse_mode="HTML", reply_markup=markup)
        await state.update_data(prem_message_id=sent.message_id, prem_chat_id=sent.chat.id)
        return

    if hasattr(target, "edit_text"):
        await target.edit_text(text, parse_mode="HTML", reply_markup=markup)


async def start_premium_emoji_flow(target, state: FSMContext, lang: str, require_pack: bool = True):
    current_state = await state.get_state()
    data = await state.get_data()
    current_parts = data.get("prem_parts")
    current_cursor = data.get("prem_cursor")
    await state.update_data(
        prem_resume_state=current_state,
        prem_pack_items=None,
        prem_pack_name=None,
        prem_page=0,
        prem_insert_text=None,
        prem_compose_text=data.get("prem_compose_text") or "",
        prem_compose_html=data.get("prem_compose_html") or "",
        prem_parts=current_parts if current_parts is not None else [],
        prem_cursor=current_cursor if current_cursor is not None else 0,
    )
    if require_pack:
        await state.set_state(PostStates.prem_pack_wait)
        prompt = t(lang,
                   "💎 Пришли ссылку на пак премиум-эмодзи (например t.me/addemoji/Name) или его короткое имя.",
                   "💎 Send a premium emoji pack link (for example t.me/addemoji/Name) or its short name.")
        await _render_premium_message(target, state, prompt)
        return

    await state.update_data(prem_mode="cursor", prem_active_placeholder=1, prem_placeholder_map={})
    await state.set_state(PostStates.prem_compose)
    await render_premium_emoji_grid(target, state, lang)


def _premium_nav_rows(lang: str, mode: str, active_placeholder: int) -> list[list[InlineKeyboardButton]]:
    """Общий набор строк управления курсором/удалением/режимом — используется
    и когда пак ещё не выбран (плоская клавиатура без эмодзи), и когда пак загружен."""
    rows = [
        [
            InlineKeyboardButton(text=t(lang, "Символ", "Cursor"), callback_data="prem_move_left", icon_custom_emoji_id=ICON_ARROW_LEFT),
            InlineKeyboardButton(text=t(lang, "Символ", "Cursor"), callback_data="prem_move_right", icon_custom_emoji_id=ICON_ARROW_RIGHT),
        ],
        [
            InlineKeyboardButton(text=t(lang, "Слово", "Word"), callback_data="prem_word_left", icon_custom_emoji_id=ICON_WORD_LEFT),
            InlineKeyboardButton(text=t(lang, "Слово", "Word"), callback_data="prem_word_right", icon_custom_emoji_id=ICON_WORD_RIGHT),
        ],
        [
            InlineKeyboardButton(text=t(lang, "⌫ Символ", "⌫ Char"), callback_data="prem_delete_char"),
            InlineKeyboardButton(text=t(lang, "⌫ Слово", "⌫ Word"), callback_data="prem_delete_word"),
            InlineKeyboardButton(text=t(lang, "⌫ Текст", "⌫ Text"), callback_data="prem_delete_text"),
        ],
    ]
    if mode == "placeholders":
        rows.append([
            InlineKeyboardButton(text=t(lang, "№ -", "№ -"), callback_data="prem_tpl_num_dec"),
            InlineKeyboardButton(text=f"№ {active_placeholder}", callback_data="noop"),
            InlineKeyboardButton(text=t(lang, "№ +", "№ +"), callback_data="prem_tpl_num_inc"),
        ])
    rows.append([
        InlineKeyboardButton(
            text=t(lang, "Обычный режим", "Normal mode") if mode == "placeholders" else t(lang, "Использовать <>", "Use <>"),
            callback_data="prem_tpl_back" if mode == "placeholders" else "prem_tpl_open",
            icon_custom_emoji_id=ICON_USE_TEMPLATE),
        InlineKeyboardButton(text=t(lang, "Сменить пак", "Change pack"), callback_data="prem_change_pack", icon_custom_emoji_id=ICON_CHANGE_PACK),
    ])
    rows.append([
        InlineKeyboardButton(text=t(lang, "Инфо", "Info"), callback_data="prem_info", icon_custom_emoji_id=ICON_INFO),
        InlineKeyboardButton(text=t(lang, "Отмена", "Cancel"), callback_data="prem_cancel", icon_custom_emoji_id=ICON_CANCEL),
    ])
    rows.append([InlineKeyboardButton(text=t(lang, "Готово", "Done"), callback_data="prem_done", icon_custom_emoji_id=ICON_DONE)])
    return rows


def _premium_preview_block(lang: str, parts: list, cursor: int, placeholder_map: dict, mode: str, active_placeholder: int) -> str:
    preview = build_premium_preview(parts, cursor, placeholder_map=placeholder_map, mode=mode, active_placeholder=active_placeholder)
    preview = preview or t(lang, "(пока пусто)", "(empty so far)")
    if mode != "placeholders":
        return preview
    summary = build_premium_placeholder_summary(parts, placeholder_map=placeholder_map, mode=mode, active_placeholder=active_placeholder)
    if summary:
        return f"{preview}\n\n{t(lang, 'Плейсхолдеры:', 'Placeholders:')}\n{summary}"
    return f"{preview}\n\n{t(lang, 'Плейсхолдеры: пиши &lt;1&gt;, &lt;2&gt; и назначай эмодзи', 'Placeholders: type &lt;1&gt;, &lt;2&gt; and assign emoji')}"


async def render_premium_emoji_grid(target, state: FSMContext, lang: str):
    data = await state.get_data()
    items = data.get("prem_pack_items") or []
    page = data.get("prem_page", 0)
    pack_name = data.get("prem_pack_name") or t(lang, "пак", "pack")
    parts = data.get("prem_parts") or []
    cursor = data.get("prem_cursor", len(parts))
    mode = data.get("prem_mode", "cursor")
    active_placeholder = data.get("prem_active_placeholder", 1)
    placeholder_map = data.get("prem_placeholder_map") or {}
    preview_block = _premium_preview_block(lang, parts, cursor, placeholder_map, mode, active_placeholder)

    if not items:
        rows = _premium_nav_rows(lang, mode, active_placeholder)
        markup = InlineKeyboardMarkup(inline_keyboard=rows)
        text = t(
            lang,
            f"💎 Пак: {pack_name}\n\nВводи текст — он вставляется в позицию курсора.\nЕсли хочешь, можешь использовать любой пак без выбора — просто пиши текст.\n\nТекст:\n{preview_block}",
            f"💎 Pack: {pack_name}\n\nType text — it will be inserted at the cursor.\nYou can use plain text without selecting a pack — just type.\n\nText:\n{preview_block}",
        )
        await _render_premium_message(target, state, text, markup)
        return

    per_page = 8
    total_pages = max(1, (len(items) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    await state.update_data(prem_page=page)

    start = page * per_page
    end = min(start + per_page, len(items))
    rows = []
    for i in range(start, end, 4):
        row_buttons = []
        for offset in range(4):
            idx = i + offset
            if idx >= end:
                break
            item = items[idx]
            row_buttons.append(InlineKeyboardButton(text="⠀", callback_data=f"prem_select_{idx}",
                                                     icon_custom_emoji_id=item["custom_emoji_id"]))
        if row_buttons:
            rows.append(row_buttons)

    nav_row = [
        InlineKeyboardButton(text="­­", callback_data="prem_page_prev", icon_custom_emoji_id=ICON_ARROW_LEFT) if page > 0
        else InlineKeyboardButton(text="•", callback_data="noop"),
        InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"),
        InlineKeyboardButton(text="­­", callback_data="prem_page_next", icon_custom_emoji_id=ICON_ARROW_RIGHT) if page < total_pages - 1
        else InlineKeyboardButton(text="•", callback_data="noop"),
    ]
    rows.append(nav_row)
    rows += _premium_nav_rows(lang, mode, active_placeholder)

    markup = InlineKeyboardMarkup(inline_keyboard=rows)
    text = t(
        lang,
        f"💎 Пак: {pack_name}\n\nВводи текст — он вставляется в позицию курсора.\nВыбирай эмодзи — они добавляются в текст.\n\nТекст:\n{preview_block}",
        f"💎 Pack: {pack_name}\n\nType text — it will be inserted at the cursor.\nPick emojis — they will be added to the text.\n\nText:\n{preview_block}",
    )
    await _render_premium_message(target, state, text, markup)


# ─── Handlers ────────────────────────────────────────────────────────────────

@dp.callback_query(F.data == "prem_emoji_open")
async def open_premium_emoji(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await start_premium_emoji_flow(call.message, state, lang)


@dp.message(StateFilter(PostStates.prem_pack_wait), F.text)
async def got_premium_pack_link(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    name = extract_pack_name(message.text)
    if not name:
        await message.answer(t(lang, "Не смог распознать ссылку. Пришли её в виде t.me/addemoji/Name.",
                               "Couldn't parse the link. Send it as t.me/addemoji/Name."))
        return
    try:
        items = await fetch_pack(bot, name)
    except Exception as exc:
        await message.answer(t(lang, f"Не получилось загрузить пак: {exc}", f"Couldn't load the pack: {exc}"))
        return
    if not items:
        await message.answer(t(lang, "В этом паке нет эмодзи.", "This pack has no emojis."))
        return
    await state.update_data(prem_pack_items=items, prem_pack_name=name, prem_page=0,
                            prem_compose_text="", prem_compose_html="")
    await state.set_state(PostStates.prem_compose)
    await render_premium_emoji_grid(message, state, lang)


@dp.message(StateFilter(PostStates.prem_compose), F.text)
async def got_premium_compose_text(message: Message, state: FSMContext):
    lang = get_lang(message.from_user.id)
    text = message.text or ""
    data = await state.get_data()
    parts = data.get("prem_parts") or []
    cursor = data.get("prem_cursor", len(parts))
    new_parts = premium_text_parts(text)
    updated = insert_premium_parts(parts, cursor, new_parts)
    compose_text, compose_html = build_premium_text_and_html(updated, data)
    await state.update_data(prem_parts=updated, prem_cursor=cursor + len(new_parts),
                            prem_compose_text=compose_text, prem_compose_html=compose_html)
    await render_premium_emoji_grid(message, state, lang)


@dp.callback_query(F.data == "prem_tpl_open")
async def prem_tpl_open(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await state.update_data(prem_mode="placeholders", prem_active_placeholder=1)
    await render_premium_emoji_grid(call.message, state, get_lang(call.from_user.id))


@dp.callback_query(F.data == "prem_tpl_back")
async def prem_tpl_back(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await state.update_data(prem_mode="cursor")
    await render_premium_emoji_grid(call.message, state, get_lang(call.from_user.id))


@dp.callback_query(F.data == "prem_tpl_num_dec")
async def prem_tpl_num_dec(call: CallbackQuery, state: FSMContext):
    await call.answer()
    data = await state.get_data()
    await state.update_data(prem_active_placeholder=max(1, data.get("prem_active_placeholder", 1) - 1))
    await render_premium_emoji_grid(call.message, state, get_lang(call.from_user.id))


@dp.callback_query(F.data == "prem_tpl_num_inc")
async def prem_tpl_num_inc(call: CallbackQuery, state: FSMContext):
    await call.answer()
    data = await state.get_data()
    await state.update_data(prem_active_placeholder=data.get("prem_active_placeholder", 1) + 1)
    await render_premium_emoji_grid(call.message, state, get_lang(call.from_user.id))


async def _move_cursor(call: CallbackQuery, state: FSMContext, mover):
    await call.answer()
    data = await state.get_data()
    parts = data.get("prem_parts") or []
    cursor = mover(parts, data.get("prem_cursor", len(parts)))
    await state.update_data(prem_cursor=cursor)
    await render_premium_emoji_grid(call.message, state, get_lang(call.from_user.id))


@dp.callback_query(F.data == "prem_move_left")
async def prem_cursor_left(call: CallbackQuery, state: FSMContext):
    await _move_cursor(call, state, move_premium_cursor_left)


@dp.callback_query(F.data == "prem_move_right")
async def prem_cursor_right(call: CallbackQuery, state: FSMContext):
    await _move_cursor(call, state, move_premium_cursor_right)


@dp.callback_query(F.data == "prem_word_left")
async def prem_word_left(call: CallbackQuery, state: FSMContext):
    await _move_cursor(call, state, move_premium_cursor_word_left)


@dp.callback_query(F.data == "prem_word_right")
async def prem_word_right(call: CallbackQuery, state: FSMContext):
    await _move_cursor(call, state, move_premium_cursor_word_right)


async def _delete_op(call: CallbackQuery, state: FSMContext, op):
    await call.answer()
    data = await state.get_data()
    parts = data.get("prem_parts") or []
    cursor = data.get("prem_cursor", len(parts))
    updated, new_cursor = op(parts, cursor) if op is not delete_premium_text else op(parts)
    compose_text, compose_html = build_premium_text_and_html(updated, data)
    await state.update_data(prem_parts=updated, prem_cursor=new_cursor,
                            prem_compose_text=compose_text, prem_compose_html=compose_html)
    await render_premium_emoji_grid(call.message, state, get_lang(call.from_user.id))


@dp.callback_query(F.data == "prem_delete_char")
async def prem_delete_char(call: CallbackQuery, state: FSMContext):
    await _delete_op(call, state, delete_premium_char)


@dp.callback_query(F.data == "prem_delete_word")
async def prem_delete_word(call: CallbackQuery, state: FSMContext):
    await _delete_op(call, state, delete_premium_word)


@dp.callback_query(F.data == "prem_delete_text")
async def prem_delete_text_handler(call: CallbackQuery, state: FSMContext):
    await _delete_op(call, state, delete_premium_text)


@dp.callback_query(F.data == "prem_change_pack")
async def prem_change_pack(call: CallbackQuery, state: FSMContext):
    await call.answer()
    await state.set_state(PostStates.prem_pack_wait)
    await start_premium_emoji_flow(call.message, state, get_lang(call.from_user.id))


@dp.callback_query(F.data == "prem_info")
async def prem_info(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await call.message.answer(t(
        lang,
        "✍️ Вводи текст, а кнопки со стрелками перемещают курсор.\nКнопки «Слово» перемещают по словам.\nЭмодзи вставляются в позицию курсора.\n\nЕсли включить «Использовать <>», то можно назначать эмодзи на плейсхолдеры вроде <1>, <2>.",
        '✍️ Type text, and the arrow buttons move the cursor.\nThe Word buttons move by word.\nEmoji are inserted at the cursor position.\n\nIf you switch to "Use <>", you can assign emojis to placeholders such as <1>, <2>.',
    ))


@dp.callback_query(F.data == "prem_done")
async def done_premium_emoji(call: CallbackQuery, state: FSMContext):
    # Импорт внутри функции — не тянуть builder.py в момент загрузки модуля,
    # т.к. builder.py, в свою очередь, использует start_premium_emoji_flow отсюда.
    from handlers.builder import finalize_premium_target
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    parts = data.get("prem_parts") or []
    compose_text, compose_html = build_premium_text_and_html(parts, data)
    if not compose_text.strip() and not compose_html.strip():
        await call.answer(t(lang, "Текст пустой. Напиши хотя бы несколько символов.", "The text is empty. Type at least a few characters."), show_alert=True)
        return
    await finalize_premium_target(call, state, lang, compose_text, compose_html)


@dp.callback_query(F.data == "prem_cancel")
async def cancel_premium_emoji(call: CallbackQuery, state: FSMContext):
    from handlers.builder import finish_and_show_menu
    await call.answer()
    lang = get_lang(call.from_user.id)
    await clear_premium(state)
    await finish_and_show_menu(call.message, state, lang)


@dp.callback_query(F.data == "prem_page_prev")
async def prem_page_prev(call: CallbackQuery, state: FSMContext):
    await call.answer()
    data = await state.get_data()
    await state.update_data(prem_page=max(0, data.get("prem_page", 0) - 1))
    await render_premium_emoji_grid(call.message, state, get_lang(call.from_user.id))


@dp.callback_query(F.data == "prem_page_next")
async def prem_page_next(call: CallbackQuery, state: FSMContext):
    await call.answer()
    data = await state.get_data()
    await state.update_data(prem_page=data.get("prem_page", 0) + 1)
    await render_premium_emoji_grid(call.message, state, get_lang(call.from_user.id))


@dp.callback_query(F.data.startswith("prem_select_"))
async def prem_select_emoji(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    data = await state.get_data()
    items = data.get("prem_pack_items") or []
    index = int(call.data.removeprefix("prem_select_"))
    if not (0 <= index < len(items)):
        await call.message.edit_text(t(lang, "Эмодзи не найдено.", "Emoji not found."))
        return

    item = items[index]
    parts = data.get("prem_parts") or []
    if data.get("prem_mode") == "placeholders":
        placeholder_map = data.get("prem_placeholder_map") or {}
        active = data.get("prem_active_placeholder", 1)
        placeholder_map[active] = {"custom_emoji_id": item["custom_emoji_id"], "emoji": item["emoji"]}
        updated_parts = apply_placeholder_assignment(parts, active, item)
        compose_text, compose_html = build_premium_text_and_html(
            updated_parts, {**data, "prem_parts": updated_parts, "prem_placeholder_map": placeholder_map, "prem_mode": "placeholders"})
        await state.update_data(prem_parts=updated_parts, prem_placeholder_map=placeholder_map,
                                prem_compose_text=compose_text, prem_compose_html=compose_html)
        await render_premium_emoji_grid(call.message, state, lang)
        return

    cursor = data.get("prem_cursor", len(parts))
    emoji_part = {"kind": "emoji", "value": item["emoji"], "html": f'<tg-emoji emoji-id="{item["custom_emoji_id"]}">{item["emoji"]}</tg-emoji>',
                 "custom_emoji_id": item["custom_emoji_id"]}
    updated = insert_premium_parts(parts, cursor, [emoji_part])
    compose_text, compose_html = build_premium_text_and_html(updated, data)
    await state.update_data(prem_parts=updated, prem_cursor=cursor + 1,
                            prem_compose_text=compose_text, prem_compose_html=compose_html)
    await render_premium_emoji_grid(call.message, state, lang)
