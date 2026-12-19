"""Profile desk state, card, and receipt latency over a 6-hour FOSDEM ledger (540,000 receipts).

    python tools/profile_desk.py [--rounds 10800]

FOSDEM 2025 A has 35 real rooms and 1,105 talks; 15 synthetic spare rooms (SPARE-01..15) are added
so 50 doors can be bound. Historical backfill uses executemany inside one transaction; latency
measurements hit the real HTTP routes in-process. Simulated workload, not real attendees.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.webtest import LiveServer  # noqa: E402
from wrongdoor import delivery  # noqa: E402
from wrongdoor.history import load_schedule  # noqa: E402
from wrongdoor.model import Room  # noqa: E402
from wrongdoor.views import card_fingerprint, door_card  # noqa: E402


def _pct(values: list[float], p: float) -> float:
    s = sorted(values)
    return round(s[int(p * (len(s) - 1))], 2)


def _measure(live: LiveServer, ev: str, door: str, binding: str, token: str, samples: int = 10) -> dict:
    hdr = live.operator_headers()
    state_ms, card_ms, rcpt_ms = [], [], []
    state_bytes = 0
    for _ in range(samples):
        t0 = time.perf_counter()
        st, raw, _ = live.request("GET", f"/api/events/{ev}/state", headers=hdr)
        state_ms.append((time.perf_counter() - t0) * 1000)
        assert st == 200, st
        state_bytes = len(raw)

        t0 = time.perf_counter()
        st, card = live.json("GET", f"/api/doors/{ev}/{door}/card?binding={binding}&token={token}")
        card_ms.append((time.perf_counter() - t0) * 1000)
        assert st == 200, st

        body = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
        body["binding"] = binding
        t0 = time.perf_counter()
        st, _, _ = live.request("POST", f"/api/doors/{ev}/{door}/receipt", body,
                                headers={"X-Door-Token": token})
        rcpt_ms.append((time.perf_counter() - t0) * 1000)
        assert st in (200, 204), st
    return {
        "state_bytes": state_bytes,
        "state_p50_ms": round(statistics.median(state_ms), 2),
        "state_p95_ms": _pct(state_ms, 0.95),
        "card_p50_ms": round(statistics.median(card_ms), 2),
        "card_p95_ms": _pct(card_ms, 0.95),
        "receipt_p50_ms": round(statistics.median(rcpt_ms), 2),
        "receipt_p95_ms": _pct(rcpt_ms, 0.95),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rounds", type=int, default=10800, help="2 s polls per door (10800 = 6 h x 50 doors = 540,000)")
    args = ap.parse_args()
    base = load_schedule("A")
    rooms = dict(base.rooms)
    for i in range(1, 16):
        rid = f"SPARE-{i:02d}"
        rooms[rid] = Room(rid, f"Synthetic spare {i}", 100)
    sched = replace(base, rooms=rooms)
    now = datetime(2025, 2, 1, 10, 20, tzinfo=timezone(timedelta(hours=1)))
    with tempfile.TemporaryDirectory() as tmp:
        live = LiveServer()
        try:
            ev = live.store.create_event("simulated-incident", sched, now, name="Profile FOSDEM+15")
            doors = sorted(rooms)
            bindings = {d: delivery.bind_door(live.store, ev, d) for d in doors}
            sample_door = doors[0]
            b0, t0_tok = bindings[sample_door]
            print("EXPLAIN QUERY PLAN:")
            with live.store.read() as conn:
                for label, sql, params in (
                    ("latest_counted",
                     "SELECT r.door_rev, i.issued_mono FROM receipts r JOIN issued_cards i "
                     "ON i.binding_id=r.binding_id AND i.epoch=r.epoch AND i.serve_seq=r.serve_seq "
                     "WHERE r.binding_id=? AND r.epoch=? AND r.verdict='counted' AND i.day=? "
                     "ORDER BY r.serve_seq DESC LIMIT 1",
                     (b0, delivery.current_epoch(), "2025-02-01")),
                    ("counted_by_door",
                     "SELECT MAX(r.chain_seq) FROM receipts r WHERE r.event_id=? AND r.door=? "
                     "AND r.verdict='counted' AND r.chain_seq>?",
                     (ev, sample_door, 0)),
                    ("earlier_epoch",
                     "SELECT 1 FROM receipts WHERE event_id=? AND door=? AND verdict='counted' "
                     "AND epoch<>? LIMIT 1",
                     (ev, sample_door, delivery.current_epoch())),
                ):
                    plan = [dict(r)["detail"] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]
                    print(f"  {label}: {' | '.join(plan)}")
            start_m = _measure(live, ev, sample_door, b0, t0_tok)
            print(f"START ({len(base.rooms)} real + 15 synthetic rooms, {len(base.sessions)} talks): {start_m}")

            epoch = delivery.current_epoch()
            card = door_card(live.store.revisions(ev), sample_door, 1, now.date())
            fp = card_fingerprint(card)
            mono0 = time.monotonic() - 10.0
            day_s = now.date().isoformat()
            total_rows = args.rounds * len(doors)
            print(f"Backfilling {total_rows:,} issued_cards + receipts (simulated ledger growth)...")
            t_back = time.perf_counter()
            seq_start = -args.rounds
            chain_seq = 1000
            with live.store.read() as c:
                c.execute("PRAGMA synchronous=OFF")
            with live.store.transaction() as conn:
                batch_i, batch_r = [], []
                for rnd in range(args.rounds):
                    for d in doors:
                        bid = bindings[d][0]
                        seq = seq_start + rnd
                        chain_seq += 1
                        batch_i.append((ev, d, bid, epoch, seq, 1, fp, mono0, "2025-02-01T10:20:00+00:00", 1, day_s))
                        batch_r.append((ev, d, bid, epoch, seq, 1, fp, mono0, "counted", "2025-02-01T10:20:00+00:00",
                                        chain_seq, "0" * 64, "0" * 64))
                    if len(batch_i) >= 25000:
                        conn.executemany(
                            "INSERT INTO issued_cards (event_id, door, binding_id, epoch, serve_seq, door_rev, "
                            "fingerprint, issued_mono, issued_at, issued_chain_seq, day) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", batch_i)
                        conn.executemany(
                            "INSERT INTO receipts (event_id, door, binding_id, epoch, serve_seq, door_rev, "
                            "fingerprint, arrival_mono, verdict, at, chain_seq, prev_hash, row_hash) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", batch_r)
                        batch_i.clear()
                        batch_r.clear()
                if batch_i:
                    conn.executemany(
                        "INSERT INTO issued_cards (event_id, door, binding_id, epoch, serve_seq, door_rev, "
                        "fingerprint, issued_mono, issued_at, issued_chain_seq, day) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", batch_i)
                    conn.executemany(
                        "INSERT INTO receipts (event_id, door, binding_id, epoch, serve_seq, door_rev, "
                        "fingerprint, arrival_mono, verdict, at, chain_seq, prev_hash, row_hash) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", batch_r)
                conn.execute("UPDATE chain_heads SET seq=? WHERE event_id=?", (chain_seq, ev))
            print(f"Backfill done in {time.perf_counter() - t_back:.1f}s")
            end_m = _measure(live, ev, sample_door, b0, t0_tok)
            print(f"END ({total_rows:,} receipts): {end_m}")
        finally:
            live.close()
    _ = tmp
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
