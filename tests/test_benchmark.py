"""H06: the old-ticket benchmark against its committed expected answers."""
import tempfile
import unittest
from pathlib import Path

from wrongdoor.benchmark import SYSTEMS, run_benchmark, score_line_text
from wrongdoor.history import create_history_event
from wrongdoor.store import Store


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_benchmark()

    def test_H06_denominators_and_systems(self):
        self.assertEqual(len(self.result.rows), 64)
        self.assertEqual(SYSTEMS, ("current_only", "timetable_by_id", "title_exact", "wrong_door"))
        for system in SYSTEMS:
            c = self.result.counts[system]
            total = sum(c[k] for k in ("correct", "wrong", "missing", "needs_review", "ambiguous"))
            self.assertEqual(total, 64, system)

    def test_wrong_door_never_wrong_and_answers_removed_talks(self):
        wd = self.result.counts["wrong_door"]
        self.assertEqual(wd["wrong"], 0, [r for r in self.result.rows if r.outcomes["wrong_door"] == "wrong"][:3])
        removed = [r for r in self.result.rows if r.expected_state == "not_listed"]
        self.assertEqual(len(removed), 18)
        self.assertTrue(all(r.outcomes["wrong_door"] == "correct" for r in removed))
        self.assertTrue(all(r.outcomes["timetable_by_id"] == "missing" for r in removed))

    def test_nextcloud_row(self):
        row = next(r for r in self.result.rows if r.guid == "300f8a08-5aea-5a74-81bf-7eca3dc24f9c")
        self.assertEqual(row.outcomes["wrong_door"], "correct")
        self.assertEqual(row.outcomes["timetable_by_id"], "correct")
        self.assertEqual(row.outcomes["current_only"], "missing")
        self.assertTrue(row.direct["wrong_door"])
        self.assertFalse(row.direct["timetable_by_id"])

    def test_benchmark_uses_visible_text(self):
        from datetime import date
        exp = {"state": "go_to", "room": "H.3244", "start": "2025-02-01T17:00:00+01:00"}
        sat = date(2025, 2, 1)
        self.assertEqual(score_line_text(exp, "Talk has ended", sat), "wrong")
        self.assertEqual(score_line_text(exp, "Talk has ended · it was held in H.3244 at 17:00", sat), "correct")
        # V3 S4: prefix collision, wrong day, same time on another day, and title containing destination must all fail.
        self.assertEqual(score_line_text(exp, "Looking for X? Go to H.32440 · 17:00", sat), "wrong")
        self.assertEqual(score_line_text(exp, "Looking for X? Go to H.3244 · Sun 2 Feb 17:00", sat), "wrong")
        self.assertEqual(score_line_text(exp, "Looking for H.3244 17:00? Go to UB5.132 · 18:00", sat), "wrong")
        # Talk moved to Sunday must name Sunday explicitly.
        sun_exp = {"state": "go_to", "room": "H.3244", "start": "2025-02-02T17:00:00+01:00"}
        self.assertEqual(score_line_text(sun_exp, "Looking for X? Go to H.3244 · 17:00", sat), "wrong")
        self.assertEqual(score_line_text(sun_exp, "Looking for X? Go to H.3244 · Sun 2 Feb 17:00", sat), "correct")
        # Removal accidentally presented as a redirect must fail.
        rem_exp = {"state": "not_listed"}
        self.assertEqual(score_line_text(rem_exp, "Looking for X? Go to UB5.132 · 17:00", sat), "wrong")
        self.assertEqual(score_line_text(rem_exp, "X is no longer on the schedule", sat), "correct")

    def test_reinstated_message_is_not_a_removal(self):
        text = "Talk is no longer on the schedule. Reinstated in H.3244 at 17:00"
        self.assertEqual(score_line_text({"state": "not_listed"}, text), "wrong")
        # Unrelated title with matching destination must also fail when expected_title is given.
        exp = {"state": "go_to", "room": "H.3244", "start": "2025-02-01T17:00:00+01:00"}
        self.assertEqual(score_line_text(exp, "Looking for Wrong Talk? Go to H.3244 · 17:00",
                                         expected_title="Nextcloud BoF"), "wrong")
        self.assertEqual(score_line_text(exp, "Looking for Nextcloud BoF? Go to H.3244 · 17:00",
                                         expected_title="Nextcloud BoF"), "correct")
        # Group notice checks require matching track and exact 'same times' suffix.
        from wrongdoor.benchmark import _score_group_text
        g_exp = {"state": "go_to", "room": "UA2.118", "start": "2025-02-01T10:30:00+01:00"}
        g_item = {"old_start": "2025-02-01T10:30:00+01:00"}
        self.assertEqual(_score_group_text("Free Java", "UA2.118", True,
                                           "The Free Java devroom is now in UA2.118", g_exp, g_item), "wrong")
        self.assertEqual(_score_group_text("Free Java", "UA2.118", True,
                                           "The Other devroom is now in UA2.118 · same times", g_exp, g_item), "wrong")
        self.assertEqual(_score_group_text("Free Java", "UA2.118", True,
                                           "The Free Java devroom is now in UA2.118 · same times", g_exp, g_item),
                         "correct")

    def test_benchmark_reports_grouped_and_individual_breakdown(self):
        wd = self.result.counts["wrong_door"]
        self.assertIn("individual_direct", wd)
        self.assertIn("grouped_direct", wd)
        self.assertIn("not_listed_direct", wd)
        self.assertIn("fallback_attendee", wd)
        self.assertEqual(wd["individual_direct"] + wd["grouped_direct"] + wd["not_listed_direct"], wd["direct"])
        self.assertEqual(wd["direct"] + wd["fallback_attendee"], wd["correct"])

    def test_title_exact_counts(self):
        te = self.result.counts["title_exact"]
        self.assertEqual(te["correct"], 42, te)

    def test_benchmark_same_through_import_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "h.db", durable=False)
            ev = create_history_event(store)
            revs = store.revisions(ev)
            via_import = run_benchmark(revs)
            self.assertEqual(via_import.counts, self.result.counts)


if __name__ == "__main__":
    unittest.main()
