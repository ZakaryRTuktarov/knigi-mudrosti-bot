#!/usr/bin/env python3
"""Import the complete 1788 Russian Petrov Bhagavad Gita from Wikisource."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

PAGE_TITLE = "Багуат-Гета, или Беседы Кришны с Аржуном (Петров)/ДО"
SOURCE_PAGE = "https://ru.wikisource.org/wiki/" + urllib.parse.quote(PAGE_TITLE.replace(" ", "_"))
RAW_URL = "https://ru.wikisource.org/w/index.php?" + urllib.parse.urlencode({
    "title": PAGE_TITLE,
    "action": "raw",
})
OUT = Path("data/fulltexts/bhagavad_gita")
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII"]


def download(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)",
            "Accept": "text/plain,text/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def normalize_wikitext(source: str) -> str:
    text = source.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.S | re.I)
    text = re.sub(r"<ref[^>]*/\s*>", "", text, flags=re.I)
    text = re.sub(r"\[\[(?:[^\]|]+\|)?([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[https?://[^ ]+ ([^\]]+)\]", r"\1", text)
    text = re.sub(r"\[https?://[^\]]+\]", "", text)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    text = re.sub(r"</?[^>]+>", "", text)
    text = text.replace("'''", "").replace("''", "")
    text = re.sub(r"^\s*={2,}\s*(.*?)\s*={2,}\s*$", r"\1", text, flags=re.M)
    text = re.sub(r"^\s*\{\{.*$", "", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def main() -> int:
    payload = download(RAW_URL)
    raw = payload.decode("utf-8-sig")
    if len(raw) < 50_000 or "Петров" not in raw:
        raise RuntimeError(f"Wikisource raw export слишком короткий или неожиданный: {len(raw)} chars; {raw[:500]!r}")

    text = normalize_wikitext(raw)
    marker = re.compile(r"(?im)^\s*(?:БЕС[ѢЕ]ДА|Бес[Ѣе]да)\s+(I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII|XIII|XIV|XV|XVI|XVII|XVIII)\s*\.?\s*$")
    matches = list(marker.finditer(text))
    found = [m.group(1).upper() for m in matches]
    if found != ROMAN:
        # Some Wikisource headings may retain bold/formatting on the same line.
        marker = re.compile(r"(?im)БЕС[ѢЕ]ДА\s+(I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII|XIII|XIV|XV|XVI|XVII|XVIII)\s*\.?")
        matches = list(marker.finditer(text))
        found = [m.group(1).upper() for m in matches]
    if found != ROMAN:
        raise RuntimeError(f"Проверка полноты: ожидались 18 бесед I–XVIII строго по порядку; найдено {found}")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "source.wiki.txt").write_text(raw, encoding="utf-8")
    (OUT / "text.txt").write_text(text + "\n", encoding="utf-8")
    chapters = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chapter_text = text[match.end():end].strip()
        if len(chapter_text) < 500:
            raise RuntimeError(f"Беседа {i+1} слишком короткая: {len(chapter_text)} chars")
        filename = f"chapter-{i+1:02d}.txt"
        (OUT / filename).write_text(chapter_text + "\n", encoding="utf-8")
        chapters.append({"number": i+1, "roman": ROMAN[i], "file": filename, "characters": len(chapter_text)})

    manifest = {
        "title": "Багуат-Гета, или Беседы Кришны с Аржуном",
        "translation": "Александр Андреевич Петров, перевод с английского перевода Чарльза Уилкинса",
        "edition": "Москва, Университетская типография Н. И. Новикова, 1788",
        "source_page": SOURCE_PAGE,
        "source_raw_url": RAW_URL,
        "rights_status": "public_domain_historical_edition",
        "attribution": "А. А. Петров, 1788; цифровая транскрипция — Викитека; оригинальное издание — типография Н. И. Новикова.",
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "source_bytes": len(payload),
        "chapter_count": 18,
        "chapters": chapters,
        "validation": "Exactly 18 chapter headings I–XVIII, ordered; non-empty text for every chapter.",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Бхагавад-гита Петрова: загружено 18 бесед, {sum(x['characters'] for x in chapters)} знаков.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
