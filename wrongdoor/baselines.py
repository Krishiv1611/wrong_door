"""Two simple repair methods, for comparison with the planner on the same closures (plan task P2.5).

Both place each displaced talk, earliest first, into one free room that fits (open, enough seats, the tags it
needs) and never move anyone else, so they cannot build a chain. Greedy takes the smallest room that fits,
largest-room-first the biggest. They return the moves, or None when they get stuck. Wrong Door never uses them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable, List, Optional, Sequence

from wrongdoor import rules
from wrongdoor.model import Closure, Room, Schedule
from wrongdoor.repair import Move, demand_for
from wrongdoor.schedule import may_move, overlaps


def _place(s: Schedule, closures: Sequence[Closure], now: datetime, pick: Callable[[List[Room]], Room],
           notice_min: int, assumed_pct: int) -> Optional[List[Move]]:
    live = [x for x in s.sessions.values() if x.status != "removed"]
    taken = [(x.room, x.start, x.end) for x in live]
    closed = [(c.room, c.start, c.end) for c in closures]
    displaced = sorted((x for x in live if x.status == "scheduled" and any(
        r == x.room and overlaps((x.start, x.end), (a, b)) for r, a, b in closed)), key=lambda x: (x.start, x.guid))
    moves: List[Move] = []
    for x in displaced:
        if may_move(x, now, notice_min) != "ok":
            return None
        try:
            need = demand_for(x, s, assumed_pct)
        except LookupError:
            return None
        fits = [r for r in s.rooms.values() if r.id != x.room and r.seats is not None and r.seats >= need
                and x.needs <= r.tags
                and not any(c == r.id and overlaps((x.start, x.end), (a, b)) for c, a, b in closed)
                and not any(room == r.id and overlaps((x.start, x.end), (a, b)) for room, a, b in taken)]
        if not fits:
            return None
        room = pick(fits)
        moves.append(Move(x.guid, x.room, room.id))
        taken.append((room.id, x.start, x.end))
    return moves


def greedy(s: Schedule, closures: Sequence[Closure], now: datetime, notice_min: int = rules.NOTICE_MIN,
           assumed_pct: int = rules.ASSUMED_DEMAND_PCT) -> Optional[List[Move]]:
    """Each displaced talk into the smallest free room that fits; no chains."""
    return _place(s, closures, now, lambda rooms: min(rooms, key=lambda r: (r.seats, r.id)), notice_min, assumed_pct)


def largest_room_first(s: Schedule, closures: Sequence[Closure], now: datetime, notice_min: int = rules.NOTICE_MIN,
                       assumed_pct: int = rules.ASSUMED_DEMAND_PCT) -> Optional[List[Move]]:
    """Each displaced talk into the biggest free room that fits; no chains."""
    return _place(s, closures, now, lambda rooms: max(rooms, key=lambda r: (r.seats, r.id)), notice_min,
                  assumed_pct)
