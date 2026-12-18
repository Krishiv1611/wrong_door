"""Frozen dataclasses only. No logic lives here."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Optional, Tuple

SESSION_STATUSES = ("scheduled", "held", "removed")
DEMAND_KINDS = ("given", "assumed")


@dataclass(frozen=True)
class Room:
    id: str
    label: str
    seats: Optional[int]
    tags: frozenset = frozenset()
    has_screen: bool = True


@dataclass(frozen=True)
class Session:
    guid: str
    title: str
    room: str
    start: datetime
    end: datetime
    demand: Optional[int] = None
    demand_kind: Optional[str] = None
    locked: bool = False
    status: str = "scheduled"
    track: Optional[str] = None
    aliases: Tuple[str, ...] = ()
    needs: frozenset = frozenset()  # room tags this session requires


@dataclass(frozen=True)
class Closure:
    room: str
    start: datetime
    end: datetime
    reason: str = ""


@dataclass(frozen=True)
class Schedule:
    rooms: Mapping[str, Room]
    sessions: Mapping[str, Session]


@dataclass(frozen=True)
class Violation:
    code: str
    subject: str
    message: str


@dataclass(frozen=True)
class ScheduleDiff:
    moved: Tuple[str, ...]
    retimed: Tuple[str, ...]
    added: Tuple[str, ...]
    removed: Tuple[str, ...]
