"""
Импортируя этот пакет, main.py регистрирует все @dp.message/@dp.callback_query
хендлеры (они регистрируются как side-effect импорта модуля, как и в
оригинальном однофайловом боте).

Порядок важен: premium.py не импортирует builder.py на уровне модуля (только
внутри функций done_premium_emoji/cancel_premium_emoji — см. комментарий там),
поэтому его можно грузить первым без цикла.
"""

from handlers import kb_library  # noqa: F401  (подключение клавиатуры и сбор эмодзи; первым, чтобы /start kb_… не ушёл в обычный /start)
from handlers import premium   # noqa: F401  (регистрирует хендлеры композера эмодзи)
from handlers import builder   # noqa: F401  (регистрирует хендлеры блоков поста)
from handlers import start     # noqa: F401
from handlers import settings  # noqa: F401
from handlers import history   # noqa: F401
from handlers import preview   # noqa: F401
from handlers import misc      # noqa: F401
from handlers import inline    # noqa: F401  (инлайн-режим: rich-посты из клавиатуры и текста)
from handlers import business  # noqa: F401  (режим Business: отправка без «via»)
from handlers import errors    # noqa: F401  (глобальный обработчик ошибок, отчёты админу)
