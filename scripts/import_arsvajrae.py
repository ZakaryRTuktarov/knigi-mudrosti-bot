#!/usr/bin/env python3
"""Download full Russian Ars Vajrae EPUBs for Dhammapada and Tao Te Ching."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
import zipfile
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin


BOOKS = {
    "dhammapada": {
        "page": "https://arsvajrae.com/ru/sources/books/dhp/",
        "title": "Дхаммапада",
        "translation": "Русский перевод Ars Vajrae",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "expected_markers": 26,
    },
    "tao_te_ching": {
        "page": "https://arsvajrae.com/ru/sources/books/dao-de-jing/",
        "title": "Дао дэ цзин",
        "translation": "Русский перевод Ars Vajrae",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "expected_markers": 81,
    },
}
ROOT = Path("data/fulltexts")


def get(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)",
            "Accept": "text/html,application/epub+zip,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        attributes = dict(attrs)
        if tag == "a":
            self.current = {
                "href": attributes.get("href", ""),
                "label": " ".join(filter(None, (
                    attributes.get("title", ""),
                    attributes.get("aria-label", ""),
                ))),
            }
        elif tag == "img" and self.current is not None:
            self.current["label"] += " " + attributes.get("alt", "")

    def handle_data(self, data: str) -> None:
        if self.current is not None:
            self.current["label"] += " " + data

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.current is not None:
            self.links.append(self.current)
            self.current = None


class TextExtractor(HTMLParser):
    BLOCKS = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "section"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "svg"}:
            self.skip_depth += 1
        if self.skip_depth == 0 and tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "svg"} and self.skip_depth:
            self.skip_depth -= 1
        if self.skip_depth == 0 and tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth == 0:
            self.parts.append(data)

    def text(self) -> str:
        value = "".join(self.parts)
        lines = [re.sub(r"\s+", " ", line).strip() for line in value.splitlines()]
        return "\n".join(line for line in lines if line)


def find_russian_epub(page_url: str, page_html: bytes) -> str:
    html = page_html.decode("utf-8", errors="replace")
    parser = LinkParser()
    parser.feed(html)
    candidates = [x for x in parser.links if ".epub" in x["href"].lower()]
    if not candidates:
        raise RuntimeError(f"На странице {page_url} не найдено ни одной EPUB-ссылки")

    def score(item: dict[str, str]) -> int:
        label = item["label"].lower()
        href = item["href"].lower()
        return (
            (10 if "русский" in label else 0)
            + (5 if "russian" in label else 0)
            + (3 if "/ru/" in href or "ru-" in href or "_ru" in href else 0)
        )

    candidates.sort(key=score, reverse=True)
    if score(candidates[0]) == 0:
        sample = [(x["href"], x["label"][:160]) for x in candidates[:10]]
        raise RuntimeError(f"Не удалось однозначно определить русский EPUB на {page_url}: {sample}")
    return urljoin(page_url, candidates[0]["href"])


def extract_epub(epub_bytes: bytes) -> str:
    if not epub_bytes.startswith(b"PK"):
        raise RuntimeError("Ссылка на EPUB вернула не ZIP/EPUB-файл")
    with zipfile.ZipFile(BytesIO(epub_bytes)) as archive:
        names = [
            name for name in archive.namelist()
            if name.lower().endswith((".xhtml", ".html", ".htm"))
            and not any(part in name.lower() for part in ("nav.", "cover.", "titlepage"))
        ]
        if not names:
            raise RuntimeError("В EPUB не найдены XHTML/HTML главы")
        chunks = []
        for name in names:
            parser = TextExtractor()
            parser.feed(archive.read(name).decode("utf-8", errors="replace"))
            extracted = parser.text()
            if extracted:
                chunks.append(extracted)
    text = "\n\n".join(chunks)
    if len(text) < 1000 or not re.search(r"[А-Яа-яЁё]", text):
        raise RuntimeError("Извлечённый из EPUB текст пустой или не на русском языке")
    return text


def main() -> int:
    for book_id, metadata in BOOKS.items():
        page_html = get(metadata["page"])
        epub_url = find_russian_epub(metadata["page"], page_html)
        epub = get(epub_url)
        if not epub.startswith(b"PK"):
            raise RuntimeError(
                f"Ожидался EPUB по ссылке {epub_url}, получено {len(epub)} bytes; "
                f"первые байты: {epub[:500]!r}"
            )
        text = extract_epub(epub)

        out = ROOT / book_id
        out.mkdir(parents=True, exist_ok=True)
        (out / "source.epub").write_bytes(epub)
        (out / "text.txt").write_text(text + "\n", encoding="utf-8")

        manifest = {
            "title": metadata["title"],
            "translation": metadata["translation"],
            "source_page": metadata["page"],
            "download_url": epub_url,
            "license": metadata["license"],
            "license_url": metadata["license_url"],
            "attribution": f"{metadata['translation']}; source: {metadata['page']}; license: {metadata['license_url']}",
            "source_sha256": hashlib.sha256(epub).hexdigest(),
            "source_bytes": len(epub),
            "extracted_text_characters": len(text),
            "validation": "EPUB ZIP structure valid; XHTML extracted; Russian text detected.",
        }
        (out / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"{metadata['title']}: EPUB {len(epub)} bytes; text {len(text)} characters; {epub_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
