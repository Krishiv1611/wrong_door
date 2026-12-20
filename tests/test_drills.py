"""Crash and restart drills against a real server process (spec E07, E23, E24; Review Focus 4)."""
from __future__ import annotations

import http.client
import json
import os
import random
import re
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from tools.audit_db import readonly_uri

ROOT = Path(__file__).resolve().parent.parent
A, B = "UD2.120", "UD2.218A"
KILL_FAULTS = ("before_commit", "after_commit_before_response", "mid_receipt", "mid_sheet_event")
R01_BODY = {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
            "demands": {}}


def _has_saved_port(data_dir: Path) -> bool:
    db = data_dir / "wrongdoor.db"
    if not db.exists():
        return False
    conn = sqlite3.connect(readonly_uri(db), uri=True)
    try:
        row = conn.execute("SELECT value FROM settings WHERE key='port'").fetchone()
        return bool(row and row[0] and int(row[0]) > 0)
    except (sqlite3.OperationalError, ValueError):
        return False
    finally:
        conn.close()


class Server:
    """``python -m wrongdoor`` in a subprocess, on a data directory that survives restarts."""

    def __init__(self, data_dir: Path, port: Optional[int] = None, fault: Optional[str] = None,
                 supervised: bool = False):
        self.supervised = supervised
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        env.pop("WRONGDOOR_FAULT", None)
        if fault:
            env["WRONGDOOR_FAULT"] = fault
        self.stderr_path = data_dir / f"stderr-{time.monotonic_ns()}.log"
        data_dir.mkdir(parents=True, exist_ok=True)
        args = [sys.executable, "-m", "wrongdoor", "--data-dir", str(data_dir)]
        args.append("--supervised" if supervised else "--no-supervisor")
        self.base = os.environ.get("WRONGDOOR_BASE_PATH", "").rstrip("/")  # B1: run any suite under a prefix
        if self.base:
            args += ["--base-path", self.base]
        if port is not None:
            args += ["--port", str(port)]
        elif not _has_saved_port(data_dir):
            args += ["--port", "0"]
        self._err = open(self.stderr_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(args, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=self._err,
                                     text=True, encoding="utf-8",
                                     start_new_session=supervised and sys.platform != "win32")
        line = self.proc.stdout.readline()
        m = re.search(r"http://127\.0\.0\.1:(\d+)" + re.escape(self.base) + r"/desk#k=(\S+)", line)
        if not m:
            err = self.stderr()
            self.stop()
            raise RuntimeError(f"server did not start: {line!r} {err}")
        self.port, self.key = int(m.group(1)), m.group(2)
        self.wait_healthy()

    def wait_healthy(self, timeout: float = 15.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                err = self.stderr()
                self.stop()
                raise RuntimeError(f"server exited during startup: {err}")
            try:
                if self.call("GET", "/api/health")[0] == 200:
                    return
            except OSError:
                pass
            time.sleep(0.05)
        err = self.stderr()
        self.stop()
        raise RuntimeError(f"server never became healthy within {timeout:.0f}s: {err}")

    def call(self, method: str, path: str, body: Any = None, headers: Optional[Dict[str, str]] = None,
             operator: bool = False) -> Tuple[int, Any]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
        if operator:
            hdrs.update({"X-Operator-Key": self.key, "Origin": f"http://127.0.0.1:{self.port}"})
        hdrs.update(headers or {})
        conn.request(method, self.base + path, json.dumps(body) if body is not None else None, hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        return resp.status, (json.loads(raw) if raw and raw[:1] in b"{[" else raw)

    def died(self, timeout: float = 10.0) -> bool:
        try:
            self.proc.wait(timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            return False

    def stderr(self) -> str:
        if not self._err.closed:
            self._err.flush()
        return self.stderr_path.read_text(encoding="utf-8", errors="replace") if self.stderr_path.exists() else ""

    def stop(self) -> None:
        if self.proc.poll() is None:
            if self.supervised and sys.platform == "win32":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True, timeout=10)
            elif self.supervised:
                os.killpg(self.proc.pid, signal.SIGTERM)
            else:
                self.proc.kill()
            self.proc.wait(timeout=10)
        if not self.proc.stdout.closed:
            self.proc.stdout.close()
        if not self._err.closed:
            self._err.close()


def event_id(srv: Server) -> str:
    return srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]


def preview_r01(srv: Server, ev: str) -> str:
    return srv.call("POST", f"/api/events/{ev}/preview", R01_BODY, operator=True)[1]["id"]


def report_all(srv: Server, ev: str, doors: Dict[str, Dict[str, str]]) -> Dict[str, Any]:
    out = {}
    for door, pair in doors.items():
        q = f"binding={pair['binding']}&token={pair['token']}"
        _, card = srv.call("GET", f"/api/doors/{ev}/{door}/card?{q}")
        body = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
        body["binding"] = pair["binding"]
        out[door] = srv.call("POST", f"/api/doors/{ev}/{door}/receipt", body,
                             headers={"X-Door-Token": pair["token"]})[0]
    return out


def screens(srv: Server, ev: str) -> Dict[str, str]:
    state = srv.call("GET", f"/api/events/{ev}/state", operator=True)[1]
    return {d["door"]: d["screen"]["kind"] for d in state["doors"]}


def db_facts(data_dir: Path, ev: str) -> Dict[str, Any]:
    sys.path.insert(0, str(ROOT))
    from wrongdoor.store import Store, check_invariants

    store = Store.open(data_dir / "wrongdoor.db")
    with store.read() as conn:
        dupes = conn.execute("SELECT COUNT(*) FROM (SELECT idem_key FROM revisions WHERE event_id=? AND idem_key "
                             "IS NOT NULL GROUP BY idem_key HAVING COUNT(*) > 1)", (ev,)).fetchone()[0]
    return {"head": store.head(ev).number, "problems": check_invariants(store, ev), "dupes": dupes}


class Drills(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.stop()
        self.tmp.cleanup()

    def start(self, **kw) -> Server:
        srv = Server(self.data, **kw)
        self.servers.append(srv)
        return srv

    def test_E07_before_commit(self):
        first = self.start()
        ev, port = event_id(first), first.port
        first.stop()
        crashing = self.start(fault="before_commit")
        pid = preview_r01(crashing, ev)
        with self.assertRaises(OSError):
            crashing.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "k1"}, operator=True)
        self.assertTrue(crashing.died())
        again = self.start()
        self.assertEqual(again.port, port)
        self.assertEqual(again.call("GET", f"/api/events/{ev}/state", operator=True)[1]["head"], 1)

    def test_E07_after_commit(self):
        crashing = Server(self.data, fault="after_commit_before_response")
        self.servers.append(crashing)
        ev = event_id(crashing)
        pid = preview_r01(crashing, ev)
        with self.assertRaises(OSError):
            crashing.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "k1"}, operator=True)
        self.assertTrue(crashing.died())
        again = self.start()
        status, res = again.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "k1"},
                                 operator=True)
        self.assertEqual((status, res["kind"], res["revision"]), (200, "duplicate", 2))
        # Independent SQLite check (no wrongdoor imports): k1 appears exactly once at revision 2.
        import sqlite3
        con = sqlite3.connect(str(self.data / "wrongdoor.db"))
        try:
            rows = con.execute(
                "SELECT number, idem_key FROM revisions WHERE event_id=? AND idem_key='k1'", (ev,)
            ).fetchall()
        finally:
            con.close()
        self.assertEqual(rows, [(2, "k1")])
        # Recovery stays open while one affected door lacks a fresh report, and closes once all return.
        doors = {d["door"]: d for d in again.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        self.assertFalse(again.call("GET", f"/api/events/{ev}/state", operator=True)[1]["closed"])
        all_but_one = {k: v for k, v in list(doors.items())[:-1]}
        report_all(again, ev, all_but_one)
        self.assertFalse(again.call("GET", f"/api/events/{ev}/state", operator=True)[1]["closed"])
        report_all(again, ev, doors)
        self.assertTrue(again.call("GET", f"/api/events/{ev}/state", operator=True)[1]["closed"])

    def test_E07_mid_receipt(self):
        first = self.start()
        ev, port = event_id(first), first.port
        doors = {d["door"]: d for d in first.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        self.assertTrue(set(report_all(first, ev, doors).values()).issubset({200, 204}))
        self.assertEqual(set(screens(first, ev).values()), {"current"})
        first.stop()
        crashing = self.start(fault="mid_receipt")
        with self.assertRaises(OSError):
            report_all(crashing, ev, doors)
        self.assertTrue(crashing.died())
        again = self.start()
        self.assertEqual(again.port, port)
        self.assertEqual(set(screens(again, ev).values()), {"unknown_since_restart"})
        report_all(again, ev, doors)
        self.assertEqual(set(screens(again, ev).values()), {"current"})
        self.assertEqual(db_facts(self.data, ev)["problems"], [])

    def test_unicode_data_dir(self):
        self.data = Path(self.tmp.name) / "Kŕish dir" / "data"
        srv = self.start()
        ev = event_id(srv)
        pid = preview_r01(srv, ev)
        self.assertEqual(srv.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "u"},
                                  operator=True)[0], 200)
        srv.stop()
        again = self.start()
        self.assertEqual(again.call("GET", f"/api/events/{ev}/state", operator=True)[1]["head"], 2)

    def test_E23_write_fails_http(self):
        srv = self.start(fault="write_fails")
        ev = event_id(srv)
        pid = preview_r01(srv, ev)
        status, res = srv.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "w"},
                               operator=True)
        self.assertEqual(status, 503)
        self.assertIn("Nothing was published", res["reason"])
        status, state = srv.call("GET", f"/api/events/{ev}/state", operator=True)
        self.assertEqual((status, state["head"]), (200, 1))
        lines = [ln for ln in srv.stderr().splitlines() if "disk is full" in ln]
        self.assertEqual(len(lines), 1, srv.stderr())

    def test_E24_random_kills(self):
        seeds = range(50) if os.environ.get("WRONGDOOR_FULL") == "1" else range(3)
        results = [run_kill_drill(seed, Path(self.tmp.name) / f"seed-{seed}") for seed in seeds]
        ok = [r for r in results if r.head_ok and r.partial_writes == 0 and r.duplicate_revisions == 0 and r.same_port]
        print(f"\nE24: {len(ok)}/{len(results)} recovered")
        self.assertEqual(len(ok), len(results), [r for r in results if r not in ok])

    def test_verify_servers_avoid_an_open_desk(self):
        blocker: Optional[socket.socket] = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            blocker.bind(("127.0.0.1", 8765))
            blocker.listen(1)
        except OSError:
            blocker.close()
            blocker = None  # an open desk is already holding 8765
        try:
            s1 = Server(Path(self.tmp.name) / "fresh-1")
            self.servers.append(s1)
            s2 = Server(Path(self.tmp.name) / "fresh-2")
            self.servers.append(s2)
            self.assertNotEqual(s1.port, 8765)
            self.assertNotEqual(s2.port, 8765)
            self.assertNotEqual(s1.port, s2.port)
            self.assertGreater(s1.port, 0)
            self.assertGreater(s2.port, 0)
        finally:
            if blocker is not None:
                blocker.close()

    def test_restart_keeps_its_port(self):
        first = self.start()
        ev, port = event_id(first), first.port
        self.assertGreater(port, 0)
        first.stop()
        again = self.start()
        self.assertEqual(again.port, port)
        self.assertEqual(event_id(again), ev)


@dataclass(frozen=True)
class KillResult:
    seed: int
    fault: str
    head_ok: bool
    partial_writes: int
    duplicate_revisions: int
    same_port: bool


def run_kill_drill(seed: int, data_dir: Path) -> KillResult:
    """Pick a fault point with random.Random(seed), crash there, restart, and check what survived."""
    rng = random.Random(seed)
    fault = rng.choice(KILL_FAULTS)
    first = Server(data_dir)
    ev, port = event_id(first), first.port
    doors = {d["door"]: d for d in first.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
    pid = preview_r01(first, ev)
    _, sheet = first.call("POST", f"/api/events/{ev}/sheets", {"door": B}, operator=True)
    first.stop()
    crashing = Server(data_dir, fault=fault)
    try:
        if fault in ("before_commit", "after_commit_before_response"):
            crashing.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "k"}, operator=True)
        elif fault == "mid_receipt":
            report_all(crashing, ev, doors)
        else:
            crashing.call("POST", f"/api/events/{ev}/sheets/{sheet['sheet_id']}/events",
                          {"action": "posted", "reason": "drill", "idem_key": "s"}, operator=True)
    except OSError:
        pass
    crashed = crashing.died()
    crashing.stop()
    again = Server(data_dir)
    try:
        same_port = again.port == port and crashed
        again.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "k"}, operator=True)
        facts = db_facts(data_dir, ev)
    finally:
        again.stop()
    return KillResult(seed, fault, facts["head"] == 2 and not facts["problems"], len(facts["problems"]),
                      facts["dupes"], same_port)


class DurableDrillTests(unittest.TestCase):
    """D4: drill milestones persist, never revert, require proper ordering, and exclude history/live."""

    A_BODY = {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00",
                            "end": "2025-02-01T11:00:00+01:00"}]}
    B_BODY = {"closures": [{"room": B, "start": "2025-02-01T10:30:00+01:00",
                            "end": "2025-02-01T11:00:00+01:00"}],
              "reopen": [A]}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.stop()
        self.tmp.cleanup()

    def start(self) -> Server:
        srv = Server(self.data)
        self.servers.append(srv)
        return srv

    def _run_to_sheet(self, srv: Server, ev: str, doors: Dict[str, Dict[str, str]]) -> Tuple[str, str]:
        report_all(srv, ev, doors)
        pid = srv.call("POST", f"/api/events/{ev}/preview", self.A_BODY, operator=True)[1]["id"]
        st, _ = srv.call("POST", f"/api/events/{ev}/wall/{B}/pause", {}, operator=True)
        self.assertEqual(st, 200)
        srv.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "r2"}, operator=True)
        report_all(srv, ev, {k: v for k, v in doors.items() if k != B})
        sheet_id = srv.call("POST", f"/api/events/{ev}/sheets", {"door": B}, operator=True)[1]["sheet_id"]
        pid2 = srv.call("POST", f"/api/events/{ev}/preview", self.B_BODY, operator=True)[1]["id"]
        srv.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid2, "idem_key": "r3"}, operator=True)
        report_all(srv, ev, {k: v for k, v in doors.items() if k != B})
        from wrongdoor.store import Store
        store = Store.open(self.data / "wrongdoor.db")
        with store.read() as conn:
            code = conn.execute("SELECT check_code FROM sheets WHERE event_id=? AND sheet_id=?",
                                (ev, sheet_id)).fetchone()[0]
        return sheet_id, code

    def test_drill_stays_done_after_resume_and_restart(self):
        srv = self.start()
        ev = event_id(srv)
        doors = {d["door"]: d for d in srv.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        sheet_id, code = self._run_to_sheet(srv, ev, doors)
        vol_url = srv.call("POST", f"/api/events/{ev}/volunteer-link", {}, operator=True)[1]["url"]
        vtok = vol_url.split("token=")[1]
        # Post old sheet BEFORE resume
        st, posted = srv.call("POST", f"/api/vol/{ev}/sheet",
                              {"sheet_id": sheet_id, "code": code, "action": "posted", "actor": "Sam",
                               "idem_key": "p1"},
                              headers={"X-Volunteer-Token": vtok})
        self.assertEqual(st, 200)
        # Resume B and report
        st, _ = srv.call("POST", f"/api/events/{ev}/wall/{B}/resume", {}, operator=True)
        self.assertEqual(st, 200)
        report_all(srv, ev, doors)
        # Remove old sheet
        st, _ = srv.call("POST", f"/api/vol/{ev}/sheet",
                         {"sheet_id": sheet_id, "code": code, "action": "removed", "actor": "Sam",
                          "idem_key": "r1", "expected_version": posted["version"]},
                         headers={"X-Volunteer-Token": vtok})
        self.assertEqual(st, 200)
        # Poll twice after done
        report_all(srv, ev, doors)
        report_all(srv, ev, doors)
        st, drill = srv.call("GET", f"/api/events/{ev}/drill", operator=True)
        self.assertEqual(st, 200)
        self.assertTrue(drill["done"], drill)
        self.assertTrue(all(s["ok"] for s in drill["steps"]), drill["steps"])
        # Restart: milestones remain done even though fresh receipts are needed for health
        srv.stop()
        again = self.start()
        st2, drill2 = again.call("GET", f"/api/events/{ev}/drill", operator=True)
        self.assertEqual(st2, 200)
        self.assertTrue(drill2["done"], drill2)
        self.assertTrue(all(s["ok"] for s in drill2["steps"]), drill2["steps"])

    def test_history_event_has_no_drill(self):
        srv = self.start()
        events = srv.call("GET", "/api/events", operator=True)[1]["events"]
        hist = next(e["id"] for e in events if e["kind"] == "historical-real")
        st, drill = srv.call("GET", f"/api/events/{hist}/drill", operator=True)
        self.assertEqual(st, 200)
        self.assertEqual(drill["steps"], [])
        self.assertFalse(drill.get("eligible", False))

    def test_out_of_order_post_after_resume_is_not_counted(self):
        srv = self.start()
        ev = event_id(srv)
        doors = {d["door"]: d for d in srv.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        sheet_id, code = self._run_to_sheet(srv, ev, doors)
        vol_url = srv.call("POST", f"/api/events/{ev}/volunteer-link", {}, operator=True)[1]["url"]
        vtok = vol_url.split("token=")[1]
        # Resume FIRST, then post old sheet out of order
        srv.call("POST", f"/api/events/{ev}/wall/{B}/resume", {}, operator=True)
        report_all(srv, ev, doors)
        srv.call("POST", f"/api/vol/{ev}/sheet",
                 {"sheet_id": sheet_id, "code": code, "action": "posted", "actor": "Sam", "idem_key": "p-late"},
                 headers={"X-Volunteer-Token": vtok})
        st, drill = srv.call("GET", f"/api/events/{ev}/drill", operator=True)
        self.assertEqual(st, 200)
        by_key = {s["key"]: s for s in drill["steps"]}
        self.assertFalse(by_key["post_old_sheet"]["ok"], drill["steps"])
        self.assertFalse(drill["done"])

    def test_restart_with_stale_sheet_up(self):
        srv = self.start()
        ev = event_id(srv)
        doors = {d["door"]: d for d in srv.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        sheet_id, code = self._run_to_sheet(srv, ev, doors)
        vol_url = srv.call("POST", f"/api/events/{ev}/volunteer-link", {}, operator=True)[1]["url"]
        vtok = vol_url.split("token=")[1]
        st, posted = srv.call("POST", f"/api/vol/{ev}/sheet",
                              {"sheet_id": sheet_id, "code": code, "action": "posted", "actor": "Sam",
                               "idem_key": "p1"},
                              headers={"X-Volunteer-Token": vtok})
        self.assertEqual(st, 200)
        srv.stop()
        again = self.start()
        state = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        self.assertIn("restart", state)
        r = state["restart"]
        self.assertEqual(r["kept"]["updates"], 3)
        self.assertIn(sheet_id, r["kept"]["sheets_up"])
        self.assertIn(sheet_id, r["kept"]["stale_sheets"])
        self.assertGreater(r["kept"]["history_rows"], 0)
        self.assertIn(B, r["needs_fresh_report"])
        self.assertFalse(state["closed"])
        by_door = {d["door"]: d["screen"]["kind"] for d in state["doors"]}
        self.assertEqual(by_door["UA2.220"], "unknown_since_restart")
        # Reconnecting screens alone cannot close while stale sheet remains
        report_all(again, ev, doors)
        state2 = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        self.assertFalse(state2["closed"])
        # Removing old sheet with its code closes
        st, _ = again.call("POST", f"/api/vol/{ev}/sheet",
                           {"sheet_id": sheet_id, "code": code, "action": "removed", "actor": "Sam",
                            "idem_key": "r1", "expected_version": posted["version"]},
                           headers={"X-Volunteer-Token": vtok})
        self.assertEqual(st, 200)
        report_all(again, ev, doors)
        state3 = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        self.assertTrue(state3["closed"])

    def test_resume_without_fresh_receipt_does_not_complete_drill(self):
        """V3 S3: clicking resume + removing paper without a fresh B receipt must keep drill done=false."""
        srv = self.start()
        ev = event_id(srv)
        doors = {d["door"]: d for d in srv.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        sheet_id, code = self._run_to_sheet(srv, ev, doors)
        vol_url = srv.call("POST", f"/api/events/{ev}/volunteer-link", {}, operator=True)[1]["url"]
        vtok = vol_url.split("token=")[1]
        st, posted = srv.call("POST", f"/api/vol/{ev}/sheet",
                              {"sheet_id": sheet_id, "code": code, "action": "posted", "actor": "Sam",
                               "idem_key": "p-s3"},
                              headers={"X-Volunteer-Token": vtok})
        self.assertEqual(st, 200)
        # Resume requested, NO fresh receipt sent for UD2.218A.
        srv.call("POST", f"/api/events/{ev}/wall/{B}/resume", {}, operator=True)
        rem = {"sheet_id": sheet_id, "code": code, "action": "removed", "actor": "Sam", "idem_key": "r-s3"}
        if "version" in posted:
            rem["expected_version"] = posted["version"]
        st, _ = srv.call("POST", f"/api/vol/{ev}/sheet", rem, headers={"X-Volunteer-Token": vtok})
        self.assertEqual(st, 200)
        st, drill = srv.call("GET", f"/api/events/{ev}/drill", operator=True)
        self.assertEqual(st, 200)
        self.assertFalse(drill["health"]["closed"])
        self.assertFalse(drill["done"], drill)
        # Now send the fresh receipt for B -> drill completes only after actual closure.
        report_all(srv, ev, doors)
        st, drill2 = srv.call("GET", f"/api/events/{ev}/drill", operator=True)
        self.assertEqual(st, 200)
        self.assertTrue(drill2["health"]["closed"])
        self.assertTrue(drill2["done"], drill2)

    def test_overlap_publish_and_sheet_lost_reply_reconciles_after_restart(self):
        """V3 S8: simultaneous publish (after_commit kill) + posted sheet reconcile exactly once after restart."""
        import threading

        first = self.start()
        ev = event_id(first)
        doors = {d["door"]: d for d in first.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        vol_url = first.call("POST", f"/api/events/{ev}/volunteer-link", {}, operator=True)[1]["url"]
        vtok = vol_url.split("token=")[1]
        pid = preview_r01(first, ev)
        # Issue a rev-1 sheet before closing A.
        _, s1 = first.call("POST", f"/api/events/{ev}/sheets", {"door": B}, operator=True)
        _, page = first.call("GET", s1["url"], operator=True)
        code = page.decode("utf-8").split('class="sheet-code">')[1].split("<")[0]
        first.stop()

        crashing = Server(self.data, fault="after_commit_before_response")
        self.servers.append(crashing)
        sheet_done = []

        def post_sheet():
            try:
                sheet_done.append(crashing.call(
                    "POST", f"/api/vol/{ev}/sheet",
                    {"sheet_id": s1["sheet_id"], "code": code, "action": "posted", "actor": "Sam",
                     "idem_key": "ov-p1", "expected_version": 0},
                    headers={"X-Volunteer-Token": vtok}))
            except OSError:
                sheet_done.append(("oserror", None))

        t = threading.Thread(target=post_sheet)
        t.start()
        with self.assertRaises(OSError):
            crashing.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "ov-pub"},
                          operator=True)
        t.join(timeout=10)
        self.assertTrue(crashing.died())

        again = self.start()
        # Retry publish with same key -> duplicate rev 2 (never duplicated!).
        st, pub = again.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "ov-pub"},
                             operator=True)
        self.assertEqual((st, pub["kind"], pub["revision"]), (200, "duplicate", 2))
        # Retry sheet posting with same key + original expected_version=0 -> recorded or duplicate, never twice.
        st_sh, sh = again.call(
            "POST", f"/api/vol/{ev}/sheet",
            {"sheet_id": s1["sheet_id"], "code": code, "action": "posted", "actor": "Sam",
             "idem_key": "ov-p1", "expected_version": 0},
            headers={"X-Volunteer-Token": vtok})
        self.assertEqual(st_sh, 200)
        self.assertIn(sh["verdict"], ("recorded", "duplicate"))
        # Stale rev-1 sheet persists after restart and blocks closure even if every screen reports update 2.
        report_all(again, ev, doors)
        state = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        self.assertFalse(state["closed"])
        facts = db_facts(self.data, ev)
        self.assertEqual((facts["head"], facts["problems"], facts["dupes"]), (2, [], 0))

    def test_alt_venue_aba_without_fosdem_room_ids(self):
        """V3: alternative editable fixture works end-to-end without UD2.120 or UD2.218A."""
        srv = self.start()
        st, alt = srv.call("POST", "/api/drill/alt", {}, operator=True)
        self.assertEqual(st, 200)
        ev = alt["event_id"]
        # First try moving Keynote directly onto occupied HALL-2 -> refused (overlap).
        bad = srv.call("POST", f"/api/events/{ev}/preview",
                       {"changes": [{"kind": "move", "guid": "alt-keynote", "to_room": "HALL-2"}]}, operator=True)[1]
        self.assertEqual(bad["outcome"]["kind"], "impossible", bad)
        self.assertTrue(any("overlap" in line for line in bad["outcome"]["explanation"]), bad)
        # Swap Keynote (HALL-1) and Storage (HALL-2) in rev 2; preview leaves zero redirects on HALL-2.
        c2 = {"changes": [{"kind": "swap", "guid": "alt-keynote", "swap_with": "alt-storage"}]}
        p2 = srv.call("POST", f"/api/events/{ev}/preview", c2, operator=True)[1]
        pv_b = srv.call("GET", f"/api/doors/{ev}/HALL-2/preview", operator=True)[1]["card"]
        self.assertEqual(pv_b["redirects"], [])
        st2, r2 = srv.call("POST", f"/api/events/{ev}/publish", {"preview_id": p2["id"], "idem_key": "a2"},
                           operator=True)
        self.assertEqual((st2, r2["revision"]), (200, 2))
        # Swap back in rev 3 -> HALL-2 must still redirect Keynote back to HALL-1!
        c3 = {"changes": [{"kind": "swap", "guid": "alt-keynote", "swap_with": "alt-storage"}]}
        p3 = srv.call("POST", f"/api/events/{ev}/preview", c3, operator=True)[1]
        st3, r3 = srv.call("POST", f"/api/events/{ev}/publish", {"preview_id": p3["id"], "idem_key": "a3"},
                           operator=True)
        self.assertEqual((st3, r3["revision"]), (200, 3))
        b_card = srv.call("GET", f"/api/doors/{ev}/HALL-2/preview", operator=True)[1]["card"]
        self.assertTrue(any(r["guid"] == "alt-keynote" and r["to_room"] == "HALL-1" for r in b_card["redirects"]),
                        b_card)


if __name__ == "__main__":
    unittest.main()
