"""
Логика композера премиум-эмодзи: разбор ссылки на пак, представление текста
как списка «частей» (текст/эмодзи) с курсором, плейсхолдеры вида <1>, <2>.
Никаких Telegram-хендлеров тут нет — только чистые функции, которые дергают
handlers/premium.py. Это единственное место, где описана эта логика (раньше
часть похожего кода была размазана между несколькими функциями в одном файле).
"""

import html
import re

from aiogram import Bot

PLACEHOLDER_RE = re.compile(r"<(\d+)>")


def extract_pack_name(text: str) -> str | None:
    text = text.strip()
    m = re.search(r"(?:https?://)?t\.me/addemoji/([A-Za-z0-9_]+)", text)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_]+", text):
        return text
    return None


async def fetch_pack(bot: Bot, name: str) -> list[dict]:
    sticker_set = await bot.get_sticker_set(name)
    if sticker_set.sticker_type != "custom_emoji":
        raise ValueError("Это не пак премиум-эмодзи (custom_emoji), а обычный набор стикеров.")

    return [
        {"custom_emoji_id": sticker.custom_emoji_id, "emoji": sticker.emoji or "🙂"}
        for sticker in sticker_set.stickers
    ]


def premium_emoji_html(item: dict) -> str:
    return f'<tg-emoji emoji-id="{item["custom_emoji_id"]}">{item["emoji"]}</tg-emoji>'


def normalize_placeholder_map(placeholder_map: dict | None) -> dict[int, dict]:
    normalized: dict[int, dict] = {}
    if not placeholder_map:
        return normalized
    for key, value in placeholder_map.items():
        if isinstance(key, int):
            normalized[key] = value
            continue
        try:
            normalized[int(key)] = value
        except (TypeError, ValueError):
            continue
    return normalized


def apply_placeholder_mapping_to_text(text: str, placeholder_map: dict | None) -> str:
    if not text:
        return text
    placeholder_map = normalize_placeholder_map(placeholder_map or {})

    def repl(match: re.Match[str]) -> str:
        item = placeholder_map.get(int(match.group(1)))
        return item.get("emoji", "") if item else match.group(0)

    return PLACEHOLDER_RE.sub(repl, text)


def apply_placeholder_mapping_to_html(text: str, placeholder_map: dict | None, active_placeholder: int | None = None) -> str:
    if not text:
        return text
    placeholder_map = normalize_placeholder_map(placeholder_map or {})
    parts = []
    pos = 0
    for match in PLACEHOLDER_RE.finditer(text):
        if match.start() > pos:
            parts.append(html.escape(text[pos:match.start()]))
        item = placeholder_map.get(int(match.group(1)))
        parts.append(premium_emoji_html(item) if item else html.escape(match.group(0)))
        pos = match.end()
    if pos < len(text):
        parts.append(html.escape(text[pos:]))
    return "".join(parts)


def premium_parts_to_text(parts: list[dict]) -> str:
    return "".join(part.get("value", "") for part in parts)


def premium_parts_to_html(parts: list[dict]) -> str:
    return "".join(
        html.escape(part["value"]) if part["kind"] == "text" else part["html"]
        for part in parts
    )


def premium_text_parts(text: str) -> list[dict]:
    parts: list[dict] = []
    pos = 0
    for match in PLACEHOLDER_RE.finditer(text):
        if match.start() > pos:
            chunk = text[pos:match.start()]
            if chunk:
                parts.extend({"kind": "text", "value": ch, "html": html.escape(ch)} for ch in chunk)
        parts.append({"kind": "text", "value": match.group(0), "html": html.escape(match.group(0))})
        pos = match.end()
    if pos < len(text):
        chunk = text[pos:]
        if chunk:
            parts.extend({"kind": "text", "value": ch, "html": html.escape(ch)} for ch in chunk)
    return parts


def build_premium_text_parts_from_text(text: str) -> list[dict]:
    return premium_text_parts(text)


def build_premium_text_and_html(parts: list[dict], state_data: dict) -> tuple[str, str]:
    raw_text = premium_parts_to_text(parts)
    if state_data.get("prem_mode") == "placeholders":
        placeholder_map = state_data.get("prem_placeholder_map") or {}
        return (
            apply_placeholder_mapping_to_text(raw_text, placeholder_map),
            apply_placeholder_mapping_to_html(raw_text, placeholder_map),
        )
    return raw_text, premium_parts_to_html(parts)


def build_premium_preview(parts: list[dict], cursor: int, placeholder_map: dict | None = None,
                          mode: str = "cursor", active_placeholder: int | None = None) -> str:
    cursor = max(0, min(cursor, len(parts)))
    pieces = []
    text_buffer: list[str] = []

    def flush_text_buffer() -> None:
        nonlocal text_buffer
        if not text_buffer:
            return
        chunk = "".join(text_buffer)
        text_buffer = []
        if mode == "placeholders":
            pieces.append(apply_placeholder_mapping_to_html(chunk, placeholder_map or {}, active_placeholder=active_placeholder))
        else:
            pieces.append(html.escape(chunk))

    for idx, part in enumerate(parts):
        if idx == cursor:
            pieces.append("▎")
        if part.get("kind") == "text":
            text_buffer.append(part.get("value", ""))
        else:
            flush_text_buffer()
            pieces.append(part.get("html") or premium_emoji_html(part))

    flush_text_buffer()
    if cursor == len(parts):
        pieces.append("▎")
    return "".join(pieces)


def build_premium_placeholder_summary(parts: list[dict], placeholder_map: dict | None = None,
                                      mode: str = "cursor", active_placeholder: int | None = None) -> str:
    if mode != "placeholders":
        return ""
    raw_text = premium_parts_to_text(parts)
    placeholder_map = normalize_placeholder_map(placeholder_map or {})
    placeholder_keys = {
        int(k) for k in placeholder_map.keys()
        if isinstance(k, int) or (isinstance(k, str) and k.isdigit())
    }
    numbers = sorted({int(match.group(1)) for match in PLACEHOLDER_RE.finditer(raw_text)} | placeholder_keys)
    if not numbers:
        return ""

    lines = []
    for n in numbers:
        item = placeholder_map.get(n)
        if item:
            line = f"{html.escape(f'№{n}: ')}{premium_emoji_html(item)}"
        else:
            line = f"{html.escape(f'№{n}: ')}{html.escape('не назначено')}"
        if active_placeholder is not None and n == active_placeholder:
            line = f"{line} {html.escape('←')}"
        lines.append(line)
    return "\n".join(lines)


def get_premium_placeholder_numbers(parts: list[dict]) -> list[int]:
    raw_text = premium_parts_to_text(parts)
    return sorted({int(match.group(1)) for match in PLACEHOLDER_RE.finditer(raw_text)})


def make_premium_text_part(value: str) -> dict:
    return {"kind": "text", "value": value, "html": html.escape(value)}


def _rewrite_placeholder_parts(parts: list[dict], placeholder_number: int, build_replacement) -> list[dict]:
    """Общий проход по частям: находит текстовые куски с <N> и заменяет их
    через build_replacement(match, n) -> list[dict] | None (None = оставить как есть)."""
    updated: list[dict] = []
    for part in parts:
        if part.get("kind") != "text" or not part.get("value"):
            updated.append(part)
            continue

        text = part.get("value", "")
        pieces: list[dict] = []
        pos = 0
        for match in PLACEHOLDER_RE.finditer(text):
            if match.start() > pos:
                pieces.append(make_premium_text_part(text[pos:match.start()]))
            n = int(match.group(1))
            replacement = build_replacement(match, n) if n == placeholder_number else None
            pieces.extend(replacement if replacement is not None else [make_premium_text_part(match.group(0))])
            pos = match.end()

        if pos < len(text):
            pieces.append(make_premium_text_part(text[pos:]))

        updated.extend(pieces if pieces else [part])
    return updated


def apply_placeholder_assignment(parts: list[dict], placeholder_number: int, item: dict) -> list[dict]:
    def build(_match, _n):
        return [{
            "kind": "emoji",
            "value": item["emoji"],
            "html": premium_emoji_html(item),
            "custom_emoji_id": item["custom_emoji_id"],
        }]
    return _rewrite_placeholder_parts(parts, placeholder_number, build)


def replace_placeholder_with_text(parts: list[dict], placeholder_number: int, replacement: str) -> list[dict]:
    def build(_match, _n):
        return [make_premium_text_part(replacement)]
    return _rewrite_placeholder_parts(parts, placeholder_number, build)


def insert_premium_parts(parts: list[dict], cursor: int, new_parts: list[dict]) -> list[dict]:
    return parts[:cursor] + new_parts + parts[cursor:]


def move_premium_cursor_left(parts: list[dict], cursor: int) -> int:
    return max(0, cursor - 1)


def move_premium_cursor_right(parts: list[dict], cursor: int) -> int:
    return min(len(parts), cursor + 1)


def move_premium_cursor_word_left(parts: list[dict], cursor: int) -> int:
    pos = cursor
    while pos > 0 and parts[pos - 1].get("kind") == "text" and parts[pos - 1].get("value", "").isspace():
        pos -= 1
    if pos > 0 and parts[pos - 1].get("kind") == "emoji":
        return pos - 1
    while pos > 0 and parts[pos - 1].get("kind") == "text" and not parts[pos - 1].get("value", "").isspace():
        pos -= 1
    return pos


def move_premium_cursor_word_right(parts: list[dict], cursor: int) -> int:
    pos = cursor
    n = len(parts)
    while pos < n and parts[pos].get("kind") == "text" and parts[pos].get("value", "").isspace():
        pos += 1
    if pos < n and parts[pos].get("kind") == "emoji":
        return pos + 1
    while pos < n and parts[pos].get("kind") == "text" and not parts[pos].get("value", "").isspace():
        pos += 1
    return pos


def delete_premium_char(parts: list[dict], cursor: int) -> tuple[list[dict], int]:
    if cursor <= 0:
        return parts, cursor
    return parts[:cursor - 1] + parts[cursor:], cursor - 1


def delete_premium_word(parts: list[dict], cursor: int) -> tuple[list[dict], int]:
    if cursor <= 0:
        return parts, cursor

    pos = cursor
    while pos > 0 and parts[pos - 1].get("kind") == "text" and parts[pos - 1].get("value", "").isspace():
        pos -= 1

    if pos > 0 and parts[pos - 1].get("kind") == "emoji":
        return parts[:pos - 1] + parts[pos:], pos - 1

    start = pos
    while start > 0 and parts[start - 1].get("kind") == "text" and not parts[start - 1].get("value", "").isspace():
        start -= 1

    return parts[:start] + parts[cursor:], start


def delete_premium_text(parts: list[dict]) -> tuple[list[dict], int]:
    return [], 0
