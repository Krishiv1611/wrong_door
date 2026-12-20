"""CS01: close every room in every slot of a real day and record what the planner does.

Counting rules are in docs/EVIDENCE.md (committed before this code). Closures and demand are simulated
on a real schedule; times are "on this laptop".
"""
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from wrongdoor import rules
from wrongdoor.model import Closure, Schedule
from wrongdoor.repair import repair
from wrongdoor.schedule import closures_to_list, schedule_to_dict, validate

SLOT = timedelta(minutes=30)


@dataclass(frozen=True)
class SweepResult:
    denominator: int
    outcomes: Mapping[str, int]
    moves_hist: Mapping[int, int]
    p50_s: Optional[float]
    p95_s: Optional[float]
    max_s: Optional[float]
    invalid_plans: int
    nondeterministic: Tuple[str, ...]
    variable_cases: Tuple[str, ...] = ()
    plans: Tuple[Dict[str, Any], ...] = ()  # first repetition of every case, for the independent re-prover (P2.2)
    baselines: Mapping[str, Mapping[str, int]] = None  # plans found and rules broken, per method (P2.5)


def _slot_start(dt: datetime) -> datetime:
    base = dt.replace(hour=9, minute=0, second=0, microsecond=0)
    if dt < base:
        base = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    k = int((dt - base) / SLOT)
    return base + k * SLOT


def closure_cases(s: Schedule, day: date) -> Tuple[Closure, ...]:
    """Every (room, 30-minute slot) in which that room hosts a session starting in the slot."""
    seen = {}
    for x in s.sessions.values():
        if x.status == "scheduled" and x.start.date() == day:
            start = _slot_start(x.start)
            seen[(start, x.room)] = Closure(x.room, start, start + SLOT, "CS01 sweep")
    return tuple(seen[k] for k in sorted(seen))


def run_sweep(s: Schedule, day: date, reps: int = 3, sample: Optional[int] = None,
              only: Optional[Sequence[str]] = None, collect_plans: bool = False) -> SweepResult:
    cases = [c for c in closure_cases(s, day) if only is None or c.room in only]
    if sample is not None and sample < len(cases):
        cases = [cases[i * len(cases) // sample] for i in range(sample)]  # evenly spread, deterministic
    outcomes: Dict[str, int] = {}
    hist: Dict[int, int] = {}
    times: List[float] = []
    invalid = 0
    flaky = []
    plans: List[Dict[str, Any]] = []
    from wrongdoor.baselines import greedy, largest_room_first

    base = {"wrong_door": {"plans": 0, "invalid": 0},
            "greedy": {"plans": 0, "invalid": 0, "more_moves": 0},
            "largest_room_first": {"plans": 0, "invalid": 0, "more_moves": 0}}
    for c in cases:
        now = c.start - timedelta(minutes=10)
        kinds = []
        for rep in range(reps):
            began = time.perf_counter()
            out = repair(s, [c], now)
            times.append(time.perf_counter() - began)
            kinds.append(out.kind)
            if out.kind in ("plan_minimal", "plan_unproven"):
                moved = {m.guid: m.to_room for m in out.moves}
                result = replace(s, sessions={g: replace(x, room=moved[g]) if g in moved else x
                                              for g, x in s.sessions.items()})
                if validate(result, [c]):
                    invalid += 1
            if rep == 0:
                _tally_baselines(base, s, c, now, out, (greedy, largest_room_first))
                if collect_plans:
                    plans.append({"closure": c, "now": now, "kind": out.kind, "moves": list(out.moves),
                                  "certificate": getattr(out, "certificate", None)})
                outcomes[out.kind] = outcomes.get(out.kind, 0) + 1
                if out.kind in ("plan_minimal", "plan_unproven"):
                    hist[len(out.moves)] = hist.get(len(out.moves), 0) + 1
        if len(set(kinds)) > 1:
            flaky.append(f"{c.room} {c.start.strftime('%H:%M')}: {', '.join(kinds)}")
    ordered = sorted(times)
    variable = tuple(flaky)
    return SweepResult(
        len(cases), dict(sorted(outcomes.items())), dict(sorted(hist.items())),
        round(statistics.median(ordered), 4) if ordered else None,
        round(ordered[int(0.95 * (len(ordered) - 1))], 4) if ordered else None,
        round(ordered[-1], 4) if ordered else None, invalid, variable, variable, tuple(plans), base)


def _tally_baselines(base: Dict[str, Dict[str, int]], s: Schedule, c: Closure, now: datetime, ours: Any,
                     methods: Sequence[Any]) -> None:
    """Count plans found and rules broken for Wrong Door and each baseline on one closure (first repetition)."""
    if ours.kind in ("plan_minimal", "plan_unproven"):
        base["wrong_door"]["plans"] += 1
    for method in methods:
        moves = method(s, [c], now)
        if moves is None:
            continue
        tally = base[method.__name__]
        tally["plans"] += 1
        moved = {m.guid: m.to_room for m in moves}
        result = replace(s, sessions={g: replace(x, room=moved[g]) if g in moved else x
                                      for g, x in s.sessions.items()})
        if validate(result, [c]):
            tally["invalid"] += 1
        if ours.kind == "plan_minimal" and len(moves) > len(ours.moves):
            tally["more_moves"] += 1


def plans_document(schedules: Mapping[str, Schedule], cases: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """The plans as plain JSON for tools/check_plan.py: each schedule once, then one entry per case.

    A case is {"schedule": key (default: the only one), "closure", "now", "kind", "moves"}."""
    only = next(iter(schedules)) if len(schedules) == 1 else None
    return {
        "format": "wrongdoor-plans-1",
        "settings": {"notice_min": rules.NOTICE_MIN, "assumed_pct": rules.ASSUMED_DEMAND_PCT,
                     "max_moves": rules.MAX_MOVES},
        "schedules": {k: schedule_to_dict(v) for k, v in schedules.items()},
        "cases": [{"schedule": c.get("schedule", only), "closure": closures_to_list([c["closure"]])[0],
                   "now": c["now"].isoformat(), "kind": c["kind"],
                   "moves": [{"guid": m.guid, "from_room": m.from_room, "to_room": m.to_room} for m in c["moves"]],
                   **({"certificate": c["certificate"]} if c.get("certificate") else {})}
                  for c in cases],
    }
