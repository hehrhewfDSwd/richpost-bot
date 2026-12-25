"""
Конфигурация Rich Post Bot: переменные окружения, константы, логирование.
Единая точка правды для всех настроек — остальные модули импортируют отсюда
и не читают os.environ напрямую (кроме этого файла).
"""

import logging
import os
import sys

from dotenv import load_dotenv

load_dotenv()

# Railway/Docker может буферизовать stdout, если он не TTY — тогда логи
# долетают с опозданием или теряются. Форсируем unbuffered режим.
sys.stdout.reconfigure(line_buffering=True)

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("richpost")
logger.setLevel(logging.INFO)  # свои сообщения (ошибки + публикации постов) видны

posts_logger = logging.getLogger("richpost.posts")
posts_logger.setLevel(logging.INFO)

# ─── Токены / доступы ──────────────────────────────────────────────────────
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError(
        "BOT_TOKEN не задан. Локально: положи его в .env (см. .env.example). "
        "На Railway: Project → Variables → BOT_TOKEN."
    )

REQUIRED_CHANNEL = "@infoaboutqq"
SUPPORT_USERNAME = "@Luvkryacan"

# DB_PATH можно переопределить переменной окружения и указать на примонтированный
# Railway Volume (например /data/bot_users.db), иначе на каждом редеплое база
# создаётся с нуля заново — история постов и настройки пользователей теряются.
DB_PATH = os.getenv("DB_PATH", "bot_users.db")
_db_dir = os.path.dirname(DB_PATH)
if _db_dir:
    os.makedirs(_db_dir, exist_ok=True)

REDIS_URL = os.getenv("REDIS_URL")

# ─── Внешний сервис проверки подписок ──────────────────────────────────────
# Общий чекер (Railway), которым пользуются несколько ботов. У каждого бота —
# свой BOT_NAME (виден владельцу в логах чекера), но один общий CHECKER_API_KEY.
CHECKER_URL = os.getenv("CHECKER_URL", "").rstrip("/")
CHECKER_API_KEY = os.getenv("CHECKER_API_KEY")
BOT_NAME = os.getenv("BOT_NAME", "RichPost")
# Старый бот (второй токен): работает в этом же процессе и на /start только
# сообщает, что проект переехал. Если OLD_BOT_TOKEN не задан — не запускается.
OLD_BOT_TOKEN = os.getenv("OLD_BOT_TOKEN", "").strip()
NEW_BOT_USERNAME = os.getenv("NEW_BOT_USERNAME", "@richpostapp").strip()

# Публичный URL Mini App (веб-редактора) — задаётся переменной окружения,
# обычно https://<railway-домен>/app. Если не задан, кнопка в меню не показывается.
_webapp_raw = os.getenv("WEBAPP_URL")
# Главная страница сайта — лендинг, а Mini App-редактор живёт на /editor.
# Если в WEBAPP_URL указан только корень сайта, кнопки бота всё равно ведут в редактор.
WEBAPP_URL = (_webapp_raw.rstrip("/") + "/editor") if _webapp_raw and _webapp_raw.count("/") <= 2 + (1 if _webapp_raw.endswith("/") else 0) else _webapp_raw
IMGBB_API_KEY = os.getenv("IMGBB_API_KEY")
PORT = os.getenv("PORT")

# ─── Админы: им в лс приходят баги и логи (см. error_reporting.py) ─────────
# Telegram ID через запятую, например ADMIN_IDS=123456789,987654321.
# Каждый админ должен хотя бы раз нажать /start у бота, иначе Telegram не даст писать первым.
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()]

# ─── Собственный файлхостинг (основной способ, сторонние хосты резервные) ───
# PUBLIC_URL: публичный адрес сервиса на Railway, например https://post-production.up.railway.app
# Если не задан, берём из WEBAPP_URL, отрезая /app на конце.
PUBLIC_URL = (os.getenv("PUBLIC_URL") or (WEBAPP_URL or "").rstrip("/").removesuffix("/app").removesuffix("/editor")).rstrip("/")
# Куда складывать файлы. Лучше путь внутри Railway Volume, иначе файлы пропадут при редеплое.
MEDIA_DIR = os.getenv("MEDIA_DIR") or os.path.join(os.path.dirname(DB_PATH) or ".", "media")
MEDIA_TTL_DAYS = int(os.getenv("MEDIA_TTL_DAYS", "30"))
# Максимальный размер файла, который принимает Mini App (в боте жёсткий лимит Telegram 20 МБ).
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "100"))
# Через сколько минут после успешной отправки поста удалять его файлы с нашего сервера.
# -1 = не удалять (до очистки по MEDIA_TTL_DAYS), 0 = сразу. См. media.schedule_delete_after_send.
MEDIA_DELETE_AFTER_SEND_MIN = int(os.getenv("MEDIA_DELETE_AFTER_SEND_MIN", "-1"))
# Аккаунт catbox (userhash) лечит ответ "Invalid uploader" для анонимных загрузок.
CATBOX_USERHASH = os.getenv("CATBOX_USERHASH", "").strip()

# ─── Ссылки ──────────────────────────────────────────────────────────────
SUPPORT_URL = "https://t.me/qqmyprofilebot?start=question"
TERMS_URL = "https://telegra.ph/POLZOVATELSKOE-SOGLASHENIE-07-19-69"
PRIVACY_URL = "https://telegra.ph/POLITIKA-KONFIDENCIALNOSTI-07-19-38"

# ─── История постов ────────────────────────────────────────────────────────
# До HISTORY_LIMIT последних (незакреплённых) постов на пользователя — старые
# автоматически вытесняются новыми. Плюс до PIN_LIMIT закреплённых постов,
# которые в вытеснении не участвуют.
HISTORY_LIMIT = 7
PIN_LIMIT = 5

MAX_HTML_IMPORT_SIZE = 200_000  # защита от слишком больших файлов при /post

# ─── Дневные лимиты на загрузку фото/аудио (см. db.db_get_daily_upload_count) ─
PHOTO_DAILY_LIMIT = int(os.getenv("PHOTO_DAILY_LIMIT", "10"))
AUDIO_DAILY_LIMIT = int(os.getenv("AUDIO_DAILY_LIMIT", "5"))

# ─── Антифлуд (см. middleware.ThrottlingMiddleware) ────────────────────────
# Минимальный интервал между действиями (сообщение/клик) одного пользователя.
THROTTLE_RATE_LIMIT_SECONDS = float(os.getenv("THROTTLE_RATE_LIMIT_SECONDS", "0.7"))

# ─── Premium emoji: иконки для сервисных кнопок композера ─────────────────
ICON_ARROW_RIGHT = "5255835489675519149"
ICON_ARROW_LEFT = "5256247952564825322"
ICON_WORD_LEFT = "5255703720078879038"
ICON_WORD_RIGHT = "5253767677670862169"
ICON_CHANGE_PACK = "5429392940558460881"
ICON_CANCEL = "5431838323138112224"
ICON_DONE = "5431433548240267870"
ICON_INFO = "5258503720928288433"
ICON_USE_TEMPLATE = "5258215850745275216"
