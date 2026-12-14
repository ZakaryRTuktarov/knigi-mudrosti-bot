#!/usr/bin/env python3
"""Import the public-domain Max Müller translations of 12 principal Upanishads."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path("data/fulltexts/upanishads")
VOLUMES = {
    1: {
        "url": "https://en.wikisource.org/wiki/Sacred_Books_of_the_East/Volume_1",
        "year": 1879,
        "upanishads": [
            ("Chandogya", "Khândogya-upanishad", "Khândogya-upanishad"),
            ("Kena", "Talavakâra-upanishad", "Talavakâra-upanishad"),
            ("Aitareya", "Aitareya-âranyaka", "Aitareya-âranyaka (includes the Aitareya Upanishad)"),
            ("Kaushitaki", "Kaushîtaki-brâhmana-upanishad", "Kaushîtaki-brâhmana-upanishad"),
            ("Isha", "Vâgasaneyi-samhitâ-upanishad", "Vâgasaneyi-samhitâ-upanishad"),
        ],
    },
    15: {
        "url": "https://en.wikisource.org/wiki/Sacred_Books_of_the_East/Volume_15",
        "year": 1884,
        "upanishads": [
            ("Katha", "Katha-upanishad", "Katha-upanishad"),
            ("Mundaka", "Mundaka-upanishad", "Mundaka-upanishad"),
            ("Taittiriya", "Taittirîyaka-upanishad", "Taittirîyaka-upanishad"),
            ("Brihadaranyaka", "Brihadâranyaka-upanishad", "Brihadâranyaka-upanishad"),
            ("Svetasvatara", "Svetâsvatara-upanishad", "Svetâsvatara-upanishad"),
            ("Prasna", "Prasña-upanishad", "Prasña-upanishad"),
            ("Maitrayaniya", "Maitrâyana-brâhmana-upanishad", "Maitrâyana-brâhmana-upanishad"),
        ],
    },
}


def get(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; SacredTextsLibrary/1.0)",
            "Accept": "text/html,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=90) as response:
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


def main() -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "title": "Упанишады",
        "translator": "F. Max Müller",
        "language": "English",
        "source_series": "Sacred Books of the East, volumes 1 (1879) and 15 (1884)",
        "editor": "F. Max Müller",
        "rights_status": "public_domain_historical_translation",
        "rights_note": "Both source volumes were published in the 19th century. The English translation is public domain. It is not a modern Russian translation.",
        "attribution": "F. Max Müller, translator and editor; Sacred Books of the East, Clarendon Press, 1879/1884; digital transcription: English Wikisource.",
        "translation_note": "For Russian-language channel posts, prepare an original Russian translation from this public-domain English text and identify it as the channel's translation. Do not copy Russian versions carrying NC-SA terms.",
        "volumes": [],
        "texts": [],
    }

    for volume_number, volume in VOLUMES.items():
        raw = get(volume["url"])
        volume_html = raw.decode("utf-8", errors="replace")
        if "Sacred Books of the East" not in volume_html or "UPANISHADS" not in volume_html.upper():
            raise RuntimeError(f"Не удалось проверить страницу тома {volume_number}")
        volume_path = ROOT / f"volume-{volume_number}.html"
        volume_path.write_bytes(raw)
        volume_manifest = {
            "volume": volume_number,
            "year": volume["year"],
            "url": volume["url"],
            "source_sha256": hashlib.sha256(raw).hexdigest(),
        }
        manifest["volumes"].append(volume_manifest)

        for short_name, slug, display_name in volume["upanishads"]:
            title = f"Sacred Books of the East/Volume {volume_number}/{slug}"
            url = "https://en.wikisource.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe="/()")
            payload = get(url)
            html = payload.decode("utf-8", errors="replace")
            parser = VisibleText()
            parser.feed(html)
            text = parser.result()
            if len(text) < 1000 or "Translation" not in text and "UPANISHAD" not in text.upper():
                raise RuntimeError(
                    f"Текст {short_name} не прошёл проверку: {url}; "
                    f"получено {len(text)} знаков; начало {text[:500]!r}"
                )

            target = ROOT / short_name.lower()
            target.mkdir(parents=True, exist_ok=True)
            (target / "source.html").write_bytes(payload)
            (target / "text.en.txt").write_text(text + "\n", encoding="utf-8")
            record = {
                "id": short_name.lower(),
                "name": display_name,
                "volume": volume_number,
                "publication_year": volume["year"],
                "source_url": url,
                "file": f"{short_name.lower()}/text.en.txt",
                "source_sha256": hashlib.sha256(payload).hexdigest(),
                "source_bytes": len(payload),
                "text_characters": len(text),
            }
            (target / "manifest.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            manifest["texts"].append(record)
            print(f"{short_name}: {len(text)} characters; {url}")

    if len(manifest["texts"]) != 12:
        raise RuntimeError(f"Ожидалось 12 текстов, импортировано {len(manifest['texts'])}")
    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Упанишады: импортированы {len(manifest['texts'])} текстов из двух томов; английский перевод Макса Мюллера.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
