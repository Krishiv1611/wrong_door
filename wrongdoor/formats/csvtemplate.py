"""The documented CSV template (spec §2, F2): one row per talk, as exported from a spreadsheet.

Columns: date, start, end, room, title (required); track, id, seats_needed (optional).
Rooms: an optional rooms.csv with room, seats, screen (yes/no). Times are 24-hour, event-local,
half-open. CSV carries no UTC offset, so times take the offset passed in (default: this computer's).
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from wrongdoor import rules
from wrongdoor.formats import (
    MAX_ROOMS, MAX_SESSIONS, MAX_TITLE, ImportSummary, ParseError, ParseResult, fatal,
)
from wrongdoor.model import Room, Schedule, Session
from wrongdoor.schedule import canonical_room, validate

REQUIRED = ("date", "start", "end", "room", "title")
OPTIONAL = ("track", "id", "seats_needed")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$")


def _decode(data: bytes, name: str) -> Tuple[Optional[str], Optional[ParseResult]]:
    if len(data) > rules.UPLOAD_CAP:
        return None, fatal(name, f"The file is larger than {rules.UPLOAD_CAP // 2**20} MiB.")
    try:
        return data.decode("utf-8-sig"), None
    except UnicodeDecodeError as exc:
        return None, fatal(f"{name}, byte {exc.start}", "The file is not valid UTF-8. Save it as CSV UTF-8.")


def _rooms(data: Optional[bytes]) -> Tuple[Dict[str, Room], List[ParseError]]:
    rooms: Dict[str, Room] = {}
    errors: List[ParseError] = []
    if data is None:
        return rooms, errors
    text, bad = _decode(data, "rooms.csv")
    if bad:
        return rooms, list(bad.errors)
    reader = csv.reader(io.StringIO(text, newline=""))
    header = [h.strip().lower() for h in next(reader, [])]
    if "room" not in header:
        return rooms, [ParseError("rooms.csv, row 1", "The header needs a 'room' column.")]
    for n, row in enumerate(reader, start=2):
        cells = dict(zip(header, (c.strip() for c in row)))
        if not any(cells.values()):
            continue
        rid, label = canonical_room(cells.get("room", ""))
        seats_text = cells.get("seats", "")
        try:
            seats = int(seats_text) if seats_text else None
            if seats is not None and seats <= 0:
                raise ValueError
        except ValueError:
            errors.append(ParseError(f"rooms.csv, row {n}, column seats", "Seats must be a positive whole number."))
            seats = None
        screen = cells.get("screen", "yes").lower() not in ("no", "n", "false", "0")
        rooms[rid] = Room(rid, label, seats, has_screen=screen)
    return rooms, errors


def parse_csv(data: bytes, rooms_csv: Optional[bytes], utc_offset: Optional[timedelta] = None) -> ParseResult:
    text, bad = _decode(data, "schedule.csv")
    if bad:
        return bad
    tz = timezone(utc_offset if utc_offset is not None else (datetime.now().astimezone().utcoffset() or timedelta()))
    reader = csv.reader(io.StringIO(text, newline=""))
    header_raw = next(reader, None)
    if not header_raw:
        return fatal("row 1", "The file is empty.")
    header = [h.strip().lower() for h in header_raw]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        return fatal("row 1", f"Missing column(s): {', '.join(missing)}. Use the template's header row.")
    ignored = tuple(h for h in header if h and h not in REQUIRED + OPTIONAL)
    rooms, errors = _rooms(rooms_csv)
    sessions: Dict[str, Session] = {}
    row_of: Dict[str, int] = {}
    rows_read = blank = rejected = derived = 0
    review: List[str] = []
    for n, row in enumerate(reader, start=2):
        rows_read += 1
        cells = dict(zip(header, (c.strip() for c in row)))
        if not any(cells.get(c) for c in header):
            blank += 1
            continue

        def reject(column: str, message: str) -> None:
            nonlocal rejected
            rejected += 1
            errors.append(ParseError(f"row {n}, column {column}" if column else f"row {n}", message))

        if not _DATE.match(cells.get("date", "")):
            reject("date", "Use YYYY-MM-DD, for example 2025-02-01.")
            continue
        times = {}
        for col in ("start", "end"):
            m = _TIME.match(cells.get(col, ""))
            times[col] = m
        if times["start"] is None:
            reject("start", "Use 24-hour HH:MM, for example 10:30.")
            continue
        if times["end"] is None:
            reject("end", "Use 24-hour HH:MM, for example 11:00.")
            continue
        try:
            day = datetime.strptime(cells["date"], "%Y-%m-%d")
        except ValueError:
            reject("date", "That date does not exist.")
            continue
        start = day.replace(hour=int(times["start"].group(1)), minute=int(times["start"].group(2)),
                            second=int(times["start"].group(3) or 0), tzinfo=tz)
        end = day.replace(hour=int(times["end"].group(1)), minute=int(times["end"].group(2)),
                          second=int(times["end"].group(3) or 0), tzinfo=tz)
        if end <= start:
            reject("end", "The end must be after the start.")
            continue
        title, raw_room = cells.get("title", ""), cells.get("room", "")
        if not title or not raw_room:
            reject("title" if not title else "room", "Every talk needs a title and a room.")
            continue
        if len(title) > MAX_TITLE:
            reject("title", f"The title is longer than {MAX_TITLE} characters.")
            continue
        seats_needed = cells.get("seats_needed", "")
        try:
            demand = int(seats_needed) if seats_needed else None
            if demand is not None and demand <= 0:
                raise ValueError
        except ValueError:
            reject("seats_needed", "Seats needed must be a positive whole number.")
            continue
        room_id, label = canonical_room(raw_room)
        guid = cells.get("id", "")
        if not guid:
            derived += 1
            key = f"{cells['date']}|{cells['start']}|{room_id}|{title}".encode("utf-8")
            guid = "csv-" + hashlib.sha1(key).hexdigest()[:12]
        if guid in sessions:
            reject("id", f"The id {guid} is already used in row {row_of[guid]}.")
            continue
        if room_id not in rooms:
            rooms[room_id] = Room(room_id, label, None)
        if "cancel" in title.lower():
            review.append(guid)
        sessions[guid] = Session(guid, title, room_id, start, end, demand=demand,
                                 demand_kind="given" if demand is not None else None,
                                 track=cells.get("track") or None)
        row_of[guid] = n
    if len(sessions) > MAX_SESSIONS or len(rooms) > MAX_ROOMS:
        return fatal("file", f"At most {MAX_SESSIONS} talks and {MAX_ROOMS} rooms.", rows_read)
    schedule = Schedule(rooms, sessions)
    clashes = []
    live = sorted(sessions.values(), key=lambda x: (x.room, x.start))
    for a, b in zip(live, live[1:]):
        if a.room == b.room and b.start < a.end:
            clashes.append(ParseError(f"rows {row_of[a.guid]} and {row_of[b.guid]}",
                                      f"{a.title} and {b.title} overlap in {a.room}."))
    if clashes:
        return ParseResult(None, tuple(errors + clashes), ImportSummary(rows_read, 0, rows_read - blank, blank,
                                                                       ignored, (), derived, ()))
    over = [v for v in validate(schedule) if v.code == "over_capacity"]
    errors += [ParseError(f"row {row_of[v.subject]}", f"Warning: {v.message}.") for v in over]
    unknown = tuple(sorted(r for r, x in rooms.items() if x.seats is None))
    summary = ImportSummary(rows_read, len(sessions), rejected, blank, ignored, unknown, derived, tuple(sorted(review)))
    return ParseResult(schedule, tuple(errors), summary)
