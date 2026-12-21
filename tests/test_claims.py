"""CL01: every public number is a marked claim that matches a recorded evidence file (K10).

A claim looks like <!-- claim:benchmark#details.counts.wrong_door.correct -->64<!-- /claim -->, meaning
the value at details.counts.wrong_door.correct in evidence/benchmark.json. In any table with a "Result"
column, a digit outside a claim marker fails: results are never typed by hand.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = [ROOT / "README.md", ROOT / "docs" / "CLAIMS.md", ROOT / "docs" / "EVIDENCE.md"]
MARK = re.compile(r"<!-- claim:([a-z0-9_]+)#([A-Za-z0-9_.]+) -->(.*?)<!-- /claim -->")


def lookup(section, path):
    data = json.loads((ROOT / "evidence" / f"{section}.json").read_text(encoding="utf-8"))
    for part in path.split("."):
        # 'len' counts a list (e.g. details.variable_cases.len); a number indexes it.
        data = len(data) if part == "len" and isinstance(data, list) else (
            data[int(part)] if isinstance(data, list) else data[part])
    return data


def shown(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value)


class ClaimsTests(unittest.TestCase):
    def test_claims_match_evidence(self):
        found = 0
        for doc in DOCS:
            text = doc.read_text(encoding="utf-8")
            for section, path, value in MARK.findall(text):
                found += 1
                self.assertEqual(value, shown(lookup(section, path)), f"{doc.name}: claim:{section}#{path}")
        self.assertGreater(found, 10, "the docs make fewer than 10 marked claims")

    def test_no_unmarked_numbers_in_result_columns(self):
        for doc in DOCS:
            header = None
            for line in doc.read_text(encoding="utf-8").splitlines():
                if not line.startswith("|"):
                    header = None
                    continue
                cells = [c.strip() for c in line.strip("|").split("|")]
                if header is None:
                    header = cells
                    continue
                if set(line) <= set("|-: "):
                    continue
                if "Result" in header:
                    cell = cells[header.index("Result")]
                    self.assertFalse(re.search(r"\d", MARK.sub("", cell)), f"{doc.name}: unmarked number: {cell}")

    def test_evidence_is_stamped(self):
        files = sorted((ROOT / "evidence").glob("*.json"))
        self.assertTrue(files)
        for f in files:
            if f.name.startswith("soak-"):
                continue
            data = json.loads(f.read_text(encoding="utf-8"))
            self.assertRegex(data["commit"], r"^[0-9a-f]{40}$", f.name)
            if f.name.startswith("soak_") and data["dirty"]:
                # A soak run from a clone writes its report inside it; EVIDENCE must say that is all it was.
                evidence = (ROOT / "docs" / "EVIDENCE.md").read_text(encoding="utf-8")
                self.assertIn("`dirty: true` in this file means only the soak's own output", evidence, f.name)
                self.assertIn(f"evidence/{f.name}", evidence, f.name)
                continue
            self.assertEqual(data["dirty"], False, f.name)

    def test_no_retired_claims(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for claim in ("old tickets get the right room and time", "one atomic update to every door"):
            self.assertNotIn(claim, readme)


if __name__ == "__main__":
    unittest.main()
