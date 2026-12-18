"""Small builders shared by tests. Times are FOSDEM-local (+01:00)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=1))


def t(hhmm: str, day: int = 1) -> datetime:
    """Saturday 1 Feb 2025 (day=1) at HH:MM, +01:00."""
    hh, mm = hhmm.split(":")
    return datetime(2025, 2, day, int(hh), int(mm), tzinfo=TZ)
