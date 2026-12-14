#!/usr/bin/env python3
"""Import the full Russian Dhammapada text under the source's CC0 declaration."""
from __future__ import annotations

import hashlib
import json
import re
import socket
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

PAGE = "https://buddhistcenterarmenia.com/library.php?lang=ru"
OUT = Path("data/fulltexts/dhammapada")


def get(url: str) -> bytes:
    # GitHub-hosted runners sometimes attempt unavailable IPv6 routes first.
    # Prefer IPv4 while retaining normal TLS certificate verification.
    original_getaddrinfo = socket.getaddrinfo
    def ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        return original_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
    socket.getaddrinfo = ipv4_getaddrinfo
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)", "Accept": "*/*"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        a = dict(attrs)
        if tag == "a":
            self.current = {"href": a.get("href", ""), "label": " ".join(filter(None, (a.get("title", ""), a.get("aria-label", ""))))}
        elif tag == "img" and self.current is not None:
            self.current["label"] += " " + a.get("alt", "")

    def handle_data(self, data: str) -> None:
        if self.current is not None:
            self.current["label"] += " " + data

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.current is not None:
            self.links.append(self.current)
            self.current = None


def decode(payload: bytes) -> str:
    # The center serves UTF-8 plain text. Do not accept Armenian or mojibake as Russian.
    value = payload.decode("utf-8-sig")
    russian_letters = len(re.findall(r"[А-Яа-яЁё]", value))
    armenian_letters = len(re.findall(r"[\u0530-\u058F]", value))
    if russian_letters < 100 or armenian_letters > russian_letters:
        raise RuntimeError(
            f"Выбран неверный языковой файл: русских букв {russian_letters}, армянских {armenian_letters}"
        )
    return value


def main() -> int:
    page_bytes = get(PAGE)
    parser = LinkParser()
    parser.feed(page_bytes.decode("utf-8", errors="replace"))
    candidates = [
        link for link in parser.links
        if link["href"]
        and "lang=ru" in link["href"].lower()
        and ("txt" in link["label"].lower() or "dl=txt" in link["href"].lower()
             or link["href"].lower().split("?")[0].endswith(".txt"))
    ]
    if not candidates:
        # The download endpoint follows the same pattern as the observed Armenian
        # download URL, but the language must match the Russian catalogue page.
        candidates = [{"href": "https://buddhistcenterarmenia.com/dhammapada.php?lang=ru&dl=txt", "label": "Русский TXT"}]
    candidates.sort(key=lambda x: 1 if "txt" in x["label"].lower() else 0, reverse=True)
    text_url = urljoin(PAGE, candidates[0]["href"])
    payload = get(text_url)
    if len(payload) < 10_000 or payload.lstrip().lower().startswith((b"<!doctype html", b"<html")):
        raise RuntimeError(f"Ссылка не вернула полный TXT: {text_url}; {len(payload)} bytes; {payload[:300]!r}")

    text = decode(payload)
    if len(text) < 10_000:
        raise RuntimeError("Текст Дхаммапады подозрительно короткий")
    if "423" not in text and not re.search(r"Глава\s+26", text, re.IGNORECASE):
        raise RuntimeError("Не удалось подтвердить полный объём из 26 глав / 423 стихов по метаданным текста")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "source.txt").write_bytes(payload)
    (OUT / "text.txt").write_text(text, encoding="utf-8")
    manifest = {
        "title": "Дхаммапада. Изречения Дхаммы",
        "source_translation": "Bhikkhu Sujato (Pali to English); Russian translation: Buddhist Cultural Center, Armenia",
        "source_page": PAGE,
        "download_url": text_url,
        "license": "CC0",
        "license_statement": "The page identifies the Russian translation as CC0 / free to distribute.",
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "source_bytes": len(payload),
        "text_characters": len(text),
        "expected_extent": "26 chapters, 423 verses",
        "validation": "Downloaded non-HTML text; Russian characters detected; full-text length threshold passed.",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Дхаммапада загружена: {len(payload)} bytes; {len(text)} characters; {text_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
