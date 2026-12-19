"""The 4-room teaching sandbox: real FOSDEM 2025 talks, simulated closure and demand."""
from __future__ import annotations

import json
from datetime import datetime
from importlib import resources
from typing import Tuple

from wrongdoor.model import Schedule
from wrongdoor.schedule import schedule_from_dict

SAMPLE_PATH = resources.files("wrongdoor") / "fixtures" / "sample_4room.json"  # also inside wrongdoor.pyz
ALT_PATH = resources.files("wrongdoor") / "fixtures" / "alt_4room.json"


def load_sample() -> Tuple[Schedule, datetime]:
    """The sandbox schedule and its replay "now" (Sat 1 Feb 2025, 10:20 +01:00)."""
    data = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    return schedule_from_dict(data), datetime.fromisoformat(data["replay_now"])


def load_alt_fixture() -> Tuple[Schedule, datetime]:
    """Alternative 4-room sandbox using unrelated room IDs (proves zero hardcoding to FOSDEM rooms)."""
    data = json.loads(ALT_PATH.read_text(encoding="utf-8"))
    return schedule_from_dict(data), datetime.fromisoformat(data["replay_now"])
