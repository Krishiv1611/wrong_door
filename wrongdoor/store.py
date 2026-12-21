"""SQLite storage: immutable revisions, every observation, and the history chain.

One connection per operation. Writes go through ``transaction()``, which issues
``BEGIN IMMEDIATE``. The store records facts; it never decides whether an
observation is trusted (that is ``delivery``'s job).
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from wrongdoor.model import Closure, Schedule
from wrongdoor.schedule import (
    canonical_json,
    closures_from_list,
    closures_to_list,
    schedule_from_dict,
    schedule_to_dict,
    validate,
)

ZERO_HASH = "0" * 64
CHAINED_TABLES = ("revisions", "receipts", "sheet_events", "screen_states")
SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
    replay_now TEXT, created_at TEXT NOT NULL, head INTEGER NOT NULL,
    notice_min INTEGER, assumed_demand_pct INTEGER
);
CREATE TABLE IF NOT EXISTS revisions (
    event_id TEXT NOT NULL, number INTEGER NOT NULL, parent INTEGER,
    snapshot TEXT NOT NULL, closures TEXT NOT NULL, source TEXT NOT NULL,
    reason TEXT NOT NULL, actor TEXT NOT NULL, published_at TEXT NOT NULL,
    idem_key TEXT, request_digest TEXT, file_digest TEXT, desk_kept TEXT,
    chain_seq INTEGER NOT NULL, prev_hash TEXT NOT NULL, row_hash TEXT NOT NULL,
    PRIMARY KEY (event_id, number)
);
CREATE UNIQUE INDEX IF NOT EXISTS revisions_idem ON revisions (event_id, idem_key)
    WHERE idem_key IS NOT NULL;
CREATE TABLE IF NOT EXISTS bindings (
    id TEXT PRIMARY KEY, event_id TEXT NOT NULL, door TEXT NOT NULL,
    token_hash TEXT NOT NULL, active INTEGER NOT NULL, created_at TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'device'
);
CREATE TABLE IF NOT EXISTS issued_cards (
    event_id TEXT NOT NULL, door TEXT NOT NULL, binding_id TEXT NOT NULL,
    epoch TEXT NOT NULL, serve_seq INTEGER NOT NULL, door_rev INTEGER NOT NULL,
    fingerprint TEXT NOT NULL, issued_mono REAL NOT NULL, issued_at TEXT NOT NULL,
    issued_chain_seq INTEGER, day TEXT,
    PRIMARY KEY (binding_id, epoch, serve_seq)
);
CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL, door TEXT NOT NULL,
    binding_id TEXT, epoch TEXT, serve_seq INTEGER, door_rev INTEGER, fingerprint TEXT,
    arrival_mono REAL NOT NULL, verdict TEXT NOT NULL, at TEXT NOT NULL,
    chain_seq INTEGER NOT NULL, prev_hash TEXT NOT NULL, row_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sheets (
    sheet_id TEXT NOT NULL, event_id TEXT NOT NULL, door TEXT NOT NULL,
    door_rev INTEGER NOT NULL, nn INTEGER NOT NULL, check_code TEXT NOT NULL,
    created_at TEXT NOT NULL, PRIMARY KEY (event_id, sheet_id)
);
CREATE TABLE IF NOT EXISTS sheet_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL, sheet_id TEXT NOT NULL,
    action TEXT NOT NULL, actor TEXT NOT NULL, idem_key TEXT, verdict TEXT NOT NULL,
    via_desk INTEGER NOT NULL DEFAULT 0, desk_reason TEXT, at TEXT NOT NULL,
    chain_seq INTEGER NOT NULL, prev_hash TEXT NOT NULL, row_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS screen_states (
    id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL, door TEXT NOT NULL,
    state TEXT NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL,
    chain_seq INTEGER NOT NULL, prev_hash TEXT NOT NULL, row_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chain_heads (
    event_id TEXT PRIMARY KEY, seq INTEGER NOT NULL, last_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS previews (
    id TEXT PRIMARY KEY, event_id TEXT NOT NULL, base_rev INTEGER NOT NULL, inputs_hash TEXT NOT NULL,
    event_time TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS volunteer_tokens (
    token_hash TEXT PRIMARY KEY, event_id TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pairing_codes (
    code_hash TEXT PRIMARY KEY, event_id TEXT NOT NULL, role TEXT NOT NULL, door TEXT,
    created_mono REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pairing_failures (client_ip TEXT NOT NULL, mono REAL NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS drill_milestones (
    event_id TEXT NOT NULL, exercise_id TEXT NOT NULL, step TEXT NOT NULL,
    at TEXT NOT NULL, evidence TEXT NOT NULL,
    PRIMARY KEY (event_id, exercise_id, step)
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Columns added after the first release; Store.open adds them to older databases.
_ADDED_COLUMNS = (
    ("pairing_codes", "epoch", "TEXT"),
    ("bindings", "kind", "TEXT NOT NULL DEFAULT 'device'"),
    ("sheets", "day", "TEXT"),
    ("sheets", "issued_at_head", "INTEGER"),
    ("issued_cards", "issued_chain_seq", "INTEGER"),
    ("issued_cards", "day", "TEXT"),
    ("revisions", "file_digest", "TEXT"),
    ("revisions", "desk_kept", "TEXT"),
)
_ADDED_INDEXES = (
    "CREATE INDEX IF NOT EXISTS receipts_binding ON receipts(binding_id, epoch, verdict, serve_seq)",
    "CREATE INDEX IF NOT EXISTS receipts_door ON receipts(event_id, door, verdict, chain_seq)",
)


@dataclass(frozen=True)
class Revision:
    event_id: str
    number: int
    snapshot: Schedule
    closures: Tuple[Closure, ...]
    parent: Optional[int]
    source: str
    reason: str
    actor: str
    published_at: str
    idem_key: Optional[str]
    request_digest: Optional[str]
    file_digest: Optional[str] = None
    desk_kept: Optional[str] = None


def _row_to_revision(row: sqlite3.Row) -> Revision:
    keys = row.keys()
    return Revision(
        event_id=row["event_id"], number=row["number"],
        snapshot=schedule_from_dict(json.loads(row["snapshot"])),
        closures=closures_from_list(json.loads(row["closures"])),
        parent=row["parent"], source=row["source"], reason=row["reason"], actor=row["actor"],
        published_at=row["published_at"], idem_key=row["idem_key"], request_digest=row["request_digest"],
        file_digest=row["file_digest"] if "file_digest" in keys else None,
        desk_kept=row["desk_kept"] if "desk_kept" in keys else None,
    )


class UnknownEvent(KeyError):
    """No event has this ID."""


FAULT_ENV = "WRONGDOOR_FAULT"
KILL_FAULTS = ("before_commit", "after_commit_before_response", "mid_receipt", "mid_sheet_event")


class Store:
    def __init__(self, path: Path, durable: bool = True, reuse_connection: bool = False):
        self.path = path
        # durable=False skips fsync (tests and simulations only). reuse_connection=True keeps one
        # connection open for single-threaded simulations (SEQ01, soak); close() releases it.
        self.durable = durable
        self.reuse_connection = reuse_connection
        self._shared: Optional[sqlite3.Connection] = None
        self._write_lock = threading.Lock()
        # Revisions are immutable and append-only, so parsed ones are cached per event (new rows only).
        self._rev_cache: Dict[str, List[Revision]] = {}
        self._rev_lock = threading.Lock()

    @contextmanager
    def faults_suppressed(self) -> Iterator[None]:
        """The server's own first-start setup must not trip a drill's injected fault."""
        self._quiet = True
        try:
            yield
        finally:
            self._quiet = False

    def fault(self, name: str) -> None:
        """Crash-drill hook. Does nothing unless WRONGDOOR_FAULT names this point AND the data lives in
        the system temp directory, so it can never fire on a real event's data."""
        if os.environ.get(FAULT_ENV) != name or getattr(self, "_quiet", False):
            return
        try:
            Path(self.path).resolve().relative_to(Path(tempfile.gettempdir()).resolve())
        except ValueError:
            return
        if name == "write_fails":
            raise sqlite3.OperationalError("database or disk is full")
        if name in KILL_FAULTS:
            os._exit(137)  # die exactly here: no commit, no cleanup, like a power cut

    @classmethod
    def open(cls, path: Path, durable: bool = True, reuse_connection: bool = False) -> "Store":
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        store = cls(path, durable, reuse_connection)
        with store.read(write=True) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
            for table, column, decl in _ADDED_COLUMNS:  # databases made by an earlier build gain new columns
                if column not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
            for stmt in _ADDED_INDEXES:
                conn.execute(stmt)
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        return store

    # ------------------------------------------------------------ connections

    def _connect(self, write: bool = False) -> sqlite3.Connection:
        if self._shared is not None:
            return self._shared
        conn = sqlite3.connect(str(self.path), isolation_level=None, timeout=2.0)  # busy timeout 2 s
        try:
            conn.row_factory = sqlite3.Row
            # Only writer connections run PRAGMA synchronous: on Windows WAL mode it can trigger
            # "database is locked" on pure readers while a writer holds BEGIN IMMEDIATE / COMMIT.
            if write:
                conn.execute("PRAGMA synchronous=FULL" if self.durable else "PRAGMA synchronous=OFF")
        except BaseException:
            conn.close()
            raise
        if self.reuse_connection:
            self._shared = conn
        return conn

    def _release(self, conn: sqlite3.Connection) -> None:
        if conn is not self._shared:
            conn.close()

    def close(self) -> None:
        """Close the reused connection of a non-durable store (durable stores hold none open)."""
        if self._shared is not None:
            self._shared.close()
            self._shared = None

    @contextmanager
    def read(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        conn = self._connect(write=write)
        try:
            yield conn
        finally:
            self._release(conn)

    @contextmanager
    def snapshot(self) -> Iterator[sqlite3.Connection]:
        """One consistent read snapshot (deferred BEGIN) across every query in a response."""
        conn = self._connect(write=False)
        started = not conn.in_transaction
        try:
            if started:
                conn.execute("BEGIN")
            yield conn
        finally:
            if started and conn.in_transaction:
                conn.execute("ROLLBACK")
            self._release(conn)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        # Queue this server's writer threads before taking SQLite's cross-process write lock.
        with self._write_lock:
            conn = self._connect(write=True)
            try:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    yield conn
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
                conn.execute("COMMIT")
            finally:
                self._release(conn)

    # ------------------------------------------------------------ history chain

    def chain_append(self, conn: sqlite3.Connection, event_id: str, table: str, row: Dict[str, Any]) -> str:
        """Insert ``row`` into a chained table, linking it to the event's previous chained row."""
        if table not in CHAINED_TABLES:
            raise ValueError(f"{table} is not a chained table")
        head = conn.execute("SELECT seq, last_hash FROM chain_heads WHERE event_id=?", (event_id,)).fetchone()
        seq, prev = (head["seq"] + 1, head["last_hash"]) if head else (1, ZERO_HASH)
        row_hash = hashlib.sha256((prev + canonical_json(row)).encode("utf-8")).hexdigest()
        full = dict(row, chain_seq=seq, prev_hash=prev, row_hash=row_hash)
        cols = ", ".join(full)
        marks = ", ".join("?" for _ in full)
        conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(full.values()))
        conn.execute(
            "INSERT INTO chain_heads (event_id, seq, last_hash) VALUES (?, ?, ?) "
            "ON CONFLICT(event_id) DO UPDATE SET seq=excluded.seq, last_hash=excluded.last_hash",
            (event_id, seq, row_hash))
        return row_hash

    def chain_rows(self, event_id: str, table: str) -> List[Dict[str, Any]]:
        if table not in CHAINED_TABLES:
            raise ValueError(f"{table} is not a chained table")
        with self.read() as conn:
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE event_id=? ORDER BY chain_seq", (event_id,)).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------ events and revisions

    def create_event(self, kind: str, schedule: Schedule, replay_now: Optional[datetime],
                     name: str = "", closures: Sequence[Closure] = (),
                     notice_min: Optional[int] = None, assumed_demand_pct: Optional[int] = None,
                     reason: str = "event created", actor: str = "desk") -> str:
        event_id = "ev_" + secrets.token_hex(6)
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO events (id, kind, name, replay_now, created_at, head, notice_min, assumed_demand_pct) "
                "VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                (event_id, kind, name, replay_now.isoformat() if replay_now else None, utc_now(),
                 notice_min, assumed_demand_pct))
            self.append_revision(conn, event_id, schedule, closures, parent=None, source="create",
                                 reason=reason, actor=actor, idem_key=None, request_digest=None)
        return event_id

    def append_revision(self, conn: sqlite3.Connection, event_id: str, snapshot: Schedule,
                        closures: Sequence[Closure], parent: Optional[int], source: str, reason: str,
                        actor: str, idem_key: Optional[str], request_digest: Optional[str],
                        file_digest: Optional[str] = None, desk_kept: Optional[str] = None) -> Revision:
        number = conn.execute("SELECT head FROM events WHERE id=?", (event_id,)).fetchone()["head"] + 1
        row = {
            "event_id": event_id, "number": number, "parent": parent,
            "snapshot": canonical_json(schedule_to_dict(snapshot)),
            "closures": canonical_json(closures_to_list(closures)),
            "source": source, "reason": reason, "actor": actor, "published_at": utc_now(),
            "idem_key": idem_key, "request_digest": request_digest,
        }
        if file_digest is not None:
            row["file_digest"] = file_digest
        if desk_kept is not None:
            row["desk_kept"] = desk_kept
        self.chain_append(conn, event_id, "revisions", row)
        conn.execute("UPDATE events SET head=? WHERE id=?", (number, event_id))
        self.fault("before_commit")
        return Revision(event_id, number, snapshot, tuple(closures), parent, source, reason, actor,
                        row["published_at"], idem_key, request_digest, file_digest, desk_kept)

    def head(self, event_id: str, conn: Optional[sqlite3.Connection] = None) -> Revision:
        def query(c: sqlite3.Connection) -> Revision:
            row = c.execute(
                "SELECT r.* FROM revisions r JOIN events e ON e.id=r.event_id AND e.head=r.number "
                "WHERE e.id=?", (event_id,)).fetchone()
            if row is None:
                raise UnknownEvent(event_id)
            return _row_to_revision(row)
        if conn is not None:
            return query(conn)
        with self.read() as c:
            return query(c)

    def revisions(self, event_id: str, conn: Optional[sqlite3.Connection] = None) -> List[Revision]:
        with self._rev_lock:
            cached = list(self._rev_cache.get(event_id, []))
        if conn is not None:
            head_row = conn.execute("SELECT head FROM events WHERE id=?", (event_id,)).fetchone()
            if head_row is None:
                raise UnknownEvent(event_id)
            head_num = head_row["head"]
            if len(cached) >= head_num and head_num > 0:
                return cached[:head_num]
            after = cached[-1].number if cached else 0
            rows = conn.execute(
                "SELECT * FROM revisions WHERE event_id=? AND number>? AND number<=? ORDER BY number",
                (event_id, after, head_num)).fetchall()
            revs = cached + [_row_to_revision(r) for r in rows]
            if not revs:
                raise UnknownEvent(event_id)
            return revs
        after = cached[-1].number if cached else 0
        with self.read() as c:
            rows = c.execute("SELECT * FROM revisions WHERE event_id=? AND number>? ORDER BY number",
                             (event_id, after)).fetchall()
            uncommitted = c.in_transaction  # never cache what a rollback could still undo
        revs = cached + [_row_to_revision(r) for r in rows]
        if not revs:
            raise UnknownEvent(event_id)
        if rows and not uncommitted:
            with self._rev_lock:
                if len(self._rev_cache.get(event_id, [])) < len(revs):
                    self._rev_cache[event_id] = revs
        return list(revs)

    def raw_snapshot(self, event_id: str, number: int) -> str:
        with self.read() as conn:
            row = conn.execute("SELECT snapshot FROM revisions WHERE event_id=? AND number=?",
                               (event_id, number)).fetchone()
        return row["snapshot"]

    def find_by_idem_key(self, event_id: str, idem_key: str) -> Optional[Revision]:
        with self.read() as conn:
            row = conn.execute("SELECT * FROM revisions WHERE event_id=? AND idem_key=?",
                               (event_id, idem_key)).fetchone()
        return _row_to_revision(row) if row else None

    def event(self, event_id: str, conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
        def query(c: sqlite3.Connection) -> Dict[str, Any]:
            row = c.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
            if row is None:
                raise UnknownEvent(event_id)
            return dict(row)
        if conn is not None:
            return query(conn)
        with self.read() as c:
            return query(c)

    def list_events(self) -> List[Dict[str, Any]]:
        with self.read() as conn:
            rows = conn.execute("SELECT id, kind, name, replay_now, head, created_at FROM events "
                                "ORDER BY rowid DESC").fetchall()  # newest first, by insertion order
        return [dict(r) for r in rows]

    def set_replay_now(self, event_id: str, when: datetime) -> None:
        with self.transaction() as conn:
            conn.execute("UPDATE events SET replay_now=? WHERE id=?", (when.isoformat(), event_id))

    def advance_replay(self, event_id: str, minutes: int) -> Optional[datetime]:
        """Move a replay clock forward in one transaction (two quick clicks both count). None: real clock."""
        with self.transaction() as conn:
            row = conn.execute("SELECT replay_now FROM events WHERE id=?", (event_id,)).fetchone()
            if row is None:
                raise UnknownEvent(event_id)
            if not row["replay_now"]:
                return None
            when = datetime.fromisoformat(row["replay_now"]) + timedelta(minutes=minutes)
            conn.execute("UPDATE events SET replay_now=? WHERE id=?", (when.isoformat(), event_id))
        return when

    def event_time(self, event_id: str, conn: Optional[sqlite3.Connection] = None) -> datetime:
        """The scenario clock: the replay time if the event has one, else the real time in the event's own offset."""
        replay = self.event(event_id, conn=conn)["replay_now"]
        if replay:
            return datetime.fromisoformat(replay)
        return datetime.now(self.event_tz(event_id, conn=conn)).replace(microsecond=0)

    def event_tz(self, event_id: str, conn: Optional[sqlite3.Connection] = None) -> tzinfo:
        """The event's UTC offset, taken from its talks' times (the laptop's own offset if it has no talks)."""
        for s in self.head(event_id, conn=conn).snapshot.sessions.values():
            if s.start.tzinfo is not None:
                return s.start.tzinfo
        return datetime.now().astimezone().tzinfo or timezone.utc

    # ------------------------------------------------------------ settings

    def get_setting(self, key: str, conn: Optional[sqlite3.Connection] = None) -> Optional[str]:
        def query(c: sqlite3.Connection) -> Optional[str]:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return row["value"] if row else None
        if conn is not None:
            return query(conn)
        with self.read() as c:
            return query(c)

    def set_setting(self, key: str, value: str) -> None:
        with self.transaction() as conn:
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def check_invariants(store: Store, event_id: str) -> List[str]:
    """Structural health checks. An empty list means healthy."""
    problems: List[str] = []
    revs = store.revisions(event_id)
    if not revs:
        return [f"event {event_id} has no revisions"]
    for expected, rev in enumerate(revs, start=1):
        if rev.number != expected:
            problems.append(f"history: revision {rev.number} found where {expected} was expected")
        if expected > 1 and rev.parent is not None and rev.parent >= rev.number:
            problems.append(f"history: revision {rev.number} has parent {rev.parent}")
    head = store.head(event_id)
    if head.number != revs[-1].number:
        problems.append(f"head is {head.number} but the latest revision is {revs[-1].number}")
    # Capacity is a confirmed warning, not a structural fault (Review Focus 5): the desk can accept a
    # shortfall; previews then refuse to plan until it is resolved.
    problems += [f"head invalid: {v.code} {v.subject}: {v.message}"
                 for v in validate(head.snapshot, head.closures) if v.code != "over_capacity"]
    with store.read() as conn:
        orphans = conn.execute(
            "SELECT COUNT(*) FROM receipts r WHERE r.event_id=? AND r.verdict IN ('counted', 'late') "
            "AND NOT EXISTS (SELECT 1 FROM issued_cards i WHERE i.binding_id=r.binding_id "
            "AND i.epoch=r.epoch AND i.serve_seq=r.serve_seq)", (event_id,)).fetchone()[0]
        if orphans:
            problems.append(f"receipts: {orphans} counted or late receipts point to no issued card")
        unknown = conn.execute(
            "SELECT COUNT(*) FROM sheet_events e WHERE e.event_id=? AND e.verdict='recorded' "
            "AND NOT EXISTS (SELECT 1 FROM sheets s WHERE s.event_id=e.event_id AND s.sheet_id=e.sheet_id)",
            (event_id,)).fetchone()[0]
        if unknown:
            problems.append(f"sheets: {unknown} recorded sheet events name no printed sheet")
    return problems


@dataclass(frozen=True)
class ChainBreak:
    table: str
    row_id: int
    reason: str  # hash_mismatch or broken_link


def verify_chain(store: Store, event_id: str) -> Optional[ChainBreak]:
    """Walk the event's history chain in order and name the first row that no longer matches (T01).

    It detects rows edited or deleted behind the store's back. It has no key, so someone with the
    database who rewrites the whole chain from that row on is not detected (THREATS.md).
    """
    rows = []
    with store.read() as conn:
        for table in CHAINED_TABLES:
            for r in conn.execute(f"SELECT * FROM {table} WHERE event_id=?", (event_id,)).fetchall():
                rows.append((r["chain_seq"], table, dict(r)))
        head = conn.execute("SELECT seq, last_hash FROM chain_heads WHERE event_id=?", (event_id,)).fetchone()
    rows.sort(key=lambda item: item[0])
    prev = ZERO_HASH
    for seq, table, row in rows:
        row_id = row.get("id", row.get("number"))
        if row["prev_hash"] != prev:
            return ChainBreak(table, row_id, "broken_link")
        body = {
            k: v for k, v in row.items()
            if k not in ("id", "chain_seq", "prev_hash", "row_hash")
            and not (table == "revisions" and k in ("file_digest", "desk_kept") and v is None)
        }
        if hashlib.sha256((prev + canonical_json(body)).encode("utf-8")).hexdigest() != row["row_hash"]:
            return ChainBreak(table, row_id, "hash_mismatch")
        prev = row["row_hash"]
    if head is not None and (head["last_hash"] != prev or head["seq"] != (rows[-1][0] if rows else 0)):
        return ChainBreak("chain_heads", head["seq"], "broken_link")
    return None
