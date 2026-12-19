"""The old-ticket benchmark (spec §2, H06): three ways a person holding the 30 January schedule could
learn where their talk went, scored against expected answers committed before this code existed.

- current_only: a door sign that shows what is in the room now and next (the usual digital sign);
- timetable_search: the current timetable searched by title (needs a phone and a search);
- wrong_door: the Wrong Door card at the old door, or its attendee page if the door overflowed.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Mapping, Tuple

from wrongdoor.history import DATA, load_history
from wrongdoor.views import attendee_lookup, classify, door_card

SYSTEMS = ("current_only", "timetable_search", "wrong_door")
OUTCOMES = ("correct", "wrong", "missing", "needs_review")


@dataclass(frozen=True)
class Row:
    guid: str
    title: str
    old_room: str
    expected_state: str
    outcomes: Dict[str, str]
    direct: Dict[str, bool]


@dataclass(frozen=True)
class BenchmarkResult:
    rows: Tuple[Row, ...]
    counts: Mapping[str, Mapping[str, int]]


def _matches(expected: Dict, room, start, state: str) -> bool:
    if expected["state"] == "not_listed":
        return state == "not_listed"
    return (state in ("go_to", "started", "ended") and room == expected["room"]
            and start is not None and start == datetime.fromisoformat(expected["start"]))


def run_benchmark() -> BenchmarkResult:
    spec = json.loads((DATA / "expected_answers.json").read_text(encoding="utf-8"))
    j, a = load_history()
    revs = [j, a]
    final = a.snapshot.sessions
    rows = []
    for item in spec["rows"]:
        guid, exp = item["guid"], item["expected"]
        arrive = datetime.fromisoformat(item["arrive_at"])
        day = datetime.fromisoformat(item["old_start"]).date()
        out: Dict[str, str] = {}
        direct: Dict[str, bool] = {}
        card = door_card(revs, item["old_room"], 1, day, now=arrive)

        # current_only: the room's "now" and "next" from the final schedule, nothing else.
        now_on, nxt = classify(card, arrive)
        shown = [x for x in (now_on, nxt) if x is not None and x.guid == guid]
        out["current_only"] = ("correct" if shown and _matches(exp, item["old_room"], shown[0].start, "go_to")
                               else "missing")
        direct["current_only"] = bool(shown)

        # timetable_search: find the talk by its title in the final schedule.
        hit = final.get(guid)
        if hit is None or hit.status == "removed":
            out["timetable_search"] = "missing"
        else:
            out["timetable_search"] = "correct" if _matches(exp, hit.room, hit.start, "go_to") else "wrong"
        direct["timetable_search"] = False

        # wrong_door: the redirect line, the grouped track line, or (overflow) the attendee page.
        line = next((r for r in card.redirects if r.guid == guid), None)
        session_track = (j.snapshot.sessions[guid].track if guid in j.snapshot.sessions else None)
        group = next((g for g in card.grouped if g.track == session_track), None)
        if line is not None:
            out["wrong_door"] = "correct" if _matches(exp, line.to_room, line.to_start, line.state) else "wrong"
            direct["wrong_door"] = True
        elif group is not None and exp["state"] == "go_to":
            same = group.same_times and exp["start"] == item["old_start"]
            out["wrong_door"] = "correct" if group.to_room == exp["room"] and same else "wrong"
            direct["wrong_door"] = True
        else:
            answers = [x for x in attendee_lookup(revs, guid, 1, arrive) if x.guid == guid]
            if answers:
                ans = answers[0]
                out["wrong_door"] = "correct" if _matches(exp, ans.room, ans.start, ans.state) else "wrong"
            else:
                out["wrong_door"] = "missing"
            direct["wrong_door"] = False
        rows.append(Row(guid, item["title"], item["old_room"], exp["state"], out, direct))
    counts = {s: {o: sum(1 for r in rows if r.outcomes[s] == o) for o in OUTCOMES} for s in SYSTEMS}
    for s in SYSTEMS:
        counts[s]["direct"] = sum(1 for r in rows if r.direct[s] and r.outcomes[s] == "correct")
    return BenchmarkResult(tuple(rows), counts)
