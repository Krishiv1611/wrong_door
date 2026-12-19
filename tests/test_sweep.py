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
        res = run_sweep(load_schedule("A"), SAT, reps=1, sample=10)
        self.assertEqual(res.denominator, 10)
        self.assertEqual(res.invalid_plans, 0)
        self.assertEqual(sum(res.outcomes.values()), 10)


if __name__ == "__main__":
    unittest.main()
