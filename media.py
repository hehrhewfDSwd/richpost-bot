"""
Скачивание файлов из Telegram, сжатие изображений и загрузка на файлхостинги.
Функции принимают `bot` параметром (а не импортируют глобальный инстанс),
чтобы модуль не тянул за собой aiogram-диспетчер и не создавал циклических
импортов с handlers/*.
"""

import asyncio
import base64
import io
import os
import tempfile

import httpx
from aiogram import Bot
from PIL import Image

import re
import secrets
import time

from config import CATBOX_USERHASH, IMGBB_API_KEY, MEDIA_DELETE_AFTER_SEND_MIN, MEDIA_DIR, MEDIA_TTL_DAYS, PUBLIC_URL, logger

http = httpx.AsyncClient(
    timeout=120,
    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"},
)


def compress_image(data: bytes, max_size: int = 1280) -> bytes:
    """Сжимает фото: уменьшает размер и качество для быстрой загрузки."""
    try:
        img = Image.open(io.BytesIO(data))
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.thumbnail((max_size, max_size), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue()
    except Exception:
        logger.warning("compress_image: не удалось сжать изображение, отдаём оригинал", exc_info=True)
        return data  # если не удалось сжать — отдаём оригинал


async def _try_telegraph(data: bytes, filename: str, mime: str):
    # Официальный аплоадер Telegram (Telegraph), без ключа, фото/gif/видео
    resp = await http.post("https://telegra.ph/upload", files={"file": (filename, data, mime)}, timeout=60)
    try:
        j = resp.json()
        src = j[0]["src"]
        return f"https://telegra.ph{src}", resp.status_code, resp.text[:200]
    except Exception:
        return None, resp.status_code, resp.text[:200]


async def _try_catbox(data: bytes, filename: str, mime: str):
    form = {"reqtype": "fileupload"}
    if CATBOX_USERHASH:
        form["userhash"] = CATBOX_USERHASH
    resp = await http.post("https://catbox.moe/user/api.php",
                           data=form,
                           files={"fileToUpload": (filename, data, mime)}, timeout=60)
    u = resp.text.strip()
    return u if u.startswith("https://") else None, resp.status_code, resp.text[:200]


async def _try_imgbb(data: bytes, filename: str, mime: str):
    if not IMGBB_API_KEY:
        return None, None, "IMGBB_API_KEY не задан, пропуск"
    resp = await http.post("https://api.imgbb.com/1/upload",
                           data={"key": IMGBB_API_KEY, "image": base64.b64encode(data).decode()}, timeout=60)
    try:
        j = resp.json()
        if j.get("success"):
            return j["data"]["url"], resp.status_code, resp.text[:200]
        return None, resp.status_code, resp.text[:200]
    except Exception:
        return None, resp.status_code, resp.text[:200]


async def _try_litterbox(data: bytes, filename: str, mime: str):
    # Временный хостинг от создателей catbox (файл живёт 72 часа), анонимные загрузки обычно проходят
    resp = await http.post("https://litterbox.catbox.moe/resources/internals/api.php",
                           data={"reqtype": "fileupload", "time": "72h"},
                           files={"fileToUpload": (filename, data, mime)}, timeout=60)
    u = resp.text.strip()
    return u if u.startswith("https://") else None, resp.status_code, resp.text[:200]


_EXT_BY_MIME = {
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif",
    "video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov",
    "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/ogg": "ogg", "audio/mp4": "m4a",
}


def _cleanup_media_dir() -> None:
    """Удаляет файлы старше MEDIA_TTL_DAYS, чтобы диск не забивался."""
    try:
        border = time.time() - MEDIA_TTL_DAYS * 86400
        for name in os.listdir(MEDIA_DIR):
            path = os.path.join(MEDIA_DIR, name)
            if os.path.isfile(path) and os.path.getmtime(path) < border:
                os.remove(path)
    except Exception:
        logger.warning("media cleanup: не удалось почистить %s", MEDIA_DIR, exc_info=True)


_MEDIA_URL_RE = re.compile(r"/media/([0-9a-f]{32}\.[a-z0-9]{2,5})")


def schedule_delete_after_send(html: str) -> None:
    """После успешной отправки поста удаляет с диска наши файлы, на которые он ссылается.
    Выключено по умолчанию (MEDIA_DELETE_AFTER_SEND_MIN=-1): файлы нужны, пока пост можно
    редактировать или переотправить из истории, и пока не проверено, что Telegram хранит свою копию."""
    if MEDIA_DELETE_AFTER_SEND_MIN < 0 or not PUBLIC_URL:
        return
    names = {m for m in _MEDIA_URL_RE.findall(html) if f"{PUBLIC_URL}/media/{m}" in html}
    if not names:
        return

    def _remove():
        for name in names:
            try:
                os.remove(os.path.join(MEDIA_DIR, name))
            except FileNotFoundError:
                pass
            except OSError:
                logger.warning("media: не удалось удалить %s", name, exc_info=True)

    asyncio.get_running_loop().call_later(MEDIA_DELETE_AFTER_SEND_MIN * 60, _remove)


async def _try_selfhost(data: bytes, filename: str, mime: str):
    """Кладёт файл на диск сервиса, а отдаёт его маршрут /media/<имя> из webapp_api.py."""
    if not PUBLIC_URL:
        return None, None, "PUBLIC_URL не задан, пропуск"
    ext = _EXT_BY_MIME.get(mime) or (filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin")
    name = f"{secrets.token_hex(16)}.{ext}"

    def _write():
        os.makedirs(MEDIA_DIR, exist_ok=True)
        with open(os.path.join(MEDIA_DIR, name), "wb") as f:
            f.write(data)
        _cleanup_media_dir()

    await asyncio.to_thread(_write)
    return f"{PUBLIC_URL}/media/{name}", 200, "saved"


async def _verify_url(url: str) -> bool:
    """
    Проверяет, что по ссылке реально отдаётся файл. Хостинги (в частности
    uguu.se) иногда отвечают success=true с готовой ссылкой, а по факту файл
    не сохраняется — ссылка потом отдаёт 404, и Telegram не может её забрать
    (RICH_MESSAGE_..._NO_MEDIA_FOUND). Поэтому не доверяем ответу аплоадера
    вслепую — реально дёргаем ссылку перед тем как её вернуть.
    """
    try:
        resp = await http.head(url, timeout=15, follow_redirects=True)
        if resp.status_code == 200:
            return True
        if resp.status_code in (405, 501):
            # HEAD не поддерживается хостом — пробуем маленький ranged GET
            resp = await http.get(url, timeout=15, headers={"Range": "bytes=0-1"}, follow_redirects=True)
            return resp.status_code in (200, 206)
        return False
    except Exception:
        return False


async def upload_to_host(data: bytes, filename: str, mime: str) -> str | None:
    """Загружает файл на хостинг. Пробует по очереди, пока не получит рабочую ссылку."""
    is_video = mime.startswith("video/")
    is_audio = mime.startswith("audio/")

    # Свой хостинг первым: не зависит от сторонних сервисов. Остальные запасные.
    if is_audio:
        hosts = [("selfhost", _try_selfhost), ("catbox", _try_catbox), ("litterbox", _try_litterbox)]
    elif is_video:
        hosts = [("selfhost", _try_selfhost), ("catbox", _try_catbox), ("litterbox", _try_litterbox)]
    else:
        hosts = [("selfhost", _try_selfhost), ("imgbb", _try_imgbb), ("catbox", _try_catbox), ("litterbox", _try_litterbox)]

    for name, fn in hosts:
        try:
            url, status, body = await fn(data, filename, mime)
            if url:
                if name == "selfhost" or await _verify_url(url):
                    return url
                logger.warning("upload_to_host: хостинг %s отдал ссылку, но она недоступна (проверка не прошла): %s",
                               name, url)
                continue
            logger.warning("upload_to_host: хостинг %s ответил status=%s, но без ссылки: %r", name, status, body)
        except Exception:
            logger.warning("upload_to_host: хостинг %s не сработал", name, exc_info=True)
    logger.error("upload_to_host: все хостинги недоступны для файла %s", filename)
    return None


async def download_and_upload_photo(bot: Bot, file_id: str) -> str | None:
    """Скачивает фото с Telegram, сжимает и загружает на хостинг."""
    file = await bot.get_file(file_id)
    data_bytes = (await bot.download_file(file.file_path)).read()
    data_bytes = compress_image(data_bytes)
    return await upload_to_host(data_bytes, "photo.jpg", "image/jpeg")


async def download_and_upload_video(bot: Bot, file_id: str) -> str | None:
    """Скачивает видео с Telegram и загружает на хостинг."""
    file = await bot.get_file(file_id)
    data_bytes = (await bot.download_file(file.file_path)).read()
    return await upload_to_host(data_bytes, "video.mp4", "video/mp4")


async def download_and_upload_audio(bot: Bot, file_id: str, is_voice: bool = False) -> str | None:
    """Скачивает аудио/голосовое сообщение с Telegram и загружает на хостинг."""
    file = await bot.get_file(file_id)
    data_bytes = (await bot.download_file(file.file_path)).read()
    if is_voice:
        return await upload_to_host(data_bytes, "voice.ogg", "audio/ogg")
    return await upload_to_host(data_bytes, "audio.mp3", "audio/mpeg")


async def _ffmpeg_to_mp3_file(data: bytes, codec_args: list[str], timeout: int = 90) -> bytes | None:
    """
    Прогоняет аудио через ffmpeg, используя ВРЕМЕННЫЕ ФАЙЛЫ (а не pipe:0/pipe:1).

    Почему не pipe: ffmpeg не умеет перематывать stdout, поэтому в mp3, записанный
    в pipe, не попадает Xing/Info-заголовок с числом кадров. Для VBR-файла без
    этого заголовка плеер/Telegram оценивает длительность по битрейту первого
    кадра и размеру файла — если трек начинается с тишины (низкий битрейт),
    3-4 минуты превращаются в 20-25 (дальше «пустота» или зацикливание).
    Запись в обычный файл позволяет ffmpeg вернуться и записать корректный заголовок.
    Заодно входной файл тоже seekable (m4a с moov в конце через pipe не читаются).
    """
    with tempfile.TemporaryDirectory(prefix="audio_") as tmp:
        src = os.path.join(tmp, "in.bin")
        dst = os.path.join(tmp, "out.mp3")
        with open(src, "wb") as f:
            f.write(data)
        try:
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-nostdin", "-y", "-i", src,
                "-vn", "-map", "0:a:0",       # только первая аудиодорожка, без обложки
                "-map_metadata", "-1",        # без ID3-тегов (в них бывают мегабайты картинок)
                *codec_args,
                "-write_xing", "1",           # заголовок с реальной длительностью
                "-f", "mp3", dst,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            logger.error("ffmpeg не найден в системе")
            return None
        try:
            _, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            logger.warning("ffmpeg: таймаут обработки аудио")
            return None
        if proc.returncode != 0 or not os.path.exists(dst) or os.path.getsize(dst) == 0:
            logger.warning("ffmpeg завершился с ошибкой: %s", (err or b"").decode(errors="ignore")[-500:])
            return None
        with open(dst, "rb") as f:
            return f.read()


async def remux_mp3(data: bytes) -> bytes | None:
    """
    Пересобирает mp3 БЕЗ перекодирования (-c:a copy): звук байт-в-байт тот же,
    но в файл дописывается корректный Xing-заголовок, а обложка/теги убираются.
    Лечит «трек 4 минуты стал 20+ минут» у VBR-mp3 без заголовка длительности.
    """
    return await _ffmpeg_to_mp3_file(data, ["-c:a", "copy"], timeout=60)


async def convert_to_mp3(data: bytes) -> bytes | None:
    """
    Конвертирует произвольный аудиофайл в mp3 через ffmpeg.
    Rich Message (RichBlockAudio) принимает музыку только в формате .MP3
    или .M4A — остальное (ogg/flac/wav) нужно перегнать, иначе Telegram
    отвечает RICH_MESSAGE_AUDIO_NO_MEDIA_FOUND.
    """
    return await _ffmpeg_to_mp3_file(data, ["-c:a", "libmp3lame", "-q:a", "2"], timeout=90)


async def prepare_audio(data: bytes) -> tuple[bytes, str, str] | None:
    """
    Готовит аудио к загрузке на хостинг: всегда отдаёт mp3 с корректным заголовком
    длительности. Возвращает (данные, имя_файла, mime) либо None, если аудио
    не удалось обработать (для не-mp3). Для mp3 при сбое ffmpeg отдаём оригинал —
    лучше загрузить как есть, чем потерять файл.
    """
    fmt = sniff_audio_format(data)
    if fmt == "mp3":
        out = await remux_mp3(data)
        if out is None:
            out = await convert_to_mp3(data)   # remux не вышел (битые кадры и т.п.) — перекодируем
        if out is None:
            filename, mime = AUDIO_UPLOAD_MIME["mp3"]
            return data, filename, mime
    else:
        out = await convert_to_mp3(data)
        if out is None:
            return None
    filename, mime = AUDIO_UPLOAD_MIME["mp3"]
    return out, filename, mime


def sniff_audio_format(data: bytes) -> str:
    """
    Определяет реальный формат аудио по магическим байтам содержимого —
    не доверяем расширению/mime_type от Telegram, они часто неточные
    (например, музыка нередко приходит как m4a/ogg, а не mp3).
    """
    head = data[:16]
    if len(head) >= 2 and (head[:3] == b"ID3" or (head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)):
        return "mp3"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"fLaC":
        return "flac"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "m4a"
    if head[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    return "unknown"


# По распознанному формату — какое расширение/mime отдавать на хостинг
AUDIO_UPLOAD_MIME = {
    "mp3":  ("audio.mp3",  "audio/mpeg"),
    "m4a":  ("audio.m4a",  "audio/mp4"),
    "ogg":  ("audio.ogg",  "audio/ogg"),
    "flac": ("audio.flac", "audio/flac"),
    "wav":  ("audio.wav",  "audio/wav"),
}


async def close_http_client():
    await http.aclose()
