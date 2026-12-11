"""Конвертация текста сообщений Telegram (с entities) в Rich HTML."""


def entities_to_html(text: str, entities) -> str:
    """
    Конвертирует текст сообщения с entities в HTML,
    сохраняя custom_emoji (премиум) через <tg-emoji emoji-id="..."> теги.
    Текст в UTF-16 кодировке для корректного подсчёта смещений.
    """
    if not entities:
        return text

    # Telegram считает offset/length в UTF-16 code units
    utf16 = text.encode("utf-16-le")

    def utf16_slice(s_utf16: bytes, start: int, length: int) -> str:
        return s_utf16[start * 2: (start + length) * 2].decode("utf-16-le")

    # Строим список сегментов: (offset, length, entity), сортируем по offset
    tagged: list[tuple[int, int, object]] = [(ent.offset, ent.length, ent) for ent in (entities or [])]
    tagged.sort(key=lambda x: x[0])

    result = []
    cursor = 0  # в UTF-16 code units
    total = len(utf16) // 2

    for offset, length, ent in tagged:
        if offset > cursor:
            result.append(utf16_slice(utf16, cursor, offset - cursor))
        chunk = utf16_slice(utf16, offset, length)
        etype = ent.type if hasattr(ent, "type") else str(ent.__class__.__name__)

        if etype == "custom_emoji":
            result.append(f'<tg-emoji emoji-id="{ent.custom_emoji_id}">{chunk}</tg-emoji>')
        elif etype == "bold":
            result.append(f"<b>{chunk}</b>")
        elif etype == "italic":
            result.append(f"<i>{chunk}</i>")
        elif etype == "underline":
            result.append(f"<u>{chunk}</u>")
        elif etype == "strikethrough":
            result.append(f"<s>{chunk}</s>")
        elif etype == "code":
            result.append(f"<code>{chunk}</code>")
        elif etype == "spoiler":
            result.append(f"<tg-spoiler>{chunk}</tg-spoiler>")
        else:
            result.append(chunk)

        cursor = offset + length

    if cursor < total:
        result.append(utf16_slice(utf16, cursor, total - cursor))

    return "".join(result)
