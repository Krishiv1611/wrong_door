"""Every tunable in one place (spec K9). No other module repeats these numbers.

Only the names in PER_EVENT can be overridden for a single event.
"""
from __future__ import annotations

from dataclasses import dataclass

# Planner
NOTICE_MIN = 5  # a session starting within this many minutes is not moved automatically
ASSUMED_DEMAND_PCT = 80  # assumed seats needed, as a percentage of the session's current room
MAX_MOVES = 6  # K: the largest number of moved sessions the search will try
TIME_LIMIT_S = 2.0  # wall-clock limit for one repair search

# Doors and receipts
POLL_S = 2  # how often a sign asks for its card
HIDE_AFTER_S = 8  # a sign hides its directions after this long without contact
RECEIPT_WINDOW_S = 10  # a receipt counts only if it arrives this soon after its card was issued
NO_CONTACT_S = 30  # the desk says "no contact" once a screen's last counted card is this old

# HTTP limits
DEFAULT_PORT = 8765
JSON_CAP = 65536  # bytes in a JSON request body
UPLOAD_CAP = 8 * 2**20  # bytes in an uploaded schedule
SOCKET_TIMEOUT_S = 15

# Pairing phones and tablets over the LAN
PAIR_CODE_TTL_S = 120  # a pairing code works for two minutes
PAIR_FAILS_PER_MIN = 5  # wrong guesses allowed per client per minute
PAIR_BURN_AFTER = 10  # every active code is burned after this many wrong guesses in total

PER_EVENT = ("notice_min", "assumed_demand_pct")


@dataclass(frozen=True)
class EventSettings:
    name: str
    notice_min: int = NOTICE_MIN
    assumed_demand_pct: int = ASSUMED_DEMAND_PCT
