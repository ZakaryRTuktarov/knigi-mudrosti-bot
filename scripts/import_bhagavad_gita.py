#!/usr/bin/env python3
"""Import the 1788 public-domain Russian Petrov translation of the Bhagavad Gita."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin


INDEX = "https://bhagavadgita.ru/bg_1788.htm"
OUT = Path("data/fulltexts/bhagavad_gita")


def get(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)", "Accept": "text/html,*/*"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


class AnchorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attr = dict(attrs)
            self.current = {"href": attr.get("href", ""), "text": ""}

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += data

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.anchors.append(self.current)
            self.current = None


class VisibleText(HTMLParser):
    BLOCK = {"p", "div", "br", "h1", "h2", "h3", "h4", "li", "tr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "nav", "svg"}:
            self.skip += 1
        elif not self.skip and tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "nav", "svg"} and self.skip:
            self.skip -= 1
        elif not self.skip and tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def result(self):
        lines = [re.sub(r"[ \t\xa0]+", " ", x).strip() for x in "".join(self.parts).splitlines()]
        return "\n".join(x for x in lines if x)


def main():
    index_html = get(INDEX).decode("utf-8", errors="replace")
    anchors = AnchorParser()
    anchors.feed(index_html)
    chapters = {}
    for anchor in anchors.anchors:
        label = anchor["text"].strip()
        href = anchor["href"].strip()
        if label.isdigit() and href and 1 <= int(label) <= 18:
            chapters[int(label)] = urljoin(INDEX, href)

    if sorted(chapters) != list(range(1, 19)):
        raise RuntimeError(f"Ожидались ссылки на 18 глав, найдены: {sorted(chapters)}")

    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "title": "Багуат-Гета, или Беседы Кришны с Аржуном",
        "translation": "Александр Андреевич Петров (с английского перевода Чарльза Уилкинса)",
        "edition": "Москва, Университетская типография Н. И. Новикова, 1788",
        "source_page": INDEX,
        "rights_status": "public_domain_historical_edition",
        "attribution": "А. А. Петров, перевод 1788 года; цифровая транскрипция bhagavadgita.ru; издатель оригинала: Н. И. Новиков.",
        "chapters": [],
    }

    for number in range(1, 19):
        url = chapters[number]
        raw = get(url)
        html = raw.decode("utf-8", errors="replace")
        parser = VisibleText()
        parser.feed(html)
        text = parser.result()
        if len(text) < 400 or not re.search(r"[А-Яа-яЁёѢѣІіѲѳ]", text):
            raise RuntimeError(f"Глава {number} не прошла проверку полноты/русского текста: {url}")
        filename = f"chapter-{number:02d}.txt"
        (OUT / filename).write_text(text + "\n", encoding="utf-8")
        manifest["chapters"].append({
            "number": number,
            "url": url,
            "file": filename,
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "characters": len(text),
        })

    if len(manifest["chapters"]) != 18:
        raise RuntimeError("Импортированы не все 18 глав")
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Бхагавад-гита Петрова загружена: 18 глав, {sum(x['characters'] for x in manifest['chapters'])} знаков.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
