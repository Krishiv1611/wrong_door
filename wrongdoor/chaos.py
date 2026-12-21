"""python -m wrongdoor chaos: kill the real server at random while doors and a volunteer keep working, then audit.

A seeded run against a real server process: four door clients poll and report over HTTP, the desk publishes
schedule changes and issues sheets, a volunteer posts and removes them, and a separate thread kills the server
process with no warning (SIGKILL on POSIX, TerminateProcess on Windows) at seeded times, including in the
middle of a request. After each kill the server is restarted on the same port and interrupted work is retried
with the same idempotency key. At the end the doors catch up, old paper comes down, and a checklist recomputes
every rule from the database and the desk's own reports. Exit 0 = every check passed, 1 = a check failed,
2 = bad arguments. The kill schedule and the order of actions are fixed by the seed; exact timings vary,
because real processes race.
"""
from __future__ import annotations

import importlib
import math
import random
import re
import sqlite3
import statistics
import sys
import tempfile
import threading
import time
from http.client import HTTPException
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, TextIO, Tuple

from wrongdoor import drillscript
from wrongdoor.loadgen import receipt_verdict

LIST_SLOTS = ("11:00", "11:30", "12:00", "13:00", "14:00", "15:00", "16:00")


class _Run:
    """One chaos run: the server, the clients' view of what was accepted, and what the checks found."""

    def __init__(self, seed: int, duration_s: float, data: Path, out: TextIO):
        self.rng = random.Random(seed)
        self.duration_s, self.data, self.out = duration_s, data, out
        self.srv = drillscript._Server(data, port=0)
        self.port = self.srv.port
        self.ev = self.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        self.doors = {d["door"]: d for d in self.call("POST", f"/api/events/{self.ev}/wall", {}, operator=True)[1]
                      ["doors"]}
        link = self.call("POST", f"/api/events/{self.ev}/volunteer-link", {}, operator=True)[1]["url"]
        self.vol = {"X-Volunteer-Token": link.split("token=")[1]}
        self.accepted: Dict[str, int] = {}           # publish idempotency key -> revision the server returned
        self.closed_slots: set = set()
        self.sheets: List[Dict[str, Any]] = []        # {sheet_id, code, door, posted, removed}
        self.kills = 0
        self.recoveries: List[Dict[str, float]] = []
        self.reported_since_restart: set[str] = set()
        self.violations: List[str] = []
        self.dead_epoch_counts: List[str] = []
        self.unsent: Dict[str, Dict[str, Any]] = {}  # door -> a card fetched but not yet reported
        self.naive_early = 0
        self.old_receipts: Dict[str, Dict[str, Any]] = {}  # door -> a receipt from an earlier server process
        self.probes = 0
        self.accepted_bad: List[str] = []
        self.samples = 0
        self.refusals = 0
        self.lock = threading.Lock()
        self.observer = None
        self.state_window = (0.0, 0.0)

    # ------------------------------------------------------------------ the server, and surviving its death
    def call(self, method: str, path: str, body: Any = None, operator: bool = False,
             headers: Optional[Dict[str, str]] = None) -> Tuple[int, Any]:
        return self.srv.call(method, path, body, headers=headers, operator=operator)

    def kill(self) -> None:
        with self.lock:
            if self.srv.proc.poll() is None:
                self.srv.proc.kill()
                self.kills += 1
                self.killed_at = time.monotonic()

    def restart_if_dead(self) -> bool:
        with self.lock:
            if self.srv.proc.poll() is None:
                return False
            killed_at = getattr(self, "killed_at", time.monotonic())
            self.srv.stop()
            if self.observer is not None:
                self.observer.read_facts()
            self.old_receipts, self.unsent = dict(self.unsent), {}  # cards the signs got but never reported
            self.srv = drillscript._Server(self.data, port=self.port)
            healthy = time.monotonic()
            self.observe_epoch()
        self.recoveries.append({"to_health_s": healthy - killed_at, "killed_at": killed_at})
        self.reported_since_restart.clear()
        self.check_restart_forgets_reports()
        return True

    def observe_epoch(self) -> None:
        if self.observer is not None:
            door, pair = next(iter(self.doors.items()))
            query = f"binding={pair['binding']}&token={pair['token']}"
            status, card = self.call("GET", f"/api/doors/{self.ev}/{door}/card?{query}")
            if status != 200:
                raise RuntimeError(f"could not observe the new epoch: HTTP {status}")
            self.observer.start_epoch(card["epoch"])

    def safely(self, fn: Callable[[], Any]) -> Any:
        """Retry a client action after a transport failure, restarting the server if it died."""
        for _attempt in range(3):
            try:
                return fn()
            except (OSError, HTTPException):
                time.sleep(0.05)
                self.restart_if_dead()
        return None

    # ------------------------------------------------------------------ what the desk, doors and volunteer do
    def publish_change(self) -> None:
        rooms = sorted(self.doors)
        options = [(r, s) for r in rooms for s in LIST_SLOTS if (r, s) not in self.closed_slots]
        if not options:
            return
        room, slot = self.rng.choice(options)
        start = f"2025-02-01T{slot}:00+01:00"
        hh, mm = int(slot[:2]), int(slot[3:])
        end = f"2025-02-01T{hh + (mm + 30) // 60:02d}:{(mm + 30) % 60:02d}:00+01:00"
        body = {"closures": [{"room": room, "start": start, "end": end}], "demands": {}}
        key = f"chaos-{len(self.accepted)}-{self.rng.randrange(10 ** 9)}"
        preview_id: Optional[str] = None

        def attempt() -> None:
            nonlocal preview_id
            # Reuse the first preview on retry so a lost publish reply reconciles via the same idempotency key
            # instead of generating a second preview against the new head and tripping a 409 digest conflict.
            if preview_id is None:
                st, prev = self.call("POST", f"/api/events/{self.ev}/preview", body, operator=True)
                if st != 200 or prev.get("outcome", {}).get("kind") not in ("plan_minimal", "plan_unproven"):
                    self.refusals += 1
                    self.closed_slots.add((room, slot))
                    return
                preview_id = prev["id"]
            st, res = self.call("POST", f"/api/events/{self.ev}/publish",
                                {"preview_id": preview_id, "idem_key": key}, operator=True)
            if st == 200 and res.get("kind") in ("ok", "duplicate"):
                self.accepted[key] = res["revision"]
                self.closed_slots.add((room, slot))
            elif st == 409:
                self.refusals += 1  # someone else's change landed first; the desk previews again next time
        self.safely(attempt)

    def issue_sheet(self) -> None:
        door = self.rng.choice(sorted(self.doors))

        def attempt() -> None:
            st, sheet = self.call("POST", f"/api/events/{self.ev}/sheets", {"door": door}, operator=True)
            if st != 200:
                return
            st, page = self.call("GET", sheet["url"], operator=True)
            text = page.decode("utf-8") if isinstance(page, bytes) else str(page)
            m = re.search(r'class="sheet-code"[^>]*>([^<]+)<', text)
            if m:
                self.sheets.append({"sheet_id": sheet["sheet_id"], "code": m.group(1).strip(), "door": door,
                                    "up": False})
        self.safely(attempt)

    def volunteer(self, sheet: Dict[str, Any], action: str) -> None:
        if self.rng.random() < 0.25:
            self.wrong_code(sheet, action)

        def attempt() -> None:
            st, tasks = self.call("GET", f"/api/vol/{self.ev}/tasks", headers=self.vol)
            ver = (tasks.get("sheet_versions") or {}).get(sheet["sheet_id"]) if st == 200 else None
            # One key per observed posting (like the real volunteer view): a retry after a lost reply reuses it,
            # a new report about a later posting gets a new one.
            payload: Dict[str, Any] = {"sheet_id": sheet["sheet_id"], "action": action, "code": sheet["code"],
                                       "actor": "chaos volunteer", "idem_key": f"{sheet['sheet_id']}-{action}-v{ver}"}
            if ver is not None:
                payload["expected_version"] = ver
            st, res = self.call("POST", f"/api/vol/{self.ev}/sheet", payload, headers=self.vol)
            if st == 200 and res.get("verdict") in ("recorded", "duplicate"):
                sheet["up"] = res.get("current_action", action) == "posted"
        self.safely(attempt)

    def wrong_code(self, sheet: Dict[str, Any], action: str) -> None:
        """A volunteer types the wrong check code: it must be refused, whatever the action."""
        def attempt() -> None:
            self.probes += 1
            bad = "ZZZZ" if sheet["code"].upper() != "ZZZZ" else "YYYY"
            payload = {"sheet_id": sheet["sheet_id"], "action": action, "code": bad, "actor": "chaos volunteer",
                       "idem_key": f"{sheet['sheet_id']}-{action}-bad-{self.rng.randrange(10 ** 6)}"}
            st, res = self.call("POST", f"/api/vol/{self.ev}/sheet", payload, headers=self.vol)
            if st == 200 and isinstance(res, dict) and res.get("verdict") == "recorded":
                self.accepted_bad.append(f"a wrong check code was accepted for {sheet['sheet_id']}")
        self.safely(attempt)

    def door_reports(self, door: str) -> bool:
        pair = self.doors[door]

        def attempt() -> bool:
            q = f"binding={pair['binding']}&token={pair['token']}"
            st, card = self.call("GET", f"/api/doors/{self.ev}/{door}/card?{q}")
            if st != 200:
                return False
            receipt = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
            receipt["binding"] = pair["binding"]
            path, hdr = f"/api/doors/{self.ev}/{door}/receipt", {"X-Door-Token": pair["token"]}
            st, body = self.call("POST", path, receipt, headers=hdr)
            counted = receipt_verdict(st, body, card) == "counted"
            if counted and self.recoveries:
                self.reported_since_restart.add(door)
                if len(self.reported_since_restart) == len(self.doors):
                    self.record_recovery_time("to_all_reports_s")
            # Misbehaving signs, as real ones do. Each must never count as a fresh report.
            if counted and self.rng.random() < 0.3:
                self.probe("the same receipt sent twice", path, dict(receipt), hdr)
            old = self.old_receipts.pop(door, None)
            if old is not None and old["epoch"] != receipt["epoch"]:
                self.probe("a receipt for a card fetched before the restart", path, old, hdr)
            if self.rng.random() < 0.4:  # fetch a fresh card but do not report it (yet)
                st2, card2 = self.call("GET", f"/api/doors/{self.ev}/{door}/card?{q}")
                if st2 == 200:
                    unsent = {k: card2[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
                    unsent["binding"] = pair["binding"]
                    if self.rng.random() < 0.5:
                        forged = dict(unsent, fingerprint="0" * len(str(unsent["fingerprint"])),
                                      door_rev=unsent["door_rev"] + 1)
                        self.probe("a receipt for a card it was never sent", path, forged, hdr)
                    else:
                        self.unsent[door] = unsent  # if the server dies now, this card is from a dead process
            return counted
        return bool(self.safely(attempt))

    def probe(self, what: str, path: str, receipt: Dict[str, Any], hdr: Dict[str, str]) -> None:
        self.probes += 1
        st, body = self.call("POST", path, receipt, headers=hdr)
        if st == 200 and isinstance(body, dict) and body.get("verdict") == "counted":
            self.accepted_bad.append(f"{what} was counted ({receipt.get('door_rev')}, {path.split('/')[-2]})")

    # ------------------------------------------------------------------ the rules, recomputed from what the desk shows
    def state(self) -> Optional[Dict[str, Any]]:
        before = time.monotonic()
        res = self.safely(lambda: self.call("GET", f"/api/events/{self.ev}/state", operator=True))
        self.state_window = (before, time.monotonic())
        return res[1] if res and res[0] == 200 else None

    def check_rule(self, st: Dict[str, Any]) -> None:
        self.samples += 1
        agrees_with_oracle = self.observer is None or self.observer.check_state(st, *self.state_window)
        expected = (all(not d["affected"] or d["covered"] for d in st["doors"])
                    and not any(d["paper"]["stale"] for d in st["doors"]))
        if st["closed"] == expected and agrees_with_oracle:
            self.record_recovery_time("to_matching_verdict_s")
        if st["closed"]:
            for d in st["doors"]:
                if d["affected"] and not d["covered"]:
                    self.violations.append(f"closed while {d['door']} was not covered (rev {d['reported_rev']} "
                                           f"of {d['required_rev']})")
                if d["paper"]["stale"]:
                    self.violations.append(f"closed while old sheet {d['paper']['stale']} was up at {d['door']}")
        naive = st.get("naive_comparison") or {}
        if naive.get("naive_closed") and not st["closed"]:
            self.naive_early += 1

    def record_recovery_time(self, name: str) -> None:
        if self.recoveries:
            recovery = self.recoveries[-1]
            recovery.setdefault(name, time.monotonic() - recovery["killed_at"])

    def check_restart_forgets_reports(self) -> None:
        st = self.state()
        if st is None:
            return
        self.check_rule(st)
        for d in st["doors"]:
            if d["affected"] and d["screen"]["kind"] == "current":
                self.dead_epoch_counts.append(f"{d['door']} still counted current right after a restart")

    # ------------------------------------------------------------------ the run
    def run(self) -> None:
        stop = time.monotonic() + self.duration_s
        kill_times = sorted(self.rng.uniform(1.5, max(2.0, self.duration_s - 1.0))
                            for _ in range(max(1, int(self.duration_s // 5))))
        started = time.monotonic()

        def killer() -> None:
            for at in kill_times:
                time.sleep(max(0.0, started + at - time.monotonic()))
                self.kill()
        threading.Thread(target=killer, daemon=True).start()
        while time.monotonic() < stop:
            choice = self.rng.random()
            if choice < 0.25:
                self.publish_change()
            elif choice < 0.4:
                self.issue_sheet()
            elif choice < 0.55 and self.sheets:
                self.volunteer(self.rng.choice(self.sheets), self.rng.choice(("posted", "removed")))
            else:
                for door in sorted(self.doors):
                    self.door_reports(door)
            st = self.state()
            if st is not None:
                self.check_rule(st)
        time.sleep(0.2)
        self.restart_if_dead()

    def settle(self) -> Optional[Dict[str, Any]]:
        """No more kills: every door catches up, every posted sheet comes down; the incident must then close."""
        # A report saved just before a kill may never have been answered, so the volunteer goes by what the
        # desk says is posted, as a real one would read the task list, not by what it remembers sending.
        st = self.state()
        posted = {sid for d in (st or {}).get("doors", []) for sid in d["paper"]["posted"]}
        for sheet in self.sheets:
            if sheet["up"] or sheet["sheet_id"] in posted:
                self.volunteer(sheet, "removed")
        for _ in range(40):
            for door in sorted(self.doors):
                self.door_reports(door)
            st = self.state()
            if st is not None:
                self.check_rule(st)
                if st["closed"]:
                    return st
            time.sleep(0.1)
        return st


def _recovery_line(recs: List[Dict[str, float]], key: str, label: str) -> str:
    if not recs:
        return "no restarts"
    secs = [r[key] for r in recs if key in r]
    if not secs:
        return f"{label}: no observations (0/{len(recs)} restarts)"
    med = statistics.median(secs)
    return (f"{label}: min {min(secs):.2f} s, median {med:.2f} s, max {max(secs):.2f} s "
            f"({len(secs)}/{len(recs)} restarts observed)")


def shrink(seed: int, unsafe: str, actions: list) -> list:
    """Keep only actions necessary to reproduce the same seeded failure."""
    from wrongdoor.chaos_shrink import shrink_trace

    return shrink_trace(seed, unsafe, actions)


def _audit_run(db: Path, event: str):
    from wrongdoor import tamper

    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        saved = dict(con.execute("SELECT idem_key, COUNT(*) FROM revisions WHERE event_id=? AND idem_key "
                                 "LIKE 'chaos-%' GROUP BY idem_key", (event,)).fetchall())
    finally:
        con.close()
    try:
        code, report = tamper._auditor().audit(str(db))
    except tamper.NotAllowed as exc:
        code, report = None, [str(exc)]
    return saved, code, report


def run(seed: int, duration_s: float, out: TextIO = sys.stdout, totals: Optional[Dict[str, int]] = None) -> int:
    """One chaos run; prints the checklist and returns 0 (all pass) or 1 (a check failed)."""
    if not math.isfinite(duration_s) or duration_s <= 0 or duration_s > 24 * 3600:
        print("--duration must be between 1 and 86400 seconds.", file=sys.stderr)
        return 2
    try:
        oracle_type = importlib.import_module("tools.chaos_oracle").ChaosOracle
    except ModuleNotFoundError:
        print("Chaos with the independent oracle needs a checkout or the release ZIP.", file=sys.stderr)
        return 2
    started = time.monotonic()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        data = Path(tmp) / "data"
        r = _Run(seed, duration_s, data, out)
        print(f"chaos run, seed {seed}, {duration_s:g} s, {len(r.doors)} doors; desk: "
              f"http://127.0.0.1:{r.port}/desk#k=<redacted>", file=out, flush=True)
        try:
            oracle = oracle_type(data / "wrongdoor.db", r.ev, r.doors)
            r.observer = oracle
            r.observe_epoch()
            r.run()
            final = r.settle()
            head = final["head"] if final else None
        finally:
            r.srv.stop()
        saved, code, report = _audit_run(data / "wrongdoor.db", r.ev)
    twice = sorted(k for k, n in saved.items() if n != 1)
    missing = sorted(k for k in r.accepted if k not in saved)
    last = max(r.accepted.values()) if r.accepted else 1
    checks = [
        ("every accepted publish saved exactly once", not twice and not missing,
         f"{len(r.accepted)} accepted, {len(saved)} in the history; twice: {twice or 'none'}; missing: "
         f"{missing or 'none'}"),
        ("the last accepted update is the one published", head == last, f"head {head}, last accepted {last}"),
        ("closed only when the rule held", not r.violations,
         f"{r.samples} desk readings; violations: {r.violations[:3] or 'none'}"),
        ("bad input from signs and volunteers is never counted", not r.accepted_bad,
         f"{r.probes} misbehaving requests (repeats, forged cards, pre-restart receipts, wrong codes); "
         f"accepted: {r.accepted_bad[:3] or 'none'}"),
        ("a restart forgets every screen report", not r.dead_epoch_counts,
         f"{len(r.recoveries)} restarts; {r.dead_epoch_counts[:3] or 'no door counted from before a restart'}"),
        ("closed at the end, after doors reported and old paper came down", bool(final and final["closed"]),
         "final verdict closed" if final and final["closed"] else
         f"final verdict open; the desk says: {(final or {}).get('actions', ['no state'])[:3]}"),
        ("independent auditor passes on the final database", code == 0,
         (report[-1] if report else "no report") if code is not None else report[0]),
    ]
    print(f"  kills: {r.kills}; {_recovery_line(r.recoveries, 'to_health_s', 'kill to healthy again')}", file=out)
    print(f"  {_recovery_line(r.recoveries, 'to_all_reports_s', 'kill to all doors reported')}", file=out)
    print(f"  {_recovery_line(r.recoveries, 'to_matching_verdict_s', 'kill to matching verdict')}", file=out)
    print(f"  publishes accepted: {len(r.accepted)}, refused or superseded: {r.refusals}; sheets issued: "
          f"{len(r.sheets)}", file=out)
    print(f"  naive status board closed too early: {r.naive_early} of {r.samples} readings (Wrong Door: 0)", file=out)
    print(f"  Independent oracle: {oracle.comparisons} comparisons, {len(oracle.disagreements)} disagreements",
          file=out)
    for disagreement in oracle.disagreements[:3]:
        print(f"  {disagreement}", file=out)
    for name, ok, evidence in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name:62} {evidence}", file=out)
    ok = all(c[1] for c in checks) and r.kills > 0 and oracle.comparisons > 0 and not oracle.disagreements
    if totals is not None:
        totals["kills"] += r.kills
        totals["disagreements"] += len(oracle.disagreements)
        totals["failed_checks"] += (sum(not c[1] for c in checks) + int(r.kills == 0)
                                    + int(not oracle.comparisons or bool(oracle.disagreements)))
    if r.kills == 0:
        print("  FAIL  no kill happened; run longer", file=out)
    print(f"{'PASS' if ok else 'FAIL'} in {time.monotonic() - started:.1f} s", file=out, flush=True)
    return 0 if ok else 1


def run_many(seed: int, duration_s: float, runs: int, out: TextIO = sys.stdout) -> int:
    if runs < 1:
        print("--runs must be positive.", file=sys.stderr)
        return 2
    totals = {"kills": 0, "disagreements": 0, "failed_checks": 0}
    failed = False
    for offset in range(runs):
        code = run(seed + offset, duration_s, out, totals)
        if code == 2:
            return code
        failed |= code != 0
    print(f"{runs} runs, {totals['kills']} kills, {totals['disagreements']} disagreements, "
          f"{totals['failed_checks']} failed checks", file=out)
    return int(failed)
