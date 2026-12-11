"""
Инлайн-клавиатуры, не связанные с композером премиум-эмодзи
(для него см. handlers/premium.py — там разметка динамическая).

Раньше стиль блока рисовался в двух местах почти идентичным кодом
(block_style_keyboard и инлайн-список кнопок внутри ask_block_style в
handlers/builder.py) — теперь есть один-единственный style_keyboard(),
которым пользуются оба сценария (обычное "Готово" после блока и
редактирование существующего блока).
"""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from config import TERMS_URL, PRIVACY_URL, SUPPORT_URL, WEBAPP_URL
from i18n import t


def back_button(lang: str, callback_data: str = "back_to_build") -> InlineKeyboardButton:
    return InlineKeyboardButton(text=t(lang, "Вернуться", "Back"), callback_data=callback_data,
                                icon_custom_emoji_id="5409150592188690356")


def lang_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Русский", callback_data="lang_ru")],
        [InlineKeyboardButton(text="English", callback_data="lang_en")],
    ])


def main_menu_text(lang: str) -> str:
    return t(lang,
        "⌞ 👜 ⌝ | <b>Richpost</b>\n\n"
        "Собирай посты из текста, фото/видео с подписями, коллажей, слайдшоу, "
        "цитат, таблиц, списков, раскрывающихся «Деталей», формул и аудио/музыки — "
        "и публикуй их напрямую в чат или канал.\n\n"
        "Выбери, что делаем дальше:",
        "⌞ 👜 ⌝ | <b>Richpost</b>\n\n"
        "Build posts from text, captioned photos/videos, collages, slideshows, "
        "quotes, tables, lists, expandable \"Details\", formulas, and audio/music — "
        "and publish them straight to a chat or channel.\n\n"
        "Choose what to do next:"
    )


def main_menu_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=t(lang, "Создать пост", "Create a post"), callback_data="menu_new_post",
                              icon_custom_emoji_id="5199750217586459631")],
    ]
    if WEBAPP_URL:
        rows.append([InlineKeyboardButton(text=t(lang, "Открыть веб-редактор", "Open web editor"),
                                          web_app=WebAppInfo(url=WEBAPP_URL))])
    rows += [
        [InlineKeyboardButton(text=t(lang, "История постов", "Post history"), callback_data="menu_history")],
        [InlineKeyboardButton(text=t(lang, "Настройки", "Settings"), callback_data="menu_settings",
                              icon_custom_emoji_id="5341715473882955310")],
        [InlineKeyboardButton(text=t(lang, "Как пользоваться ботом", "How to use the bot"), callback_data="menu_how_to",
                              icon_custom_emoji_id="5359628193336669414")],
        [
            InlineKeyboardButton(text=t(lang, "Пользовательское соглашение", "Terms of Service"), url=TERMS_URL,
                                 icon_custom_emoji_id="5370604433233177619"),
            InlineKeyboardButton(text=t(lang, "Конфиденциальность", "Privacy Policy"), url=PRIVACY_URL,
                                 icon_custom_emoji_id="5296369303661067030"),
        ],
        [InlineKeyboardButton(text=t(lang, "Написать в поддержку", "Contact support"), url=SUPPORT_URL,
                              icon_custom_emoji_id="5449509905947967949")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def subscribe_keyboard(lang: str = "ru", required_channel: str = "") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Подписаться на канал", "Subscribe to the channel"),
                              url=f"https://t.me/{required_channel.lstrip('@')}",
                              icon_custom_emoji_id="5372894209147680121")],
        [InlineKeyboardButton(text=t(lang, "Я подписался", "I've subscribed"), callback_data="check_sub",
                              icon_custom_emoji_id="5206607081334906820")],
    ])


def build_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Готово — предпросмотр", "Done — preview"), callback_data="preview",
                              icon_custom_emoji_id="5206607081334906820")],
        [InlineKeyboardButton(text=t(lang, "Текст", "Text"), callback_data="start_text")],
        [
            InlineKeyboardButton(text=t(lang, "Коллаж", "Collage"), callback_data="start_collage",
                                 icon_custom_emoji_id="5296541196842200155"),
            InlineKeyboardButton(text=t(lang, "Слайдшоу", "Slideshow"), callback_data="start_slideshow",
                                 icon_custom_emoji_id="5257974976094412956"),
        ],
        [InlineKeyboardButton(text=t(lang, "Цитата", "Quote"), callback_data="start_quote",
                              icon_custom_emoji_id="5235543873735910852")],
        [
            InlineKeyboardButton(text=t(lang, "Таблица", "Table"),     callback_data="start_table"),
            InlineKeyboardButton(text=t(lang, "Список", "List"),      callback_data="start_list"),
        ],
        [
            InlineKeyboardButton(text=t(lang, "Детали", "Details"),      callback_data="start_details"),
            InlineKeyboardButton(text=t(lang, "Формула", "Formula"),     callback_data="start_formula"),
        ],
        [
            InlineKeyboardButton(text=t(lang, "Заголовок", "Heading"),   callback_data="start_heading"),
            InlineKeyboardButton(text=t(lang, "Разделитель", "Divider"), callback_data="add_hr"),
        ],
        [InlineKeyboardButton(text=t(lang, "Аудио / Музыка", "Audio / Music"), callback_data="start_audio")],
        [InlineKeyboardButton(text=t(lang, "Настройки блоков", "Block settings"), callback_data="block_settings",
                              icon_custom_emoji_id="5341715473882955310")],
        [InlineKeyboardButton(text=t(lang, "Отмена", "Cancel"), callback_data="cancel",
                              icon_custom_emoji_id="5210952531676504517")],
    ])


def text_input_keyboard(lang: str = "ru", include_back: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=t(lang, "💎 Prem emoji", "💎 Prem emoji"), callback_data="prem_emoji_open")],
    ]
    if include_back:
        rows.append([back_button(lang)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "💎 Prem emoji", "💎 Prem emoji"), callback_data="prem_emoji_open")],
        [InlineKeyboardButton(text=t(lang, "Обычный", "Plain"),         callback_data="fmt_plain")],
        [InlineKeyboardButton(text=t(lang, "Жирный", "Bold"),          callback_data="fmt_bold")],
        [InlineKeyboardButton(text=t(lang, "Курсив", "Italic"),          callback_data="fmt_italic")],
        [InlineKeyboardButton(text=t(lang, "Жирный + Курсив", "Bold + Italic"), callback_data="fmt_bold_italic")],
        [back_button(lang)],
    ])


def quote_author_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Без автора", "No author"), callback_data="quote_no_author",
                              icon_custom_emoji_id="5296587908906511469")],
        [back_button(lang)],
    ])


def collect_keyboard(mode: str, lang: str = "ru") -> InlineKeyboardMarkup:
    label = t(lang, "коллаж", "collage") if mode == "collage" else t(lang, "слайдшоу", "slideshow")
    finish_label = t(lang, f"Завершить {label}", f"Finish {label}")
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=finish_label, callback_data=f"finish_{mode}",
                              icon_custom_emoji_id="5206607081334906820")],
        [back_button(lang)],
    ])


def preview_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Отправить", "Send"), callback_data="send_html",
                              icon_custom_emoji_id="5454101165857840975")],
        [InlineKeyboardButton(text=t(lang, "Продолжить редактировать", "Keep editing"), callback_data="edit",
                              icon_custom_emoji_id="5301173701323028420")],
        [InlineKeyboardButton(text=t(lang, "Отмена", "Cancel"), callback_data="cancel",
                              icon_custom_emoji_id="5210952531676504517")],
    ])


def edit_preview_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    """Предпросмотр, когда правится уже ОПУБЛИКОВАННЫЙ пост (см.
    handlers/history.py::cb_history_update и handlers/preview.py::cb_update_sent_post):
    вместо выбора "куда отправить" — прямое обновление исходного сообщения."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "🔄 Обновить опубликованный пост", "🔄 Update the published post"),
                              callback_data="update_sent_post", icon_custom_emoji_id="5206607081334906820")],
        [InlineKeyboardButton(text=t(lang, "Продолжить редактировать", "Keep editing"), callback_data="edit",
                              icon_custom_emoji_id="5301173701323028420")],
        [InlineKeyboardButton(text=t(lang, "Отмена", "Cancel"), callback_data="cancel",
                              icon_custom_emoji_id="5210952531676504517")],
    ])


def send_target_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Отправить в диалог", "Send to DM"), callback_data="send_dm",
                              icon_custom_emoji_id="5206607081334906820")],
        [InlineKeyboardButton(text=t(lang, "Отправить в канал", "Send to channel"), callback_data="send_channel",
                              icon_custom_emoji_id="5296541196842200155")],
        [InlineKeyboardButton(text=t(lang, "Скачать HTML-файл", "Download HTML file"), callback_data="send_file")],
        [back_button(lang, "edit")],
        [InlineKeyboardButton(text=t(lang, "Отмена", "Cancel"), callback_data="cancel",
                              icon_custom_emoji_id="5210952531676504517")],
    ])


def html_import_target_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Отправить в диалог", "Send to DM"), callback_data="send_dm",
                              icon_custom_emoji_id="5206607081334906820")],
        [InlineKeyboardButton(text=t(lang, "Отправить в канал", "Send to channel"), callback_data="send_channel",
                              icon_custom_emoji_id="5296541196842200155")],
        [InlineKeyboardButton(text=t(lang, "Отмена", "Cancel"), callback_data="cancel",
                              icon_custom_emoji_id="5210952531676504517")],
    ])


def photo_style_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Обычное", "Normal"),     callback_data="photo_normal")],
        [InlineKeyboardButton(text=t(lang, "Под спойлер", "As spoiler"), callback_data="photo_spoiler")],
        [back_button(lang)],
    ])


def caption_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "💎 Prem emoji", "💎 Prem emoji"), callback_data="prem_emoji_open")],
        [InlineKeyboardButton(text=t(lang, "Без подписи", "No caption"), callback_data="skip_caption")],
    ])


def details_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Готово — завершить «Детали»", "Done — finish \"Details\""),
                              callback_data="finish_details", icon_custom_emoji_id="5206607081334906820")],
        [InlineKeyboardButton(text=t(lang, "Текст", "Text"), callback_data="start_text")],
        [InlineKeyboardButton(text=t(lang, "Таблица", "Table"), callback_data="start_table")],
        [InlineKeyboardButton(text=t(lang, "Аудио / Музыка", "Audio / Music"), callback_data="start_audio")],
        [InlineKeyboardButton(text=t(lang, "Удалить последний элемент", "Remove last item"),
                              callback_data="details_remove_last", icon_custom_emoji_id="5235927882466876283")],
        [InlineKeyboardButton(text=t(lang, "Отменить «Детали»", "Cancel \"Details\""),
                              callback_data="cancel_details", icon_custom_emoji_id="5210952531676504517")],
    ])


# ─── Единый выбор стиля блока ───────────────────────────────────────────────
# Используется и после создания блока (build_keyboard flow), и после
# редактирования существующего блока — раньше это были два похожих, но не
# идентичных куска кода (block_style_keyboard + инлайн-разметка в ask_block_style).

def style_keyboard(lang: str = "ru", block_type: str | None = None) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=t(lang, "Без стиля", "No style"), callback_data="style_none")],
        [
            InlineKeyboardButton(text=t(lang, "Жирный", "Bold"), callback_data="style_bold"),
            InlineKeyboardButton(text=t(lang, "Курсив", "Italic"), callback_data="style_italic"),
        ],
        [
            InlineKeyboardButton(text=t(lang, "Подчёркнутый", "Underline"), callback_data="style_underline"),
            InlineKeyboardButton(text=t(lang, "Зачёркнутый", "Strikethrough"), callback_data="style_strike"),
        ],
        [InlineKeyboardButton(text=t(lang, "Спойлер", "Spoiler"), callback_data="style_spoiler")],
    ]
    if block_type == "photo":
        rows.insert(1, [InlineKeyboardButton(text=t(lang, "Под спойлер", "As spoiler"), callback_data="style_photo_spoiler")])
    rows.append([back_button(lang)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


STYLE_OPTIONS = {"style_none", "style_bold", "style_italic", "style_underline", "style_strike", "style_spoiler"}
STYLE_MAP = {
    "style_none": "none", "style_bold": "bold", "style_italic": "italic",
    "style_underline": "underline", "style_strike": "strike", "style_spoiler": "spoiler",
}


def table_style_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Обычная", "Plain"),              callback_data="table_plain")],
        [InlineKeyboardButton(text=t(lang, "С жирными линиями", "Bordered"),    callback_data="table_bordered")],
        [InlineKeyboardButton(text=t(lang, "Полосатая", "Striped"),            callback_data="table_striped")],
        [InlineKeyboardButton(text=t(lang, "Жирная + полосатая", "Bordered + striped"),   callback_data="table_bordered_striped")],
        [back_button(lang)],
    ])


TABLE_STYLE_MAP = {
    "table_plain": "plain", "table_bordered": "bordered",
    "table_striped": "striped", "table_bordered_striped": "bordered_striped",
}


def list_type_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "• Маркированный", "• Bulleted"), callback_data="list_unordered")],
        [InlineKeyboardButton(text=t(lang, "1. Нумерованный", "1. Numbered"), callback_data="list_ordered")],
        [back_button(lang)],
    ])


def heading_level_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="H1", callback_data="heading_1"),
            InlineKeyboardButton(text="H2", callback_data="heading_2"),
            InlineKeyboardButton(text="H3", callback_data="heading_3"),
        ],
        [
            InlineKeyboardButton(text="H4", callback_data="heading_4"),
            InlineKeyboardButton(text="H5", callback_data="heading_5"),
            InlineKeyboardButton(text="H6", callback_data="heading_6"),
        ],
        [back_button(lang)],
    ])


def settings_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t(lang, "Язык", "Language"), callback_data="settings_lang",
                              icon_custom_emoji_id="5447410659077661506")],
        [InlineKeyboardButton(text=t(lang, "Канал по умолчанию", "Default channel"), callback_data="settings_channel",
                              icon_custom_emoji_id="5278528159837348960")],
        [InlineKeyboardButton(text=t(lang, "Назад", "Back"), callback_data="menu_main",
                              icon_custom_emoji_id="5409150592188690356")],
    ])


def confirm_cancel_keyboard(lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=t(lang, "Да", "Yes"), callback_data="confirm_cancel",
                                 icon_custom_emoji_id="5206607081334906820"),
            InlineKeyboardButton(text=t(lang, "Нет", "No"), callback_data="abort_cancel",
                                 icon_custom_emoji_id="5210952531676504517"),
        ],
    ])


# ─── Менеджер блоков (⚙️ «Настройки блоков») ───────────────────────────────
# Для editable-типов блоков (см. blocks.EDITABLE_BLOCK_TYPES) добавляется
# кнопка «✏️» — открывает блок на РЕДАКТИРОВАНИЕ (изменение на месте).
# Для остальных типов доступно только перемещение и удаление, как раньше.

def block_manager_text(lang: str, blocks: list) -> str:
    from blocks import blocks_summary
    return t(lang,
        f'<tg-emoji emoji-id="5341715473882955310">⚙️</tg-emoji> <b>Настройки блоков</b>\n\nСтруктура поста:\n{blocks_summary(blocks, lang)}\n\n'
        f'<tg-emoji emoji-id="5229077409629752304">👆</tg-emoji>/<tg-emoji emoji-id="5231102735817918643">👇</tg-emoji> — переместить блок, '
        f'✏️ — изменить содержимое (доступно не для всех типов), '
        f'<tg-emoji emoji-id="5235927882466876283">🗑</tg-emoji> — удалить. Номера кнопок соответствуют номерам в списке выше.',
        f'<tg-emoji emoji-id="5341715473882955310">⚙️</tg-emoji> <b>Block settings</b>\n\nPost structure:\n{blocks_summary(blocks, lang)}\n\n'
        f'<tg-emoji emoji-id="5229077409629752304">👆</tg-emoji>/<tg-emoji emoji-id="5231102735817918643">👇</tg-emoji> — move a block, '
        f'✏️ — edit its content (not available for every type), '
        f'<tg-emoji emoji-id="5235927882466876283">🗑</tg-emoji> — delete it. Button numbers match the list above.')


def block_manager_keyboard(lang: str, blocks: list) -> InlineKeyboardMarkup:
    from blocks import EDITABLE_BLOCK_TYPES
    n = len(blocks)
    rows = []
    for i, b in enumerate(blocks):
        row = [
            InlineKeyboardButton(text="⠀", callback_data=f"blk_up_{i}" if i > 0 else "noop",
                                 icon_custom_emoji_id="5229077409629752304" if i > 0 else None),
            InlineKeyboardButton(text=str(i + 1), callback_data=f"blk_del_{i}",
                                 icon_custom_emoji_id="5235927882466876283"),
            InlineKeyboardButton(text="⠀", callback_data=f"blk_down_{i}" if i < n - 1 else "noop",
                                 icon_custom_emoji_id="5231102735817918643" if i < n - 1 else None),
        ]
        if b["type"] in EDITABLE_BLOCK_TYPES:
            row.append(InlineKeyboardButton(text="✏️", callback_data=f"blk_edit_{i}"))
        rows.append(row)
    rows.append([back_button(lang)])
    return InlineKeyboardMarkup(inline_keyboard=rows)
