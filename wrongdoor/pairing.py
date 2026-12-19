"""LAN pairing codes: single-use 6-digit codes for phones and tablets (K8, A4)."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from typing import Optional, Tuple
from urllib.parse import urlencode

from wrongdoor import rules
from wrongdoor.store import Store


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_pairing_code(store: Store, event_id: str, role: str, door: Optional[str],
                        mono: Optional[float] = None) -> str:
    """A single-use 6-digit code, valid PAIR_CODE_TTL_S. Only its hash is stored."""
    import time as _time
    from wrongdoor.delivery import current_epoch

    if role not in ("door", "volunteer") or (role == "door" and not door):
        raise ValueError("role must be 'door' (with a door) or 'volunteer'")
    now = _time.time() if mono is None else mono  # wall-clock seconds: a stored value must mean the same later
    for _ in range(8):  # a 6-digit code can collide with a stored one; draw again (A4)
        code = f"{secrets.randbelow(10 ** 6):06d}"
        try:
            with store.transaction() as conn:
                conn.execute("INSERT INTO pairing_codes (code_hash, event_id, role, door, created_mono, epoch)"
                             " VALUES (?, ?, ?, ?, ?, ?)",
                             (_hash_token(code), event_id, role, door, now, current_epoch()))
            return code
        except sqlite3.IntegrityError:
            continue
    raise RuntimeError("Could not draw an unused pairing code; try again.")


def redeem_pairing_code(store: Store, code: str, client_ip: str, mono: float) -> Optional[Tuple[str, str]]:
    """Exchange a code for (link, token): a door link with a fresh binding, or a volunteer link.

    Throttled per client (PAIR_FAILS_PER_MIN wrong guesses a minute) and burned globally: each wrong
    guess counts against every active code, so spreading guesses across clients does not help (K8).
    """
    from wrongdoor.delivery import bind_door, create_volunteer_token, current_epoch

    with store.transaction() as conn:
        recent = conn.execute("SELECT COUNT(*) FROM pairing_failures WHERE client_ip=? AND mono>?",
                              (client_ip, mono - 60)).fetchone()[0]
        if recent >= rules.PAIR_FAILS_PER_MIN:
            return None
        active = conn.execute(
            "SELECT * FROM pairing_codes WHERE used=0 AND failures<? AND created_mono<=? AND created_mono>?"
            " AND epoch=?",  # a code dies with the server process that issued it (A4)
            (rules.PAIR_BURN_AFTER, mono, mono - rules.PAIR_CODE_TTL_S, current_epoch())).fetchall()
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

    if role == "volunteer":
        token = create_volunteer_token(store, event_id)
        return "/volunteer#" + urlencode({"event": event_id, "token": token}), token
    binding, token = bind_door(store, event_id, door)
    return "/sign#" + urlencode({"event": event_id, "door": door, "binding": binding, "token": token}), token
