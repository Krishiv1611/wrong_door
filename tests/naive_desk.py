"""SEQ02: a naive status board with none of Wrong Door's rules (definition in docs/EVIDENCE.md, committed first).

- a door is updated once any receipt arrives after the latest publish;
- printing a sheet for a door marks that door done;
- closed once every door is updated or done.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from wrongdoor.naive import NaiveDesk  # one rule, shared with the desk's comparison (J3)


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
