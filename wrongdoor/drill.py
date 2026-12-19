"""Durable guided-drill milestones stored in SQLite so completed steps never revert (D4, V3 S3).

Only events of kind ``simulated-incident`` or ``teaching`` containing rooms UD2.120 and UD2.218A
are eligible for the drill; live and historical events have no drill. Resume requested is stored
separately from a counted current receipt, and completion requires both removal of the exact
posted sheet AND a fresh counted receipt AND verified overall incident closure.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional, Tuple

from wrongdoor.store import Store, utc_now

DRILL_A, DRILL_B = "UD2.120", "UD2.218A"
DRILL_EVENT_KINDS = ("simulated-incident", "teaching")

STEPS: Tuple[Tuple[str, str], ...] = (
    ("preview", f"Lose {DRILL_A} for 10:30-11:00 and preview the fix"),
    ("pause", f"Pause the {DRILL_B} tile on the wall (Tools > Open door wall)"),
    ("publish", "Publish the fix"),
    ("print", f"Issue {DRILL_B}'s sheet (sheet issued is not posted; its 4-letter code is on the print view)"),
    ("second_change", f"Reopen {DRILL_A} and lose {DRILL_B}, in one update"),
    ("post_old_sheet", "Report the old sheet up (Tools > Open volunteer view, with its code) before resuming"),
    ("resume", f"Resume the {DRILL_B} tile and confirm its fresh current report"),
    ("remove_old_sheet", "Report the exact old sheet taken down (Tools > Open volunteer view, with its code)"),
)
STEP_KEYS = tuple(k for k, _ in STEPS)


@dataclass(frozen=True)
class DrillStep:
    step: int
    key: str
    text: str
    ok: bool
    why: str
    at: Optional[str] = None


@dataclass(frozen=True)
class DrillProgress:
    eligible: bool
    steps: Tuple[DrillStep, ...]
    next_step: Optional[str]
    done: bool
    resume_requested: bool = False
    early_resume: bool = False
    verified_closed: bool = False


def _exercise_id(store: Store, event_id: str) -> str:
    return store.get_setting(f"{event_id}:exercise_id") or "1"


def _meta_key(store: Store, event_id: str, name: str) -> str:
    return f"{event_id}:drill:{_exercise_id(store, event_id)}:{name}"


def set_meta(store: Store, event_id: str, name: str, value: str) -> None:
    store.set_setting(_meta_key(store, event_id, name), value)


def get_meta(store: Store, event_id: str, name: str) -> Optional[str]:
    return store.get_setting(_meta_key(store, event_id, name))


def is_eligible(store: Store, event_id: str) -> bool:
    try:
        info = store.event(event_id)
        head = store.head(event_id)
    except KeyError:
        return False
    return (info["kind"] in DRILL_EVENT_KINDS and DRILL_A in head.snapshot.rooms and DRILL_B in head.snapshot.rooms)


def set_paused(store: Store, event_id: str, door: str, paused: bool) -> None:
    store.set_setting(f"{event_id}:wall_paused:{door}", "1" if paused else "0")


def is_paused(store: Store, event_id: str, door: str) -> bool:
    return store.get_setting(f"{event_id}:wall_paused:{door}") == "1"


def mark_resume_requested(store: Store, event_id: str) -> None:
    """Record that the operator requested resume without claiming the screen has reported yet."""
    set_meta(store, event_id, "resume_requested", "1")
    if has_step(store, event_id, "second_change") and not has_step(store, event_id, "post_old_sheet"):
        set_meta(store, event_id, "early_resume", "1")


def has_step(store: Store, event_id: str, step: str) -> bool:
    ex = _exercise_id(store, event_id)
    with store.read() as conn:
        row = conn.execute(
            "SELECT 1 FROM drill_milestones WHERE event_id=? AND exercise_id=? AND step=?",
            (event_id, ex, step)).fetchone()
    return row is not None


def record(store: Store, event_id: str, step: str, evidence: str) -> None:
    """Record a completed milestone idempotently; never overwrites or removes an earlier milestone."""
    if step not in STEP_KEYS + ("verified_closed",) or not is_eligible(store, event_id):
        return
    ex = _exercise_id(store, event_id)
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO drill_milestones (event_id, exercise_id, step, at, evidence) "
            "VALUES (?, ?, ?, ?, ?)",
            (event_id, ex, step, utc_now(), evidence))


def on_counted_receipt(store: Store, event_id: str, door: str, mono: Optional[float] = None) -> None:
    """When UD2.218A reports a counted current card after second_change, record resume and check closure."""
    if door != DRILL_B or not is_eligible(store, event_id):
        return
    if not has_step(store, event_id, "second_change") or not has_step(store, event_id, "post_old_sheet"):
        return
    from wrongdoor import delivery

    inc = delivery.incident_state(store, event_id, time.monotonic() if mono is None else mono)
    ds = inc.doors.get(DRILL_B)
    expected_rev = get_meta(store, event_id, "second_rev")
    if ds is None or ds.screen.kind != "current":
        return
    if expected_rev is not None and ds.reported_rev != int(expected_rev):
        return
    if get_meta(store, event_id, "resume_requested") == "1":
        record(store, event_id, "resume", f"{DRILL_B} resumed and reported update {ds.reported_rev}.")
    maybe_complete(store, event_id, inc)


def maybe_complete(store: Store, event_id: str, incident: Optional[object] = None) -> None:
    """Record verified_closed only when both recovery steps ran and overall incident state is closed."""
    if not is_eligible(store, event_id):
        return
    if not all(has_step(store, event_id, k) for k in STEP_KEYS):
        return
    from wrongdoor import delivery

    inc = incident if incident is not None else delivery.incident_state(store, event_id, time.monotonic())
    if getattr(inc, "closed", False):
        record(store, event_id, "verified_closed", "All affected doors covered and no stale sheet up.")


def progress(store: Store, event_id: str) -> DrillProgress:
    if not is_eligible(store, event_id):
        return DrillProgress(False, (), None, False)
    ex = _exercise_id(store, event_id)
    with store.read() as conn:
        rows = conn.execute(
            "SELECT step, at, evidence FROM drill_milestones WHERE event_id=? AND exercise_id=?",
            (event_id, ex)).fetchall()
    done_map = {r["step"]: (r["at"], r["evidence"]) for r in rows}
    resume_req = get_meta(store, event_id, "resume_requested") == "1"
    early = get_meta(store, event_id, "early_resume") == "1" and "post_old_sheet" not in done_map
    verified = "verified_closed" in done_map
    items = []
    next_key: Optional[str] = None
    for idx, (key, text) in enumerate(STEPS, start=1):
        if key in done_map:
            at, evidence = done_map[key]
            items.append(DrillStep(idx, key, text, True, evidence, at))
        else:
            if next_key is None:
                next_key = key
                why = "Current step."
                if key == "post_old_sheet" and early:
                    why = (f"{DRILL_B} was resumed before posting the old sheet. "
                           "Pause it again or click Start a new exercise.")
                elif key == "resume" and resume_req:
                    why = f"Resume requested; waiting for a fresh counted report from {DRILL_B}."
                items.append(DrillStep(idx, key, text, False, why, None))
            else:
                items.append(DrillStep(idx, key, text, False, "Upcoming.", None))
    return DrillProgress(True, tuple(items), next_key, next_key is None and verified, resume_req, early, verified)


def new_exercise(store: Store) -> str:
    """Create a fresh sandbox event without touching any existing event."""
    from wrongdoor.fixtures import load_sample

    sample, now = load_sample()
    return store.create_event("simulated-incident", sample, now, name="FOSDEM 2025 (new exercise)")


def new_alt_exercise(store: Store) -> str:
    """Create a fresh sandbox event with unrelated room IDs (proves zero hardcoding to FOSDEM IDs)."""
    from wrongdoor.fixtures import load_alt_fixture

    sample, now = load_alt_fixture()
    return store.create_event("teaching", sample, now, name="North/South Venue (editable sandbox)")
