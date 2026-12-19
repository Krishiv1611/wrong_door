"""Controlled synthetic study (V3 S7): what retaining intermediate published schedules buys.

    python tools/history_study.py [--json]

Strictly separate from the real 64-ticket FOSDEM benchmark. Runs nine controlled scenarios through
three baselines on the exact same Wrong Door projection:
  - final_only: only the newest snapshot ([revs[-1]]);
  - first_and_final: endpoints only ([revs[0], revs[-1]]);
  - full_history: every published revision (revs).
"""
from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wrongdoor.benchmark import score_line_text  # noqa: E402
from wrongdoor.model import Room, Schedule, Session  # noqa: E402
from wrongdoor.publish import preview_closure  # noqa: E402
from wrongdoor.store import Revision, Store  # noqa: E402
from wrongdoor.views import answer_text, attendee_lookup, door_card, door_card_full, redirect_text  # noqa: E402

TZ = timezone(timedelta(hours=1))
SAT = date(2025, 2, 1)


def _dt(hh: int, mm: int, day_offset: int = 0) -> datetime:
    return datetime(2025, 2, 1 + day_offset, hh, mm, tzinfo=TZ)


def _rev(n: int, sched: Schedule) -> Revision:
    return Revision("study", n, sched, (), n - 1 or None, "study", f"rev {n}", "study", "", None, None)


def _base_rooms() -> Dict[str, Room]:
    return {r: Room(r, r, 200) for r in ("A", "B", "C", "D")}


def _talk(guid: str, room: str, h: int, m: int = 0, dur: int = 30, day_offset: int = 0,
          track: Optional[str] = None, status: str = "scheduled") -> Session:
    s = _dt(h, m, day_offset)
    return Session(guid, f"Talk {guid}", room, s, s + timedelta(minutes=dur), 50, "given", track=track, status=status)


def build_scenarios() -> List[Dict[str, Any]]:
    rooms = _base_rooms()
    out: List[Dict[str, Any]] = []

    # 1. A -> B -> A; ticket from update 2 sends attendee to B.
    t1 = _talk("aba", "A", 10, 30)
    r1 = Schedule(rooms, {"aba": t1})
    r2 = Schedule(rooms, {"aba": replace(t1, room="B")})
    r3 = Schedule(rooms, {"aba": replace(t1, room="A")})
    out.append({"name": "A_to_B_to_A", "revs": [_rev(1, r1), _rev(2, r2), _rev(3, r3)], "door": "B",
                "guid": "aba", "expected": {"state": "go_to", "room": "A", "start": _dt(10, 30).isoformat()},
                "ticket_day": SAT, "expect_phantom_free": False})

    # 2. A -> B -> C; ticket from update 2 sends attendee to B.
    t2 = _talk("abc", "A", 10, 30)
    out.append({"name": "A_to_B_to_C", "revs": [
        _rev(1, Schedule(rooms, {"abc": t2})),
        _rev(2, Schedule(rooms, {"abc": replace(t2, room="B")})),
        _rev(3, Schedule(rooms, {"abc": replace(t2, room="C")})),
    ], "door": "B", "guid": "abc",
       "expected": {"state": "go_to", "room": "C", "start": _dt(10, 30).isoformat()}, "ticket_day": SAT})

    # 3. Same room, moved time.
    t3 = _talk("retime", "A", 10, 30)
    out.append({"name": "same_room_retime", "revs": [
        _rev(1, Schedule(rooms, {"retime": t3})),
        _rev(2, Schedule(rooms, {"retime": replace(t3, start=_dt(11, 30), end=_dt(12, 0))})),
    ], "door": "A", "guid": "retime",
       "expected": {"state": "go_to", "room": "A", "start": _dt(11, 30).isoformat()}, "ticket_day": SAT})

    # 4. Different day, same clock time (must name Sunday!).
    t4 = _talk("dayshift", "A", 10, 30)
    out.append({"name": "diff_day_same_time", "revs": [
        _rev(1, Schedule(rooms, {"dayshift": t4})),
        _rev(2, Schedule(rooms, {"dayshift": replace(t4, start=_dt(10, 30, 1), end=_dt(11, 0, 1))})),
    ], "door": "A", "guid": "dayshift",
       "expected": {"state": "go_to", "room": "A", "start": _dt(10, 30, 1).isoformat()}, "ticket_day": SAT})

    # 5. Removed talk.
    t5 = _talk("gone", "A", 10, 30)
    out.append({"name": "removed_talk", "revs": [
        _rev(1, Schedule(rooms, {"gone": t5})),
        _rev(2, Schedule(rooms, {"gone": replace(t5, status="removed")})),
    ], "door": "A", "guid": "gone", "expected": {"state": "not_listed"}, "ticket_day": SAT})

    # 6. Held talk.
    t6 = _talk("held", "A", 10, 30)
    out.append({"name": "held_talk", "revs": [
        _rev(1, Schedule(rooms, {"held": t6})),
        _rev(2, Schedule(rooms, {"held": replace(t6, status="held")})),
    ], "door": "A", "guid": "held", "expected": {"state": "on_hold"}, "ticket_day": SAT})

    # 7. Unpublished preview must leave zero redirects on door B.
    with tempfile.TemporaryDirectory() as tmp:
        st = Store.open(Path(tmp) / "p.db", durable=False)
        s0 = Schedule(rooms, {"prev": _talk("prev", "A", 10, 30)})
        ev = st.create_event("simulated-incident", s0, _dt(10, 0))
        from wrongdoor.model import Closure
        preview_closure(st, ev, [Closure("A", _dt(10, 30), _dt(11, 0))], {}, _dt(10, 0))
        revs_p = st.revisions(ev)
    out.append({"name": "unpublished_preview", "revs": list(revs_p), "door": "B", "guid": "prev",
                "expected": {"state": "no_redirect"}, "ticket_day": SAT})

    # 8. Split track must not group into one room.
    split_s1 = {f"s{i}": _talk(f"s{i}", "A", 9 + i, 0, track="Ops") for i in range(4)}
    split_s2 = {g: replace(x, room="B" if i < 2 else "C") for i, (g, x) in enumerate(split_s1.items())}
    out.append({"name": "split_track", "revs": [
        _rev(1, Schedule(rooms, split_s1)), _rev(2, Schedule(rooms, split_s2)),
    ], "door": "A", "guid": "s0",
       "expected": {"state": "go_to", "room": "B", "start": _dt(9, 0).isoformat()},
       "ticket_day": SAT, "forbid_grouped": True})

    # 9. Overfull door: 5 groups x 3 talks; full attendee door page covers omitted talk.
    ov1: Dict[str, Session] = {}
    hour = 9
    for ti in range(5):
        for k in range(3):
            g = f"ov{ti}-{k}"
            ov1[g] = _talk(g, "B", hour + k // 2, (k % 2) * 30, 20, track=f"G{ti}")
        hour += 2
    ov2 = {g: replace(x, room="A") for g, x in ov1.items()}
    out.append({"name": "overfull_door", "revs": [
        _rev(1, Schedule(rooms, ov1)), _rev(2, Schedule(rooms, ov2)),
    ], "door": "B", "guid": "ov4-0",
       "expected": {"state": "go_to", "room": "A", "start": ov1["ov4-0"].start.isoformat()},
       "ticket_day": SAT, "expect_overflow": True})
    return out


def _score(sc: Dict[str, Any], subset: List[Revision]) -> Dict[str, Any]:
    door, guid, exp, tday = sc["door"], sc["guid"], sc["expected"], sc["ticket_day"]
    card = door_card(subset, door, subset[0].number, tday, now=_dt(10, 20))
    if exp["state"] == "no_redirect":
        phantom = bool(card.redirects or card.grouped)
        return {"outcome": "phantom" if phantom else "correct_direct", "phantom": phantom}
    if sc.get("forbid_grouped") and card.grouped:
        return {"outcome": "wrong", "phantom": False}
    if sc.get("expect_overflow") and card.more_count != 3:
        return {"outcome": "wrong", "phantom": False}
    if exp["state"] == "on_hold":
        held_here = any(x.guid == guid and x.status == "held" for x in card.here)
        held_dir = any(r.guid == guid and r.state == "on_hold" for r in card.redirects)
        return {"outcome": "correct_direct" if (held_here or held_dir) else "missing", "phantom": False}
    line = next((r for r in card.redirects if r.guid == guid), None)
    if line is not None:
        ok = score_line_text(exp, redirect_text(line, tday), tday) == "correct"
        return {"outcome": "correct_direct" if ok else "wrong", "phantom": False}
    # Check grouped notice on door card, then full attendee door page for overflow, then lookup only for split_track.
    full = door_card_full(subset, door, subset[0].number, tday, now=_dt(10, 20))
    full_line = next((r for r in full.redirects if r.guid == guid), None)
    if full_line is not None and card.more_count > 0:
        ok = score_line_text(exp, redirect_text(full_line, tday), tday) == "correct"
        return {"outcome": "correct_fallback" if ok else "wrong", "phantom": False}
    if sc["name"] == "split_track":
        ans = [x for x in attendee_lookup(subset, guid, subset[0].number, _dt(10, 20)) if x.guid == guid]
        if ans and exp["state"] == "go_to" and ans[0].room == exp["room"]:
            ok = score_line_text(exp, answer_text(ans[0]), tday) == "correct"
            return {"outcome": "correct_fallback" if ok else "wrong", "phantom": False}
    return {"outcome": "missing", "phantom": False}


def run_study() -> Dict[str, Any]:
    scenarios = build_scenarios()
    baselines = ("final_only", "first_and_final", "full_history")
    summary: Dict[str, Dict[str, int]] = {
        b: {"correct_direct": 0, "correct_fallback": 0, "missing": 0, "wrong": 0, "phantom": 0}
        for b in baselines
    }
    rows = []
    for sc in scenarios:
        revs = sc["revs"]
        subsets = {
            "final_only": [revs[-1]],
            "first_and_final": [revs[0], revs[-1]] if len(revs) > 1 else [revs[0]],
            "full_history": revs,
        }
        res = {}
        for b in baselines:
            r = _score(sc, subsets[b])
            res[b] = r["outcome"]
            key = "wrong" if r["outcome"] == "phantom" else r["outcome"]
            summary[b][key] += 1
            if r["phantom"]:
                summary[b]["phantom"] += 1
        rows.append({"scenario": sc["name"], "outcomes": res})
    return {"simulated": True, "denominator": len(scenarios), "summary": summary, "rows": rows}


def main(argv: List[str]) -> int:
    data = run_study()
    if "--json" in argv:
        print(json.dumps(data, indent=2))
        return 0
    print(f"Synthetic history study ({data['denominator']} scenarios; separate from FOSDEM 64):")
    for name, s in data["summary"].items():
        print(f"  {name:16s} direct={s['correct_direct']} fallback={s['correct_fallback']} "
              f"missing={s['missing']} wrong={s['wrong']} phantom={s['phantom']}")
    for row in data["rows"]:
        print(f"  - {row['scenario']:20s} {row['outcomes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
