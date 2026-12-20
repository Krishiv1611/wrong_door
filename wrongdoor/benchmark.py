"""The old-ticket benchmark (spec §2, H06): four ways a person holding the 30 January schedule could
learn where their talk went, scored against expected answers committed before this code existed.

- current_only: a door sign that shows what is in the room now and next (the usual digital sign);
- timetable_by_id: the current timetable matched by session ID (not available to a person without IDs);
- title_exact: searching the final schedule by exact case-folded old title (tracks ambiguous hits);
- wrong_door: visible line text on the Wrong Door card at the old door, or its attendee page on overflow.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from wrongdoor.history import DATA, load_history
from wrongdoor.store import Revision
from wrongdoor.views import answer_text, attendee_lookup, card_lines, classify, day_label, door_card, redirect_text

SYSTEMS = ("current_only", "timetable_by_id", "title_exact", "wrong_door")
OUTCOMES = ("correct", "wrong", "missing", "needs_review", "ambiguous")
_WHEN_RE = r"(?:(?P<day>[A-Z][a-z]{2}\s+\d{1,2}\s+[A-Z][a-z]{2})\s+)?(?P<time>\d{2}:\d{2})"
_DEST_PATTERNS = (
    re.compile(rf"\?\s+Go to (?P<room>\S+)\s+·\s+{_WHEN_RE}$"),
    re.compile(rf"\s+started at {_WHEN_RE}\s+in\s+(?P<room>\S+)$"),
    re.compile(rf"\s+has ended · it was held in (?P<room>\S+)\s+at\s+{_WHEN_RE}$"),
    re.compile(rf"→\s+(?P<room>\S+)\s+·\s+{_WHEN_RE}$"),
    re.compile(rf":\s+(?P<room>\S+)\s+·\s+{_WHEN_RE}$"),
    re.compile(rf"(?:now in|in)\s+(?P<room>\S+)\s+at\s+{_WHEN_RE}$"),
)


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


def score_line_text(expected: Dict, text: str, ticket_day: Optional[date] = None,
                    expected_title: Optional[str] = None) -> str:
    """Score exact destination room, local time, day label, title and outcome from rendered text (V3 S4/G3)."""
    cleaned = text.strip()
    if expected["state"] == "not_listed":
        if not cleaned.endswith("is no longer on the schedule"):
            return "wrong"
        title_part = cleaned[: -len("is no longer on the schedule")].strip()
        if not title_part:
            return "wrong"
        if expected_title is not None and title_part != expected_title:
            return "wrong"
        return "correct"
    exp_dt = datetime.fromisoformat(expected["start"])
    exp_room = expected["room"]
    exp_time = exp_dt.strftime("%H:%M")
    exp_day = day_label(exp_dt.date())
    for pat in _DEST_PATTERNS:
        m = pat.search(cleaned)
        if m:
            if expected_title is not None:
                prefix = cleaned[: m.start()].strip()
                if prefix.startswith("Looking for "):
                    prefix = prefix[len("Looking for "):].strip()
                if prefix != expected_title:
                    return "wrong"
            got_room, got_day, got_time = m.group("room"), m.group("day"), m.group("time")
            if got_room != exp_room or got_time != exp_time:
                return "wrong"
            if got_day is not None:
                return "correct" if got_day == exp_day else "wrong"
            if ticket_day is not None and exp_dt.date() != ticket_day:
                return "wrong"
            return "correct"
    return "wrong"


def _score_group_text(track: str, room: str, same_times: bool, text: str, exp: Dict, item: Dict) -> str:
    """Check rendered grouped track notice text strictly against track, room and same-times contract."""
    if not track or not same_times or room != exp["room"] or exp["start"] != item["old_start"]:
        return "wrong"
    expected_line = f"The {track} devroom is now in {exp['room']} · same times"
    return "correct" if text.strip() == expected_line else "wrong"


def _current_only(item: Dict, exp: Dict, card: Any, arrive: datetime, guid: str) -> Tuple[str, bool]:
    """A now-and-next sign: the room's current and next talk from the final schedule, nothing else."""
    now_on, nxt = classify(card, arrive)
    shown = [x for x in (now_on, nxt) if x is not None and x.guid == guid]
    ok = shown and _matches(exp, item["old_room"], shown[0].start, "go_to")
    return ("correct" if ok else "missing"), bool(shown)


def _by_id(exp: Dict, final: Mapping[str, Any], guid: str) -> str:
    """Looking the talk up by its session ID in the final timetable."""
    hit = final.get(guid)
    if hit is None or hit.status == "removed":
        return "missing"
    return "correct" if _matches(exp, hit.room, hit.start, "go_to") else "wrong"


def _by_title(exp: Dict, by_title: Mapping[str, list], title: str) -> str:
    """Looking the talk up by its exact old title (case-folded) in the final timetable."""
    hits = by_title.get(title.casefold(), [])
    if not hits:
        return "missing"
    if len(hits) > 1:
        return "ambiguous"
    return "correct" if _matches(exp, hits[0].room, hits[0].start, "go_to") else "wrong"


def _wrong_door(item: Dict, exp: Dict, card: Any, revs: Sequence[Revision], j: Revision, arrive: datetime,
                guid: str, day: Any) -> Tuple[str, bool, str]:
    """Wrong Door, scored only on visible text: returns (outcome, direct, kind)."""
    line = next((r for r in card.redirects if r.guid == guid), None)
    track = j.snapshot.sessions[guid].track if guid in j.snapshot.sessions else None
    group = next((g for g in card.grouped if g.track == track), None)
    cur = revs[-1].snapshot.sessions.get(guid)
    want_title = cur.title if (cur is not None and exp["state"] != "not_listed") else item["title"]
    if line is not None:
        outcome = score_line_text(exp, redirect_text(line, day), day, expected_title=want_title)
        kind = "not_listed_direct" if exp["state"] == "not_listed" else "individual_direct"
        return outcome, True, kind
    if group is not None and exp["state"] == "go_to":
        prefix = f"The {group.track} devroom "
        vis = next((txt for _, txt in card_lines(card, day) if txt.startswith(prefix)), "")
        return _score_group_text(group.track, group.to_room, group.same_times, vis, exp, item), True, "grouped_direct"
    answers = [x for x in attendee_lookup(revs, guid, 1, arrive) if x.guid == guid]
    if not answers:
        return "missing", False, "missing"
    return score_line_text(exp, answer_text(answers[0]), day, expected_title=want_title), False, "fallback_attendee"


def run_benchmark(revs: Optional[Sequence[Revision]] = None) -> BenchmarkResult:
    """Score every old ticket (expected_answers.json) for each system: what a person holding it is told."""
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
    wd_kinds = {"individual_direct": 0, "grouped_direct": 0, "not_listed_direct": 0, "fallback_attendee": 0}
    for item in spec["rows"]:
        guid, exp = item["guid"], item["expected"]
        arrive = datetime.fromisoformat(item["arrive_at"])
        day = datetime.fromisoformat(item["old_start"]).date()
        card = door_card(revs, item["old_room"], 1, day, now=arrive)
        out: Dict[str, str] = {}
        direct: Dict[str, bool] = {}
        out["current_only"], direct["current_only"] = _current_only(item, exp, card, arrive, guid)
        out["timetable_by_id"], direct["timetable_by_id"] = _by_id(exp, final, guid), False
        out["title_exact"], direct["title_exact"] = _by_title(exp, by_title, item["title"]), False
        out["wrong_door"], direct["wrong_door"], kind = _wrong_door(item, exp, card, revs, j, arrive, guid, day)
        if out["wrong_door"] == "correct" and kind in wd_kinds:
            wd_kinds[kind] += 1
        rows.append(Row(guid, item["title"], item["old_room"], exp["state"], out, direct))
    counts = {s: {o: sum(1 for r in rows if r.outcomes[s] == o) for o in OUTCOMES} for s in SYSTEMS}
    for s in SYSTEMS:
        counts[s]["direct"] = sum(1 for r in rows if r.direct[s] and r.outcomes[s] == "correct")
    counts["wrong_door"].update(wd_kinds)
    return BenchmarkResult(tuple(rows), counts)
