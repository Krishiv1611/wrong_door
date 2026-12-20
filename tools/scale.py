"""Check one full FOSDEM schedule with one scripted loopback sign per archived room."""
from __future__ import annotations

import argparse
import http.client
import json
import math
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.soak import rss_mb  # noqa: E402
from wrongdoor import drillscript, publish, rules  # noqa: E402
from wrongdoor.history import load_schedule  # noqa: E402
from wrongdoor.loadgen import HeadlessDoor  # noqa: E402
from wrongdoor.schedule import validate  # noqa: E402
from wrongdoor.store import Store  # noqa: E402
from wrongdoor.sweep import closure_cases  # noqa: E402
from wrongdoor.verify import _stats, git_state  # noqa: E402


def seed_scale_case(database: Path) -> tuple[str, dict]:
    schedule = load_schedule("J")
    day = date(2025, 2, 1)
    talks = Counter(s.room for s in schedule.sessions.values() if s.start.date() == day and s.status == "scheduled")
    room = min(talks, key=lambda key: (-talks[key], key))
    closure = next(c for c in closure_cases(schedule, day) if c.room == room)
    now = closure.start - timedelta(minutes=10)
    store = Store.open(database)
    try:
        event = store.create_event("teaching", schedule, now, name="FOSDEM scale check")
        began = time.perf_counter()
        preview = publish.preview_closure(store, event, [closure], {}, now)
        elapsed = time.perf_counter() - began
        outcome = preview.outcome
        problems = []
        if outcome.kind in ("plan_minimal", "plan_unproven"):
            result = publish.publish(store, event, preview.id, "scale-closure", "scale-closure", "script:scale", now)
            if result.kind != "ok":
                problems.append(f"publish: {result.kind} {result.reason}")
            problems.extend(f"{p.code}: {p.message}" for p in validate(store.head(event).snapshot, [closure]))
        elif outcome.kind != "impossible":
            problems.append(f"repair did not settle: {outcome.kind}")
        return event, {
            "archive": "FOSDEM 2025 30 January schedule (J.json)", "rooms": len(schedule.rooms),
            "talks": len(schedule.sessions), "closed_room": room, "room_talks": talks[room],
            "closure_start": closure.start.isoformat(), "closure_end": closure.end.isoformat(),
            "outcome": outcome.kind, "moves": len(outcome.moves), "repair_s": round(elapsed, 6),
            "problems": problems,
        }
    finally:
        store.close()


def poll_door(client: HeadlessDoor, deadline: float, offset: float):
    get_ms, cycle_ms, errors = [], [], []
    time.sleep(offset)
    while time.monotonic() < deadline:
        began = time.monotonic()
        try:
            get, cycle, _ = client.poll_cycle()
            get_ms.append(get * 1000)
            cycle_ms.append(cycle * 1000)
        except (OSError, http.client.HTTPException, ValueError, RuntimeError) as exc:
            errors.append(f"{client.door}: {exc}")
        time.sleep(max(0, min(deadline, began + rules.POLL_S) - time.monotonic()))
    return get_ms, cycle_ms, errors


def poll_archive(server, event: str, seconds: float) -> dict:
    status, wall = server.call("POST", f"/api/events/{event}/wall", {}, operator=True)
    if status != 200:
        raise RuntimeError(f"Could not bind archive door clients: HTTP {status}")
    origin = f"http://127.0.0.1:{server.port}"
    clients = [HeadlessDoor(origin, event, d["door"], d["token"], d["binding"]) for d in wall["doors"]]
    started = time.monotonic()
    deadline = started + seconds
    memory = [rss_mb(server.proc.pid)]
    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        futures = [
            pool.submit(poll_door, door, deadline, min(seconds / 2, rules.POLL_S) * i / len(clients))
            for i, door in enumerate(clients)
        ]
        while time.monotonic() < deadline:
            time.sleep(max(0, min(30, deadline - time.monotonic())))
            memory.append(rss_mb(server.proc.pid))
        results = [future.result() for future in futures]
    get_ms = [x for gets, _, _ in results for x in gets]
    cycle_ms = [x for _, cycles, _ in results for x in cycles]
    errors = [x for _, _, faults in results for x in faults]
    measured_rss = [x for x in memory if x is not None]
    return {
        "doors": len(clients), "doors_polled": sum(bool(r[0]) for r in results),
        "seconds": round(time.monotonic() - started, 3), "polls": len(get_ms),
        "get_ms": _stats(get_ms), "cycle_ms": _stats(cycle_ms),
        "errors": len(errors), "first_error": errors[0] if errors else None,
        "rss_mb": {"first": memory[0], "last": memory[-1], "max": max(measured_rss, default=None)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doors", choices=("all",), default="all")
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--out", type=Path, help="Record JSON from a clean checkout.")
    args = parser.parse_args()
    if not math.isfinite(args.minutes) or args.minutes <= 0:
        parser.error("--minutes must be positive and finite")
    before = git_state()
    if args.out and (before.commit is None or before.dirty is not False):
        parser.error("Scale evidence needs a clean git checkout.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        data = Path(tmp) / "data"
        event, repair = seed_scale_case(data / "wrongdoor.db")
        server = drillscript._Server(data, port=0)
        try:
            load = poll_archive(server, event, args.minutes * 60)
        finally:
            server.stop()
    after = git_state()
    if args.out and after != before:
        parser.error("Checkout changed during the run.")
    ok = (not repair["problems"] and load["errors"] == 0 and load["doors_polled"] == repair["rooms"]
          and load["rss_mb"]["max"] is not None)
    evidence = {"commit": after.commit, "dirty": after.dirty, "ok": ok, "simulated": True,
                "requested_minutes": args.minutes, "schedule": repair, "load": load}
    output = json.dumps(evidence, indent=2) + "\n"
    if args.out:
        args.out.write_text(output, encoding="utf-8")
    print(output, end="")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
