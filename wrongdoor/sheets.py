"""Paper sheet issuance and readable history helpers (re-exported from wrongdoor.delivery)."""
from __future__ import annotations

import secrets
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from wrongdoor.store import Store, utc_now

CHECK_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # no 0, O, 1, I or L
CHECK_LENGTH = 4


def create_sheet(store: Store, event_id: str, door: str, door_rev: int, mono: float,
                 day: Optional[date] = None):
    """Register a printed sheet for ``day`` (default: the event's day now). Printing alone never changes paper
    status (E08). A sheet is for one day: on any other day it is stale (I8)."""
    from wrongdoor.delivery import SheetTicket

    code = "".join(secrets.choice(CHECK_ALPHABET) for _ in range(CHECK_LENGTH))
    day = day or store.event_time(event_id).date()
    with store.transaction() as conn:
        issued_at_head = store.head(event_id, conn=conn).number
        nn = conn.execute("SELECT COUNT(*) FROM sheets WHERE event_id=? AND door=? AND door_rev=?",
                          (event_id, door, door_rev)).fetchone()[0] + 1
        sheet_id = f"S-{door}-{door_rev}-{nn:02d}"
        conn.execute(
            "INSERT INTO sheets (sheet_id, event_id, door, door_rev, nn, check_code, created_at, day, issued_at_head)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (sheet_id, event_id, door, door_rev, nn, code, utc_now(), day.isoformat(), issued_at_head),
        )
    return SheetTicket(sheet_id, code)


def create_start_of_day_sheets(store: Store, event_id: str, day: Optional[date] = None) -> Tuple[Any, ...]:
    """One tracked sheet per door for its current update and ``day``, so morning paper goes stale correctly."""
    from wrongdoor import views

    revs = store.revisions(event_id)
    day = day or store.event_time(event_id).date()
    revs_by_door = views.door_revs(revs, 1, day=day)
    return tuple(create_sheet(store, event_id, door, revs_by_door[door], 0.0, day)
                 for door in sorted(revs[-1].snapshot.rooms))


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


def screen_cover_seqs(store: Store, event_id: str, conn: Optional[Any] = None) -> Dict[str, int]:
    """Latest cover/restore chain_seq per door (0 when none) for optimistic concurrency."""
    def query(c: Any) -> Dict[str, int]:
        rows = c.execute(
            "SELECT door, MAX(chain_seq) AS seq FROM screen_states"
            " WHERE event_id=? AND state IN ('covered', 'restored') GROUP BY door",
            (event_id,)).fetchall()
        return {r["door"]: int(r["seq"]) for r in rows}
    if conn is not None:
        return query(conn)
    with store.read() as c:
        return query(c)
