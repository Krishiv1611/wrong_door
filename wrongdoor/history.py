"""Scenario H: FOSDEM 2025's real published history, J (30 January capture) then A (final). CC BY 2.0 BE."""
from __future__ import annotations

import json
from importlib import resources
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple

from wrongdoor.model import Schedule
from wrongdoor.schedule import schedule_from_dict
from wrongdoor.store import Revision

DATA = resources.files("wrongdoor") / "data" / "fosdem2025"  # a folder or inside wrongdoor.pyz
HISTORY_EVENT = "fosdem2025-history"
HISTORY_NAME = "FOSDEM 2025 history (real 30 Jan → final changes)"
HISTORY_SOURCE = "FOSDEM 2025: schedule of 30 Jan 09:56 UTC vs final schedule (archive.fosdem.org)"


@dataclass(frozen=True)
class TicketAnswer:
    title: str
    old_room: str
    old_start: str
    answer_line: str
    source: str
    guid: str = ""


def ticket_candidates(revs, room: str, day: date, hhmm: str, title_part: str):
    """All unique sessions (by GUID) across revisions matching room, day, start HH:MM, and title substring."""
    by_guid = {}
    room_key = room.strip().casefold()
    title_key = title_part.strip().casefold()
    hhmm_key = hhmm.strip()
    if not title_key:
        return ()
    for rev in revs:
        for session in rev.snapshot.sessions.values():
            if (session.status != "removed"
                    and session.room.casefold() == room_key
                    and session.start.date() == day
                    and session.start.strftime("%H:%M") == hhmm_key
                    and title_key in session.title.casefold()):
                by_guid.setdefault(session.guid, session)
    return tuple(sorted(by_guid.values(), key=lambda s: (s.title.casefold(), s.guid)))


def _answer_for_session(revs, match, day: date, hhmm: str, source: str = HISTORY_SOURCE) -> TicketAnswer:
    from wrongdoor import views

    arrival = match.start - timedelta(minutes=5)
    card = views.door_card_full(revs, match.room, 1, day, now=arrival)
    redir = next((r for r in card.redirects if r.guid == match.guid), None)
    if redir is not None:
        line = views.redirect_text(redir, day)
    else:
        here = next((x for x in card.here if x.guid == match.guid), None)
        if here is not None and here.status == "held":
            line = f"{here.title} · on hold · check the desk"
        else:
            line = f"{match.title} is in {match.room} · {hhmm}"
    return TicketAnswer(match.title, match.room, match.start.isoformat(), line, source, match.guid)


def load_schedule(name: str) -> Schedule:
    return schedule_from_dict(json.loads((DATA / f"{name}.json").read_text(encoding="utf-8")))


def load_history() -> Tuple[Revision, Revision]:
    """J as baseline revision 1 and A as revision 2, in memory (no store)."""
    j, a = load_schedule("J"), load_schedule("A")
    return (Revision(HISTORY_EVENT, 1, j, (), None, "history", "30 January schedule", "fosdem", "", None, None),
            Revision(HISTORY_EVENT, 2, a, (), 1, "history", "final schedule", "fosdem", "", None, None))


def create_history_event(store) -> str:
    """Scenario H through the product's own path: create from J, load the newer version A, publish it."""
    from wrongdoor.formats import export_frab
    from wrongdoor.publish import preview_reimport, publish

    tz = timezone(timedelta(hours=1))
    before = datetime(2025, 1, 31, 12, 0, tzinfo=tz)
    ev = store.create_event("historical-real", load_schedule("J"), before, name=HISTORY_NAME)
    p, _ = preview_reimport(store, ev, export_frab(load_schedule("A"), {"title": "FOSDEM 2025"}), "frab", before)
    res = publish(store, ev, p.id, "history-a", "history-a", "fosdem", before, ack_diff_hash=p.diff_hash)
    if res.kind != "ok":
        raise RuntimeError(f"Scenario H could not publish A: {res.reason}")
    store.set_replay_now(ev, datetime(2025, 2, 1, 13, 55, tzinfo=tz))  # the Nextcloud old ticket's moment
    return ev


def resolve_old_ticket(store, event_id: str, room: str, day: date, hhmm: str, title_part: str,
                       guid: Optional[str] = None):
    """Return (answer, candidates) for an archived historical-real event."""
    return resolve_ticket(store.revisions(event_id), room, day, hhmm, title_part, guid)


def resolve_ticket(revs, room: str, day: date, hhmm: str, title_part: str, guid: Optional[str] = None):
    """Resolve the ticket against an explicit pair of archive revisions."""
    candidates = ticket_candidates(revs, room, day, hhmm, title_part)
    if not candidates:
        return None, ()
    if guid:
        picked = next((s for s in candidates if s.guid == guid), None)
        if picked is None:
            return None, ()
        return _answer_for_session(revs, picked, day, hhmm.strip()), candidates
    if len(candidates) > 1:
        return None, candidates
    return _answer_for_session(revs, candidates[0], day, hhmm.strip()), candidates


def old_ticket_answer(store, event_id: str, room: str, day: date, hhmm: str,
                      title_part: str, guid: Optional[str] = None) -> Optional[TicketAnswer]:
    """Answer what the door sign would say 5 minutes before an old ticket's scheduled start (C5)."""
    ans, _ = resolve_old_ticket(store, event_id, room, day, hhmm, title_part, guid=guid)
    return ans
