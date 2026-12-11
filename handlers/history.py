"""Меню «История постов»: до HISTORY_LIMIT последних + до PIN_LIMIT закреплённых."""

from datetime import datetime

from aiogram import F
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from bot_instance import dp
from blocks import blocks_summary
from config import HISTORY_LIMIT, PIN_LIMIT
from db import db_delete_history, db_get_history, db_get_history_item, db_pin_history, db_unpin_history
from i18n import get_lang, t
from keyboards import back_button, build_keyboard, send_target_keyboard
from states import PostStates


def _format_history_date(iso_str: str) -> str:
    try:
        return datetime.fromisoformat(iso_str).strftime("%d.%m %H:%M")
    except Exception:
        return iso_str[:16]


@dp.callback_query(F.data == "menu_history")
async def cb_menu_history(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    items = await db_get_history(call.from_user.id)

    if not items:
        await call.message.edit_text(
            t(lang, f"🗂 <b>История постов</b>\n\nПока пусто — здесь появятся последние {HISTORY_LIMIT} отправленных постов.",
                    f"🗂 <b>Post history</b>\n\nNothing here yet — your last {HISTORY_LIMIT} sent posts will show up here."),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[back_button(lang, "menu_main")]])
        )
        return

    rows = []
    for item in items:
        label = _format_history_date(item["created_at"])
        if item["pinned"]:
            label = "📌 " + label
        rows.append([InlineKeyboardButton(text=label, callback_data=f"hist_open_{item['id']}")])
    rows.append([back_button(lang, "menu_main")])

    pinned_count = sum(1 for i in items if i["pinned"])
    await call.message.edit_text(
        t(lang,
            f"🗂 <b>История постов</b>\n\n"
            f"Последние {HISTORY_LIMIT} + закреплённые (📌 {pinned_count}/{PIN_LIMIT}).\n"
            f"Незакреплённые старше {HISTORY_LIMIT}-го автоматически удаляются.\n\n"
            f"Выбери пост:",
            f"🗂 <b>Post history</b>\n\n"
            f"Last {HISTORY_LIMIT} + pinned (📌 {pinned_count}/{PIN_LIMIT}).\n"
            f"Unpinned posts older than the last {HISTORY_LIMIT} are removed automatically.\n\n"
            f"Choose a post:"),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


def history_detail_keyboard(lang: str, item: dict) -> InlineKeyboardMarkup:
    pin_btn = (
        InlineKeyboardButton(text=t(lang, "Открепить", "Unpin"), callback_data=f"hist_unpin_{item['id']}")
        if item["pinned"] else
        InlineKeyboardButton(text=t(lang, "Закрепить", "Pin"), callback_data=f"hist_pin_{item['id']}")
    )
    rows = [
        [pin_btn],
        [InlineKeyboardButton(text=t(lang, "Отправить", "Send"), callback_data=f"hist_send_{item['id']}")],
    ]
    if item["blocks"]:
        rows.append([InlineKeyboardButton(text=t(lang, "Редактировать (как новый)", "Edit (as new)"), callback_data=f"hist_edit_{item['id']}")])
        # "Обновить в канале" доступно только когда мы знаем, куда именно
        # был отправлен пост (chat_id/message_id сохранены при отправке —
        # см. db.db_save_history) — тогда правки применяются к тому же
        # сообщению через editRichMessage, а не публикуются новым постом.
        if item.get("chat_id") and item.get("message_id"):
            rows.append([InlineKeyboardButton(text=t(lang, "🔄 Обновить в канале/диалоге", "🔄 Update in channel/DM"),
                                              callback_data=f"hist_update_{item['id']}")])
    rows.append([InlineKeyboardButton(text=t(lang, "Удалить", "Delete"), callback_data=f"hist_delete_{item['id']}")])
    rows.append([back_button(lang, "menu_history")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _show_history_detail(call: CallbackQuery, lang: str, item: dict):
    date_label = _format_history_date(item["created_at"])
    pin_label = t(lang, "закреплён 📌", "pinned 📌") if item["pinned"] else t(lang, "не закреплён", "not pinned")
    n_blocks = len(item["blocks"]) if item["blocks"] else None
    blocks_line = (
        t(lang, f"Блоков: {n_blocks}", f"Blocks: {n_blocks}") if n_blocks is not None
        else t(lang, "Импортирован как готовый HTML (редактирование недоступно)", "Imported as raw HTML (editing not available)")
    )
    await call.message.edit_text(
        t(lang, f"🗂 Пост от <b>{date_label}</b>\n{blocks_line}\nСтатус: {pin_label}",
                f"🗂 Post from <b>{date_label}</b>\n{blocks_line}\nStatus: {pin_label}"),
        parse_mode="HTML",
        reply_markup=history_detail_keyboard(lang, item)
    )


@dp.callback_query(F.data.startswith("hist_open_"))
async def cb_history_open(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    item = await db_get_history_item(call.from_user.id, int(call.data.removeprefix("hist_open_")))
    if not item:
        await call.answer(t(lang, "Пост не найден (возможно, уже удалён).", "Post not found (may have been deleted)."), show_alert=True)
        return
    await _show_history_detail(call, lang, item)


@dp.callback_query(F.data.startswith("hist_pin_"))
async def cb_history_pin(call: CallbackQuery, state: FSMContext):
    lang = get_lang(call.from_user.id)
    post_id = int(call.data.removeprefix("hist_pin_"))
    ok = await db_pin_history(call.from_user.id, post_id)
    if not ok:
        await call.answer(t(lang, f"Уже закреплено максимум постов ({PIN_LIMIT}). Открепи что-нибудь.",
                                  f"Max pinned posts reached ({PIN_LIMIT}). Unpin something first."), show_alert=True)
        return
    await call.answer(t(lang, "📌 Закреплено", "📌 Pinned"))
    await _show_history_detail(call, lang, await db_get_history_item(call.from_user.id, post_id))


@dp.callback_query(F.data.startswith("hist_unpin_"))
async def cb_history_unpin(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    post_id = int(call.data.removeprefix("hist_unpin_"))
    await db_unpin_history(call.from_user.id, post_id)
    item = await db_get_history_item(call.from_user.id, post_id)
    if not item:
        # старый пост мог попасть под автовытеснение сразу после открепления
        await cb_menu_history(call, state)
        return
    await _show_history_detail(call, lang, item)


@dp.callback_query(F.data.startswith("hist_delete_") & ~F.data.startswith("hist_delete_confirm_"))
async def cb_history_delete_confirm(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    post_id = int(call.data.removeprefix("hist_delete_"))
    await call.message.edit_text(
        t(lang, "❓ Точно удалить этот пост из истории?", "❓ Delete this post from history?"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "Да, удалить", "Yes, delete"), callback_data=f"hist_delete_confirm_{post_id}")],
            [back_button(lang, f"hist_open_{post_id}")],
        ])
    )


@dp.callback_query(F.data.startswith("hist_delete_confirm_"))
async def cb_history_delete(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    await db_delete_history(call.from_user.id, int(call.data.removeprefix("hist_delete_confirm_")))
    await call.answer(t(lang, "🗑 Удалено", "🗑 Deleted"))
    await cb_menu_history(call, state)


@dp.callback_query(F.data.startswith("hist_edit_"))
async def cb_history_edit(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    post_id = int(call.data.removeprefix("hist_edit_"))
    item = await db_get_history_item(call.from_user.id, post_id)
    if not item or not item["blocks"]:
        await call.answer(t(lang, "Этот пост нельзя редактировать.", "This post can't be edited."), show_alert=True)
        return
    await state.update_data(blocks=item["blocks"])
    await state.set_state(PostStates.building)
    blocks = item["blocks"]
    await call.message.edit_text(
        t(lang, f"✏️ Пост из истории загружен для редактирования.\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\nПродолжай или нажми Готово.",
                f"✏️ The post from history was loaded for editing.\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\nKeep going or tap Done."),
        reply_markup=build_keyboard(lang)
    )


@dp.callback_query(F.data.startswith("hist_update_"))
async def cb_history_update(call: CallbackQuery, state: FSMContext):
    """
    «Обновить в канале/диалоге»: в отличие от cb_history_edit (который грузит
    блоки, чтобы отправить их как НОВЫЙ пост), эта кнопка запоминает
    chat_id/message_id исходной публикации в состоянии — на «Готово» пост
    будет не отправлен заново, а отредактирован на месте через
    edit_rich_message (см. handlers/preview.py::cb_update_sent_post и
    keyboards.edit_preview_keyboard).
    """
    await call.answer()
    lang = get_lang(call.from_user.id)
    post_id = int(call.data.removeprefix("hist_update_"))
    item = await db_get_history_item(call.from_user.id, post_id)
    if not item or not item["blocks"] or not item.get("chat_id") or not item.get("message_id"):
        await call.answer(t(lang, "Этот пост нельзя обновить на месте.", "This post can't be updated in place."), show_alert=True)
        return
    await state.update_data(
        blocks=item["blocks"],
        editing_history_id=post_id,
        editing_history_chat_id=item["chat_id"],
        editing_history_message_id=item["message_id"],
    )
    await state.set_state(PostStates.building)
    blocks = item["blocks"]
    await call.message.edit_text(
        t(lang,
            f"🔄 Редактируешь уже опубликованный пост (chat_id: {item['chat_id']}).\n\n"
            f"Структура поста:\n{blocks_summary(blocks, lang)}\n\n"
            "Внеси правки и нажми Готово — на предпросмотре появится кнопка «Обновить», "
            "которая заменит содержимое прямо в канале/диалоге, без публикации нового поста.",
            f"🔄 Editing an already-published post (chat_id: {item['chat_id']}).\n\n"
            f"Post structure:\n{blocks_summary(blocks, lang)}\n\n"
            "Make your changes and tap Done — the preview screen will show an \"Update\" button "
            "that replaces the content right in the channel/DM instead of publishing a new post."),
        reply_markup=build_keyboard(lang)
    )


@dp.callback_query(F.data.startswith("hist_send_"))
async def cb_history_send(call: CallbackQuery, state: FSMContext):
    await call.answer()
    lang = get_lang(call.from_user.id)
    post_id = int(call.data.removeprefix("hist_send_"))
    item = await db_get_history_item(call.from_user.id, post_id)
    if not item:
        await call.answer(t(lang, "Пост не найден (возможно, уже удалён).", "Post not found (may have been deleted)."), show_alert=True)
        return
    if item["blocks"]:
        await state.update_data(blocks=item["blocks"], raw_html=None)
    else:
        await state.update_data(blocks=[], raw_html=item["html"])
    await state.set_state(PostStates.preview)
    await call.message.edit_text(t(lang, "Куда отправить пост?", "Where should the post go?"), reply_markup=send_target_keyboard(lang))
