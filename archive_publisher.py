#!/usr/bin/env python3
"""Build and publish a navigable Telegram archive of complete public-domain texts."""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FULLTEXTS = ROOT / "data" / "fulltexts"
MAP_PATH = ROOT / "data" / "archive_message_map.json"
TELEGRAM_LIMIT = 4096
CHUNK_LIMIT = 3650
PAUSE_SECONDS = 1.05

BOOK_LABELS = {
    "quran": "КОРАН",
    "dhammapada": "ДХАММАПАДА",
    "bible": "БИБЛИЯ",
    "bhagavad_gita": "БХАГАВАД-ГИТА",
    "tao_te_ching": "ДАО ДЭ ЦЗИН",
}
BOOK_ORDER = ("quran", "dhammapada", "bible", "bhagavad_gita", "tao_te_ching")

# Full-text collections cleared for this project after source and rights review.
# Torah is covered by the Bible collection; Upanishads are intentionally excluded.
ARCHIVE_APPROVED_BOOKS = {
    "quran",
    "dhammapada",
    "bible",
    "bhagavad_gita",
    "tao_te_ching",
}

BIBLE_BOOK_TITLES = {
    "01-genesis.dat": "Бытие",
    "02-exodus.dat": "Исход",
    "03-leviticus.dat": "Левит",
    "04-numbers.dat": "Числа",
    "05-deuteronomy.dat": "Второзаконие",
    "06-joshua.dat": "Иисус Навин",
    "07-judges.dat": "Судьи",
    "08-ruth.dat": "Руфь",
    "09-1samuel.dat": "Первая книга Царств",
    "10-2samuel.dat": "Вторая книга Царств",
    "11-1kings.dat": "Третья книга Царств",
    "12-2kings.dat": "Четвёртая книга Царств",
    "13-1chronicles.dat": "Первая книга Паралипоменон",
    "14-2chronicles.dat": "Вторая книга Паралипоменон",
    "16-ezra.dat": "Ездра",
    "17-nehemiah.dat": "Неемия",
    "21-esther.dat": "Есфирь",
    "22-job.dat": "Иов",
    "23-psalms.dat": "Псалтирь",
    "24-proverbs.dat": "Притчи",
    "25-ecclesiastes.dat": "Екклесиаст",
    "26-songofsolomon.dat": "Песнь Песней",
    "29-isaiah.dat": "Исаия",
    "30-jeremiah.dat": "Иеремия",
    "31-lamentations.dat": "Плач Иеремии",
    "34-ezekiel.dat": "Иезекииль",
    "35-daniel.dat": "Даниил",
    "36-hosea.dat": "Осия",
    "37-joel.dat": "Иоиль",
    "38-amos.dat": "Амос",
    "39-obadiah.dat": "Авдий",
    "40-jonah.dat": "Иона",
    "41-micah.dat": "Михей",
    "42-nahum.dat": "Наум",
    "43-habakkuk.dat": "Аввакум",
    "44-zephaniah.dat": "Софония",
    "45-haggai.dat": "Аггей",
    "46-zechariah.dat": "Захария",
    "47-malachi.dat": "Малахия",
    "52-matthew.dat": "От Матфея",
    "53-mark.dat": "От Марка",
    "54-luke.dat": "От Луки",
    "55-john.dat": "От Иоанна",
    "56-acts.dat": "Деяния",
    "57-james.dat": "Послание Иакова",
    "58-1peter.dat": "Первое послание Петра",
    "59-2peter.dat": "Второе послание Петра",
    "60-1john.dat": "Первое послание Иоанна",
    "61-2john.dat": "Второе послание Иоанна",
    "62-3john.dat": "Третье послание Иоанна",
    "63-jude.dat": "Послание Иуды",
    "64-romans.dat": "Послание к Римлянам",
    "65-1corinthians.dat": "Первое послание к Коринфянам",
    "66-2corinthians.dat": "Второе послание к Коринфянам",
    "67-galatians.dat": "Послание к Галатам",
    "68-ephesians.dat": "Послание к Ефесянам",
    "69-philippians.dat": "Послание к Филиппийцам",
    "70-colossians.dat": "Послание к Колоссянам",
    "71-1thessalonians.dat": "Первое послание к Фессалоникийцам",
    "72-2thessalonians.dat": "Второе послание к Фессалоникийцам",
    "73-1timothy.dat": "Первое послание к Тимофею",
    "74-2timothy.dat": "Второе послание к Тимофею",
    "75-titus.dat": "Послание к Титу",
    "76-philemon.dat": "Послание к Филимону",
    "77-hebrews.dat": "Послание к Евреям",
    "78-revelation.dat": "Откровение Иоанна Богослова",
}

BIBLE_REFERENCE_ALIASES = {
    "Бытие": "01-genesis.dat",
    "Исход": "02-exodus.dat",
    "Левит": "03-leviticus.dat",
    "Числа": "04-numbers.dat",
    "Второзаконие": "05-deuteronomy.dat",
    "Неемия": "17-nehemiah.dat",
    "От Матфея": "52-matthew.dat",
    "От Иоанна": "55-john.dat",
    "Послание Иакова": "57-james.dat",
    "Второе послание к Фессалоникийцам": "72-2thessalonians.dat",
    "Екклесиаст": "25-ecclesiastes.dat",
    "Притчи Соломона": "24-proverbs.dat",
    "Послание к Филиппийцам": "69-philippians.dat",
    "Послание к Евреям": "77-hebrews.dat",
}


def telegram_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def clean_markup(value: str) -> str:
    value = html.unescape(re.sub(r"<[^>]*>", "", value)).replace("\r", "")
    # Historical Gita transcriptions include brace-delimited editorial notes.
    # Remove balanced notes, including nested braces, from the translated text.
    result = []
    depth = 0
    for character in value:
        if character == "{":
            depth += 1
        elif character == "}":
            if depth:
                depth -= 1
            # Discard unmatched closing braces as transcription artifacts too.
        elif depth == 0:
            result.append(character)
    return "".join(result).strip()


def wrap_long_line(line: str, limit: int) -> list[str]:
    if telegram_length(line) <= limit:
        return [line]
    words = line.split()
    if not words:
        return [""]
    result: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and telegram_length(candidate) > limit:
            result.append(current)
            current = word
        elif telegram_length(word) > limit:
            if current:
                result.append(current)
                current = ""
            part = ""
            for char in word:
                if part and telegram_length(part + char) > limit:
                    result.append(part)
                    part = char
                else:
                    part += char
            current = part
        else:
            current = candidate
    if current:
        result.append(current)
    return result


def split_body(body: str, limit: int = CHUNK_LIMIT) -> list[str]:
    """Split at paragraph/verse boundaries first; preserve multi-line stanzas when possible."""
    fragments: list[str] = []
    for paragraph in re.split(r"\n\s*\n", body.strip()):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if telegram_length(paragraph) <= limit:
            fragments.append(paragraph)
            continue
        current_paragraph = ""
        for line in paragraph.splitlines():
            for piece in wrap_long_line(line, limit):
                candidate = f"{current_paragraph}\n{piece}" if current_paragraph else piece
                if current_paragraph and telegram_length(candidate) > limit:
                    fragments.append(current_paragraph)
                    current_paragraph = piece
                else:
                    current_paragraph = candidate
        if current_paragraph:
            fragments.append(current_paragraph)

    chunks: list[str] = []
    current = ""
    for fragment in fragments:
        candidate = f"{current}\n\n{fragment}" if current else fragment
        if current and telegram_length(candidate) > limit:
            chunks.append(current)
            current = fragment
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks or [""]


def make_item(key: str, book_id: str, title: str, body: str) -> dict:
    body = body.strip()
    if not body:
        raise RuntimeError(f"Пустой текст архива: {key}")
    return {"key": key, "book_id": book_id, "title": title, "body": body}


def build_quran_items() -> list[dict]:
    path = FULLTEXTS / "quran" / "surahs.json"
    surahs = json.loads(path.read_text(encoding="utf-8"))
    items = []
    for item in surahs:
        number = int(item["surah"])
        title = f"Сура {number}. {item['title']}"
        raw_lines = item["text"].replace("\r", "").splitlines()
        body = "\n\n".join(line.strip() for line in raw_lines if line.strip())
        items.append(make_item(f"quran:{number}", "quran", title, body))
    if len(items) != 114:
        raise RuntimeError(f"Коран: найдено сур {len(items)}, ожидалось 114")
    return items


def parse_dhammapada() -> list[dict]:
    path = FULLTEXTS / "dhammapada" / "text.txt"
    lines = path.read_text(encoding="utf-8").splitlines()
    chapters: list[dict] = []
    current_number = None
    current_title = ""
    current_verse = None
    verse_lines: list[str] = []
    verses: list[str] = []

    def finish_verse() -> None:
        nonlocal current_verse, verse_lines
        if current_verse is not None:
            text = "\n".join(line.strip() for line in verse_lines if line.strip())
            if text:
                verses.append(f"{current_verse}. {text}")
        current_verse = None
        verse_lines = []

    def finish_chapter() -> None:
        nonlocal verses, current_number, current_title
        finish_verse()
        if current_number is not None:
            chapters.append(make_item(
                f"dhammapada:{current_number}",
                "dhammapada",
                f"Глава {current_number}. {current_title}",
                "\n\n".join(verses),
            ))
        verses = []

    for line in lines:
        heading = re.match(r"^\s*(\d{1,2})\.\s+(.+?)\s*$", line)
        if heading and 1 <= int(heading.group(1)) <= 26:
            finish_chapter()
            current_number = int(heading.group(1))
            current_title = heading.group(2)
            continue
        if current_number is None:
            continue
        verse = re.match(r"^\s*(\d{1,3})\s*$", line)
        if verse:
            finish_verse()
            current_verse = int(verse.group(1))
        elif current_verse is not None:
            verse_lines.append(line)

    finish_chapter()
    if len(chapters) != 26:
        raise RuntimeError(f"Дхаммапада: найдено глав {len(chapters)}, ожидалось 26")
    verse_count = sum(len(re.findall(r"(?m)^\d+\.", item["body"])) for item in chapters)
    if verse_count != 423:
        raise RuntimeError(f"Дхаммапада: найдено строф {verse_count}, ожидалось 423")
    return chapters


def build_bible_items() -> list[dict]:
    folder = FULLTEXTS / "bible"
    items = []
    files = sorted(folder.glob("*.dat"))
    if len(files) != 66:
        raise RuntimeError(f"Библия: найдено книг {len(files)}, ожидалось 66")
    for path in files:
        title = BIBLE_BOOK_TITLES.get(path.name)
        if not title:
            raise RuntimeError(f"Неизвестная книга Библии: {path.name}")
        chapters: dict[int, list[str]] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^#(\d+):(\d+)#(.*)$", line)
            if not match:
                continue
            chapter, verse = int(match.group(1)), int(match.group(2))
            verse_text = clean_markup(match.group(3))
            if verse_text:
                chapters.setdefault(chapter, []).append(f"{verse}. {verse_text}")
        if not chapters:
            raise RuntimeError(f"Не найдены стихи в файле Библии: {path.name}")
        for chapter, verses in sorted(chapters.items()):
            items.append(make_item(
                f"bible:{path.name}:{chapter}",
                "bible",
                f"{title}. Глава {chapter}",
                "\n\n".join(verses),
            ))
    if len(items) != 1189:
        raise RuntimeError(f"Библия: найдено глав {len(items)}, ожидалось 1189")
    return items


def build_gita_items() -> list[dict]:
    folder = FULLTEXTS / "bhagavad_gita"
    items = []
    for path in sorted(folder.glob("chapter-*.txt")):
        raw = path.read_text(encoding="utf-8")
        match = re.search(r"(?m)^Глава\s+(\d+)\s*$", raw)
        if not match:
            raise RuntimeError(f"Не найден номер главы Бхагавад-гиты: {path.name}")
        chapter = int(match.group(1))
        markers = list(re.finditer(r"\|\|(\d+)-(\d+)\|\|", raw))
        if not markers:
            raise RuntimeError(f"Не найдены маркеры стихов Бхагавад-гиты: {path.name}")
        translated: dict[int, list[str]] = {}
        verse_numbers = sorted({int(marker.group(2)) for marker in markers})
        for index, marker in enumerate(markers):
            end = markers[index + 1].start() if index + 1 < len(markers) else len(raw)
            segment = raw[marker.end():end]
            russian = [
                clean_markup(line)
                for line in segment.splitlines()
                if re.search(r"[А-Яа-яЁёѢѣІіѲѳѴѵ]", line)
            ]
            russian = [line for line in russian if line]
            if russian:
                verse_number = int(marker.group(2))
                translated.setdefault(verse_number, []).extend(russian)

        verses = []
        for verse_number in verse_numbers:
            russian = translated.get(verse_number, [])
            if russian:
                verses.append(f"{verse_number}. " + "\n".join(russian))
            else:
                verses.append(
                    f"{verse_number}. [Русский текст стиха отсутствует "
                    "в исходной цифровой транскрипции.]"
                )
        if not verses:
            raise RuntimeError(f"Не извлечён текст главы Бхагавад-гиты {chapter}")
        title_lines = raw[:markers[0].start()].splitlines()
        subtitle = title_lines[1].strip() if len(title_lines) > 1 else ""
        title = f"Глава {chapter}" + (f". {subtitle}" if subtitle else "")
        items.append(make_item(
            f"bhagavad_gita:{chapter}",
            "bhagavad_gita",
            title,
            "\n\n".join(verses),
        ))
    if len(items) != 18:
        raise RuntimeError(f"Бхагавад-гита: найдено глав {len(items)}, ожидалось 18")
    return items


def build_tao_items() -> list[dict]:
    folder = FULLTEXTS / "tao_te_ching"
    items = []
    for path in sorted(folder.glob("chapter-*.txt")):
        match = re.search(r"chapter-(\d+)\.txt$", path.name)
        if not match:
            continue
        number = int(match.group(1))
        body = path.read_text(encoding="utf-8").strip()
        # The historical translation is transcribed as one paragraph; separate
        # complete sentences for comfortable reading without changing wording.
        body = re.sub(r"(?<=[.!?])\s+(?=[А-ЯЁ«„])", "\n\n", body)
        items.append(make_item(
            f"tao_te_ching:{number}",
            "tao_te_ching",
            f"Глава {number}",
            body,
        ))
    if len(items) != 81:
        raise RuntimeError(f"Дао дэ цзин: найдено глав {len(items)}, ожидалось 81")
    return items


def build_book_items(book_id: str) -> list[dict]:
    builders = {
        "quran": build_quran_items,
        "dhammapada": parse_dhammapada,
        "bible": build_bible_items,
        "bhagavad_gita": build_gita_items,
        "tao_te_ching": build_tao_items,
    }
    if book_id not in builders:
        raise RuntimeError(f"Неизвестная книга архива: {book_id}")
    return builders[book_id]()


def archive_key_for_passage(book_id: str, reference: str) -> str | None:
    """Resolve an approved quote reference to the first post of its full chapter or sura."""
    if book_id == "quran":
        match = re.search(r"\bСура\s+(\d+)", reference)
        return f"quran:{int(match.group(1))}" if match else None
    if book_id in {"dhammapada", "bhagavad_gita", "tao_te_ching"}:
        match = re.search(r"\bГлава\s+(\d+)", reference)
        return f"{book_id}:{int(match.group(1))}" if match else None
    if book_id in {"bible", "torah"}:
        chapter_match = re.search(r"\s+(\d+):\d+", reference)
        if not chapter_match:
            return None
        chapter = int(chapter_match.group(1))
        for prefix in sorted(BIBLE_REFERENCE_ALIASES, key=len, reverse=True):
            if reference.startswith(prefix + " "):
                filename = BIBLE_REFERENCE_ALIASES[prefix]
                return f"bible:{filename}:{chapter}"
    return None


def load_map() -> dict:
    if not MAP_PATH.exists():
        return {"schema_version": 1, "channel_username": "", "entries": {}, "index_message_id": None}
    try:
        data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Не удалось прочитать карту архива: {exc}") from exc
    data.setdefault("entries", {})
    return data


def save_map(data: dict) -> None:
    MAP_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = MAP_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(MAP_PATH)


def channel_config() -> tuple[str, str]:
    channel_id = os.environ.get("TELEGRAM_ARCHIVE_CHANNEL_ID", "").strip()
    username = os.environ.get("TELEGRAM_ARCHIVE_CHANNEL_USERNAME", "").strip().lstrip("@")
    if not channel_id or not username:
        raise RuntimeError(
            "Задай GitHub Actions Variables TELEGRAM_ARCHIVE_CHANNEL_ID "
            "и TELEGRAM_ARCHIVE_CHANNEL_USERNAME для публичного архивного канала"
        )
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        raise RuntimeError("TELEGRAM_ARCHIVE_CHANNEL_USERNAME должен быть публичным username без @")
    return channel_id, username


def telegram_api(method: str, payload: dict) -> dict:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Не задан GitHub Secret TELEGRAM_BOT_TOKEN")
    url = f"https://api.telegram.org/bot{token}/{method}"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    for attempt in range(6):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                error_data = json.loads(detail)
            except json.JSONDecodeError:
                error_data = {}
            retry_after = error_data.get("parameters", {}).get("retry_after")
            if exc.code == 429 and retry_after and attempt < 5:
                time.sleep(float(retry_after) + 1)
                continue
            raise RuntimeError(f"Telegram API {method}: HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Не удалось связаться с Telegram ({method}): {exc}") from exc
        if not result.get("ok"):
            raise RuntimeError(f"Telegram API {method} вернул ошибку: {result}")
        return result["result"]
    raise RuntimeError(f"Telegram API {method}: исчерпаны повторы после ограничения частоты")


def check_access() -> int:
    channel_id, _username = channel_config()
    me = telegram_api("getMe", {})
    member = telegram_api("getChatMember", {"chat_id": channel_id, "user_id": me["id"]})
    status = member.get("status")
    can_post = member.get("can_post_messages", status == "creator")
    if status not in {"administrator", "creator"} or not can_post:
        raise RuntimeError(
            f"Бот @{me.get('username', 'unknown')} не может публиковать в архиве: "
            f"status={status}, can_post_messages={can_post}"
        )
    print(f"Доступ подтверждён: @{me.get('username')} — {status}; право публикации есть.")
    return 0


def render_messages(item: dict, expected_count: int | None = None) -> list[str]:
    # Existing Telegram message IDs are permanent navigation targets. During
    # reformatting, tune the chunk limit so the new layout fits the same number
    # of messages instead of deleting or inserting parts.
    if expected_count is None:
        chunks = split_body(item["body"])
    else:
        header = f"КНИГИ МУДРОСТИ\\n\\n{BOOK_LABELS[item['book_id']]}\\n{item['title']}"
        if expected_count > 1:
            header += f"\\nЧасть 1 из {expected_count}"
        max_body_limit = TELEGRAM_LIMIT - telegram_length(header) - 2
        low, high = 300, max_body_limit
        chunks = None
        while low <= high:
            limit = (low + high) // 2
            candidate = split_body(item["body"], limit)
            if len(candidate) == expected_count:
                chunks = candidate
                break
            if len(candidate) > expected_count:
                low = limit + 1
            else:
                high = limit - 1
        if chunks is None:
            # Paragraph boundaries can make the count jump over a target.
            # Check a narrow neighborhood around the binary-search boundary.
            for limit in range(max(300, high - 24), min(max_body_limit, low + 24) + 1):
                candidate = split_body(item["body"], limit)
                if len(candidate) == expected_count:
                    chunks = candidate
                    break
        if chunks is None:
            raise RuntimeError(
                f"Невозможно сохранить {expected_count} частей для {item['key']} "
                "без нарушения границ текста. Нужен ручной план переноса."
            )
    messages = []
    for number, chunk in enumerate(chunks, start=1):
        header = f"КНИГИ МУДРОСТИ\n\n{BOOK_LABELS[item['book_id']]}\n{item['title']}"
        if len(chunks) > 1:
            header += f"\nЧасть {number} из {len(chunks)}"
        message = f"{header}\n\n{chunk}"
        if telegram_length(message) > TELEGRAM_LIMIT:
            raise RuntimeError(f"Сообщение превышает лимит Telegram: {item['key']} / часть {number}")
        messages.append(message)
    return messages


def publish_item(item: dict, map_data: dict, channel_id: str, username: str) -> None:
    entries = map_data.setdefault("entries", {})
    entry = entries.get(item["key"], {})
    if entry.get("complete"):
        return
    messages = render_messages(item)
    sent_ids = entry.setdefault("message_ids", [])
    entry["parts_total"] = len(messages)
    entry["complete"] = False
    entries[item["key"]] = entry
    save_map(map_data)
    for index in range(len(sent_ids), len(messages)):
        result = telegram_api("sendMessage", {
            "chat_id": channel_id,
            "text": messages[index],
            "disable_notification": True,
            "link_preview_options": {"is_disabled": True},
        })
        sent_ids.append(int(result["message_id"]))
        entry["message_ids"] = sent_ids
        entry["url"] = f"https://t.me/{username}/{sent_ids[0]}"
        save_map(map_data)
        time.sleep(PAUSE_SECONDS)
    entry["complete"] = True
    entries[item["key"]] = entry
    save_map(map_data)
    print(f"Архив: {item['key']} — {len(messages)} сообщ. — {entry['url']}")


def edit_telegram_message(method: str, payload: dict) -> bool:
    """Edit a Telegram message; return False only when the requested state is already present."""
    try:
        telegram_api(method, payload)
    except RuntimeError as exc:
        # Telegram's HTTP 400 response is a successful no-op if text and markup
        # already match exactly. Do not suppress any other API/network failure.
        if "message is not modified" in str(exc).lower():
            return False
        raise
    return True


def edit_archive_message(channel_id: str, message_id: int, text: str) -> None:
    edit_telegram_message("editMessageText", {
        "chat_id": channel_id,
        "message_id": message_id,
        "text": text,
        "link_preview_options": {"is_disabled": True},
    })


def reformat_item(item: dict, map_data: dict, channel_id: str, username: str) -> None:
    entry = map_data.get("entries", {}).get(item["key"], {})
    message_ids = list(entry.get("message_ids", []))
    if not entry.get("complete") or not message_ids:
        raise RuntimeError(f"Нельзя безопасно переформатировать незавершённый раздел: {item['key']}")
    messages = render_messages(item, expected_count=len(message_ids))
    if len(messages) < len(message_ids):
        raise RuntimeError(
            f"Новый формат сокращает число сообщений для {item['key']} "
            f"({len(message_ids)} → {len(messages)}). Останавливаюсь, чтобы не оставлять "
            "устаревшие части в архиве."
        )
    if len(messages) != len(message_ids):
        raise RuntimeError(
            f"Для {item['key']} число частей меняется ({len(message_ids)} → {len(messages)}). "
            "Автоматическое добавление частей отключено: оно нарушило бы порядок глав в канале."
        )
    for index, message_id in enumerate(message_ids):
        edit_archive_message(channel_id, int(message_id), messages[index])
        time.sleep(PAUSE_SECONDS)
    entry["message_ids"] = message_ids
    entry["parts_total"] = len(messages)
    entry["complete"] = True
    entry["url"] = f"https://t.me/{username}/{message_ids[0]}"
    map_data["entries"][item["key"]] = entry
    save_map(map_data)
    print(f"Оформление обновлено: {item['key']} — {len(messages)} сообщ.")


def reformat_scope(scope: str) -> int:
    channel_id, username = channel_config()
    map_data = load_map()
    if map_data.get("channel_username", "").lower() != username.lower():
        raise RuntimeError("Username канала не совпадает с картой архива; ничего не меняю.")
    selected = BOOK_ORDER if scope == "all" else (scope,)
    items = [item for book_id in selected for item in build_book_items(book_id)]
    # Preflight the entire selection before editing anything: existing Telegram
    # messages must remain in-place and in chapter order.
    for item in items:
        entry = map_data.get("entries", {}).get(item["key"], {})
        message_ids = entry.get("message_ids", [])
        if not entry.get("complete") or not message_ids:
            raise RuntimeError(f"Нельзя безопасно переформатировать незавершённый раздел: {item['key']}")
        try:
            new_count = len(render_messages(item, expected_count=len(message_ids)))
        except RuntimeError as exc:
            raise RuntimeError(
                f"Предварительная проверка остановлена: {exc} Ничего не изменено."
            ) from exc
        if new_count != len(message_ids):
            raise RuntimeError(
                f"Предварительная проверка остановлена: {item['key']} "
                f"изменит число сообщений ({len(message_ids)} → {new_count}). "
                "Ничего не изменено; требуется отдельный план переноса частей."
            )
    for item in items:
        reformat_item(item, map_data, channel_id, username)
    if all_items_complete(map_data):
        publish_index(map_data, channel_id, username)
    return 0


def all_items_complete(map_data: dict) -> bool:
    """True when every currently rights-approved archive section is published."""
    entries = map_data.get("entries", {})
    for book_id in BOOK_ORDER:
        if book_id not in ARCHIVE_APPROVED_BOOKS:
            continue
        for item in build_book_items(book_id):
            if not entries.get(item["key"], {}).get("complete"):
                return False
    return bool(ARCHIVE_APPROVED_BOOKS)


def publish_index(map_data: dict, channel_id: str, username: str) -> None:
    entries = map_data.get("entries", {})
    targets = [
        ("quran", "Коран", "quran:1"),
        ("dhammapada", "Дхаммапада", "dhammapada:1"),
        ("bible", "Библия", "bible:01-genesis.dat:1"),
        ("torah", "Тора · Пятикнижие", "bible:01-genesis.dat:1"),
        ("bhagavad_gita", "Бхагавад-гита", "bhagavad_gita:1"),
        ("tao_te_ching", "Дао дэ цзин", "tao_te_ching:1"),
    ]
    buttons = []
    for _key, label, target_key in targets:
        entry = entries.get(target_key, {})
        if entry.get("complete") and entry.get("message_ids"):
            buttons.append([{
                "text": label,
                "url": f"https://t.me/{username}/{entry['message_ids'][0]}",
            }])
    text = (
        "КНИГИ МУДРОСТИ — ПОЛНЫЕ ТЕКСТЫ\n\n"
        "Доступные полные тексты публикуются по главам и сурам; ссылки открывают "
        "начало соответствующего раздела. Новые тексты добавляются после проверки прав.\n\n"
        "Тора — первые пять книг Библии. Она не дублируется: обе ссылки ведут "
        "к одним и тем же главам Пятикнижия."
    )
    keyboard = {"inline_keyboard": buttons}
    message_id = map_data.get("index_message_id")
    if message_id:
        edit_telegram_message("editMessageText", {
            "chat_id": channel_id,
            "message_id": message_id,
            "text": text,
            "reply_markup": keyboard,
            "link_preview_options": {"is_disabled": True},
        })
    else:
        result = telegram_api("sendMessage", {
            "chat_id": channel_id,
            "text": text,
            "reply_markup": keyboard,
            "disable_notification": True,
            "link_preview_options": {"is_disabled": True},
        })
        message_id = int(result["message_id"])
        map_data["index_message_id"] = message_id
        save_map(map_data)
    try:
        telegram_api("pinChatMessage", {
            "chat_id": channel_id,
            "message_id": message_id,
            "disable_notification": True,
        })
        print(f"Содержание обновлено и закреплено: https://t.me/{username}/{message_id}")
    except RuntimeError as exc:
        print(f"Содержание опубликовано, но бот не смог закрепить его: {exc}")
        print("Закрепи сообщение с содержанием вручную.")


def preview(scope: str) -> int:
    selected = BOOK_ORDER if scope == "all" else (scope,)
    print("ПРЕДПРОСМОТР ПОЛНОТЕКСТОВОГО АРХИВА")
    total = 0
    for book_id in selected:
        items = build_book_items(book_id)
        total += len(items)
        status = "РАЗРЕШЕНО" if book_id in ARCHIVE_APPROVED_BOOKS else "ЗАБЛОКИРОВАНО ДО ПРОВЕРКИ ПРАВ"
        max_parts = max(len(render_messages(item)) for item in items)
        print(f"{BOOK_LABELS[book_id]}: {len(items)} глав/сур; макс. частей в записи: {max_parts}; {status}")
        print(f"  Первый материал: {items[0]['key']} — {items[0]['title']}")
        print(f"  Последний материал: {items[-1]['key']} — {items[-1]['title']}")
    print(f"Всего в выбранных разделах: {total} глав/сур.")
    print("Предпросмотр не отправлял сообщений в Telegram.")
    return 0


def publish_scope(scope: str) -> int:
    channel_id, username = channel_config()
    map_data = load_map()
    previous_username = map_data.get("channel_username", "")
    if previous_username and previous_username.lower() != username.lower():
        raise RuntimeError(
            f"Карта архива создана для @{previous_username}, а сейчас указан @{username}. "
            "Не смешиваю ссылки разных каналов."
        )
    map_data["channel_username"] = username
    save_map(map_data)
    selected = BOOK_ORDER if scope == "all" else (scope,)
    for book_id in selected:
        items = build_book_items(book_id)
        if book_id not in ARCHIVE_APPROVED_BOOKS:
            print(
                f"ПРОПУСК {BOOK_LABELS[book_id]}: полная перепубликация остановлена "
                "до проверки прав на конкретную цифровую редакцию."
            )
            continue
        for item in items:
            if not map_data.get("entries", {}).get(item["key"], {}).get("complete"):
                publish_item(item, map_data, channel_id, username)
    if all_items_complete(map_data):
        publish_index(map_data, channel_id, username)
    else:
        print("Содержание пока не публикуется: не все пять уникальных текстов готовы.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Полнотекстовый архив Telegram-канала «Книги мудрости»")
    parser.add_argument("--scope", choices=("all",) + BOOK_ORDER, default="all")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--preview", action="store_true", help="Проверить состав архива без публикации")
    action.add_argument("--check-access", action="store_true", help="Проверить права бота в архивном канале")
    action.add_argument("--publish", action="store_true", help="Опубликовать разрешённые полные тексты")
    action.add_argument("--reformat", action="store_true", help="Переформатировать уже опубликованный архив без повторной публикации")
    args = parser.parse_args()
    if args.preview:
        return preview(args.scope)
    if args.check_access:
        return check_access()
    if args.publish:
        return publish_scope(args.scope)
    if args.reformat:
        return reformat_scope(args.scope)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        raise SystemExit(1)
