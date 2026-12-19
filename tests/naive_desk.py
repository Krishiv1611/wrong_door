"""SEQ02: a naive status board with none of Wrong Door's rules (definition in docs/EVIDENCE.md, committed first).

- a door is updated once any receipt arrives after the latest publish;
- printing a sheet for a door marks that door done;
- closed once every door is updated or done.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Mapping


class NaiveDesk:
    def __init__(self, doors: Mapping[str, bool], epoch: str = ""):
        # Every screen starts unknown until a receipt arrives (not current).
        self.updated: Dict[str, bool] = {d: False for d in doors}
        self.done: Dict[str, bool] = {d: False for d in doors}

    def on_publish(self, door_revs: Mapping[str, int]) -> None:
        for d in self.updated:
            self.updated[d] = False
            self.done[d] = False

    def on_receipt(self, door: str, *args, **kwargs) -> bool:
        self.updated[door] = True
        return True

    def on_print(self, door: str) -> None:
        self.done[door] = True

    def on_issue(self, *args, **kwargs) -> None: ...
    def on_rebind(self, *args, **kwargs) -> None: ...
    def on_restart(self, *args, **kwargs) -> None: ...
    def on_sheet(self, *args, **kwargs) -> None: ...
    def on_screen_off(self, *args, **kwargs) -> None: ...

    def state(self, door: str, mono: float = 0.0) -> str:
        return "current" if self.updated[door] else "behind"

    def closed(self, mono: float = 0.0) -> bool:
        return all(self.updated[d] or self.done[d] for d in self.updated)


@dataclass(frozen=True)
class BaselineResult:
    denominator: int
    wrong_door_false_current: int
    wrong_door_false_closed: int
    naive_false_current: int
    naive_false_closed: int


def run_baseline(seeds: Iterable[int]) -> BaselineResult:
    from tests.sequences import run_sequence

    tally = {"door_steps": 0, "wd_current": 0, "wd_closed": 0, "naive_current": 0, "naive_closed": 0}
    for seed in seeds:
        run_sequence(seed, naive=NaiveDesk, tally=tally)
    return BaselineResult(tally["door_steps"], tally["wd_current"], tally["wd_closed"], tally["naive_current"],
                          tally["naive_closed"])
