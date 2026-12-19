"""Fill every claim marker in README.md, docs/CLAIMS.md and docs/EVIDENCE.md from evidence/*.json.

    python tools/fill_claims.py

A marker is <!-- claim:<section>#<json.path> -->value<!-- /claim -->. Run after `verify --record`;
tests/test_claims.py then checks every value. Results are never typed by hand.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = [ROOT / "README.md", ROOT / "docs" / "CLAIMS.md", ROOT / "docs" / "EVIDENCE.md"]
MARK = re.compile(r"(<!-- claim:([a-z0-9_]+)#([A-Za-z0-9_.]+) -->)(.*?)(<!-- /claim -->)")


def shown(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value)


def lookup(section, path):
    data = json.loads((ROOT / "evidence" / f"{section}.json").read_text(encoding="utf-8"))
    for part in path.split("."):
        # 'len' counts a list (e.g. details.variable_cases.len); a number indexes it.
        data = len(data) if part == "len" and isinstance(data, list) else (
            data[int(part)] if isinstance(data, list) else data[part])
    return data


def main():
    for doc in DOCS:
        text = doc.read_text(encoding="utf-8")
        new = MARK.sub(lambda m: m.group(1) + shown(lookup(m.group(2), m.group(3))) + m.group(5), text)
        doc.write_text(new, encoding="utf-8", newline="\n")
        print(f"{doc.relative_to(ROOT)}: {len(MARK.findall(text))} claims filled")


if __name__ == "__main__":
    main()
