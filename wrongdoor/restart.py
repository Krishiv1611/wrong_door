"""Request and observe a supervised Wrong Door process restart on loopback."""
from __future__ import annotations

import http.client
import json
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from wrongdoor.web import normalize_base_path


def restart(data: Path, port: int | None, base_path: str) -> int:
    uri = (data / "wrongdoor.db").resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            settings = dict(connection.execute("SELECT key, value FROM settings WHERE key IN ('port','operator_key')"))
        if port is None:
            port = int(settings["port"])
        if not 1 <= port <= 65535:
            raise ValueError("port must be between 1 and 65535")
        key = settings["operator_key"]
        path = normalize_base_path(base_path) + "/api/restart"
    except (sqlite3.Error, KeyError, ValueError) as exc:
        print(f"Could not read the running desk's connection settings: {exc}", file=sys.stderr)
        return 2

    try:
        status, before = _request(port, path, key, "GET")
        if status != 200:
            print(before.get("error", f"Restart status returned HTTP {status}."), file=sys.stderr)
            return 1
        pid = before.get("pid")
        if type(pid) is not int or pid <= 0:
            print("The supervisor did not return a server PID.", file=sys.stderr)
            return 1
        status, accepted = _request(port, path, key, "POST")
        if status != 202:
            print(accepted.get("error", f"Restart request returned HTTP {status}."), file=sys.stderr)
            return 1
    except (OSError, http.client.HTTPException, ValueError) as exc:
        print(f"Could not reach the desk: {exc}", file=sys.stderr)
        return 1

    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            status, after = _request(port, path, key, "GET")
            replacement = after.get("pid")
            if status == 200 and type(replacement) is int and replacement > 0 and replacement != pid:
                print(f"Restarted Wrong Door: PID {pid} -> {replacement}")
                return 0
        except (OSError, http.client.HTTPException, ValueError):
            pass
        time.sleep(0.05)
    print(f"Restart requested for PID {pid}, but no replacement answered.", file=sys.stderr)
    return 1


def _request(port, path, key, method):
    origin = f"http://127.0.0.1:{port}"
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    with closing(connection):
        connection.request(method, path, "{}" if method == "POST" else None,
                           {"Origin": origin, "X-Operator-Key": key, "Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
