"""B1: real supervisor process restart replaces the simulated power cut."""
from __future__ import annotations

import http.client
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=10)
    else:
        os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def _child_pids(parent_pid: int) -> list[int]:
    if sys.platform == "win32":
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"Get-CimInstance Win32_Process -Filter 'ParentProcessId={parent_pid}' "
             "| Select-Object -ExpandProperty ProcessId"],
            capture_output=True, text=True, timeout=15,
        ).stdout
        return [int(x) for x in out.split() if x.isdigit()]
    out = subprocess.run(["pgrep", "-P", str(parent_pid)], capture_output=True, text=True, timeout=10).stdout
    return [int(x) for x in out.split() if x.isdigit()]


def _http_json(port: int, method: str, path: str, body: dict | None = None,
               key: str | None = None, extra_headers: dict[str, str] | None = None) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    hdrs = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"}
    if key:
        hdrs["X-Operator-Key"] = key
        hdrs["Origin"] = f"http://127.0.0.1:{port}"
    if extra_headers:
        hdrs.update(extra_headers)
    conn.request(method, path, json.dumps(body) if body is not None else None, hdrs)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    return resp.status, json.loads(raw) if raw else {}


class SupervisorTests(unittest.TestCase):
    def test_supervisor_restarts_child_on_75_and_stops_on_0(self):
        from wrongdoor import supervisor

        with tempfile.TemporaryDirectory() as tmp:
            count_file = Path(tmp) / "count.txt"
            script = (
                "from pathlib import Path; import sys; "
                f"p = Path({str(count_file)!r}); "
                "n = int(p.read_text()) if p.exists() else 0; "
                "n += 1; p.write_text(str(n)); "
                "print(f'boot {n}', flush=True); "
                f"raise SystemExit({supervisor.RESTART_EXIT} if n == 1 else 0)"
            )
            self.assertEqual(supervisor.run_cmd([sys.executable, "-c", script]), 0)
            self.assertEqual(count_file.read_text(), "2")

    def test_real_restart_keeps_state(self):
        """Review Focus 3: POST /api/restart exits 75, supervisor respawns on same port, state survives."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            data = Path(tmp) / "data"
            data.mkdir()
            kw = {"start_new_session": True} if sys.platform != "win32" else {}
            proc = subprocess.Popen(
                [sys.executable, "-m", "wrongdoor", "--supervised", "--data-dir", str(data), "--port", "0"],
                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", **kw,
            )
            try:
                line = proc.stdout.readline()
                m = re.search(r"http://127\.0\.0\.1:(\d+)/desk#k=(\S+)", line)
                self.assertIsNotNone(m, f"unexpected startup line: {line!r}")
                port, key = int(m.group(1)), m.group(2)
                # Wait for health and resolve sandbox event.
                deadline = time.monotonic() + 15.0
                while time.monotonic() < deadline:
                    try:
                        if _http_json(port, "GET", "/api/health")[0] == 200:
                            break
                    except OSError:
                        time.sleep(0.05)
                before_pids = set(_child_pids(proc.pid))
                self.assertTrue(before_pids, "expected supervised child process")
                events = _http_json(port, "GET", "/api/events", key=key)[1]["events"]
                ev = next(e["id"] for e in events if e["kind"] == "simulated-incident")
                # Report UD2.218A so restart invalidates a real prior receipt.
                wall = _http_json(port, "POST", f"/api/events/{ev}/wall", {}, key=key)[1]
                bind = next(d for d in wall["doors"] if d["door"] == "UD2.218A")
                card = _http_json(port, "GET",
                                  f"/api/doors/{ev}/UD2.218A/card?binding={bind['binding']}&token={bind['token']}")[1]
                st, rc = _http_json(port, "POST", f"/api/doors/{ev}/UD2.218A/receipt", {
                    "binding": bind["binding"], "epoch": card["epoch"],
                    "serve_seq": card["serve_seq"], "door_rev": card["door_rev"], "fingerprint": card["fingerprint"],
                }, extra_headers={"X-Door-Token": bind["token"]})
                self.assertEqual((st, rc["verdict"]), (200, "counted"))
                # Publish update 2.
                prev = _http_json(port, "POST", f"/api/events/{ev}/preview", {
                    "closures": [{"room": "UD2.120", "start": "2025-02-01T10:30:00+01:00",
                                  "end": "2025-02-01T11:00:00+01:00"}],
                    "demands": {},
                }, key=key)[1]
                pub = _http_json(port, "POST", f"/api/events/{ev}/publish",
                                 {"preview_id": prev["id"], "idem_key": "b1-r2"}, key=key)
                self.assertEqual((pub[0], pub[1]["revision"]), (200, 2))
                # Trigger real restart.
                rst = _http_json(port, "POST", "/api/restart", {}, key=key)
                self.assertEqual(rst, (202, {"restarting": True}))
                # Wait for a new child PID on the same port.
                deadline = time.monotonic() + 20.0
                after_pids: set[int] = set()
                while time.monotonic() < deadline:
                    try:
                        if _http_json(port, "GET", "/api/health")[0] == 200:
                            cur = set(_child_pids(proc.pid))
                            if cur and cur.isdisjoint(before_pids):
                                after_pids = cur
                                break
                    except OSError:
                        pass
                    time.sleep(0.1)
                self.assertTrue(after_pids, f"child did not restart; before={before_pids}")
                state = _http_json(port, "GET", f"/api/events/{ev}/state", key=key)[1]
                self.assertEqual(state["head"], 2)
                self.assertIsNotNone(state["restart"])
                door_b = next(d for d in state["doors"] if d["door"] == "UD2.218A")
                self.assertEqual(door_b["screen"]["kind"], "unknown_since_restart")
            finally:
                _kill_tree(proc)
                if proc.stdout:
                    proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()

    def test_no_simulated_power_cut_remains(self):
        hits = []
        for root_name in ("wrongdoor", "pages_src"):
            for path in sorted((ROOT / root_name).rglob("*")):
                if path.is_file() and path.suffix in (".py", ".js", ".html", ".css"):
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    for needle in ("simulate_power_cut", "Simulate a power cut"):
                        if needle in text:
                            hits.append(f"{path.relative_to(ROOT)}: {needle}")
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
