"""CS01: the real-data closure sweep (counting rules in docs/EVIDENCE.md, committed first)."""
import unittest
from datetime import date

from wrongdoor.fixtures import load_sample
from wrongdoor.history import load_schedule
from wrongdoor.sweep import closure_cases, run_sweep

SAT = date(2025, 2, 1)


class SweepTests(unittest.TestCase):
    def test_cases_are_canonical(self):
        a = load_schedule("A")
        first = closure_cases(a, SAT)
        self.assertEqual(first, closure_cases(a, SAT))
        self.assertEqual(first, closure_cases(a, SAT))
        self.assertEqual(list(first), sorted(first, key=lambda c: (c.start, c.room)))
        self.assertGreater(len(first), 100)

    def test_sweep_small_fixture(self):
        sample, _ = load_sample()
        cases = closure_cases(sample, SAT)
        self.assertEqual([(c.room, c.start.strftime("%H:%M")) for c in cases],
                         [("UB5.132", "10:30"), ("UD2.120", "10:30"), ("UD2.218A", "10:30")])
        res = run_sweep(sample, SAT, reps=1, only=["UD2.120"])
        self.assertEqual((res.denominator, res.outcomes.get("plan_minimal"), dict(res.moves_hist)), (1, 1, {3: 1}))

    def test_sweep_no_invalid_plans(self):
        res = run_sweep(load_schedule("A"), SAT, reps=1, sample=5)
        self.assertEqual(res.denominator, 5)
        self.assertEqual(res.invalid_plans, 0)
        self.assertEqual(sum(res.outcomes.values()), 5)

    def test_sweep_validates_every_repetition(self):
        from unittest import mock
        from wrongdoor.repair import Move, RepairOutcome

        sample, _ = load_sample()
        good = RepairOutcome("impossible", (), True, 0, ("none",), ())
        bad = RepairOutcome("plan_minimal", (Move("10fe3dac-5ae0-526e-b23a-e5fac70816ee", "UD2.120", "UD2.120"),),
                            True, 1, ("bad",), ())
        with mock.patch("wrongdoor.sweep.repair", side_effect=[good, bad, good]):
            res = run_sweep(sample, SAT, reps=3, only=["UD2.120"])
        self.assertEqual(res.invalid_plans, 1)

    def test_sweep_reports_variable_outcomes(self):
        from unittest import mock
        from wrongdoor.repair import RepairOutcome

        sample, _ = load_sample()
        a = RepairOutcome("plan_minimal", (), True, 0, ("a",), ())
        b = RepairOutcome("inconclusive", (), False, 0, ("b",), ())
        with mock.patch("wrongdoor.sweep.repair", side_effect=[a, b, a]):
            res = run_sweep(sample, SAT, reps=3, only=["UD2.120"])
        self.assertEqual(len(res.variable_cases), 1)
        self.assertIn("UD2.120", res.variable_cases[0])


if __name__ == "__main__":
    unittest.main()
