"""When an observation from a door, a volunteer or the desk is trusted.

The store records every observation; this module decides which ones count.

A receipt counts only if all of these hold (spec §3):
1. its binding is the door's current authoritative binding;
2. its epoch is the current process;
3. its serve_seq was issued to that binding;
4. its door_rev and fingerprint match what was issued;
5. it arrives within RECEIPT_WINDOW_S of being issued.
A receipt that fails 5, or whose serve_seq is lower than one already counted
for the binding, is *late*: stored, never counted.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Mapping, Optional, Tuple

from wrongdoor import rules
from wrongdoor.store import Store, utc_now

from wrongdoor.sheets import (  # noqa: F401
    CHECK_ALPHABET, CHECK_LENGTH, create_sheet, create_start_of_day_sheets, sheet_history,
)
SCREEN_KINDS = ("current", "quiet", "behind", "no_contact", "waiting", "unassigned", "unknown_since_restart")
WALL_EVENT_KINDS = ("simulated-incident", "teaching")

_EPOCH = secrets.token_hex(8)
_STARTED_AT = utc_now()


def current_epoch() -> str:
    return _EPOCH


def started_at() -> str:
    return _STARTED_AT


def reset_epoch() -> str:
    """Start a new process epoch. Tests use this to simulate a restart in-process."""
    global _EPOCH, _STARTED_AT
    _EPOCH = secrets.token_hex(8)
    _STARTED_AT = utc_now()
    return _EPOCH


def _sim_epoch(conn: Any, event_id: str) -> Optional[str]:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (f"{event_id}:sim_epoch",)).fetchone()
    return row["value"] if row else None


def effective_epoch(conn: Any, event_id: str) -> str:
    """Process epoch composed with any sandbox-only simulated outage generation for this event."""
    sim = _sim_epoch(conn, event_id)
    return f"{_EPOCH}:{sim}" if sim else _EPOCH


def simulate_power_cut(store: Store, event_id: str) -> str:
    """Advance one sandbox event's simulated generation without touching other events or the shared store."""
    gen = secrets.token_hex(4)
    at = utc_now()
    with store.transaction() as conn:
        row = conn.execute("SELECT kind FROM events WHERE id=?", (event_id,)).fetchone()
        if row is None:
            raise KeyError(event_id)
        if row["kind"] not in WALL_EVENT_KINDS:
            raise PermissionError("A simulated power cut runs only in a sandbox event, never on a real event.")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (f"{event_id}:sim_epoch", gen))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (f"{event_id}:sim_restart_at", at))
    return f"{_EPOCH}:{gen}"


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class IssuedCard:
    epoch: str
    serve_seq: int
    door_rev: int
    fingerprint: str
    issued_mono: float


@dataclass(frozen=True)
class ScreenStatus:
    kind: str
    last_door_rev: Optional[int]
    age_s: Optional[float]


@dataclass(frozen=True)
class SheetTicket:
    sheet_id: str
    check_code: str


# Sheet issuance helpers moved to wrongdoor.sheets and re-exported above.


# ---------------------------------------------------------------- bindings


def bind_door(store: Store, event_id: str, door: str, kind: str = "device") -> Optional[Tuple[str, str]]:
    """Create the door's one authoritative binding, revoking any earlier one.

    kind "wall" is the desk's local preview tile: it never takes a door that a real device is paired to (C1),
    and returns None for such a door.
    """
    binding_id = "b_" + secrets.token_hex(6)
    token = secrets.token_urlsafe(24)
    with store.transaction() as conn:
        if kind == "wall":
            row = conn.execute("SELECT kind FROM events WHERE id=?", (event_id,)).fetchone()
            if row is None:
                raise KeyError(event_id)
            if row["kind"] not in WALL_EVENT_KINDS:
                raise PermissionError(f"Wall tiles cannot bind doors in a {row['kind']!r} event.")
            if conn.execute(
                    "SELECT 1 FROM bindings WHERE event_id=? AND door=? AND active=1 AND kind='device'",
                    (event_id, door)).fetchone():
                return None
        conn.execute("UPDATE bindings SET active=0 WHERE event_id=? AND door=?", (event_id, door))
        conn.execute(
            "INSERT INTO bindings (id, event_id, door, token_hash, active, created_at, kind) "
            "VALUES (?, ?, ?, ?, 1, ?, ?)", (binding_id, event_id, door, _hash_token(token), utc_now(), kind))
    return binding_id, token


def door_token_ok(store: Store, event_id: str, door: str, binding_id: str, token: str) -> bool:
    """True only when the token belongs to the door's CURRENT pairing (D01: a re-paired door's old link gets 403)."""
    with store.read() as conn:
        row = conn.execute("SELECT token_hash FROM bindings WHERE id=? AND event_id=? AND door=? AND active=1",
                           (binding_id, event_id, door)).fetchone()
    return row is not None and hmac.compare_digest(row["token_hash"], _hash_token(token))


def active_binding(store: Store, event_id: str, door: str) -> Optional[str]:
    with store.read() as conn:
        row = conn.execute("SELECT id FROM bindings WHERE event_id=? AND door=? AND active=1",
                           (event_id, door)).fetchone()
    return row["id"] if row else None


def binding_kinds(store: Store, event_id: str, conn: Optional[Any] = None) -> Dict[str, str]:
    """Door -> kind ("device" or "wall") of its active binding; doors with no binding are absent."""
    def query(c: Any) -> Dict[str, str]:
        rows = c.execute("SELECT door, kind FROM bindings WHERE event_id=? AND active=1", (event_id,)).fetchall()
        return {r["door"]: r["kind"] for r in rows}
    if conn is not None:
        return query(conn)
    with store.read() as c:
        return query(c)


# ---------------------------------------------------------------- cards and receipts


def issue_card(store: Store, event_id: str, door: str, binding_id: str, card: Any, fingerprint: str,
               mono: float, day: Optional[date] = None) -> IssuedCard:
    """Record that ``card`` was served to ``binding_id`` now for ``day`` (default: event's day now)."""
    card_day = (day or store.event_time(event_id).date()).isoformat()
    with store.transaction() as conn:
        epoch = effective_epoch(conn, event_id)
        last = conn.execute("SELECT MAX(serve_seq) AS m FROM issued_cards WHERE binding_id=? AND epoch=?",
                            (binding_id, epoch)).fetchone()["m"]
        head_row = conn.execute("SELECT seq FROM chain_heads WHERE event_id=?", (event_id,)).fetchone()
        chain_seq = head_row["seq"] if head_row else 0
        seq = (last or 0) + 1
        conn.execute(
            "INSERT INTO issued_cards (event_id, door, binding_id, epoch, serve_seq, door_rev, fingerprint,"
            " issued_mono, issued_at, issued_chain_seq, day) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (event_id, door, binding_id, epoch, seq, card.door_rev, fingerprint, mono, utc_now(), chain_seq, card_day))
    return IssuedCard(epoch, seq, card.door_rev, fingerprint, mono)


def _verdict(conn: Any, event_id: str, door: str, r: Dict[str, Any], mono: float) -> str:
    binding = r.get("binding")
    active = conn.execute("SELECT id FROM bindings WHERE event_id=? AND door=? AND active=1",
                          (event_id, door)).fetchone()
    if not binding or active is None or active["id"] != binding:
        return "rejected:binding"
    if r.get("epoch") != effective_epoch(conn, event_id):
        return "rejected:epoch"
    issued = conn.execute(
        "SELECT * FROM issued_cards WHERE binding_id=? AND epoch=? AND serve_seq=? AND event_id=? AND door=?",
        (binding, r.get("epoch"), r.get("serve_seq"), event_id, door)).fetchone()
    if issued is None:
        return "rejected:not_issued"
    if issued["door_rev"] != r.get("door_rev") or issued["fingerprint"] != r.get("fingerprint"):
        return "rejected:mismatch"
    if mono - issued["issued_mono"] > rules.RECEIPT_WINDOW_S:
        return "late"
    best = conn.execute(
        "SELECT MAX(serve_seq) AS m FROM receipts WHERE binding_id=? AND epoch=? AND verdict='counted'",
        (binding, r.get("epoch"))).fetchone()["m"]
    if best is not None and r.get("serve_seq") == best:
        return "duplicate"  # the same card reported again: never counted twice (A2)
    if best is not None and r.get("serve_seq") < best:
        return "late"
    return "counted"


def accept_receipt(store: Store, event_id: str, door: str, receipt: Dict[str, Any], mono: float) -> str:
    """Store the receipt with its verdict and return it: counted, late or rejected:<reason>."""
    with store.transaction() as conn:
        verdict = _verdict(conn, event_id, door, receipt, mono)
        seq = receipt.get("serve_seq")
        rev = receipt.get("door_rev")
        store.chain_append(conn, event_id, "receipts", {
            "event_id": event_id, "door": door, "binding_id": receipt.get("binding"),
            "epoch": receipt.get("epoch"), "serve_seq": seq if isinstance(seq, int) else None,
            "door_rev": rev if isinstance(rev, int) else None, "fingerprint": receipt.get("fingerprint"),
            "arrival_mono": mono, "verdict": verdict, "at": utc_now(),
        })
        store.fault("mid_receipt")
    return verdict


def screen_status(store: Store, event_id: str, door: str, current_door_rev: int, mono: float,
                  today: Optional[date] = None) -> ScreenStatus:
    """What the desk may claim about one door's screen."""
    day = today or store.event_time(event_id).date()
    with store.read() as conn:
        return _screen_status(conn, event_id, door, current_door_rev, mono, day)


def _screen_status(conn: Any, event_id: str, door: str, current_door_rev: int, mono: float,
                   today: Optional[date] = None) -> ScreenStatus:
    active = conn.execute("SELECT id FROM bindings WHERE event_id=? AND door=? AND active=1",
                          (event_id, door)).fetchone()
    if active is None:
        return ScreenStatus("unassigned", None, None)
    binding = active["id"]
    epoch = effective_epoch(conn, event_id)
    if today is not None:
        row = conn.execute(
            "SELECT r.door_rev, i.issued_mono FROM receipts r JOIN issued_cards i ON i.binding_id=r.binding_id "
            "AND i.epoch=r.epoch AND i.serve_seq=r.serve_seq WHERE r.binding_id=? AND r.epoch=? "
            "AND r.verdict='counted' AND i.day=? ORDER BY r.serve_seq DESC LIMIT 1",
            (binding, epoch, today.isoformat())).fetchone()
    else:
        row = conn.execute(
            "SELECT r.door_rev, i.issued_mono FROM receipts r JOIN issued_cards i ON i.binding_id=r.binding_id "
            "AND i.epoch=r.epoch AND i.serve_seq=r.serve_seq WHERE r.binding_id=? AND r.epoch=? "
            "AND r.verdict='counted' ORDER BY r.serve_seq DESC LIMIT 1", (binding, epoch)).fetchone()
    if row is None:
        earlier = conn.execute(
            "SELECT 1 FROM receipts WHERE event_id=? AND door=? AND verdict='counted' AND epoch<>? LIMIT 1",
            (event_id, door, epoch)).fetchone()
        return ScreenStatus("unknown_since_restart" if earlier else "waiting", None, None)
    age = mono - row["issued_mono"]
    if age > rules.NO_CONTACT_S:
        return ScreenStatus("no_contact", row["door_rev"], age)
    if row["door_rev"] == current_door_rev:
        return ScreenStatus("quiet" if age > rules.HIDE_AFTER_S else "current", row["door_rev"], age)
    return ScreenStatus("behind", row["door_rev"], age)


# ---------------------------------------------------------------- volunteers


def create_volunteer_token(store: Store, event_id: str) -> str:
    token = secrets.token_urlsafe(24)
    with store.transaction() as conn:
        conn.execute("INSERT INTO volunteer_tokens (token_hash, event_id, created_at) VALUES (?, ?, ?)",
                     (_hash_token(token), event_id, utc_now()))
    return token


def create_volunteer_link(store: Store, event_id: str) -> str:
    """A local URL for the volunteer view, with its token in the #fragment (never sent to the server)."""
    from urllib.parse import urlencode

    return "/volunteer#" + urlencode({"event": event_id, "token": create_volunteer_token(store, event_id)})


def volunteer_token_ok(store: Store, event_id: str, token: str) -> bool:
    if not token:
        return False
    with store.read() as conn:
        row = conn.execute("SELECT event_id FROM volunteer_tokens WHERE token_hash=?",
                           (_hash_token(token),)).fetchone()
    return row is not None and row["event_id"] == event_id


# ---------------------------------------------------------------- sheets and screens


def _normalise_code(code: str) -> str:
    return "".join(code.split()).upper()


def _sheet_state(conn: Any, event_id: str, sheet_id: str) -> Optional[str]:
    row = conn.execute("SELECT action FROM sheet_events WHERE event_id=? AND sheet_id=? AND verdict='recorded' "
                       "ORDER BY chain_seq DESC LIMIT 1", (event_id, sheet_id)).fetchone()
    return row["action"] if row else None


def _sheet_version(conn: Any, event_id: str, sheet_id: str) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM sheet_events WHERE event_id=? AND sheet_id=? AND verdict='recorded'",
                            (event_id, sheet_id)).fetchone()[0])


def sheet_versions(store: Store, event_id: str, conn: Optional[Any] = None) -> Dict[str, int]:
    """Current observation version per sheet (count of recorded events; independent of head and clock)."""
    def query(c: Any) -> Dict[str, int]:
        rows = c.execute(
            "SELECT s.sheet_id, COUNT(e.id) AS v FROM sheets s "
            "LEFT JOIN sheet_events e ON e.event_id=s.event_id AND e.sheet_id=s.sheet_id AND e.verdict='recorded' "
            "WHERE s.event_id=? GROUP BY s.sheet_id", (event_id,)).fetchall()
        return {r["sheet_id"]: int(r["v"]) for r in rows}
    if conn is not None:
        return query(conn)
    with store.read() as c:
        return query(c)


def _append_sheet_event(store: Store, conn: Any, event_id: str, sheet_id: str, action: str, actor: str,
                        idem_key: str, verdict: str, check_code: Optional[str], desk_reason: Optional[str]) -> None:
    store.chain_append(conn, event_id, "sheet_events", {
        "event_id": event_id, "sheet_id": sheet_id, "action": action, "actor": actor,
        "idem_key": idem_key, "verdict": verdict, "via_desk": int(check_code is None),
        "desk_reason": desk_reason if check_code is None else None, "at": utc_now(),
    })
    store.fault("mid_sheet_event")


def record_sheet_event(store: Store, event_id: str, sheet_id: str, action: str, actor: str, idem_key: str,
                       check_code: Optional[str], desk_reason: Optional[str] = None,
                       expected_version: Optional[int] = None) -> str:
    """Record a sheet being posted or removed (recorded, duplicate, or rejected:<why>).

    Requires the sheet's check code (or a desk reason). Checks idempotency keys before observation
    versions so retries never mutate state and conflicting key reuse returns rejected:idem_conflict.
    """
    if action not in ("posted", "removed"):
        return "rejected:action"
    with store.transaction() as conn:
        sheet = conn.execute("SELECT * FROM sheets WHERE event_id=? AND sheet_id=? COLLATE NOCASE",
                             (event_id, sheet_id.strip())).fetchone()
        if sheet is not None:
            sheet_id = sheet["sheet_id"]
        if sheet is None:
            verdict = "rejected:unknown_sheet"
        else:
            prior = conn.execute(
                "SELECT action FROM sheet_events WHERE event_id=? AND sheet_id=? AND idem_key=? AND verdict='recorded'",
                (event_id, sheet_id, idem_key)).fetchone() if idem_key else None
            if prior is not None:
                if prior["action"] == action:
                    return "duplicate"
                _append_sheet_event(store, conn, event_id, sheet_id, action, actor, idem_key,
                                    "rejected:idem_conflict", check_code, desk_reason)
                return "rejected:idem_conflict"
            cur_ver = _sheet_version(conn, event_id, sheet_id)
            if check_code is None and not (desk_reason or "").strip():
                verdict = "rejected:reason_required"
            elif check_code is not None and _normalise_code(check_code) != sheet["check_code"]:
                verdict = "rejected:code"
            elif expected_version is not None and expected_version != cur_ver:
                verdict = "rejected:stale_version"
            elif expected_version is None and cur_ver > 0 and action == "removed":
                verdict = "rejected:stale_version"
            elif _sheet_state(conn, event_id, sheet_id) == action:
                return "duplicate"
            else:
                verdict = "recorded"
        _append_sheet_event(store, conn, event_id, sheet_id, action, actor, idem_key, verdict, check_code, desk_reason)
    return verdict


# sheet_history moved to wrongdoor.sheets and re-exported above.


def confirm_screen_off(store: Store, event_id: str, door: str, actor: str) -> None:
    """A person says this door's screen is switched off. Clears on a card issued at or after this row."""
    with store.transaction() as conn:
        store.chain_append(conn, event_id, "screen_states", {
            "event_id": event_id, "door": door, "state": "off", "actor": actor, "at": utc_now()})


def confirm_screen_covered(store: Store, event_id: str, door: str, actor: str,
                           expected_seq: Optional[int] = None) -> str:
    """A person says this door's screen is physically covered. Persists across polling, restarts and rebinds."""
    with store.transaction() as conn:
        last = conn.execute(
            "SELECT state, chain_seq FROM screen_states WHERE event_id=? AND door=? "
            "AND state IN ('covered', 'restored') ORDER BY chain_seq DESC LIMIT 1", (event_id, door)).fetchone()
        cur_seq = int(last["chain_seq"]) if last is not None else 0
        if expected_seq is not None and expected_seq != cur_seq:
            return "rejected:stale_screen"
        if last is not None and last["state"] == "covered":
            return "duplicate"
        store.chain_append(conn, event_id, "screen_states", {
            "event_id": event_id, "door": door, "state": "covered", "actor": actor, "at": utc_now()})
        return "recorded"


def confirm_screen_restored(store: Store, event_id: str, door: str, actor: str) -> str:
    """A person confirms a physical cover was removed. A fresh post-restore receipt is still required."""
    with store.transaction() as conn:
        last = conn.execute(
            "SELECT state FROM screen_states WHERE event_id=? AND door=? AND state IN ('covered', 'restored') "
            "ORDER BY chain_seq DESC LIMIT 1", (event_id, door)).fetchone()
        if last is None or last["state"] != "covered":
            return "duplicate"
        store.chain_append(conn, event_id, "screen_states", {
            "event_id": event_id, "door": door, "state": "restored", "actor": actor, "at": utc_now()})
        return "recorded"


# ---------------------------------------------------------------- derived incident state


@dataclass(frozen=True)
class PaperStatus:
    kind: str  # none, current, stale_present
    posted_sheets: Tuple[str, ...]
    stale_sheets: Tuple[str, ...]


@dataclass(frozen=True)
class DoorState:
    screen: ScreenStatus
    paper: PaperStatus
    screen_off_confirmed: bool
    covered: bool
    affected: bool = False
    door_rev: int = 1
    display: bool = False
    paper_ok: bool = False
    source: Optional[str] = None
    required_rev: int = 1
    reported_rev: Optional[int] = None
    screen_covered: bool = False
    needs_post_restore_receipt: bool = False


@dataclass(frozen=True)
class IncidentState:
    doors: Mapping[str, DoorState]
    closed: bool
    actions: Tuple[str, ...]


def _paper(conn: Any, event_id: str, door: str, door_rev: int, today: Optional[date] = None) -> PaperStatus:
    sheets = conn.execute("SELECT sheet_id, door_rev, day FROM sheets WHERE event_id=? AND door=? ORDER BY sheet_id",
                          (event_id, door)).fetchall()
    posted = [(s["sheet_id"], s["door_rev"], s["day"]) for s in sheets
              if _sheet_state(conn, event_id, s["sheet_id"]) == "posted"]

    def other_day(d: Optional[str]) -> bool:
        return d is not None and today is not None and d != today.isoformat()

    stale = tuple(sid for sid, rev, d in posted if rev < door_rev or other_day(d))
    current = any(rev == door_rev and not other_day(d) for _, rev, d in posted)
    kind = "stale_present" if stale else "current" if current else "none"
    return PaperStatus(kind, tuple(sid for sid, _, _ in posted), stale)


def _has_receipt_since(conn: Any, event_id: str, door: str, since_seq: int) -> bool:
    seen = conn.execute(
        "SELECT MAX(r.chain_seq) AS s FROM receipts r JOIN issued_cards i "
        "ON i.binding_id=r.binding_id AND i.epoch=r.epoch AND i.serve_seq=r.serve_seq "
        "WHERE r.event_id=? AND r.door=? AND r.verdict='counted' AND r.chain_seq>? "
        "AND i.issued_chain_seq IS NOT NULL AND i.issued_chain_seq>=?",
        (event_id, door, since_seq, since_seq)).fetchone()["s"]
    return seen is not None


def _screen_off(conn: Any, event_id: str, door: str) -> bool:
    off = conn.execute("SELECT MAX(chain_seq) AS s FROM screen_states WHERE event_id=? AND door=? AND state='off'",
                       (event_id, door)).fetchone()["s"]
    if off is None:
        return False
    # Only a receipt for a card issued AFTER the off confirmation can clear it (A1).
    return not _has_receipt_since(conn, event_id, door, off)


def _screen_cover_state(conn: Any, event_id: str, door: str) -> Tuple[bool, bool]:
    """Return (physically_covered, needs_post_restore_receipt). Never cleared automatically while covered."""
    row = conn.execute(
        "SELECT chain_seq, state FROM screen_states WHERE event_id=? AND door=? AND state IN ('covered', 'restored') "
        "ORDER BY chain_seq DESC LIMIT 1", (event_id, door)).fetchone()
    if row is None:
        return False, False
    if row["state"] == "covered":
        return True, False
    return False, not _has_receipt_since(conn, event_id, door, row["chain_seq"])


def incident_state(store: Store, event_id: str, mono: float, baseline_rev: int = 1,
                   conn: Optional[Any] = None) -> IncidentState:
    """Derive, never declare: is every affected door covered, with no stale sheet anywhere?"""
    from wrongdoor import views  # local import: views is a pure projection layer above the store

    def run(c: Any) -> IncidentState:
        revs = store.revisions(event_id, conn=c)
        head = revs[-1]
        event_kind = store.event(event_id, conn=c)["kind"]
        doors: Dict[str, DoorState] = {}
        actions: List[str] = []
        today = store.event_time(event_id, conn=c).date()
        revs_by_door = views.door_revs(revs, baseline_rev, day=today)
        kinds = {r["door"]: r["kind"] for r in c.execute(
            "SELECT door, kind FROM bindings WHERE event_id=? AND active=1", (event_id,)).fetchall()}
        for door in sorted(head.snapshot.rooms):
            rev = revs_by_door[door]
            screen = _screen_status(c, event_id, door, rev, mono, today)
            paper = _paper(c, event_id, door, rev, today)
            off = _screen_off(c, event_id, door)
            phys_covered, needs_restore_receipt = _screen_cover_state(c, event_id, door)
            off_or_covered = off or phys_covered
            has_screen = head.snapshot.rooms[door].has_screen
            source = kinds.get(door)
            trusted_source = source == "device" or (source == "wall" and event_kind in WALL_EVENT_KINDS)
            fresh_current_report = screen.kind == "current"
            current_sheet = paper.kind == "current" or (
                paper.kind == "stale_present" and len(paper.posted_sheets) > len(paper.stale_sheets))
            display = (has_screen and trusted_source and not off_or_covered
                       and not needs_restore_receipt and fresh_current_report)
            paper_ok = current_sheet and (off_or_covered or not has_screen)
            covered = display or paper_ok
            affected = rev > baseline_rev
            doors[door] = DoorState(screen, paper, off_or_covered, covered, affected, rev, display, paper_ok, source,
                                    rev, screen.last_door_rev, phys_covered, needs_restore_receipt)
            for sid in paper.stale_sheets:
                actions.append(f"Remove old sheet {sid} at {door}")
            if affected and not covered:
                if phys_covered and not paper_ok:
                    actions.append(f"{door}: screen covered · current paper required (update {rev})")
                elif needs_restore_receipt and not display:
                    actions.append(f"{door}: cover removed · waiting for a fresh screen report for update {rev}")
                elif has_screen and not off_or_covered and not display:
                    actions.append(f"{door}: the screen hasn't shown update {rev}. Cover it or switch it off, "
                                   "and post a current sheet")
                elif (not has_screen or off_or_covered) and not paper_ok:
                    actions.append(f"{door}: post a sheet for update {rev}")
        any_stale = any(d.paper.stale_sheets for d in doors.values())
        closed = all(d.covered for d in doors.values() if d.affected) and not any_stale
        return IncidentState(doors, closed, tuple(actions))

    if conn is not None:
        return run(conn)
    with store.read() as c:
        return run(c)


def restart_facts(store: Store, event_id: str, incident: IncidentState, head_number: int,
                  conn: Optional[Any] = None) -> Optional[Dict[str, Any]]:
    """Summary of what survived a server restart for the current epoch (D6)."""
    def run(c: Any) -> Optional[Dict[str, Any]]:
        epoch = effective_epoch(c, event_id)
        earlier = c.execute(
            "SELECT 1 FROM receipts WHERE event_id=? AND epoch<>? LIMIT 1",
            (event_id, epoch)).fetchone()
        if earlier is None:
            return None
        sim_at_row = c.execute("SELECT value FROM settings WHERE key=?", (f"{event_id}:sim_restart_at",)).fetchone()
        at = max(started_at(), sim_at_row["value"]) if sim_at_row else started_at()
        row = c.execute("SELECT seq FROM chain_heads WHERE event_id=?", (event_id,)).fetchone()
        history_rows = int(row["seq"]) if row else 0
        sheets_up = sorted({sid for d in incident.doors.values() for sid in d.paper.posted_sheets})
        stale_sheets = sorted({sid for d in incident.doors.values() for sid in d.paper.stale_sheets})
        needs_fresh = sorted(door for door, d in incident.doors.items()
                             if d.screen.kind == "unknown_since_restart")
        return {
            "at": at,
            "kept": {
                "updates": head_number,
                "sheets_up": sheets_up,
                "stale_sheets": stale_sheets,
                "history_rows": history_rows,
            },
            "needs_fresh_report": needs_fresh,
        }

    if conn is not None:
        return run(conn)
    with store.read() as c:
        return run(c)


# ---------------------------------------------------------------- LAN pairing (moved to wrongdoor.pairing)

from wrongdoor.pairing import create_pairing_code, redeem_pairing_code  # noqa: E402, F401
