"""An independent restatement of the spec's delivery rules (§3), for sequences, chaos and soak.

Written from the spec's text, not from wrongdoor/delivery.py, and importing nothing from it,
so that a misunderstanding in delivery cannot hide in both. Owner: P2; reviewer: P4.

Spec rules restated:
- A receipt counts only if its binding is the door's current one, its epoch is the current
  process, its serve_seq was issued to that binding, its update and fingerprint match what was
  issued, and it arrives within 10 s of issue. A receipt whose serve_seq is lower than one
  already counted for the binding is late and never counts.
- Status comes from the counted receipt with the highest serve_seq for the current event day
  (undated legacy receipts require a fresh report); age is measured from that card's issue
  time. current = update matches and age <= 8 s; quiet = update matches and 8 s < age <= 30 s;
  otherwise behind; no contact once the age passes 30 s. No counted receipt for today:
  waiting, or unknown since restart if the door had counted receipts in an earlier process.
  No binding: unassigned.
- Wall bindings are trusted only in rehearsal/teaching events ("simulated-incident", "teaching").
- A sheet is up after a valid "posted" and down after a valid "removed"; a wrong code changes
  nothing. A sheet up for an older update of its door or another day is stale.
- A screen confirmed covered/off stays so until a counted receipt arrives for a card issued
  AFTER the off confirmation.
- display = has_screen AND trusted_source AND NOT screen_off AND status == "current".
- paper_ok = current_sheet AND (screen_off OR NOT has_screen).
- covered = display OR paper_ok.
- The incident is closed when every door whose update moved past the baseline is covered and
  no stale sheet is up anywhere.
"""
from __future__ import annotations

from typing import Dict, Mapping, Optional, Set, Tuple

HIDE_AFTER = 8.0
RECEIPT_WINDOW = 10.0
NO_CONTACT = 30.0
BASELINE = 1
WALL_KINDS = ("simulated-incident", "teaching")


class Oracle:
    def __init__(self, doors: Mapping[str, bool], epoch: str, event_kind: str = "simulated-incident",
                 day: str = "2025-02-01"):
        self.has_screen: Dict[str, bool] = dict(doors)
        self.event_kind = event_kind
        self.day = day
        self.door_rev: Dict[str, int] = {d: BASELINE for d in doors}
        self.epoch = epoch
        self.binding: Dict[str, Optional[str]] = {d: None for d in doors}
        self.binding_kind: Dict[str, Optional[str]] = {d: None for d in doors}
        self._seq = 0
        # (binding, epoch, serve_seq) -> (door, door_rev, issued_mono, day, issued_seq)
        self.issued: Dict[Tuple[str, str, int], Tuple[str, int, float, Optional[str], int]] = {}
        self.best_seq: Dict[Tuple[str, str], int] = {}
        # (binding, epoch, day) -> (serve_seq, door_rev, issued_mono)
        self.latest_by_day: Dict[Tuple[str, str, str], Tuple[int, int, float]] = {}
        self.counted_epochs: Dict[str, Set[str]] = {d: set() for d in doors}
        self.sheets: Dict[str, Tuple[str, int, Optional[str]]] = {}
        self.up: Set[str] = set()
        self.off_seq: Dict[str, int] = {}
        self.phys_covered: Set[str] = set()
        self.restore_seq: Dict[str, int] = {}

    # ---------------------------------------------------------------- events

    def on_publish(self, door_revs: Mapping[str, int]) -> None:
        self.door_rev.update(door_revs)

    def on_set_has_screen(self, door: str, has_screen: bool) -> None:
        self.has_screen[door] = has_screen

    def on_day(self, day: str) -> None:
        self.day = day

    def on_rebind(self, door: str, binding: str, kind: str = "device") -> None:
        self.binding[door] = binding
        self.binding_kind[door] = kind

    def on_restart(self, epoch: str) -> None:
        self.epoch = epoch

    def on_issue(self, door: str, binding: str, epoch: str, serve_seq: int, door_rev: int, mono: float,
                 day: Optional[str] = "__default__") -> None:
        self._seq += 1
        card_day = self.day if day == "__default__" else day
        self.issued[(binding, epoch, serve_seq)] = (door, door_rev, mono, card_day, self._seq)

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
        if key in self.best_seq and serve_seq <= self.best_seq[key]:
            return False
        self.best_seq[key] = serve_seq
        card_day, issued_seq = card[3], card[4]
        if card_day is not None:
            dk = (binding, epoch, card_day)
            prev = self.latest_by_day.get(dk)
            if prev is None or serve_seq >= prev[0]:
                self.latest_by_day[dk] = (serve_seq, door_rev, card[2])
        self.counted_epochs[door].add(epoch)
        if door in self.off_seq and issued_seq > self.off_seq[door]:
            del self.off_seq[door]
        if door in self.restore_seq and issued_seq > self.restore_seq[door]:
            del self.restore_seq[door]
        return True

    def on_sheet(self, sheet_id: str, door: str, door_rev: int, action: str, code_ok: bool,
                 day: Optional[str] = "__default__") -> None:
        sheet_day = self.day if day == "__default__" else day
        self.sheets.setdefault(sheet_id, (door, door_rev, sheet_day))
        if not code_ok:
            return
        if action == "posted":
            self.up.add(sheet_id)
        elif action == "removed":
            self.up.discard(sheet_id)

    def on_screen_off(self, door: str) -> None:
        self._seq += 1
        self.off_seq[door] = self._seq

    def on_screen_covered(self, door: str) -> None:
        self._seq += 1
        self.phys_covered.add(door)
        self.restore_seq.pop(door, None)

    def on_screen_restored(self, door: str) -> None:
        if door in self.phys_covered:
            self._seq += 1
            self.phys_covered.discard(door)
            self.restore_seq[door] = self._seq

    # ---------------------------------------------------------------- derived

    def state(self, door: str, mono: float) -> str:
        binding = self.binding.get(door)
        if binding is None:
            return "unassigned"
        latest = self.latest_by_day.get((binding, self.epoch, self.day))
        if latest is None:
            earlier = self.counted_epochs[door] - {self.epoch}
            return "unknown_since_restart" if earlier else "waiting"
        _, update, issued_at = latest
        age = mono - issued_at
        if age > NO_CONTACT:
            return "no_contact"
        if update == self.door_rev[door]:
            return "quiet" if age > HIDE_AFTER else "current"
        return "behind"

    def stale(self) -> Set[str]:
        out: Set[str] = set()
        for s in self.up:
            d, rev, sheet_day = self.sheets[s]
            if rev < self.door_rev[d] or (sheet_day is not None and sheet_day != self.day):
                out.add(s)
        return out

    def covered(self, door: str, mono: float) -> bool:
        bkind = self.binding_kind.get(door)
        trusted = bkind == "device" or (bkind == "wall" and self.event_kind in WALL_KINDS)
        off = door in self.off_seq or door in self.phys_covered
        awaiting_restore = door in self.restore_seq
        display = (self.has_screen[door] and trusted and not off and not awaiting_restore
                   and self.state(door, mono) == "current")
        current_sheet = any(
            self.sheets[s][0] == door and self.sheets[s][1] == self.door_rev[door]
            and (self.sheets[s][2] is None or self.sheets[s][2] == self.day)
            for s in self.up
        )
        paper_ok = current_sheet and (off or not self.has_screen[door])
        return display or paper_ok

    def closed(self, mono: float) -> bool:
        affected = [d for d, rev in self.door_rev.items() if rev > BASELINE]
        return all(self.covered(d, mono) for d in affected) and not self.stale()
