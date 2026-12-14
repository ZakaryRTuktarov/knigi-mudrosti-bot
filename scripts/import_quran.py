#!/usr/bin/env python3
"""Download and validate the public-domain Sablukov Russian Quran text."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from pathlib import Path

SOURCE_URL = "https://lib.ru/RELIGION/ISLAM/koran_sab.txt?format=_Ascii.txt"
OUT = Path("data/fulltexts/quran")
RAW_PATH = OUT / "koran_sab.txt"
SURAH_PATH = OUT / "surahs.json"
MANIFEST_PATH = OUT / "manifest.json"


def download() -> bytes:
    request = urllib.request.Request(
        SOURCE_URL,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)",
            "Accept": "text/plain,text/*;q=0.9,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = response.read()
        content_type = response.headers.get("Content-Type", "")
    if len(payload) < 100_000:
        raise RuntimeError(f"Источник вернул подозрительно маленький файл: {len(payload)} bytes; {content_type}")
    prefix = payload[:300].lower()
    if b"<html" in prefix or b"<form" in prefix:
        raise RuntimeError(f"Источник вернул HTML вместо текста: {content_type}; {payload[:500]!r}")
    return payload


def decode(payload: bytes) -> str:
    # Lib.ru's plain-text export is traditionally encoded in KOI8-R.
    for encoding in ("utf-8-sig", "koi8-r", "cp1251"):
        try:
            decoded = payload.decode(encoding)
            if "Сура" in decoded or "сура" in decoded.lower():
                return decoded
        except UnicodeDecodeError:
            continue
    raise RuntimeError("Не удалось распознать кодировку скачанного текста (UTF-8/KOI8-R/CP1251)")


def parse_surahs(text: str) -> list[dict]:
    # Remove Lib.ru's legacy inline control markers around headings.
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    heading = re.compile(r"^\s*(?:##\s*)?Сура\s+(\d+)\s*(.*?)\s*$", re.IGNORECASE | re.MULTILINE)
    matches = list(heading.finditer(text))
    if not matches:
        sample = repr(text[:1200])
        sura_lines = [line[:240] for line in text.splitlines() if "сура" in line.lower()][:5]
        raise RuntimeError(
            "Не найдены заголовки сур. Начало ответа сервера: " + sample +
            "; строки со словом «сура»: " + repr(sura_lines)
        )
    numbers = [int(match.group(1)) for match in matches]
    expected = list(range(1, 115))
    if numbers != expected:
        raise RuntimeError(
            "Проверка сур не пройдена: ожидались заголовки от 1 до 114 "
            f"строго по порядку; найдено {len(numbers)} заголовков: {numbers[:8]} ... {numbers[-8:]}"
        )

    result = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end():end].strip()
        body = re.split(r"^\s*\*\s*\*\s*\*\s*$", body, maxsplit=1, flags=re.MULTILINE)[0].strip()
        if len(body) < 20:
            raise RuntimeError(f"Сура {numbers[index]} выглядит пустой или повреждённой")
        result.append({
            "surah": numbers[index],
            "title": match.group(2).strip(),
            "text": body,
        })
    return result


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    payload = download()
    text = decode(payload)
    surahs = parse_surahs(text)

    RAW_PATH.write_text(text, encoding="utf-8")
    SURAH_PATH.write_text(
        json.dumps(surahs, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    manifest = {
        "title": "Коран",
        "translation": "Гордий Семёнович Саблуков",
        "edition": "Казань, Центральная типография, 1907 (перевод впервые издан в 1878)",
        "source_url": SOURCE_URL,
        "source_rights_statement": "Lib.ru marks the translation as public domain",
        "local_files": [RAW_PATH.as_posix(), SURAH_PATH.as_posix()],
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "source_bytes": len(payload),
        "surah_count": len(surahs),
        "validation": "All 114 sura headings found in order; every sura has non-empty text.",
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Коран загружен: {len(surahs)} сур, {len(payload)} байт; "
        f"SHA-256 {manifest['source_sha256']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
