"""The desk's "Try to break the history" demonstration (plan task P2.1).

It copies the event's database, changes one character in the newest row of the history chain, and runs the
independent auditor (tools/audit_db.py, which imports nothing from Wrong Door) on the copy. The live database
is never written. Allowed only in sandbox and teaching events, so it can never be confused with real history.
"""
from __future__ import annotations

import importlib.util
import io
import sqlite3
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict

from wrongdoor.store import CHAINED_TABLES, Store

DEMO_KINDS = ("simulated-incident", "teaching")
AUDITOR = Path(__file__).resolve().parent.parent / "tools" / "audit_db.py"
# One human-readable text column per chained table: the character changed in the demonstration.
TEXT_COLUMN = {"revisions": "reason", "receipts": "verdict", "sheet_events": "action", "screen_states": "state"}


class NotAllowed(Exception):
    pass


def _auditor():
    if not AUDITOR.is_file():
        raise NotAllowed("The independent auditor (tools/audit_db.py) is not included in this copy.")
    spec = importlib.util.spec_from_file_location("wrongdoor_independent_auditor", AUDITOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def audit_copy(store: Store, event_id: str) -> Dict[str, Any]:
    """Run the independent auditor on an untouched copy of the history (any event: a copy changes nothing)."""
    auditor = _auditor()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / "copy.db"
        src, dst = sqlite3.connect(str(store.path)), sqlite3.connect(str(copy))
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        out = io.StringIO()
        with redirect_stdout(out):
            code, lines = auditor.audit(str(copy), event_id)
    return {"exit_code": code, "report": "\n".join(lines)}


def tamper_demo(store: Store, event_id: str) -> Dict[str, Any]:
    """Change one character of the newest chained row in a copy; return what changed and the auditor's report."""
    if store.event(event_id)["kind"] not in DEMO_KINDS:
        raise NotAllowed("This demonstration runs only in the sandbox, never on a real event's history.")
    auditor = _auditor()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / "copy.db"
        src, dst = sqlite3.connect(str(store.path)), sqlite3.connect(str(copy))
        try:
            src.backup(dst)
            newest = max(((dst.execute(f"SELECT MAX(chain_seq) FROM {t} WHERE event_id=?", (event_id,)).fetchone()[0]
                           or 0), t) for t in CHAINED_TABLES)
            seq, table = newest
            column = TEXT_COLUMN[table]
            before = str(dst.execute(f"SELECT {column} FROM {table} WHERE event_id=? AND chain_seq=?",
                                     (event_id, seq)).fetchone()[0])
            after = before[:-1] + chr(ord(before[-1]) ^ 1)  # one bit of one character
            dst.execute(f"UPDATE {table} SET {column}=? WHERE event_id=? AND chain_seq=?",
                        (after, event_id, seq))
            dst.commit()
        finally:
            src.close()
            dst.close()
        out = io.StringIO()
        with redirect_stdout(out):
            code, lines = auditor.audit(str(copy), event_id)
    return {"table": table, "chain_seq": seq, "column": column, "before": before, "after": after,
            "exit_code": code, "report": "\n".join(lines)}
