"""Durable guided-drill milestones stored in SQLite so completed steps never revert (D4).

Only events of kind ``simulated-incident`` or ``teaching`` containing rooms UD2.120 and UD2.218A
are eligible for the drill; live and historical events have no drill.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from wrongdoor.store import Store, utc_now

DRILL_A, DRILL_B = "UD2.120", "UD2.218A"
DRILL_EVENT_KINDS = ("simulated-incident", "teaching")

STEPS: Tuple[Tuple[str, str], ...] = (
    ("preview", f"Lose {DRILL_A} for 10:30-11:00 and preview the fix"),
    ("pause", f"Pause the {DRILL_B} tile on the wall (Tools > Open door wall)"),
    ("publish", "Publish the fix"),
    ("print", f"Print {DRILL_B}'s sheet (its 4-letter check code is on the print view)"),
    ("second_change", f"Reopen {DRILL_A} and lose {DRILL_B}, in one update"),
    ("post_old_sheet", "Report the old sheet up (Tools > Open volunteer view, with its code) before resuming"),
    ("resume", f"Resume the {DRILL_B} tile"),
    ("remove_old_sheet", "Report the old sheet taken down (Tools > Open volunteer view, with its code)"),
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


def _exercise_id(store: Store, event_id: str) -> str:
    return store.get_setting(f"{event_id}:exercise_id") or "1"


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


def has_step(store: Store, event_id: str, step: str) -> bool:
    ex = _exercise_id(store, event_id)
    with store.read() as conn:
        row = conn.execute(
            "SELECT 1 FROM drill_milestones WHERE event_id=? AND exercise_id=? AND step=?",
            (event_id, ex, step)).fetchone()
    return row is not None


def record(store: Store, event_id: str, step: str, evidence: str) -> None:
    """Record a completed milestone idempotently; never overwrites or removes an earlier milestone."""
    if step not in STEP_KEYS or not is_eligible(store, event_id):
        return
    ex = _exercise_id(store, event_id)
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO drill_milestones (event_id, exercise_id, step, at, evidence) "
            "VALUES (?, ?, ?, ?, ?)",
            (event_id, ex, step, utc_now(), evidence))


def progress(store: Store, event_id: str) -> DrillProgress:
    if not is_eligible(store, event_id):
        return DrillProgress(False, (), None, False)
    ex = _exercise_id(store, event_id)
    with store.read() as conn:
        rows = conn.execute(
            "SELECT step, at, evidence FROM drill_milestones WHERE event_id=? AND exercise_id=?",
            (event_id, ex)).fetchall()
    done_map = {r["step"]: (r["at"], r["evidence"]) for r in rows}
    items = []
    next_key: Optional[str] = None
    for idx, (key, text) in enumerate(STEPS, start=1):
        if key in done_map:
            at, evidence = done_map[key]
            items.append(DrillStep(idx, key, text, True, evidence, at))
        else:
            if next_key is None:
                next_key = key
                items.append(DrillStep(idx, key, text, False, "Current step.", None))
            else:
                items.append(DrillStep(idx, key, text, False, "Upcoming.", None))
    return DrillProgress(True, tuple(items), next_key, next_key is None)


def new_exercise(store: Store) -> str:
    """Create a fresh sandbox event without touching any existing event."""
    from wrongdoor.fixtures import load_sample

    sample, now = load_sample()
    return store.create_event("simulated-incident", sample, now, name="FOSDEM 2025 (new exercise)")
