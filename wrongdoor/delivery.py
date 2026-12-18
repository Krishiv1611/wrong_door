"""When an observation from a door, a volunteer or the desk is trusted.

The store records every observation; this module decides which ones count.
Thin in the walking skeleton (Task 5); completed in Task 9 and Task 14.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Any, Dict, Tuple

from wrongdoor.store import Store, utc_now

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


def bind_door(store: Store, event_id: str, door: str) -> Tuple[str, str]:
    """Create the door's one authoritative binding, revoking any earlier one."""
    binding_id = "b_" + secrets.token_hex(6)
    token = secrets.token_urlsafe(24)
    with store.transaction() as conn:
        conn.execute("UPDATE bindings SET active=0 WHERE event_id=? AND door=?", (event_id, door))
        conn.execute(
            "INSERT INTO bindings (id, event_id, door, token_hash, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (binding_id, event_id, door, _hash_token(token), utc_now()))
    return binding_id, token


def door_token_ok(store: Store, event_id: str, door: str, binding_id: str, token: str) -> bool:
    """True when the token belongs to this binding for this event and door (active or not)."""
    with store.read() as conn:
        row = conn.execute("SELECT token_hash FROM bindings WHERE id=? AND event_id=? AND door=?",
                           (binding_id, event_id, door)).fetchone()
    return row is not None and hmac.compare_digest(row["token_hash"], _hash_token(token))


def issue_card(store: Store, event_id: str, door: str, binding_id: str, card: Dict[str, Any],
               fingerprint: str, door_rev: int, mono: float) -> IssuedCard:
    epoch = current_epoch()
    with store.transaction() as conn:
        last = conn.execute("SELECT MAX(serve_seq) AS m FROM issued_cards WHERE binding_id=? AND epoch=?",
                            (binding_id, epoch)).fetchone()["m"]
        seq = (last or 0) + 1
        conn.execute(
            "INSERT INTO issued_cards (event_id, door, binding_id, epoch, serve_seq, door_rev, fingerprint,"
            " issued_mono, issued_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (event_id, door, binding_id, epoch, seq, door_rev, fingerprint, mono, utc_now()))
    return IssuedCard(epoch, seq, door_rev, fingerprint, mono)


def accept_receipt(store: Store, event_id: str, door: str, receipt: Dict[str, Any], mono: float) -> str:
    """Record a door's receipt and return its verdict (thin version; Task 9 adds every rule)."""
    with store.transaction() as conn:
        issued = conn.execute(
            "SELECT * FROM issued_cards WHERE binding_id=? AND epoch=? AND serve_seq=? AND event_id=? AND door=?",
            (receipt.get("binding"), receipt.get("epoch"), receipt.get("serve_seq"), event_id, door)).fetchone()
        verdict = "counted" if issued is not None else "rejected:not_issued"
        store.chain_append(conn, event_id, "receipts", {
            "event_id": event_id, "door": door, "binding_id": receipt.get("binding"),
            "epoch": receipt.get("epoch"), "serve_seq": receipt.get("serve_seq"),
            "door_rev": receipt.get("door_rev"), "fingerprint": receipt.get("fingerprint"),
            "arrival_mono": mono, "verdict": verdict, "at": utc_now(),
        })
    return verdict
