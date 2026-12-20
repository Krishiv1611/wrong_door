"""SEQ01 driver: seeded random sequences of real operations, each step checked against tools/oracle.py.

It drives the real store, publish and delivery modules in a temp directory on a fake monotonic
clock, and tells the oracle only what it did, never what delivery decided. Owner: P4; reviewer: P2.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from tools.oracle import Oracle
from wrongdoor import delivery
from wrongdoor.fixtures import load_sample
from wrongdoor.model import Closure
from wrongdoor.publish import hold, preview_closure, publish, update_rooms
from wrongdoor.store import Store, check_invariants
from wrongdoor.views import card_fingerprint, door_card, door_rev

STEP_KINDS = ("publish", "pause", "resume", "poll", "receipt_now", "receipt_late", "receipt_drop", "receipt_dup",
              "receipt_reorder", "rebind", "bind_wall", "restart", "print", "post", "post_stale_sheet", "remove",
              "wrong_code", "screen_off", "hide_sign", "advance_clock", "advance_day")


@dataclass(frozen=True)
class SequenceResult:
    seed: int
    steps_run: int
    disagreements: Tuple[str, ...]
    invariant_errors: Tuple[str, ...]


@dataclass
class Pending:
    door: str
    body: dict


def run_sequence(seed: int, steps: int = 40, naive=None, tally: Optional[Dict[str, int]] = None) -> SequenceResult:
    """naive/tally: for SEQ02, also feed a naive board (a class) and count false current / false closed."""
    rng = random.Random(seed)
    # In memory: the same SQL as production, without thousands of short-lived files on disk.
    store = Store.open(Path(":memory:"), durable=False, reuse_connection=True)
    sample, now = load_sample()
    ev = store.create_event("simulated-incident", sample, now)
    doors = sorted(sample.rooms)
    oracle = Oracle({d: sample.rooms[d].has_screen for d in doors}, delivery.reset_epoch(),
                    event_kind="simulated-incident", day=now.date().isoformat())
    board = naive({d: True for d in doors}) if naive is not None else None
    bindings: Dict[str, str] = {}
    for d in doors:
        bindings[d] = delivery.bind_door(store, ev, d)[0]
        oracle.on_rebind(d, bindings[d], kind="device")
    mono = 1000.0
    paused: set = set()
    pending: List[Pending] = []
    tickets: List[Tuple[delivery.SheetTicket, str, int, str]] = []
    disagreements: List[str] = []
    problems: List[str] = []
    published = 0

    def deliver(p: Pending) -> None:
        delivery.accept_receipt(store, ev, p.door, p.body, mono)
        oracle.on_receipt(p.door, p.body["binding"], p.body["epoch"], p.body["serve_seq"], p.body["door_rev"],
                          True, mono)
        if board is not None:
            board.on_receipt(p.door)

    for step in range(steps):
        kind = rng.choice(STEP_KINDS)
        if kind == "publish":
            head = store.head(ev)
            closed = {c.room for c in head.closures}
            if closed and rng.random() < 0.4:
                p = preview_closure(store, ev, [], {}, now, reopen=[rng.choice(sorted(closed))])
            elif rng.random() < 0.2:
                guid = rng.choice(sorted(head.snapshot.sessions))
                res = hold(store, ev, guid, "script:seq", f"h{seed}-{step}", now)
                p = None
            else:
                room = rng.choice(doors)
                start = now.replace(hour=10, minute=30) + timedelta(minutes=rng.choice([0, 0, 15]))
                try:
                    p = preview_closure(store, ev, [Closure(room, start, start + timedelta(minutes=30))], {}, now)
                except ValueError:
                    p = None
                    res = None
            if p is not None:
                res = publish(store, ev, p.id, f"k{seed}-{step}", "d", "script:seq", now)
            if res is not None and res.kind == "ok":
                published += 1
                revs = store.revisions(ev)
                oracle.on_publish({d: door_rev(revs, d, 1, now.date()) for d in doors})
                if board is not None:
                    board.on_publish({})
        elif kind == "pause":
            paused.add(rng.choice(doors))
        elif kind == "resume" and paused:
            paused.discard(rng.choice(sorted(paused)))
        elif kind == "poll":
            revs = store.revisions(ev)
            today = now.date()
            for d in doors:
                if d in paused:
                    continue
                card = door_card(revs, d, 1, today)
                fp = card_fingerprint(card)
                mono += 0.05
                issued = delivery.issue_card(store, ev, d, bindings[d], card, fp, mono, day=today)
                oracle.on_issue(d, bindings[d], issued.epoch, issued.serve_seq, issued.door_rev, mono,
                                day=today.isoformat())
                pending.append(Pending(d, {"binding": bindings[d], "epoch": issued.epoch,
                                           "serve_seq": issued.serve_seq, "door_rev": issued.door_rev,
                                           "fingerprint": fp}))
        elif kind == "receipt_now" and pending:
            mono += 0.1
            deliver(pending.pop(0))
        elif kind == "receipt_late" and pending:
            mono += 11.0
            deliver(pending.pop(0))
        elif kind == "receipt_drop" and pending:
            pending.pop(rng.randrange(len(pending)))
        elif kind == "receipt_dup" and pending:
            mono += 0.1
            p = pending.pop(0)
            deliver(p)
            deliver(p)
        elif kind == "receipt_reorder" and pending:
            mono += 0.1
            deliver(pending.pop())
        elif kind == "rebind":
            d = rng.choice(doors)
            bindings[d] = delivery.bind_door(store, ev, d, kind="device")[0]
            oracle.on_rebind(d, bindings[d], kind="device")
        elif kind == "bind_wall":
            d = rng.choice(doors)
            bound = delivery.bind_door(store, ev, d, kind="wall")
            if bound is not None:
                bindings[d] = bound[0]
                oracle.on_rebind(d, bindings[d], kind="wall")
        elif kind == "restart":
            oracle.on_restart(delivery.reset_epoch())
        elif kind == "print":
            d = rng.choice(doors)
            today = now.date()
            rev = door_rev(store.revisions(ev), d, 1, today)
            tickets.append((delivery.create_sheet(store, ev, d, rev, mono, day=today), d, rev, today.isoformat()))
            if board is not None:
                board.on_print(d)
        elif kind == "post_stale_sheet":
            d = rng.choice(doors)
            yesterday = now.date() - timedelta(days=1)
            rev = door_rev(store.revisions(ev), d, 1, now.date())
            tk = delivery.create_sheet(store, ev, d, rev, mono, day=yesterday)
            delivery.record_sheet_event(store, ev, tk.sheet_id, "posted", "script:vol", f"ps{seed}-{step}",
                                        tk.check_code)
            oracle.on_sheet(tk.sheet_id, d, rev, "posted", True, day=yesterday.isoformat())
            tickets.append((tk, d, rev, yesterday.isoformat()))
        elif kind in ("post", "remove", "wrong_code") and tickets:
            ticket, d, rev, sheet_day = rng.choice(tickets)
            action = "removed" if kind == "remove" or (kind == "wrong_code" and rng.random() < 0.5) else "posted"
            code = ticket.check_code if kind != "wrong_code" else "ZZZZ"
            ver = delivery.sheet_versions(store, ev).get(ticket.sheet_id, 0)
            delivery.record_sheet_event(store, ev, ticket.sheet_id, action, "script:vol", f"s{seed}-{step}", code,
                                        expected_version=ver)
            oracle.on_sheet(ticket.sheet_id, d, rev, action, kind != "wrong_code", day=sheet_day)
        elif kind == "screen_off":
            d = rng.choice(doors)
            delivery.confirm_screen_off(store, ev, d, "script:vol")
            oracle.on_screen_off(d)
        elif kind == "hide_sign":
            d = rng.choice(doors)
            new_val = not store.head(ev).snapshot.rooms[d].has_screen
            if update_rooms(store, ev, [{"id": d, "has_screen": new_val}], True, "script:seq").kind == "ok":
                oracle.on_set_has_screen(d, new_val)
                revs = store.revisions(ev)
                oracle.on_publish({r: door_rev(revs, r, 1, now.date()) for r in doors})
                if board is not None:
                    board.on_publish({})
        elif kind == "advance_clock":
            mono += rng.choice([1.0, 5.0, 12.0, 35.0])
        elif kind == "advance_day":
            now = now + timedelta(days=1)
            store.set_replay_now(ev, now)
            oracle.on_day(now.date().isoformat())
            revs = store.revisions(ev)
            oracle.on_publish({r: door_rev(revs, r, 1, now.date()) for r in doors})

        # Compare the desk's derived state with the oracle's after every step.
        mono += 0.01
        state = delivery.incident_state(store, ev, mono)
        for d in doors:
            desk, want = state.doors[d].screen.kind, oracle.state(d, mono)
            if desk != want:
                disagreements.append(f"SEQ01 seed={seed} step={step} ({kind}): {d} oracle={want} desk={desk}")
            if state.doors[d].covered != oracle.covered(d, mono):
                disagreements.append(f"SEQ01 seed={seed} step={step} ({kind}): {d} covered "
                                     f"oracle={oracle.covered(d, mono)} desk={state.doors[d].covered}")
        if state.closed != oracle.closed(mono):
            disagreements.append(f"SEQ01 seed={seed} step={step} ({kind}): closed oracle={oracle.closed(mono)} "
                                 f"desk={state.closed}")
        if board is not None and tally is not None:
            truly_closed = oracle.closed(mono)
            for d in doors:
                truth = oracle.state(d, mono) == "current"
                tally["door_steps"] += 1
                tally["wd_current"] += state.doors[d].screen.kind == "current" and not truth
                tally["naive_current"] += board.state(d) == "current" and not truth
            tally["wd_closed"] += state.closed and not truly_closed
            tally["naive_closed"] += board.closed() and not truly_closed
        problems += [f"seed={seed} step={step}: {p}" for p in check_invariants(store, ev)]
        if disagreements or problems:
            store.close()
            return SequenceResult(seed, step + 1, tuple(disagreements), tuple(problems))
    store.close()
    return SequenceResult(seed, steps, (), ())


def first_failure(result: SequenceResult) -> Optional[str]:
    return (result.disagreements + result.invariant_errors or (None,))[0]
