#!/usr/bin/env python3
"""Publish one approved, attributed passage to the public Telegram channel."""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from archive_publisher import archive_key_for_passage

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "passages.json"
STATE_PATH = ROOT / "data" / "state.json"
ARCHIVE_MAP_PATH = ROOT / "data" / "archive_message_map.json"
TZ = ZoneInfo("Europe/Moscow")
CHANNEL_ID = "@koran_bible_tora"
HISTORY_LIMIT = 7
MIN_PASSAGES_PER_THEME = 2
MIN_PASSAGES_PER_BOOK = 15

# GitHub cron is UTC; values are Moscow publication hours.
# Six fixed daily slots, one distinct scripture per slot.
SCHEDULE_CRONS = {
    "0 6 * * *": (9, "quran"),
    "0 8 * * *": (11, "dhammapada"),
    "0 10 * * *": (13, "bible"),
    "0 12 * * *": (15, "torah"),
    "0 15 * * *": (18, "bhagavad_gita"),
    "0 18 * * *": (21, "tao_te_ching"),
}

BOOKS = {
    "quran": {"name": "КОРАН", "tags": "#Коран #Ислам #СвященныеТексты"},
    "dhammapada": {"name": "ДХАММАПАДА", "tags": "#Дхаммапада #Буддизм #Будда"},
    "bible": {"name": "БИБЛИЯ", "tags": "#Библия #Христианство #СвященныеТексты"},
    "bhagavad_gita": {"name": "БХАГАВАД-ГИТА", "tags": "#БхагавадГита #Индуизм #Кришна"},
    "tao_te_ching": {"name": "ДАО ДЭ ЦЗИН", "tags": "#ДаоДэЦзин #Даосизм #ЛаоЦзы"},
    "torah": {"name": "ТОРА", "tags": "#Тора #Иудаизм #Пятикнижие"},
}

# One shared editorial theme for all six daily publications.
DAILY_THEMES = (
    ("compassion", "Сострадание"),
    ("patience", "Терпение"),
    ("impermanence", "Непостоянство и смерть"),
    ("non_attachment", "Свобода от привязанностей"),
    ("truth", "Правда и честность"),
    ("wisdom", "Мудрость"),
    ("peace", "Покой и радость"),
)
THEME_LABELS = dict(DAILY_THEMES)
DAILY_START_HOUR = 8
DAILY_END_HOUR = 22
DAILY_MINUTE_STEP = 5


def theme_for_day(day: date) -> tuple[str, str]:
    """Return the same theme for every post on a given weekday."""
    return DAILY_THEMES[day.weekday()]


def build_daily_plan(day: date) -> list[dict]:
    """Create a reproducible random plan: six books, six distinct hours, Moscow time."""
    rng = random.Random(f"knigi-mudrosti:{day.isoformat()}")
    order = list(BOOKS)
    offset = day.toordinal() % len(order)
    order = order[offset:] + order[:offset]
    hours = sorted(rng.sample(range(DAILY_START_HOUR, DAILY_END_HOUR + 1), len(order)))
    theme_id, theme_label = theme_for_day(day)
    plan = []
    for book_id, hour in zip(order, hours):
        minute = 0 if hour == DAILY_END_HOUR else rng.randrange(60 // DAILY_MINUTE_STEP) * DAILY_MINUTE_STEP
        scheduled_at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ)
        plan.append({
            "book_id": book_id,
            "scheduled_at": scheduled_at,
            "theme_id": theme_id,
            "theme_label": theme_label,
            "slot_key": f"{day.isoformat()}-{hour:02d}:{minute:02d}-{book_id}",
        })
    return plan


def next_due_publication(now: datetime, state: dict) -> dict | None:
    """Find the oldest due slot that has not already been published."""
    local_now = now.astimezone(TZ)
    published = set(state.get("published_slots", []))
    skipped = set(state.get("skipped_slots", []))
    for item in build_daily_plan(local_now.date()):
        if item["scheduled_at"] <= local_now and item["slot_key"] not in published and item["slot_key"] not in skipped:
            return item
    return None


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

    if book_ids is None:
        for book_id in checked_books:
            approved = [
                item for item in data.get(book_id, [])
                if isinstance(item, dict) and item.get("approved") is True
            ]
            for item in approved:
                themes = item.get("themes")
                if not isinstance(themes, list) or not themes:
                    errors.append(f"{book_id}/{item.get('id', '?')}: нет тематических меток")
                    continue
                unknown = [theme for theme in themes if theme not in THEME_LABELS]
                if unknown:
                    errors.append(
                        f"{book_id}/{item.get('id', '?')}: неизвестные темы {', '.join(map(str, unknown))}"
                    )
            for theme_id, theme_label in DAILY_THEMES:
                count = sum(
                    isinstance(item.get("themes"), list) and theme_id in item["themes"]
                    for item in approved
                )
                if count < MIN_PASSAGES_PER_THEME:
                    errors.append(
                        f"{BOOKS[book_id]['name']}: по теме «{theme_label}» только {count}; "
                        f"нужно минимум {MIN_PASSAGES_PER_THEME}"
                    )
        if errors:
            raise RuntimeError("Тематическая библиотека пока не готова:\n- " + "\n- ".join(errors))


class NoEligiblePassage(RuntimeError):
    """No unused, theme-matched passage is available for a scheduled slot."""


def choose_passage(book_id: str, passages: dict, state: dict, theme_id: str | None = None) -> dict:
    entries = [p for p in passages.get(book_id, []) if isinstance(p, dict) and p.get("approved") is True]
    if theme_id:
        entries = [p for p in entries if theme_id in p.get("themes", [])]
    recent = set(state.get("recent", {}).get(book_id, []))
    candidates = [p for p in entries if p["id"] not in recent]
    if not candidates:
        if theme_id:
            raise NoEligiblePassage(
                f"Нет неиспользованного отрывка для {book_id} по теме «{THEME_LABELS.get(theme_id, theme_id)}»"
            )
        raise RuntimeError(f"Нет неиспользованных утверждённых отрывков для {book_id}")
    return random.SystemRandom().choice(candidates)


def format_message(book_id: str, passage: dict, theme_id: str | None = None) -> str:
    book = BOOKS[book_id]
    parts = [book["name"]]
    if theme_id:
        parts.append(f"Тема дня: {THEME_LABELS[theme_id]}")
    parts.extend([
        passage["reference"],
        passage["text"],
    ])
    message = "\n\n".join(parts)
    if len(message) > 4096:
        raise RuntimeError(f"Сообщение длиннее лимита Telegram (4096 символов): {passage['id']}")
    return message


def archive_reply_markup(book_id: str, passage: dict) -> dict | None:
    """Return a direct link to the corresponding full-text chapter when available."""
    username = os.environ.get("TELEGRAM_ARCHIVE_CHANNEL_USERNAME", "").strip().lstrip("@")
    if not username or not ARCHIVE_MAP_PATH.exists():
        return None
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        raise RuntimeError("Некорректный TELEGRAM_ARCHIVE_CHANNEL_USERNAME")
    archive_map = read_json(ARCHIVE_MAP_PATH, {})
    mapped_username = str(archive_map.get("channel_username", "")).strip().lstrip("@")
    if mapped_username and mapped_username.lower() != username.lower():
        raise RuntimeError(
            f"Карта архива относится к @{mapped_username}, а переменная указывает @{username}"
        )
    key = archive_key_for_passage(book_id, passage.get("reference", ""))
    if not key:
        return None
    entry = archive_map.get("entries", {}).get(key, {})
    message_ids = entry.get("message_ids", [])
    if not entry.get("complete") or not message_ids:
        return None
    url = f"https://t.me/{username}/{int(message_ids[0])}"
    return {"inline_keyboard": [[{"text": "Перейти к писанию", "url": url}]]}


def send_telegram(message: str, reply_markup: dict | None = None) -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID", CHANNEL_ID).strip()
    if not token:
        raise RuntimeError("Не задан GitHub Actions secret TELEGRAM_BOT_TOKEN")

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": channel_id,
        "text": message,
        "disable_notification": True,
        "link_preview_options": {"is_disabled": True},
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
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


def publish(book_id: str, slot_key: str, dry_run: bool = False, theme_id: str | None = None) -> int:
    if book_id not in BOOKS:
        raise RuntimeError(f"Неизвестная книга: {book_id}")

    state = read_json(STATE_PATH, {"published_slots": [], "recent": {}, "telegram_message_ids": []})
    if slot_key in state.get("published_slots", []) or slot_key in state.get("skipped_slots", []):
        print(f"Слот {slot_key} уже обработан; повтор пропущен.")
        return 0

    passages = read_json(DATA_PATH, {})
    # A preview or one publication must not depend on the readiness of other books.
    validate_passages(passages, book_ids=[book_id])
    passage = choose_passage(book_id, passages, state, theme_id=theme_id)
    message = format_message(book_id, passage, theme_id=theme_id)

    if dry_run:
        print(message)
        return 0

    reply_markup = archive_reply_markup(book_id, passage)
    message_id = send_telegram(message, reply_markup=reply_markup)
    state.setdefault("published_slots", []).append(slot_key)
    state["published_slots"] = state["published_slots"][-100:]
    state.setdefault("recent", {}).setdefault(book_id, []).append(passage["id"])
    state["recent"][book_id] = state["recent"][book_id][-HISTORY_LIMIT:]
    state.setdefault("telegram_message_ids", []).append(message_id)
    state["telegram_message_ids"] = state["telegram_message_ids"][-100:]
    save_state(state)
    print(f"Опубликовано: {BOOKS[book_id]['name']} / {passage['reference']} / {slot_key}")
    return 0



def preview_daily(day: date | None = None) -> int:
    """Preview the complete six-post daily plan without sending or writing state."""
    plan_day = day or datetime.now(TZ).date()
    passages = read_json(DATA_PATH, {})
    validate_passages(passages)
    state = read_json(STATE_PATH, {"recent": {}})
    print(f"ПРЕДПРОСМОТР: {plan_day.isoformat()} / тема: {theme_for_day(plan_day)[1]}")
    for item in build_daily_plan(plan_day):
        passage = choose_passage(
            item["book_id"], passages, state, theme_id=item["theme_id"]
        )
        print(
            f"\n===== {item['scheduled_at']:%Y-%m-%d %H:%M %Z} / "
            f"{BOOKS[item['book_id']]['name']} =====\n"
        )
        print(format_message(item["book_id"], passage, theme_id=item["theme_id"]))
    print("\nПредпросмотр завершён. Ничего не отправлено в Telegram.")
    return 0


def publish_due(now: datetime | None = None) -> int:
    """Skip every stale slot at once, then publish the latest slot still within its grace period."""
    local_now = now.astimezone(TZ) if now else datetime.now(TZ)
    state = read_json(
        STATE_PATH,
        {"published_slots": [], "skipped_slots": [], "recent": {}, "telegram_message_ids": []},
    )
    published = set(state.get("published_slots", []))
    skipped = set(state.get("skipped_slots", []))
    due = [
        item for item in build_daily_plan(local_now.date())
        if item["scheduled_at"] <= local_now
        and item["slot_key"] not in published
        and item["slot_key"] not in skipped
    ]
    if not due:
        print("Сейчас нет неопубликованного слота.")
        return 0

    grace = 30 * 60
    stale = [
        item for item in due
        if (local_now - item["scheduled_at"]).total_seconds() > grace
    ]
    if stale:
        skipped_slots = state.setdefault("skipped_slots", [])
        skipped_slots.extend(item["slot_key"] for item in stale)
        state["skipped_slots"] = list(dict.fromkeys(skipped_slots))[-100:]
        save_state(state)
        for item in stale:
            print(f"Слот {item['slot_key']} пропущен: опоздание больше 30 минут.")

    current = [
        item for item in due
        if (local_now - item["scheduled_at"]).total_seconds() <= grace
    ]
    if not current:
        return 0

    # If a runner wakes up late, discard the backlog and publish only the nearest current slot.
    item = max(current, key=lambda candidate: candidate["scheduled_at"])
    try:
        return publish(
            item["book_id"],
            item["slot_key"],
            theme_id=item["theme_id"],
        )
    except NoEligiblePassage as exc:
        state.setdefault("skipped_slots", []).append(item["slot_key"])
        state["skipped_slots"] = list(dict.fromkeys(state["skipped_slots"]))[-100:]
        save_state(state)
        print(f"Слот {item['slot_key']} пропущен: {exc}")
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
    parser.add_argument("--cron", help="Устаревший статический слот cron (для совместимости)")
    parser.add_argument("--daily", action="store_true", help="Опубликовать один созревший слот ежедневного плана")
    parser.add_argument("--show-plan", action="store_true", help="Показать случайное расписание на дату, без публикации")
    parser.add_argument("--preview-daily", action="store_true", help="Показать все шесть публикаций на день без отправки")
    parser.add_argument("--date", help="Дата для --show-plan или --preview-daily в формате YYYY-MM-DD")
    args = parser.parse_args()

    if args.check_access:
        return check_telegram_access()

    now = datetime.now(TZ)
    if args.preview_daily:
        plan_day = date.fromisoformat(args.date) if args.date else now.date()
        return preview_daily(plan_day)
    if args.show_plan:
        plan_day = date.fromisoformat(args.date) if args.date else now.date()
        for item in build_daily_plan(plan_day):
            print(
                f"{item['scheduled_at']:%Y-%m-%d %H:%M %Z} — "
                f"{BOOKS[item['book_id']]['name']} — тема: {item['theme_label']}"
            )
        return 0
    if args.daily:
        return publish_due(now)
    if args.cron:
        scheduled_hour, book_id = resolve_schedule(args.cron)
        slot_key = f"{now:%Y-%m-%d}-{scheduled_hour:02d}:00-{book_id}"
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
