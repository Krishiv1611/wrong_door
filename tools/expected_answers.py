"""Write the old-ticket benchmark's expected answers, straight from FOSDEM's final schedule (A).

    python tools/expected_answers.py

Deliberately independent of Wrong Door's code: it reads the reduced JSON with the json module only.
For every talk that changed room or time between J and A, or was removed: you hold the 30 January
schedule and arrive at the old room 5 minutes before the old start. The right answer is A's room and
start, or "no longer on the schedule". Committed before the benchmark runner exists (K10).
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "wrongdoor" / "data" / "fosdem2025"


def load(name):
    doc = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    return {s["guid"]: s for s in doc["sessions"]}


def main():
    j, a = load("J"), load("A")
    rows = []
    for guid in sorted(j):
        old = j[guid]
        new = a.get(guid)
        if new is not None and (new["room"], new["start"], new["end"]) == (old["room"], old["start"], old["end"]):
            continue
        arrive = datetime.fromisoformat(old["start"]) - timedelta(minutes=5)
        rows.append({
            "guid": guid, "title": old["title"], "old_room": old["room"], "old_start": old["start"],
            "arrive_at": arrive.isoformat(),
            "expected": ({"state": "not_listed"} if new is None else
                         {"state": "go_to", "room": new["room"], "start": new["start"]}),
        })
    out = {"question": "You hold the 30 January schedule and arrive at the old room 5 minutes before the old "
                       "start. Where and when should you go?",
           "counting": {"correct": "room and start both right (a grouped track line counts only if it states "
                                   "the time, e.g. 'same times')",
                        "wrong": "an instruction that sends you to the wrong room or time",
                        "missing": "no answer (a baseline that cannot answer counts as missing, not wrong)",
                        "needs_review": "an answer a person must check",
                        "direct": "answered at the door itself, versus needing a search"},
           "rows": rows}
    (DATA / "expected_answers.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rows)} expected answers")


if __name__ == "__main__":
    main()
