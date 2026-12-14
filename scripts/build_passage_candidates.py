#!/usr/bin/env python3
"""Create unapproved excerpt candidates from the imported full-text corpus.

This script never approves text and never publishes to Telegram. Every generated
record is a draft that needs editorial and rights review.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FULLTEXTS = ROOT / "data" / "fulltexts"
OUTPUT = ROOT / "data" / "passage_candidates.json"
MIN_DRAFTS = 15
MAX_CHARS = 650

BIBLE_BOOK_TITLES = {
    "01-genesis": "Бытие", "02-exodus": "Исход", "03-leviticus": "Левит",
    "04-numbers": "Числа", "05-deuteronomy": "Второзаконие",
    "06-joshua": "Книга Иисуса Навина", "07-judges": "Книга Судей", "08-ruth": "Руфь",
    "09-1samuel": "Первая книга Царств", "10-2samuel": "Вторая книга Царств",
    "11-1kings": "Третья книга Царств", "12-2kings": "Четвёртая книга Царств",
    "13-1chronicles": "Первая книга Паралипоменон", "14-2chronicles": "Вторая книга Паралипоменон",
    "16-ezra": "Ездра", "17-nehemiah": "Неемия", "21-esther": "Есфирь", "22-job": "Иов",
    "23-psalms": "Псалтирь", "24-proverbs": "Притчи Соломона", "25-ecclesiastes": "Екклесиаст",
    "26-songofsolomon": "Песнь Песней", "29-isaiah": "Исаия", "30-jeremiah": "Иеремия",
    "31-lamentations": "Плач Иеремии", "34-ezekiel": "Иезекииль", "35-daniel": "Даниил",
    "36-hosea": "Осия", "37-joel": "Иоиль", "38-amos": "Амос", "39-obadiah": "Авдий",
    "40-jonah": "Иона", "41-micah": "Михей", "42-nahum": "Наум", "43-habakkuk": "Аввакум",
    "44-zephaniah": "Софония", "45-haggai": "Аггей", "46-zechariah": "Захария",
    "47-malachi": "Малахия", "52-matthew": "От Матфея", "53-mark": "От Марка",
    "54-luke": "От Луки", "55-john": "От Иоанна", "56-acts": "Деяния Апостолов",
    "57-james": "Послание Иакова", "58-1peter": "Первое послание Петра",
    "59-2peter": "Второе послание Петра", "60-1john": "Первое послание Иоанна",
    "61-2john": "Второе послание Иоанна", "62-3john": "Третье послание Иоанна",
    "63-jude": "Послание Иуды", "64-romans": "Послание к Римлянам",
    "65-1corinthians": "Первое послание к Коринфянам",
    "66-2corinthians": "Второе послание к Коринфянам",
    "67-galatians": "Послание к Галатам", "68-ephesians": "Послание к Ефесянам",
    "69-philippians": "Послание к Филиппийцам", "70-colossians": "Послание к Колоссянам",
    "71-1thessalonians": "Первое послание к Фессалоникийцам",
    "72-2thessalonians": "Второе послание к Фессалоникийцам",
    "73-1timothy": "Первое послание к Тимофею", "74-2timothy": "Второе послание к Тимофею",
    "75-titus": "Послание к Титу", "76-philemon": "Послание к Филимону",
    "77-hebrews": "Послание к Евреям", "78-revelation": "Откровение Иоанна Богослова",
}


def strip_braced_notes(value: str) -> str:
    """Drop balanced {editorial notes}; preserve ordinary text outside braces."""
    output: list[str] = []
    depth = 0
    for char in value:
        if char == "{":
            depth += 1
            continue
        if char == "}" and depth:
            depth -= 1
            continue
        if depth == 0:
            output.append(char)
    return "".join(output)


def clean_text(value: str) -> str:
    value = html.unescape(value)
    value = re.sub(r"<[^>]+>", "", value)
    value = value.replace("\u00a0", " ")
    value = re.sub(r"[\t ]+", " ", value)
    value = re.sub(r" *\n *", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def make_candidate(
    book: str,
    candidate_id: str,
    reference: str,
    text: str,
    translation: str,
    source_url: str,
    rights_note: str,
) -> dict:
    cleaned = clean_text(text)
    flags = []
    if re.search(r"\?\s*\?", cleaned):
        flags.append("source_contains_question_mark_artifacts")
    if re.search(r"\{[^{}]*\}", cleaned):
        flags.append("contains_braced_editorial_note")
    if len(cleaned) > 900:
        flags.append("check_excerpt_length")
    return {
        "id": candidate_id,
        "reference": reference,
        "text": cleaned,
        "translation": translation,
        "source_url": source_url,
        "rights_note": rights_note,
        "review_flags": flags,
        "approved": False,
    }


def evenly_spaced(items: list[dict], limit: int) -> list[dict]:
    """Choose a representative spread across the full source, not its opening."""
    if len(items) <= limit:
        return list(items)
    if limit <= 1:
        return [items[0]]
    indexes = [round(i * (len(items) - 1) / (limit - 1)) for i in range(limit)]
    return [items[index] for index in indexes]


def pack_numbered_records(records: list[dict], max_chars: int = MAX_CHARS) -> list[tuple[str, str]]:
    """Pack adjacent numbered units from one chapter into compact draft excerpts."""
    output: list[tuple[str, str]] = []
    group: list[dict] = []

    def flush() -> None:
        nonlocal group
        if not group:
            return
        texts = [str(item["text"]).strip() for item in group if str(item["text"]).strip()]
        combined = " ".join(texts)
        if len(combined) >= 55:
            first, last = group[0], group[-1]
            start_num, end_num = first["number"], last["number"]
            number_range = str(start_num) if start_num == end_num else f"{start_num}–{end_num}"
            mode = first.get("reference_mode", "chapter")
            label = first["chapter_label"]
            if mode == "sura":
                reference = f"{label}, аяты {number_range}"
            elif mode == "stanza":
                reference = f"{label}, строфы {number_range}"
            elif mode == "gita":
                reference = f"{label}, стихи {number_range}"
            else:
                reference = f"{label} {first['chapter']}:{number_range}"
            output.append((reference, combined))
        group = []

    for item in records:
        if group:
            prev = group[-1]
            same_chapter = item["chapter"] == prev["chapter"]
            expected_next = item["number"] == prev["number"] + 1
            too_long = len(" ".join([x["text"] for x in group] + [item["text"]])) > max_chars
            if not same_chapter or not expected_next or too_long:
                flush()
        group.append(item)
    flush()
    return output



def append_quran_record(
    records: list[dict],
    sura_number: int,
    sura_name: str,
    verse_number: int,
    text: str,
) -> None:
    """Merge source lines carrying the same canonical ayah number."""
    if (
        records
        and records[-1]["chapter"] == sura_number
        and records[-1]["number"] == verse_number
    ):
        records[-1]["text"] = (records[-1]["text"] + " " + text).strip()
        return
    records.append({
        "chapter": sura_number,
        "chapter_label": f"Сура {sura_number} «{sura_name}»",
        "reference_mode": "sura",
        "number": verse_number,
        "text": text,
    })


def parse_quran() -> list[dict]:
    source = FULLTEXTS / "quran" / "koran_sab.txt"
    raw = source.read_text(encoding="utf-8")
    records: list[dict] = []
    current_sura = None
    current_name = ""
    for line in raw.splitlines():
        line = line.strip("\u0014\u0015 \t\r")
        sura = re.match(r"^Сура\s+(\d+)\s+(.+)$", line)
        if sura:
            current_sura = int(sura.group(1))
            current_name = sura.group(2).strip()
            continue
        verse = re.match(r"^(?:(\d+)\((\d+)\)|\((\d+)\)|(\d+))\.\s*(.+)$", line)
        if verse and current_sura is not None:
            number = next(int(x) for x in verse.groups()[:4] if x is not None)
            if verse.group(2):
                number = int(verse.group(2))
            elif verse.group(3):
                number = int(verse.group(3))
            text = clean_text(strip_braced_notes(verse.group(5)))
            if text:
                append_quran_record(records, current_sura, current_name, number, text)
    grouped = pack_numbered_records(records, 500)
    return [
        make_candidate(
            "quran", f"quran-draft-{i:03d}", ref, text,
            "Г. С. Саблуков, первое издание 1877; цифровой текст по изданию 1907",
            "https://lib.ru/RELIGION/ISLAM/koran_sab.txt?format=_Ascii.txt",
            "ЧЕРНОВИК: Lib.ru помечает перевод как общественное достояние; сверить транскрипцию и атрибуцию.",
        )
        for i, (ref, text) in enumerate(grouped, 1)
    ]


def parse_dhammapada() -> list[dict]:
    source = FULLTEXTS / "dhammapada" / "text.txt"
    lines = source.read_text(encoding="utf-8").splitlines()
    records: list[dict] = []
    chapter = 0
    chapter_title = ""
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        heading = re.match(r"^(\d+)\.\s+(.+)$", line)
        if heading:
            chapter = int(heading.group(1))
            chapter_title = heading.group(2).strip()
            i += 1
            continue
        verse = re.fullmatch(r"(\d+)", line)
        if verse and chapter:
            number = int(verse.group(1))
            body: list[str] = []
            i += 1
            while i < len(lines):
                nxt = lines[i].strip()
                if re.fullmatch(r"\d+", nxt) or re.match(r"^\d+\.\s+", nxt):
                    break
                if nxt:
                    body.append(nxt)
                i += 1
            text = clean_text("\n".join(body))
            if text:
                records.append({
                    "chapter": chapter,
                    "chapter_label": f"Глава {chapter} «{chapter_title}»",
                    "reference_mode": "stanza",
                    "number": number,
                    "text": text,
                })
            continue
        i += 1
    grouped = pack_numbered_records(records, 520)
    return [
        make_candidate(
            "dhammapada", f"dhammapada-draft-{i:03d}", ref, text,
            "Бхиккху Суджато; русский перевод Буддийского культурного центра (Армения), 2026",
            "https://buddhistcenterarmenia.com/dhammapada.php?lang=ru",
            "ЧЕРНОВИК: источник указывает CC0; перед публикацией сверить строфы, перевод и атрибуцию.",
        )
        for i, (ref, text) in enumerate(grouped, 1)
    ]


def parse_bible_files(filenames: list[str], book_id: str, prefix: str) -> list[dict]:
    output: list[dict] = []
    for filename in filenames:
        path = FULLTEXTS / "bible" / filename
        if not path.exists():
            continue
        stem = path.stem
        title = BIBLE_BOOK_TITLES.get(stem, stem)
        records = []
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^#(\d+):(\d+)#(.*)$", line)
            if not match:
                continue
            chapter, verse = int(match.group(1)), int(match.group(2))
            text = clean_text(match.group(3))
            if text:
                records.append({
                    "chapter": chapter,
                    "chapter_label": title,
                    "number": verse,
                    "text": text,
                })
        grouped = pack_numbered_records(records, 600)
        # Pick four excerpts distributed across the whole book rather than the opening chapters.
        for n, (reference, passage_text) in enumerate(evenly_spaced(grouped, 4), 1):
            output.append(make_candidate(
                book_id, f"{prefix}-{stem}-{n:02d}", reference, passage_text,
                "Русский Синодальный перевод",
                "https://github.com/onlydotbible/rst#readme",
                "ЧЕРНОВИК: eBible.org относит Синодальный перевод к Public Domain; сверить точное совпадение цифровой редакции с опубликованным источником и сохранить атрибуцию.",
            ))
    return output


def parse_bible_and_torah() -> tuple[list[dict], list[dict]]:
    bible_dir = FULLTEXTS / "bible"
    manifest = json.loads((bible_dir / "manifest.json").read_text(encoding="utf-8"))
    filenames = manifest.get("books", [])
    bible = parse_bible_files(filenames, "bible", "bible-draft")
    torah = parse_bible_files(filenames[:5], "torah", "torah-draft")
    return bible, torah


def parse_gita_verse_records(content: str, chapter: int) -> list[dict]:
    """Extract Russian Petrov verse text, excluding bracketed translator notes."""
    marker = re.compile(r"\|\|(\d+)-(\d+)\|\|")
    markers = list(marker.finditer(content))
    records = []
    for idx, match in enumerate(markers):
        end = markers[idx + 1].start() if idx + 1 < len(markers) else len(content)
        segment = clean_text(strip_braced_notes(content[match.end():end]))
        cyrillic = len(re.findall(r"[А-Яа-яЁё]", segment))
        letters = len(re.findall(r"[A-Za-zА-Яа-яЁё]", segment))
        if cyrillic < 35 or not letters or cyrillic / letters < 0.60:
            continue
        records.append({
            "chapter": chapter,
            "chapter_label": f"Глава {chapter}",
            "reference_mode": "gita",
            "number": int(match.group(2)),
            "text": segment,
        })
    return records


def parse_gita() -> list[dict]:
    candidates: list[dict] = []
    for path in sorted((FULLTEXTS / "bhagavad_gita").glob("chapter-*.txt")):
        chapter_match = re.search(r"chapter-(\d+)", path.name)
        if not chapter_match:
            continue
        chapter = int(chapter_match.group(1))
        content = path.read_text(encoding="utf-8")
        records = parse_gita_verse_records(content, chapter)
        for n, (reference, passage_text) in enumerate(pack_numbered_records(records, 600), 1):
            candidates.append(make_candidate(
                "bhagavad_gita", f"gita-draft-{chapter:02d}-{n:02d}",
                reference, passage_text,
                "Александр Андреевич Петров; перевод с английского перевода Чарльза Уилкинса; русское издание 1788 года",
                "https://www.mygita.ru/book/24",
                "ЧЕРНОВИК: каталог РНБ подтверждает издание 1788 года и переводчика А. А. Петрова (1760–1793). Проверить полный текст, авторские примечания и транскрипцию цифровой копии.",
            ))
    return candidates


def split_sentences(text: str) -> list[str]:
    text = clean_text(text.replace("\n", " "))
    # Protect common Russian abbreviations so their dots are not treated as ends.
    abbreviations = (
        r"\bт\.\s*е\.",
        r"\bт\.\s*к\.",
        r"\bи\s+т\.\s*д\.",
        r"\bи\s+т\.\s*п\.",
        r"\bт\.\s*н\.",
        r"\bт\.\s*о\.",
    )
    sentinel = "\uE000"
    for pattern in abbreviations:
        text = re.sub(pattern, lambda match: match.group(0).replace(".", sentinel), text, flags=re.IGNORECASE)
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [part.replace(sentinel, ".").strip() for part in parts if part.strip()]


def parse_tao() -> list[dict]:
    manifest = json.loads((FULLTEXTS / "tao_te_ching" / "manifest.json").read_text(encoding="utf-8"))
    candidates: list[dict] = []
    for chapter in manifest.get("chapters", []):
        path = FULLTEXTS / "tao_te_ching" / chapter["file"]
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8")
        lines = content.splitlines()
        if lines:
            content = "\n".join(lines[1:]) if len(lines) > 1 else content
        sentences = split_sentences(content)
        chunks: list[str] = []
        current = ""
        for sentence in sentences:
            proposed = (current + " " + sentence).strip()
            if current and len(proposed) > MAX_CHARS:
                if len(current) >= 80:
                    chunks.append(current)
                current = sentence
            else:
                current = proposed
        if current and len(current) >= 80:
            chunks.append(current)
        for n, chunk in enumerate(chunks, 1):
            candidates.append(make_candidate(
                "tao_te_ching", f"tao-draft-{chapter['number']:02d}-{n:02d}",
                f"Глава {chapter['number']}" if len(chunks) == 1 else f"Глава {chapter['number']}, фрагмент {n}",
                chunk, "Архимандрит Даниил (Д. П. Сивиллов), перевод 1828 года",
                chapter.get("url", "https://daodejing.ru/ru/translations/sivillov"),
                "ЧЕРНОВИК: переводчик умер в 1877 году; проверить текст опубликованной транскрипции и редакционные изменения сайта.",
            ))
    return candidates


def build_candidates() -> dict[str, list[dict]]:
    bible, torah = parse_bible_and_torah()
    return {
        "quran": parse_quran(),
        "dhammapada": parse_dhammapada(),
        "bible": bible,
        "bhagavad_gita": parse_gita(),
        "tao_te_ching": parse_tao(),
        "torah": torah,
    }



BOOK_NAMES = {
    "quran": "Коран",
    "dhammapada": "Дхаммапада",
    "bible": "Библия",
    "bhagavad_gita": "Бхагавад-гита",
    "tao_te_ching": "Дао дэ цзин",
    "torah": "Тора",
}

FLAG_LABELS = {
    "source_contains_question_mark_artifacts": "В исходной транскрипции есть артефакт «? ?» — нужно сверить с оригиналом.",
    "contains_braced_editorial_note": "В тексте есть пояснение в фигурных скобках.",
    "check_excerpt_length": "Проверить длину фрагмента и контекст.",
}


def render_review_markdown(batch: dict[str, list[dict]]) -> str:
    lines = [
        "# Подборка отрывков для ручной проверки",
        "",
        "> Все приведённые ниже фрагменты — черновики. Ни один не утверждён для публикации. "
        "Проверить точность, границы, контекст, ссылку и права.",
        "",
    ]
    for book_id, entries in batch.items():
        lines.extend([f"## {BOOK_NAMES.get(book_id, book_id)}", ""])
        for number, entry in enumerate(entries, 1):
            lines.extend([
                f"### {number}. {entry['reference']}",
                "",
                f"- ID: {entry['id']}",
                f"- Перевод: {entry['translation']}",
                f"- Источник: {entry['source_url']}",
                f"- Предварительная заметка о правах: {entry['rights_note']}",
                "- Статус: approved: false",
            ])
            flags = entry.get("review_flags", [])
            if flags:
                lines.append("- Предупреждения:")
                for flag in flags:
                    lines.append(f"  - {FLAG_LABELS.get(flag, flag)}")
            else:
                lines.append("- Автоматических предупреждений нет; ручная сверка всё равно обязательна.")
            lines.append("")
            for paragraph in entry["text"].splitlines():
                lines.append("> " + paragraph)
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Собрать черновики отрывков из полных текстов")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()

    candidates = build_candidates()
    failures = []
    for book_id, entries in candidates.items():
        print(f"{book_id}: {len(entries)} черновиков; approved=false")
        if len(entries) < MIN_DRAFTS:
            failures.append(f"{book_id}: найдено только {len(entries)}, минимум {MIN_DRAFTS}")
    if failures:
        raise RuntimeError("Не удалось собрать достаточное число черновиков:\n- " + "\n- ".join(failures))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(candidates, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    review_batch = {}
    for book_id, entries in candidates.items():
        clean_entries = [entry for entry in entries if not entry.get("review_flags")]
        flagged_entries = [entry for entry in entries if entry.get("review_flags")]
        review_batch[book_id] = evenly_spaced(clean_entries + flagged_entries, 15)
    batch_path = args.output.with_name("passage_review_batch.json")
    batch_path.write_text(
        json.dumps(review_batch, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    markdown_path = ROOT / "docs" / "review-batch.md"
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_review_markdown(review_batch), encoding="utf-8")

    print(f"Записано: {args.output}")
    print(f"Подготовлена очередь ручной проверки: {batch_path}")
    print(f"Подготовлен Markdown-обзор: {markdown_path}")
    print("Ни один отрывок не одобрен и не отправлен в Telegram.")

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, json.JSONDecodeError, RuntimeError) as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        raise SystemExit(1)
