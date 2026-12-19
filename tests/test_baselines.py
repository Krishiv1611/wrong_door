"""P2.5: simple baselines on the same closures. They never beat the proven minimum and never break a rule."""
import unittest
from datetime import date, timedelta

from tests.helpers import t
from tests.scenarios import A, GO, close, scenario
from wrongdoor.baselines import greedy, largest_room_first
from wrongdoor.repair import repair
from wrongdoor.schedule import validate
from wrongdoor.sweep import closure_cases, run_sweep


def applied(s, moves):
    from dataclasses import replace
    moved = {m.guid: m.to_room for m in moves}
    return replace(s, sessions={g: replace(x, room=moved[g]) if g in moved else x for g, x in s.sessions.items()})


class BaselineTests(unittest.TestCase):
    def test_greedy_needs_a_chain_it_cannot_build(self):
        s = scenario({GO: 340})  # the R01 repair needs a 3-move chain; no single free room fits Go
        self.assertIsNone(greedy(s, [close(A)], t("10:20")))
        self.assertEqual(len(repair(s, [close(A)], t("10:20")).moves), 3)

    def test_baselines_never_beat_minimal_and_never_break_rules(self):
        from wrongdoor.history import load_schedule
        a = load_schedule("A")
        cases = closure_cases(a, date(2025, 2, 1))
        for c in cases[::15]:
            now = c.start - timedelta(minutes=10)
            ours = repair(a, [c], now)
            for method in (greedy, largest_room_first):
                moves = method(a, [c], now)
                if moves is None:
                    continue
                self.assertEqual(validate(applied(a, moves), [c]), [], (method.__name__, c))
                if ours.kind == "plan_minimal":
                    self.assertLessEqual(len(ours.moves), len(moves), (method.__name__, c))

    def test_sweep_reports_baselines(self):
        res = run_sweep(scenario(), date(2025, 2, 1), reps=1)
        self.assertEqual(set(res.baselines), {"wrong_door", "greedy", "largest_room_first"})
        self.assertGreaterEqual(res.baselines["wrong_door"]["plans"], res.baselines["greedy"]["plans"])


if __name__ == "__main__":
    unittest.main()
