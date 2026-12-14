#!/usr/bin/env python3
"""Import the complete old Russian Petrov Bhagavad Gita transcription."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

SOURCE_URL = "https://www.mygita.ru/book/24"
OUT = Path("data/fulltexts/bhagavad_gita")


def get(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)", "Accept": "text/html,*/*"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


class PageText(HTMLParser):
    BLOCKS = {"p", "div", "br", "h1", "h2", "h3", "h4", "li", "section", "article"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "svg", "nav", "footer", "header"}:
            self.skip_depth += 1
        elif self.skip_depth == 0 and tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "svg", "nav", "footer", "header"} and self.skip_depth:
            self.skip_depth -= 1
        elif self.skip_depth == 0 and tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.skip_depth == 0:
            self.parts.append(data)

    def result(self):
        lines = []
        for value in "".join(self.parts).splitlines():
            value = re.sub(r"[ \t\xa0]+", " ", value).strip()
            if value:
                lines.append(value)
        return "\n".join(lines)


def main():
    payload = get(SOURCE_URL)
    html = payload.decode("utf-8", errors="replace")
    parser = PageText()
    parser.feed(html)
    text = parser.result()

    chapter_re = re.compile(r"(?im)^\s*Глава\s+(\d{1,2})\b")
    matches = list(chapter_re.finditer(text))
    numbers = [int(m.group(1)) for m in matches]
    if numbers != list(range(1, 19)):
        raise RuntimeError(
            f"Проверка целостности Бхагавад-гиты: ожидались 18 глав в порядке 1–18; "
            f"найдены {numbers}. Начало страницы: {text[:1200]!r}"
        )

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "source.html").write_bytes(payload)
    (OUT / "text.txt").write_text(text + "\n", encoding="utf-8")

    chapters = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.start():end].strip()
        if len(body) < 500 or not re.search(r"[А-Яа-яЁёѢѣІі]", body):
            raise RuntimeError(f"Глава {index+1} выглядит неполной или не русской: {len(body)} знаков")
        filename = f"chapter-{index+1:02d}.txt"
        (OUT / filename).write_text(body + "\n", encoding="utf-8")
        chapters.append({"number": index+1, "file": filename, "characters": len(body)})

    manifest = {
        "title": "Багуат-гета, или Беседы Кришны с Аржуном",
        "translation": "А. А. Петров, с английского перевода Чарльза Уилкинса",
        "edition_date": "MyGita указывает 1785; библиографические каталоги также приводят 1788",
        "source_page": SOURCE_URL,
        "rights_status": "public_domain_historical_translation_candidate",
        "attribution": "А. А. Петров; цифровая транскрипция MyGita (mygita.ru).",
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "source_bytes": len(payload),
        "chapter_count": 18,
        "chapters": chapters,
        "validation": "All 18 chapter headings found in order; each chapter has substantial Russian text.",
        "caveat": "The scraped page includes Sanskrit, transliteration, verse numbers and explanatory notes alongside the Russian translation. Preserve these layers; excerpt extraction should isolate Russian prose carefully.",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Бхагавад-гита Петрова загружена: 18 глав, {sum(x['characters'] for x in chapters)} знаков; {SOURCE_URL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
