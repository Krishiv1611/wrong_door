"""The old-ticket benchmark (spec §2, H06): four ways a person holding the 30 January schedule could
learn where their talk went, scored against expected answers committed before this code existed.

- current_only: a door sign that shows what is in the room now and next (the usual digital sign);
- timetable_by_id: the current timetable matched by session ID (not available to a person without IDs);
- title_exact: searching the final schedule by exact case-folded old title (tracks ambiguous hits);
- wrong_door: visible line text on the Wrong Door card at the old door, or its attendee page on overflow.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Mapping, Optional, Sequence, Tuple

from wrongdoor.history import DATA, load_history
from wrongdoor.store import Revision
from wrongdoor.views import answer_text, attendee_lookup, classify, door_card, redirect_text

SYSTEMS = ("current_only", "timetable_by_id", "title_exact", "wrong_door")
OUTCOMES = ("correct", "wrong", "missing", "needs_review", "ambiguous")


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


def score_line_text(expected: Dict, text: str) -> str:
    """Score the visible line text a person actually reads on a sign or lookup page (E1)."""
    if expected["state"] == "not_listed":
        return "correct" if "no longer on the schedule" in text else "wrong"
    room = expected["room"]
    hhmm = datetime.fromisoformat(expected["start"]).strftime("%H:%M")
    return "correct" if room in text and hhmm in text else "wrong"


def run_benchmark(revs: Optional[Sequence[Revision]] = None) -> BenchmarkResult:
    spec = json.loads((DATA / "expected_answers.json").read_text(encoding="utf-8"))
    if revs is None:
        j, a = load_history()
        revs = [j, a]
    else:
        j, a = revs[0], revs[-1]
    final = a.snapshot.sessions
    by_title: Dict[str, list] = {}
    for s in final.values():
        if s.status != "removed":
            by_title.setdefault(s.title.casefold(), []).append(s)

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

        # timetable_by_id: match the talk by session ID in the final schedule.
        hit = final.get(guid)
        if hit is None or hit.status == "removed":
            out["timetable_by_id"] = "missing"
        else:
            out["timetable_by_id"] = "correct" if _matches(exp, hit.room, hit.start, "go_to") else "wrong"
        direct["timetable_by_id"] = False

        # title_exact: case-folded exact old title in the final schedule.
        title_hits = by_title.get(item["title"].casefold(), [])
        if len(title_hits) == 0:
            out["title_exact"] = "missing"
        elif len(title_hits) > 1:
            out["title_exact"] = "ambiguous"
        else:
            th = title_hits[0]
            out["title_exact"] = "correct" if _matches(exp, th.room, th.start, "go_to") else "wrong"
        direct["title_exact"] = False

        # wrong_door: score only the visible text shown on the card (or attendee page on overflow).
        line = next((r for r in card.redirects if r.guid == guid), None)
        session_track = (j.snapshot.sessions[guid].track if guid in j.snapshot.sessions else None)
        group = next((g for g in card.grouped if g.track == session_track), None)
        if line is not None:
            out["wrong_door"] = score_line_text(exp, redirect_text(line, day))
            direct["wrong_door"] = True
        elif group is not None and exp["state"] == "go_to":
            grouped_text = f"The {group.track} devroom is now in {group.to_room}"
            if group.same_times:
                grouped_text += " · same times"
            if (group.to_room == exp["room"] and "same times" in grouped_text
                    and exp["start"] == item["old_start"]):
                out["wrong_door"] = "correct"
            else:
                out["wrong_door"] = "wrong"
            direct["wrong_door"] = True
        else:
            answers = [x for x in attendee_lookup(revs, guid, 1, arrive) if x.guid == guid]
            if answers:
                out["wrong_door"] = score_line_text(exp, answer_text(answers[0]))
            else:
                out["wrong_door"] = "missing"
            direct["wrong_door"] = False
        rows.append(Row(guid, item["title"], item["old_room"], exp["state"], out, direct))
    counts = {s: {o: sum(1 for r in rows if r.outcomes[s] == o) for o in OUTCOMES} for s in SYSTEMS}
    for s in SYSTEMS:
        counts[s]["direct"] = sum(1 for r in rows if r.direct[s] and r.outcomes[s] == "correct")
    return BenchmarkResult(tuple(rows), counts)
