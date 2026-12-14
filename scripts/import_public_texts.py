#!/usr/bin/env python3
"""Import the complete 66-book Russian Synodal Bible text from its public source."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from pathlib import Path

API = "https://api.github.com/repos/onlydotbible/rst/contents/parsed66?ref=master"
RAW = "https://raw.githubusercontent.com/onlydotbible/rst/master/parsed66/"
OUT = Path("data/fulltexts/bible")
MANIFEST = OUT / "manifest.json"


def get(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "knigi-mudrosti-bot-text-import/1.0", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def main() -> int:
    entries = json.loads(get(API).decode("utf-8"))
    files = sorted(
        (item["name"] for item in entries if item.get("type") == "file" and item.get("name", "").endswith(".dat"))
    )
    if len(files) != 66:
        raise SystemExit(f"Ожидалось 66 книг Синодального перевода, найдено {len(files)}")

    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "title": "Библия — русский Синодальный перевод",
        "source_repository": "https://github.com/onlydotbible/rst",
        "source_directory": "parsed66/",
        "source_readme": "https://github.com/onlydotbible/rst#readme",
        "rights_claim": "Public Domain (as stated by source repository README)",
        "format": "One UTF-8 .dat file per canonical book; lines encode chapter:verse.",
        "books": [],
    }

    for filename in files:
        payload = get(RAW + filename)
        text = payload.decode("utf-8-sig")
        if not re.search(r"(?m)^#\d+:\d+#", text):
            raise SystemExit(f"Файл {filename} не прошёл проверку структуры стихов")
        target = OUT / filename
        target.write_bytes(payload)
        manifest["books"].append({
            "file": filename,
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "verse_markers": len(re.findall(r"(?m)^#\d+:\d+#", text)),
        })

    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Импортировано {len(files)} книг, {sum(x['bytes'] for x in manifest['books'])} байт.")
    print(f"Проверка структуры стихов пройдена; манифест: {MANIFEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
