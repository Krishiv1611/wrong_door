"""A naive status board, for comparison only (plan task J3; SEQ02's baseline in docs/EVIDENCE.md).

It follows three rules and nothing else:
- a door is "updated" once any report arrives from it after the latest publish;
- printing a sheet for a door after the latest publish marks that door "done";
- the incident is "closed" once every door is updated or done.
Wrong Door never uses this to decide anything. The desk shows it next to the real state, so a judge can watch
the naive board say "closed" while a screen is behind or an old sheet is still up.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple

from wrongdoor.store import Store


class NaiveDesk:
    """The same rules, event by event, for the simulated sequences (SEQ02)."""

    def __init__(self, doors: Mapping[str, bool], epoch: str = ""):
        self.updated: Dict[str, bool] = {d: False for d in doors}  # every screen starts unknown, not current
        self.done: Dict[str, bool] = {d: False for d in doors}

    def on_publish(self, door_revs: Mapping[str, int]) -> None:
        for d in self.updated:
            self.updated[d] = False
            self.done[d] = False

    def on_receipt(self, door: str, *args: Any, **kwargs: Any) -> bool:
        self.updated[door] = True
        return True

    def on_print(self, door: str) -> None:
        self.done[door] = True

    def on_issue(self, *args: Any, **kwargs: Any) -> None: ...
    def on_rebind(self, *args: Any, **kwargs: Any) -> None: ...
    def on_restart(self, *args: Any, **kwargs: Any) -> None: ...
    def on_sheet(self, *args: Any, **kwargs: Any) -> None: ...
    def on_screen_off(self, *args: Any, **kwargs: Any) -> None: ...

    def state(self, door: str, mono: float = 0.0) -> str:
        return "current" if self.updated[door] else "behind"

    def closed(self, mono: float = 0.0) -> bool:
        return all(self.updated[d] or self.done[d] for d in self.updated)


@dataclass(frozen=True)
class NaiveBoard:
    closed: bool
    updated: Dict[str, bool]
    done: Dict[str, bool]
    legacy_ambiguous: Tuple[str, ...] = ()
    note: str = ""


def board_state(store: Store, event_id: str) -> NaiveBoard:
    """What the naive board would show now, read from the same stored ledger Wrong Door uses."""
    with store.snapshot() as conn:
        head = store.head(event_id, conn=conn)
        pub = conn.execute("SELECT chain_seq, published_at FROM revisions WHERE event_id=? AND number=?",
                           (event_id, head.number)).fetchone()
        reported = {r["door"] for r in conn.execute(
            "SELECT DISTINCT door FROM receipts WHERE event_id=? AND chain_seq>?", (event_id, pub["chain_seq"]))}
        printed = {r["door"] for r in conn.execute(
            "SELECT DISTINCT door FROM sheets WHERE event_id=?"
            " AND (issued_at_head=? OR (issued_at_head IS NULL AND created_at>?))",
            (event_id, head.number, pub["published_at"]))}
        ambiguous = tuple(sorted(
            r["door"] for r in conn.execute(
                "SELECT DISTINCT door FROM sheets"
                " WHERE event_id=? AND issued_at_head IS NULL AND created_at=?",
                (event_id, pub["published_at"]))
            if r["door"] not in printed
        ))
    doors = sorted(head.snapshot.rooms)
    updated = {d: d in reported for d in doors}
    done = {d: d in printed for d in doors}
    note = (
        f"Legacy sheet timestamp tied update {head.number} with no recorded issue head"
        f" ({', '.join(ambiguous)}); print credit withheld."
        if ambiguous else ""
    )
    return NaiveBoard(all(updated[d] or done[d] for d in doors), updated, done, ambiguous, note)


def discrepancy(board: NaiveBoard, truth: Any) -> str:
    """Plain words for the difference, or "" when the two agree."""
    if not board.closed or truth.closed:
        return ""
    reasons = list(truth.actions) or [f"{d} is not covered" for d, s in sorted(truth.doors.items())
                                      if s.affected and not s.covered]
    return ("A naive status board would call this incident closed now. Wrong Door keeps it open: "
            + "; ".join(reasons) + ".")
