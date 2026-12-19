"""Rooms and event settings: seat counts, screens, labels, the notice window and assumed demand.

Each save is validated whole and written as one revision (or none, when nothing changed).
"""
from __future__ import annotations

import secrets
import sqlite3
from dataclasses import replace
from typing import Any, List, Mapping, Sequence

from wrongdoor.publish import PublishResult, _is_strict_int, _write, event_settings
from wrongdoor.schedule import validate
from wrongdoor.store import Store


def update_settings(store: Store, event_id: str, changes: Mapping[str, Any], actor: str) -> PublishResult:
    """Event name, notice minutes and assumed-demand % (K9). Recorded as a revision so history shows it."""
    current = event_settings(store, event_id)
    name = str(changes.get("name", current.name))[:120]
    notice = changes["notice_min"] if "notice_min" in changes else current.notice_min
    pct = changes["assumed_demand_pct"] if "assumed_demand_pct" in changes else current.assumed_demand_pct
    if not _is_strict_int(notice) or not _is_strict_int(pct):
        return PublishResult("rejected", None, "Notice minutes and demand % must be whole numbers.")
    if not 0 <= notice <= 120 or not 1 <= pct <= 100:
        return PublishResult("rejected", None, "Notice must be 0-120 minutes and assumed demand 1-100%.")
    said = []
    if name != current.name:
        said.append(f"name '{name}'")
    if notice != current.notice_min:
        said.append(f"notice {notice} min")
    if pct != current.assumed_demand_pct:
        said.append(f"assumed demand {pct}%")
    if not said:
        return PublishResult("duplicate", store.head(event_id).number, "Nothing changed.")
    try:
        with store.transaction() as conn:
            conn.execute("UPDATE events SET name=?, notice_min=?, assumed_demand_pct=? WHERE id=?",
                         (name, notice, pct, event_id))
            head = store.head(event_id, conn)
            rev = store.append_revision(conn, event_id, head.snapshot, head.closures, head.number, "settings",
                                        "Settings: " + ", ".join(said), actor, None, None)
    except (sqlite3.OperationalError, OSError) as exc:
        return PublishResult("not_saved", None, f"Nothing was published: the desk could not save ({exc}).")
    return PublishResult("ok", rev.number, "Settings: " + ", ".join(said))


def update_rooms(store: Store, event_id: str, edits: Sequence[Mapping[str, Any]], confirm_shortfall: bool,
                 actor: str) -> PublishResult:
    """Seats, label and screen per room. Seats below a given demand need an explicit confirmation."""
    head = store.head(event_id)
    rooms = dict(head.snapshot.rooms)
    for e in edits:
        rid = str(e.get("id", ""))
        if rid not in rooms:
            return PublishResult("rejected", None, f"Unknown room {rid!r}.")
        r = rooms[rid]
        raw_seats = e.get("seats", r.seats)
        if raw_seats in (None, ""):
            seats = None
        elif not _is_strict_int(raw_seats):
            return PublishResult("rejected", None, f"Seats for {rid} must be a whole number.")
        elif raw_seats < 0:
            return PublishResult("rejected", None, f"Seats for {rid} must be 0 or more.")
        else:
            seats = raw_seats
        rooms[rid] = replace(r, seats=seats, label=str(e.get("label") or r.label)[:80],
                             has_screen=bool(e.get("has_screen", r.has_screen)))
    draft = replace(head.snapshot, rooms=rooms)
    if draft == head.snapshot:
        return PublishResult("unchanged", head.number, "Nothing changed.")
    short = [v.message for v in validate(draft) if v.code == "over_capacity"]
    if short and not confirm_shortfall:
        return PublishResult("rejected", None, "Seat warning: " + "; ".join(short) + ". Confirm to save anyway.")
    reason = "Rooms: " + ", ".join(sorted(str(e.get("id")) for e in edits))
    if short:
        reason += " (confirmed seat shortfall: " + "; ".join(short) + ")"
    return _write(store, event_id, head.number, draft, head.closures, "rooms", reason, actor,
                  f"rooms-{secrets.token_hex(6)}", "rooms")


def update_event_setup(store: Store, event_id: str, base_rev: int, rooms_edits: Sequence[Mapping[str, Any]],
                       settings_changes: Mapping[str, Any], confirm_shortfall: bool, actor: str) -> PublishResult:
    """Validate and save rooms and settings together in one base-revision-checked transaction (B7)."""
    if not _is_strict_int(base_rev):
        return PublishResult("rejected", None, "base_rev must be a whole number.")
    current = event_settings(store, event_id)
    name = str(settings_changes.get("name", current.name))[:120]
    notice = settings_changes["notice_min"] if "notice_min" in settings_changes else current.notice_min
    pct = (settings_changes["assumed_demand_pct"] if "assumed_demand_pct" in settings_changes
           else current.assumed_demand_pct)
    if not _is_strict_int(notice) or not _is_strict_int(pct):
        return PublishResult("rejected", None, "Notice minutes and demand % must be whole numbers.")
    if not 0 <= notice <= 120 or not 1 <= pct <= 100:
        return PublishResult("rejected", None, "Notice must be 0-120 minutes and assumed demand 1-100%.")
    try:
        with store.transaction() as conn:
            head = store.head(event_id, conn)
            if head.number != base_rev:
                return PublishResult("conflict", None, "Someone published another change first. Re-open settings.")
            rooms = dict(head.snapshot.rooms)
            changed_rooms: List[str] = []
            for e in rooms_edits:
                if not isinstance(e, Mapping):
                    return PublishResult("rejected", None, "Each room edit must be an object.")
                rid = str(e.get("id", ""))
                if rid not in rooms:
                    return PublishResult("rejected", None, f"Unknown room {rid!r}.")
                r = rooms[rid]
                raw_seats = e.get("seats", r.seats)
                if raw_seats in (None, ""):
                    seats = None
                elif not _is_strict_int(raw_seats):
                    return PublishResult("rejected", None, f"Seats for {rid} must be a whole number.")
                elif raw_seats < 0:
                    return PublishResult("rejected", None, f"Seats for {rid} must be 0 or more.")
                else:
                    seats = raw_seats
                updated = replace(r, seats=seats, label=str(e.get("label") or r.label)[:80],
                                  has_screen=bool(e.get("has_screen", r.has_screen)))
                if updated != r:
                    changed_rooms.append(rid)
                rooms[rid] = updated
            draft = replace(head.snapshot, rooms=rooms)
            short = [v.message for v in validate(draft) if v.code == "over_capacity"]
            if short and not confirm_shortfall:
                return PublishResult("rejected", None,
                                     "Seat warning: " + "; ".join(short) + ". Confirm to save anyway.")
            said: List[str] = []
            if name != current.name:
                said.append(f"name '{name}'")
            if notice != current.notice_min:
                said.append(f"notice {notice} min")
            if pct != current.assumed_demand_pct:
                said.append(f"assumed demand {pct}%")
            if changed_rooms:
                said.append("rooms " + ", ".join(sorted(changed_rooms)))
            if not said:
                return PublishResult("unchanged", head.number, "Nothing changed.")
            reason = "Setup: " + ", ".join(said)
            if short:
                reason += " (confirmed seat shortfall: " + "; ".join(short) + ")"
            conn.execute("UPDATE events SET name=?, notice_min=?, assumed_demand_pct=? WHERE id=?",
                         (name, notice, pct, event_id))
            store.fault("write_fails")
            rev = store.append_revision(conn, event_id, draft, head.closures, head.number, "setup", reason, actor,
                                        f"setup-{secrets.token_hex(6)}", "setup")
    except (sqlite3.OperationalError, OSError) as exc:
        return PublishResult("not_saved", None, f"Nothing was saved ({exc}).")
    return PublishResult("ok", rev.number, reason)
