"""An independent restatement of the spec's delivery rules (§3), for SEQ01.

Written from the spec's text, not from wrongdoor/delivery.py, and importing nothing from it,
so that a misunderstanding in delivery cannot hide in both. Owner: P2; reviewer: P4.

Spec rules restated:
- A receipt counts only if its binding is the door's current one, its epoch is the current
  process, its serve_seq was issued to that binding, its update and fingerprint match what was
  issued, and it arrives within 10 s of issue. A receipt whose serve_seq is lower than one
  already counted for the binding is late and never counts.
- Status comes from the counted receipt with the highest serve_seq; age is measured from that
  card's issue time. current = that receipt's update equals the door's update; otherwise behind;
  no contact once the age passes 30 s. No counted receipt: waiting, or unknown since restart if
  the door had counted receipts in an earlier process. No binding: unassigned.
- A sheet is up after a valid "posted" and down after a valid "removed"; a wrong code changes
  nothing. A sheet up for an older update of its door is stale.
- A screen confirmed covered/off stays so until the door's next counted receipt.
- A door is covered when its screen is current, or a current sheet is up and the screen is
  confirmed off (or the room has no screen). The incident is closed when every door whose
  update moved past the baseline is covered and no stale sheet is up anywhere.
"""
from __future__ import annotations

from typing import Dict, Mapping, Optional, Set, Tuple

RECEIPT_WINDOW = 10.0
NO_CONTACT = 30.0
BASELINE = 1


class Oracle:
    def __init__(self, doors: Mapping[str, bool], epoch: str):
        self.has_screen: Dict[str, bool] = dict(doors)
        self.door_rev: Dict[str, int] = {d: BASELINE for d in doors}
        self.epoch = epoch
        self.binding: Dict[str, Optional[str]] = {d: None for d in doors}
        self.issued: Dict[Tuple[str, str, int], Tuple[str, int, float]] = {}
        self.best_seq: Dict[Tuple[str, str], int] = {}          # (binding, epoch) -> highest counted serve_seq
        self.latest: Dict[Tuple[str, str], Tuple[int, float]] = {}  # (binding, epoch) -> (update, issued at)
        self.counted_epochs: Dict[str, Set[str]] = {d: set() for d in doors}
        self.sheets: Dict[str, Tuple[str, int]] = {}
        self.up: Set[str] = set()
        self.screen_off: Set[str] = set()

    # ---------------------------------------------------------------- events

    def on_publish(self, door_revs: Mapping[str, int]) -> None:
        self.door_rev.update(door_revs)

    def on_rebind(self, door: str, binding: str) -> None:
        self.binding[door] = binding

    def on_restart(self, epoch: str) -> None:
        self.epoch = epoch

    def on_issue(self, door: str, binding: str, epoch: str, serve_seq: int, door_rev: int, mono: float) -> None:
        self.issued[(binding, epoch, serve_seq)] = (door, door_rev, mono)

    def on_receipt(self, door: str, binding: Optional[str], epoch: str, serve_seq: int, door_rev: int,
                   fingerprint_ok: bool, mono: float) -> bool:
        """Returns whether the receipt counts."""
        if binding is None or binding != self.binding.get(door) or epoch != self.epoch:
            return False
        card = self.issued.get((binding, epoch, serve_seq))
        if card is None or card[0] != door or card[1] != door_rev or not fingerprint_ok:
            return False
        if mono - card[2] > RECEIPT_WINDOW:
            return False
        key = (binding, epoch)
        if serve_seq < self.best_seq.get(key, 0):
            return False
        if serve_seq >= self.best_seq.get(key, 0):
            self.best_seq[key] = serve_seq
            self.latest[key] = (door_rev, card[2])
        self.counted_epochs[door].add(epoch)
        self.screen_off.discard(door)
        return True

    def on_sheet(self, sheet_id: str, door: str, door_rev: int, action: str, code_ok: bool) -> None:
        self.sheets.setdefault(sheet_id, (door, door_rev))
        if not code_ok:
            return
        if action == "posted":
            self.up.add(sheet_id)
        elif action == "removed":
            self.up.discard(sheet_id)

    def on_screen_off(self, door: str) -> None:
        self.screen_off.add(door)

    # ---------------------------------------------------------------- derived

    def state(self, door: str, mono: float) -> str:
        binding = self.binding.get(door)
        if binding is None:
            return "unassigned"
        latest = self.latest.get((binding, self.epoch))
        if latest is None:
            earlier = self.counted_epochs[door] - {self.epoch}
            return "unknown_since_restart" if earlier else "waiting"
        update, issued_at = latest
        if mono - issued_at > NO_CONTACT:
            return "no_contact"
        return "current" if update == self.door_rev[door] else "behind"

    def stale(self) -> Set[str]:
        return {s for s in self.up if self.sheets[s][1] < self.door_rev[self.sheets[s][0]]}

    def covered(self, door: str, mono: float) -> bool:
        current_sheet = any(self.sheets[s] == (door, self.door_rev[door]) for s in self.up)
        screen_ok = self.has_screen[door] and self.state(door, mono) == "current"
        return screen_ok or (current_sheet and (door in self.screen_off or not self.has_screen[door]))

    def closed(self, mono: float) -> bool:
        affected = [d for d, rev in self.door_rev.items() if rev > BASELINE]
        return all(self.covered(d, mono) for d in affected) and not self.stale()
