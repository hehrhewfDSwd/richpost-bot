"""
Единая точка управления временными («pending_*» / «prem_*») полями FSM-состояния.

Раньше в разных хендлерах повторялся один и тот же паттерн:
    await state.update_data(pending_text=None, pending_html=None, ...)
с разными наборами полей в каждом месте — легко было забыть какое-то поле
и получить "утечку" старых данных в следующий блок. Теперь список полей
описан один раз, а очистка делается через clear_pending()/clear_premium().

Это же используется для реализации двух разных политик после того как блок
сохранён в data["blocks"] (см. blocks.EDITABLE_BLOCK_TYPES):

  • "удаление"  — на следующем этапе pending_*-поля полностью стираются
                  (clear_pending()); так ведут себя одноразовые блоки
                  (фото, видео, коллаж, слайдшоу, разделитель, формула,
                  аудио, raw_html) — их нельзя открыть заново для правки,
                  только удалить целиком через менеджер блоков.

  • "изменение" — при входе в режим редактирования существующего блока
                  (editable-типы: текст, цитата, заголовок, список, таблица)
                  соответствующие pending_*-поля не удаляются, а
                  ПЕРЕЗАПИСЫВАЮТСЯ значением редактируемого блока
                  (см. seed_pending_for_edit); по кнопке подтверждения блок
                  в data["blocks"] заменяется на месте (replace_or_append),
                  а не дублируется новым элементом списка.
"""

from aiogram.fsm.context import FSMContext

# Все временные поля, которые хендлеры блоков используют как "черновик"
# перед тем как оформить готовый блок и положить его в data["blocks"].
PENDING_FIELDS = (
    "pending_text", "pending_html",
    "pending_quote", "pending_quote_html",
    "heading_level", "list_ordered",
    "pending_photo_url", "pending_photo_spoiler",
    "pending_audio_url", "pending_caption_for",
    "pending_table_style",
    "editing_block_index",  # индекс блока, который сейчас редактируется (или None)
)

# Все временные поля композера премиум-эмодзи.
PREMIUM_FIELDS = (
    "prem_target_block", "prem_heading_level",
    "prem_pack_items", "prem_pack_name", "prem_page",
    "prem_compose_text", "prem_compose_html", "prem_insert_text",
    "prem_resume_state", "prem_message_id", "prem_chat_id",
    "prem_parts", "prem_cursor", "prem_mode",
    "prem_placeholder_map", "prem_active_placeholder",
)


async def clear_pending(state: FSMContext, *fields: str) -> None:
    """Удаляет («удаление») черновик блока. Без аргументов — чистит все pending-поля."""
    keys = fields or PENDING_FIELDS
    await state.update_data(**{k: None for k in keys})


async def clear_premium(state: FSMContext) -> None:
    """Удаляет черновик композера премиум-эмодзи целиком."""
    await state.update_data(**{k: None for k in PREMIUM_FIELDS})


async def seed_pending_for_edit(state: FSMContext, block: dict, index: int) -> None:
    """
    "Изменение": переносит содержимое существующего блока обратно в
    pending_*-поля, чтобы обычный сценарий ввода (start_text/start_quote/...)
    отработал как редактирование, а не как создание нового блока.
    editing_block_index запоминает, какой блок в data["blocks"] заменить
    при сохранении вместо добавления нового.
    """
    btype = block["type"]
    data: dict = {"editing_block_index": index}

    if btype == "text":
        data["pending_text"] = block.get("content")
        data["pending_html"] = block.get("html", block.get("content"))
    elif btype == "quote":
        data["pending_quote"] = block.get("text")
        data["pending_quote_html"] = block.get("html", block.get("text"))
    elif btype == "heading":
        data["heading_level"] = block.get("level", 1)
    elif btype == "list":
        data["list_ordered"] = block.get("ordered", False)
    elif btype == "table":
        data["pending_table_style"] = block.get("table_style", "plain")

    await state.update_data(**data)


def replace_or_append_block(blocks: list, new_block: dict, editing_index: int | None) -> list:
    """
    Если editing_index указывает на существующий блок — заменяет его на месте
    ("изменение"), сохраняя позицию и стиль, если новый блок его не задаёт.
    Иначе — добавляет новый блок в конец списка, как раньше.
    """
    if editing_index is not None and 0 <= editing_index < len(blocks):
        if "style" not in new_block and "style" in blocks[editing_index]:
            new_block["style"] = blocks[editing_index]["style"]
        blocks[editing_index] = new_block
    else:
        blocks.append(new_block)
    return blocks
