from aiogram.fsm.state import State, StatesGroup


class PostStates(StatesGroup):
    building        = State()
    formatting      = State()
    quote_text      = State()
    quote_author    = State()
    collage_collect = State()
    slide_collect   = State()
    preview         = State()
    channel         = State()
    settings_channel_input = State()  # ввод канала по умолчанию в настройках
    # новые блоки
    table_input     = State()   # ввод таблицы
    list_input      = State()   # ввод списка
    details_title   = State()   # заголовок деталей
    details_building = State()  # сборка содержимого блока «Детали» (текст/фото/таблица...)
    formula_input   = State()   # ввод формулы
    heading_input   = State()   # ввод заголовка
    photo_style     = State()   # спойлер для фото
    awaiting_caption = State()  # подпись к фото/аудио
    audio_upload    = State()   # ждём аудиофайл/голосовое
    block_style     = State()   # стиль для любого блока
    table_style_sel = State()   # выбор стиля таблицы
    html_import     = State()   # ждём готовый HTML-файл/код после /post
    prem_pack_wait  = State()   # ждём ссылку на пак премиум-эмодзи
    prem_compose    = State()   # составляем текст с премиум-эмодзи
