"""SOAK01: run the real server for hours under a scripted operator, volunteer and simulated doors.

    python tools/soak.py --hours 6 --doors 20 --change-every 300 --restart-every 3600 --out evidence/

Every actor here is scripted or simulated, and the output says so. The server is killed and restarted
on the same port every --restart-every seconds. Every minute it records memory, database size, card
latency, errors, the invariant check, and whether the desk agrees with an independent oracle about
the doors this harness drives. Developer tool: never run by the app or the default tests.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.oracle import Oracle  # noqa: E402
from wrongdoor import delivery  # noqa: E402
from wrongdoor.loadgen import HeadlessDoor  # noqa: E402
from wrongdoor.model import Room, Schedule, Session  # noqa: E402
from wrongdoor.store import Store  # noqa: E402
from wrongdoor.verify import git_state  # noqa: E402

OPERATOR, VOLUNTEER = "script:soak-operator", "script:soak-volunteer"


def build_event(data_dir: Path, doors: int) -> tuple:
    """N rooms with talks every 45 minutes, plus spare rooms so repairs usually exist."""
    tz = timezone(timedelta(hours=1))
    day = datetime(2025, 2, 1, 9, 0, tzinfo=tz)
    rooms = {f"S{i:02d}": Room(f"S{i:02d}", f"Soak room {i}", 120 + 20 * (i % 5)) for i in range(doors)}
    for i in range(max(2, doors // 3)):
        rooms[f"X{i:02d}"] = Room(f"X{i:02d}", f"Spare {i}", 220)
    sessions = {}
    for i in range(doors):
        for k in range(10):
            g = f"soak-{i:02d}-{k}"
            sessions[g] = Session(g, f"Soak talk {i}.{k}", f"S{i:02d}", day + timedelta(minutes=45 * k),
                                  day + timedelta(minutes=45 * k + 40), demand=80, demand_kind="given")
    store = Store.open(data_dir / "wrongdoor.db")
    ev = store.create_event("teaching", Schedule(rooms, sessions), day + timedelta(minutes=20), name="Soak")
    bindings = {r: delivery.bind_door(store, ev, r) for r in sorted(rooms) if r.startswith("S")}
    return ev, bindings, day


class Server:
    def __init__(self, data_dir: Path, port: int = 0):
        data_dir.mkdir(parents=True, exist_ok=True)
        args = [sys.executable, "-m", "wrongdoor", "--data-dir", str(data_dir), "--port", str(port)]
        self.stderr_path = data_dir / f"soak-stderr-{time.monotonic_ns()}.log"
        self._err = open(self.stderr_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=self._err, text=True,
                                     encoding="utf-8")
        line = self.proc.stdout.readline()
        m = re.search(r"127\.0\.0\.1:(\d+)/desk#k=(\S+)", line)
        if not m:
            err = self.stderr()
            self.kill()
            raise RuntimeError(f"server did not start: {line!r} {err}")
        self.port, self.key = int(m.group(1)), m.group(2)

    def stderr(self) -> str:
        if not self._err.closed:
            self._err.flush()
        return self.stderr_path.read_text(encoding="utf-8", errors="replace") if self.stderr_path.exists() else ""

    def call(self, method: str, path: str, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        hdrs = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json",
                "X-Operator-Key": self.key, "Origin": f"http://127.0.0.1:{self.port}"}
        conn.request(method, path, json.dumps(body) if body is not None else None, hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        return resp.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw)

    def call_volunteer(self, path: str, token: str, body: dict):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        hdrs = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json", "X-Volunteer-Token": token}
        conn.request("POST", path, json.dumps(body), hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        return resp.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else {})


def evaluate_soak(report: dict) -> list[str]:
    """Fail on lost revisions, any unexplained error, invariant/oracle failures, or zero claimed activity."""
    failures: list[str] = []
    if report.get("lost_publications", 0):
        failures.append(f"lost publications: {report['lost_publications']}")
    total_errors = sum(s.get("errors", 0) for s in report.get("samples", []))
    if total_errors:
        failures.append(f"unexplained request errors: {total_errors}")
    if any(not s.get("invariants_ok", True) for s in report.get("samples", [])):
        failures.append("invariant check failed")
    disagreements = sum(s.get("oracle_disagreements", 0) for s in report.get("samples", []))
    if disagreements:
        failures.append(f"oracle disagreements: {disagreements}")
    if report.get("publications", 0) == 0:
        failures.append("zero publications recorded")
    if report.get("volunteer_events", 0) == 0:
        failures.append("zero volunteer events recorded")
    return failures

    def healthy(self) -> bool:
        try:
            return self.call("GET", "/api/health")[0] == 200
        except OSError:
            return False

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=30)
        if not self.proc.stdout.closed:
            self.proc.stdout.close()
        if not self._err.closed:
            self._err.close()


def rss_mb(pid: int):
    status = Path(f"/proc/{pid}/status")
    if not status.exists():
        return None
    m = re.search(r"VmRSS:\s+(\d+) kB", status.read_text())
    return round(int(m.group(1)) / 1024, 1) if m else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hours", type=float, default=None)
    ap.add_argument("--minutes", type=float, default=None)
    ap.add_argument("--doors", type=int, default=20)
    ap.add_argument("--change-every", type=float, default=300)
    ap.add_argument("--restart-every", type=float, default=3600)
    ap.add_argument("--sample-every", type=float, default=60)
    ap.add_argument("--out", default="evidence")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    duration = (a.minutes or 0) * 60 + (a.hours or 0) * 3600 or 6 * 3600
    rng = random.Random(a.seed)
    g = git_state()
    started = datetime.now(timezone.utc)
    tmp = tempfile.TemporaryDirectory()
    data_dir = Path(tmp.name) / "data"
    ev, bindings, day = build_event(data_dir, a.doors)
    server = Server(data_dir)
    port = server.port
    vol_token = server.call("POST", f"/api/events/{ev}/volunteer-link", {})[1]["url"].split("token=")[1]
    doors = {d: HeadlessDoor(f"http://127.0.0.1:{port}", ev, d, tok, b) for d, (b, tok) in bindings.items()}
    oracle = Oracle({d: True for d in doors}, epoch="unknown")
    for d, (b, _) in bindings.items():
        oracle.on_rebind(d, b)
    actors = sorted({OPERATOR, VOLUNTEER} | {c.actor for c in doors.values()})
    samples, restarts, planned_outages, latencies, errors = [], [], [], [], []
    publications, volunteer_events, last_published, lost = 0, 0, 1, 0
    paused_until = {}
    sheets = []
    t0 = time.monotonic()
    next_change, next_restart = t0 + a.change_every, t0 + a.restart_every
    next_sample, next_pause = t0 + a.sample_every, t0 + 600
    disagreements_this_minute = 0
    seen_epoch = None

    def poll_round():
        nonlocal disagreements_this_minute, seen_epoch
        now = time.monotonic()
        for d, client in doors.items():
            if paused_until.get(d, 0) > now:
                continue
            try:
                req_start = time.monotonic()
                base = f"/api/doors/{ev}/{d}"
                status, card = client._call("GET", f"{base}/card?binding={client.binding}&token={client.token}")
                if status != 200:
                    raise RuntimeError(f"card {status}")
                if card["epoch"] != seen_epoch:
                    seen_epoch = card["epoch"]
                    oracle.on_restart(seen_epoch)
                mono = time.monotonic()
                oracle.on_issue(d, client.binding, card["epoch"], card["serve_seq"], card["door_rev"], mono)
                receipt = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
                receipt["binding"] = client.binding
                st, _ = client._call("POST", f"{base}/receipt", receipt, {"X-Door-Token": client.token})
                if st != 204:
                    raise RuntimeError(f"receipt {st}")
                oracle.on_receipt(d, client.binding, card["epoch"], card["serve_seq"], card["door_rev"], True,
                                  time.monotonic())
                latencies.append(time.monotonic() - req_start)
            except Exception as exc:  # noqa: BLE001 - counted and reported, never hidden
                errors.append(f"{d}: {exc}")
        # The desk and the oracle must agree on every door, including paused clients.
        status, state = server.call("GET", f"/api/events/{ev}/state")
        if status == 200:
            oracle.on_publish({x["door"]: x["update"] for x in state["doors"] if x["door"] in doors})
            check_now = time.monotonic()
            for x in state["doors"]:
                d = x["door"]
                if d in doors:
                    if x["screen"]["kind"] != oracle.state(d, check_now):
                        disagreements_this_minute += 1

    def take_sample():
        nonlocal disagreements_this_minute
        ms = sorted(x * 1000 for x in latencies)
        inv = server.call("GET", f"/api/events/{ev}/invariants")[1]
        samples.append({
            "t": round(time.monotonic() - t0, 1), "rss_mb": rss_mb(server.proc.pid),
            "db_mb": round((data_dir / "wrongdoor.db").stat().st_size / 2**20, 3),
            "p50_ms": round(statistics.median(ms), 2) if ms else None,
            "p95_ms": round(ms[int(0.95 * (len(ms) - 1))], 2) if ms else None,
            "polls": len(ms), "errors": len(errors), "invariants_ok": not inv["errors"],
            "oracle_disagreements": disagreements_this_minute})
        latencies.clear()
        errors.clear()
        disagreements_this_minute = 0
        print(f"[soak] {samples[-1]}", flush=True)

    while time.monotonic() - t0 < duration:
        now = time.monotonic()
        if now >= next_restart:
            server.kill()
            down = time.monotonic()
            server = Server(data_dir, port)
            while not server.healthy():
                time.sleep(0.05)
            rec = {"t": round(time.monotonic() - t0, 1), "down_s": round(time.monotonic() - down, 2)}
            restarts.append(rec)
            planned_outages.append(rec)
            head = server.call("GET", f"/api/events/{ev}/state")[1]["head"]
            if head < last_published:
                lost += 1
            next_restart += a.restart_every
        if now >= next_change:
            room = rng.choice(sorted(doors))
            slot = day + timedelta(minutes=45 * rng.randrange(2, 9))
            end = slot + timedelta(minutes=40)
            body = {"closures": [{"room": room, "start": slot.isoformat(), "end": end.isoformat()}]}
            status, prev = server.call("POST", f"/api/events/{ev}/preview", body)
            if status == 200 and prev["outcome"]["kind"] in ("plan_minimal", "plan_unproven"):
                status, res = server.call("POST", f"/api/events/{ev}/publish",
                                          {"preview_id": prev["id"], "idem_key": f"soak-{publications}-{now}",
                                           "actor": OPERATOR})
                if status == 200 and res["kind"] == "ok":
                    publications += 1
                    last_published = res["revision"]
                    status, sheet = server.call("POST", f"/api/events/{ev}/sheets", {"door": room})
                    if status == 200:
                        page = server.call("GET", sheet["url"])[1].decode("utf-8")
                        code = page.split('class="sheet-code">')[1].split("<")[0]
                        sheets.append((sheet["sheet_id"], code))
            next_change += a.change_every
        if sheets and rng.random() < 0.05:
            sid, code = sheets.pop(0)
            for action in ("posted", "removed"):  # through the volunteer route, with the code on the sheet
                st, body = server.call_volunteer(f"/api/vol/{ev}/sheet", vol_token,
                                                 {"sheet_id": sid, "action": action, "code": code,
                                                  "actor": VOLUNTEER, "idem_key": f"{sid}:{action}"})
                if st == 200 and body.get("verdict") in ("recorded", "duplicate"):
                    volunteer_events += 1
                else:
                    errors.append(f"volunteer {sid} {action}: {st} {body}")
        if now >= next_pause:
            paused_until[rng.choice(sorted(doors))] = now + rng.uniform(30, 90)
            next_pause += 600
        poll_round()
        if time.monotonic() >= next_sample:
            take_sample()
            next_sample += a.sample_every
        time.sleep(2)
    take_sample()  # always end with a sample of the final state
    server.kill()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    report = {"commit": g.commit, "dirty": g.dirty, "started_utc": started.isoformat(timespec="seconds"),
              "hours": round(duration / 3600, 3), "doors": len(doors), "samples": samples,
              "restarts": restarts, "planned_outages": planned_outages,
              "publications": publications, "volunteer_events": volunteer_events,
              "lost_publications": lost, "actors": actors,
              "rss_note": "rss_mb is read from /proc on Linux; it is null on other systems",
              "simulated": "scripted operator and volunteer, simulated doors, one machine"}
    path = out / f"soak-{(g.commit or 'unknown')[:7]}.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path}")
    tmp.cleanup()
    failures = evaluate_soak(report)
    for msg in failures:
        print(f"SOAK FAIL: {msg}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    os.environ.pop("WRONGDOOR_FAULT", None)
    raise SystemExit(main())
