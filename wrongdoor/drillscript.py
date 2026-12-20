"""Deterministic E17 drill over real HTTP (no test imports; usable from ``python -m wrongdoor drill``).

Also captures sanitized, allowlisted replay traces for both recovery orders (reconnect-first and
remove-paper-first) plus the two-ticket [1, 3] vs [1, 2, 3] projection comparison. Uses explicit
checks (never bare ``assert``) so ``python -O`` cannot strip verification.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, TextIO, Tuple

A, B, C, D = "UD2.120", "UD2.218A", "UB5.132", "UA2.220"
GO = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
SPEGEL = "d7a77218-472c-5728-9fb6-a94cfa31c603"
R01_BODY = {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
            "demands": {}}
REV3_BODY = {"closures": [{"room": B, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
             "reopen": [A]}
TRACE_VERSION = 2


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise RuntimeError(f"drill check failed: {message}")


# How a drill server process is started. tools/sabotage_catalogue.py points this at itself so a judge or
# chaos run with a planted bug plants it in every server it starts too.
SERVER_CMD = [sys.executable, "-m", "wrongdoor"]


class _Server:
    def __init__(self, data_dir: Path, port: Optional[int] = None, fault: Optional[str] = None):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        root = str(Path(__file__).resolve().parent.parent)
        env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env.pop("WRONGDOOR_FAULT", None)
        if fault:
            env["WRONGDOOR_FAULT"] = fault
        data_dir.mkdir(parents=True, exist_ok=True)
        self.stderr_path = data_dir / f"drill-stderr-{time.monotonic_ns()}.log"
        args = [*SERVER_CMD, "--no-supervisor", "--data-dir", str(data_dir)]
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
        try:
            hdrs = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
            if operator:
                hdrs.update({"X-Operator-Key": self.key, "Origin": f"http://127.0.0.1:{self.port}"})
            hdrs.update(headers or {})
            conn.request(method, path, json.dumps(body) if body is not None else None, hdrs)
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw and raw[:1] in b"{[" else raw)
        finally:
            conn.close()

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


def _report_one(srv: _Server, ev: str, door: str, pair: Dict[str, str],
                last_cards: Optional[Dict[str, Dict[str, Any]]] = None,
                obs: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    from wrongdoor.loadgen import receipt_verdict

    q = f"binding={pair['binding']}&token={pair['token']}"
    st, card = srv.call("GET", f"/api/doors/{ev}/{door}/card?{q}")
    _require(st == 200, f"card GET {door}: {st} {card}")
    body = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
    body["binding"] = pair["binding"]
    rst, rbody = srv.call("POST", f"/api/doors/{ev}/{door}/receipt", body, headers={"X-Door-Token": pair["token"]})
    verdict = receipt_verdict(rst, rbody, card)
    _require(verdict == "counted", f"receipt verdict {door}: {verdict} {rbody}")
    rec = {"card": card["card"], "event_time": card["event_time"], "door_rev": card["door_rev"]}
    if last_cards is not None:
        last_cards[door] = rec
    if obs is not None:
        obs.append({"kind": "receipt", "door": door, "door_rev": card["door_rev"], "counted": True})
    return rec


def _report_all(srv: _Server, ev: str, doors: Dict[str, Dict[str, str]],
                last_cards: Optional[Dict[str, Dict[str, Any]]] = None,
                obs: Optional[List[Dict[str, Any]]] = None) -> None:
    items = sorted(doors.items())
    if not items:
        return
    if len(items) == 1:
        door, pair = items[0]
        rec = _report_one(srv, ev, door, pair, None, None)
        results = [(door, rec)]
    else:
        with ThreadPoolExecutor(max_workers=len(items)) as pool:
            futs = [(door, pool.submit(_report_one, srv, ev, door, pair, None, None)) for door, pair in items]
            results = [(door, fut.result()) for door, fut in futs]
    for door, rec in results:
        if last_cards is not None:
            last_cards[door] = rec
        if obs is not None:
            obs.append({"kind": "receipt", "door": door, "door_rev": rec["door_rev"], "counted": True})


def _capture_frames(srv: _Server, ev: str, door_ids: List[str], step: int,
                    frames: Optional[List[Dict[str, Any]]]) -> None:
    if frames is None:
        return
    for d in sorted(door_ids):
        st, body = srv.call("GET", f"/api/doors/{ev}/{d}/preview", operator=True)
        _require(st == 200, f"preview GET {d}: {st}")
        frames.append({
            "step": step, "door": d, "card": body["card"],
            "event_time": body["event_time"], "door_rev": body["door_rev"],
        })


def _door(st: Dict[str, Any], name: str) -> Dict[str, Any]:
    return next(d for d in st["doors"] if d["door"] == name)


def _sanitize_state(st: Dict[str, Any], step: int, key: str, action: str,
                    last_cards: Dict[str, Dict[str, Any]],
                    preview_cards: Dict[str, Dict[str, Any]],
                    observation_count: int = 0) -> Dict[str, Any]:
    naive = st.get("naive_comparison") or {}
    doors_out = {}
    for d in sorted(st["doors"], key=lambda x: x["door"]):
        name = d["door"]
        doors_out[name] = {
            "required_rev": d["required_rev"],
            "reported_rev": d["reported_rev"],
            "screen_kind": d["screen"]["kind"],
            "paper_kind": d["paper"]["kind"],
            "paper_posted": list(d["paper"]["posted"]),
            "paper_stale": list(d["paper"]["stale"]),
            "affected": d["affected"],
            "covered": d["covered"],
            "display": d["display"],
            "paper_ok": d["paper_ok"],
            "last_counted_card": last_cards.get(name),
            "desk_preview_card": preview_cards.get(name),
        }
    return {
        "step": step, "key": key, "action": action,
        "observation_count": observation_count,
        "published_rev": st["head"], "event_time": st["event_time"],
        "closed": st["closed"], "reasons": list(st["actions"]),
        "naive_closed": naive.get("naive_closed"),
        "naive_discrepancy": naive.get("discrepancy") or "",
        "doors": doors_out,
    }


class _Drill:
    """One scripted E17 incident against a real server."""

    def __init__(self, srv: Any, out: TextIO, frames: Optional[List[Dict[str, Any]]] = None):
        self.srv, self.out, self.frames = srv, out, frames
        self.ev = srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        self.doors = {d["door"]: d for d in srv.call("POST", f"/api/events/{self.ev}/wall", {},
                                                     operator=True)[1]["doors"]}
        self.others = {k: v for k, v in self.doors.items() if k != B}
        _, link = srv.call("POST", f"/api/events/{self.ev}/volunteer-link", {}, operator=True)
        self.vol = {"X-Volunteer-Token": link["url"].split("token=")[1]}
        self.last_cards: Dict[str, Dict[str, Any]] = {}
        self.obs: List[Dict[str, Any]] = []
        self.steps: List[Dict[str, Any]] = []
        self.sheet: Dict[str, Any] = {}
        self.code = ""
        _report_all(srv, self.ev, self.doors, self.last_cards, self.obs)

    def state(self) -> Dict[str, Any]:
        st, body = self.srv.call("GET", f"/api/events/{self.ev}/state", operator=True)
        _require(st == 200, f"state GET failed: {st}")
        return body

    def _preview_cards(self) -> Dict[str, Dict[str, Any]]:
        out = {}
        for d in sorted(self.doors):
            st, body = self.srv.call("GET", f"/api/doors/{self.ev}/{d}/preview", operator=True)
            _require(st == 200, f"preview GET {d}: {st}")
            out[d] = {"card": body["card"], "event_time": body["event_time"], "door_rev": body["door_rev"]}
        return out

    def say(self, step: int, msg: str, key: str = "", action: str = "") -> None:
        self.out.write(msg + "\n")
        self.out.flush()
        _capture_frames(self.srv, self.ev, sorted(self.doors), step, self.frames)
        self.steps.append(_sanitize_state(self.state(), step, key or f"step-{step}", action or msg,
                                          self.last_cards, self._preview_cards(), len(self.obs)))

    def publish(self, body: Dict[str, Any], key: str, revision: int) -> None:
        st, preview = self.srv.call("POST", f"/api/events/{self.ev}/preview", body, operator=True)
        _require(st == 200, f"preview failed: {st} {preview}")
        status, res = self.srv.call("POST", f"/api/events/{self.ev}/publish",
                                    {"preview_id": preview["id"], "idem_key": key}, operator=True)
        _require(status == 200 and res["kind"] == "ok" and res["revision"] == revision, f"publish: {res}")
        state = self.state()
        self.obs.append({"kind": "publish", "rev": revision,
                         "door_revs": {d["door"]: d["required_rev"] for d in state["doors"]}})

    def volunteer(self, action: str, key: str) -> Tuple[int, Dict[str, Any]]:
        st, tasks = self.srv.call("GET", f"/api/vol/{self.ev}/tasks", headers=self.vol)
        payload: Dict[str, Any] = {"sheet_id": self.sheet["sheet_id"], "action": action, "code": self.code,
                                   "actor": "Sam", "idem_key": key}
        if st == 200 and isinstance(tasks, dict):
            ver = (tasks.get("sheet_versions") or {}).get(self.sheet["sheet_id"])
            if ver is not None:
                payload["expected_version"] = ver
        res = self.srv.call("POST", f"/api/vol/{self.ev}/sheet", payload, headers=self.vol)
        if res[0] == 200 and res[1].get("verdict") == "recorded":
            self.obs.append({"kind": "sheet", "sheet_id": self.sheet["sheet_id"], "door": B,
                             "door_rev": 2, "action": action})
        return res

    def card(self, door: str) -> Dict[str, Any]:
        q = f"binding={self.doors[door]['binding']}&token={self.doors[door]['token']}"
        return self.srv.call("GET", f"/api/doors/{self.ev}/{door}/card?{q}")[1]["card"]

    def set_wall_paused(self, paused: bool) -> None:
        action = "pause" if paused else "resume"
        status, body = self.srv.call("POST", f"/api/events/{self.ev}/wall/{B}/{action}", {}, operator=True)
        _require(status == 200 and body["paused"] is paused, f"{action} {B}: {status} {body}")

    def steps_1_to_4(self) -> None:
        st, prev1 = self.srv.call("POST", f"/api/events/{self.ev}/preview", R01_BODY, operator=True)
        _require(st == 200 and prev1["outcome"]["kind"] == "plan_minimal" and len(prev1["outcome"]["moves"]) == 3,
                 f"prev1: {prev1}")
        self.say(1, f"step 1 | previewed closing {A} 10:30-11:00 (3 moves) | Preview only · no published change",
                 "preview", "Preview losing UD2.120 (3 moves)")
        self.set_wall_paused(True)
        status, res = self.srv.call("POST", f"/api/events/{self.ev}/publish",
                                    {"preview_id": prev1["id"], "idem_key": "e17-r2"}, operator=True)
        _require(status == 200 and res["kind"] == "ok" and res["revision"] == 2, f"publish r2: {res}")
        st2 = self.state()
        self.obs.append({"kind": "publish", "rev": 2,
                         "door_revs": {d["door"]: d["required_rev"] for d in st2["doors"]}})
        self.say(2, f"step 2 | paused {B} and published update 2 | open",
                 "publish", "Pause UD2.218A and publish update 2")
        _report_all(self.srv, self.ev, self.others, self.last_cards, self.obs)
        st = self.state()
        b_screen = _door(st, B)["screen"]
        _require(b_screen["kind"] == "behind" and b_screen["last_update"] == 1 and b_screen["source"] == "wall",
                 f"B screen after step 3: {b_screen}")
        _require(not st["closed"], "must remain open at step 3")
        self.say(3, f"step 3 | {B} reported update 1 (behind) | open",
                 "others_report", "Other doors report update 2; UD2.218A stays on 1")
        _, self.sheet = self.srv.call("POST", f"/api/events/{self.ev}/sheets", {"door": B}, operator=True)
        _require(self.sheet["sheet_id"] == "S-UD2.218A-2-01", f"sheet id: {self.sheet}")
        _require(_door(self.state(), B)["paper"]["kind"] == "none", "issuing alone must not post paper")
        _, page = self.srv.call("GET", self.sheet["url"], operator=True)
        self.code = page.decode("utf-8").split('class="sheet-code">')[1].split("<")[0]
        self.obs.append({"kind": "issue_sheet", "sheet_id": self.sheet["sheet_id"], "door": B, "door_rev": 2})
        self.say(4, f"step 4 | issued {self.sheet['sheet_id']} (issuing alone does not close) | open",
                 "issue_sheet", "Issue sheet S-UD2.218A-2-01 (not posted yet)")

    def steps_5_and_6(self) -> None:
        self.publish(REV3_BODY, "e17-r3", 3)
        _report_all(self.srv, self.ev, self.others, self.last_cards, self.obs)
        self.say(5, f"step 5 | reopened {A} and closed {B} in update 3 | open",
                 "second_change", "Reopen UD2.120 and close UD2.218A (update 3)")
        status, res = self.volunteer("posted", "p")
        _require((status, res["verdict"]) == (200, "recorded"), f"post old sheet: {status} {res}")
        st = self.state()
        _require(_door(st, B)["paper"]["stale"] == ["S-UD2.218A-2-01"] and not st["closed"], f"step 6: {st}")
        self.say(6, f"step 6 | volunteer posted old sheet {self.sheet['sheet_id']} (stale) | open",
                 "post_old_sheet", "Old sheet S-UD2.218A-2-01 posted (stale)")

    def steps_7_and_8(self) -> None:
        self.set_wall_paused(False)
        card, card_a = self.card(B), self.card(A)
        _require(card["door_rev"] == 3 and bool(card["unavailable"]), f"card B: {card}")
        _require({(r["guid"], r["to_room"]) for r in card["redirects"]} == {(GO, A), (SPEGEL, C)}, f"B redirs: {card}")
        _require(card_a["redirects"] == [] and [x["guid"] for x in card_a["here"]] == [GO], f"A card: {card_a}")
        _report_all(self.srv, self.ev, self.doors, self.last_cards, self.obs)
        st = self.state()
        _require(_door(st, B)["screen"]["kind"] == "current" and not st["closed"], f"step 7: {st}")
        self.say(7, f"step 7 | resumed {B}: update 3 with both redirects, stale paper still up | open",
                 "reconnect_first", "Reconnect UD2.218A (reports update 3; stale sheet still up)")
        self.volunteer("removed", "r")
        _require(self.state()["closed"] is True, "expected closed after step 8")
        self.say(8, f"step 8 | removed {self.sheet['sheet_id']} with check code | closed",
                 "remove_sheet", "Remove stale sheet S-UD2.218A-2-01 (incident closes)")

    def steps_remove_first(self) -> None:
        st, res = self.volunteer("removed", "r")
        _require((st, res["verdict"]) == (200, "recorded"), f"remove first: {st} {res}")
        state = self.state()
        _require(_door(state, B)["screen"]["kind"] == "behind" and not state["closed"], f"after remove first: {state}")
        self.say(7, f"step 7 | removed {self.sheet['sheet_id']} first; {B} still behind on update 1 | open",
                 "remove_first", "Remove stale sheet first (UD2.218A still on update 1)")
        self.set_wall_paused(False)
        _report_all(self.srv, self.ev, self.doors, self.last_cards, self.obs)
        _require(self.state()["closed"] is True, "expected closed after reconnect second")
        self.say(8, f"step 8 | reconnected {B}: update 3 reported, no stale sheet | closed",
                 "reconnect_second", "Reconnect UD2.218A (reports update 3; incident closes)")


def _restart_check(data_dir: Path, ev: str, doors: Dict[str, Any], port: int, out: TextIO,
                   last_cards: Optional[Dict[str, Dict[str, Any]]] = None,
                   obs: Optional[List[Dict[str, Any]]] = None,
                   steps: Optional[List[Dict[str, Any]]] = None) -> None:
    """Crash mid-receipt, restart on same data and port: history and removal kept, screens must report again."""
    crashing = _Server(data_dir, fault="mid_receipt")
    try:
        try:
            for door, pair in sorted(doors.items()):
                _report_one(crashing, ev, door, pair)
        except OSError:
            pass
        _require(crashing.died(), "crashing server did not exit on mid_receipt")
    finally:
        crashing.stop()
    again = _Server(data_dir)
    try:
        _require(again.port == port, f"port changed: {again.port} != {port}")
        st = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        _require(st["head"] == 3 and {d["screen"]["kind"] for d in st["doors"]} == {"unknown_since_restart"},
                 f"post-restart state: {st}")
        _require(_door(st, B)["paper"]["posted"] == [], f"paper unexpectedly posted after restart: {st}")
        if obs is not None:
            obs.append({"kind": "restart"})
        if last_cards is not None:
            last_cards.clear()
        if steps is not None:
            previews = {}
            for d in sorted(doors):
                ps, pb = again.call("GET", f"/api/doors/{ev}/{d}/preview", operator=True)
                if ps == 200:
                    previews[d] = {"card": pb["card"], "event_time": pb["event_time"], "door_rev": pb["door_rev"]}
            steps.append(_sanitize_state(st, 9, "restart", "Server restarted (screen reports expire; history kept)",
                                         {}, previews, len(obs) if obs is not None else 0))
        _report_all(again, ev, doors, last_cards, obs)
        after = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        status_info = [(d["door"], d["screen"], d["paper"], d["covered"]) for d in after["doors"]]
        _require(after["closed"] is True, f"expected closed after fresh post-restart reports: {status_info}")
        if steps is not None:
            previews = {}
            for d in sorted(doors):
                ps, pb = again.call("GET", f"/api/doors/{ev}/{d}/preview", operator=True)
                if ps == 200:
                    previews[d] = {"card": pb["card"], "event_time": pb["event_time"], "door_rev": pb["door_rev"]}
            steps.append(_sanitize_state(after, 10, "fresh_reports", "Fresh reports return (incident closes again)",
                                         last_cards or {}, previews, len(obs) if obs is not None else 0))
        _, report_html = again.call("GET", f"/report/{ev}", operator=True)
        report_path = data_dir / "report.html"
        report_path.write_bytes(report_html)
        out.write(f"restart | head 3 preserved on port {port}, re-reported | closed\nreport: {report_path}\n")
        out.flush()
    finally:
        again.stop()


def _compare_projection(data_dir: Path) -> Dict[str, Any]:
    """Compare [1, 3] vs [1, 2, 3] with the exact same views.door_card projection on the recorded store."""
    from wrongdoor import views
    from wrongdoor.store import Store

    store = Store.open(data_dir / "wrongdoor.db")
    ev = next(e["id"] for e in store.list_events() if e["kind"] == "simulated-incident")
    revs = store.revisions(ev)
    now = store.event_time(ev)
    end_only = views.card_to_dict(views.door_card([revs[0], revs[2]], B, 1, now.date(), now=now))
    full_hist = views.card_to_dict(views.door_card(revs, B, 1, now.date(), now=now))
    placements = [
        {"rev": r.number, "room": r.snapshot.sessions[GO].room, "reason": r.reason}
        for r in revs if GO in r.snapshot.sessions
    ]
    return {
        "door": B,
        "event_time": now.isoformat(),
        "tickets": [
            {"id": "go", "guid": GO, "label": "The state of Go · from update 2", "issued_rev": 2,
             "title": "The state of Go", "expected_room": A, "expected_time": "10:30"},
            {"id": "spegel", "guid": SPEGEL, "label": "Spegel · from update 1", "issued_rev": 1,
             "title": "Spegel", "expected_room": C, "expected_time": "10:30"},
        ],
        "placements_go": placements,
        "endpoints_only": end_only,
        "full_history": full_hist,
    }


def _fork_signature(step: Dict[str, Any]) -> Tuple[Any, ...]:
    return (
        step["published_rev"], step["closed"], step.get("naive_closed"),
        tuple((d, s["required_rev"], s["reported_rev"], s["screen_kind"], tuple(s["paper_stale"]), s["covered"])
              for d, s in sorted(step["doors"].items())),
    )


def run_trace_pair(out: TextIO, commit: str = "unknown") -> Dict[str, Any]:
    """Run both recovery orders from separate temp stores and verify fork and final equivalence."""
    branches: Dict[str, Any] = {}
    comparison: Dict[str, Any] = {}
    for order in ("reconnect_first", "remove_first"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            data_dir = Path(tmp) / "data"
            srv = _Server(data_dir, port=0)
            try:
                drill = _Drill(srv, out)
                drill.steps_1_to_4()
                drill.steps_5_and_6()
                if order == "reconnect_first":
                    drill.steps_7_and_8()
                else:
                    drill.steps_remove_first()
                ev, doors, port = drill.ev, drill.doors, srv.port
                last_cards, obs, steps = drill.last_cards, drill.obs, drill.steps
            finally:
                srv.stop()
            _restart_check(data_dir, ev, doors, port, out, last_cards, obs, steps)
            if order == "reconnect_first":
                comparison = _compare_projection(data_dir)
            branches[order] = {"steps": steps, "observations": obs}
    fork_a = _fork_signature(branches["reconnect_first"]["steps"][5])
    fork_b = _fork_signature(branches["remove_first"]["steps"][5])
    _require(fork_a == fork_b, f"branches diverged at fork: {fork_a} != {fork_b}")
    end_a = _fork_signature(branches["reconnect_first"]["steps"][-1])
    end_b = _fork_signature(branches["remove_first"]["steps"][-1])
    _require(end_a == end_b, f"branches diverged at final state: {end_a} != {end_b}")
    return {
        "data_version": TRACE_VERSION,
        "source_revision": commit,
        "scenario": "e17-fosdem-2025-simulated",
        "simulated": True,
        "comparison": comparison,
        "branches": branches,
    }


def run(data_dir: Path, out: TextIO, frames: Optional[List[Dict[str, Any]]] = None) -> bool:
    """Run the full E17 incident over HTTP; return True iff every rule holds and the incident closes."""
    srv = _Server(data_dir, port=0)
    try:
        drill = _Drill(srv, out, frames)
        drill.steps_1_to_4()
        drill.steps_5_and_6()
        drill.steps_7_and_8()
        ev, doors, port = drill.ev, drill.doors, srv.port
    finally:
        srv.stop()
    _restart_check(data_dir, ev, doors, port, out)
    return True
