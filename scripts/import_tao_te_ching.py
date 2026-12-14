#!/usr/bin/env python3
"""Import the complete 1828 Russian Sivillov translation of the Dao De Jing."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://daodejing.ru/ru/chapters/"
OUT = Path("data/fulltexts/tao_te_ching")


def get(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)", "Accept": "text/html,*/*"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


class SivillovExtractor(HTMLParser):
    HEADINGS = {"h1", "h2", "h3", "h4"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.heading_tag = None
        self.heading_text = []
        self.capture = False
        self.done = False
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.HEADINGS:
            self.heading_tag = tag
            self.heading_text = []
        elif tag in {"script", "style", "svg"}:
            self.skip_depth += 1
        elif self.capture and not self.done and self.skip_depth == 0 and tag in {"p", "div", "br", "li", "blockquote"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.heading_tag is not None:
            self.heading_text.append(data)
        elif self.capture and not self.done and self.skip_depth == 0:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in {"script", "style", "svg"} and self.skip_depth:
            self.skip_depth -= 1
        if self.heading_tag == tag and tag in self.HEADINGS:
            heading = " ".join(" ".join(self.heading_text).split()).lower()
            if "даниил" in heading and "сивиллов" in heading:
                self.capture = True
            elif self.capture:
                self.done = True
            self.heading_tag = None
            self.heading_text = []
        elif self.capture and not self.done and self.skip_depth == 0 and tag in {"p", "div", "li", "blockquote"}:
            self.parts.append("\n")

    def result(self):
        text = "".join(self.parts)
        lines = [re.sub(r"\s+", " ", x).strip() for x in text.splitlines()]
        return "\n".join(x for x in lines if x)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "title": "Даодэцзин / Руководство к добродетели",
        "translation": "Архимандрит Даниил (Дмитрий Сивиллов), перевод 1828 года",
        "translator_lifespan": "1798–1877",
        "publication_history": "Translation completed 1828; published 1915–1916",
        "source": "https://daodejing.ru/ru/translations/sivillov",
        "source_pages": [],
        "rights_status": "public_domain_translation",
        "rights_note": "Translator died in 1877; translation is public domain. The source website states that spelling and punctuation were normalized to modern Russian.",
        "attribution": "Архимандрит Даниил (Д. П. Сивиллов), перевод 1828 года; цифровая транскрипция daodejing.ru.",
        "chapter_count": 81,
        "chapters": [],
    }

    for number in range(1, 82):
        url = BASE + f"{number:02d}"
        raw = get(url)
        html = raw.decode("utf-8", errors="replace")
        extractor = SivillovExtractor()
        extractor.feed(html)
        text = extractor.result()
        if len(text) < 120 or not re.search(r"[А-Яа-яЁё]", text):
            raise RuntimeError(
                f"Не удалось извлечь перевод Сивиллова из главы {number}; "
                f"страница {url}; извлечено {len(text)} знаков"
            )
        filename = f"chapter-{number:02d}.txt"
        (OUT / filename).write_text(text + "\n", encoding="utf-8")
        chapter = {
            "number": number,
            "url": url,
            "file": filename,
            "characters": len(text),
            "page_sha256": hashlib.sha256(raw).hexdigest(),
        }
        manifest["chapters"].append(chapter)
        manifest["source_pages"].append(url)

    if len(manifest["chapters"]) != 81:
        raise RuntimeError("Проверка полноты Дао дэ цзина не пройдена: ожидалось 81 глава")
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Дао дэ цзин: импортировано 81 главу перевода Сивиллова, {sum(x['characters'] for x in manifest['chapters'])} знаков.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
