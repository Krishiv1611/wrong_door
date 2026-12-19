"""Preview and publish: the only way a change reaches the doors.

A preview binds {base_rev, inputs_hash, event_time, plan}. Publish checks, in order:
1. the idempotency key (same key and digest → the original result; a different digest → rejected);
2. the head still equals the preview's base (else conflict);
3. the inputs are unchanged (else expired);
4. every moved session may still move at the publish time (else expired, naming it);
then writes one revision in one transaction. A failed write publishes nothing (not_saved).
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from wrongdoor import rules
from wrongdoor.model import Closure, Schedule, Session
from wrongdoor.repair import Move, RepairOutcome, demand_for, repair
from wrongdoor.schedule import (
    canonical_json,
    closures_from_list,
    closures_to_list,
    may_move,
    schedule_from_dict,
    validate,
    schedule_to_dict,
)
from wrongdoor.store import Revision, Store, utc_now

RESULT_KINDS = ("ok", "duplicate", "unchanged", "conflict", "expired", "rejected", "not_saved")
PUBLISHABLE = ("plan_minimal", "plan_unproven", "restore", "manual")
MANUAL_KINDS = ("move", "swap", "retime", "cancel", "add")
KNOWN_SOURCES = ("create", "reimport", "manual", "repair", "restore", "hold", "release", "rooms", "settings", "setup")


@dataclass(frozen=True)
class DeskDecisions:
    cancelled: FrozenSet[str]
    added: FrozenSet[str]
    ambiguous: FrozenSet[str]


def desk_decisions(revs: Sequence[Revision]) -> DeskDecisions:
    """Derive desk cancellations and additions from manual revisions across any number of file imports (B2)."""
    by_num = {r.number: r for r in revs}
    cancelled: set[str] = set()
    added: set[str] = set()
    ambiguous: set[str] = set()
    for rev in revs:
        is_file = rev.source in ("create", "reimport") or rev.reason.endswith("Newer version of the schedule.")
        if rev.source == "manual" and rev.parent in by_num:
            before = by_num[rev.parent].snapshot.sessions
            after = rev.snapshot.sessions
            for g in set(before) | set(after):
                b, a = before.get(g), after.get(g)
                if b is None and a is not None and a.status != "removed":
                    added.add(g)
                    cancelled.discard(g)
                elif b is not None and a is not None:
                    if b.status != "removed" and a.status == "removed":
                        cancelled.add(g)
                        added.discard(g)
                    elif b.status == "removed" and a.status != "removed":
                        cancelled.discard(g)
        elif is_file:
            kept_set = set(json.loads(rev.desk_kept)) if rev.desk_kept else set()
            for g, x in rev.snapshot.sessions.items():
                if g in added and x.status != "removed" and g not in kept_set:
                    added.discard(g)
                    ambiguous.add(g)
        elif rev.source not in KNOWN_SOURCES and rev.parent in by_num:
            before = by_num[rev.parent].snapshot.sessions
            after = rev.snapshot.sessions
            for g in set(before) | set(after):
                b, a = before.get(g), after.get(g)
                if (b is None) != (a is None) or (b and a and b.status != a.status):
                    ambiguous.add(g)
    return DeskDecisions(frozenset(cancelled), frozenset(added), frozenset(ambiguous))


class ReimportRefused(ValueError):
    """A replacement file had rejected rows, fatal errors, or no talks; nothing changed."""

    def __init__(self, problems: Sequence[str]):
        self.problems: Tuple[str, ...] = tuple(problems)
        super().__init__("; ".join(self.problems) or "Replacement file refused.")


@dataclass(frozen=True)
class TalkChange:
    guid: str
    title: str
    changes: Tuple[Tuple[str, str, str], ...]
    flags: FrozenSet[str]


@dataclass(frozen=True)
class Preview:
    id: str
    base_rev: int
    inputs_hash: str
    event_time: datetime
    outcome: Optional[RepairOutcome]
    draft: Schedule
    closures: Tuple[Closure, ...]
    affected: Tuple[Tuple[str, Optional[int], str], ...] = ()  # (guid, demand, given|assumed) to ask about
    diff: Tuple[TalkChange, ...] = ()
    diff_hash: str = ""


@dataclass(frozen=True)
class PublishResult:
    kind: str
    revision: Optional[int]
    reason: str


# ---------------------------------------------------------------- inputs and serialisation


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def event_settings(store: Store, event_id: str) -> rules.EventSettings:
    e = store.event(event_id)
    return rules.EventSettings(
        name=e["name"] or "",
        notice_min=e["notice_min"] if e["notice_min"] is not None else rules.NOTICE_MIN,
        assumed_demand_pct=e["assumed_demand_pct"] if e["assumed_demand_pct"] is not None
        else rules.ASSUMED_DEMAND_PCT)


def _notice(store: Store, event_id: str) -> int:
    return event_settings(store, event_id).notice_min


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


def _inputs_hash(base: Schedule, base_rev: int, inputs: Mapping[str, Any]) -> str:
    held = sorted(g for g, x in base.sessions.items() if x.status == "held")
    locked = sorted(g for g, x in base.sessions.items() if x.locked)
    payload = {"base_rev": base_rev, "held": held, "locked": locked, **inputs}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def outcome_to_dict(o: RepairOutcome) -> Dict[str, Any]:
    return {"kind": o.kind, "moves": [m.__dict__ for m in o.moves], "tie_break_checked": o.tie_break_checked,
            "searched_to_k": o.searched_to_k, "explanation": list(o.explanation),
            "needs_decision": list(o.needs_decision),
            "needs_seats_rooms": list(o.needs_seats_rooms), "suggestions": list(o.suggestions)}


def outcome_from_dict(d: Dict[str, Any]) -> RepairOutcome:
    return RepairOutcome(d["kind"], tuple(Move(**m) for m in d["moves"]), d["tie_break_checked"],
                         d["searched_to_k"], tuple(d["explanation"]), tuple(d["needs_decision"]),
                         tuple(d.get("needs_seats_rooms") or ()), tuple(d.get("suggestions") or ()))


def _diff_to_list(diff: Sequence[TalkChange]) -> List[Dict[str, Any]]:
    return [{"guid": tc.guid, "title": tc.title, "changes": [list(c) for c in tc.changes],
             "flags": sorted(tc.flags)} for tc in diff]


def _diff_from_list(items: Sequence[Mapping[str, Any]]) -> Tuple[TalkChange, ...]:
    return tuple(TalkChange(str(d["guid"]), str(d["title"]),
                            tuple((str(c[0]), str(c[1]), str(c[2])) for c in d.get("changes", ())),
                            frozenset(str(f) for f in d.get("flags", ()))) for d in items)


def _diff_hash(diff: Sequence[TalkChange]) -> str:
    return hashlib.sha256(canonical_json(_diff_to_list(diff)).encode("utf-8")).hexdigest()


def _talk_diff(old: Schedule, new: Schedule, now: datetime, notice_min: int) -> Tuple[TalkChange, ...]:
    out: List[TalkChange] = []
    for guid in sorted(set(old.sessions) | set(new.sessions)):
        before = old.sessions.get(guid)
        after = new.sessions.get(guid)
        changes: List[Tuple[str, str, str]] = []
        flags: set[str] = set()
        if before is None and after is not None:
            if after.status == "removed":
                continue
            changes = [("status", "", after.status), ("room", "", after.room),
                       ("start", "", after.start.isoformat()), ("end", "", after.end.isoformat()),
                       ("title", "", after.title)]
            if after.track:
                changes.append(("track", "", after.track))
            if after.demand is not None:
                changes.append(("demand", "", str(after.demand)))
            title = after.title
        elif before is not None and after is not None:
            for field in ("room", "start", "end", "title", "track", "status", "demand"):
                bv = getattr(before, field)
                av = getattr(after, field)
                if bv != av:
                    bs = bv.isoformat() if isinstance(bv, datetime) else ("" if bv is None else str(bv))
                    as_ = av.isoformat() if isinstance(av, datetime) else ("" if av is None else str(av))
                    changes.append((field, bs, as_))
            if not changes:
                continue
            title = after.title
            if after.status == "removed" and before.status != "removed":
                flags.add("destructive")
            if before.start <= now:
                flags.add("started")
            elif (before.start - now).total_seconds() < notice_min * 60:
                flags.add("near_start")
            if before.locked:
                flags.add("locked")
            if before.status == "held":
                flags.add("held")
        else:
            continue
        out.append(TalkChange(guid, title, tuple(changes), frozenset(flags)))
    out.sort(key=lambda tc: (not bool(tc.flags), tc.title.casefold(), tc.guid))
    return tuple(out)


def _save_preview(store: Store, event_id: str, p: Preview, inputs: Mapping[str, Any]) -> None:
    payload = {"inputs": dict(inputs), "draft": schedule_to_dict(p.draft),
               "closures": closures_to_list(p.closures),
               "outcome": outcome_to_dict(p.outcome) if p.outcome else None,
               "diff": _diff_to_list(p.diff), "diff_hash": p.diff_hash}
    with store.transaction() as conn:
        conn.execute("INSERT INTO previews (id, event_id, base_rev, inputs_hash, event_time, payload, created_at)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (p.id, event_id, p.base_rev, p.inputs_hash, p.event_time.isoformat(),
                      canonical_json(payload), utc_now()))


def load_preview(store: Store, event_id: str, preview_id: str) -> Tuple[Preview, Dict[str, Any]]:
    with store.read() as conn:
        row = conn.execute("SELECT * FROM previews WHERE id=? AND event_id=?", (preview_id, event_id)).fetchone()
    if row is None:
        raise KeyError(preview_id)
    payload = json.loads(row["payload"])
    p = Preview(row["id"], row["base_rev"], row["inputs_hash"], datetime.fromisoformat(row["event_time"]),
                outcome_from_dict(payload["outcome"]) if payload["outcome"] else None,
                schedule_from_dict(payload["draft"]), closures_from_list(payload["closures"]),
                diff=_diff_from_list(payload.get("diff", ())), diff_hash=payload.get("diff_hash", ""))
    return p, payload["inputs"]


# ---------------------------------------------------------------- preview


def _closure_inputs(store: Store, event_id: str, closures: Sequence[Closure], demands: Mapping[str, int],
                    now: datetime, notice_override_reason: Optional[str], reopen: Sequence[str]) -> Tuple[Any, ...]:
    """Validated inputs shared by a closure preview and a person's own plan: head, base, closures, settings."""
    head = store.head(event_id)
    if notice_override_reason is not None and not str(notice_override_reason).strip():
        raise ValueError("Notice override reason cannot be empty.")
    override = str(notice_override_reason).strip() if notice_override_reason is not None else None
    sessions = dict(head.snapshot.sessions)
    for guid, demand in demands.items():
        if guid not in sessions:
            raise KeyError(f"unknown session {guid}")
        if not _is_strict_int(demand) or demand < 1:
            raise ValueError(f"Demand for {guid} must be a whole number of at least 1.")
        sessions[guid] = replace(sessions[guid], demand=demand, demand_kind="given")
    expected_tz = store.event_tz(event_id)
    expected_offset = now.utcoffset() if now.tzinfo is not None else None
    if sessions:
        first_s = next(iter(sessions.values()))
        if first_s.start.tzinfo is not None:
            expected_offset = first_s.start.utcoffset()
    _ = expected_tz
    closed_rooms = {c.room for c in head.closures}
    reopened = set(reopen)
    for r in sorted(reopened):
        if r not in closed_rooms:
            raise ValueError(f"Room {r!r} has no closure to reopen.")
    kept_closures = [c for c in head.closures if c.room not in reopened]
    seen_closures = {(c.room, c.start, c.end) for c in kept_closures}
    for c in closures:
        if c.room not in head.snapshot.rooms:
            raise ValueError(f"Unknown room {c.room!r}.")
        if c.start.tzinfo is None or c.end.tzinfo is None:
            raise ValueError("Closure times must include a UTC offset.")
        if expected_offset is not None and (
                c.start.utcoffset() != expected_offset or c.end.utcoffset() != expected_offset):
            raise ValueError("Closure times must use the event's UTC offset.")
        if c.end <= c.start:
            raise ValueError("Closure end must be after start.")
        key = (c.room, c.start, c.end)
        if key in seen_closures:
            raise ValueError(f"Duplicate closure for {c.room}.")
        seen_closures.add(key)
    base = replace(head.snapshot, sessions=sessions)
    all_closures = tuple(kept_closures) + tuple(closures)
    settings = event_settings(store, event_id)
    return head, base, all_closures, reopened, settings, override


def preview_closure(store: Store, event_id: str, closures: Sequence[Closure], demands: Mapping[str, int],
                    now: datetime, notice_override_reason: Optional[str] = None,
                    reopen: Sequence[str] = ()) -> Preview:
    """Plan a repair on top of the current head: drop the closures of ``reopen`` rooms and add ``closures``,
    in one preview, so a second change never publishes a half-finished plan. Publishes nothing."""
    head, base, all_closures, reopened, settings, override = _closure_inputs(
        store, event_id, closures, demands, now, notice_override_reason, reopen)
    notice = 0 if override else settings.notice_min
    outcome = repair(base, all_closures, now, notice_min=notice, assumed_pct=settings.assumed_demand_pct)
    if outcome.kind in ("impossible", "no_plan_within_k"):  # say what single change would help (J4)
        from wrongdoor.repair import what_would_make_it_possible
        ideas = what_would_make_it_possible(base, all_closures, now, notice_min=notice,
                                            assumed_pct=settings.assumed_demand_pct)
        outcome = replace(outcome, suggestions=tuple(i.text for i in ideas))
    draft = base
    if outcome.kind in PUBLISHABLE:
        moved = {m.guid: m.to_room for m in outcome.moves}
        draft = replace(base, sessions={g: replace(x, room=moved[g]) if g in moved else x
                                        for g, x in base.sessions.items()})
    affected = _affected(base, all_closures, outcome, settings.assumed_demand_pct)
    inputs = {"kind": "closure", "closures": closures_to_list(all_closures), "reopen": sorted(reopened),
              "pct": settings.assumed_demand_pct,
              "demands": {g: d for g, d in sorted(demands.items())}, "notice": notice,
              "override": override}
    p = Preview("pv_" + secrets.token_hex(6), head.number, _inputs_hash(head.snapshot, head.number, inputs),
                now, outcome, draft, all_closures, affected)
    _save_preview(store, event_id, p, inputs)
    return p


def _affected(base: Schedule, closures: Sequence[Closure], outcome: RepairOutcome,
              pct: int) -> Tuple[Tuple[str, Optional[int], str], ...]:
    """The talks whose seat needs matter for this closure: displaced ones and every talk the plan moves."""
    from wrongdoor.schedule import overlaps

    guids = {m.guid for m in outcome.moves} | set(outcome.needs_decision)
    for g, x in base.sessions.items():
        if x.status == "scheduled" and any(c.room == x.room and overlaps((x.start, x.end), (c.start, c.end))
                                           for c in closures):
            guids.add(g)
    out = []
    for g in sorted(guids, key=lambda g: (base.sessions[g].start, g)):
        x = base.sessions[g]
        try:
            need: Optional[int] = demand_for(x, base, pct)
        except LookupError:
            need = None
        out.append((g, need, "given" if x.demand is not None else "assumed"))
    return tuple(out)


def preview_restore(store: Store, event_id: str, target_rev: int, now: datetime) -> Preview:
    """Put every session back where revision ``target_rev`` had it, keeping today's closures.

    It is checked like any change: if the old arrangement breaks a rule today (a closed room,
    a double booking), the preview names the rule and cannot be published.
    """
    head = store.head(event_id)
    target = next((r for r in store.revisions(event_id) if r.number == target_rev), None)
    if target is None:
        raise KeyError(f"no revision {target_rev}")
    sessions = dict(head.snapshot.sessions)
    for guid, old in target.snapshot.sessions.items():
        if guid in sessions:
            sessions[guid] = replace(sessions[guid], room=old.room, start=old.start, end=old.end)
    draft = replace(head.snapshot, sessions=sessions)
    moved = tuple(Move(g, head.snapshot.sessions[g].room, x.room) for g, x in sorted(sessions.items())
                  if (x.room, x.start, x.end) != (head.snapshot.sessions[g].room, head.snapshot.sessions[g].start,
                                                    head.snapshot.sessions[g].end))
    problems = validate(draft, head.closures)
    if problems:
        why = tuple(f"Cannot restore update {target_rev}: {v.message}." for v in problems)
        outcome = RepairOutcome("impossible", (), False, 0, why, ())
        draft = head.snapshot
    else:
        lines = tuple(f"{sessions[m.guid].title} → {m.to_room}" for m in moved)
        outcome = RepairOutcome("restore", moved, False, len(moved), lines + (f"Restore update {target_rev}.",), ())
    inputs = {"kind": "restore", "target": target_rev, "closures": closures_to_list(head.closures),
              "notice": _notice(store, event_id)}
    p = Preview("pv_" + secrets.token_hex(6), head.number, _inputs_hash(head.snapshot, head.number, inputs),
                now, outcome, draft, tuple(head.closures))
    _save_preview(store, event_id, p, inputs)
    return p


@dataclass(frozen=True)
class ManualChange:
    kind: str  # move, swap, retime, cancel, add
    guid: Optional[str]
    to_room: Optional[str]
    to_start: Optional[datetime]
    to_end: Optional[datetime]
    new_session: Optional[Session]
    swap_with: Optional[str]
    confirm_shortfall: bool = False


def _change_dict(c: ManualChange) -> Dict[str, Any]:
    new = c.new_session
    return {"kind": c.kind, "guid": c.guid, "to_room": c.to_room,
            "to_start": c.to_start.isoformat() if c.to_start else None,
            "to_end": c.to_end.isoformat() if c.to_end else None,
            "new": schedule_to_dict(Schedule({}, {new.guid: new}))["sessions"][0] if new else None,
            "swap_with": c.swap_with, "confirm": c.confirm_shortfall}


def _apply(base: Schedule, changes: Sequence[ManualChange]) -> Tuple[Schedule, Tuple[str, ...]]:
    """Apply the changes to a copy of the schedule. Returns the draft and any problem in the request itself."""
    sessions = dict(base.sessions)
    problems = []
    for c in changes:
        if c.kind not in MANUAL_KINDS:
            problems.append(f"Unknown change {c.kind!r}.")
            continue
        if c.kind == "add":
            if c.new_session is None:
                problems.append("A new talk needs a title, a room, a start and an end.")
            elif c.new_session.guid in sessions:
                problems.append(f"A talk with id {c.new_session.guid} already exists.")
            else:
                sessions[c.new_session.guid] = c.new_session
            continue
        if c.guid not in sessions:
            problems.append(f"Unknown talk {c.guid!r}.")
            continue
        x = sessions[c.guid]
        if c.kind == "move":
            sessions[c.guid] = replace(x, room=c.to_room or x.room)
        elif c.kind == "retime":
            sessions[c.guid] = replace(x, start=c.to_start or x.start, end=c.to_end or x.end,
                                       room=c.to_room or x.room)
        elif c.kind == "cancel":
            sessions[c.guid] = replace(x, status="removed")
        elif c.kind == "swap":
            other = sessions.get(c.swap_with or "")
            if other is None:
                problems.append(f"Unknown talk {c.swap_with!r} to swap with.")
            else:
                sessions[c.guid] = replace(x, room=other.room)
                sessions[other.guid] = replace(other, room=x.room)
    return replace(base, sessions=sessions), tuple(problems)


def _shortfalls(base: Schedule, draft: Schedule, unknown_counts: bool = True,
                given_only: bool = False) -> Tuple[Dict[str, Any], Tuple[str, ...]]:
    """Talks that changed room, time or are new, in a room with too few (or, if unknown_counts, unknown) seats.
    given_only: only talks with a given seat count (real replays are structural; assumed demand never warns)."""
    covered: Dict[str, Any] = {}
    lines = []
    for g, x in sorted(draft.sessions.items()):
        if x.status != "scheduled":
            continue
        before = base.sessions.get(g)
        if before is not None and (before.room, before.start, before.end) == (x.room, x.start, x.end):
            continue
        if given_only and x.demand is None:
            continue
        room = draft.rooms.get(x.room)
        try:
            need = demand_for(x if x.demand is not None or before is None else replace(x, room=before.room), base)
        except LookupError:
            need = None
        seats = room.seats if room else None
        if not unknown_counts and (seats is None or need is None):
            continue
        if seats is None or need is None or need > seats:
            covered[g] = {"room": x.room, "seats": seats, "need": need}
            have = "an unknown number of seats" if seats is None else f"{seats} seats"
            lines.append(f"{x.room} has {have}; {x.title} needs {need if need is not None else 'an unknown number'}.")
    return covered, tuple(lines)


def preview_manual(store: Store, event_id: str, changes: Sequence[ManualChange], now: datetime) -> Preview:
    """Everyday changes as one draft: checked like any other, never double-booking a room."""
    head = store.head(event_id)
    draft, problems = _apply(head.snapshot, changes)
    violations = [v for v in validate(draft, head.closures) if v.code != "over_capacity"]
    covered, short_lines = _shortfalls(head.snapshot, draft)
    confirmed = any(c.confirm_shortfall for c in changes)
    moves = tuple(Move(g, head.snapshot.sessions[g].room, x.room) for g, x in sorted(draft.sessions.items())
                  if g in head.snapshot.sessions and x.room != head.snapshot.sessions[g].room)
    if problems or violations:
        why = problems + tuple(f"{v.message}." for v in violations)
        outcome = RepairOutcome("impossible", (), False, 0, why, ())
    elif covered and not confirmed:
        outcome = RepairOutcome("needs_confirmation", moves, False, len(moves),
                                short_lines + ("Confirm the seat warning to publish anyway.",), ())
    else:
        lines = tuple(_describe(head.snapshot, draft))
        if covered:
            lines += tuple(f"Confirmed seat shortfall: {line}" for line in short_lines)
        outcome = RepairOutcome("manual", moves, False, len(moves), lines + ("Manual change.",), ())
    inputs = {"kind": "manual", "changes": [_change_dict(c) for c in changes],
              "confirmed": covered if confirmed else {}, "closures": closures_to_list(head.closures),
              "notice": _notice(store, event_id)}
    p = Preview("pv_" + secrets.token_hex(6), head.number, _inputs_hash(head.snapshot, head.number, inputs),
                now, outcome, draft if outcome.kind != "impossible" else head.snapshot, tuple(head.closures))
    _save_preview(store, event_id, p, inputs)
    return p


def _describe(base: Schedule, draft: Schedule) -> List[str]:
    lines = []
    for g, x in sorted(draft.sessions.items(), key=lambda kv: kv[1].start):
        b = base.sessions.get(g)
        if b is None:
            lines.append(f"New: {x.title} in {x.room} at {x.start.strftime('%H:%M')}")
        elif x.status == "removed" and b.status != "removed":
            lines.append(f"Removed: {x.title}")
        elif (b.room, b.start, b.end) != (x.room, x.start, x.end):
            lines.append(f"{x.title}: {b.room} {b.start.strftime('%H:%M')} → {x.room} {x.start.strftime('%H:%M')}")
    return lines


def _confirmation_still_holds(store: Store, event_id: str, head: Schedule, confirmed: Mapping[str, Any]) -> bool:
    for g, was in confirmed.items():
        x = head.sessions.get(g)
        room = head.rooms.get(was["room"])
        try:
            need = demand_for(x, head) if x is not None else None
        except LookupError:
            need = None
        if x is None or need != was["need"] or (room.seats if room else None) != was["seats"]:
            return False
    return True


def preview_reimport(store: Store, event_id: str, data: bytes, fmt: str, now: datetime,
                     confirm_shortfall: bool = False) -> Tuple[Preview, Any]:
    """A newer export of the same schedule, diffed by GUID into one reviewed draft (K3).

    Seats carry over by room ID; new rooms arrive with unknown seats. Talks missing from the new file
    become removed, never deleted, so old tickets still resolve. The draft obeys the manual-change rules.
    """
    from wrongdoor.formats import parse_csv, parse_frab, reimport_summary

    head = store.head(event_id)
    offset = next(iter(head.snapshot.sessions.values())).start.utcoffset() if head.snapshot.sessions else None
    res = parse_frab(data) if fmt == "frab" else parse_csv(data, None, utc_offset=offset)
    fatal_errors = [f"{e.where}: {e.message}" for e in res.errors if not e.message.startswith("Warning:")]
    if res.schedule is None or res.summary.rejected > 0 or fatal_errors:
        raise ReimportRefused(fatal_errors or ["The file could not be read."])
    if not res.schedule.sessions:
        raise ReimportRefused(["The replacement file has no talks."])
    new = res.schedule
    rooms = dict(head.snapshot.rooms)
    for rid, r in new.rooms.items():
        rooms.setdefault(rid, replace(r, seats=None))
    # What the desk decided across all manual revisions (B2): cancellations and additions survive repeated imports.
    decisions = desk_decisions(store.revisions(event_id))
    kept: List[str] = []
    sessions = {}
    collided: set[str] = set()
    for g, x in new.sessions.items():
        old = head.snapshot.sessions.get(g)
        if old is not None:  # keep what the desk knows that the file does not: demand, lock, hold
            x = replace(x, demand=x.demand if x.demand is not None else old.demand,
                        demand_kind=x.demand_kind if x.demand is not None else old.demand_kind,
                        locked=old.locked, status="held" if old.status == "held" else x.status,
                        aliases=tuple(dict.fromkeys(old.aliases + ((old.title,) if old.title != x.title else ()))))
        if g in decisions.added and x.status != "removed":
            collided.add(g)
            kept.append(f"check: {x.title} (added at the desk earlier and now in the file — file version used).")
        if g in decisions.cancelled and x.status != "removed":
            x = replace(x, status="removed")
            kept.append(f"Kept the desk's cancellation: {x.title} stays cancelled although the file lists it.")
        sessions[g] = x
    kept_added: List[str] = []
    for g, old in head.snapshot.sessions.items():
        if g in decisions.added and g not in new.sessions and old.status != "removed":
            sessions[g] = old
            kept_added.append(g)
            kept.append(f"Kept {old.title}: it was added at the desk and is not in the file.")
        elif g not in sessions:
            sessions[g] = replace(old, status="removed")
    for g in sorted(decisions.ambiguous - collided):
        if g in sessions:
            kept.append(f"check: {sessions[g].title} (earlier history unclear; review before publishing).")
    draft = replace(head.snapshot, rooms=rooms, sessions=sessions)
    had_ids = fmt == "frab" or res.summary.derived_ids == 0
    summary = reimport_summary(head.snapshot, draft, had_ids)
    notice = _notice(store, event_id)
    diff = _talk_diff(head.snapshot, draft, now, notice)
    diff_hash = _diff_hash(diff)
    violations = [v for v in validate(draft, head.closures) if v.code != "over_capacity"]
    covered, short_lines = _shortfalls(head.snapshot, draft, unknown_counts=False, given_only=True)
    moves = tuple(Move(g, head.snapshot.sessions[g].room, sessions[g].room) for g in summary.moved)
    counts = (f"{len(summary.moved)} moved · {len(summary.retimed)} retimed · {len(summary.added)} added · "
              f"{len(summary.removed)} removed")
    if violations:
        outcome = RepairOutcome("impossible", (), False, 0, tuple(f"{v.message}." for v in violations[:20]), ())
    elif not diff:
        outcome = RepairOutcome("unchanged", (), False, 0, (counts,) + tuple(kept) + ("No talks changed.",), ())
    elif covered and not confirm_shortfall:
        outcome = RepairOutcome("needs_confirmation", moves, False, len(moves), (counts,) + tuple(kept)
                                + short_lines + ("Confirm the seat warning to publish anyway.",), ())
    else:
        lines = (counts,) + tuple(kept) + tuple(f"Confirmed seat shortfall: {line}" for line in short_lines)
        if summary.looks_replaced:
            lines += (f"{summary.looks_replaced} talks look removed and re-added. If they are the same talks, "
                      "add an id column so moves are tracked.",)
        outcome = RepairOutcome("manual", moves, False, len(moves), lines + ("Newer version of the schedule.",), ())
    digest = hashlib.sha256(data).hexdigest()
    inputs = {"kind": "reimport", "file": digest, "diff_hash": diff_hash,
              "desk_kept": sorted(kept_added),
              "confirmed": covered if confirm_shortfall else {},
              "closures": closures_to_list(head.closures), "notice": notice}
    p = Preview("pv_" + secrets.token_hex(6), head.number, _inputs_hash(head.snapshot, head.number, inputs), now,
                outcome, draft if outcome.kind != "impossible" else head.snapshot, tuple(head.closures),
                diff=diff, diff_hash=diff_hash)
    _save_preview(store, event_id, p, inputs)
    return p, summary


# ---------------------------------------------------------------- publish


def _idempotent(store: Store, event_id: str, idem_key: str, digest: str) -> Optional[PublishResult]:
    prior = store.find_by_idem_key(event_id, idem_key)
    if prior is None:
        return None
    if prior.request_digest == digest:
        return PublishResult("duplicate", prior.number, "Already published.")
    return PublishResult("rejected", None, "This request key was already used for a different change.")


def _write(store: Store, event_id: str, base_rev: int, draft: Schedule, closures: Sequence[Closure],
           source: str, reason: str, actor: str, idem_key: str, digest: str,
           file_digest: Optional[str] = None, desk_kept: Optional[str] = None) -> PublishResult:
    try:
        with store.transaction() as conn:
            head = store.head(event_id, conn)
            if head.number != base_rev:
                return PublishResult("conflict", None, "Someone published another change first. Re-preview.")
            store.fault("write_fails")
            rev = store.append_revision(conn, event_id, draft, closures, parent=base_rev, source=source,
                                        reason=reason, actor=actor, idem_key=idem_key, request_digest=digest,
                                        file_digest=file_digest, desk_kept=desk_kept)
    except sqlite3.IntegrityError:
        dup = _idempotent(store, event_id, idem_key, digest)
        return dup or PublishResult("conflict", None, "Someone published another change first. Re-preview.")
    except (sqlite3.OperationalError, OSError) as exc:
        return PublishResult("not_saved", None, f"Nothing was published: the desk could not save ({exc}).")
    return PublishResult("ok", rev.number, reason)


def publish(store: Store, event_id: str, preview_id: str, idem_key: str, request_digest: str, actor: str,
            now: datetime, ack_diff_hash: Optional[str] = None) -> PublishResult:
    try:
        dup = _idempotent(store, event_id, idem_key, request_digest)
        if dup is not None:
            return dup
        p, inputs = load_preview(store, event_id, preview_id)
        head = store.head(event_id)
    except (sqlite3.OperationalError, OSError) as exc:
        return PublishResult("not_saved", None, f"Nothing was published: the desk could not read ({exc}).")
    if head.number != p.base_rev:
        if inputs.get("confirmed") and not _confirmation_still_holds(store, event_id, head.snapshot,
                                                                     inputs["confirmed"]):
            return PublishResult("expired", None, "the seat warning you confirmed has changed. Re-preview.")
        return PublishResult("conflict", None, "Someone published another change first. Re-preview.")
    if _inputs_hash(head.snapshot, head.number, inputs) != p.inputs_hash:
        return PublishResult("expired", None, "The inputs changed since this preview. Re-preview.")
    if p.outcome is None or p.outcome.kind not in PUBLISHABLE:
        kind = p.outcome.kind if p.outcome else "none"
        return PublishResult("rejected", None, f"This preview has no plan to publish ({kind}).")
    if inputs.get("kind") == "reimport" and ack_diff_hash != p.diff_hash:
        return PublishResult("rejected", None, "Review the list of changes and tick that you checked it.")
    notice = inputs.get("notice", rules.NOTICE_MIN)
    # Manual changes are the organizer's explicit decision; the notice rule governs automatic moves.
    for m in (p.outcome.moves if p.outcome.kind != "manual" else ()):
        sess = head.snapshot.sessions[m.guid]
        verdict = may_move(sess, now, notice)
        if verdict != "ok":
            minutes = int((sess.start - now).total_seconds() // 60)
            why = (f"starts in {minutes} minutes" if verdict == "within_notice"
                   else "has already started" if verdict == "running" else "is locked")
            return PublishResult("expired", None, f"{sess.title} now {why}. Re-preview.")
    if p.draft == head.snapshot and tuple(p.closures) == tuple(head.closures):
        return PublishResult("unchanged", head.number, "Nothing changed.")
    reason = "; ".join(p.outcome.explanation) or "repair"
    source = {"restore": "restore", "manual": "manual"}.get(p.outcome.kind, "repair")
    if inputs.get("kind") == "reimport":
        source = "reimport"  # the next re-import compares against this file, not the desk's later changes
    if inputs.get("override"):
        reason += f" [notice override: {inputs['override']}]"
    file_digest = inputs.get("file") if inputs.get("kind") == "reimport" else None
    desk_kept = (canonical_json(inputs["desk_kept"])
                 if inputs.get("kind") == "reimport" and "desk_kept" in inputs else None)
    return _write(store, event_id, p.base_rev, p.draft, p.closures, source, reason, actor, idem_key,
                  request_digest, file_digest=file_digest, desk_kept=desk_kept)


def hold(store: Store, event_id: str, guid: str, actor: str, idem_key: str, now: datetime) -> PublishResult:
    """Withdraw a session's directions until it is released. An explicit operator action."""
    digest = hashlib.sha256(f"hold:{guid}".encode("utf-8")).hexdigest()
    dup = _idempotent(store, event_id, idem_key, digest)
    if dup is not None:
        return dup
    head = store.head(event_id)
    if guid not in head.snapshot.sessions:
        return PublishResult("rejected", None, f"Unknown session {guid}.")
    sessions = dict(head.snapshot.sessions)
    sessions[guid] = replace(sessions[guid], status="held")
    title = sessions[guid].title
    return _write(store, event_id, head.number, replace(head.snapshot, sessions=sessions), head.closures,
                  "hold", f"{title} on hold", actor, idem_key, digest)


def release(store: Store, event_id: str, guid: str, actor: str, idem_key: str, now: datetime) -> PublishResult:
    """Give a held talk its directions back (E09). Refused unless it is held and its room is usable now."""
    digest = hashlib.sha256(f"release:{guid}".encode("utf-8")).hexdigest()
    dup = _idempotent(store, event_id, idem_key, digest)
    if dup is not None:
        return dup
    head = store.head(event_id)
    x = head.snapshot.sessions.get(guid)
    if x is None:
        return PublishResult("rejected", None, f"Unknown session {guid}.")
    if x.status != "held":
        return PublishResult("rejected", None, f"{x.title} is not on hold.")
    sessions = dict(head.snapshot.sessions)
    sessions[guid] = replace(x, status="scheduled")
    draft = replace(head.snapshot, sessions=sessions)
    before = set(validate(head.snapshot, head.closures))
    problems = [v for v in validate(draft, head.closures) if v.code != "over_capacity" and v not in before]
    if problems:
        return PublishResult("rejected", None, f"{problems[0].message}. Plan a repair for it first.")
    return _write(store, event_id, head.number, draft, head.closures, "release", f"{x.title} released",
                  actor, idem_key, digest)


def go_live(store: Store, event_id: str, confirm_name: str, actor: str) -> str:
    """Create a fresh live event from a rehearsal's head snapshot and closures; no old bindings or paper (B8)."""
    info = store.event(event_id)
    if info["kind"] != "rehearsal":
        raise PermissionError("Only a rehearsal event can go live.")
    expected = info["name"] or ""
    if not isinstance(confirm_name, str) or confirm_name != expected:
        raise ValueError(f"Type the exact event name {expected!r} to go live.")
    head = store.head(event_id)
    return store.create_event(
        "live", head.snapshot, None, name=expected, closures=head.closures,
        notice_min=info["notice_min"], assumed_demand_pct=info["assumed_demand_pct"],
        reason=f"went live from rehearsal {event_id}", actor=actor,
    )


def check_own_plan(store: Store, event_id: str, closures: Sequence[Closure], demands: Mapping[str, int],
                   now: datetime, moves: Sequence[Any], reopen: Sequence[str] = ()) -> Any:
    """J2: a person's own plan for the same closure, checked by the rules and against the proven minimum.

    Publishes nothing and saves nothing."""
    from wrongdoor.repair import evaluate_manual_plan

    head, base, all_closures, _, settings, _ = _closure_inputs(store, event_id, closures, demands, now, None, reopen)
    full = [replace(m, from_room=base.sessions[m.guid].room) if m.guid in base.sessions else m for m in moves]
    return evaluate_manual_plan(base, all_closures, now, full, notice_min=settings.notice_min,
                                assumed_pct=settings.assumed_demand_pct)
