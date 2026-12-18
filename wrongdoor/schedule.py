"""The rules of a valid schedule. Pure functions: no SQL, HTTP or HTML."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Sequence, Tuple

from wrongdoor import rules
from wrongdoor.model import Closure, Room, Schedule, ScheduleDiff, Session, Violation

_NICKNAME = re.compile(r"^\s*(?P<id>[^()]+?)\s*\((?P<label>[^()]+)\)\s*$")

Interval = Tuple[datetime, datetime]


def canonical_room(raw: str) -> Tuple[str, str]:
    """Split ``"UD2.120 (Chavanne)"`` into ``("UD2.120", "Chavanne")``."""
    match = _NICKNAME.match(raw)
    if match:
        return match.group("id").strip(), match.group("label").strip()
    clean = raw.strip()
    return clean, clean


def overlaps(a: Interval, b: Interval) -> bool:
    """Half-open intervals ``[start, end)``: touching ends do not overlap."""
    return a[0] < b[1] and b[0] < a[1]


def assumed_demand(seats: int, pct: int = rules.ASSUMED_DEMAND_PCT) -> int:
    """Seats assumed to be needed: ``ceil(seats * pct / 100)`` in integers."""
    return (seats * pct + 99) // 100


def may_move(sess: Session, now: datetime, notice_min: int = rules.NOTICE_MIN) -> str:
    """Whether the planner may move a session: ok, running, locked or within_notice."""
    if sess.locked:
        return "locked"
    if sess.start <= now:
        return "running"
    if sess.start < now + timedelta(minutes=notice_min):
        return "within_notice"
    return "ok"


def _live(s: Schedule) -> List[Session]:
    return sorted((x for x in s.sessions.values() if x.status != "removed"), key=lambda x: x.guid)


def validate(s: Schedule, closures: Sequence[Closure] = ()) -> List[Violation]:
    """Every rule a published schedule must satisfy. Empty list means valid."""
    found: List[Violation] = []
    live = _live(s)
    for x in live:
        if x.end <= x.start:
            found.append(Violation("bad_interval", x.guid, f"{x.title} ends before it starts"))
        room = s.rooms.get(x.room)
        if room is None:
            found.append(Violation("unknown_room", x.guid, f"{x.title} is in unknown room {x.room}"))
            continue
        if x.demand_kind == "given" and x.demand is not None and room.seats is not None:
            if x.demand > room.seats:
                found.append(Violation(
                    "over_capacity", x.guid,
                    f"{x.title} needs {x.demand} seats; {room.id} has {room.seats}"))
        missing = x.needs - room.tags
        if missing:
            found.append(Violation("missing_tag", x.guid, f"{room.id} lacks {', '.join(sorted(missing))}"))
        for c in closures:
            if x.status == "held":
                break  # a held talk is not taking place now; it only reserves its room
            if c.room == x.room and overlaps((x.start, x.end), (c.start, c.end)):
                found.append(Violation("room_closed", x.guid, f"{room.id} is closed during {x.title}"))
    reported = set()
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            if a.room == b.room and overlaps((a.start, a.end), (b.start, b.end)):
                if a.room not in reported:
                    reported.add(a.room)
                    found.append(Violation(
                        "double_booked", a.room, f"{a.title} and {b.title} overlap in {a.room}"))
    return found


def diff(a: Schedule, b: Schedule) -> ScheduleDiff:
    """Sorted GUIDs that moved room, changed time, were added or were removed from a to b."""
    def live_ids(s: Schedule) -> set:
        return {g for g, x in s.sessions.items() if x.status != "removed"}

    in_a, in_b = live_ids(a), live_ids(b)
    shared = in_a & in_b
    moved = tuple(sorted(g for g in shared if a.sessions[g].room != b.sessions[g].room))
    retimed = tuple(sorted(
        g for g in shared
        if (a.sessions[g].start, a.sessions[g].end) != (b.sessions[g].start, b.sessions[g].end)))
    return ScheduleDiff(
        moved=moved,
        retimed=retimed,
        added=tuple(sorted(in_b - in_a)),
        removed=tuple(sorted(in_a - in_b)),
    )


# ---------------------------------------------------------------- canonical JSON codec


def canonical_json(data: Any) -> str:
    """Stable JSON: sorted keys, no extra spaces, non-ASCII kept as is."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def schedule_to_dict(s: Schedule) -> Dict[str, Any]:
    rooms = [
        {"id": r.id, "label": r.label, "seats": r.seats, "tags": sorted(r.tags), "has_screen": r.has_screen}
        for r in sorted(s.rooms.values(), key=lambda r: r.id)
    ]
    sessions = [
        {"guid": x.guid, "title": x.title, "room": x.room, "start": x.start.isoformat(),
         "end": x.end.isoformat(), "demand": x.demand, "demand_kind": x.demand_kind,
         "locked": x.locked, "status": x.status, "track": x.track, "aliases": list(x.aliases),
         "needs": sorted(x.needs)}
        for x in sorted(s.sessions.values(), key=lambda x: x.guid)
    ]
    return {"rooms": rooms, "sessions": sessions}


def schedule_from_dict(data: Dict[str, Any]) -> Schedule:
    rooms = {
        r["id"]: Room(id=r["id"], label=r.get("label", r["id"]), seats=r.get("seats"),
                      tags=frozenset(r.get("tags", ())), has_screen=r.get("has_screen", True))
        for r in data["rooms"]
    }
    sessions = {
        x["guid"]: Session(
            guid=x["guid"], title=x["title"], room=x["room"],
            start=datetime.fromisoformat(x["start"]), end=datetime.fromisoformat(x["end"]),
            demand=x.get("demand"), demand_kind=x.get("demand_kind"),
            locked=x.get("locked", False), status=x.get("status", "scheduled"),
            track=x.get("track"), aliases=tuple(x.get("aliases", ())), needs=frozenset(x.get("needs", ())))
        for x in data["sessions"]
    }
    return Schedule(rooms=rooms, sessions=sessions)


def closures_to_list(closures: Sequence[Closure]) -> List[Dict[str, str]]:
    return [{"room": c.room, "start": c.start.isoformat(), "end": c.end.isoformat(), "reason": c.reason}
            for c in closures]


def closures_from_list(items: Sequence[Dict[str, str]]) -> Tuple[Closure, ...]:
    return tuple(Closure(room=c["room"], start=datetime.fromisoformat(c["start"]),
                         end=datetime.fromisoformat(c["end"]), reason=c.get("reason", ""))
                 for c in items)
