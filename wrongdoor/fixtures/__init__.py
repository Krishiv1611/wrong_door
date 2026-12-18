"""The 4-room teaching sandbox: real FOSDEM 2025 talks, simulated closure and demand."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Tuple

from wrongdoor.model import Room, Schedule, Session

SAMPLE_PATH = Path(__file__).with_name("sample_4room.json")


def schedule_from_dict(data: Dict[str, Any]) -> Schedule:
    rooms = {
        r["id"]: Room(id=r["id"], label=r["label"], seats=r.get("seats"),
                      tags=frozenset(r.get("tags", ())), has_screen=r.get("has_screen", True))
        for r in data["rooms"]
    }
    sessions = {
        s["guid"]: Session(
            guid=s["guid"], title=s["title"], room=s["room"],
            start=datetime.fromisoformat(s["start"]), end=datetime.fromisoformat(s["end"]),
            demand=s.get("demand"), demand_kind=s.get("demand_kind"),
            locked=s.get("locked", False), status=s.get("status", "scheduled"),
            track=s.get("track"), aliases=tuple(s.get("aliases", ())),
        )
        for s in data["sessions"]
    }
    return Schedule(rooms=rooms, sessions=sessions)


def load_sample() -> Tuple[Schedule, datetime]:
    """The sandbox schedule and its replay "now" (Sat 1 Feb 2025, 10:20 +01:00)."""
    data = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    return schedule_from_dict(data), datetime.fromisoformat(data["replay_now"])
