"""
API для Telegram Mini App (веб-редактор постов).

Модуль не импортирует bot.py напрямую (чтобы не было циклического импорта) —
все нужные функции/объекты передаются в build_app(ctx) снаружи, из bot.py,
после того как они там уже определены.

Авторизация: каждый запрос от Mini App несёт initData (подписанную строку от
Telegram), которую мы проверяем по алгоритму из документации Telegram —
HMAC-SHA256 с секретом, производным от токена бота. Никаких паролей/сессий —
подписи Telegram достаточно, она содержит user_id и живёт ограниченное время.
"""

import hashlib
import hmac
import json
import logging
import os
import re
import time
from urllib.parse import parse_qsl

from aiohttp import web

from config import MAX_UPLOAD_MB, MEDIA_DIR

logger = logging.getLogger("richpost.webapp")

INIT_DATA_MAX_AGE = 24 * 3600  # сутки — после этого initData считаем протухшей

# Черновики Mini App — держим отдельно от FSM-состояния ботового чата (то, что
# собирается через кнопки в самом Telegram), чтобы веб-редактор и бот не
# перетирали друг друга. Это оперативная память, не переживает рестарт — для
# черновика это приемлемо, а не для истории/постов (те уже в SQLite).
_web_drafts: dict[int, list] = {}


def validate_init_data(init_data: str, bot_token: str) -> dict | None:
    """Проверяет подпись initData от Telegram WebApp. Возвращает распарсенные
    данные (включая dict user) либо None, если подпись неверна/данные протухли."""
    if not init_data:
        return None
    try:
        pairs = parse_qsl(init_data, strict_parsing=True)
    except ValueError:
        return None
    parsed = dict(pairs)
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(computed_hash, received_hash):
        return None

    auth_date = parsed.get("auth_date")
    if auth_date:
        try:
            if time.time() - int(auth_date) > INIT_DATA_MAX_AGE:
                return None
        except ValueError:
            pass

    user = None
    if parsed.get("user"):
        try:
            user = json.loads(parsed["user"])
        except (ValueError, TypeError):
            user = None

    parsed["user"] = user
    return parsed


class AuthError(Exception):
    pass


def build_app(ctx: dict) -> web.Application:
    """
    ctx должен содержать:
      bot_token: str
      bot: aiogram.Bot
      get_lang, blocks_to_html, upload_to_host, compress_image, prepare_audio,
      send_rich_message, check_admin_in_channel, check_subscription,
      db_save_history, db_get_history, db_get_history_item,
      db_pin_history, db_unpin_history, db_delete_history,
      history_limit: int, pin_limit: int,
      webapp_dir: str (путь к статике фронтенда),
      required_channel: str (канал, подписка на который обязательна)
    """
    bot_token = ctx["bot_token"]
    required_channel = ctx["required_channel"]

    async def auth(request: web.Request) -> dict:
        """Достаёт initData из запроса (JSON-тело или заголовок) и проверяет подпись."""
        init_data = request.headers.get("X-Telegram-Init-Data")
        if not init_data and request.can_read_body:
            try:
                body = await request.json()
                init_data = body.get("initData")
            except Exception:
                init_data = None
        parsed = validate_init_data(init_data or "", bot_token)
        if not parsed or not parsed.get("user"):
            raise AuthError()
        return parsed["user"]

    def json_error(message: str, status: int = 400):
        return web.json_response({"ok": False, "error": message}, status=status)

    routes = web.RouteTableDef()

    @web.middleware
    async def error_middleware(request, handler):
        try:
            return await handler(request)
        except AuthError:
            return json_error("unauthorized", 401)
        except web.HTTPException:
            raise
        except Exception:
            logger.exception("webapp_api: необработанная ошибка на %s", request.path)
            return json_error("internal_error", 500)

    # ─── Черновик ────────────────────────────────────────────────────────────

    @routes.post("/api/wa/draft/get")
    async def draft_get(request: web.Request):
        user = await auth(request)
        blocks = _web_drafts.get(user["id"], [])
        lang = ctx["get_lang"](user["id"])
        return web.json_response({"ok": True, "blocks": blocks, "lang": lang})

    @routes.post("/api/wa/draft/save")
    async def draft_save(request: web.Request):
        user = await auth(request)
        body = await request.json()
        blocks = body.get("blocks", [])
        if not isinstance(blocks, list):
            return json_error("blocks must be a list")
        _web_drafts[user["id"]] = blocks
        return web.json_response({"ok": True})

    @routes.post("/api/wa/draft/clear")
    async def draft_clear(request: web.Request):
        user = await auth(request)
        _web_drafts.pop(user["id"], None)
        return web.json_response({"ok": True})

    # ─── Загрузка медиа ──────────────────────────────────────────────────────

    @routes.post("/api/wa/upload")
    async def upload(request: web.Request):
        init_data = request.headers.get("X-Telegram-Init-Data", "")
        parsed = validate_init_data(init_data, bot_token)
        if not parsed or not parsed.get("user"):
            raise AuthError()

        reader = await request.multipart()
        field = await reader.next()
        if field is None or field.name != "file":
            return json_error("no file field")
        filename = field.filename or "file"
        mime = field.headers.get("Content-Type", "application/octet-stream")
        # Читаем кусками и обрываем, как только файл больше лимита, чтобы не забить память
        limit = MAX_UPLOAD_MB * 1024 * 1024
        chunks, size = [], 0
        while True:
            chunk = await field.read_chunk(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                return web.json_response({"ok": False, "error": "too_large", "max_mb": MAX_UPLOAD_MB}, status=413)
            chunks.append(chunk)
        data = b"".join(chunks)

        if mime.startswith("image/"):
            try:
                data = ctx["compress_image"](data)
                mime = "image/jpeg"
                filename = "photo.jpg"
            except Exception:
                logger.warning("webapp upload: не удалось сжать изображение", exc_info=True)

        if mime.startswith("audio/"):
            # mp3 без Xing-заголовка даёт неверную длительность в Telegram — нормализуем
            try:
                prepared = await ctx["prepare_audio"](data)
                if prepared:
                    data, filename, mime = prepared
            except Exception:
                logger.warning("webapp upload: не удалось обработать аудио", exc_info=True)

        url = await ctx["upload_to_host"](data, filename, mime)
        if not url:
            return json_error("upload_failed", 502)
        kind = "photo" if mime.startswith("image/") else ("video" if mime.startswith("video/") else "audio")
        return web.json_response({"ok": True, "url": url, "type": kind})

    # ─── Отправка ────────────────────────────────────────────────────────────

    @routes.post("/api/wa/send")
    async def send(request: web.Request):
        user = await auth(request)
        body = await request.json()
        blocks = body.get("blocks", [])
        target = body.get("target")  # "dm" | "channel"
        channel = (body.get("channel") or "").strip()
        lang = ctx["get_lang"](user["id"])

        if not await ctx["check_subscription"](ctx["bot"], user["id"], required_channel, user.get("username")):
            return json_error("not_subscribed", 403)
        if not blocks:
            return json_error("empty_post")

        html = ctx["blocks_to_html"](blocks)

        class _Author:
            id = user["id"]
            username = user.get("username")

        if target == "channel":
            if not channel:
                return json_error("channel_required")
            is_admin = await ctx["check_admin_in_channel"](ctx["bot"], user["id"], channel)
            if not is_admin:
                return json_error("not_channel_admin", 403)
            ok, err, message_id = await ctx["send_rich_message"](channel, html, author=_Author(), lang=lang)
            sent_chat_id = channel
        else:
            ok, err, message_id = await ctx["send_rich_message"](user["id"], html, author=_Author(), lang=lang)
            sent_chat_id = user["id"]

        if ok:
            await ctx["db_save_history"](user["id"], blocks, html, chat_id=sent_chat_id, message_id=message_id)
            _web_drafts.pop(user["id"], None)
            return web.json_response({"ok": True})
        return json_error(err or "send_failed", 502)

    # ─── История ─────────────────────────────────────────────────────────────

    @routes.post("/api/wa/history/list")
    async def history_list(request: web.Request):
        user = await auth(request)
        items = await ctx["db_get_history"](user["id"])
        return web.json_response({
            "ok": True, "items": items,
            "history_limit": ctx["history_limit"], "pin_limit": ctx["pin_limit"],
        })

    @routes.post("/api/wa/history/action")
    async def history_action(request: web.Request):
        user = await auth(request)
        body = await request.json()
        post_id = body.get("id")
        action = body.get("action")
        if not isinstance(post_id, int) or action not in ("pin", "unpin", "delete"):
            return json_error("bad_request")

        if action == "pin":
            ok = await ctx["db_pin_history"](user["id"], post_id)
            if not ok:
                return json_error("pin_limit_reached")
        elif action == "unpin":
            await ctx["db_unpin_history"](user["id"], post_id)
        else:
            await ctx["db_delete_history"](user["id"], post_id)
        return web.json_response({"ok": True})

    # ─── Кастомные (премиум) эмодзи ──────────────────────────────────────────
    # Позволяет вставить в текст эмодзи из любого публичного пака кастомных
    # эмодзи по ссылке t.me/addemoji/<name> — так же, как их можно вставлять
    # прямо с клавиатуры Telegram внутри самого бота.

    def _parse_pack_name(raw: str) -> str:
        raw = raw.strip()
        for prefix in ("https://t.me/addemoji/", "http://t.me/addemoji/", "t.me/addemoji/",
                       "https://telegram.me/addemoji/", "@"):
            if raw.startswith(prefix):
                raw = raw[len(prefix):]
                break
        return raw.split("?")[0].strip("/")

    _emoji_pack_cache: dict[str, list] = {}
    _emoji_file_cache: dict[str, tuple[bytes, str]] = {}  # file_id -> (data, content_type)
    _emoji_resolve_cache: dict[str, str | None] = {}  # custom_emoji_id -> thumb_file_id | None

    @routes.post("/api/wa/emoji_pack")
    async def emoji_pack(request: web.Request):
        await auth(request)
        body = await request.json()
        name = _parse_pack_name(body.get("pack", ""))
        if not name:
            return json_error("bad_pack_link")

        if name in _emoji_pack_cache:
            return web.json_response({"ok": True, "items": _emoji_pack_cache[name]})

        try:
            sticker_set = await ctx["bot"].get_sticker_set(name)
        except Exception as e:
            return json_error(f"pack_not_found: {e}", 404)

        if sticker_set.sticker_type != "custom_emoji":
            return json_error("not_an_emoji_pack")

        items = []
        for sticker in sticker_set.stickers:
            if not sticker.custom_emoji_id:
                continue
            thumb_file_id = sticker.thumbnail.file_id if sticker.thumbnail else sticker.file_id
            items.append({
                "id": sticker.custom_emoji_id,
                "emoji": sticker.emoji or "🙂",
                "thumb_file_id": thumb_file_id,
            })
        _emoji_pack_cache[name] = items
        return web.json_response({"ok": True, "items": items, "title": sticker_set.title})

    @routes.post("/api/wa/emoji_resolve")
    async def emoji_resolve(request: web.Request):
        """
        Резолвит произвольные custom_emoji_id в превью-картинки — не нужно
        помнить, из какого пака был эмодзи (используется при гидратации
        черновика/поста из истории, где сохранён только сам emoji-id).
        """
        await auth(request)
        body = await request.json()
        ids = body.get("ids", [])
        if not isinstance(ids, list) or not ids:
            return json_error("bad_request")
        ids = [str(i) for i in ids][:200]  # разумный потолок за один запрос

        uncached = [i for i in ids if i not in _emoji_resolve_cache]
        if uncached:
            try:
                stickers = await ctx["bot"].get_custom_emoji_stickers(uncached)
            except Exception:
                logger.warning("emoji_resolve: get_custom_emoji_stickers упал", exc_info=True)
                stickers = []
            found_ids = set()
            for sticker in stickers:
                if not sticker.custom_emoji_id:
                    continue
                thumb_file_id = sticker.thumbnail.file_id if sticker.thumbnail else sticker.file_id
                _emoji_resolve_cache[sticker.custom_emoji_id] = thumb_file_id
                found_ids.add(sticker.custom_emoji_id)
            # то, что Telegram не вернул (эмодзи удалён/пак приватный) — помечаем,
            # чтобы не долбить API повторно на каждый запрос
            for i in uncached:
                if i not in found_ids:
                    _emoji_resolve_cache[i] = None

        result = {i: _emoji_resolve_cache.get(i) for i in ids}
        return web.json_response({"ok": True, "thumbs": result})

    @routes.get("/api/wa/emoji_file/{file_id}")
    async def emoji_file(request: web.Request):
        file_id = request.match_info["file_id"]
        if file_id in _emoji_file_cache:
            data, content_type = _emoji_file_cache[file_id]
            return web.Response(body=data, content_type=content_type)
        try:
            file = await ctx["bot"].get_file(file_id)
            buf = await ctx["bot"].download_file(file.file_path)
            data = buf.read()
        except Exception:
            logger.warning("emoji_file: не удалось скачать %s", file_id, exc_info=True)
            return web.Response(status=404)
        ext = (file.file_path or "").rsplit(".", 1)[-1].lower()
        content_type = {"webp": "image/webp", "png": "image/png", "jpg": "image/jpeg",
                        "jpeg": "image/jpeg", "webm": "video/webm"}.get(ext, "image/webp")
        if len(_emoji_file_cache) > 500:
            _emoji_file_cache.clear()
        _emoji_file_cache[file_id] = (data, content_type)
        return web.Response(body=data, content_type=content_type)

    # ─── Статика фронтенда ───────────────────────────────────────────────────

    # Файлы, которые бот сам захостил (см. media._try_selfhost). FileResponse умеет Range,
    # поэтому Telegram и плееры спокойно качают и перематывают.
    media_re = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{2,5}$")

    @routes.get("/media/{name}")
    async def media_file(request: web.Request):
        name = request.match_info["name"]
        path = os.path.join(MEDIA_DIR, name)
        if not media_re.match(name) or not os.path.isfile(path):
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})

    app = web.Application(middlewares=[error_middleware])
    app.add_routes(routes)
    app.router.add_static("/static/", path=ctx["webapp_dir"], name="webapp_static", show_index=False)

    async def index(request: web.Request):
        return web.FileResponse(f"{ctx['webapp_dir']}/index.html")

    async def landing(request: web.Request):
        return web.FileResponse(f"{ctx['webapp_dir']}/landing.html")

    # Главная — лендинг со скачиванием клавиатуры; Mini App-редактор живёт на /editor.
    # /app оставлен как алиас для старых ссылок и настроек WEBAPP_URL.
    app.router.add_get("/", landing)
    app.router.add_get("/editor", index)
    app.router.add_get("/editor/", index)
    app.router.add_get("/app", index)
    app.router.add_get("/app/", index)

    return app
