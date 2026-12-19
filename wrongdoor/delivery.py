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

CHECK_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # no 0, O, 1, I or L
CHECK_LENGTH = 4
SCREEN_KINDS = ("current", "quiet", "behind", "no_contact", "waiting", "unassigned", "unknown_since_restart")
WALL_EVENT_KINDS = ("simulated-incident", "teaching")

_EPOCH = secrets.token_hex(8)


def current_epoch() -> str:
    return _EPOCH


def reset_epoch() -> str:
    """Start a new process epoch. Tests use this to simulate a restart in-process."""
    global _EPOCH
    _EPOCH = secrets.token_hex(8)
    return _EPOCH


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


def create_sheet(store: Store, event_id: str, door: str, door_rev: int, mono: float,
                 day: Optional[date] = None) -> SheetTicket:
    """Register a printed sheet for ``day`` (default: the event's day now). Printing alone never changes paper
    status (E08). A sheet is for one day: on any other day it is stale (I8)."""
    code = "".join(secrets.choice(CHECK_ALPHABET) for _ in range(CHECK_LENGTH))
    day = day or store.event_time(event_id).date()
    with store.transaction() as conn:
        nn = conn.execute("SELECT COUNT(*) FROM sheets WHERE event_id=? AND door=? AND door_rev=?",
                          (event_id, door, door_rev)).fetchone()[0] + 1
        sheet_id = f"S-{door}-{door_rev}-{nn:02d}"
        conn.execute("INSERT INTO sheets (sheet_id, event_id, door, door_rev, nn, check_code, created_at, day)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (sheet_id, event_id, door, door_rev, nn, code, utc_now(), day.isoformat()))
    return SheetTicket(sheet_id, code)


def create_start_of_day_sheets(store: Store, event_id: str, day: Optional[date] = None) -> Tuple[SheetTicket, ...]:
    """One tracked sheet per door for its current update and ``day`` (default: the event's day now), so the
    morning's paper goes stale correctly later instead of being untracked print."""
    from wrongdoor import views

    revs = store.revisions(event_id)
    day = day or store.event_time(event_id).date()
    revs_by_door = views.door_revs(revs, 1, day=day)
    return tuple(create_sheet(store, event_id, door, revs_by_door[door], 0.0, day)
                 for door in sorted(revs[-1].snapshot.rooms))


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
    epoch = current_epoch()
    card_day = (day or store.event_time(event_id).date()).isoformat()
    with store.transaction() as conn:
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
    if r.get("epoch") != current_epoch():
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
    epoch = current_epoch()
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


def record_sheet_event(store: Store, event_id: str, sheet_id: str, action: str, actor: str, idem_key: str,
                       check_code: Optional[str], desk_reason: Optional[str] = None) -> str:
    """Record a sheet being posted or removed. Returns recorded, duplicate, or rejected:<why>.

    A report counts only with the code printed on the sheet (K4), so a mis-tap on the wrong
    row, or someone who never held the sheet, cannot close an incident. The desk may record
    without the code only with a reason, and the event is marked as such.
    """
    if action not in ("posted", "removed"):
        return "rejected:action"
    with store.transaction() as conn:
        # Volunteers type the ID in any case (I3); stored IDs keep the room's own spelling.
        sheet = conn.execute("SELECT * FROM sheets WHERE event_id=? AND sheet_id=? COLLATE NOCASE",
                             (event_id, sheet_id.strip())).fetchone()
        if sheet is not None:
            sheet_id = sheet["sheet_id"]
        if sheet is None:
            verdict = "rejected:unknown_sheet"
        elif idem_key and conn.execute(
                "SELECT 1 FROM sheet_events WHERE event_id=? AND sheet_id=? AND idem_key=? AND verdict='recorded'",
                (event_id, sheet_id, idem_key)).fetchone():
            return "duplicate"
        elif check_code is None and not (desk_reason or "").strip():
            verdict = "rejected:reason_required"
        elif check_code is not None and _normalise_code(check_code) != sheet["check_code"]:
            verdict = "rejected:code"
        elif _sheet_state(conn, event_id, sheet_id) == action:
            return "duplicate"
        else:
            verdict = "recorded"
        store.chain_append(conn, event_id, "sheet_events", {
            "event_id": event_id, "sheet_id": sheet_id, "action": action, "actor": actor,
            "idem_key": idem_key, "verdict": verdict, "via_desk": int(check_code is None),
            "desk_reason": desk_reason if check_code is None else None, "at": utc_now(),
        })
        store.fault("mid_sheet_event")
    return verdict


def sheet_history(store: Store, event_id: str, sheet_id: str) -> List[Dict[str, Any]]:
    with store.read() as conn:
        rows = conn.execute("SELECT * FROM sheet_events WHERE event_id=? AND sheet_id=? ORDER BY chain_seq",
                            (event_id, sheet_id)).fetchall()
    out = []
    for r in rows:
        label = r["action"]
        if r["verdict"] != "recorded":
            label += f" · refused ({r['verdict'].split(':', 1)[-1]})"
        elif r["via_desk"]:
            label += " · marked at the desk without the code"
        out.append({"label": label, "actor": r["actor"], "at": r["at"], "reason": r["desk_reason"]})
    return out


def confirm_screen_off(store: Store, event_id: str, door: str, actor: str) -> None:
    """A person says this door's screen is covered or switched off. Holds until the screen reports again."""
    with store.transaction() as conn:
        store.chain_append(conn, event_id, "screen_states", {
            "event_id": event_id, "door": door, "state": "off", "actor": actor, "at": utc_now()})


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


def _screen_off(conn: Any, event_id: str, door: str) -> bool:
    off = conn.execute("SELECT MAX(chain_seq) AS s FROM screen_states WHERE event_id=? AND door=? AND state='off'",
                       (event_id, door)).fetchone()["s"]
    if off is None:
        return False
    # Only a receipt for a card issued AFTER the off confirmation can clear it (A1).
    seen = conn.execute(
        "SELECT MAX(r.chain_seq) AS s FROM receipts r JOIN issued_cards i "
        "ON i.binding_id=r.binding_id AND i.epoch=r.epoch AND i.serve_seq=r.serve_seq "
        "WHERE r.event_id=? AND r.door=? AND r.verdict='counted' AND r.chain_seq>? "
        "AND i.issued_chain_seq IS NOT NULL AND i.issued_chain_seq>=?",
        (event_id, door, off, off)).fetchone()["s"]
    return seen is None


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
            has_screen = head.snapshot.rooms[door].has_screen
            source = kinds.get(door)
            trusted_source = source == "device" or (source == "wall" and event_kind in WALL_EVENT_KINDS)
            fresh_current_report = screen.kind == "current"
            current_sheet = paper.kind == "current" or (
                paper.kind == "stale_present" and len(paper.posted_sheets) > len(paper.stale_sheets))
            display = has_screen and trusted_source and not off and fresh_current_report
            paper_ok = current_sheet and (off or not has_screen)
            covered = display or paper_ok
            affected = rev > baseline_rev
            doors[door] = DoorState(screen, paper, off, covered, affected, rev, display, paper_ok, source, rev,
                                    screen.last_door_rev)
            for sid in paper.stale_sheets:
                actions.append(f"Remove old sheet {sid} at {door}")
            if affected and not covered:
                if has_screen and not off and not display:
                    actions.append(f"{door}: the screen hasn't shown update {rev}. Cover it or switch it off, "
                                   "and post a current sheet")
                elif (not has_screen or off) and not paper_ok:
                    actions.append(f"{door}: post a sheet for update {rev}")
        any_stale = any(d.paper.stale_sheets for d in doors.values())
        closed = all(d.covered for d in doors.values() if d.affected) and not any_stale
        return IncidentState(doors, closed, tuple(actions))

    if conn is not None:
        return run(conn)
    with store.read() as c:
        return run(c)


# ---------------------------------------------------------------- guided drill (J1)

DRILL_A, DRILL_B = "UD2.120", "UD2.218A"


@dataclass(frozen=True)
class DrillCheck:
    step: int
    text: str
    ok: bool
    why: str


def drill_checks(store: Store, event_id: str, mono: float) -> Tuple[DrillCheck, ...]:
    """The seven E17 steps, each with a check computed only from stored state. Never triggers anything."""
    from wrongdoor import views

    revs = store.revisions(event_id)
    rooms = revs[-1].snapshot.rooms
    if DRILL_A not in rooms or DRILL_B not in rooms:
        return ()
    with store.read() as conn:
        previews = conn.execute("SELECT payload FROM previews WHERE event_id=?", (event_id,)).fetchall()
        last_b = conn.execute(
            "SELECT i.issued_mono, r.door_rev FROM receipts r JOIN issued_cards i ON i.binding_id=r.binding_id "
            "AND i.epoch=r.epoch AND i.serve_seq=r.serve_seq WHERE r.event_id=? AND r.door=? AND r.epoch=? "
            "AND r.verdict='counted' ORDER BY r.chain_seq DESC LIMIT 1",
            (event_id, DRILL_B, current_epoch())).fetchone()
        b_sheets = conn.execute("SELECT sheet_id FROM sheets WHERE event_id=? AND door=? AND door_rev=2 "
                                "ORDER BY sheet_id", (event_id, DRILL_B)).fetchall()
    a_closed_rev = next((r.number for r in revs if any(c.room == DRILL_A for c in r.closures)), None)
    b_closed_rev = next((r.number for r in revs if any(c.room == DRILL_B for c in r.closures)
                         and not any(c.room == DRILL_A for c in r.closures)), None)
    previewed = a_closed_rev is not None or any(
        f'"room":"{DRILL_A}"' in p["payload"] for p in previews)
    quiet_s = None if last_b is None else mono - last_b["issued_mono"]
    b_reported = None if last_b is None else last_b["door_rev"]
    b_paused = quiet_s is not None and quiet_s > 3 * rules.POLL_S

    checks: List[DrillCheck] = []

    def add(text: str, ok: bool, why: str) -> None:
        checks.append(DrillCheck(len(checks) + 1, text, ok, why))

    add(f"Lose {DRILL_A} for 10:30-11:00 and preview the fix", previewed,
        "Preview made." if previewed else f"No preview closes {DRILL_A} yet. Use \"Lose a room...\".")
    if b_paused:
        add(f"Pause the {DRILL_B} tile on the wall", True, f"{DRILL_B} has not reported for {int(quiet_s)} s.")
    else:
        add(f"Pause the {DRILL_B} tile on the wall", False,
            f"{DRILL_B} is still reporting." if last_b else f"{DRILL_B} has not reported at all yet.")
    if a_closed_rev is None:
        add("Publish the fix", False, "Nothing is published yet.")
    elif b_reported is not None and b_reported >= a_closed_rev:
        add("Publish the fix", False, f"B has reported update {b_reported}, so it was not paused. Pause B before "
                                      "publishing to see a door that has not caught up.")
    else:
        add("Publish the fix", True, f"Update {a_closed_rev} is published and {DRILL_B} has not shown it.")
    add(f"Print {DRILL_B}'s sheet (its 4-letter check code is on the print view)", bool(b_sheets),
        f"Sheet {b_sheets[0]['sheet_id']} printed." if b_sheets else "No sheet printed for this door yet.")
    add(f"Reopen {DRILL_A} and lose {DRILL_B}, in one update", b_closed_rev is not None,
        f"Update {b_closed_rev} does both." if b_closed_rev else f"No update reopens {DRILL_A} and closes {DRILL_B}.")
    today = store.event_time(event_id).date()
    b_now = views.door_rev(revs, DRILL_B, 1, day=today)
    status = screen_status(store, event_id, DRILL_B, b_now, mono, today)
    resumed = b_closed_rev is not None and status.kind == "current"
    add(f"Resume the {DRILL_B} tile", resumed,
        f"{DRILL_B} reports update {b_now}." if resumed else f"Waiting for {DRILL_B} to report update {b_now}.")
    posted_then_removed = False
    for row in b_sheets:
        labels = [h["label"] for h in sheet_history(store, event_id, row["sheet_id"])]
        posted_then_removed |= "posted" in labels and labels[-1] == "removed"
    closed = incident_state(store, event_id, mono).closed
    done = resumed and posted_then_removed and closed
    add("Report the old sheet up, then taken down (volunteer view, with its code)", done,
        "All doors done." if done else ("The old sheet has not been reported up and then down yet."
                                        if not posted_then_removed else "Not every door is done yet."))
    return tuple(checks)


# ---------------------------------------------------------------- LAN pairing (phones and tablets)


def create_pairing_code(store: Store, event_id: str, role: str, door: Optional[str],
                        mono: Optional[float] = None) -> str:
    """A single-use 6-digit code, valid PAIR_CODE_TTL_S. Only its hash is stored."""
    import time as _time

    if role not in ("door", "volunteer") or (role == "door" and not door):
        raise ValueError("role must be 'door' (with a door) or 'volunteer'")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    with store.transaction() as conn:
        conn.execute("INSERT INTO pairing_codes (code_hash, event_id, role, door, created_mono) VALUES (?, ?, ?, ?, ?)",
                     (_hash_token(code), event_id, role, door, _time.monotonic() if mono is None else mono))
    return code


def redeem_pairing_code(store: Store, code: str, client_ip: str, mono: float) -> Optional[Tuple[str, str]]:
    """Exchange a code for (link, token): a door link with a fresh binding, or a volunteer link.

    Throttled per client (PAIR_FAILS_PER_MIN wrong guesses a minute) and burned globally: each wrong
    guess counts against every active code, so spreading guesses across clients does not help (K8).
    """
    with store.transaction() as conn:
        recent = conn.execute("SELECT COUNT(*) FROM pairing_failures WHERE client_ip=? AND mono>?",
                              (client_ip, mono - 60)).fetchone()[0]
        if recent >= rules.PAIR_FAILS_PER_MIN:
            return None
        active = conn.execute(
            "SELECT * FROM pairing_codes WHERE used=0 AND failures<? AND created_mono<=? AND created_mono>?",
            (rules.PAIR_BURN_AFTER, mono, mono - rules.PAIR_CODE_TTL_S)).fetchall()
        given = _hash_token(code.strip()) if isinstance(code, str) else ""
        match = None
        for row in active:  # compare every candidate in constant time
            if hmac.compare_digest(row["code_hash"], given):
                match = row
        if match is None:
            conn.execute("INSERT INTO pairing_failures (client_ip, mono) VALUES (?, ?)", (client_ip, mono))
            conn.execute("UPDATE pairing_codes SET failures=failures+1 WHERE used=0")
            return None
        conn.execute("UPDATE pairing_codes SET used=1 WHERE code_hash=?", (match["code_hash"],))
        event_id, role, door = match["event_id"], match["role"], match["door"]
    from urllib.parse import urlencode

    if role == "volunteer":
        token = create_volunteer_token(store, event_id)
        return "/volunteer#" + urlencode({"event": event_id, "token": token}), token
    binding, token = bind_door(store, event_id, door)
    return "/sign#" + urlencode({"event": event_id, "door": door, "binding": binding, "token": token}), token
