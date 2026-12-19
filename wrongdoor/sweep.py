"""CS01: close every room in every slot of a real day and record what the planner does.

Counting rules are in docs/EVIDENCE.md (committed before this code). Closures and demand are simulated
on a real schedule; times are "on this laptop".
"""
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from wrongdoor.model import Closure, Schedule
from wrongdoor.repair import repair
from wrongdoor.schedule import validate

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
              only: Optional[Sequence[str]] = None) -> SweepResult:
    cases = [c for c in closure_cases(s, day) if only is None or c.room in only]
    if sample is not None and sample < len(cases):
        cases = [cases[i * len(cases) // sample] for i in range(sample)]  # evenly spread, deterministic
    outcomes: Dict[str, int] = {}
    hist: Dict[int, int] = {}
    times: List[float] = []
    invalid = 0
    flaky = []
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
        round(ordered[-1], 4) if ordered else None, invalid, variable, variable)
