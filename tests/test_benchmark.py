"""H06: the old-ticket benchmark against its committed expected answers."""
import unittest

from wrongdoor.benchmark import SYSTEMS, run_benchmark


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_benchmark()

    def test_H06_denominators_and_systems(self):
        self.assertEqual(len(self.result.rows), 64)
        self.assertEqual(SYSTEMS, ("current_only", "timetable_search", "wrong_door"))
        for system in SYSTEMS:
            c = self.result.counts[system]
            self.assertEqual(sum(c[k] for k in ("correct", "wrong", "missing", "needs_review")), 64, system)

    def test_wrong_door_never_wrong_and_answers_removed_talks(self):
        wd = self.result.counts["wrong_door"]
        self.assertEqual(wd["wrong"], 0, [r for r in self.result.rows if r.outcomes["wrong_door"] == "wrong"][:3])
        removed = [r for r in self.result.rows if r.expected_state == "not_listed"]
        self.assertEqual(len(removed), 18)
        self.assertTrue(all(r.outcomes["wrong_door"] == "correct" for r in removed))
        self.assertTrue(all(r.outcomes["timetable_search"] == "missing" for r in removed))

    def test_nextcloud_row(self):
        row = next(r for r in self.result.rows if r.guid == "300f8a08-5aea-5a74-81bf-7eca3dc24f9c")
        self.assertEqual(row.outcomes,
                         {"current_only": "missing", "timetable_search": "correct", "wrong_door": "correct"})
        self.assertTrue(row.direct["wrong_door"])
        self.assertFalse(row.direct["timetable_search"])


if __name__ == "__main__":
    unittest.main()
