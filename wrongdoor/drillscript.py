"""Deterministic E17 drill over real HTTP (no test imports; usable from ``python -m wrongdoor drill``)."""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, TextIO, Tuple

A, B, C, D = "UD2.120", "UD2.218A", "UB5.132", "UA2.220"
GO = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
SPEGEL = "d7a77218-472c-5728-9fb6-a94cfa31c603"
R01_BODY = {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
            "demands": {}}
REV3_BODY = {"closures": [{"room": B, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
             "reopen": [A]}


class _Server:
    def __init__(self, data_dir: Path, port: Optional[int] = None, fault: Optional[str] = None):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        env.pop("WRONGDOOR_FAULT", None)
        if fault:
            env["WRONGDOOR_FAULT"] = fault
        data_dir.mkdir(parents=True, exist_ok=True)
        self.stderr_path = data_dir / f"drill-stderr-{time.monotonic_ns()}.log"
        args = [sys.executable, "-m", "wrongdoor", "--data-dir", str(data_dir)]
        if port is not None:
            args += ["--port", str(port)]
        self._err = open(self.stderr_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=self._err,
                                     text=True, encoding="utf-8")
        line = self.proc.stdout.readline()
        m = re.search(r"http://127\.0\.0\.1:(\d+)/desk#k=(\S+)", line)
        if not m:
            err = self.stderr()
            self.stop()
            raise RuntimeError(f"server did not start: {line!r} {err}")
        self.port, self.key = int(m.group(1)), m.group(2)
        self._wait_healthy()

    def _wait_healthy(self, timeout: float = 15.0) -> None:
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
        raise RuntimeError(f"server never became healthy: {err}")

    def call(self, method: str, path: str, body: Any = None, headers: Optional[Dict[str, str]] = None,
             operator: bool = False) -> Tuple[int, Any]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
        if operator:
            hdrs.update({"X-Operator-Key": self.key, "Origin": f"http://127.0.0.1:{self.port}"})
        hdrs.update(headers or {})
        conn.request(method, path, json.dumps(body) if body is not None else None, hdrs)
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
            self.proc.kill()
            self.proc.wait(timeout=10)
        if not self.proc.stdout.closed:
            self.proc.stdout.close()
        if not self._err.closed:
            self._err.close()


def _report_all(srv: _Server, ev: str, doors: Dict[str, Dict[str, str]]) -> None:
    for door, pair in doors.items():
        q = f"binding={pair['binding']}&token={pair['token']}"
        st, card = srv.call("GET", f"/api/doors/{ev}/{door}/card?{q}")
        assert st == 200, (door, st, card)
        body = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
        body["binding"] = pair["binding"]
        rst, _ = srv.call("POST", f"/api/doors/{ev}/{door}/receipt", body, headers={"X-Door-Token": pair["token"]})
        assert rst == 204, (door, rst)


def _capture_frames(srv: _Server, ev: str, door_ids: List[str], step: int,
                    frames: Optional[List[Dict[str, Any]]]) -> None:
    if frames is None:
        return
    for d in sorted(door_ids):
        st, body = srv.call("GET", f"/api/doors/{ev}/{d}/preview", operator=True)
        assert st == 200, (d, st, body)
        frames.append({
            "step": step,
            "door": d,
            "card": body["card"],
            "event_time": body["event_time"],
            "door_rev": body["door_rev"],
        })


def run(data_dir: Path, out: TextIO, frames: Optional[List[Dict[str, Any]]] = None) -> bool:
    """Run the full E17 incident over HTTP; return True iff every rule holds and the incident closes."""
    srv = _Server(data_dir, port=0)
    try:
        ev = srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        port = srv.port
        doors = {d["door"]: d for d in srv.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        door_ids = sorted(doors)
        others = {k: v for k, v in doors.items() if k != B}
        _, link = srv.call("POST", f"/api/events/{ev}/volunteer-link", {}, operator=True)
        vol = {"X-Volunteer-Token": link["url"].split("token=")[1]}
        _report_all(srv, ev, doors)

        def state():
            return srv.call("GET", f"/api/events/{ev}/state", operator=True)[1]

        def door(st, name):
            return next(d for d in st["doors"] if d["door"] == name)

        def say(msg: str) -> None:
            out.write(msg + "\n")
            out.flush()

        # Step 1: Preview closing A (3 moves).
        prev1 = srv.call("POST", f"/api/events/{ev}/preview", R01_BODY, operator=True)[1]
        assert prev1["outcome"]["kind"] == "plan_minimal" and len(prev1["outcome"]["moves"]) == 3, prev1
        say(f"step 1 | previewed closing {A} 10:30-11:00 ({len(prev1['outcome']['moves'])} moves) | open")
        _capture_frames(srv, ev, door_ids, 1, frames)

        # Step 2: Pause B and publish update 2.
        st_p, res_p = srv.call("POST", f"/api/events/{ev}/publish",
                               {"preview_id": prev1["id"], "idem_key": "e17-r2"}, operator=True)
        assert st_p == 200 and res_p["kind"] == "ok" and res_p["revision"] == 2, res_p
        say(f"step 2 | paused {B} and published update 2 | open")
        _capture_frames(srv, ev, door_ids, 2, frames)

        # Step 3: Other doors report update 2; B is behind at update 1.
        _report_all(srv, ev, others)
        st = state()
        b_screen = door(st, B)["screen"]
        assert b_screen["kind"] == "behind" and b_screen["last_update"] == 1 and b_screen["source"] == "wall", b_screen
        assert not st["closed"], st
        say(f"step 3 | {B} reported update 1 (behind) | open")
        _capture_frames(srv, ev, door_ids, 3, frames)

        # Step 4: Print sheet for B (printing alone changes nothing).
        _, sheet = srv.call("POST", f"/api/events/{ev}/sheets", {"door": B}, operator=True)
        assert sheet["sheet_id"] == "S-UD2.218A-2-01", sheet
        assert door(state(), B)["paper"]["kind"] == "none"
        _, page = srv.call("GET", sheet["url"], operator=True)
        code = page.decode("utf-8").split('class="sheet-code">')[1].split("<")[0]
        say(f"step 4 | printed {sheet['sheet_id']} (printing alone does not close) | open")
        _capture_frames(srv, ev, door_ids, 4, frames)

        # Step 5: Reopen A and close B in one publish (update 3).
        prev3 = srv.call("POST", f"/api/events/{ev}/preview", REV3_BODY, operator=True)[1]
        st_3, res_3 = srv.call("POST", f"/api/events/{ev}/publish",
                               {"preview_id": prev3["id"], "idem_key": "e17-r3"}, operator=True)
        assert st_3 == 200 and res_3["kind"] == "ok" and res_3["revision"] == 3, res_3
        _report_all(srv, ev, others)
        say(f"step 5 | reopened {A} and closed {B} in update 3 | open")
        _capture_frames(srv, ev, door_ids, 5, frames)

        # Step 6: Volunteer posts old sheet S-UD2.218A-2-01 (stale, blocks closure).
        st_v, res_v = srv.call("POST", f"/api/vol/{ev}/sheet",
                               {"sheet_id": sheet["sheet_id"], "action": "posted",
                                "code": code, "actor": "Sam", "idem_key": "p"}, headers=vol)
        assert (st_v, res_v["verdict"]) == (200, "recorded"), res_v
        st = state()
        assert door(st, B)["paper"]["stale"] == ["S-UD2.218A-2-01"] and not st["closed"], st
        say(f"step 6 | volunteer posted old sheet {sheet['sheet_id']} (stale) | open")
        _capture_frames(srv, ev, door_ids, 6, frames)

        # Step 7: Resume B (shows update 3, both redirects; stale sheet still blocks closure).
        q = f"binding={doors[B]['binding']}&token={doors[B]['token']}"
        card = srv.call("GET", f"/api/doors/{ev}/{B}/card?{q}")[1]["card"]
        assert card["door_rev"] == 3 and card["unavailable"], card
        assert {(r["guid"], r["to_room"]) for r in card["redirects"]} == {(GO, A), (SPEGEL, C)}, card
        qa = f"binding={doors[A]['binding']}&token={doors[A]['token']}"
        card_a = srv.call("GET", f"/api/doors/{ev}/{A}/card?{qa}")[1]["card"]
        assert card_a["redirects"] == [] and [x["guid"] for x in card_a["here"]] == [GO], card_a
        _report_all(srv, ev, doors)
        st = state()
        assert door(st, B)["screen"]["kind"] == "current" and not st["closed"], st
        say(f"step 7 | resumed {B}: update 3 with both redirects, stale paper still up | open")
        _capture_frames(srv, ev, door_ids, 7, frames)

        # Step 8: Volunteer removes old sheet -> closed (derived).
        srv.call("POST", f"/api/vol/{ev}/sheet",
                 {"sheet_id": sheet["sheet_id"], "action": "removed",
                  "code": code, "actor": "Sam", "idem_key": "r"}, headers=vol)
        assert state()["closed"] is True
        say(f"step 8 | removed {sheet['sheet_id']} with check code | closed")
        _capture_frames(srv, ev, door_ids, 8, frames)
    finally:
        srv.stop()

    # Restart verification on the same data directory and saved port.
    crashing = _Server(data_dir, fault="mid_receipt")
    try:
        try:
            _report_all(crashing, ev, doors)
        except OSError:
            pass
        assert crashing.died()
    finally:
        crashing.stop()
    again = _Server(data_dir)
    try:
        assert again.port == port
        st = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        assert st["head"] == 3 and {d["screen"]["kind"] for d in st["doors"]} == {"unknown_since_restart"}, st
        assert door(st, B)["paper"]["posted"] == [], st
        _report_all(again, ev, doors)
        assert again.call("GET", f"/api/events/{ev}/state", operator=True)[1]["closed"] is True
        _, report_html = again.call("GET", f"/report/{ev}", operator=True)
        report_path = data_dir / "report.html"
        report_path.write_bytes(report_html)
        say(f"restart | head 3 preserved on port {port}, re-reported | closed")
        say(f"report: {report_path}")
    finally:
        again.stop()
    return True
