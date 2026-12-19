"""The one source of door instructions. Pure projections of published revisions.

The old-ticket rule (spec §2): for each session, record every (room, start, end)
it has been *published* with since the baseline. A door shows the *current*
state of every session it ever hosted whose room or time has changed since,
directly, never by following a chain of redirects. A self-redirect is dropped
only when room and time both match the current state.
"""
from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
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
           now: Optional[datetime], hist: Optional[Dict[str, List[Placement]]] = None,
           truncate: bool = True) -> Dict[str, Any]:
    head = revs[-1]
    current = head.snapshot.sessions
    if hist is None:
        hist = published_history(revs, baseline_rev)
    baseline_guids = {g for g, places in hist.items() if places and places[0].rev == baseline_rev}
    on_day = (lambda dt: True) if day is None else (lambda dt: _local_date(dt) == day)

    here: List[CardSession] = []
    mine = (x for x in current.values() if x.room == door and x.status != "removed" and on_day(x.start))
    for x in sorted(mine, key=lambda x: (x.start, x.guid)):  # filter first: sorting every talk per door was slow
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
    if truncate:
        tracks = sorted({trk for _, r, trk in redirects if trk and r.state in ("go_to", "started", "ended")})
        for trk in tracks:
            # Only directions can be grouped; a held or removed talk keeps its own line (A1).
            members = [(old, r) for old, r, k in redirects if k == trk and r.state in ("go_to", "started", "ended")]
            same_day = [x for x in current.values()
                        if x.track == trk and x.status == "scheduled" and on_day(x.start)]
            rooms = {x.room for x in same_day}
            unchanged = all(r.to_start == old for old, r in members)
            if len(members) >= GROUP_MIN and len(rooms) == 1 and unchanged and door not in rooms:
                titles = tuple(r.title for _, r in members[:2])
                grouped.append(TrackRedirect(trk, rooms.pop(), len(members), titles, True))
                grouped_guids = {r.guid for _, r in members}
                redirects = [item for item in redirects if item[1].guid not in grouped_guids]

        lines = [r for _, r, _ in redirects]
        room_lines = max(0, MAX_LINES - len(grouped))
        shown, more = lines[:room_lines], len(lines) - len(lines[:room_lines])
    else:
        shown, more = [r for _, r, _ in redirects], 0

    unavailable = tuple(sorted(
        (c.start, c.end) for c in head.closures if c.room == door and (day is None or on_day(c.start))))
    room = head.snapshot.rooms.get(door)
    return {
        "door": door, "door_label": room.label if room else door, "unavailable": unavailable,
        "here": tuple(here), "redirects": tuple(shown), "grouped": tuple(grouped), "more_count": more,
    }


class _DoorRevMemo:
    """door_rev results for one revision list, extended as new revisions arrive (I1)."""

    def __init__(self) -> None:
        self.revs: List[Revision] = []  # strong references: identity checks below stay valid
        self.doors: Dict[str, List[Any]] = {}  # door -> [latest rev, content key of the last prefix]


_MEMO: "OrderedDict[Tuple[int, int, Optional[date]], _DoorRevMemo]" = OrderedDict()
_MEMO_LOCK = threading.Lock()
_MEMO_MAX = 64


def _advance(memo: _DoorRevMemo, revs: Sequence[Revision], doors: Sequence[str], start: int, baseline: int,
             day: Optional[date]) -> None:
    """Fold prefixes revs[:start+1] .. revs[:len] into each door's state; one history pass per prefix."""
    for i in range(start, len(revs)):
        if revs[i].number < baseline:
            continue
        prefix = revs[: i + 1]
        hist = published_history(prefix, baseline)
        for door in doors:
            state = memo.doors[door]
            # Compare logical facts before grouping and line caps (A4).
            key = repr(_build(prefix, door, baseline, day, None, hist, truncate=False))
            if key != state[1]:
                state[0], state[1] = revs[i].number, key


def _door_revs(revs: Sequence[Revision], doors: Sequence[str], baseline: int,
               day: Optional[date] = None) -> Dict[str, int]:
    with _MEMO_LOCK:
        slot = (id(revs[0]), baseline, day)
        memo = _MEMO.get(slot)
        if memo is None or len(memo.revs) > len(revs) or any(a is not b for a, b in zip(memo.revs, revs)):
            memo = _MEMO[slot] = _DoorRevMemo()
            while len(_MEMO) > _MEMO_MAX:
                _MEMO.popitem(last=False)
        _MEMO.move_to_end(slot)
        new_doors = sorted(set(doors) - set(memo.doors))
        for door in new_doors:
            memo.doors[door] = [baseline, None]
        if new_doors and memo.revs:
            _advance(memo, memo.revs, new_doors, 0, baseline, day)
        if len(revs) > len(memo.revs):
            done = len(memo.revs)
            memo.revs = list(revs)
            _advance(memo, revs, sorted(memo.doors), done, baseline, day)
        return {door: memo.doors[door][0] for door in doors}


def door_revs(revs: Sequence[Revision], baseline_rev: Optional[int] = None,
              day: Optional[date] = None) -> Dict[str, int]:
    """door_rev for every room of the latest revision, computed together for ``day`` (None = all days)."""
    base = baseline_rev if baseline_rev is not None else revs[0].number
    return _door_revs(revs, sorted(revs[-1].snapshot.rooms), base, day)


def door_rev(revs: Sequence[Revision], door: str, baseline_rev: Optional[int] = None,
             day: Optional[date] = None) -> int:
    """The latest revision that changed this door's logical facts for ``day`` (before grouping and caps)."""
    base = baseline_rev if baseline_rev is not None else revs[0].number
    return _door_revs(revs, sorted(set(revs[-1].snapshot.rooms) | {door}), base, day)[door]


def door_card(revs: Sequence[Revision], door: str, baseline_rev: int, event_day: date,
              now: Optional[datetime] = None) -> DoorCard:
    """What door ``door`` must say on ``event_day``. ``now`` only decides started/ended."""
    built = _build(revs, door, baseline_rev, event_day, now)
    return DoorCard(door_rev=door_rev(revs, door, baseline_rev, event_day), **built)


def door_card_full(revs: Sequence[Revision], door: str, baseline_rev: int, event_day: date,
                   now: Optional[datetime] = None) -> DoorCard:
    """Every logical line for ``door`` on ``event_day``, without grouping or line caps (C3)."""
    built = _build(revs, door, baseline_rev, event_day, now, truncate=False)
    return DoorCard(door_rev=door_rev(revs, door, baseline_rev, event_day), **built)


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


# ---------------------------------------------------------------- shared wording (sign, print, static site)


def _hm(dt: Optional[datetime]) -> str:
    return dt.strftime("%H:%M") if dt else ""


def day_label(d: date) -> str:
    """'Sun 2 Feb': the day, short enough for a sign line."""
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"


def _when(dt: Optional[datetime], day: Optional[date]) -> str:
    """HH:MM, with the day in front when it is not ``day`` (I7: a talk moved to another day says which)."""
    if dt is None:
        return ""
    return _hm(dt) if day is not None and _local_date(dt) == day else f"{day_label(_local_date(dt))} {_hm(dt)}"


def redirect_text(r: Redirect, day: Optional[date] = None) -> str:
    """One redirect line. ``day`` is the day the line is shown on; other days are named. None: no day shown."""
    when = _hm(r.to_start) if day is None else _when(r.to_start, day)
    if r.state == "go_to":
        return f"Looking for {r.title}? Go to {r.to_room} · {when}"
    if r.state == "started":
        return f"{r.title} started at {when} in {r.to_room}"
    if r.state == "ended":
        return f"{r.title} has ended · it was held in {r.to_room} at {when}"
    if r.state == "not_listed":
        return f"{r.title} is no longer on the schedule"
    if r.state == "on_hold":
        return f"{r.title} · on hold · check the desk"
    return r.title


def card_lines(card: DoorCard, day: Optional[date] = None, more_url: Optional[str] = None) -> List[Tuple[str, str]]:
    """Every line a door says on ``day``, as (kind, text), in display order. Used by print and the static site."""
    lines: List[Tuple[str, str]] = []
    for start, end in card.unavailable:
        lines.append(("unavailable", f"THIS ROOM IS UNAVAILABLE {_hm(start)}–{_hm(end)}"))
    for x in card.here:
        if x.status == "held":
            lines.append(("here", f"{x.title} · on hold · check the desk"))
            continue
        text = f"{_hm(x.start)} {x.title}" + (" · New here" if x.is_new else "")
        if x.previously:
            text += f" · Previously {x.previously}"
        lines.append(("here", text))
    for g in card.grouped:
        same = " · same times" if g.same_times else ""
        lines.append(("redirect", f"The {g.track} devroom is now in {g.to_room}{same}"))
    for r in card.redirects:
        lines.append(("redirect", redirect_text(r, day)))
    if card.more_count:
        tail = more_url if more_url else "see the attendee page"
        lines.append(("redirect", f"+{card.more_count} more · {tail}"))
    return lines


# ---------------------------------------------------------------- attendee lookup


@dataclass(frozen=True)
class AttendeeAnswer:
    guid: str
    title: str
    room: Optional[str]
    start: Optional[datetime]
    state: str


def attendee_lookup(revs: Sequence[Revision], query: str, baseline_rev: int, now: datetime) -> List[AttendeeAnswer]:
    """Find talks by title, any earlier title, any room they were published in, or GUID."""
    q = query.strip().casefold()
    if not q:
        return []
    hist = published_history(revs, baseline_rev)
    titles: Dict[str, set] = {}
    for rev in revs:
        for guid, x in rev.snapshot.sessions.items():
            titles.setdefault(guid, set()).update({x.title, *x.aliases})
    current = revs[-1].snapshot.sessions
    answers = []
    for guid in sorted(set(hist) | set(current)):
        rooms = {p.room.casefold() for p in hist.get(guid, [])}
        hit = (q == guid.casefold() or q in rooms
               or any(q in t.casefold() for t in titles.get(guid, ())))
        if not hit:
            continue
        x = current.get(guid)
        title = x.title if x is not None else sorted(titles.get(guid, {guid}))[0]
        r = _redirect(x, guid, title, now)
        answers.append(AttendeeAnswer(guid, r.title, r.to_room, r.to_start, r.state))
    answers.sort(key=lambda a: (a.start is None, a.start or now, a.title))
    return answers


def talk_url(event_id: str, guid: str) -> str:
    """Event-scoped URL for one talk; HTML-escape after building."""
    from urllib.parse import quote, urlencode

    return "/t/" + quote(guid, safe="") + "?" + urlencode({"e": event_id})


def answer_text(a: AttendeeAnswer) -> str:
    if a.state == "go_to":  # an attendee may look a talk up on any day, so the answer always names its day
        return f"{a.title}: {a.room} · {_when(a.start, None)}"
    return redirect_text(Redirect(a.guid, a.title, a.room, a.start, a.state))


# ---------------------------------------------------------------- incident report


@dataclass(frozen=True)
class ReportRow:
    door: str
    old_assignment: Tuple[str, ...]
    new_assignment: Tuple[str, ...]
    latest_counted: str
    sheets_up: Tuple[str, ...]
    action_needed: Tuple[str, ...]
    revisions: Tuple[int, ...]
    sheet_notes: Tuple[str, ...]
    required_rev: int = 1
    reported_rev: Optional[int] = None
    source: Optional[str] = None
    age_s: Optional[float] = None
    stale_sheets: Tuple[str, ...] = ()
    removal: Tuple[Tuple[str, str, str], ...] = ()
    blockers_history: Tuple[str, ...] = ()
    restart_state: str = ""


@dataclass(frozen=True)
class Report:
    event_id: str
    head: int
    closed: bool
    rows: Tuple[ReportRow, ...]


def door_revisions(revs: Sequence[Revision], door: str, baseline_rev: int = 1,
                   day: Optional[date] = None) -> Tuple[int, ...]:
    """Every revision after the baseline that changed this door's logical facts for ``day``."""
    changed, previous = [], None
    for i in range(len(revs)):
        key = repr(_build(revs[: i + 1], door, baseline_rev, day, None, truncate=False))
        if previous is not None and key != previous:
            changed.append(revs[i].number)
        previous = key
    return tuple(changed)


def report(store: Any, event_id: str, mono: float, conn: Optional[Any] = None) -> Report:
    """One row per affected door or door with a stale sheet: before, now, screen, paper, blockers, history."""
    from wrongdoor import delivery  # delivery imports views lazily too; keep the layers acyclic at import time

    def build(c: Any) -> Report:
        revs = store.revisions(event_id, conn=c)
        incident = delivery.incident_state(store, event_id, mono, conn=c)
        base = revs[0].snapshot
        head = revs[-1].snapshot
        rows = []
        for door, ds in sorted(incident.doors.items()):
            if not ds.affected and not ds.paper.stale_sheets:
                continue
            old = tuple(
                f"{_when(x.start, None)} {x.title}" for x in sorted(base.sessions.values(), key=lambda x: x.start)
                if x.room == door and x.status == "scheduled")
            new = tuple(
                f"{_when(x.start, None)} {x.title}" for x in sorted(head.sessions.values(), key=lambda x: x.start)
                if x.room == door and x.status == "scheduled")
            s = ds.screen
            if s.last_door_rev is None:
                seen = "No screen has reported" if s.kind != "unassigned" else "No screen paired"
            elif s.kind == "quiet":
                seen = f"Quiet · last report {int(s.age_s or 0)}s ago · not counted"
            else:
                seen = f"Reported update {s.last_door_rev} ({int(s.age_s or 0)} s ago)"
            if ds.screen_off_confirmed:
                seen += " · screen covered/off"
            sheets = tuple(f"{sid} (old)" if sid in ds.paper.stale_sheets else sid for sid in ds.paper.posted_sheets)
            door_sheet_ids = [r["sheet_id"] for r in c.execute(
                "SELECT sheet_id FROM sheets WHERE event_id=? AND door=? ORDER BY sheet_id",
                (event_id, door)).fetchall()]
            all_sids = list(dict.fromkeys([*ds.paper.posted_sheets, *ds.paper.stale_sheets, *door_sheet_ids]))
            notes: List[str] = []
            removals: List[Tuple[str, str, str]] = []
            blockers_history: List[str] = []
            for sid in all_sids:
                ev_rows = c.execute(
                    "SELECT action, actor, at, verdict, via_desk, desk_reason FROM sheet_events "
                    "WHERE event_id=? AND sheet_id=? ORDER BY chain_seq", (event_id, sid)).fetchall()
                for r in ev_rows:
                    if r["verdict"] != "recorded":
                        label = f"{r['action']} · refused ({r['verdict'].split(':', 1)[-1]})"
                    elif r["via_desk"]:
                        label = f"{r['action']} · recorded at the desk without code: {r['desk_reason'] or ''}".strip()
                    else:
                        label = r["action"]
                    blockers_history.append(f"{sid}: {label} ({r['actor']}, {r['at']})")
                    if r["verdict"] == "recorded" and r["action"] == "removed":
                        removals.append((sid, r["actor"], r["at"]))
                    if r["verdict"] == "recorded" and r["via_desk"] and sid in ds.paper.posted_sheets:
                        notes.append(f"{sid}: {label} ({r['actor']})")
            actions = tuple(a for a in incident.actions if a.endswith(f"at {door}") or a.startswith(f"{door}:"))
            restart_state = "needs fresh report after restart" if s.kind == "unknown_since_restart" else ""
            rows.append(ReportRow(
                door, old, new, seen, sheets, actions, door_revisions(revs, door), tuple(notes),
                required_rev=ds.required_rev, reported_rev=ds.reported_rev, source=ds.source, age_s=s.age_s,
                stale_sheets=ds.paper.stale_sheets, removal=tuple(removals),
                blockers_history=tuple(blockers_history), restart_state=restart_state,
            ))
        return Report(event_id, revs[-1].number, incident.closed, tuple(rows))

    if conn is not None:
        return build(conn)
    with store.snapshot() as c:
        return build(c)


# ---------------------------------------------------------------- static attendee site (J3)

def _slug(value: str, taken: Optional[set] = None) -> str:
    import re as _re

    base = _re.sub(r"[^A-Za-z0-9._-]", "_", value).lstrip(".").lower()
    has_non_ascii = any(ord(ch) > 127 for ch in value)
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()
    if not base:
        slug = f"_{digest[:6]}"
    elif has_non_ascii:
        slug = f"{base}-{digest[:6]}"
    else:
        slug = base
    if taken is not None:
        size = 6
        while slug in taken:
            slug = f"{base or '_'}-{digest[:size]}"
            size += 2
        taken.add(slug)
    return slug


def render_static_site(revs: Sequence[Revision], baseline_rev: int, out_dir: Any, base_url: Optional[str],
                       generated: Optional[datetime] = None) -> List[Any]:
    """Write a folder of plain HTML (no scripts, relative links only) that answers old tickets offline.

    Staged into ``<out_dir>.new`` and swapped after verifying every href so a failed export never loses
    the last good copy (C4). base_url is recorded for sheets that print the site's address.
    """
    import re as _re
    import shutil
    from datetime import timedelta, timezone
    from pathlib import Path

    from wrongdoor import templates
    from wrongdoor.templates import esc

    out = Path(out_dir)
    staging = out.with_name(out.name + ".new")
    prev = out.with_name(out.name + ".prev")
    if staging.exists():
        shutil.rmtree(staging)
    (staging / "rooms").mkdir(parents=True)
    (staging / "talks").mkdir(parents=True)
    head = revs[-1]
    update = head.number
    stamp = (generated or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    hist = published_history(revs, baseline_rev)
    written: List[Any] = []

    def page(path: Any, title: str, body: str, home: str) -> None:
        path.write_text(templates.render("static_site/page.html", {
            "title": esc(title), "body": body, "update": esc(update), "generated": esc(stamp), "home": home}),
            encoding="utf-8")
        written.append(path)

    room_ids = sorted(set(head.snapshot.rooms) | {p.room for places in hist.values() for p in places})
    current = head.snapshot.sessions
    talk_ids = sorted(set(hist) | set(current))
    taken_rooms: set = set()
    taken_talks: set = set()
    room_slugs = {r: _slug(r, taken_rooms) for r in room_ids}
    talk_slugs = {g: _slug(g, taken_talks) for g in talk_ids}
    all_days: set = set()
    removed_items: List[Tuple[str, str]] = []

    try:
        for room_id in room_ids:
            days = sorted({p.start.date() for places in hist.values() for p in places if p.room == room_id}
                          | {c.start.date() for c in head.closures if c.room == room_id})
            all_days.update(days)
            sections = []
            for day in days:
                card = door_card(revs, room_id, baseline_rev, day)
                lines = "".join(f'<p class="{esc(kind)}">{esc(text)}</p>' for kind, text in card_lines(card, day))
                sections.append(f"<h2>{esc(day.strftime('%A %d %B'))}</h2>{lines or '<p>No changes.</p>'}")
            room = head.snapshot.rooms.get(room_id)
            label = room_id if room is None or room.label == room_id else f"{room_id} ({room.label})"
            body = f"<h1>{esc(label)}</h1><p>Were you told to come here? This is where each talk is now.</p>" + "".join(
                sections)
            page(staging / "rooms" / f"{room_slugs[room_id]}.html", label, body, "../index.html")

        for guid in talk_ids:
            # Answer as of before the talk starts: the static page cannot know the live time of day.
            when = min((p.start for p in hist.get(guid, [])), default=None) or current[guid].start
            found = [a for a in attendee_lookup(revs, guid, baseline_rev, when - timedelta(hours=1)) if a.guid == guid]
            if not found:
                continue
            a = found[0]
            body = f"<h1>{esc(a.title)}</h1><p class=\"redirect\">{esc(answer_text(a))}</p>"
            page(staging / "talks" / f"{talk_slugs[guid]}.html", a.title, body, "../index.html")
            if a.state == "not_listed":
                removed_items.append((guid, a.title))

        days_html = "".join(f"<li>{esc(d.strftime('%A %d %B'))}</li>" for d in sorted(all_days))
        rooms_list = "".join(f'<li><a href="rooms/{esc(room_slugs[r])}.html">{esc(r)}</a></li>' for r in room_ids)
        talks = sorted((x for x in current.values() if x.status != "removed"), key=lambda x: (x.start, x.room))
        talks_list = "".join(
            f'<li><a href="talks/{esc(talk_slugs[x.guid])}.html">{esc(_hm(x.start))} {esc(x.title)}</a>'
            f" · {esc(x.room)}</li>" for x in talks)
        removed_html = "".join(
            f'<li><a href="talks/{esc(talk_slugs[g])}.html">{esc(t)}</a></li>' for g, t in removed_items)
        index = (
            "<h1>Find your talk</h1>"
            + (f"<h2>Days</h2><ul>{days_html}</ul>" if days_html else "")
            + f"<h2>Rooms</h2><ul>{rooms_list}</ul><h2>Talks</h2><ul>{talks_list}</ul>"
            + (f"<h2>Removed talks</h2><ul>{removed_html}</ul>" if removed_html else "")
            + (f"<p>Online at {esc(base_url)}</p>" if base_url else "")
        )
        page(staging / "index.html", "Find your talk", index, "index.html")

        for f in written:
            for link in _re.findall(r'href="([^"]+)"', f.read_text(encoding="utf-8")):
                target = (f.parent / link.split("#")[0]).resolve()
                if not target.exists():
                    raise OSError(f"Broken link in {f.name}: {link}")

        if prev.exists():
            shutil.rmtree(prev)
        moved_old = False
        if out.exists():
            out.rename(prev)
            moved_old = True
        try:
            staging.rename(out)
        except BaseException:
            if moved_old and prev.exists() and not out.exists():
                prev.rename(out)
            raise
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return [out / p.relative_to(staging) for p in written]
