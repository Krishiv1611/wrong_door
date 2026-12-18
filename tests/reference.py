"""Independent brute-force reference for the planner (spec §3).

It shares no code with wrongdoor.schedule or wrongdoor.repair: eligibility,
intervals, demand and move permission are all re-implemented here from the
spec's words, so a misunderstanding in the planner cannot hide in both.

Definition: a repaired schedule puts every scheduled session in a room that
is open for its whole interval, has at least its demand in seats and every tag
it needs, with no two sessions overlapping in one room. A session may change
room only if it is not locked, has not started, and starts at least `notice`
minutes after `now`. The answer is the fewest sessions that change room, or
None when no repaired schedule exists.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Dict, List, Optional


def _ceil_pct(seats: int, pct: int = 80) -> int:
    q, r = divmod(seats * pct, 100)
    return q + (1 if r else 0)


def brute_force_min_moves(rooms, sessions, closures, now, notice) -> Optional[int]:
    by_id = {r.id: r for r in rooms}
    live = [x for x in sessions if x.status == "scheduled"]

    def need(x) -> Optional[int]:
        if x.demand is not None:
            return x.demand
        seats = by_id[x.room].seats if x.room in by_id else None
        return None if seats is None else _ceil_pct(seats)

    def can_move(x) -> bool:
        return (not x.locked) and x.start > now and x.start >= now + timedelta(minutes=notice)

    def is_open(room_id: str, x) -> bool:
        for c in closures:
            if c.room == room_id and x.start < c.end and c.start < x.end:
                return False
        return True

    def ok_room(x, room) -> bool:
        n = need(x)
        return (room.seats is not None and n is not None and room.seats >= n
                and set(x.needs) <= set(room.tags) and is_open(room.id, x))

    options: List[List[str]] = []
    for x in live:
        if can_move(x):
            options.append([r.id for r in rooms if ok_room(x, r)])
        else:
            options.append([x.room] if x.room in by_id and ok_room(x, by_id[x.room]) else [])

    best: List[Optional[int]] = [None]
    chosen: Dict[int, str] = {}

    held = [x for x in sessions if x.status == "held"]

    def clashes(i: int, room_id: str) -> bool:
        x = live[i]
        for h in held:  # a held talk keeps its room
            if h.room == room_id and x.start < h.end and h.start < x.end:
                return True
        for j, other_room in chosen.items():
            y = live[j]
            if other_room == room_id and x.start < y.end and y.start < x.end:
                return True
        return False

    def walk(i: int, moved: int) -> None:
        if best[0] is not None and moved >= best[0]:
            return
        if i == len(live):
            best[0] = moved
            return
        for room_id in options[i]:
            if clashes(i, room_id):
                continue
            chosen[i] = room_id
            walk(i + 1, moved + (room_id != live[i].room))
            del chosen[i]

    walk(0, 0)
    return best[0]
