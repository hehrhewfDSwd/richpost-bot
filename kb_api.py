"""
API для Android-клавиатуры RichPost.

Что здесь есть:
  POST /api/kb/draft        клавиатура отправляет черновик (текст + разметка), сервер
                            собирает Rich HTML и возвращает короткий код. Дальше клавиатура
                            вставляет в Telegram «@richpostapp <код>», и инлайн-режим бота
                            (handlers/inline.py) отдаёт этот пост как результат.
  POST /api/kb/emoji_pack   пак премиум-эмодзи по ссылке t.me/addemoji/... (без initData,
                            у клавиатуры нет Mini App-авторизации).
  POST /api/kb/emoji_info   id премиум-эмодзи -> превью (для буфера обмена и черновика).
  GET  /api/kb/emoji_thumb/{file_id}   превью эмодзи.
  GET  /api/kb/version      версия и хэш APK для проверки обновлений и страницы сайта.
  GET  /download/richpost-keyboard.apk  сам файл.
  GET  /keyboard            короткая ссылка: ведёт на блок скачивания на главной (/#download).

Черновики живут в памяти 15 минут: этого хватает, чтобы вставить код и выбрать результат.
Все публичные ручки ограничены по частоте на IP.
"""

import hashlib
import html as html_lib
import json
import os
import re
import secrets
import time
from collections import defaultdict, deque

from aiohttp import web

from config import logger
import kb_bots
import kb_library

DRAFT_TTL_SECONDS = 15 * 60
DRAFT_MAX_STORED = 3000
DRAFT_MAX_CHARS = 10000
DRAFT_MAX_MARKS = 3000

_drafts: dict[str, tuple[float, dict]] = {}
_hits: dict[str, deque] = defaultdict(deque)

DRAFT_CODE_RE = re.compile(r"^[0-9a-f]{10}$")
URL_RE = re.compile(r"^(https?://|tg://|mailto:)[^\s\"<>]+$", re.IGNORECASE)

TAGS = {"b": "b", "i": "i", "u": "u", "s": "s", "sp": "tg-spoiler", "c": "code"}


# ─── Сборка Rich HTML из черновика ───────────────────────────────────────────

def _len16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _slice16(s: str, start: int, end: int) -> str:
    raw = s.encode("utf-16-le")
    return raw[start * 2:end * 2].decode("utf-16-le", errors="replace")


def _open_tag(mark: dict) -> str:
    k = mark["k"]
    if k == "a":
        return f'<a href="{html_lib.escape(mark["v"], quote=True)}">'
    if k == "e":
        return f'<tg-emoji emoji-id="{html_lib.escape(mark["v"], quote=True)}">'
    return f"<{TAGS[k]}>"


def _close_tag(mark: dict) -> str:
    k = mark["k"]
    if k == "a":
        return "</a>"
    if k == "e":
        return "</tg-emoji>"
    return f"</{TAGS[k]}>"


def _inline_html(line: str, line_start: int, skip: int, marks: list[dict]) -> str:
    """Одна строка с разметкой -> HTML. Смещения marks заданы в UTF-16 от начала всего текста."""
    content_start = line_start + skip
    content = _slice16(line, skip, _len16(line))
    content_end = content_start + _len16(content)

    local = []
    for idx, m in enumerate(marks):
        s, e = max(m["s"], content_start), min(m["e"], content_end)
        if e > s:
            local.append({"k": m["k"], "v": m.get("v", ""), "s": s - content_start, "e": e - content_start, "idx": idx})
    if not local:
        return html_lib.escape(content)

    # граничные точки сегментов
    total = _len16(content)
    points = sorted({0, total, *[m["s"] for m in local], *[m["e"] for m in local]})
    out: list[str] = []
    stack: list[dict] = []
    for a, b in zip(points, points[1:]):
        if b <= a:
            continue
        active = [m for m in local if m["s"] <= a and m["e"] >= b]
        active.sort(key=lambda m: (m["s"], 1 if m["k"] == "e" else 0, m["idx"]))
        keep = 0
        while keep < len(stack) and stack[keep] in active:
            keep += 1
        for m in reversed(stack[keep:]):
            out.append(_close_tag(m))
        stack = stack[:keep]
        for m in active:
            if m not in stack:
                out.append(_open_tag(m))
                stack.append(m)
        out.append(html_lib.escape(_slice16(content, a, b)))
    for m in reversed(stack):
        out.append(_close_tag(m))
    return "".join(out)


_HEAD_RE = re.compile(r"^(#{1,3}) ")
_BULLET_RE = re.compile(r"^(- |• |\* )")
_ORDERED_RE = re.compile(r"^\d{1,3}[.)] ")
_HR_RE = re.compile(r"^(-{3,}|\*{3,}|_{3,})$")


def build_html(text: str, marks: list[dict]) -> str:
    """
    Строки текста -> блоки Rich HTML.
      «# », «## », «### »  заголовки
      «> »                 цитата
      «- », «• », «1. »    списки
      «---»                разделитель
      остальное            абзацы (пустая строка разделяет абзацы)
    """
    lines = text.replace("\r\n", "\n").split("\n")
    offsets, pos = [], 0
    for ln in lines:
        offsets.append(pos)
        pos += _len16(ln) + 1

    blocks: list[str] = []
    para: list[str] = []
    quote: list[str] = []
    items: list[str] = []
    list_tag = ""

    def flush():
        nonlocal para, quote, items, list_tag
        if para:
            blocks.append("<p>" + "<br>".join(para) + "</p>")
        if quote:
            blocks.append("<blockquote>" + "<br>".join(quote) + "</blockquote>")
        if items:
            blocks.append(f"<{list_tag}>" + "".join(f"<li>{i}</li>" for i in items) + f"</{list_tag}>")
        para, quote, items, list_tag = [], [], [], ""

    for ln, off in zip(lines, offsets):
        if not ln.strip():
            flush()
            continue
        if _HR_RE.match(ln.strip()):
            flush()
            blocks.append("<hr/>")
            continue
        m = _HEAD_RE.match(ln)
        if m:
            flush()
            level = len(m.group(1))
            blocks.append(f"<h{level}>{_inline_html(ln, off, len(m.group(0)), marks)}</h{level}>")
            continue
        if ln.startswith("> "):
            if para or items:
                flush()
            quote.append(_inline_html(ln, off, 2, marks))
            continue
        m = _BULLET_RE.match(ln)
        if m:
            if para or quote or list_tag == "ol":
                flush()
            list_tag = "ul"
            items.append(_inline_html(ln, off, len(m.group(0)), marks))
            continue
        m = _ORDERED_RE.match(ln)
        if m:
            if para or quote or list_tag == "ul":
                flush()
            list_tag = "ol"
            items.append(_inline_html(ln, off, len(m.group(0)), marks))
            continue
        if quote or items:
            flush()
        para.append(_inline_html(ln, off, 0, marks))
    flush()
    return "".join(blocks)


def _clean_marks(raw) -> list[dict]:
    marks: list[dict] = []
    if not isinstance(raw, list):
        return marks
    for m in raw[:DRAFT_MAX_MARKS]:
        if not isinstance(m, dict):
            continue
        k = m.get("k")
        try:
            s, e = int(m.get("s")), int(m.get("e"))
        except (TypeError, ValueError):
            continue
        v = str(m.get("v") or "")
        if e <= s or s < 0:
            continue
        if k in TAGS:
            marks.append({"k": k, "s": s, "e": e})
        elif k == "a" and URL_RE.match(v):
            marks.append({"k": "a", "s": s, "e": e, "v": v})
        elif k == "e" and v.isdigit() and len(v) <= 24:
            marks.append({"k": "e", "s": s, "e": e, "v": v})
    return marks


# ─── Хранилище черновиков ────────────────────────────────────────────────────

def _purge() -> None:
    now = time.time()
    for code in [c for c, (exp, _) in _drafts.items() if exp < now]:
        _drafts.pop(code, None)
    if len(_drafts) > DRAFT_MAX_STORED:
        for code in sorted(_drafts, key=lambda c: _drafts[c][0])[: len(_drafts) - DRAFT_MAX_STORED]:
            _drafts.pop(code, None)


def store_draft(html: str, title: str) -> str:
    _purge()
    code = secrets.token_hex(5)
    _drafts[code] = (time.time() + DRAFT_TTL_SECONDS, {"html": html, "title": title})
    return code


def get_draft(code: str) -> dict | None:
    item = _drafts.get(code)
    if not item or item[0] < time.time():
        _drafts.pop(code, None)
        return None
    return item[1]


# ─── APK ─────────────────────────────────────────────────────────────────────

_apk_info_cache: dict = {}


def apk_info(webapp_dir: str) -> dict | None:
    dl = os.path.join(webapp_dir, "downloads")
    apk = os.path.join(dl, "richpost-keyboard.apk")
    if not os.path.isfile(apk):
        return None
    mtime = os.path.getmtime(apk)
    if _apk_info_cache.get("mtime") == mtime:
        return _apk_info_cache["info"]
    h = hashlib.sha256()
    with open(apk, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    meta = {}
    try:
        with open(os.path.join(dl, "version.json"), encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        pass
    info = {
        "version_name": meta.get("versionName", "1.0.0"),
        "version_code": meta.get("versionCode", 1),
        "notes": meta.get("notes", ""),
        "min_android": meta.get("minAndroid", "7.0"),
        "size": os.path.getsize(apk),
        "sha256": h.hexdigest(),
        "url": "/download/richpost-keyboard.apk",
    }
    _apk_info_cache.update(mtime=mtime, info=info)
    return info


# ─── Роуты ───────────────────────────────────────────────────────────────────

def register(app: web.Application, ctx: dict) -> None:
    bot = ctx["bot"]
    webapp_dir = ctx["webapp_dir"]

    def client_ip(request: web.Request) -> str:
        fwd = request.headers.get("X-Forwarded-For", "")
        return (fwd.split(",")[0].strip() or request.remote or "?")

    def limited(request: web.Request, bucket: str, limit: int, per: int = 60) -> bool:
        key = f"{bucket}:{client_ip(request)}"
        now = time.time()
        q = _hits[key]
        while q and q[0] < now - per:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
        if len(_hits) > 5000:
            _hits.clear()
        return False

    def err(message: str, status: int = 400):
        return web.json_response({"ok": False, "error": message}, status=status)

    @web.middleware
    async def kb_errors(request, handler):
        if not request.path.startswith("/api/kb/"):
            return await handler(request)
        try:
            return await handler(request)
        except web.HTTPException:
            raise
        except Exception:
            logger.exception("kb_api: необработанная ошибка на %s", request.path)
            return err("internal_error", 500)

    app.middlewares.append(kb_errors)

    async def draft(request: web.Request):
        if limited(request, "draft", 40):
            return err("too_many_requests", 429)
        try:
            body = await request.json()
        except Exception:
            return err("bad_json")
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            return err("empty_text")
        if len(text) > DRAFT_MAX_CHARS:
            return err("text_too_long")
        html = build_html(text, _clean_marks(body.get("marks")))
        if not html:
            return err("empty_text")
        first = re.sub(r"^(#{1,3} |> |- |• |\* |\d{1,3}[.)] )", "", text.strip().split("\n")[0]).strip()
        title = (first[:60] or "Rich-пост")
        code = store_draft(html, title)
        return web.json_response({"ok": True, "code": code, "ttl": DRAFT_TTL_SECONDS})

    def parse_pack(raw: str) -> str:
        raw = (raw or "").strip()
        for prefix in ("https://t.me/addemoji/", "http://t.me/addemoji/", "t.me/addemoji/",
                       "https://telegram.me/addemoji/", "@"):
            if raw.startswith(prefix):
                raw = raw[len(prefix):]
                break
        raw = raw.split("?")[0].strip("/")
        return raw if re.fullmatch(r"[A-Za-z0-9_]{3,64}", raw) else ""

    pack_cache: dict[str, dict] = {}
    emoji_info_cache: dict[str, dict] = {}
    thumb_cache: dict[str, tuple[bytes, str]] = {}

    async def emoji_pack(request: web.Request):
        if limited(request, "pack", 20):
            return err("too_many_requests", 429)
        try:
            body = await request.json()
        except Exception:
            return err("bad_json")
        name = parse_pack(body.get("pack", ""))
        if not name:
            return err("bad_pack_link")
        if name in pack_cache:
            return web.json_response({"ok": True, **pack_cache[name]})
        try:
            sticker_set = await bot.get_sticker_set(name)
        except Exception:
            return err("pack_not_found", 404)
        if sticker_set.sticker_type != "custom_emoji":
            return err("not_an_emoji_pack")
        items = []
        for st in sticker_set.stickers:
            if not st.custom_emoji_id:
                continue
            items.append({
                "id": st.custom_emoji_id,
                "emoji": st.emoji or "🙂",
                "thumb": st.thumbnail.file_id if st.thumbnail else st.file_id,
            })
        data = {"name": name, "title": sticker_set.title, "items": items}
        if len(pack_cache) > 300:
            pack_cache.clear()
        pack_cache[name] = data
        return web.json_response({"ok": True, **data})

    async def emoji_thumb(request: web.Request):
        if limited(request, "thumb", 400):
            return web.Response(status=429)
        file_id = request.match_info["file_id"]
        if not re.fullmatch(r"[A-Za-z0-9_\-]{10,200}", file_id):
            return web.Response(status=404)
        if file_id not in thumb_cache:
            try:
                f = await bot.get_file(file_id)
                buf = await bot.download_file(f.file_path)
                data = buf.read()
            except Exception:
                return web.Response(status=404)
            ext = (f.file_path or "").rsplit(".", 1)[-1].lower()
            ctype = {"webp": "image/webp", "png": "image/png", "jpg": "image/jpeg"}.get(ext, "image/webp")
            if len(thumb_cache) > 1500:
                thumb_cache.clear()
            thumb_cache[file_id] = (data, ctype)
        data, ctype = thumb_cache[file_id]
        return web.Response(body=data, content_type=ctype, headers={"Cache-Control": "public, max-age=604800"})

    async def emoji_info(request: web.Request):
        """id премиум-эмодзи -> превью. Нужно, чтобы клавиатура показывала эмодзи из буфера обмена картинками."""
        if limited(request, "einfo", 60):
            return err("too_many_requests", 429)
        try:
            body = await request.json()
        except Exception:
            return err("bad_json")
        ids = [str(i) for i in (body.get("ids") or []) if str(i).isdigit() and len(str(i)) <= 24][:50]
        if not ids:
            return err("empty_ids")
        items: dict[str, dict] = {}
        missing = []
        for i in ids:
            if i in emoji_info_cache:
                items[i] = emoji_info_cache[i]
            else:
                missing.append(i)
        if missing:
            try:
                stickers = await bot.get_custom_emoji_stickers(missing)
            except Exception:
                logger.exception("kb_api: get_custom_emoji_stickers")
                stickers = []
            for st in stickers:
                info = {"thumb": st.thumbnail.file_id if st.thumbnail else st.file_id, "emoji": st.emoji or "🙂"}
                emoji_info_cache[st.custom_emoji_id] = info
                items[st.custom_emoji_id] = info
            if len(emoji_info_cache) > 3000:
                emoji_info_cache.clear()
        return web.json_response({"ok": True, "items": items})

    async def library(request: web.Request):
        """Сообщения с премиум-эмодзи, которые пользователь сохранил через бота."""
        if limited(request, "lib", 40):
            return err("too_many_requests", 429)
        token = request.query.get("token", "")
        if not kb_library.TOKEN_RE.match(token):
            return err("bad_token")
        uid = await kb_library.user_for(token)
        if uid is None:
            return web.json_response({"ok": True, "linked": False, "items": []})
        return web.json_response({"ok": True, "linked": True, "items": await kb_library.list_items(uid)})

    async def library_delete(request: web.Request):
        if limited(request, "libdel", 40):
            return err("too_many_requests", 429)
        try:
            body = await request.json()
            item_id = int(body.get("id"))
        except Exception:
            return err("bad_json")
        uid = await kb_library.user_for(str(body.get("token", "")))
        if uid is None:
            return err("not_linked", 403)
        await kb_library.delete_item(uid, item_id)
        return web.json_response({"ok": True})

    async def custom_bot_connect(request: web.Request):
        """Подключить своего бота: сервер проверит токен, поставит вебхук и будет отвечать от имени бота."""
        if limited(request, "cbot", 6):
            return err("too_many_requests", 429)
        try:
            body = await request.json()
            result = await kb_bots.connect(str(body.get("token", "")), str(body.get("bot_token", "")))
        except kb_bots.BotError as e:
            return err(e.code)
        except Exception:
            logger.exception("kb_api: custom_bot_connect")
            return err("internal_error", 500)
        return web.json_response({"ok": True, **result})

    async def custom_bot_status(request: web.Request):
        if limited(request, "cbotst", 30):
            return err("too_many_requests", 429)
        return web.json_response({"ok": True, "username": await kb_bots.status(request.query.get("token", ""))})

    async def custom_bot_disconnect(request: web.Request):
        if limited(request, "cbot", 6):
            return err("too_many_requests", 429)
        try:
            body = await request.json()
            n = await kb_bots.disconnect(str(body.get("token", "")))
        except kb_bots.BotError as e:
            return err(e.code)
        except Exception:
            return err("bad_json")
        return web.json_response({"ok": True, "removed": n})

    async def version(request: web.Request):
        info = apk_info(webapp_dir)
        if not info:
            return web.json_response({"ok": False, "error": "no_apk"}, status=404)
        return web.json_response({"ok": True, **info})

    async def download(request: web.Request):
        info = apk_info(webapp_dir)
        if not info:
            return web.Response(status=404, text="APK пока не загружен")
        path = os.path.join(webapp_dir, "downloads", "richpost-keyboard.apk")
        return web.FileResponse(path, headers={
            "Content-Type": "application/vnd.android.package-archive",
            "Content-Disposition": 'attachment; filename="richpost-keyboard.apk"',
            "Cache-Control": "no-cache",
        })

    async def page(request: web.Request):
        raise web.HTTPFound("/#download")

    app.router.add_post("/api/kb/draft", draft)
    app.router.add_post("/api/kb/emoji_pack", emoji_pack)
    app.router.add_post("/api/kb/emoji_info", emoji_info)
    app.router.add_post("/api/kb/custom_bot", custom_bot_connect)
    app.router.add_get("/api/kb/custom_bot", custom_bot_status)
    app.router.add_post("/api/kb/custom_bot_remove", custom_bot_disconnect)
    kb_bots.register(app)
    app.router.add_get("/api/kb/library", library)
    app.router.add_post("/api/kb/library_delete", library_delete)
    app.router.add_get("/api/kb/emoji_thumb/{file_id}", emoji_thumb)
    app.router.add_get("/api/kb/version", version)
    app.router.add_get("/download/richpost-keyboard.apk", download)
    app.router.add_get("/keyboard", page)
    app.router.add_get("/keyboard/", page)
