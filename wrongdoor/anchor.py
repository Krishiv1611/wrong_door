"""A keyed checkpoint of the history chain: catches a full rewrite of the history that the chain alone cannot.

The chain (store.chain_append) makes any single edited row visible, but someone with write access to the
database file could rewrite every row from some point on and recompute every hash. A checkpoint token is an
HMAC-SHA256 of the chain's current head under a key kept in a separate file (anchor.key beside the database),
shortened for print: "<chain_seq>:<16 hex>". The desk shows it and every printed sheet carries it; later,
`python tools/audit_db.py DB --event ID --anchor TOKEN --key anchor.key` recomputes it from the database.
It does not help if the attacker also has the key file and can replace every copy of the token.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path
from typing import Optional

KEY_FILE = "anchor.key"


def key_for(store) -> bytes:
    """The checkpoint key beside the store's database file, created on first use."""
    path = Path(store.path).parent / KEY_FILE
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="ascii")
        try:
            os.chmod(path, 0o600)
        except OSError:  # best effort; Windows uses ACLs
            pass
    return bytes.fromhex(path.read_text(encoding="ascii").strip())


def mac(key: bytes, event_id: str, seq: int, row_hash: str) -> str:
    """The short checkpoint for one chain position (shared with tools/audit_db.py, which recomputes it)."""
    return hmac.new(key, f"{event_id}|{seq}|{row_hash}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def token(store, event_id: str) -> Optional[str]:
    """'<chain_seq>:<16 hex>' for the event's current chain head, or None before the first chained row."""
    with store.read() as conn:
        head = conn.execute("SELECT seq, last_hash FROM chain_heads WHERE event_id=?", (event_id,)).fetchone()
    if head is None:
        return None
    return f"{head['seq']}:{mac(key_for(store), event_id, head['seq'], head['last_hash'])}"
