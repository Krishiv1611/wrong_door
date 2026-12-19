"""Loading a newer schedule file: one reviewed draft, desk decisions kept, nothing removed by accident.

A file with any rejected row, or no talks, is refused whole (it never cancels talks by omission). Talks the desk
cancelled or added stay that way across any number of files. Every changed talk is listed and the exact list
must be acknowledged before publishing.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Dict, FrozenSet, List, Sequence, Tuple

from wrongdoor.model import Schedule
from wrongdoor.publish import (
    KNOWN_SOURCES, Preview, TalkChange, _diff_hash, _inputs_hash, _notice, _save_preview, _shortfalls,
)
from wrongdoor.repair import Move, RepairOutcome
from wrongdoor.schedule import closures_to_list, validate
from wrongdoor.store import Revision, Store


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


def _read_replacement(head: Revision, data: bytes, fmt: str) -> Any:
    """Parse the newer file; any rejected row, fatal error or empty file refuses the whole file (B1)."""
    from wrongdoor.formats import parse_csv, parse_frab

    offset = next(iter(head.snapshot.sessions.values())).start.utcoffset() if head.snapshot.sessions else None
    res = parse_frab(data) if fmt == "frab" else parse_csv(data, None, utc_offset=offset)
    fatal_errors = [f"{e.where}: {e.message}" for e in res.errors if not e.message.startswith("Warning:")]
    if res.schedule is None or res.summary.rejected > 0 or fatal_errors:
        raise ReimportRefused(fatal_errors or ["The file could not be read."])
    if not res.schedule.sessions:
        raise ReimportRefused(["The replacement file has no talks."])
    return res


def _merge(head: Revision, new: Schedule, decisions: DeskDecisions) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """The file's talks, with what only the desk knows kept: demand, locks, holds, cancellations, additions."""
    kept: List[str] = []
    sessions: Dict[str, Any] = {}
    collided: set = set()
    for g, x in new.sessions.items():
        old = head.snapshot.sessions.get(g)
        if old is not None:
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
            sessions[g] = replace(old, status="removed")  # removed, never deleted: old tickets still resolve
    for g in sorted(decisions.ambiguous - collided):
        if g in sessions:
            kept.append(f"check: {sessions[g].title} (earlier history unclear; review before publishing).")
    return sessions, kept, kept_added


def _reimport_outcome(head: Revision, draft: Schedule, summary: Any, kept: List[str], diff: Any,
                      confirm_shortfall: bool) -> Tuple[RepairOutcome, Any]:
    """What the preview says: refused, unchanged, needs a seat confirmation, or ready (with the changes counted)."""
    violations = [v for v in validate(draft, head.closures) if v.code != "over_capacity"]
    covered, short_lines = _shortfalls(head.snapshot, draft, unknown_counts=False, given_only=True)
    moves = tuple(Move(g, head.snapshot.sessions[g].room, draft.sessions[g].room) for g in summary.moved)
    counts = (f"{len(summary.moved)} moved · {len(summary.retimed)} retimed · {len(summary.added)} added · "
              f"{len(summary.removed)} removed")
    if violations:
        return RepairOutcome("impossible", (), False, 0, tuple(f"{v.message}." for v in violations[:20]), ()), covered
    if not diff:
        return RepairOutcome("unchanged", (), False, 0, (counts,) + tuple(kept) + ("No talks changed.",), ()), covered
    if covered and not confirm_shortfall:
        return RepairOutcome("needs_confirmation", moves, False, len(moves), (counts,) + tuple(kept)
                             + short_lines + ("Confirm the seat warning to publish anyway.",), ()), covered
    lines = (counts,) + tuple(kept) + tuple(f"Confirmed seat shortfall: {line}" for line in short_lines)
    if summary.looks_replaced:
        lines += (f"{summary.looks_replaced} talks look removed and re-added. If they are the same talks, "
                  "add an id column so moves are tracked.",)
    return RepairOutcome("manual", moves, False, len(moves), lines + ("Newer version of the schedule.",), ()), covered


def preview_reimport(store: Store, event_id: str, data: bytes, fmt: str, now: datetime,
                     confirm_shortfall: bool = False) -> Tuple[Preview, Any]:
    """A newer export of the same schedule, diffed by GUID into one reviewed draft (K3).

    Seats carry over by room ID; new rooms arrive with unknown seats. Talks missing from the new file
    become removed, never deleted, so old tickets still resolve. The draft obeys the manual-change rules.
    """
    from wrongdoor.formats import reimport_summary

    head = store.head(event_id)
    res = _read_replacement(head, data, fmt)
    rooms = dict(head.snapshot.rooms)
    for rid, r in res.schedule.rooms.items():
        rooms.setdefault(rid, replace(r, seats=None))
    sessions, kept, kept_added = _merge(head, res.schedule, desk_decisions(store.revisions(event_id)))
    draft = replace(head.snapshot, rooms=rooms, sessions=sessions)
    summary = reimport_summary(head.snapshot, draft, fmt == "frab" or res.summary.derived_ids == 0)
    notice = _notice(store, event_id)
    diff = _talk_diff(head.snapshot, draft, now, notice)
    diff_hash = _diff_hash(diff)
    outcome, covered = _reimport_outcome(head, draft, summary, kept, diff, confirm_shortfall)
    inputs = {"kind": "reimport", "file": hashlib.sha256(data).hexdigest(), "diff_hash": diff_hash,
              "desk_kept": sorted(kept_added), "confirmed": covered if confirm_shortfall else {},
              "closures": closures_to_list(head.closures), "notice": notice}
    p = Preview("pv_" + secrets.token_hex(6), head.number, _inputs_hash(head.snapshot, head.number, inputs), now,
                outcome, draft if outcome.kind != "impossible" else head.snapshot, tuple(head.closures),
                diff=diff, diff_hash=diff_hash)
    _save_preview(store, event_id, p, inputs)
    return p, summary
