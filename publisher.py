#!/usr/bin/env python3
"""Publish one approved, attributed passage to the public Telegram channel."""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "passages.json"
STATE_PATH = ROOT / "data" / "state.json"
TZ = ZoneInfo("Europe/Moscow")
CHANNEL_ID = "@koran_bible_tora"
HISTORY_LIMIT = 14
MIN_PASSAGES_PER_BOOK = HISTORY_LIMIT + 1

SCHEDULE_CRONS = {
    "0 6 * * *": (6, "quran"),
    "0 9 * * *": (9, "dhammapada"),
    "0 12 * * *": (12, "bible"),
    "0 14 * * *": (14, "bhagavad_gita"),
    "0 16 * * *": (16, "tao_te_ching"),
    "0 20 * * *": (20, "torah"),
}

BOOKS = {
    "quran": {"name": "КОРАН", "tags": "#Коран #Ислам #СвященныеТексты"},
    "dhammapada": {"name": "ДХАММАПАДА", "tags": "#Дхаммапада #Буддизм #Будда"},
    "bible": {"name": "БИБЛИЯ", "tags": "#Библия #Христианство #СвященныеТексты"},
    "bhagavad_gita": {"name": "БХАГАВАД-ГИТА", "tags": "#БхагавадГита #Индуизм #Кришна"},
    "tao_te_ching": {"name": "ДАО ДЭ ЦЗИН", "tags": "#ДаоДэЦзин #Даосизм #ЛаоЦзы"},
    "torah": {"name": "ТОРА", "tags": "#Тора #Иудаизм #Пятикнижие"},
}


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(f"Не удалось прочитать {path}: {exc}") from exc


def validate_passages(
    data: dict,
    minimum_per_book: int = MIN_PASSAGES_PER_BOOK,
    book_ids: list[str] | None = None,
) -> None:
    if not isinstance(data, dict):
        raise RuntimeError("Корневой объект passages.json должен быть JSON-объектом")

    errors: list[str] = []
    checked_books = book_ids if book_ids is not None else list(BOOKS)
    for book_id in checked_books:
        if book_id not in BOOKS:
            errors.append(f"Неизвестная книга в проверке: {book_id}")
            continue
        entries = data.get(book_id, [])
        if not isinstance(entries, list):
            errors.append(f"{book_id}: ожидался список отрывков")
            continue

        approved = []
        seen_ids: set[str] = set()
        for idx, passage in enumerate(entries, start=1):
            if not isinstance(passage, dict):
                errors.append(f"{book_id}[{idx}]: отрывок должен быть объектом")
                continue
            if passage.get("approved") is not True:
                continue

            required = ("id", "reference", "text", "translation", "source_url", "rights_note")
            missing = [field for field in required if not str(passage.get(field, "")).strip()]
            if missing:
                errors.append(f"{book_id}[{idx}]: approved=true, но нет полей {', '.join(missing)}")
                continue
            passage_id = str(passage["id"])
            if passage_id in seen_ids:
                errors.append(f"{book_id}[{idx}]: повторяется id {passage_id}")
                continue
            seen_ids.add(passage_id)
            if not str(passage["source_url"]).startswith(("https://", "http://")):
                errors.append(f"{book_id}[{idx}]: source_url должен быть HTTP(S)-ссылкой")
                continue
            approved.append(passage)

        if len(approved) < minimum_per_book:
            errors.append(
                f"{BOOKS[book_id]['name']}: проверено и утверждено {len(approved)}, "
                f"нужно минимум {minimum_per_book}"
            )

    if errors:
        raise RuntimeError("Библиотека пока не готова к публикации:\n- " + "\n- ".join(errors))


def choose_passage(book_id: str, passages: dict, state: dict) -> dict:
    entries = [p for p in passages.get(book_id, []) if isinstance(p, dict) and p.get("approved") is True]
    recent = set(state.get("recent", {}).get(book_id, []))
    candidates = [p for p in entries if p["id"] not in recent]
    if not candidates:
        candidates = entries
    if not candidates:
        raise RuntimeError(f"Нет утверждённых отрывков для {book_id}")
    return random.SystemRandom().choice(candidates)


def format_message(book_id: str, passage: dict) -> str:
    book = BOOKS[book_id]
    parts = [
        book["name"],
        passage["reference"],
        passage["text"],
        f"Перевод: {passage['translation']}",
        f"Источник: {passage['source_url']}",
        book["tags"],
    ]
    message = "\n\n".join(parts)
    if len(message) > 4096:
        raise RuntimeError(f"Сообщение длиннее лимита Telegram (4096 символов): {passage['id']}")
    return message


def send_telegram(message: str) -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID", CHANNEL_ID).strip()
    if not token:
        raise RuntimeError("Не задан GitHub Actions secret TELEGRAM_BOT_TOKEN")

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({
        "chat_id": channel_id,
        "text": message,
        "disable_notification": True,
        "link_preview_options": {"is_disabled": True},
    }).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Telegram API вернул HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Не удалось связаться с Telegram: {exc}") from exc

    if not payload.get("ok"):
        raise RuntimeError(f"Telegram API вернул ошибку: {payload}")
    return int(payload["result"]["message_id"])


def resolve_schedule(cron: str) -> tuple[int, str]:
    try:
        return SCHEDULE_CRONS[cron]
    except KeyError as exc:
        raise RuntimeError(f"Неизвестное расписание GitHub Actions: {cron!r}") from exc


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def publish(book_id: str, slot_key: str, dry_run: bool = False) -> int:
    if book_id not in BOOKS:
        raise RuntimeError(f"Неизвестная книга: {book_id}")

    state = read_json(STATE_PATH, {"published_slots": [], "recent": {}, "telegram_message_ids": []})
    if slot_key in state.get("published_slots", []):
        print(f"Слот {slot_key} уже отмечен как опубликованный; повтор пропущен.")
        return 0

    passages = read_json(DATA_PATH, {})
    # A preview or one publication must not depend on the readiness of other books.
    validate_passages(passages, book_ids=[book_id])
    passage = choose_passage(book_id, passages, state)
    message = format_message(book_id, passage)

    if dry_run:
        print(message)
        return 0

    message_id = send_telegram(message)
    state.setdefault("published_slots", []).append(slot_key)
    state["published_slots"] = state["published_slots"][-100:]
    state.setdefault("recent", {}).setdefault(book_id, []).append(passage["id"])
    state["recent"][book_id] = state["recent"][book_id][-HISTORY_LIMIT:]
    state.setdefault("telegram_message_ids", []).append(message_id)
    state["telegram_message_ids"] = state["telegram_message_ids"][-100:]
    save_state(state)
    print(f"Опубликовано: {BOOKS[book_id]['name']} / {passage['reference']} / {slot_key}")
    return 0


def check_telegram_access() -> int:
    """Verify bot token and channel posting rights without sending a message."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID", CHANNEL_ID).strip()
    if not token:
        raise RuntimeError("Не задан GitHub Actions secret TELEGRAM_BOT_TOKEN")

    def api(method: str, payload: dict | None = None) -> dict:
        url = f"https://api.telegram.org/bot{token}/{method}"
        body = json.dumps(payload or {}).encode("utf-8")
        request = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram API {method}: HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Не удалось связаться с Telegram ({method}): {exc}") from exc
        if not result.get("ok"):
            raise RuntimeError(f"Telegram API {method} вернул ошибку: {result}")
        return result["result"]

    me = api("getMe")
    member = api("getChatMember", {"chat_id": channel_id, "user_id": me["id"]})
    status = member.get("status")
    can_post = member.get("can_post_messages", status == "creator")
    if status not in ("administrator", "creator") or not can_post:
        raise RuntimeError(
            f"Бот @{me.get('username', 'unknown')} найден, но не имеет права публикации "
            f"в {channel_id}. Статус: {status}; can_post_messages: {can_post}"
        )
    print(
        f"Доступ подтверждён: @{me.get('username')} — {status}, "
        f"право публикации в {channel_id} есть. Токен не выводился."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Публикатор канала «Книги мудрости»")
    parser.add_argument("--dry-run", action="store_true", help="Показать публикацию, не отправляя её")
    parser.add_argument("--check-access", action="store_true", help="Проверить токен и права бота без публикации")
    parser.add_argument("--book", choices=sorted(BOOKS), help="Книга для ручного запуска")
    parser.add_argument("--cron", help="Точное выражение cron из события GitHub Actions")
    args = parser.parse_args()

    if args.check_access:
        return check_telegram_access()

    now = datetime.now(TZ)
    if args.cron:
        scheduled_hour, book_id = resolve_schedule(args.cron)
        slot_key = f"{now:%Y-%m-%d}-{scheduled_hour:02d}:00"
    elif args.book:
        book_id = args.book
        slot_key = f"manual-{now.isoformat(timespec='minutes')}-{book_id}"
    else:
        raise RuntimeError("Укажи --cron для расписания или --book для ручного запуска")

    return publish(book_id, slot_key, dry_run=args.dry_run)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        raise SystemExit(1)
