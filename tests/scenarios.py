"""Builders for the planner casebook (spec §6). Scenario A: FOSDEM 2025 sandbox."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Dict, Iterable, Optional

from tests.helpers import t
from wrongdoor.fixtures import load_sample
from wrongdoor.model import Closure, Room, Schedule, Session

A, B, C, D = "UD2.120", "UD2.218A", "UB5.132", "UA2.220"
E = "UA2.114"
GO = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
SPEGEL = "d7a77218-472c-5728-9fb6-a94cfa31c603"
ICEBERG = "d1bd257c-0076-58ea-9e50-3037060c32f8"


def scenario(demands: Optional[Dict[str, int]] = None, rooms: Iterable[Room] = (),
             sessions: Iterable[Session] = (), changes: Optional[Dict[str, dict]] = None) -> Schedule:
    s, _ = load_sample()
    sess = dict(s.sessions)
    for guid, demand in (demands or {}).items():
        sess[guid] = replace(sess[guid], demand=demand, demand_kind="given")
    for guid, fields in (changes or {}).items():
        sess[guid] = replace(sess[guid], **fields)
    for x in sessions:
        sess[x.guid] = x
    all_rooms = dict(s.rooms)
    for r in rooms:
        all_rooms[r.id] = r
    return Schedule(rooms=all_rooms, sessions=sess)


def close(room: str, start: str = "10:30", end: str = "11:00") -> Closure:
    return Closure(room=room, start=t(start), end=t(end), reason="test closure")


def talk(guid: str, room: str, start: str, end: str, demand: int, **kw) -> Session:
    return Session(guid=guid, title=guid, room=room, start=t(start), end=t(end),
                   demand=demand, demand_kind="given", **kw)


NOW: datetime = t("10:20")
