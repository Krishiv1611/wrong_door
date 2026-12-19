"""pretalx/frab ``schedule.xml``: parse (hostile input in mind) and export."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Dict, List, Mapping
from xml.sax.saxutils import escape

from wrongdoor import rules
from wrongdoor.formats import (
    MAX_ROOMS, MAX_SESSIONS, MAX_TITLE, ImportSummary, ParseError, ParseResult, fatal,
)
from wrongdoor.model import Room, Schedule, Session
from wrongdoor.schedule import canonical_room, validate

_DURATION = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


def _text(el: ET.Element, tag: str) -> str:
    found = el.find(tag)
    return (found.text or "").strip() if found is not None else ""


def parse_frab(data: bytes) -> ParseResult:
    if len(data) > rules.UPLOAD_CAP:
        return fatal("file", f"The file is larger than {rules.UPLOAD_CAP // 2**20} MiB.")
    upper = data.upper()  # the whole file: a DOCTYPE after a long comment is still refused (A5)
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        return fatal("file", "DOCTYPE and ENTITY declarations are not accepted.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return fatal(f"byte {exc.start}", "The file is not valid UTF-8.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        line, col = exc.position
        return fatal(f"line {line}, column {col}", f"Not well-formed XML: {exc}")
    events = list(root.iter("event"))
    if len(events) > MAX_SESSIONS:
        return fatal("file", f"More than {MAX_SESSIONS} sessions.", len(events))
    rooms: Dict[str, Room] = {}
    sessions: Dict[str, Session] = {}
    errors: List[ParseError] = []
    review: List[str] = []
    for n, ev in enumerate(events, start=1):
        guid = (ev.get("guid") or "").strip() or (f"id-{ev.get('id')}" if ev.get("id") else "")
        where = f"event {n} ({guid or 'no id'})"
        if not guid:
            errors.append(ParseError(where, "The event has no guid or id."))
            continue
        if guid in sessions:
            return fatal(where, f"Duplicate guid {guid}.", len(events))
        title = _text(ev, "title")
        raw_room = _text(ev, "room")
        date_text = _text(ev, "date")
        dur = _DURATION.match(_text(ev, "duration"))
        if not title or not raw_room:
            errors.append(ParseError(where, "The event needs a title and a room."))
            continue
        if len(title) > MAX_TITLE:
            errors.append(ParseError(where, f"The title is longer than {MAX_TITLE} characters."))
            continue
        try:
            start = datetime.fromisoformat(date_text.replace("Z", "+00:00"))
        except ValueError:
            errors.append(ParseError(where, "The <date> is not an ISO date-time."))
            continue
        if start.tzinfo is None:
            errors.append(ParseError(where, "The <date> has no UTC offset."))
            continue
        if dur is None:
            errors.append(ParseError(where, "The <duration> is not HH:MM."))
            continue
        dh, dm, ds = int(dur.group(1)), int(dur.group(2)), int(dur.group(3) or 0)
        if dm >= 60 or ds >= 60:
            errors.append(ParseError(where, "The <duration> minutes and seconds must be below 60."))
            continue
        delta = timedelta(hours=dh, minutes=dm, seconds=ds)
        if delta <= timedelta(0) or delta > timedelta(hours=24):
            errors.append(ParseError(where, "The <duration> must be more than 0 and at most 24 hours."))
            continue
        end = start + delta
        room_id, label = canonical_room(raw_room)
        if room_id not in rooms:
            rooms[room_id] = Room(room_id, label, None)
        if "cancel" in title.lower():
            review.append(guid)
        sessions[guid] = Session(guid, title, room_id, start, end, track=_text(ev, "track") or None)
    if len(rooms) > MAX_ROOMS:
        return fatal("file", f"More than {MAX_ROOMS} rooms.", len(events))
    schedule = Schedule(rooms, sessions)
    for v in validate(schedule):
        if v.code == "double_booked":
            return ParseResult(None, tuple(errors) + (ParseError(f"room {v.subject}", v.message),),
                               ImportSummary(len(events), 0, len(events), 0, (), (), 0, ()))
    summary = ImportSummary(len(events), len(sessions), len(events) - len(sessions), 0, (),
                            tuple(sorted(r for r, x in rooms.items() if x.seats is None)), 0, tuple(sorted(review)))
    return ParseResult(schedule, tuple(errors), summary)


def export_frab(s: Schedule, meta: Mapping[str, str]) -> bytes:
    """A minimal frab ``schedule.xml``: days, rooms and events with guid, date, duration, room, title, track."""
    days: Dict[str, Dict[str, List[Session]]] = {}
    for x in sorted(s.sessions.values(), key=lambda x: (x.start, x.room, x.guid)):
        if x.status == "removed":
            continue
        days.setdefault(x.start.date().isoformat(), {}).setdefault(x.room, []).append(x)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<schedule>",
           f"  <conference><title>{escape(meta.get('title', 'Schedule'))}</title></conference>"]
    for i, (day, by_room) in enumerate(sorted(days.items()), start=1):
        out.append(f'  <day index="{i}" date="{day}">')
        for room_id, talks in sorted(by_room.items()):
            room = s.rooms.get(room_id)
            name = room_id if room is None or room.label == room_id else f"{room_id} ({room.label})"
            out.append(f'    <room name="{escape(name, {chr(34): "&quot;"})}">')
            for x in talks:
                total_s = int((x.end - x.start).total_seconds())
                dh, rem = divmod(total_s, 3600)
                dm, ds = divmod(rem, 60)
                dur_text = f"{dh:02d}:{dm:02d}:{ds:02d}" if ds else f"{dh:02d}:{dm:02d}"
                start_text = x.start.strftime("%H:%M:%S") if x.start.second else x.start.strftime("%H:%M")
                out.append(f'      <event guid="{escape(x.guid, {chr(34): "&quot;"})}">'
                           f"<date>{x.start.isoformat()}</date><start>{start_text}</start>"
                           f"<duration>{dur_text}</duration><room>{escape(name)}</room>"
                           f"<title>{escape(x.title)}</title>"
                           + (f"<track>{escape(x.track)}</track>" if x.track else "") + "</event>")
            out.append("    </room>")
        out.append("  </day>")
    out.append("</schedule>")
    return ("\n".join(out) + "\n").encode("utf-8")
