"""python -m wrongdoor judge: eleven fresh checks a judge can run in under a minute, each PASS or FAIL.

Every check runs the real code now (planner, delivery rules, a real server process over HTTP, the independent
auditor, the archived FOSDEM schedules); nothing is replayed from a recording. Exit 0 if all pass, 1 if any fail.
"""
from __future__ import annotations

import io
import sqlite3
import sys
import tempfile
import time
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, List, Optional, TextIO, Tuple

from wrongdoor import drillscript, history, tamper
from wrongdoor.fixtures import load_sample
from wrongdoor.model import Closure
from wrongdoor.repair import Move, evaluate_manual_plan, repair, what_would_make_it_possible
from wrongdoor.store import Store
from wrongdoor.web import ensure_sandbox

TZ = timezone(timedelta(hours=1))
LOST, MOVED, ROOM_C = "UD2.120", "UD2.218A", "UB5.132"
GO = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
SPEGEL = "d7a77218-472c-5728-9fb6-a94cfa31c603"
SWIFT_IOT = "18cf17f5-b91d-5513-8ccd-58d9974bcbd0"
SWIFT_EMBEDDED = "66bfd556-dd26-5a4d-9291-12387a8b97db"
Check = Tuple[str, Callable[[], Tuple[bool, str]]]


def _at(hhmm: str) -> datetime:
    return datetime(2025, 2, 1, int(hhmm[:2]), int(hhmm[3:]), tzinfo=TZ)


def _closure() -> Closure:
    return Closure(room=LOST, start=_at("10:30"), end=_at("11:00"), reason="judge")


def _with_demand(guid: str, demand: int):
    sched, _ = load_sample()
    sessions = dict(sched.sessions)
    sessions[guid] = replace(sessions[guid], demand=demand, demand_kind="given")
    return replace(sched, sessions=sessions)


def check_repair() -> Tuple[bool, str]:
    sched, _ = load_sample()
    out = repair(sched, [_closure()], _at("10:20"))
    return out.kind == "plan_minimal" and len(out.moves) == 3, f"losing {LOST} 10:30-11:00: {out.kind}, " \
        f"{len(out.moves)} moves"


def check_impossible() -> Tuple[bool, str]:
    sched = _with_demand(GO, 364)
    out = repair(sched, [_closure()], _at("10:20"))
    ideas = [i.text for i in what_would_make_it_possible(sched, [_closure()], _at("10:20"))]
    ok = out.kind == "impossible" and any("364 seats" in x for x in ideas)
    return ok, f"The state of Go needing 364 seats: {out.kind}; first idea: {ideas[0] if ideas else 'none'}"


def check_own_plan() -> Tuple[bool, str]:
    verdict = evaluate_manual_plan(_with_demand(GO, 293), [_closure()], _at("10:20"), [Move(GO, LOST, ROOM_C)])
    clash = next((v for v in verdict.violations if f"overlap in {ROOM_C}" in v), "")
    return verdict.status == "invalid" and bool(clash), f"a double booking by hand: {verdict.status}: {clash}"


def _trace() -> dict:
    if not hasattr(_trace, "cached"):
        _trace.cached = drillscript.run_trace_pair(io.StringIO(), commit="judge")
    return _trace.cached


def check_old_tickets() -> Tuple[bool, str]:
    cmp = _trace()["comparison"]
    ends = {r["guid"] for r in cmp["endpoints_only"]["redirects"]}
    full = {r["guid"] for r in cmp["full_history"]["redirects"]}
    ok = GO not in ends and {GO, SPEGEL} <= full
    return ok, (f"at {MOVED}: full history directs The state of Go and Spegel; first-and-final only "
                f"{'loses' if GO not in ends else 'keeps'} The state of Go")


def _step(n: int) -> dict:
    return _trace()["branches"]["reconnect_first"]["steps"][n - 1]


def check_paper_blocks_closure() -> Tuple[bool, str]:
    s7, s8 = _step(7), _step(8)
    stale = s7["doors"][MOVED]["paper_stale"]
    ok = s7["closed"] is False and bool(stale) and s8["closed"] is True
    return ok, f"every screen current, old sheet {stale} up: open; sheet reported removed: closed"


def check_naive_control() -> Tuple[bool, str]:
    s7 = _step(7)
    ok = s7["naive_closed"] is True and s7["closed"] is False
    return ok, "same moment: a naive status board says closed, Wrong Door says open"


def check_restart() -> Tuple[bool, str]:
    s8, s9, s10 = _step(8), _step(9), _step(10)
    ok = s9["published_rev"] == s8["published_rev"] and s9["closed"] is False and s10["closed"] is True
    return ok, (f"real server killed and restarted: update {s9['published_rev']} kept; open until screens "
                "report again; closed after fresh reports")


def check_lost_reply() -> Tuple[bool, str]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        data = Path(tmp) / "data"
        crashing = drillscript._Server(data, port=0, fault="after_commit_before_response")
        port = crashing.port
        try:
            ev = crashing.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
            body = {"closures": [{"room": LOST, "start": _at("10:30").isoformat(), "end": _at("11:00").isoformat()}],
                    "demands": {}}
            pid = crashing.call("POST", f"/api/events/{ev}/preview", body, operator=True)[1]["id"]
            try:
                crashing.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "judge-k1"},
                              operator=True)
                return False, "the planted crash after commit did not happen"
            except OSError:
                pass
            crashing.died()
        finally:
            crashing.stop()
        again = drillscript._Server(data, port=port)
        try:
            status, res = again.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": "judge-k1"},
                                     operator=True)
        finally:
            again.stop()
        con = sqlite3.connect(str(data / "wrongdoor.db"))
        try:
            rows = con.execute("SELECT number FROM revisions WHERE event_id=? AND idem_key='judge-k1'",
                               (ev,)).fetchall()
        finally:
            con.close()
        ok = status == 200 and res.get("kind") == "duplicate" and rows == [(2,)]
        return ok, f"server died after saving, before replying; the retry says {res.get('kind')}; saved once: {rows}"


def check_tamper() -> Tuple[bool, str]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        store = Store.open(Path(tmp) / "wd.db")
        try:
            res = tamper.tamper_demo(store, ensure_sandbox(store))
        finally:
            store.close()
    ok = res["exit_code"] == 1 and "CHAIN BROKEN" in res["report"]
    return ok, (f"one character changed in a copy ({res['table']} row {res['chain_seq']}): the independent "
                f"auditor exits {res['exit_code']} and names the row")


def check_real_history() -> Tuple[bool, str]:
    jan, final = history.load_history()
    found = history.ticket_candidates([jan, final], "K.4.401", date(2025, 2, 1), "15:10", "Swift")
    times = {s.guid: final.snapshot.sessions[s.guid].start.strftime("%H:%M") for s in found}
    ok = times == {SWIFT_IOT: "15:25", SWIFT_EMBEDDED: "15:10"}
    return ok, ("a 30 Jan ticket 'Swift, K.4.401, 15:10' (real FOSDEM 2025 archive): two talks match; "
                f"IoT talk now {times.get(SWIFT_IOT)}, Embedded Swift now {times.get(SWIFT_EMBEDDED)}")


def check_planted_bugs() -> Tuple[Optional[bool], str]:
    """Each of the 12 catalogued bugs (tools/sabotage_catalogue.py) must make its named guard test fail."""
    import unittest

    try:
        suite = unittest.defaultTestLoader.loadTestsFromName("tests.test_mutations.SabotageTests")
    except (ImportError, AttributeError):
        return None, "needs the tests/ folder (a clone or the release ZIP), not the single-file .pyz"
    if "tests.test_mutations" not in sys.modules:
        return None, "needs the tests/ folder (a clone or the release ZIP), not the single-file .pyz"
    result = unittest.TestResult()
    suite.run(result)
    count = len(getattr(sys.modules.get("tests.test_mutations"), "SABOTAGES", ()))  # loaded by the test, not here
    ok = result.wasSuccessful() and result.testsRun > 0
    return ok, (f"{count} safety rules switched off one at a time: "
                f"{'every one caught by its guard test' if ok else 'NOT all caught'}; each also passes unbroken")


CHECKS: List[Check] = [
    ("repair: fewest moves, proven", check_repair),
    ("impossible: says what would help", check_impossible),
    ("your own plan: double booking refused", check_own_plan),
    ("old tickets: both directions on one sign", check_old_tickets),
    ("closure: old paper keeps it open", check_paper_blocks_closure),
    ("control: a naive board closes too early", check_naive_control),
    ("restart: state kept, screens must report again", check_restart),
    ("lost reply: a retried publish is saved once", check_lost_reply),
    ("tamper: the independent auditor names the row", check_tamper),
    ("real history: the Swift time swap", check_real_history),
    ("planted bugs: every one caught", check_planted_bugs),
]


def run(out: TextIO, checks: Optional[List[Check]] = None) -> int:
    """Run every check; print one PASS/FAIL line each and a RESULT line. Return 0 if all pass, else 1."""
    started = time.monotonic()
    passed = failed = 0
    todo = checks if checks is not None else CHECKS
    for name, fn in todo:
        try:
            ok, evidence = fn()
        except Exception as exc:  # noqa: BLE001 - a crashed check is a failed check, shown with its error
            ok, evidence = False, f"{type(exc).__name__}: {exc}"
        word = "SKIP" if ok is None else "PASS" if ok else "FAIL"
        passed += ok is True
        failed += ok is False
        print(f"{word}  {name:48} {evidence}", file=out, flush=True)
    secs = time.monotonic() - started
    ran = passed + failed
    skipped = f", {len(todo) - ran} skipped" if ran < len(todo) else ""
    print(f"RESULT: {'ok' if failed == 0 else 'fail'} ({passed}/{ran}{skipped}) in {secs:.1f} s", file=out, flush=True)
    return 0 if failed == 0 else 1
