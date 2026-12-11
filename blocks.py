"""
Пост собирается как список «блоков» (dict'ов вида {"type": ..., ...}).
Этот модуль превращает список блоков в Rich HTML (blocks_to_html) и
в человекочитаемое текстовое summary для меню (blocks_summary).
"""

from i18n import t


def format_text(text: str, fmt: str) -> str:
    if fmt == "bold":        return f"<b>{text}</b>"
    if fmt == "italic":      return f"<i>{text}</i>"
    if fmt == "bold_italic": return f"<b><i>{text}</i></b>"
    return text


def apply_style(content: str, style: str) -> str:
    """Оборачивает контент в тег стиля."""
    if style == "bold":        return f"<b>{content}</b>"
    if style == "italic":      return f"<i>{content}</i>"
    if style == "underline":   return f"<u>{content}</u>"
    if style == "strike":      return f"<s>{content}</s>"
    if style == "spoiler":     return f"<tg-spoiler>{content}</tg-spoiler>"
    return content


def nl2br(text: str) -> str:
    """
    Заменяет переносы строк на <br>.
    В Rich HTML (sendRichMessage) перенос строки НЕ рендерится сам по себе —
    Telegram ожидает явный тег <br> (см. офиц. пример:
    "<blockquote>line1<br>line2<br>line3</blockquote>"). Из-за отсутствия
    этой конвертации у пользователей "съедались" пустые строки и переносы
    в тексте, деталях, цитатах, списках и ячейках таблиц.
    """
    if not text:
        return text
    return text.replace("\r\n", "\n").replace("\n", "<br>")


def strip_wrapping_block_tag(text: str) -> str:
    """Убирает внешнюю обёртку <p>...</p> или <div>...</div>, если она есть целиком."""
    if not isinstance(text, str):
        return text
    stripped = text.strip()
    for open_tag, close_tag in (("<p>", "</p>"), ("<div>", "</div>")):
        if stripped.startswith(open_tag) and stripped.endswith(close_tag):
            inner = stripped[len(open_tag):-len(close_tag)].strip()
            if inner:
                return inner
    return text


def _indent(text: str, spaces: int = 2) -> str:
    """Отступ для каждой непустой строки — используется в pretty-режиме,
    чтобы вложенный HTML (например, содержимое «Деталей») было видно на глаз."""
    pad = " " * spaces
    return "\n".join(pad + line if line else line for line in text.split("\n"))


def blocks_to_html(blocks: list, pretty: bool = False) -> str:
    """
    pretty=False (по умолчанию) — компактный HTML ровно как раньше, именно
    он уходит в sendRichMessage/editRichMessage (поведение не менялось).
    pretty=True — тот же HTML, но с переносами строк и отступами внутри
    списков/таблиц/«Деталей», чтобы скачанный .html-файл (см.
    handlers/preview.py::send_html_file) можно было читать глазами, а не
    получать один слипшийся ряд тегов. На то, что реально отправляется в
    Telegram, не влияет — раскладка по строкам между тегами семантически
    незначима для HTML/для парсера Rich Message.
    """
    parts = []
    for b in blocks:
        style = b.get("style", "none")
        if b["type"] == "text":
            content = nl2br(b.get("html") or b["content"])
            parts.append(f"<p>{format_text(content, b['format'])}</p>")
        elif b["type"] == "photo":
            spoiler = ' tg-spoiler' if b.get("spoiler") else ''
            img = f'<img src="{b["url"]}"{spoiler}/>'
            if b.get("caption"):
                cap = nl2br(b["caption"])
                parts.append(f'<figure>{img}<figcaption>{cap}</figcaption></figure>')
            else:
                parts.append(img)
        elif b["type"] == "video":
            spoiler = ' tg-spoiler' if b.get("spoiler") else ''
            parts.append(f'<video src="{b["url"]}"{spoiler}></video>')
        elif b["type"] == "audio":
            audio = f'<audio src="{b["url"]}"></audio>'
            if b.get("caption"):
                cap = nl2br(b["caption"])
                parts.append(f'<figure>{audio}<figcaption>{cap}</figcaption></figure>')
            else:
                parts.append(audio)
        elif b["type"] == "quote":
            author = f"<cite>{b['author']}</cite>" if b.get("author") else ""
            quote_text = nl2br(b.get("html") or b["text"])
            inner = apply_style(quote_text, style)
            parts.append(f"<blockquote>{inner}{author}</blockquote>")
        elif b["type"] in ("collage", "slideshow"):
            tag = "tg-collage" if b["type"] == "collage" else "tg-slideshow"
            inner = "\n".join(
                f'<img src="{u}"/>' if kind == "photo" else f'<video src="{u}"></video>'
                for kind, u in b["items"]
            )
            parts.append(f"<{tag}>\n{inner}\n</{tag}>")
        elif b["type"] == "hr":
            parts.append("<hr/>")
        elif b["type"] == "heading":
            tag = f"h{b.get('level', 1)}"
            inner = b.get("text") or b.get("html") or ""
            if isinstance(inner, str):
                inner = strip_wrapping_block_tag(inner)
                inner = inner.replace("\r\n", "\n").replace("\n", "<br>")
            inner = apply_style(inner, style)
            parts.append(f"<{tag}>{inner}</{tag}>")
        elif b["type"] == "raw_html":
            parts.append(b["html"])
        elif b["type"] == "list":
            tag = "ol" if b.get("ordered") else "ul"
            open_tag = tag
            if tag == "ol":
                # тип нумерации: 1 (по умолчанию), a, A, i, I; start — с какого номера
                if b.get("ol_type") in ("a", "A", "i", "I"):
                    open_tag += f' type="{b["ol_type"]}"'
                try:
                    start = int(b.get("start") or 1)
                except (TypeError, ValueError):
                    start = 1
                if start > 1:
                    open_tag += f' start="{start}"'
            li_items = [f"<li>{apply_style(nl2br(item), style)}</li>" for item in b["items"]]
            if pretty:
                items = "\n".join("  " + li for li in li_items)
                parts.append(f"<{open_tag}>\n{items}\n</{tag}>")
            else:
                parts.append(f"<{open_tag}>{''.join(li_items)}</{tag}>")
        elif b["type"] == "table":
            attrs = ""
            ts = b.get("table_style", "plain")
            if ts == "bordered":           attrs = " bordered"
            elif ts == "striped":          attrs = " striped"
            elif ts == "bordered_striped": attrs = " bordered striped"
            if b.get("compact"):
                attrs += " compact"
            tr_rows = []
            if b.get("caption"):
                tr_rows.append(f"<caption>{nl2br(b['caption'])}</caption>")
            for i, row in enumerate(b["rows"]):
                cells = "".join(
                    f"<th>{apply_style(nl2br(cell), style)}</th>" if i == 0
                    else f"<td>{apply_style(nl2br(cell), style)}</td>"
                    for cell in row
                )
                tr_rows.append(f"<tr>{cells}</tr>")
            if pretty:
                rows_html = "\n".join("  " + tr for tr in tr_rows)
                parts.append(f"<table{attrs}>\n{rows_html}\n</table>")
            else:
                parts.append(f"<table{attrs}>{''.join(tr_rows)}</table>")
        elif b["type"] == "details":
            title = b.get("title") or ""
            if isinstance(title, str):
                title = strip_wrapping_block_tag(title)
                title = title.replace("\r\n", "\n").replace("\n", "<br>")
            if "content_blocks" in b:
                inner = blocks_to_html(b["content_blocks"], pretty=pretty)
            else:
                # обратная совместимость со старым форматом (плоский текст)
                inner = apply_style(nl2br(b.get("html") or b.get("content", "")), style)
            if pretty:
                parts.append(f"<details>\n  <summary>{title}</summary>\n{_indent(inner)}\n</details>")
            else:
                parts.append(f"<details><summary>{title}</summary>{inner}</details>")
        elif b["type"] == "formula":
            parts.append(f"<tg-math-block>{b['formula']}</tg-math-block>")
        elif b["type"] == "footer":
            inner = nl2br(b.get("html") or b.get("text", ""))
            if inner:
                parts.append(f"<footer>{inner}</footer>")
        elif b["type"] == "pullquote":
            # выровненная по центру цитата (<aside>) с необязательным автором
            inner = nl2br(b.get("html") or b.get("text", ""))
            author = f"<cite>{b['author']}</cite>" if b.get("author") else ""
            if inner:
                parts.append(f"<aside>{inner}{author}</aside>")
        elif b["type"] == "map":
            try:
                lat = float(b["lat"]); lng = float(b["long"])
                zoom = max(0, min(24, int(b.get("zoom") or 14)))
            except (KeyError, TypeError, ValueError):
                continue  # без корректных координат карту не вставляем
            if -90 <= lat <= 90 and -180 <= lng <= 180:
                parts.append(f'<tg-map lat="{lat}" long="{lng}" zoom="{zoom}"/>')
    return "\n\n".join(parts)


def blocks_summary(blocks: list, lang: str = "ru") -> str:
    if not blocks:
        return t(lang, "(пусто)", "(empty)")
    lines = []
    for i, b in enumerate(blocks, 1):
        if b["type"] == "text":
            preview = b["content"][:40].replace("\n", " ")
            lines.append(f"{i}. 📝 [{b['format']}] {preview}…")
        elif b["type"] == "photo":
            cap = f" ({b['caption'][:20]}…)" if b.get("caption") else ""
            lines.append(f"{i}. 🖼 " + t(lang, "Фото", "Photo") + cap)
        elif b["type"] == "video":
            lines.append(f"{i}. 🎬 " + t(lang, "Видео", "Video"))
        elif b["type"] == "audio":
            name = " — ".join(x for x in [b.get("title"), b.get("performer")] if x)
            extra = f" ({name})" if name else (f" ({b['caption'][:20]}…)" if b.get("caption") else "")
            lines.append(f"{i}. 🎵 " + t(lang, "Аудио", "Audio") + extra)
        elif b["type"] == "quote":
            author = f" — {b['author']}" if b.get("author") else ""
            preview = b["text"][:35].replace("\n", " ")
            lines.append(f"{i}. 💬 " + t(lang, "Цитата", "Quote") + f": {preview}…{author}")
        elif b["type"] == "collage":
            lines.append(f"{i}. 🖼🖼 " + t(lang, f"Коллаж ({len(b['items'])} эл.)", f"Collage ({len(b['items'])} items)"))
        elif b["type"] == "slideshow":
            lines.append(f"{i}. 📽 " + t(lang, f"Слайдшоу ({len(b['items'])} эл.)", f"Slideshow ({len(b['items'])} items)"))
        elif b["type"] == "hr":
            lines.append(f"{i}. ─── " + t(lang, "Разделитель", "Divider"))
        elif b["type"] == "heading":
            lines.append(f"{i}. H{b.get('level',1)}: {b['text'][:40]}")
        elif b["type"] == "raw_html":
            lines.append(f"{i}. 🖥 " + t(lang, f"HTML-блок ({len(b['html'])} символов)", f"HTML block ({len(b['html'])} chars)"))
        elif b["type"] == "list":
            kind = t(lang, "Нумерованный", "Numbered") if b.get("ordered") else t(lang, "Маркированный", "Bulleted")
            lines.append(f"{i}. 📋 " + t(lang, f"{kind} список ({len(b['items'])} пунктов)", f"{kind} list ({len(b['items'])} items)"))
        elif b["type"] == "table":
            cols = len(b["rows"][0]) if b["rows"] else 0
            lines.append(f"{i}. 📊 " + t(lang, "Таблица", "Table") + f" {len(b['rows'])}×{cols}")
        elif b["type"] == "details":
            n = len(b.get("content_blocks") or [])
            lines.append(f"{i}. 📂 " + t(lang, "Детали", "Details") + f": {b['title']} ({n} " + t(lang, "эл.)", "items)"))
        elif b["type"] == "formula":
            lines.append(f"{i}. 🧮 " + t(lang, "Формула", "Formula") + f": {b['formula'][:30]}")
        elif b["type"] == "footer":
            lines.append(f"{i}. ▫️ " + t(lang, "Подвал", "Footer"))
        elif b["type"] == "pullquote":
            lines.append(f"{i}. ❝ " + t(lang, "Выноска", "Pull quote"))
        elif b["type"] == "map":
            lines.append(f"{i}. 📍 " + t(lang, "Карта", "Map") + f": {b.get('lat')}, {b.get('long')}")
    return "\n".join(lines)


# ─── Политика pending_*-данных по типу блока ───────────────────────────────
# EDITABLE_BLOCK_TYPES — блоки, для которых после сохранения pending_*-поля
# НЕ удаляются безвозвратно: их можно переоткрыть через «✏️ Редактировать»
# в менеджере блоков — тогда старое значение переносится обратно в pending_*
# и на «Готово» блок в списке ИЗМЕНЯЕТСЯ (replace), а не дублируется.
#
# Остальные типы — одноразовые (фото, видео, коллаж, слайдшоу, разделитель,
# формула, raw_html, аудио): их pending_*-поля после сохранения блока просто
# УДАЛЯЮТСЯ (см. pending.clear_pending), а сам блок можно только удалить
# целиком через менеджер блоков, не редактируя на месте.
EDITABLE_BLOCK_TYPES = {"text", "quote", "heading", "list", "table"}


def block_type_label(b: dict, lang: str = "ru") -> str:
    """Короткая подпись типа блока для UI (кнопки редактирования и т.п.)."""
    labels = {
        "text":    t(lang, "Текст", "Text"),
        "quote":   t(lang, "Цитата", "Quote"),
        "heading": t(lang, "Заголовок", "Heading"),
        "list":    t(lang, "Список", "List"),
        "table":   t(lang, "Таблица", "Table"),
    }
    return labels.get(b["type"], b["type"])
