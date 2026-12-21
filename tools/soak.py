"""SOAK01: run the real server under a scripted operator, volunteer and simulated doors.

    python tools/soak.py --hours 6 --doors 20 --change-every 300 --restart-every 3600 --out evidence/
    python tools/soak.py --smoke --doors 3 --out evidence/smoke

Every actor here is scripted or simulated, and the output says so. The server is killed and restarted
on the same port on schedule (or deterministically in --smoke mode). It records memory, database size,
card latency, errors, failed writes, planner refusals, state reads, oracle comparisons, invariants,
and actual elapsed duration. Machine-readable output is written even on failure. Developer tool: never
run by the app or the default tests.
"""
from __future__ import annotations

import argparse
import http.client
import json
import math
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
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.oracle import Oracle  # noqa: E402
from wrongdoor import delivery  # noqa: E402
from wrongdoor.loadgen import HeadlessDoor, receipt_verdict  # noqa: E402
from wrongdoor.model import Room, Schedule, Session  # noqa: E402
from wrongdoor.store import Store  # noqa: E402
from wrongdoor.verify import git_state  # noqa: E402

OPERATOR, VOLUNTEER = "script:soak-operator", "script:soak-volunteer"
_TOKEN_RE = re.compile(r"(token=|k=|X-Door-Token[:=]\s*|X-Volunteer-Token[:=]\s*|X-Operator-Key[:=]\s*)[^&\s'\"]+",
                       re.IGNORECASE)


def redact(text: str) -> str:
    """Never write tokens or desk keys into soak logs or artifacts."""
    return _TOKEN_RE.sub(r"\1<redacted>", str(text))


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
    def __init__(self, data_dir: Path, port: int = 0, startup_timeout: float = 30.0):
        data_dir.mkdir(parents=True, exist_ok=True)
        args = [sys.executable, "-m", "wrongdoor", "--no-supervisor", "--data-dir", str(data_dir), "--port", str(port)]
        self.stderr_path = data_dir / f"soak-stderr-{time.monotonic_ns()}.log"
        self._err = open(self.stderr_path, "w", encoding="utf-8")
        try:
            self.proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=self._err,
                                         text=True, encoding="utf-8")
            line = self.proc.stdout.readline()
            m = re.search(r"127\.0\.0\.1:(\d+)/desk#k=(\S+)", line)
            if not m:
                err = redact(self.stderr())
                raise RuntimeError(f"server did not start: {redact(line)!r} {err}")
            self.port, self.key = int(m.group(1)), m.group(2)
            self.wait_healthy(startup_timeout)
        except BaseException:
            self.kill()
            raise

    def stderr(self) -> str:
        if hasattr(self, "_err") and not self._err.closed:
            self._err.flush()
        return self.stderr_path.read_text(encoding="utf-8", errors="replace") if self.stderr_path.exists() else ""

    def healthy(self) -> bool:
        try:
            return self.call("GET", "/api/health")[0] == 200
        except OSError:
            return False

    def wait_healthy(self, timeout: float = 30.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"server exited during startup ({self.proc.returncode}): {redact(self.stderr())}")
            if self.healthy():
                return
            time.sleep(0.05)
        raise RuntimeError(f"server failed to become healthy within {timeout:.1f}s: {redact(self.stderr())}")

    def kill(self) -> None:
        proc = getattr(self, "proc", None)
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)
            if proc.stdout is not None and not proc.stdout.closed:
                proc.stdout.close()
        err = getattr(self, "_err", None)
        if err is not None and not err.closed:
            err.close()

    def call(self, method: str, path: str, body: Any = None) -> Tuple[int, Any]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            hdrs = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json",
                    "X-Operator-Key": self.key, "Origin": f"http://127.0.0.1:{self.port}"}
            conn.request(method, path, json.dumps(body) if body is not None else None, hdrs)
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw)
        finally:
            conn.close()

    def call_volunteer(self, path: str, token: str, body: Optional[dict] = None,
                       method: str = "POST") -> Tuple[int, Dict[str, Any]]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            hdrs = {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/json",
                    "X-Volunteer-Token": token}
            data = json.dumps(body) if (body is not None and method != "GET") else None
            conn.request(method, path, data, hdrs)
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else {})
        finally:
            conn.close()


def evaluate_soak(report: dict) -> list[str]:
    """Fail on absent data, skipped restarts/comparisons, lost revisions, errors, or oracle/invariant mismatch."""
    failures: list[str] = []
    samples = report.get("samples") or []
    if not samples:
        failures.append("zero samples recorded")
    if report.get("lost_publications", 0):
        failures.append(f"lost publications: {report['lost_publications']}")
    total_polls = sum(s.get("polls", 0) for s in samples)
    if total_polls == 0:
        failures.append("zero completed polls recorded")
    expected_doors = report.get("doors", 0)
    doors_seen = set(report.get("doors_seen") or [])
    if expected_doors > 0 and len(doors_seen) < expected_doors:
        failures.append(f"missing participating doors: saw {len(doors_seen)} of {expected_doors}")
    failed_state = report.get("failed_state_reads", sum(s.get("failed_state_reads", 0) for s in samples))
    state_reads = report.get("state_reads", sum(s.get("state_reads", 0) for s in samples))
    if failed_state:
        failures.append(f"state read failures: {failed_state}")
    if state_reads == 0:
        failures.append("zero state reads recorded")
    comparisons = report.get("comparisons", sum(s.get("comparisons", 0) for s in samples))
    if comparisons == 0:
        failures.append("zero oracle comparisons recorded")
    expected_restarts = report.get("expected_restarts", 0)
    observed_restarts = len(report.get("restarts") or [])
    if expected_restarts > 0 and observed_restarts < expected_restarts:
        failures.append(f"skipped restarts: observed {observed_restarts} of {expected_restarts}")
    total_errors = sum(s.get("errors", 0) for s in samples)
    if total_errors:
        failures.append(f"unexplained request errors: {total_errors}")
    if report.get("failed_writes", 0):
        failures.append(f"failed writes: {report['failed_writes']}")
    if samples and any(not s.get("invariants_ok", False) for s in samples):
        failures.append("invariant check failed")
    disagreements = sum(s.get("oracle_disagreements", 0) for s in samples)
    if disagreements:
        failures.append(f"oracle disagreements: {disagreements}")
    if report.get("publications", 0) == 0:
        failures.append("zero publications recorded")
    if report.get("volunteer_events", 0) == 0:
        failures.append("zero volunteer events recorded")
    if report.get("runner_error"):
        failures.append(f"runner error: {redact(report['runner_error'])}")
    return failures


def write_report(path: Path, report: Dict[str, Any]) -> None:
    """Atomically write a soak JSON report so a killed process never leaves a torn file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def rss_mb(pid: int) -> Optional[float]:
    """Resident memory of a process in MB on Linux (/proc), Windows (GetProcessMemoryInfo) and macOS (ps)."""
    try:
        if sys.platform.startswith("linux"):
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
            return None
        if sys.platform == "win32":
            return _rss_windows(pid)
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
        return round(int(out.stdout.strip()) / 1024, 1) if out.stdout.strip() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _rss_windows(pid: int) -> Optional[float]:
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000 | 0x0010, False, pid)  # QUERY_LIMITED_INFORMATION | VM_READ
    if not handle:
        return None
    try:
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        ok = kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        return round(counters.WorkingSetSize / (1024 * 1024), 1) if ok else None
    finally:
        kernel32.CloseHandle(handle)


def tree_dirty_except(out_dir: Optional[Path], fallback: Optional[bool]) -> Optional[bool]:
    """Is the checkout changed, not counting the soak's own output folder when it sits inside the checkout?

    Running the soak from a clone with --out inside it makes git list that folder as untracked; that is the
    run's own report, not a change to the code being soaked.
    """
    try:
        done = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True,
                              timeout=10)
    except (OSError, subprocess.SubprocessError):
        return fallback
    if done.returncode != 0:
        return fallback
    skip = None
    if out_dir is not None:
        try:
            skip = Path(out_dir).resolve().relative_to(ROOT.resolve()).as_posix().rstrip("/") + "/"
        except ValueError:
            skip = None
    lines = [ln for ln in done.stdout.splitlines() if ln.strip()]
    return any(not (skip and ln[3:].strip('"').startswith(skip) and ln.startswith("??")) for ln in lines)


def judge_screen(desk_kind: str, oracle: Any, door: str, start: float, end: float) -> str:
    """Compare the desk's screen state with the oracle over the window in which the desk read its own clock.

    The desk computes a screen's state at some instant between the start and end of the state request; the
    oracle is asked at both ends. Thresholds (8 s, 30 s) are far apart compared with one request, so the two
    ends cover every state the desk could legitimately have reported. Returns "agree" (same at the end),
    "boundary" (matches only the start: an age crossed a threshold during the read) or "disagree".
    """
    if desk_kind == oracle.state(door, end):
        return "agree"
    if desk_kind == oracle.state(door, start):
        return "boundary"
    return "disagree"


class SoakRunner:
    """Drives one server instance through polling, publishing, volunteer actions, restarts and sampling."""

    def __init__(self, data_dir: Path, ev: str, bindings: dict, day: datetime, doors_count: int, seed: int,
                 sample_every: float, mode: str, expected_restarts: int):
        self.data_dir = data_dir
        self.ev = ev
        self.day = day
        self.doors_count = doors_count
        self.rng = random.Random(seed)
        self.sample_every = sample_every
        self.mode = mode
        self.expected_restarts = expected_restarts
        self.server = Server(data_dir)
        self.port = self.server.port
        status, link = self.server.call("POST", f"/api/events/{ev}/volunteer-link", {})
        if status != 200:
            raise RuntimeError(f"volunteer-link failed: {status}")
        self.vol_token = link["url"].split("token=")[1]
        self.doors = {d: HeadlessDoor(f"http://127.0.0.1:{self.port}", ev, d, tok, b)
                      for d, (b, tok) in bindings.items()}
        self.oracle = Oracle({d: True for d in self.doors}, epoch="unknown")
        for d, (b, _) in bindings.items():
            self.oracle.on_rebind(d, b)
        self.actors = sorted({OPERATOR, VOLUNTEER} | {c.actor for c in self.doors.values()})
        self.samples: List[Dict[str, Any]] = []
        self.restarts: List[Dict[str, Any]] = []
        self.latencies: List[float] = []
        self.errors: List[str] = []
        self.doors_seen: set = set()
        self.doors_polled_sample: set = set()
        self.sheets: List[Tuple[str, str]] = []
        self.paused_until: Dict[str, float] = {}
        self.closed_slots: set = set()
        self.publications = 0
        self.volunteer_events = 0
        self.last_published = 1
        self.lost = 0
        self.state_reads = 0
        self.failed_state_reads = 0
        self.comparisons = 0
        self.boundary_agreements = 0  # matched the oracle only at the start of the desk's read window
        self.sample_state_reads = 0
        self.sample_failed_state = 0
        self.sample_comparisons = 0
        self.failed_writes = 0
        self.planner_refusals = 0
        self.missed_samples = 0
        self.disagreements_sample = 0
        self.disagreements_list: List[Dict[str, Any]] = []
        self.last_card_meta: Dict[str, Tuple[str, int, int]] = {}
        self.last_ack_issued_t: Dict[str, float] = {}
        self.epoch_gen = 0
        self.checkpoint_path: Optional[Path] = None
        self.checkpoint_duration: float = 0.0
        self.first_failure: Optional[str] = None
        self.seen_epoch: Optional[str] = None
        self.t0 = time.monotonic()

    def set_checkpoint(self, path: Path, requested_duration: float) -> None:
        self.checkpoint_path = path
        self.checkpoint_duration = requested_duration

    def _note_error(self, msg: str) -> None:
        clean = redact(msg)
        if self.first_failure is None:
            self.first_failure = clean
        self.errors.append(clean)

    def poll_round(self) -> None:
        now = time.monotonic()
        for d, client in self.doors.items():
            if self.paused_until.get(d, 0) > now:
                continue
            try:
                t_card_start = time.monotonic()
                base = f"/api/doors/{self.ev}/{d}"
                status, card = client._call("GET", f"{base}/card?binding={client.binding}&token={client.token}")
                t_card_end = time.monotonic()
                if status != 200:
                    raise RuntimeError(f"card {status}")
                if card["epoch"] != self.seen_epoch:
                    self.seen_epoch = card["epoch"]
                    self.epoch_gen += 1
                    self.oracle.on_restart(self.seen_epoch)
                    print(f"[soak] epoch t={round(t_card_end - self.t0, 1)} gen={self.epoch_gen} "
                          f"epoch={self.seen_epoch}", flush=True)
                self.last_card_meta[d] = (card["epoch"], card["serve_seq"], card["door_rev"])
                self.oracle.on_issue(d, client.binding, card["epoch"], card["serve_seq"], card["door_rev"],
                                     t_card_end)
                receipt = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
                receipt["binding"] = client.binding
                st, rbody = client._call("POST", f"{base}/receipt", receipt, {"X-Door-Token": client.token})
                t_receipt_end = time.monotonic()
                verdict = receipt_verdict(st, rbody, card)
                predicted = self.oracle.on_receipt(
                    d, client.binding, card["epoch"], card["serve_seq"], card["door_rev"], True, t_receipt_end
                )
                observed = verdict == "counted"
                if predicted != observed:
                    self.disagreements_sample += 1
                    rec = {
                        "kind": "verdict_mismatch", "door": d,
                        "predicted": predicted, "observed": observed, "verdict": verdict,
                        "epoch_gen": self.epoch_gen, "epoch": card["epoch"],
                        "serve_seq": card["serve_seq"], "door_rev": card["door_rev"],
                        "t_card_start": round(t_card_start - self.t0, 3),
                        "t_card_end": round(t_card_end - self.t0, 3),
                        "t_receipt_end": round(t_receipt_end - self.t0, 3),
                    }
                    self.disagreements_list.append(rec)
                    if self.first_failure is None:
                        self.first_failure = (f"receipt verdict mismatch at {d}: "
                                              f"predicted={predicted} verdict={verdict}")
                if not observed:
                    raise RuntimeError(f"receipt verdict {verdict}")
                self.last_ack_issued_t[d] = t_card_end
                self.latencies.append(t_receipt_end - t_card_start)
                self.doors_seen.add(d)
                self.doors_polled_sample.add(d)
            except Exception as exc:  # noqa: BLE001 - counted and reported, never hidden
                self._note_error(f"{d}: {exc}")
        self.compare_state()

    def compare_state(self) -> None:
        self.state_reads += 1
        self.sample_state_reads += 1
        state_start = time.monotonic()
        try:
            status, state = self.server.call("GET", f"/api/events/{self.ev}/state")
        except Exception as exc:  # noqa: BLE001 - counted explicitly
            self.failed_state_reads += 1
            self.sample_failed_state += 1
            self._note_error(f"state GET failed: {exc}")
            return
        state_end = time.monotonic()
        if status != 200:
            self.failed_state_reads += 1
            self.sample_failed_state += 1
            self._note_error(f"state GET returned {status}")
            return
        self.oracle.on_publish({x["door"]: x["update"] for x in state["doors"] if x["door"] in self.doors})
        for x in state["doors"]:
            d = x["door"]
            if d in self.doors:
                self.comparisons += 1
                self.sample_comparisons += 1
                desk_kind = x["screen"]["kind"]
                expected = self.oracle.state(d, state_end)
                verdict = judge_screen(desk_kind, self.oracle, d, state_start, state_end)
                if verdict == "boundary":
                    self.boundary_agreements += 1  # the desk read its clock earlier in the same 0.2 s window
                elif verdict == "disagree":
                    self.disagreements_sample += 1
                    ep, seq, crev = self.last_card_meta.get(d, (self.seen_epoch, None, x.get("reported_rev")))
                    issued_t = self.last_ack_issued_t.get(d)
                    age_lo = (state_start - issued_t) if issued_t is not None else None
                    age_hi = (state_end - issued_t) if issued_t is not None else None
                    ambiguous = (
                        age_lo is not None and age_hi is not None
                        and any(age_lo <= th <= age_hi for th in (8.0, 10.0, 30.0))
                    )
                    rec = {
                        "kind": "state_mismatch", "door": d,
                        "desk": x["screen"]["kind"], "oracle": expected,
                        "epoch_gen": self.epoch_gen, "epoch": ep, "serve_seq": seq, "door_rev": crev,
                        "required_rev": x.get("required_rev"), "reported_rev": x.get("reported_rev"),
                        "last_ack_age_s": round(age_hi, 3) if age_hi is not None else None,
                        "state_start": round(state_start - self.t0, 3),
                        "state_end": round(state_end - self.t0, 3),
                        "paused": self.paused_until.get(d, 0) > state_end,
                        "timing_ambiguous": ambiguous,
                        "event_time": state.get("event_time"), "check_t": round(state_end - self.t0, 3),
                    }
                    self.disagreements_list.append(rec)
                    if self.first_failure is None:
                        self.first_failure = (f"oracle disagreement at {d}: desk={x['screen']['kind']} "
                                              f"oracle={expected}")

    def do_restart(self) -> None:
        self.server.kill()
        down = time.monotonic()
        self.server = Server(self.data_dir, self.port)
        rec = {"t": round(time.monotonic() - self.t0, 1), "down_s": round(time.monotonic() - down, 2)}
        self.restarts.append(rec)
        print(f"[soak] restart t={rec['t']} down_s={rec['down_s']} epoch=pending_next_poll", flush=True)
        status, state = self.server.call("GET", f"/api/events/{self.ev}/state")
        self.state_reads += 1
        self.sample_state_reads += 1
        if status != 200:
            self.failed_state_reads += 1
            self.sample_failed_state += 1
            self._note_error(f"post-restart state GET returned {status}")
            return
        if state["head"] < self.last_published:
            self.lost += 1
            self._note_error(f"lost publication after restart: head={state['head']} < {self.last_published}")

    def do_publish(self, deterministic: bool = False) -> None:
        if deterministic:
            room, slot_idx = sorted(self.doors)[0], 2
        else:
            open_pairs = [(rm, k) for rm in sorted(self.doors) for k in range(2, 9)
                          if (rm, k) not in self.closed_slots]
            if not open_pairs:
                return
            room, slot_idx = self.rng.choice(open_pairs)
        slot = self.day + timedelta(minutes=45 * slot_idx)
        end = slot + timedelta(minutes=40)
        body = {"closures": [{"room": room, "start": slot.isoformat(), "end": end.isoformat()}]}
        status, prev = self.server.call("POST", f"/api/events/{self.ev}/preview", body)
        if status != 200:
            self.failed_writes += 1
            self._note_error(f"preview failed: {status} {prev}")
            return
        if prev["outcome"]["kind"] not in ("plan_minimal", "plan_unproven"):
            self.planner_refusals += 1
            return
        idem = f"soak-{self.publications}-{time.monotonic_ns()}"
        status, res = self.server.call("POST", f"/api/events/{self.ev}/publish",
                                       {"preview_id": prev["id"], "idem_key": idem, "actor": OPERATOR})
        if status != 200 or res.get("kind") not in ("ok", "duplicate"):
            self.failed_writes += 1
            self._note_error(f"publish failed: {status} {res}")
            return
        if res["kind"] == "ok":
            self.closed_slots.add((room, slot_idx))
            self.publications += 1
            self.last_published = res["revision"]
        status, sheet = self.server.call("POST", f"/api/events/{self.ev}/sheets", {"door": room})
        if status != 200:
            self.failed_writes += 1
            self._note_error(f"sheet create failed: {status}")
            return
        raw_page = self.server.call("GET", sheet["url"])[1]
        page = raw_page.decode("utf-8") if isinstance(raw_page, bytes) else str(raw_page)
        code = page.split('class="sheet-code">')[1].split("<")[0]
        self.sheets.append((sheet["sheet_id"], code))

    def do_volunteer_round(self) -> None:
        if not self.sheets:
            return
        sid, code = self.sheets.pop(0)
        for action in ("posted", "removed"):
            payload = {"sheet_id": sid, "action": action, "code": code, "actor": VOLUNTEER,
                       "idem_key": f"{sid}:{action}"}
            st, tasks = self.server.call_volunteer(f"/api/vol/{self.ev}/tasks", self.vol_token, None, method="GET")
            if st == 200 and isinstance(tasks, dict):
                obs = (tasks.get("sheet_versions") or {}).get(sid)
                if obs is not None:
                    payload["expected_version"] = obs
            st, body = self.server.call_volunteer(f"/api/vol/{self.ev}/sheet", self.vol_token, payload)
            if st == 200 and body.get("verdict") in ("recorded", "duplicate"):
                self.volunteer_events += 1
            else:
                self.failed_writes += 1
                self._note_error(f"volunteer {sid} {action}: {st} {body}")

    def take_sample(self) -> None:
        ms = sorted(x * 1000 for x in self.latencies)
        inv_ok = False
        try:
            st, inv = self.server.call("GET", f"/api/events/{self.ev}/invariants")
            inv_ok = (st == 200 and not inv.get("errors"))
            if not inv_ok:
                self._note_error(f"invariants failed: {st} {inv}")
        except Exception as exc:  # noqa: BLE001
            self._note_error(f"invariants GET failed: {exc}")
        self.samples.append({
            "t": round(time.monotonic() - self.t0, 1),
            "rss_mb": rss_mb(self.server.proc.pid),
            "db_mb": round((self.data_dir / "wrongdoor.db").stat().st_size / 2**20, 3),
            "p50_ms": round(statistics.median(ms), 2) if ms else None,
            "p95_ms": round(ms[int(0.95 * (len(ms) - 1))], 2) if ms else None,
            "polls": len(ms), "errors": len(self.errors), "error_messages": list(self.errors),
            "invariants_ok": inv_ok,
            "oracle_disagreements": self.disagreements_sample,
            "disagreements": list(self.disagreements_list),
            "state_reads": self.sample_state_reads,
            "failed_state_reads": self.sample_failed_state,
            "comparisons": self.sample_comparisons,
            "doors_polled": sorted(self.doors_polled_sample),
        })
        self.latencies.clear()
        self.errors.clear()
        self.doors_polled_sample.clear()
        self.disagreements_sample = 0
        self.disagreements_list.clear()
        self.sample_state_reads = 0
        self.sample_failed_state = 0
        self.sample_comparisons = 0
        print(f"[soak] {self.samples[-1]}", flush=True)
        if self.checkpoint_path is not None:
            write_report(self.checkpoint_path, self.build_report(self.checkpoint_duration, complete=False))

    def build_report(self, requested_duration: float, runner_error: Optional[str] = None,
                     complete: bool = True) -> Dict[str, Any]:
        g = git_state()
        out_dir = getattr(self, "checkpoint_path", None)
        return {
            "mode": self.mode, "commit": g.commit,
            "dirty": tree_dirty_except(out_dir.parent if out_dir is not None else None, g.dirty),
            "complete": complete,
            "started_utc": self.started.isoformat(timespec="seconds"),
            "stopped_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "hours": round(requested_duration / 3600, 4),
            "planned_s": round(requested_duration, 3),
            "elapsed_s": round(time.monotonic() - self.t0, 2),
            "doors": self.doors_count, "doors_seen": sorted(self.doors_seen),
            "expected_restarts": self.expected_restarts, "samples": self.samples,
            "restarts": self.restarts, "planned_outages": self.restarts,
            "publications": self.publications, "volunteer_events": self.volunteer_events,
            "lost_publications": self.lost, "state_reads": self.state_reads,
            "failed_state_reads": self.failed_state_reads, "comparisons": self.comparisons,
            "boundary_agreements": self.boundary_agreements,
            "failed_writes": self.failed_writes, "planner_refusals": self.planner_refusals,
            "missed_samples": self.missed_samples, "first_failure": self.first_failure,
            "runner_error": redact(runner_error) if runner_error else None,
            "actors": self.actors,
            "rss_note": "rss_mb is the server's resident memory (Linux /proc, Windows working set, macOS ps)",
            "simulated": "scripted operator and volunteer, simulated doors, one machine, serial polling",
        }

    def run_smoke(self) -> None:
        self.started = datetime.now(timezone.utc)
        self.poll_round()
        self.do_publish(deterministic=True)
        self.poll_round()
        self.do_volunteer_round()
        self.take_sample()
        self.do_restart()
        self.poll_round()
        self.take_sample()

    def run_long(self, duration: float, change_every: float, restart_every: float,
                 due_restarts: Optional[Tuple[float, ...]] = None) -> None:
        self.started = datetime.now(timezone.utc)
        schedule = restart_schedule(duration, restart_every) if due_restarts is None else due_restarts
        restart_idx = 0
        next_change = self.t0 + change_every
        next_sample = self.t0 + self.sample_every
        next_pause = self.t0 + 600
        while True:
            now = time.monotonic()
            elapsed = now - self.t0
            if elapsed >= duration:
                break
            if restart_idx < len(schedule) and elapsed >= schedule[restart_idx]:
                self.do_restart()
                restart_idx += 1
            if now >= next_change:
                self.do_publish(deterministic=False)
                next_change += change_every
            if self.sheets and self.rng.random() < 0.05:
                self.do_volunteer_round()
            if now >= next_pause:
                self.paused_until[self.rng.choice(sorted(self.doors))] = now + self.rng.uniform(30, 90)
                next_pause += 600
            self.poll_round()
            after_poll = time.monotonic()
            if after_poll >= next_sample:
                if after_poll - next_sample > self.sample_every:
                    self.missed_samples += 1
                self.take_sample()
                next_sample += self.sample_every
            time.sleep(2)
        if self.sheets:
            self.do_volunteer_round()
        self.take_sample()


def restart_schedule(duration_s: float, interval_s: float) -> Tuple[float, ...]:
    """Strictly interior restart deadlines in [0, duration_s), normalized to milliseconds."""
    if not math.isfinite(duration_s) or duration_s <= 0:
        raise ValueError("duration must be finite and positive")
    if not math.isfinite(interval_s) or interval_s < 0:
        raise ValueError("restart interval must be finite and non-negative")
    if interval_s == 0:
        return ()
    dur_ms = round(duration_s * 1000)
    int_ms = round(interval_s * 1000)
    if dur_ms <= 0 or int_ms <= 0:
        raise ValueError("duration and interval must be at least 1 ms")
    return tuple(ms / 1000.0 for ms in range(int_ms, dur_ms, int_ms))


def _output_path(out_arg: str, mode: str, commit: Optional[str]) -> Path:
    base = Path(out_arg)
    if mode == "smoke" and out_arg == "evidence":
        base = base / "smoke"
    base.mkdir(parents=True, exist_ok=True)
    short = (commit or "unknown")[:7]
    prefix = "soak-smoke" if mode == "smoke" else "soak"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return base / f"{prefix}-{short}-{stamp}.json"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hours", type=float, default=None)
    ap.add_argument("--minutes", type=float, default=None)
    ap.add_argument("--smoke", action="store_true", help="deterministic short smoke run with forced restart")
    ap.add_argument("--doors", type=int, default=20)
    ap.add_argument("--change-every", type=float, default=300)
    ap.add_argument("--restart-every", type=float, default=3600)
    ap.add_argument("--sample-every", type=float, default=60)
    ap.add_argument("--out", default="evidence")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    mode = "smoke" if a.smoke else "long"
    if a.doors <= 0 or not math.isfinite(a.change_every) or a.change_every <= 0 \
            or not math.isfinite(a.sample_every) or a.sample_every <= 0 \
            or not math.isfinite(a.restart_every) or a.restart_every < 0:
        print("invalid soak interval or door count", file=sys.stderr)
        return 2
    if a.smoke:
        duration = 0.0
        due_restarts: Tuple[float, ...] = ()
        expected_restarts = 1
    else:
        if a.hours is None and a.minutes is None:
            duration = 6 * 3600.0
        else:
            hrs = 0.0 if a.hours is None else a.hours
            mins = 0.0 if a.minutes is None else a.minutes
            if not math.isfinite(hrs) or not math.isfinite(mins) or hrs < 0 or mins < 0:
                print("hours and minutes must be finite and non-negative", file=sys.stderr)
                return 2
            duration = mins * 60.0 + hrs * 3600.0
        try:
            due_restarts = restart_schedule(duration, a.restart_every)
        except ValueError as exc:
            print(f"invalid schedule: {exc}", file=sys.stderr)
            return 2
        expected_restarts = len(due_restarts)
    runner: Optional[SoakRunner] = None
    runner_error: Optional[str] = None
    report: Dict[str, Any] = {}
    path: Optional[Path] = None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        data_dir = Path(tmp) / "data"
        try:
            ev, bindings, day = build_event(data_dir, a.doors)
            runner = SoakRunner(data_dir, ev, bindings, day, a.doors, a.seed, a.sample_every, mode,
                                expected_restarts)
            path = _output_path(a.out, mode, git_state().commit)
            runner.set_checkpoint(path, duration)
            if a.smoke:
                runner.run_smoke()
            else:
                runner.run_long(duration, a.change_every, a.restart_every, due_restarts=due_restarts)
        except Exception as exc:  # noqa: BLE001 - still save artifact before exiting nonzero
            runner_error = f"{type(exc).__name__}: {redact(exc)}"
        finally:
            if runner is not None:
                report = runner.build_report(duration, runner_error, complete=(runner_error is None))
                runner.server.kill()
            else:
                g = git_state()
                report = {"mode": mode, "commit": g.commit, "dirty": g.dirty, "complete": False,
                          "stopped_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                          "doors": a.doors, "samples": [], "restarts": [], "runner_error": runner_error}
    if path is None:
        path = _output_path(a.out, mode, report.get("commit"))
    failures = evaluate_soak(report)
    report["validation_errors"] = failures
    report["passed"] = (report.get("complete") is True) and (not failures)
    write_report(path, report)
    print(f"wrote {path}")
    for msg in failures:
        print(f"SOAK FAIL: {msg}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    os.environ.pop("WRONGDOOR_FAULT", None)
    raise SystemExit(main())
