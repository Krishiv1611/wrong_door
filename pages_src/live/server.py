"""The live demo's server: the real wrongdoor package, answering inside the visitor's browser (Pyodide).

sw.js loads this file into Pyodide and sends every in-scope request to handle(). Nothing here
changes a rule: requests go through the same App.dispatch the HTTP server uses. The database lives
in Pyodide's in-memory filesystem; sw.js keeps a copy in IndexedDB (snapshot/start) so a restarted
service worker carries on where it was.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Optional, Tuple

from wrongdoor.store import Store
from wrongdoor.web import App, ensure_sandbox

DB = Path("/home/pyodide/live/wrongdoor.db")
PORT = 8000  # a virtual port: the app only uses it to name its own host
HOST = f"127.0.0.1:{PORT}"
SAME_ORIGIN = "wrongdoor-live-same-origin"
_app: Optional[App] = None
_staged: Optional[Tuple[Path, App]] = None
_base_path: str = ""


def _bytes(data: object) -> bytes:
    """JS typed arrays arrive as Pyodide proxies; Python bytes pass through."""
    to_bytes = getattr(data, "to_bytes", None)
    return to_bytes() if callable(to_bytes) else bytes(data or b"")


def _unlink_db(path: Path) -> None:
    for extra in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        if extra.exists():
            extra.unlink()


def stage_start(saved: object, base_path: str) -> str:
    """Open and health-check a candidate database without touching the live _app or DB."""
    global _staged
    discard_staged()
    DB.parent.mkdir(parents=True, exist_ok=True)
    stage_db = DB.with_name(DB.name + ".stage")
    _unlink_db(stage_db)
    raw = _bytes(saved)
    if raw:
        stage_db.write_bytes(raw)
        probe = sqlite3.connect(stage_db)
        try:
            probe.execute("PRAGMA schema_version").fetchone()
        except BaseException:
            probe.close()
            _unlink_db(stage_db)
            raise
        probe.close()
    try:
        store = Store.open(stage_db)
    except BaseException:
        _unlink_db(stage_db)
        raise
    try:
        ensure_sandbox(store)
        app = App(store, False, base_path=base_path)
        app.on_restart = _restart_handled_by_worker
        app.set_port(PORT)
        prefix = base_path.rstrip("/")
        resp = app.dispatch("GET", f"{prefix}/api/health", {"host": HOST}, b"", "127.0.0.1")
        if resp.status != 200:
            raise RuntimeError(f"health check failed ({resp.status})")
    except BaseException:
        store.close()
        _unlink_db(stage_db)
        raise
    _staged = (stage_db, app)
    return app.operator_key


def discard_staged() -> None:
    """Drop any staged candidate without disturbing the live database."""
    global _staged
    if _staged is None:
        return
    stage_db, app = _staged
    _staged = None
    app.store.close()
    _unlink_db(stage_db)


def commit_staged() -> str:
    """Replace the live DB and _app with the validated staged candidate."""
    global _app, _staged, _base_path
    assert _staged is not None, "stage_start() first"
    stage_db, app = _staged
    _staged = None
    _base_path = app.base_path
    old = _app
    if old is not None:
        old.store.close()
    _unlink_db(DB)
    # Copy via backup so WAL state is clean, then reopen at DB path.
    src = sqlite3.connect(stage_db)
    dst = sqlite3.connect(DB)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    app.store.close()
    _unlink_db(stage_db)
    live_store = Store.open(DB)
    live_app = App(live_store, False, base_path=app.base_path)
    live_app.set_port(PORT)
    live_app.on_restart = _restart_handled_by_worker
    _app = live_app
    return live_app.operator_key


def _restart_handled_by_worker() -> None:
    """sw.js answers POST api/restart itself by rebooting Python from saved data; this marks restart available."""


def _snapshot_db(path: Path) -> bytes:
    """Copy the database, including committed WAL data, on Python 3.10 and newer."""
    con = sqlite3.connect(path)
    try:
        serialize = getattr(con, "serialize", None)
        if serialize is not None:
            return serialize()
        with TemporaryDirectory() as tmp:
            backup_path = Path(tmp) / "snapshot.db"
            backup = sqlite3.connect(backup_path)
            try:
                con.backup(backup)
            finally:
                backup.close()
            return backup_path.read_bytes()
    finally:
        con.close()


def staged_snapshot() -> bytes:
    """Serialize the validated staged database before committing it."""
    assert _staged is not None, "stage_start() first"
    stage_db, _ = _staged
    return _snapshot_db(stage_db)


def start(saved: object, base_path: str) -> str:
    """Open the saved database (or a fresh FOSDEM sandbox) and return the desk key."""
    stage_start(saved, base_path)
    return commit_staged()


def restore(saved: object) -> str:
    """Reopen the Python store from committed snapshot bytes and return the desk key."""
    stage_start(saved, _base_path)
    return commit_staged()


def handle(method: str, target: str, headers_json: str, body: object) -> Tuple[int, str, bytes]:
    """Answer one request as the desk computer's own browser would be answered."""
    assert _app is not None, "start() first"
    headers = {k.lower(): v for k, v in json.loads(headers_json).items()}
    headers["host"] = HOST
    if headers.get("origin") == SAME_ORIGIN:  # sw.js marks requests from the demo's own pages
        headers["origin"] = f"http://{HOST}"  # any other origin stays as sent, and the app refuses it
    resp = _app.dispatch(method, target, headers, _bytes(body), "127.0.0.1")
    out = {"Content-Type": resp.content_type, **resp.headers}
    return resp.status, json.dumps(out), resp.body


def snapshot() -> bytes:
    """A consistent copy of the whole database, for IndexedDB."""
    return _snapshot_db(DB)


def compare_rule(slug: str) -> str:
    """Run the same delivery rule twice in disposable stores and restore the normal rule."""
    from tools.demo_rules import compare

    return json.dumps(compare(slug))
