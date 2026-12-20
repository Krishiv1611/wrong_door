"""The room-repair planner: closed spec (spec §3), honest outcomes.

Given a schedule, the closures, and the event time, find the fewest sessions
to move so that every session has an open room with enough seats and the tags
it needs, without ever moving a session that is locked, running, or inside the
notice window.

Search (iterative deepening over the number of moves, k = |displaced| .. K):
- a homeless session's candidate rooms have enough seats and its tags, are open
  for its whole interval, and every occupant overlapping it there is movable and
  not yet placed;
- take the homeless session with the fewest candidates (ties by GUID), try its
  rooms in canonical room-ID order, place it; anything it overlaps becomes homeless;
- a placed session is never displaced again, so the search cannot cycle;
- prune when more sessions are homeless than the remaining budget;
- only subtrees exhausted without interruption are cached as dead ends.

Claim, stated narrowly: if any valid repaired schedule with move set M exists
under these rules, the search at budget |M| finds one with at most |M| moves.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from wrongdoor import rules
from wrongdoor.model import Closure, Room, Schedule, Session
from wrongdoor.schedule import assumed_demand, may_move, overlaps, validate

OUTCOME_KINDS = ("plan_minimal", "plan_unproven", "no_plan_within_k", "impossible", "inconclusive",
                 "needs_decision", "needs_seats")
MAX_SOLUTIONS = 200


@dataclass(frozen=True)
class Move:
    guid: str
    from_room: str
    to_room: str


@dataclass(frozen=True)
class RepairOutcome:
    kind: str
    moves: Tuple[Move, ...]
    tie_break_checked: bool
    searched_to_k: int
    explanation: Tuple[str, ...]
    needs_decision: Tuple[str, ...]  # talk GUIDs a person must decide about (never room IDs)
    needs_seats_rooms: Tuple[str, ...] = ()  # rooms whose seat count the desk must enter ("needs_seats")
    suggestions: Tuple[str, ...] = ()  # single changes that would make a plan exist, each re-verified (J4)
    certificate: Optional[Dict[str, Any]] = None


class _Interrupted(Exception):
    pass


def demand_for(sess: Session, s: Schedule, pct: int = rules.ASSUMED_DEMAND_PCT) -> int:
    """Given demand if present, otherwise the assumed share (pct) of its current room's seats."""
    if sess.demand is not None:
        return sess.demand
    room = s.rooms.get(sess.room)
    if room is None or room.seats is None:
        raise LookupError(f"{sess.title} has no demand and {sess.room} has no seat count")
    return assumed_demand(room.seats, pct)


def _hhmm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


class _Planner:
    def __init__(self, s: Schedule, closures: Sequence[Closure], now: datetime, notice_min: int,
                 time_limit_s: float, clock: Callable[[], float], assumed_pct: int = rules.ASSUMED_DEMAND_PCT):
        self.s = s
        self.closures = list(closures)
        self.now = now
        self.notice_min = notice_min
        self.clock = clock
        self.time_limit_s = time_limit_s
        self.start = clock()
        self.live: Dict[str, Session] = {g: x for g, x in s.sessions.items() if x.status == "scheduled"}
        # A held talk is paused, not gone: it keeps its room, and nothing may be placed on top of it.
        self.held: List[Session] = [x for x in s.sessions.values() if x.status == "held"]
        self.rooms: List[Room] = sorted(s.rooms.values(), key=lambda r: r.id)
        self.demand: Dict[str, Optional[int]] = {}
        for g, x in self.live.items():
            try:
                self.demand[g] = demand_for(x, s, assumed_pct)
            except LookupError:
                self.demand[g] = None
        self.movable: Set[str] = {g for g, x in self.live.items() if may_move(x, now, notice_min) == "ok"}
        self.dead: Dict[Tuple[FrozenSet, FrozenSet], int] = {}
        self.assumed_pct = assumed_pct

    # ------------------------------------------------------------ static eligibility

    def room_open(self, room_id: str, x: Session) -> bool:
        return not any(c.room == room_id and overlaps((x.start, x.end), (c.start, c.end)) for c in self.closures)

    def fits(self, room: Room, g: str) -> bool:
        x, need = self.live[g], self.demand[g]
        return (room.seats is not None and need is not None and room.seats >= need
                and x.needs <= room.tags and self.room_open(room.id, x))

    def eligible_ignoring_occupants(self, g: str) -> List[Room]:
        return [r for r in self.rooms if self.fits(r, g)]

    # ------------------------------------------------------------ search

    def tick(self) -> None:
        if self.clock() - self.start > self.time_limit_s:
            raise _Interrupted()

    def occupants(self, assign: Dict[str, Optional[str]], room_id: str, g: str) -> List[str]:
        x = self.live[g]
        return [o for o, r in assign.items()
                if r == room_id and o != g and overlaps((x.start, x.end), (self.live[o].start, self.live[o].end))]

    def held_in(self, room_id: str, g: str) -> bool:
        x = self.live[g]
        return any(h.room == room_id and overlaps((x.start, x.end), (h.start, h.end)) for h in self.held)

    def candidates(self, assign: Dict[str, Optional[str]], placed: FrozenSet[str], g: str) -> List[str]:
        out = []
        for room in self.rooms:
            if not self.fits(room, g) or self.held_in(room.id, g):
                continue
            occ = self.occupants(assign, room.id, g)
            if all(o not in placed and o in self.movable for o in occ):
                out.append(room.id)
        return out

    def search(self, assign: Dict[str, Optional[str]], placed: FrozenSet[str], budget: int,
               solutions: List[Dict[str, Optional[str]]]) -> bool:
        """Depth-first search. Returns True when the subtree was cut short by the solution cap."""
        self.tick()
        homeless = sorted(g for g, r in assign.items() if r is None)
        if not homeless:
            solutions.append(dict(assign))
            return len(solutions) >= MAX_SOLUTIONS
        if len(homeless) > budget:
            return False
        key = (frozenset((g, r) for g, r in assign.items() if r != self.live[g].room), placed)
        if self.dead.get(key, -1) >= budget:
            return False
        options = [(len(c), g, c) for g in homeless for c in [self.candidates(assign, placed, g)]]
        _, g, cands = min(options, key=lambda item: (item[0], item[1]))
        found_before = len(solutions)
        for room_id in cands:
            nxt = dict(assign)
            nxt[g] = room_id
            for o in self.occupants(assign, room_id, g):
                nxt[o] = None
            if self.search(nxt, placed | {g}, budget - 1, solutions):
                return True
        if len(solutions) == found_before:
            self.dead[key] = max(self.dead.get(key, -1), budget)
        return False


def _spare_key(planner: _Planner, solution: Dict[str, Optional[str]]):
    moved = sorted(g for g, r in solution.items() if r != planner.live[g].room)
    rooms = {r.id: r for r in planner.rooms}
    spares = sorted(rooms[solution[g]].seats - planner.demand[g] for g in moved)
    room_ids = tuple(solution[g] for g in moved)
    # Larger sorted spare seats win (compared smallest first), then smaller room IDs.
    return tuple(-v for v in spares), room_ids


def repair(s: Schedule, closures: Sequence[Closure], now: datetime, notice_min: int = rules.NOTICE_MIN,
           max_moves: int = rules.MAX_MOVES, time_limit_s: float = rules.TIME_LIMIT_S,
           clock: Callable[[], float] = time.monotonic, assumed_pct: int = rules.ASSUMED_DEMAND_PCT) -> RepairOutcome:
    """Plan a repair. A seat shortfall the organizer already confirmed is not a reason to refuse (I2): it is
    named in the explanation, and the planner never puts a moved talk in a room too small for it."""
    problems = validate(s)
    base_problems = [v for v in problems if v.code not in ("room_closed", "over_capacity")]
    if base_problems:
        v = base_problems[0]
        raise ValueError(f"the schedule is invalid before the closure ({v.code}): {v.message}")
    outcome = _repair(s, closures, now, notice_min, max_moves, time_limit_s, clock, assumed_pct)
    known = tuple(f"Known seat shortfall, confirmed earlier and left as it is: {v.message}."
                  for v in problems if v.code == "over_capacity")
    return replace(outcome, explanation=outcome.explanation + known) if known else outcome


def _repair(s: Schedule, closures: Sequence[Closure], now: datetime, notice_min: int, max_moves: int,
            time_limit_s: float, clock: Callable[[], float], assumed_pct: int) -> RepairOutcome:
    p = _Planner(s, closures, now, notice_min, time_limit_s, clock, assumed_pct)
    displaced = sorted(g for g, x in p.live.items() if not p.room_open(x.room, x))
    if not displaced:
        return RepairOutcome("plan_minimal", (), True, 0, ("Nothing is affected by this closure.",), ())

    # 1. Displaced sessions that may not move: a decision for a person, never an automatic move.
    blocked = [g for g in displaced if g not in p.movable]
    if blocked:
        return _needs_decision(s, closures, now, notice_min, max_moves, time_limit_s, clock, p, blocked)

    # 2. A displaced session with no eligible room at all: missing data asks for seats, never claims impossible.
    for g in displaced:
        if not p.eligible_ignoring_occupants(g):
            missing = _unknown_seat_rooms(p, [g])
            if p.demand[g] is None or missing:
                if not missing:
                    missing = [p.live[g].room]
                rooms_txt = ", ".join(missing)
                msg = (f"Enter seats for {rooms_txt} (and/or a seat need for {p.live[g].title}) "
                       "— the planner can't rule them in or out.")
                return RepairOutcome("needs_seats", (), False, 0, (msg,), (), tuple(missing))
            return RepairOutcome("impossible", (), False, 0, tuple(_no_room_reason(p, g)), (),
                                 certificate={"kind": "no_eligible_room", "talks": [g]})

    # 3. Iterative deepening.
    k = len(displaced)
    assign0: Dict[str, Optional[str]] = {g: x.room for g, x in p.live.items()}
    for g in displaced:
        assign0[g] = None
    try:
        while k <= max_moves:
            solutions: List[Dict[str, Optional[str]]] = []
            try:
                capped = p.search(assign0, frozenset(), k, solutions)
            except _Interrupted:
                if solutions:
                    return _plan(p, solutions, k, checked=False)
                raise
            if solutions:
                return _plan(p, solutions, k, checked=not capped)
            k += 1
    except _Interrupted:
        return RepairOutcome("inconclusive", (), False, k,
                             (f"The search ran out of time ({time_limit_s:g} s) before finding a plan "
                              f"or proving there is none.",), ())

    movable_count = len(p.movable)
    if movable_count <= max_moves:
        missing = _unknown_seat_rooms(p, displaced)
        if missing:
            rooms_txt = ", ".join(missing)
            msg = f"Enter seats for {rooms_txt} — the planner can't rule them in or out."
            return RepairOutcome("needs_seats", (), False, max_moves, (msg,), (), tuple(missing))
        return RepairOutcome("impossible", (), False, max_moves, tuple(_exhausted_reasons(p, displaced)), ())
    return RepairOutcome("no_plan_within_k", (), False, max_moves,
                         (f"No plan moves {max_moves} or fewer talks. Larger plans were not searched.",), ())


def _unknown_seat_rooms(p: _Planner, guids: Sequence[str]) -> List[str]:
    missing: Set[str] = set()
    for g in guids:
        x = p.live[g]
        if p.demand[g] is None and x.room in p.s.rooms and p.s.rooms[x.room].seats is None:
            missing.add(x.room)
        for r in p.rooms:
            if r.seats is None and x.needs <= r.tags and p.room_open(r.id, x):
                missing.add(r.id)
    return sorted(missing)


def _ruled_out_text(k: int) -> str:
    if k <= 1:
        return f"{k} move{'s' if k != 1 else ''}; no plan with fewer moves exists under these rules."
    nums = [str(i) for i in range(1, k)]
    joined = nums[0] if len(nums) == 1 else (
        f"{nums[0]} or {nums[1]}" if len(nums) == 2 else ", ".join(nums[:-1]) + f" or {nums[-1]}")
    word = "move" if k == 2 else "moves"
    return f"{k} moves; No plan with {joined} {word} exists under these rules."


def _forced_moves(p: _Planner) -> List[str]:
    """Trace the occupants that must leave each forced talk's only alternative room."""
    original = {g: x.room for g, x in p.live.items()}
    forced = {g for g, x in p.live.items() if not p.room_open(x.room, x)}
    queue = list(forced)
    while queue:
        g = queue.pop()
        choices = [r.id for r in p.eligible_ignoring_occupants(g) if r.id != original[g]]
        if len(choices) == 1 and not _unknown_seat_rooms(p, [g]):
            added = set(p.occupants(original, choices[0], g)) - forced
            forced.update(added)
            queue.extend(added)
    return sorted(forced)


def _plan(p: _Planner, solutions: List[Dict[str, Optional[str]]], k: int, checked: bool) -> RepairOutcome:
    best = min(solutions, key=lambda sol: _spare_key(p, sol))
    rooms = {r.id: r for r in p.rooms}
    moved = [g for g, r in best.items() if r != p.live[g].room]
    # Report moves in chain order: each move frees the room the next one needs.
    order: List[str] = []
    remaining = set(moved)
    frontier = [g for g in moved if not p.room_open(p.live[g].room, p.live[g])]
    while frontier:
        g = sorted(frontier)[0]
        frontier.remove(g)
        if g not in remaining:
            continue
        order.append(g)
        remaining.discard(g)
        frontier += [o for o in remaining if p.live[o].room == best[g]]
    order += sorted(remaining)
    moves = tuple(Move(g, p.live[g].room, best[g]) for g in order)
    lines = [f"{p.live[m.guid].title} → {m.to_room} ({rooms[m.to_room].seats} seats for {p.demand[m.guid]})"
             for m in moves]
    lines.append(_ruled_out_text(k))
    if not checked:
        lines.append("Fewest moves proven; the best seat margin among equal plans was not checked in time.")
    forced = _forced_moves(p) if len(moves) > 3 else []
    proof = {"kind": "forced_moves", "talks": forced} if len(forced) == len(moves) else None
    return RepairOutcome("plan_minimal", moves, checked, k, tuple(lines), (), certificate=proof)


def _needs_decision(s, closures, now, notice_min, max_moves, time_limit_s, clock, p: _Planner,
                    blocked: List[str]) -> RepairOutcome:
    reasons = {"running": "has already started", "locked": "is locked",
               "within_notice": f"starts within the {notice_min}-minute notice window"}
    lines = [f"{p.live[g].title} {reasons[may_move(p.live[g], now, notice_min)]}." for g in blocked]
    names = set(blocked)
    if all(may_move(p.live[g], now, notice_min) == "within_notice" for g in blocked):
        with_override = repair(s, closures, now, notice_min=0, max_moves=max_moves,
                               time_limit_s=time_limit_s, clock=clock, assumed_pct=p.assumed_pct)
        if with_override.moves:
            names |= {m.guid for m in with_override.moves}
            lines.append("A notice override recorded for this incident would move: "
                         + ", ".join(p.live[m.guid].title for m in with_override.moves) + ".")
    lines.append("Choose: hold, cancel, or record a notice override. Nothing moves automatically.")
    return RepairOutcome("needs_decision", (), False, 0, tuple(lines), tuple(sorted(names)))


def _no_room_reason(p: _Planner, g: str) -> List[str]:
    x, need = p.live[g], p.demand[g]
    if need is None:
        return [f"{x.title} has no seat count. Enter seats for {x.room} or a demand for the talk."]
    open_rooms = [r for r in p.rooms if p.room_open(r.id, x)]
    if x.needs and not any(x.needs <= r.tags for r in open_rooms):
        return [f"No open room has {', '.join(sorted(x.needs))}, which {x.title} needs."]
    known = [r for r in open_rooms if r.seats is not None and x.needs <= r.tags]
    biggest = max(known, key=lambda r: r.seats, default=None)
    line = f"No open room has {need} seats for {x.title} at {_hhmm(x.start)}"
    if biggest is not None:
        line += f" (largest open: {biggest.id}, {biggest.seats})"
    return [line + "."]


def _exhausted_reasons(p: _Planner, displaced: List[str]) -> List[str]:
    lines: List[str] = []
    relevant: Set[str] = set(displaced)
    frontier = list(displaced)
    while frontier:
        g = frontier.pop()
        for r in p.eligible_ignoring_occupants(g):
            for o, x in p.live.items():
                if x.room == r.id and o not in relevant and overlaps(
                        (x.start, x.end), (p.live[g].start, p.live[g].end)):
                    relevant.add(o)
                    frontier.append(o)
    single: Dict[str, List[str]] = {}
    for g in sorted(relevant):
        options = p.eligible_ignoring_occupants(g)
        if len(options) == 1:
            single.setdefault(options[0].id, []).append(g)
    for room_id, gs in sorted(single.items()):
        for i, a in enumerate(gs):
            for b in gs[i + 1:]:
                xa, xb = p.live[a], p.live[b]
                if overlaps((xa.start, xa.end), (xb.start, xb.end)):
                    lines.append(f"{room_id} is the only open room big enough for both {xa.title} "
                                 f"({p.demand[a]}) and {xb.title} ({p.demand[b]}), and they overlap.")
    for g in sorted(relevant):
        if g in p.movable:
            continue
        x = p.live[g]
        why = {"locked": "is locked", "running": "has already started",
               "within_notice": "starts within the notice window"}[may_move(x, p.now, p.notice_min)]
        lines.append(f"{x.title} {why} in {x.room}, so it cannot make way.")
    stuck = [p.live[g] for g in displaced]
    if stuck:
        start, end = min(x.start for x in stuck), max(x.end for x in stuck)
        seats = sum(r.seats or 0 for r in p.rooms if not any(
            c.room == r.id and overlaps((start, end), (c.start, c.end)) for c in p.closures))
        need = sum(p.demand[g] or 0 for g, x in p.live.items() if overlaps((start, end), (x.start, x.end)))
        if seats >= need:
            lines.append(f"There are {seats} open seats for {need} needed, but they are split across rooms "
                         "that do not fit these talks.")
    lines.append("Every arrangement within the move limit was searched; none works.")
    return lines


# ---------------------------------------------------------------- try your own plan (J2)


@dataclass(frozen=True)
class PlanVerdict:
    """A person's own plan, checked by the same rules, then compared with the proven minimum."""
    status: str  # invalid | suboptimal | optimal | valid_unproven
    violations: Tuple[str, ...]
    manual_moves: int
    optimal_moves: Optional[int]
    optimal: Tuple[Move, ...]
    explanation: Tuple[str, ...] = ()


_NOTICE_WORDS = {"running": "has already started", "locked": "is locked"}


def evaluate_manual_plan(s: Schedule, closures: Sequence[Closure], now: datetime, moves: Sequence[Move],
                         notice_min: int = rules.NOTICE_MIN, assumed_pct: int = rules.ASSUMED_DEMAND_PCT,
                         max_moves: int = rules.MAX_MOVES, time_limit_s: float = rules.TIME_LIMIT_S,
                         clock: Callable[[], float] = time.monotonic) -> PlanVerdict:
    """Check ``moves`` (talk -> new room) against every rule a published plan must meet, then against repair()."""
    problems: List[str] = []
    sessions = dict(s.sessions)
    moved: Dict[str, str] = {}
    for m in moves:
        x = sessions.get(m.guid)
        if x is None or x.status == "removed":
            problems.append(f"There is no talk {m.guid!r} on the schedule.")
            continue
        if m.to_room not in s.rooms:
            problems.append(f"There is no room {m.to_room!r}.")
            continue
        if m.to_room == x.room:
            continue
        moved[m.guid] = m.to_room
    for guid, room in moved.items():
        x = sessions[guid]
        verdict = may_move(x, now, notice_min)
        if x.status == "held":
            problems.append(f"{x.title} is on hold; release it before moving it.")
        elif verdict == "within_notice":
            minutes = int((x.start - now).total_seconds() // 60)
            problems.append(f"{x.title} starts in {minutes} minutes, inside the {notice_min}-minute notice window.")
        elif verdict != "ok":
            problems.append(f"{x.title} {_NOTICE_WORDS.get(verdict, verdict)}.")
        try:
            need = demand_for(x, s, assumed_pct)
        except LookupError:
            need = None
        seats = s.rooms[room].seats
        if need is not None and seats is not None and need > seats:
            problems.append(f"{x.title} needs {need} seats; {room} has {seats}")
        elif need is None or seats is None:
            problems.append(f"{x.title} in {room}: the seat count is unknown, so this cannot be checked.")
        sessions[guid] = replace(x, room=room)
    draft = replace(s, sessions=sessions)
    for v in validate(draft, closures):
        if v.code == "room_closed":
            x = draft.sessions[v.subject]
            problems.append(f"{x.title} is still in {x.room}, which is closed then.")
        elif v.code != "over_capacity":  # seats were checked above for the talks this plan moves
            problems.append(v.message)
    best = repair(s, closures, now, notice_min=notice_min, max_moves=max_moves, time_limit_s=time_limit_s,
                  clock=clock, assumed_pct=assumed_pct)
    proven = best.kind == "plan_minimal"
    optimal_moves = len(best.moves) if proven else None
    if problems:
        status = "invalid"
    elif not proven:
        status = "valid_unproven"
    else:
        status = "optimal" if len(moved) <= len(best.moves) else "suboptimal"
    return PlanVerdict(status, tuple(dict.fromkeys(problems)), len(moved), optimal_moves,
                       tuple(best.moves) if proven else (), tuple(best.explanation))


# ---------------------------------------------------------------- what would make it possible (J4)


@dataclass(frozen=True)
class Suggestion:
    """One change that would turn "no plan" into a plan. Never applied by Wrong Door; shown to a person."""
    text: str
    moves: int
    apply: Callable[[Schedule, Sequence[Closure]], Tuple[Schedule, Tuple[Closure, ...]]]


def _with_seats(room_id: str, seats: int):
    def apply(s: Schedule, closures: Sequence[Closure]) -> Tuple[Schedule, Tuple[Closure, ...]]:
        rooms = dict(s.rooms)
        rooms[room_id] = replace(rooms[room_id], seats=seats)
        return replace(s, rooms=rooms), tuple(closures)
    return apply


def _with_demand(guid: str, demand: int):
    def apply(s: Schedule, closures: Sequence[Closure]) -> Tuple[Schedule, Tuple[Closure, ...]]:
        sessions = dict(s.sessions)
        sessions[guid] = replace(sessions[guid], demand=demand, demand_kind="given")
        return replace(s, sessions=sessions), tuple(closures)
    return apply


def _ending_by(index: int, end: datetime):
    def apply(s: Schedule, closures: Sequence[Closure]) -> Tuple[Schedule, Tuple[Closure, ...]]:
        changed = list(closures)
        changed[index] = replace(changed[index], end=end)
        return s, tuple(changed)
    return apply


def what_would_make_it_possible(s: Schedule, closures: Sequence[Closure], now: datetime,
                                notice_min: int = rules.NOTICE_MIN, assumed_pct: int = rules.ASSUMED_DEMAND_PCT,
                                limit: int = 3, budget_s: float = 3.0,
                                clock: Callable[[], float] = time.monotonic) -> Tuple[Suggestion, ...]:
    """Up to ``limit`` single changes (more seats in one room, a smaller seat need, a shorter closure) after which
    repair() finds a plan. Every suggestion is checked by running repair() again; nothing unverified is shown."""
    if repair(s, closures, now, notice_min=notice_min, assumed_pct=assumed_pct).kind not in (
            "impossible", "no_plan_within_k"):
        return ()
    p = _Planner(s, closures, now, notice_min, rules.TIME_LIMIT_S, time.monotonic, assumed_pct)
    displaced = sorted(g for g, x in p.live.items() if not p.room_open(x.room, x) and p.demand[g] is not None)
    candidates: List[Tuple[int, str, Any]] = []  # (size of the change, text template, apply)
    for g in displaced:
        x, need = p.live[g], p.demand[g]
        open_rooms = [r for r in p.rooms if p.room_open(r.id, x) and x.needs <= r.tags and r.seats is not None]
        for r in open_rooms:
            if r.seats < need:
                candidates.append((need - r.seats, f"If {r.id} had {need} seats ({need - r.seats} more)",
                                   _with_seats(r.id, need)))
        biggest = max((r.seats for r in open_rooms), default=None)
        if biggest is not None and biggest < need:
            candidates.append((need - biggest, f"If {x.title} needed at most {biggest} seats",
                               _with_demand(g, biggest)))
    for i, c in enumerate(closures):
        starts = [p.live[g].start for g in displaced if p.live[g].room == c.room and p.live[g].start > c.start]
        if starts:
            end = min(starts)
            candidates.append((int((c.end - end).total_seconds() // 60),
                               f"If the {c.room} closure ended by {end.strftime('%H:%M')}", _ending_by(i, end)))
    found: List[Suggestion] = []
    stop_at = clock() + budget_s  # a preview must stay quick: unchecked ideas are dropped, never shown
    for _, text, apply in sorted(candidates, key=lambda c: c[0]):
        left = stop_at - clock()
        if left <= 0:
            break
        changed, changed_closures = apply(s, closures)
        out = repair(changed, changed_closures, now, notice_min=notice_min, assumed_pct=assumed_pct,
                     time_limit_s=min(rules.TIME_LIMIT_S, left), clock=clock)
        if out.kind in ("plan_minimal", "plan_unproven"):
            n = len(out.moves)
            tail = "nothing would need to move" if n == 0 else f"a {n}-move plan exists"
            found.append(Suggestion(f"{text}, {tail}.", n, apply))
            if len(found) == limit:
                break
    return tuple(found)
