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
from typing import Optional, Tuple

from wrongdoor.store import Store
from wrongdoor.web import App, ensure_sandbox

DB = Path("/home/pyodide/live/wrongdoor.db")
PORT = 8000  # a virtual port: the app only uses it to name its own host
HOST = f"127.0.0.1:{PORT}"
SAME_ORIGIN = "wrongdoor-live-same-origin"
_app: Optional[App] = None


def _bytes(data: object) -> bytes:
    """JS typed arrays arrive as Pyodide proxies; Python bytes pass through."""
    to_bytes = getattr(data, "to_bytes", None)
    return to_bytes() if callable(to_bytes) else bytes(data or b"")


def start(saved: object, base_path: str) -> str:
    """Open the saved database (or a fresh FOSDEM sandbox) and return the desk key."""
    global _app
    DB.parent.mkdir(parents=True, exist_ok=True)
    for extra in (DB, DB.with_name(DB.name + "-wal"), DB.with_name(DB.name + "-shm")):
        if extra.exists():
            extra.unlink()
    if saved:
        DB.write_bytes(_bytes(saved))
    store = Store.open(DB)
    ensure_sandbox(store)
    _app = App(store, False, base_path=base_path)
    _app.set_port(PORT)
    return _app.operator_key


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
    con = sqlite3.connect(DB)
    try:
        return con.serialize()
    finally:
        con.close()
