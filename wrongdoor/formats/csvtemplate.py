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
from typing import Any, Dict, List, Optional, Tuple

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


Problem = Tuple[str, str]  # (column, message) for a rejected row


def _times(cells: Dict[str, str], tz: timezone) -> Tuple[Optional[Tuple[datetime, datetime]], Optional[Problem]]:
    """The row's start and end, or the column and message that explain why the row is rejected."""
    if not _DATE.match(cells.get("date", "")):
        return None, ("date", "Use YYYY-MM-DD, for example 2025-02-01.")
    found = {col: _TIME.match(cells.get(col, "")) for col in ("start", "end")}
    if found["start"] is None:
        return None, ("start", "Use 24-hour HH:MM, for example 10:30.")
    if found["end"] is None:
        return None, ("end", "Use 24-hour HH:MM, for example 11:00.")
    try:
        day = datetime.strptime(cells["date"], "%Y-%m-%d")
    except ValueError:
        return None, ("date", "That date does not exist.")
    start, end = (day.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=int(m.group(3) or 0), tzinfo=tz)
                  for m in (found["start"], found["end"]))
    if end <= start:
        return None, ("end", "The end must be after the start.")
    return (start, end), None


def _row(cells: Dict[str, str], tz: timezone) -> Tuple[Optional[Dict[str, Any]], Optional[Problem]]:
    """One talk's fields from a CSV row, or why the row is rejected."""
    when, problem = _times(cells, tz)
    if problem:
        return None, problem
    title, raw_room = cells.get("title", ""), cells.get("room", "")
    if not title or not raw_room:
        return None, ("title" if not title else "room", "Every talk needs a title and a room.")
    if len(title) > MAX_TITLE:
        return None, ("title", f"The title is longer than {MAX_TITLE} characters.")
    seats_needed = cells.get("seats_needed", "")
    try:
        demand = int(seats_needed) if seats_needed else None
        if demand is not None and demand <= 0:
            raise ValueError
    except ValueError:
        return None, ("seats_needed", "Seats needed must be a positive whole number.")
    room_id, label = canonical_room(raw_room)
    return {"title": title, "room": room_id, "label": label, "start": when[0], "end": when[1], "demand": demand,
            "track": cells.get("track") or None}, None


def _guid(cells: Dict[str, str], row: Dict[str, Any]) -> Tuple[str, bool]:
    """The row's id, or a stable one derived from date, start, room and title (True when derived)."""
    if cells.get("id", ""):
        return cells["id"], False
    key = f"{cells['date']}|{cells['start']}|{row['room']}|{row['title']}".encode("utf-8")
    return "csv-" + hashlib.sha1(key).hexdigest()[:12], True


def _header(text: str) -> Tuple[Any, Optional[List[str]], Optional[ParseResult]]:
    reader = csv.reader(io.StringIO(text, newline=""))
    header_raw = next(reader, None)
    if not header_raw:
        return reader, None, fatal("row 1", "The file is empty.")
    header = [h.strip().lower() for h in header_raw]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        return reader, None, fatal("row 1", f"Missing column(s): {', '.join(missing)}. Use the template's header row.")
    return reader, header, None


def parse_csv(data: bytes, rooms_csv: Optional[bytes], utc_offset: Optional[timedelta] = None) -> ParseResult:
    """The CSV template as a schedule. Every row is accounted for: imported, rejected (with why) or blank."""
    text, bad = _decode(data, "schedule.csv")
    if bad:
        return bad
    tz = timezone(utc_offset if utc_offset is not None else (datetime.now().astimezone().utcoffset() or timedelta()))
    reader, header, bad = _header(text)
    if bad:
        return bad
    ignored = tuple(h for h in header if h and h not in REQUIRED + OPTIONAL)
    rooms, errors = _rooms(rooms_csv)
    sessions: Dict[str, Session] = {}
    row_of: Dict[str, int] = {}
    counts = {"read": 0, "blank": 0, "rejected": 0, "derived": 0}
    review: List[str] = []
    for n, raw in enumerate(reader, start=2):
        counts["read"] += 1
        cells = dict(zip(header, (c.strip() for c in raw)))
        if not any(cells.get(c) for c in header):
            counts["blank"] += 1
            continue
        row, problem = _row(cells, tz)
        guid, derived = _guid(cells, row) if row else ("", False)
        counts["derived"] += derived  # counted as before, even if the row is then rejected as a duplicate
        if row and guid in sessions:
            problem = ("id", f"The id {guid} is already used in row {row_of[guid]}.")
        if problem:
            counts["rejected"] += 1
            errors.append(ParseError(f"row {n}, column {problem[0]}" if problem[0] else f"row {n}", problem[1]))
            continue
        rooms.setdefault(row["room"], Room(row["room"], row["label"], None))
        if "cancel" in row["title"].lower():
            review.append(guid)
        sessions[guid] = Session(guid, row["title"], row["room"], row["start"], row["end"], demand=row["demand"],
                                 demand_kind="given" if row["demand"] is not None else None, track=row["track"])
        row_of[guid] = n
    return _finish(rooms, sessions, row_of, errors, counts, ignored, review)


def _finish(rooms: Dict[str, Room], sessions: Dict[str, Session], row_of: Dict[str, int], errors: List[ParseError],
            counts: Dict[str, int], ignored: Tuple[str, ...], review: List[str]) -> ParseResult:
    """Whole-file checks after every row: size limits, overlaps in one room, seat warnings, the summary."""
    if len(sessions) > MAX_SESSIONS or len(rooms) > MAX_ROOMS:
        return fatal("file", f"At most {MAX_SESSIONS} talks and {MAX_ROOMS} rooms.", counts["read"])
    schedule = Schedule(rooms, sessions)
    clashes = []
    live = sorted(sessions.values(), key=lambda x: (x.room, x.start))
    for a, b in zip(live, live[1:]):
        if a.room == b.room and b.start < a.end:
            clashes.append(ParseError(f"rows {row_of[a.guid]} and {row_of[b.guid]}",
                                      f"{a.title} and {b.title} overlap in {a.room}."))
    if clashes:
        return ParseResult(None, tuple(errors + clashes), ImportSummary(
            counts["read"], 0, counts["read"] - counts["blank"], counts["blank"], ignored, (), counts["derived"], ()))
    over = [v for v in validate(schedule) if v.code == "over_capacity"]
    errors += [ParseError(f"row {row_of[v.subject]}", f"Warning: {v.message}.") for v in over]
    unknown = tuple(sorted(r for r, x in rooms.items() if x.seats is None))
    summary = ImportSummary(counts["read"], len(sessions), counts["rejected"], counts["blank"], ignored, unknown,
                            counts["derived"], tuple(sorted(review)))
    return ParseResult(schedule, tuple(errors), summary)
