"""Scenario H: FOSDEM 2025's real published history, J (30 January capture) then A (final). CC BY 2.0 BE."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Tuple

from wrongdoor.model import Schedule
from wrongdoor.schedule import schedule_from_dict
from wrongdoor.store import Revision

DATA = Path(__file__).resolve().parent / "data" / "fosdem2025"
HISTORY_EVENT = "fosdem2025-history"
HISTORY_NAME = "FOSDEM 2025 history (real 30 Jan → final changes)"


def load_schedule(name: str) -> Schedule:
    return schedule_from_dict(json.loads((DATA / f"{name}.json").read_text(encoding="utf-8")))


def load_history() -> Tuple[Revision, Revision]:
    """J as baseline revision 1 and A as revision 2, in memory (no store)."""
    j, a = load_schedule("J"), load_schedule("A")
    return (Revision(HISTORY_EVENT, 1, j, (), None, "history", "30 January schedule", "fosdem", "", None, None),
            Revision(HISTORY_EVENT, 2, a, (), 1, "history", "final schedule", "fosdem", "", None, None))


def create_history_event(store) -> str:
    """Scenario H through the product's own path: create from J, load the newer version A, publish it."""
    from wrongdoor.formats import export_frab
    from wrongdoor.publish import preview_reimport, publish

    tz = timezone(timedelta(hours=1))
    before = datetime(2025, 1, 31, 12, 0, tzinfo=tz)
    ev = store.create_event("historical-real", load_schedule("J"), before, name=HISTORY_NAME)
    p, _ = preview_reimport(store, ev, export_frab(load_schedule("A"), {"title": "FOSDEM 2025"}), "frab", before)
    res = publish(store, ev, p.id, "history-a", "history-a", "fosdem", before, ack_diff_hash=p.diff_hash)
    if res.kind != "ok":
        raise RuntimeError(f"Scenario H could not publish A: {res.reason}")
    store.set_replay_now(ev, datetime(2025, 2, 1, 13, 55, tzinfo=tz))  # the Nextcloud old ticket's moment
    return ev
