"""Fetch FOSDEM 2025's schedule twice (30 Jan capture J, final archive A), check pinned hashes, reduce.

    python tools/prepare_fosdem.py

Developer tool, written in-window. Never run by the app or the tests. It refuses to write anything if
a downloaded file does not match its pinned SHA-256. Output: wrongdoor/data/fosdem2025/{J,A}.json and
PROVENANCE.md. FOSDEM schedule content is CC BY 2.0 BE.
"""
from __future__ import annotations

import gzip
import hashlib
import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wrongdoor.formats import parse_frab  # noqa: E402
from wrongdoor.schedule import canonical_room, schedule_to_dict  # noqa: E402

SOURCES = {
    "J": ("https://web.archive.org/web/20250130095651id_/https://fosdem.org/2025/schedule/xml",
          "e46b3a8e2587e0ddc56c5fb5bc506f2c2f54e1d2e699d3f3831a41fc7a8a98b1",
          "Internet Archive capture of fosdem.org/2025/schedule/xml, 2025-01-30 09:56:51 UTC"),
    "A": ("https://archive.fosdem.org/2025/schedule/xml",
          "958c70712f080ba4e55a35f9eb6bbec9e00c7e4482f7e2724d894ccc3cb45d94",
          "FOSDEM 2025 final schedule, archive.fosdem.org"),
}
ROOMS_URL = "https://archive.fosdem.org/2025/schedule/rooms/"
OUT = ROOT / "wrongdoor" / "data" / "fosdem2025"
UA = {"User-Agent": "wrongdoor-prepare/0.1"}


def fetch(url: str) -> bytes:
    """Download a URL; the Internet Archive answers gzip-encoded even unasked, so unpack that."""
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as resp:
        data = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip" or data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        return data


def capacities(page: str) -> dict:
    """Room name -> listed seats, from the rooms table (first cell: room link, next numeric cell: seats)."""
    seats = {}
    for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) >= 2 and cells[1].isdigit():
            seats[canonical_room(cells[0])[0]] = int(cells[1])
    return seats


def main() -> int:
    raw = {}
    for name, (url, pinned, _) in SOURCES.items():
        data = fetch(url)
        got = hashlib.sha256(data).hexdigest()
        if got != pinned:
            print(f"{name}: SHA-256 {got} does not match the pinned {pinned}. Nothing written.", file=sys.stderr)
            return 1
        raw[name] = data
    rooms_page = fetch(ROOMS_URL)
    seats = capacities(rooms_page.decode("utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, data in raw.items():
        res = parse_frab(data)
        if res.schedule is None:
            print(f"{name}: could not parse: {res.errors[:3]}", file=sys.stderr)
            return 1
        doc = schedule_to_dict(res.schedule)
        for room in doc["rooms"]:
            room["seats"] = seats.get(room["id"])
        doc["source"] = SOURCES[name][2]
        doc["licence"] = "CC BY 2.0 BE (FOSDEM)"
        (OUT / f"{name}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=0, sort_keys=True) + "\n",
                                          encoding="utf-8")
        counts[name] = (len(doc["sessions"]), len(doc["rooms"]))
    missing = sorted(r for r in json.loads((OUT / "A.json").read_text(encoding="utf-8"))["rooms"] if not r["seats"])
    (OUT / "PROVENANCE.md").write_text(f"""# FOSDEM 2025 schedule data: provenance

Prepared {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} by `python tools/prepare_fosdem.py`.

| File | Source | SHA-256 of the downloaded file | Talks | Rooms |
|---|---|---|---:|---:|
| J.json | {SOURCES['J'][2]}: {SOURCES['J'][0]} | `{SOURCES['J'][1]}` | {counts['J'][0]} | {counts['J'][1]} |
| A.json | {SOURCES['A'][2]}: {SOURCES['A'][0]} | `{SOURCES['A'][1]}` | {counts['A'][0]} | {counts['A'][1]} |

Room capacities: {ROOMS_URL} (SHA-256 of the page `{hashlib.sha256(rooms_page).hexdigest()}`), joined by canonical
room ID. Rooms without a listed capacity: {len(missing)}.

**Licence.** FOSDEM schedule content is published under CC BY 2.0 BE. Attribution: FOSDEM 2025.

**Transformations.** Each `<event>` is reduced to its guid, title, room, start (from `<date>`, with its UTC
offset), end (start + `<duration>`) and track. Room names are split into a canonical ID and a label
("UD2.120 (Chavanne)" → UD2.120 / Chavanne). Nothing else is kept: no abstracts, persons or links.

**What this data is not.** The publication time of the change between J and A is unknown. The comparison says
nothing about attendance, confusion or adoption. Closures and seat demand used elsewhere are simulated.
""", encoding="utf-8")
    print(f"wrote {OUT}: J {counts['J']}, A {counts['A']}, rooms without capacity: {len(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
