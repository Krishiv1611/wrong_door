"""The one source of door instructions. Pure projections of published revisions.

The old-ticket rule (spec §2): for each session, record every (room, start, end)
it has been *published* with since the baseline. A door shows the *current*
state of every session it ever hosted whose room or time has changed since,
directly, never by following a chain of redirects. A self-redirect is dropped
only when room and time both match the current state.
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from wrongdoor.model import Session
from wrongdoor.schedule import canonical_json
from wrongdoor.store import Revision

MAX_LINES = 4
GROUP_MIN = 3


@dataclass(frozen=True)
class Placement:
    room: str
    start: datetime
    end: datetime
    rev: int


@dataclass(frozen=True)
class CardSession:
    guid: str
    title: str
    start: datetime
    end: datetime
    previously: Optional[str]
    is_new: bool
    status: str


@dataclass(frozen=True)
class Redirect:
    guid: str
    title: str
    to_room: Optional[str]
    to_start: Optional[datetime]
    state: str  # go_to, started, ended, not_listed, on_hold


@dataclass(frozen=True)
class TrackRedirect:
    track: str
    to_room: str
    count: int
    first_titles: Tuple[str, ...]
    same_times: bool


@dataclass(frozen=True)
class DoorCard:
    door: str
    door_label: str
    door_rev: int
    unavailable: Tuple[Tuple[datetime, datetime], ...]
    here: Tuple[CardSession, ...]
    redirects: Tuple[Redirect, ...]
    grouped: Tuple[TrackRedirect, ...]
    more_count: int


def _local_date(dt: datetime) -> date:
    return dt.date()  # datetimes carry the source offset, so .date() is the event-local day


def published_history(revs: Sequence[Revision], baseline_rev: int) -> Dict[str, List[Placement]]:
    """Every (room, start, end) each session was published with, from the baseline on."""
    hist: Dict[str, List[Placement]] = {}
    for rev in revs:
        if rev.number < baseline_rev:
            continue
        for guid, x in rev.snapshot.sessions.items():
            if x.status == "removed":
                continue
            places = hist.setdefault(guid, [])
            if not places or (places[-1].room, places[-1].start, places[-1].end) != (x.room, x.start, x.end):
                places.append(Placement(x.room, x.start, x.end, rev.number))
    return hist


def _redirect(x: Optional[Session], guid: str, title: str, now: Optional[datetime]) -> Redirect:
    if x is None or x.status == "removed":
        return Redirect(guid, title, None, None, "not_listed")
    if x.status == "held":
        return Redirect(guid, x.title, x.room, x.start, "on_hold")
    state = "go_to"
    if now is not None and x.end <= now:
        state = "ended"
    elif now is not None and x.start <= now:
        state = "started"
    return Redirect(guid, x.title, x.room, x.start, state)


def _build(revs: Sequence[Revision], door: str, baseline_rev: int, day: Optional[date],
           now: Optional[datetime]) -> Dict[str, Any]:
    head = revs[-1]
    current = head.snapshot.sessions
    hist = published_history(revs, baseline_rev)
    baseline_guids = {g for g, places in hist.items() if places and places[0].rev == baseline_rev}
    on_day = (lambda dt: True) if day is None else (lambda dt: _local_date(dt) == day)

    here: List[CardSession] = []
    for x in sorted(current.values(), key=lambda x: (x.start, x.guid)):
        if x.room != door or x.status == "removed" or not on_day(x.start):
            continue
        earlier = [p.room for p in hist.get(x.guid, []) if p.room != door]
        here.append(CardSession(x.guid, x.title, x.start, x.end, earlier[-1] if earlier else None,
                                x.guid not in baseline_guids, x.status))

    redirects: List[Tuple[datetime, Redirect, Optional[str]]] = []
    for guid, places in hist.items():
        hosted = [p for p in places if p.room == door and on_day(p.start)]
        if not hosted:
            continue
        x = current.get(guid)
        if x is not None and x.status == "held" and x.room == door:
            continue  # shown in `here` as on hold
        live_here = x is not None and x.status == "scheduled"
        stale = [p for p in hosted if not (live_here and (x.room, x.start, x.end) == (p.room, p.start, p.end))]
        if not stale:
            continue  # self-redirect: room and time both match the current state
        title = x.title if x is not None else guid
        redirects.append((stale[0].start, _redirect(x, guid, title, now), x.track if x else None))
    redirects.sort(key=lambda item: (item[0], item[1].title, item[1].guid))

    grouped: List[TrackRedirect] = []
    tracks = sorted({trk for _, r, trk in redirects if trk and r.state in ("go_to", "started", "ended")})
    for trk in tracks:
        members = [(old, r) for old, r, k in redirects if k == trk]
        same_day = [x for x in current.values()
                    if x.track == trk and x.status == "scheduled" and on_day(x.start)]
        rooms = {x.room for x in same_day}
        unchanged = all(r.to_start == old for old, r in members)
        if len(members) >= GROUP_MIN and len(rooms) == 1 and unchanged and door not in rooms:
            titles = tuple(r.title for _, r in members[:2])
            grouped.append(TrackRedirect(trk, rooms.pop(), len(members), titles, True))
            redirects = [item for item in redirects if item[2] != trk]

    lines = [r for _, r, _ in redirects]
    room_lines = max(0, MAX_LINES - len(grouped))
    shown, more = lines[:room_lines], len(lines) - len(lines[:room_lines])

    unavailable = tuple(sorted(
        (c.start, c.end) for c in head.closures if c.room == door and (day is None or on_day(c.start))))
    room = head.snapshot.rooms.get(door)
    return {
        "door": door, "door_label": room.label if room else door, "unavailable": unavailable,
        "here": tuple(here), "redirects": tuple(shown), "grouped": tuple(grouped), "more_count": more,
    }


def _content_key(revs: Sequence[Revision], door: str, baseline_rev: int) -> str:
    return canonical_json(_jsonable(_build(revs, door, baseline_rev, None, None)))


def door_rev(revs: Sequence[Revision], door: str, baseline_rev: Optional[int] = None) -> int:
    """The latest revision that changed this door's card (all days, no clock)."""
    base = baseline_rev if baseline_rev is not None else revs[0].number
    latest, previous = base, None
    for i in range(len(revs)):
        if revs[i].number < base:
            continue
        key = _content_key(revs[: i + 1], door, base)
        if key != previous:
            latest, previous = revs[i].number, key
    return latest


def door_card(revs: Sequence[Revision], door: str, baseline_rev: int, event_day: date,
              now: Optional[datetime] = None) -> DoorCard:
    """What door ``door`` must say on ``event_day``. ``now`` only decides started/ended."""
    built = _build(revs, door, baseline_rev, event_day, now)
    return DoorCard(door_rev=door_rev(revs, door, baseline_rev), **built)


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "__dataclass_fields__"):
        return _jsonable(asdict(value))
    return value


def card_to_dict(card: DoorCard) -> Dict[str, Any]:
    return _jsonable(card)


def card_fingerprint(card: DoorCard) -> str:
    """sha256 of the canonical card. It includes door_rev and never a clock or an age."""
    return hashlib.sha256(canonical_json(card_to_dict(card)).encode("utf-8")).hexdigest()


def classify(card: DoorCard, event_time: datetime) -> Tuple[Optional[CardSession], Optional[CardSession]]:
    """(here now, up next) at ``event_time``. Pure: the device clock never enters. Mirrored in sign.js."""
    live = [x for x in card.here if x.status == "scheduled"]
    now_on = next((x for x in live if x.start <= event_time < x.end), None)
    upcoming = sorted((x for x in live if x.start > event_time and x is not now_on), key=lambda x: (x.start, x.guid))
    nxt = upcoming[0] if upcoming else None
    return now_on, nxt
