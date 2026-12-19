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
             "human comprehension (see the blind test), video access.")

# Section -> test modules. Later tasks append sections here.
SECTION_TESTS: Dict[str, List[str]] = {
    "unit": ["tests.test_entrypoint", "tests.test_hygiene", "tests.test_rules", "tests.test_schedule",
             "tests.test_fixtures", "tests.test_store", "tests.test_repair", "tests.test_casebook",
             "tests.test_views", "tests.test_delivery", "tests.test_publish", "tests.test_web",
             "tests.test_http_integration", "tests.test_manual_changes", "tests.test_formats", "tests.test_reimport",
             "tests.test_static_site", "tests.test_review_fixes"],
    "history": ["tests.test_history", "tests.test_benchmark"],
    "roundtrip": ["tests.test_formats.RoundTripTests"],
    "api_doc": ["tests.test_api_doc"],
    "chain": ["tests.test_store.TamperTests"],
    "differential": ["tests.test_repair_differential"],
    "drills": ["tests.test_drills"],
    "e17_http": ["tests.test_e17_http"],
    "security": ["tests.test_security"],
    "wording": ["tests.test_desk"],
    "sequences": ["tests.test_sequences"],
}
DEFAULT_SECTIONS = ["unit", "differential", "drills", "e17_http", "sequences", "history", "benchmark", "sweep",
                    "roundtrip", "api_doc", "chain", "load", "security", "wording"]
SEPARATE = ("tests.test_verify", "tests.test_claims", "tests.test_soak", "tests.test_sweep")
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


def _load_check(seconds: float, doors: int = 50) -> SectionResult:
    """LD01: `doors` headless signs poll their cards every POLL_S for `seconds`, against a real server."""
    from wrongdoor import delivery
    from wrongdoor.loadgen import HeadlessDoor
    from wrongdoor.model import Room, Schedule, Session
    from wrongdoor.store import Store, check_invariants
    from wrongdoor.web import make_server

    began = time.monotonic()
    tz = timezone(timedelta(hours=1))
    start = datetime(2025, 2, 1, 9, 0, tzinfo=tz)
    rooms = {f"L{i:02d}": Room(f"L{i:02d}", f"Load room {i}", 200) for i in range(doors)}
    sessions = {}
    for i, rid in enumerate(rooms):
        for k in range(8):
            g = f"load-{i:02d}-{k}"
            sessions[g] = Session(g, f"Load talk {i}.{k}", rid, start + timedelta(minutes=45 * k),
                                  start + timedelta(minutes=45 * k + 40), demand=100, demand_kind="given")
    with tempfile.TemporaryDirectory() as tmp:
        store = Store.open(Path(tmp) / "load.db")
        ev = store.create_event("teaching", Schedule(rooms, sessions), start + timedelta(minutes=90), name="Load check")
        server = make_server(store, 0, False)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        clients = []
        for rid in rooms:
            binding, token = delivery.bind_door(store, ev, rid)
            clients.append(HeadlessDoor(f"http://127.0.0.1:{port}", ev, rid, token, binding))
        latencies: List[float] = []
        errors: List[str] = []
        lock = threading.Lock()
        stop_at = time.monotonic() + seconds

        def run(client: HeadlessDoor, offset: float) -> None:
            time.sleep(offset)
            while time.monotonic() < stop_at:
                try:
                    lat = client.poll_once()
                    with lock:
                        latencies.append(lat)
                except Exception as exc:  # noqa: BLE001 - every failure is counted and reported
                    with lock:
                        errors.append(str(exc))
                time.sleep(rules.POLL_S)

        threads = [threading.Thread(target=run, args=(c, i * rules.POLL_S / doors)) for i, c in enumerate(clients)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        problems = check_invariants(store, ev)
        server.shutdown()
        server.server_close()
    ms = sorted(x * 1000 for x in latencies)
    p50 = statistics.median(ms) if ms else None
    p95 = ms[int(0.95 * (len(ms) - 1))] if ms else None
    details = {"doors": doors, "seconds": seconds, "polls": len(ms), "errors": len(errors),
               "p50_ms": round(p50, 2) if p50 is not None else None,
               "p95_ms": round(p95, 2) if p95 is not None else None,
               "invariant_problems": problems, "machine": f"{platform.system()} {platform.machine()}",
               "python": platform.python_version(), "simulated": "headless doors on one machine"}
    first = errors[0] if errors else (problems[0] if problems else None)
    return SectionResult("load", len(ms) + len(errors), len(ms), len(errors) + len(problems), 0, 0,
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
    res = run_sweep(load_schedule("A"), date(2025, 2, 1), reps=3 if full else 1, sample=None if full else 10)
    details = {"denominator": res.denominator, "outcomes": res.outcomes, "moves_hist": res.moves_hist,
               "p50_s": res.p50_s, "p95_s": res.p95_s, "max_s": res.max_s, "invalid_plans": res.invalid_plans,
               "nondeterministic": list(res.nondeterministic), "variable_cases": list(res.variable_cases),
               "scope": "all cases" if full else "10-case sample",
               "simulated": "closures and demand are simulated on the real schedule"}
    first = f"{res.invalid_plans} plans failed validate" if res.invalid_plans else None
    return SectionResult("sweep", res.denominator, res.denominator - res.invalid_plans, res.invalid_plans, 0, 0,
                         time.monotonic() - began, first, 0, details)


def run_verify(sections: Optional[Sequence[str]] = None, full: bool = False, quick: bool = False,
               load_seconds: Optional[float] = None) -> VerifyReport:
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
            elif name == "load":
                secs = load_seconds or (5.0 if quick else 60.0 if full else 20.0)
                results.append(_load_check(secs))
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
    rec_argv = list(argv) if argv is not None else list(sys.argv)
    tree_changed = (b.commit != g.commit) or (b.dirty != g.dirty)
    for s in report.sections:
        data = {"section": s.name, "commit": g.commit, "dirty": g.dirty, "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version, "os": f"{platform.system()} {platform.release()}",
                "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "command": "python -m wrongdoor verify --record", "argv": rec_argv,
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
        for p in record_evidence(report, ROOT / "evidence", argv=sys.argv, before=before, after=after):
            print(f"wrote {p.relative_to(ROOT)}")
    return 0 if report.ok else 1
