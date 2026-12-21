"""``python -m wrongdoor verify``: an ASCII scorecard of what was checked, and what was not.

Each section reports automated / passed / failed / skipped / unsupported, its time and its
first failure. A section that collects zero checks, or skips a required one, fails.
``--record`` writes stamped evidence files and refuses a dirty or uncommitted tree (K10).
"""
from __future__ import annotations

import io
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from wrongdoor import __version__, rules

ROOT = Path(__file__).resolve().parent.parent
LAST_LINE = ("Not covered here: browser rendering (see the Playwright CI job), printing, "
             "human comprehension (no study was run; see docs/LIMITS.md), video access.")

# Section -> test modules. Later tasks append sections here.
SECTION_TESTS: Dict[str, List[str]] = {
    "unit": ["tests.test_entrypoint", "tests.test_hygiene", "tests.test_rules", "tests.test_schedule",
             "tests.test_fixtures", "tests.test_store", "tests.test_repair", "tests.test_casebook",
             "tests.test_views", "tests.test_delivery", "tests.test_publish", "tests.test_web",
             "tests.test_http_integration", "tests.test_manual_changes", "tests.test_formats",
             "tests.test_reimport", "tests.test_static_site", "tests.test_review_fixes", "tests.test_leftovers",
             "tests.test_hardening", "tests.test_repo_hygiene", "tests.test_own_plan", "tests.test_naive_board",
             "tests.test_what_would_help", "tests.test_check_plan", "tests.test_baselines", "tests.test_heldout",
             "tests.test_code_quality", "tests.test_power_cut", "tests.test_supervisor",
             "tests.test_qr", "tests.test_dispatch",
             "tests.test_base_path", "tests.test_live",
             "tests.test_readme", "tests.test_check_trace", "tests.test_history_study",
             "tests.test_single_rule_control"],
    "history": ["tests.test_history", "tests.test_benchmark"],
    "roundtrip": ["tests.test_formats.RoundTripTests"],
    "api_doc": ["tests.test_api_doc"],
    "chain": ["tests.test_store.TamperTests"],
    "differential": ["tests.test_repair_differential"],
    "drills": ["tests.test_drills"],
    "e17_http": ["tests.test_e17_http"],
    "security": ["tests.test_security", "tests.test_hostile_http"],
    "wording": ["tests.test_desk"],
    "sequences": ["tests.test_sequences"],
    "audit": ["tests.test_audit_db"],
    "sabotage": ["tests.test_mutations"],
}
DEFAULT_SECTIONS = ["unit", "differential", "drills", "e17_http", "sequences", "history", "benchmark", "sweep",
                    "roundtrip", "api_doc", "chain", "audit", "sabotage", "load", "security", "wording"]
SEPARATE = ("tests.test_verify", "tests.test_judge", "tests.test_chaos", "tests.test_claims", "tests.test_soak",
            "tests.test_soak_evidence", "tests.test_make_gif", "tests.test_sweep", "tests.test_release",
            "tests.test_pages", "tests.test_scale", "tests.test_attack")
SIMULATED_SECTIONS = ("load", "sequences", "drills", "e17_http", "sweep")
_IN_VERIFY = False


@dataclass(frozen=True)
class GitState:
    commit: Optional[str]
    dirty: Optional[bool]


@dataclass(frozen=True)
class SectionResult:
    name: str
    automated: int
    passed: int
    failed: int
    skipped: int
    unsupported: int
    seconds: float
    first_failure: Optional[str]
    required_skips: int = 0
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VerifyReport:
    sections: Tuple[SectionResult, ...]
    ok: bool


def section_ok(s: SectionResult) -> bool:
    return s.automated > 0 and s.failed == 0 and s.required_skips == 0 and s.unsupported == 0


# ---------------------------------------------------------------- git and environment


def git_state(repo: Optional[Path] = None) -> GitState:
    where = str(repo or ROOT)
    try:
        commit = subprocess.run(["git", "-C", where, "rev-parse", "HEAD"], capture_output=True, text=True,
                                timeout=10)
        status = subprocess.run(["git", "-C", where, "status", "--porcelain"], capture_output=True, text=True,
                                timeout=10)
    except (OSError, subprocess.SubprocessError):
        return GitState(None, None)
    if commit.returncode != 0 or status.returncode != 0:
        return GitState(None, None)
    return GitState(commit.stdout.strip(), bool(status.stdout.strip()))


def header_line(g: GitState) -> str:
    tree = "unknown" if g.dirty is None else ("dirty" if g.dirty else "clean")
    return (f"wrongdoor {__version__} | commit {g.commit or 'unknown'} | tree {tree} | "
            f"Python {platform.python_version()} | SQLite {sqlite3.sqlite_version}")


# ---------------------------------------------------------------- running test sections


class _Counting(unittest.TextTestResult):
    pass


def _run_tests(name: str, modules: Sequence[str], repeats: int = 1) -> SectionResult:
    began = time.monotonic()
    if not (ROOT / "tests").is_dir():
        return SectionResult(name, 0, 0, 0, 0, 1, 0.0, "tests/ is not present in this copy")
    sys.path.insert(0, str(ROOT))
    automated = passed = failed = skipped = required = 0
    first: Optional[str] = None
    for _ in range(repeats):
        suite = unittest.defaultTestLoader.loadTestsFromNames(list(modules))
        sink = io.StringIO()
        with redirect_stdout(sink), redirect_stderr(sink):
            result = unittest.TextTestRunner(stream=sink, verbosity=0, resultclass=_Counting).run(suite)
        problems = result.failures + result.errors
        automated += result.testsRun
        failed += len(problems)
        skipped += len(result.skipped)
        required += sum(1 for _, why in result.skipped if not str(why).startswith("optional:"))
        passed += result.testsRun - len(problems) - len(result.skipped)
        if problems and first is None:
            test, trace = problems[0]
            last = [ln for ln in trace.strip().splitlines() if ln.strip()][-1]
            first = f"{test.id()}: {last}"
    return SectionResult(name, automated, passed, failed, skipped, 0, time.monotonic() - began, first, required)


def _load_schedule(doors: int) -> Tuple[Any, datetime, datetime]:
    """`doors` rooms of eight 40-minute talks, plus one spare room for the mid-run repair."""
    from wrongdoor.model import Room, Schedule, Session

    tz = timezone(timedelta(hours=1))
    start = datetime(2025, 2, 1, 9, 0, tzinfo=tz)
    rooms = {f"L{i:02d}": Room(f"L{i:02d}", f"Load room {i}", 200) for i in range(doors)}
    rooms["SPARE"] = Room("SPARE", "Spare room", 200)
    sessions = {}
    for i in range(doors):
        for k in range(8):
            g = f"load-{i:02d}-{k}"
            sessions[g] = Session(g, f"Load talk {i}.{k}", f"L{i:02d}", start + timedelta(minutes=45 * k),
                                  start + timedelta(minutes=45 * k + 40), demand=100, demand_kind="given")
    return Schedule(rooms, sessions), start, start + timedelta(minutes=60)


class _LoadRun:
    """Headless signs polling a real server for `seconds`, with one publish part-way through (E3)."""

    def __init__(self, store: Any, ev: str, start: datetime, event_now: datetime, seconds: float):
        self.store, self.ev, self.start, self.event_now, self.seconds = store, ev, start, event_now, seconds
        self.get_lats: List[float] = []
        self.cycle_lats: List[float] = []
        self.errors: List[str] = []
        self.poll_counts: Dict[str, int] = {}
        self.missed_polls = 0
        self.lock = threading.Lock()
        self.stop_at = time.monotonic() + seconds
        self.publish_at: Optional[float] = None

    def publish_mid_run(self) -> None:
        from wrongdoor import publish
        from wrongdoor.model import Closure

        try:
            time.sleep(min(1.0, max(0.2, self.seconds * 0.2)))
            cl = [Closure("L00", self.start + timedelta(minutes=90), self.start + timedelta(minutes=130), "load test")]
            p = publish.preview_closure(self.store, self.ev, cl, {}, self.event_now)
            # Stamp right before publish() so receipts written during commit are not filtered out as r["t"] < t0.
            started_pub = time.monotonic()
            res = publish.publish(self.store, self.ev, p.id, "load-pub", "load-pub", "load", self.event_now)
            if res.kind == "ok":
                self.publish_at = started_pub
            else:
                with self.lock:
                    self.errors.append(f"publish failed: {res.reason}")
        except Exception as exc:  # noqa: BLE001 - worker failures must never disappear silently
            with self.lock:
                self.errors.append(f"publish worker failed: {exc}")

    def poll(self, client: Any, offset: float, label: Optional[str] = None) -> None:
        key = label or str(getattr(client, "door", id(client)))
        with self.lock:
            self.poll_counts.setdefault(key, 0)
        try:
            time.sleep(offset)
            last_done: Optional[float] = None
            while time.monotonic() < self.stop_at:
                try:
                    get_s, cycle_s, _ = client.poll_cycle()
                    done = time.monotonic()
                    with self.lock:
                        self.get_lats.append(get_s)
                        self.cycle_lats.append(cycle_s)
                        self.poll_counts[key] = self.poll_counts.get(key, 0) + 1
                        if last_done is not None and (done - last_done) > rules.POLL_S * 2.5:
                            self.missed_polls += 1
                    last_done = done
                except Exception as exc:  # noqa: BLE001 - every failure is counted and reported
                    with self.lock:
                        self.errors.append(str(exc))
                time.sleep(rules.POLL_S)
        except Exception as exc:  # noqa: BLE001 - worker failures must never disappear silently
            with self.lock:
                self.errors.append(f"poll worker {key} failed: {exc}")

    def go(self, clients: Sequence[Any]) -> None:
        spread = rules.POLL_S / len(clients)
        labels = [str(getattr(c, "door", f"client-{i}")) for i, c in enumerate(clients)]
        with self.lock:
            for lbl in labels:
                self.poll_counts[lbl] = 0
        threads = [threading.Thread(target=self.publish_mid_run)] + [
            threading.Thread(target=self.poll, args=(c, i * spread, lbl))
            for i, (c, lbl) in enumerate(zip(clients, labels))]
        for th in threads:
            th.start()
        for th in threads:
            th.join()


def _load_failures(run: _LoadRun, expected_doors: Sequence[str], p2c_ms: Sequence[float],
                   problems: Sequence[str], diag: str = "") -> List[str]:
    """Fail loudly on quiet broken workers, missing publish_at, zero-poll clients, or empty post-publish sample."""
    found = list(run.errors)
    if run.publish_at is None and not any("publish" in e for e in run.errors):
        found.append("mid-run publish did not record publish_at")
    for door in expected_doors:
        if run.poll_counts.get(door, 0) <= 0:
            found.append(f"{door}: zero successful polls")
    if run.publish_at is not None and not p2c_ms:
        found.append(f"no post-publish receipts recorded ({diag})" if diag else "no post-publish receipts recorded")
    found.extend(problems)
    return found


def _stats(vals: List[float], include_max: bool = False) -> Dict[str, Optional[float]]:
    ordered = sorted(vals)
    out: Dict[str, Optional[float]] = {
        "p50": round(statistics.median(ordered), 2) if ordered else None,
        "p95": round(ordered[int(0.95 * (len(ordered) - 1))], 2) if ordered else None,
    }
    if include_max:
        out["max"] = round(ordered[-1], 2) if ordered else None
    return out


def _load_check(seconds: float, doors: int = 50) -> SectionResult:
    """LD01: `doors` headless signs poll every POLL_S for `seconds`, including a mid-run publish (E3)."""
    from wrongdoor import delivery
    from wrongdoor.loadgen import HeadlessDoor
    from wrongdoor.store import Store, check_invariants
    from wrongdoor.web import make_server

    began = time.monotonic()
    schedule, start, event_now = _load_schedule(doors)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        store = Store.open(Path(tmp) / "load.db")
        ev = store.create_event("teaching", schedule, event_now, name="Load check")
        server = make_server(store, 0, False)
        srv_th = threading.Thread(target=server.serve_forever, daemon=True)
        srv_th.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        clients = [HeadlessDoor(base, ev, rid, *reversed(delivery.bind_door(store, ev, rid)))
                   for rid in sorted(schedule.rooms) if rid != "SPARE"]
        run = _LoadRun(store, ev, start, event_now, seconds)
        run.go(clients)
        with store.read() as conn:
            counted = conn.execute("SELECT COUNT(*) FROM receipts WHERE event_id=? AND verdict='counted'",
                                   (ev,)).fetchone()[0]
            firsts = conn.execute("SELECT door, MIN(arrival_mono) AS t FROM receipts WHERE event_id=? AND "
                                  "verdict='counted' AND door_rev>=2 GROUP BY door", (ev,)).fetchall()
            max_rev = conn.execute("SELECT MAX(door_rev) FROM issued_cards WHERE event_id=?", (ev,)).fetchone()[0]
        problems = check_invariants(store, ev)
        server.shutdown()
        server.server_close()
        srv_th.join(timeout=5)
    get_ms = [x * 1000 for x in run.get_lats]
    t0 = run.publish_at
    p2c_ms = [(r["t"] - t0) * 1000 for r in firsts if t0 is not None and r["t"] >= t0]
    get_stats = _stats(get_ms)
    exp = [str(getattr(c, "door", f"client-{i}")) for i, c in enumerate(clients)]
    rem = round(run.stop_at - t0, 2) if t0 else None
    load_errors = _load_failures(run, exp, p2c_ms, problems, f"p={len(get_ms)},c={counted},r={rem},v={max_rev}")
    details = {"doors": doors, "seconds": seconds, "polls": len(get_ms), "counted_receipts": counted,
               "missed_polls": run.missed_polls, "errors": len(run.errors),
               "post_publish_doors": len(p2c_ms),
               "clients_with_polls": sum(1 for d in exp if run.poll_counts.get(d, 0) > 0),
               "p50_ms": get_stats["p50"], "p95_ms": get_stats["p95"], "get_ms": get_stats,
               "cycle_ms": _stats([x * 1000 for x in run.cycle_lats]),
               "publish_to_counted_ms": _stats(p2c_ms, include_max=True),
               "invariant_problems": problems, "machine": f"{platform.system()} {platform.machine()}",
               "python": platform.python_version(), "simulated": "headless doors on one machine"}
    first = load_errors[0] if load_errors else None
    return SectionResult("load", len(get_ms) + len(load_errors), len(get_ms), len(load_errors), 0, 0,
                         time.monotonic() - began, first, 0, details)


def _benchmark() -> SectionResult:
    """H06: the old-ticket benchmark, with every system's counts in the details (evidence, not just pass/fail)."""
    from wrongdoor.benchmark import run_benchmark

    began = time.monotonic()
    res = run_benchmark()
    wd = res.counts["wrong_door"]
    first = next((f"{r.guid} {r.title}: {r.outcomes['wrong_door']}" for r in res.rows
                  if r.outcomes["wrong_door"] != "correct"), None)
    return SectionResult("benchmark", len(res.rows), wd["correct"], wd["wrong"] + wd["missing"], 0, 0,
                         time.monotonic() - began, first, 0, {"rows": len(res.rows), "counts": res.counts})


def _sequences(full: bool) -> SectionResult:
    """SEQ01 (the tests) plus the counts behind them: seeds agreed with the oracle, and SEQ02's baseline."""
    sec = _run_tests("sequences", SECTION_TESTS["sequences"])
    if not (ROOT / "tests").is_dir():
        return sec
    # The tests package is loaded by name, like every other section: the product never imports it.
    import importlib

    run_baseline = importlib.import_module("tests.naive_desk").run_baseline
    run_sequence = importlib.import_module("tests.sequences").run_sequence

    seeds = range(1000 if full else 100)
    agreed = sum(1 for s in seeds if not (lambda r: r.disagreements or r.invariant_errors)(run_sequence(s)))
    base = run_baseline(seeds)
    details = {"seq01_seeds": len(seeds), "seq01_agreed": agreed, "steps_per_seed": 40,
               "seq02_door_steps": base.denominator,
               "seq02_naive_false_current": base.naive_false_current,
               "seq02_naive_false_closed": base.naive_false_closed,
               "seq02_wrong_door_false_current": base.wrong_door_false_current,
               "seq02_wrong_door_false_closed": base.wrong_door_false_closed,
               "simulated": "in-process store on a fake clock; scripted operator, doors and volunteer"}
    failed = sec.failed + (len(seeds) - agreed) + base.wrong_door_false_current + base.wrong_door_false_closed
    return SectionResult("sequences", sec.automated + len(seeds), sec.passed + agreed, failed, sec.skipped,
                         sec.unsupported, sec.seconds, sec.first_failure, sec.required_skips, details)


def _sweep(full: bool) -> SectionResult:
    """CS01: close rooms on FOSDEM's real Saturday; a fixed 10-case sample by default, every case with --full."""
    from datetime import date

    from wrongdoor.history import load_schedule
    from wrongdoor.sweep import run_sweep

    began = time.monotonic()
    schedule = load_schedule("A")
    res = run_sweep(schedule, date(2025, 2, 1), reps=3 if full else 1, sample=None if full else 10,
                    collect_plans=True)
    replan, doc = _replan(schedule, res)
    details = {"denominator": res.denominator, "outcomes": res.outcomes, "moves_hist": res.moves_hist,
               "p50_s": res.p50_s, "p95_s": res.p95_s, "max_s": res.max_s, "invalid_plans": res.invalid_plans,
               "nondeterministic": list(res.nondeterministic), "variable_cases": list(res.variable_cases),
               "variable_count": len(res.variable_cases),
               "replan": replan, "baselines": res.baselines, "_plans_doc": doc,
               "scope": "all cases" if full else "10-case sample",
               "simulated": "closures and demand are simulated on the real schedule"}
    bad = res.invalid_plans + (0 if replan.get("ok", True) else 1)
    first = (f"{res.invalid_plans} plans failed validate" if res.invalid_plans
             else None if replan.get("ok", True) else "independent re-prover: " + replan.get("first_problem", "failed"))
    return SectionResult("sweep", res.denominator, res.denominator - bad, bad, 0, 0,
                         time.monotonic() - began, first, 0, details)


def _replan(schedule: Any, res: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """P2.2: hand every plan to tools/check_plan.py, which shares no code with the planner."""
    import importlib.util

    from wrongdoor.sweep import plans_document

    doc = plans_document({"A": schedule}, res.plans)
    tool = ROOT / "tools" / "check_plan.py"
    if not tool.is_file():
        return {"ok": True, "unsupported": "tools/check_plan.py is not in this copy"}, doc
    spec = importlib.util.spec_from_file_location("wrongdoor_independent_replan", tool)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    code, lines, summary = module.check(doc)
    if code != 0:
        summary["first_problem"] = next((ln for ln in lines if ln.startswith(("INVALID", "NOT MINIMAL"))), lines[0])
    return summary, doc


def _sabotage() -> SectionResult:
    """P2.3: the sabotage tests, plus how many safety rules they break on purpose (each must be caught)."""
    import importlib

    sec = _run_tests("sabotage", SECTION_TESTS["sabotage"])
    if not (ROOT / "tests").is_dir():
        return sec
    total = len(importlib.import_module("tests.test_mutations").SABOTAGES)
    details = {"sabotages": total, "caught": total if sec.failed == 0 and sec.automated else 0}
    return SectionResult("sabotage", sec.automated, sec.passed, sec.failed, sec.skipped, sec.unsupported,
                         sec.seconds, sec.first_failure, sec.required_skips, details)


def run_verify(sections: Optional[Sequence[str]] = None, full: bool = False, quick: bool = False,
               load_seconds: Optional[float] = None, load_doors: int = 50) -> VerifyReport:
    global _IN_VERIFY
    if _IN_VERIFY:
        raise RuntimeError("verify cannot run recursively inside a verify section")
    _IN_VERIFY = True
    chosen = list(sections or DEFAULT_SECTIONS)
    previous = os.environ.get("WRONGDOOR_FULL")
    if full:
        os.environ["WRONGDOOR_FULL"] = "1"
    try:
        results = []
        for name in chosen:
            if name == "benchmark":
                results.append(_benchmark())
            elif name == "sweep":
                results.append(_sweep(full))
            elif name == "sequences":
                results.append(_sequences(full))
            elif name == "sabotage":
                results.append(_sabotage())
            elif name == "load":
                secs = load_seconds or (5.0 if quick else 60.0 if full else 20.0)
                results.append(_load_check(secs, doors=load_doors))
            elif name in SECTION_TESTS:
                repeats = 20 if (full and name == "e17_http") else 1
                results.append(_run_tests(name, SECTION_TESTS[name], repeats))
            else:
                results.append(SectionResult(name, 0, 0, 0, 0, 1, 0.0, f"unknown section {name}"))
    finally:
        _IN_VERIFY = False
        if previous is None:
            os.environ.pop("WRONGDOOR_FULL", None)
        else:
            os.environ["WRONGDOOR_FULL"] = previous
    return VerifyReport(tuple(results), all(section_ok(s) for s in results))


# ---------------------------------------------------------------- output and evidence


def print_report(report: VerifyReport, g: GitState) -> None:
    print(header_line(g))
    print(f"{'section':<14}{'automated':>10}{'passed':>8}{'failed':>8}{'skipped':>9}{'unsupported':>13}{'time':>9}")
    for s in report.sections:
        mark = "ok  " if section_ok(s) else "FAIL"
        print(f"{s.name:<14}{s.automated:>10}{s.passed:>8}{s.failed:>8}{s.skipped:>9}{s.unsupported:>13}"
              f"{s.seconds:>8.1f}s {mark}")
        if s.name == "load" and s.details:
            d = s.details
            print(f"    load: {d['doors']} headless doors for {d['seconds']:g} s, {d['polls']} polls, "
                  f"p50 {d['p50_ms']} ms, p95 {d['p95_ms']} ms, errors {d['errors']} "
                  f"(on this machine: {d['machine']})")
        if s.name == "sequences" and s.details:
            d = s.details
            print(f"    SEQ01: {d['seq01_agreed']}/{d['seq01_seeds']} seeds agreed with the oracle. SEQ02 over "
                  f"{d['seq02_door_steps']} door-steps: naive board false current {d['seq02_naive_false_current']}, "
                  f"false closed {d['seq02_naive_false_closed']}; Wrong Door {d['seq02_wrong_door_false_current']} "
                  f"and {d['seq02_wrong_door_false_closed']}")
        if s.name == "sweep" and s.details:
            d = s.details
            print(f"    sweep ({d['scope']}): {d['outcomes']}, moves {d['moves_hist']}, "
                  f"p50 {d['p50_s']} s, p95 {d['p95_s']} s, max {d['max_s']} s, invalid plans {d['invalid_plans']}")
            r, b = d.get("replan") or {}, d.get("baselines") or {}
            if "valid" in r:
                print(f"    independent re-prover: valid {r['valid']}/{r['plans']}, minimality re-proved "
                      f"{r['reproved']}/{r['proven_minimal']} ({r['beyond_bound']} beyond its 3-move bound)")
            if b:
                print("    plans found: " + ", ".join(f"{k} {v['plans']}" for k, v in b.items())
                      + f" (of {d['denominator']} closures)")
        if s.name == "benchmark" and s.details:
            for system, c in s.details["counts"].items():
                amb = f", ambiguous {c['ambiguous']}" if c.get("ambiguous") else ""
                print(f"    {system}: correct {c['correct']} (at the door {c['direct']}), wrong {c['wrong']}, "
                      f"missing {c['missing']}{amb} of {s.details['rows']}")
        if s.first_failure:
            print(f"    first failure: {s.first_failure}"[:300])
    print("Run separately: " + ", ".join(SEPARATE))
    print("RESULT: " + ("ok" if report.ok else "FAILED"))
    print(LAST_LINE)


def record_evidence(report: VerifyReport, out_dir: Path, repo: Optional[Path] = None,
                    argv: Optional[Sequence[str]] = None, before: Optional[GitState] = None,
                    after: Optional[GitState] = None) -> List[Path]:
    g = after if after is not None else git_state(repo)
    b = before if before is not None else g
    if g.commit is None or g.dirty is not False:
        print("verify --record needs a clean, committed git tree. Commit or stash your changes, then run it again.",
              file=sys.stderr)
        raise SystemExit(4)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    rec_argv = list(argv) if argv is not None else ["python", "-m", "wrongdoor", "verify", "--record"]
    tree_changed = (b.commit != g.commit) or (b.dirty != g.dirty)
    for s in report.sections:
        plans_doc = s.details.pop("_plans_doc", None) if s.details else None
        if plans_doc is not None:  # the input tools/check_plan.py re-checks: python tools/check_plan.py <file>
            plans_path = out_dir / "sweep_plans.json"
            stamped = dict(plans_doc, commit=g.commit, dirty=g.dirty)  # which code produced these plans
            plans_path.write_text(json.dumps(stamped, sort_keys=True) + "\n", encoding="utf-8")
            paths.append(plans_path)
        data = {"section": s.name, "commit": g.commit, "dirty": g.dirty, "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version, "os": f"{platform.system()} {platform.release()}",
                "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "command": " ".join(rec_argv), "argv": rec_argv,
                "git_before": asdict(b), "git_after": asdict(g),
                "tree_changed_during_run": tree_changed,
                "simulated": s.name in SIMULATED_SECTIONS,
                "ok": section_ok(s),
                "counts": {k: v for k, v in asdict(s).items() if k not in ("details", "name")},
                "details": s.details}
        path = out_dir / f"{s.name}.json"
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        paths.append(path)
    return paths


def main(full: bool, record: bool, quick: bool, load_seconds: Optional[float],
         sections: Optional[Sequence[str]]) -> int:
    before = git_state()
    if record and (before.commit is None or before.dirty is not False):
        record_evidence(VerifyReport((), False), ROOT / "evidence", before=before, after=before)
    report = run_verify(sections, full=full or record, quick=quick, load_seconds=load_seconds)
    after = git_state()
    print_report(report, after)
    if record:
        invocation = ["python", "-m", "wrongdoor", *sys.argv[1:]]
        for p in record_evidence(report, ROOT / "evidence", argv=invocation, before=before, after=after):
            print(f"wrote {p.relative_to(ROOT)}")
    return 0 if report.ok else 1
