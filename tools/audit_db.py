"""Audit a Wrong Door database without trusting Wrong Door: python tools/audit_db.py <wrongdoor.db> [--event ID].

This file imports only the Python standard library. Copy it next to any wrongdoor.db and run it.
It re-derives, with its own code:
  1. the history chain: every row of revisions, receipts, sheet_events and screen_states, in chain order,
     must link to the previous row's hash and hash to its stored value; chain_heads must name the last row;
  2. the schedule rules in every published revision: times in order and with a UTC offset, known rooms,
     required room tags, no two live talks in one room at once, no scheduled talk in a closed room.
Seat shortfalls are reported as notes, not failures: the desk may publish one after an explicit confirmation.
Exit 0 = everything checks out, 1 = tampering or a broken rule (named), 2 = the file cannot be read.
"""
import hashlib
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

CHAINED = ("revisions", "receipts", "sheet_events", "screen_states")
ZERO = "0" * 64
BOOKKEEPING = ("id", "chain_seq", "prev_hash", "row_hash")
# Columns added to revisions after rows were first hashed; an empty one is not part of the hashed body.
LATER_REVISION_COLUMNS = ("file_digest", "desk_kept")


def canonical(data):
    """The chain's JSON form: sorted keys, no spaces, non-ASCII kept (CONTRACTS.md, "History chain")."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def row_body(table, row):
    return {k: v for k, v in row.items() if k not in BOOKKEEPING
            and not (table == "revisions" and k in LATER_REVISION_COLUMNS and v is None)}


def check_chain(conn, event_id):
    """Problems in one event's chain, as readable lines."""
    rows = []
    for table in CHAINED:
        for r in conn.execute(f"SELECT * FROM {table} WHERE event_id=?", (event_id,)):
            rows.append((r["chain_seq"], table, dict(r)))
    rows.sort(key=lambda item: item[0])
    problems, prev = [], ZERO
    for seq, table, row in rows:
        where = f"{table} chain_seq {seq}"
        if row["prev_hash"] != prev:
            problems.append(f"{where}: does not link to the row before it (a row was removed or reordered)")
        digest = hashlib.sha256((row["prev_hash"] + canonical(row_body(table, row))).encode("utf-8")).hexdigest()
        if digest != row["row_hash"]:
            problems.append(f"{where}: content changed after it was written (hash mismatch)")
        prev = row["row_hash"]
    head = conn.execute("SELECT seq, last_hash FROM chain_heads WHERE event_id=?", (event_id,)).fetchone()
    last_seq = rows[-1][0] if rows else 0
    if head is not None and (head["seq"] != last_seq or head["last_hash"] != prev):
        problems.append(f"chain_heads: says the chain ends at chain_seq {head['seq']}, "
                        f"but the last row present is chain_seq {last_seq} (rows deleted or added)")
    return problems, len(rows)


def aware(text):
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError(f"{text} has no UTC offset")
    return value


def check_revision(number, snapshot, closures):
    """Broken schedule rules in one revision (problems) and confirmed seat shortfalls (notes)."""
    problems, notes = [], []
    where = f"revision {number}"
    rooms = {r["id"]: r for r in snapshot["rooms"]}
    live = [s for s in snapshot["sessions"] if s["status"] != "removed"]
    times = {}
    for s in live:
        try:
            times[s["guid"]] = (aware(s["start"]), aware(s["end"]))
        except ValueError as exc:
            problems.append(f"{where}: {s['title']}: {exc}")
            continue
        start, end = times[s["guid"]]
        if end <= start:
            problems.append(f"{where}: {s['title']} ends before it starts")
        room = rooms.get(s["room"])
        if room is None:
            problems.append(f"{where}: {s['title']} is in unknown room {s['room']}")
            continue
        missing = set(s.get("needs") or ()) - set(room.get("tags") or ())
        if missing:
            problems.append(f"{where}: {s['title']} needs {', '.join(sorted(missing))}, which {room['id']} lacks")
        if s.get("demand_kind") == "given" and s.get("demand") and room.get("seats") is not None \
                and s["demand"] > room["seats"]:
            notes.append(f"{where}: {s['title']} needs {s['demand']} seats; {room['id']} has {room['seats']}")
        if s["status"] == "scheduled":
            for c in closures:
                if c["room"] == s["room"] and start < aware(c["end"]) and aware(c["start"]) < end:
                    problems.append(f"{where}: {s['title']} is scheduled in {s['room']} while it is closed")
    ordered = sorted((s for s in live if s["guid"] in times), key=lambda s: (s["room"], times[s["guid"]][0]))
    for a, b in zip(ordered, ordered[1:]):
        if a["room"] == b["room"] and times[b["guid"]][0] < times[a["guid"]][1]:
            problems.append(f"{where}: {a['title']} and {b['title']} overlap in {a['room']}")
    return problems, notes


def readonly_uri(path: Path) -> str:
    """Build a properly escaped read-only SQLite file URI for any local path."""
    return Path(path).resolve().as_uri() + "?mode=ro"


def audit(path, only_event=None):
    """(exit code, report lines)."""
    target = Path(path)
    if not target.is_file():
        return 2, [f"{path}: no such file"]
    uri = readonly_uri(target)
    if not target.with_name(target.name + "-wal").exists():
        uri += "&immutable=1"
    conn = None
    try:
        try:
            conn = sqlite3.connect(uri, uri=True)
            conn.row_factory = sqlite3.Row
            events = [r["id"] for r in conn.execute("SELECT id FROM events ORDER BY rowid")]
        except sqlite3.DatabaseError as exc:
            return 2, [f"{path}: not a readable Wrong Door database ({exc})"]
        lines, failed = [], False
        for event_id in events:
            if only_event and event_id != only_event:
                continue
            chain_problems, count = check_chain(conn, event_id)
            rule_problems, notes, revisions = [], [], 0
            for r in conn.execute("SELECT number, snapshot, closures FROM revisions WHERE event_id=? ORDER BY number",
                                  (event_id,)):
                revisions += 1
                p, n = check_revision(r["number"], json.loads(r["snapshot"]), json.loads(r["closures"]))
                rule_problems += p
                notes += n
            failed = failed or bool(chain_problems or rule_problems)
            lines.append(f"event {event_id}: {count} chained rows, {revisions} revisions")
            lines.append("  chain ok" if not chain_problems else "  CHAIN BROKEN")
            lines += [f"  - {p}" for p in chain_problems]
            lines.append("  schedule rules ok" if not rule_problems else "  SCHEDULE RULES BROKEN")
            lines += [f"  - {p}" for p in rule_problems]
            lines += [f"  note (confirmed seat shortfall): {n}" for n in notes]
    finally:
        if conn is not None:
            conn.close()
    if only_event and not lines:
        return 2, [f"{path}: no event {only_event}"]
    lines.append("RESULT: " + ("FAILED" if failed else "ok"))
    return (1 if failed else 0), lines


def check_anchor(path, event_id, token, key_path):
    """(exit code, lines): does the database still produce the printed checkpoint token? (wrongdoor/anchor.py)"""
    import hmac
    try:
        seq_text, want = token.split(":", 1)
        seq = int(seq_text)
        key = bytes.fromhex(Path(key_path).read_text(encoding="ascii").strip())
    except (ValueError, OSError) as exc:
        return 2, [f"cannot read the checkpoint or key: {exc}"]
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        row = None
        for table in CHAINED:
            row = conn.execute(f"SELECT row_hash FROM {table} WHERE event_id=? AND chain_seq=?",
                               (event_id, seq)).fetchone() or row
    finally:
        conn.close()
    if row is None:
        return 1, [f"ANCHOR MISMATCH: event {event_id} has no history row {seq} (rows removed?)", "RESULT: FAILED"]
    got = hmac.new(key, f"{event_id}|{seq}|{row[0]}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    if not hmac.compare_digest(got, want):
        return 1, [f"ANCHOR MISMATCH at history row {seq}: the history was rewritten after this checkpoint "
                   "was printed", "RESULT: FAILED"]
    return 0, [f"anchor ok: history row {seq} still matches the checkpoint {token}", "RESULT: ok"]


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    event = argv[argv.index("--event") + 1] if "--event" in argv[:-1] else None
    if "--anchor" in argv[:-1]:
        if event is None or "--key" not in argv[:-1]:
            print("--anchor TOKEN needs --event ID and --key FILE")
            return 2
        code, lines = check_anchor(argv[0], event, argv[argv.index("--anchor") + 1], argv[argv.index("--key") + 1])
        print("\n".join(lines))
        return code
    code, lines = audit(argv[0], event)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
