"""
Клиент внешнего сервиса проверки подписок (общий чекер на Railway, используется
несколькими ботами). Контракт: is_subscribed(user_id, channel, username=None) -> bool.

Настройки берутся из config.py (CHECKER_URL, CHECKER_API_KEY, BOT_NAME),
которые в свою очередь читаются из переменных окружения — см. .env.example.
"""

import aiohttp

from config import CHECKER_URL, CHECKER_API_KEY, BOT_NAME, logger

_TIMEOUT = aiohttp.ClientTimeout(total=10)


def _headers() -> dict:
    return {"X-API-Key": CHECKER_API_KEY or ""}


async def is_subscribed(user_id: int, channel: str, username: str | None = None) -> bool:
    """Проверка подписки на один канал через внешний сервис."""
    if not CHECKER_URL:
        logger.warning("CHECKER_URL не задан — проверка подписки невозможна, доступ заблокирован")
        return False
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{CHECKER_URL}/check",
                params={
                    "user_id": user_id,
                    "channel": channel,
                    "bot_name": BOT_NAME,
                    "username": username or "",
                },
                headers=_headers(),
                timeout=_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    logger.warning(
                        "checker /check: HTTP %s для user_id=%s channel=%s", resp.status, user_id, channel
                    )
                    return False
                data = await resp.json()
                return bool(data.get("subscribed", False))
    except Exception:
        logger.warning("checker /check: сбой запроса для user_id=%s channel=%s", user_id, channel, exc_info=True)
        return False


async def is_subscribed_to_all(user_id: int, channels: list[str], username: str | None = None) -> bool:
    """Проверка подписки сразу на несколько каналов одним запросом."""
    if not channels:
        return True
    if not CHECKER_URL:
        logger.warning("CHECKER_URL не задан — проверка подписки невозможна, доступ заблокирован")
        return False
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{CHECKER_URL}/check_many",
                params={
                    "user_id": user_id,
                    "channels": ",".join(channels),
                    "bot_name": BOT_NAME,
                    "username": username or "",
                },
                headers=_headers(),
                timeout=_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    logger.warning(
                        "checker /check_many: HTTP %s для user_id=%s channels=%s", resp.status, user_id, channels
                    )
                    return False
                data = await resp.json()
                return bool(data.get("all_subscribed", False))
    except Exception:
        logger.warning(
            "checker /check_many: сбой запроса для user_id=%s channels=%s", user_id, channels, exc_info=True
        )
        return False
