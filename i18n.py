"""
Мини-i18n: t() выбирает строку на нужном языке, плюс in-memory кэши настроек
пользователя (язык / канал по умолчанию / стиль по умолчанию), которые
прогружаются из БД при старте (см. db.db_load_langs) и обновляются вместе с БД.
"""

user_langs: dict[int, str] = {}
user_default_channels: dict[int, str] = {}   # None/"" = не задан
user_default_styles: dict[int, str] = {}     # "none" по умолчанию


def t(lang: str, ru: str, en: str) -> str:
    """Возвращает текст на нужном языке. lang: 'ru' | 'en'."""
    return en if lang == "en" else ru


def get_lang(user_id: int) -> str:
    return user_langs.get(user_id, "ru")


def get_default_channel(user_id: int) -> str | None:
    return user_default_channels.get(user_id) or None


def get_default_style(user_id: int) -> str:
    return user_default_styles.get(user_id, "none")
