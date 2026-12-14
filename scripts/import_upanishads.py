#!/usr/bin/env python3
"""Import public-domain Max Müller and Cowell translations of 12 principal Upanishads."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path("data/fulltexts/upanishads")
VOLUME_1 = "https://en.wikisource.org/wiki/Sacred_Books_of_the_East/Volume_1"
VOLUME_15 = "https://en.wikisource.org/wiki/Sacred_Books_of_the_East/Volume_15"
KAUSHITAKI_PDF = (
    "https://archive.org/download/dli.granth.93687/93687.pdf"
)


def get(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)",
            "Accept": "text/html,application/pdf,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


class VisibleText(HTMLParser):
    BLOCKS = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "li", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "svg", "nav", "footer", "header", "form"}:
            self.skip += 1
        elif self.skip == 0 and tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "svg", "nav", "footer", "header", "form"} and self.skip:
            self.skip -= 1
        elif self.skip == 0 and tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.skip == 0:
            self.parts.append(data)

    def result(self):
        lines = [re.sub(r"[ \t\xa0]+", " ", s).strip() for s in "".join(self.parts).splitlines()]
        return "\n".join(s for s in lines if s)


def import_wikisource_text(short_name: str, volume: int, slug: str, display_name: str, year: int):
    title = f"Sacred Books of the East/Volume {volume}/{slug}"
    url = "https://en.wikisource.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe="/()")
    payload = get(url)
    html = payload.decode("utf-8", errors="replace")
    parser = VisibleText()
    parser.feed(html)
    text = parser.result()
    if len(text) < 5000 or "UPANISHAD" not in text.upper():
        raise RuntimeError(
            f"Текст {short_name} не прошёл проверку: {url}; "
            f"получено {len(text)} знаков; начало {text[:500]!r}"
        )

    target = ROOT / short_name.lower()
    target.mkdir(parents=True, exist_ok=True)
    (target / "source.html").write_bytes(payload)
    (target / "text.en.txt").write_text(text + "\n", encoding="utf-8")
    return {
        "id": short_name.lower(),
        "name": display_name,
        "volume": volume,
        "publication_year": year,
        "translator": "F. Max Müller",
        "source_url": url,
        "file": f"{short_name.lower()}/text.en.txt",
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "source_bytes": len(payload),
        "text_characters": len(text),
    }


def import_chandogya():
    # Wikisource stores the eight Prapathakas as separate subpages.
    parent_title = "Sacred Books of the East/Volume 1/Khândogya-upanishad"
    parent_url = "https://en.wikisource.org/wiki/" + urllib.parse.quote(parent_title.replace(" ", "_"), safe="/()")
    get(parent_url)
    child_names = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]
    target = ROOT / "chandogya"
    target.mkdir(parents=True, exist_ok=True)
    parts = []
    chapter_records = []
    for number, child in enumerate(child_names, start=1):
        title = parent_title + f"/{child}_Prapâthaka"
        url = "https://en.wikisource.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe="/()")
        payload = get(url)
        parser = VisibleText()
        parser.feed(payload.decode("utf-8", errors="replace"))
        text = parser.result()
        if len(text) < 5000 or "KHÂNDOGYA-UPANISHAD" not in text.upper():
            raise RuntimeError(f"Chandogya {child} Prapathaka is incomplete: {url}; {len(text)} chars")
        filename = f"prapathaka-{number:02d}.txt"
        (target / filename).write_text(text + "\n", encoding="utf-8")
        (target / f"prapathaka-{number:02d}.html").write_bytes(payload)
        chapter_records.append({
            "number": number,
            "name": f"{child} Prapathaka",
            "url": url,
            "file": filename,
            "characters": len(text),
            "sha256": hashlib.sha256(payload).hexdigest(),
        })
        parts.append(text)
    combined = "\n\n".join(parts)
    (target / "text.en.txt").write_text(combined + "\n", encoding="utf-8")
    return {
        "id": "chandogya",
        "name": "Khândogya / Chandogya Upanishad",
        "volume": 1,
        "publication_year": 1879,
        "translator": "F. Max Müller",
        "source_url": parent_url,
        "file": "chandogya/text.en.txt",
        "chapter_count": len(chapter_records),
        "chapters": chapter_records,
        "text_characters": len(combined),
        "source_note": "The parent page is a table of contents; all eight Prapathaka subpages were imported separately.",
    }


def import_kaushitaki():
    if not shutil.which("pdftotext"):
        raise RuntimeError("pdftotext is not installed; install poppler-utils before importing Cowell's PDF.")
    payload = get(KAUSHITAKI_PDF)
    if not payload.startswith(b"%PDF") or len(payload) < 100_000:
        raise RuntimeError(f"Kaushitaki source is not a full PDF: {len(payload)} bytes")
    target = ROOT / "kaushitaki"
    target.mkdir(parents=True, exist_ok=True)
    pdf_path = target / "source.pdf"
    pdf_path.write_bytes(payload)
    result = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        check=True, capture_output=True, text=True, encoding="utf-8",
    )
    text = result.stdout
    if len(text) < 20_000 or "KAUSH" not in text.upper() or len(re.findall(r"\bthe\b", text, re.I)) < 100:
        raise RuntimeError(f"Kaushitaki text extraction looks incomplete: {len(text)} chars")
    (target / "text.en.txt").write_text(text, encoding="utf-8")
    return {
        "id": "kaushitaki",
        "name": "Kaushitaki-Brahmana-Upanishad",
        "publication_year": 1861,
        "translator": "E. B. Cowell",
        "source_url": KAUSHITAKI_PDF,
        "file": "kaushitaki/text.en.txt",
        "source_pdf": "kaushitaki/source.pdf",
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "source_bytes": len(payload),
        "text_characters": len(text),
        "rights_status": "public_domain_historical_translation",
        "source_rights_statement": "Wikimedia Commons page reports Public Domain; printed edition 1861.",
    }


def main() -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "title": "Упанишады",
        "language": "English source translations",
        "rights_status": "public_domain_historical_translations",
        "rights_note": "Historical English translations published in 1879 and 1884 by Clarendon Press. The original translations are public domain; Wikisource digital transcriptions carry CC BY-SA terms. This project keeps the underlying historical text and records source attribution.",
        "attribution": "F. Max Müller, Sacred Books of the East, vols. I (1879) and XV (1884), Clarendon Press; digital transcription: English Wikisource.",
        "translation_note": "For Russian-language channel posts, prepare an original Russian translation from these public-domain English texts and identify it as the channel's translation. Do not copy modern Russian versions carrying NC-SA terms.",
        "volumes": [
            {"volume": 1, "year": 1879, "url": VOLUME_1},
            {"volume": 15, "year": 1884, "url": VOLUME_15},
        ],
        "texts": [],
    }
    manifest["texts"].append(import_chandogya())
    manifest["texts"].append(import_wikisource_text("kena", 1, "Talavakâra-upanishad", "Talavakara / Kena Upanishad", 1879))
    manifest["texts"].append(import_wikisource_text("aitareya", 1, "Aitareya-âranyaka", "Aitareya Aranyaka (includes Aitareya Upanishad)", 1879))
    manifest["texts"].append(import_wikisource_text("isha", 1, "Vâgasaneyi-samhitâ-upanishad", "Vajasaneyi Samhita / Isha Upanishad", 1879))

    volume_15_texts = [
        ("katha", "Translation of the Katha-upanishad", "Katha Upanishad"),
        ("mundaka", "Translation of the Mundaka-upanishad", "Mundaka Upanishad"),
        ("taittiriya", "Translation of the Taittirîyaka-upanishad", "Taittiriya Upanishad"),
        ("brihadaranyaka", "Translation of the Brihadâranyaka-upanishad", "Brihadaranyaka Upanishad"),
        ("svetasvatara", "Translation of the Svetâsvatara-upanishad", "Svetasvatara Upanishad"),
        ("prasna", "Translation of the Prasña-upanishad", "Prasna Upanishad"),
        ("maitrayani", "Translation of the Maitrâyana-brâhamana-upanishad", "Maitrayaniya Brahmana Upanishad"),
    ]
    for short_name, slug, display_name in volume_15_texts:
        manifest["texts"].append(import_wikisource_text(short_name, 15, slug, display_name, 1884))

    if len(manifest["texts"]) != 11:
        raise RuntimeError(f"Ожидалось 11 текстов, импортировано {len(manifest['texts'])}")
    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Упанишады: импортировано {len(manifest['texts'])} исторических английских текстов из томов I и XV.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
