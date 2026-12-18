"""The one source of door instructions. Pure projections of published revisions.

Thin in the walking skeleton (Task 5); the old-ticket rule arrives in Task 8.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict

from wrongdoor.schedule import canonical_json
from wrongdoor.store import Revision


def thin_card(rev: Revision, door: str) -> Dict[str, Any]:
    room = rev.snapshot.rooms.get(door)
    here = sorted(
        (x for x in rev.snapshot.sessions.values() if x.room == door and x.status != "removed"),
        key=lambda x: (x.start, x.guid))
    return {
        "door": door,
        "door_label": room.label if room else door,
        "door_rev": rev.number,
        "here": [{"guid": x.guid, "title": x.title, "start": x.start.isoformat(), "end": x.end.isoformat()}
                 for x in here],
    }


def card_fingerprint(card: Dict[str, Any]) -> str:
    """sha256 of the canonical card, which already includes door_rev and never a clock."""
    return hashlib.sha256(canonical_json(card).encode("utf-8")).hexdigest()
