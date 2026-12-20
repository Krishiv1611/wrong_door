"""SEQ01: random sequences of real operations, checked step by step against tools/oracle.py."""
import os
import time
import unittest
from unittest import mock

from tools.oracle import Oracle
from tests.sequences import run_sequence

DOORS = {"A": True, "B": True}


class OracleSpecExamples(unittest.TestCase):
    def test_oracle_matches_spec_examples(self):
        o = Oracle(DOORS, "e1")
        o.on_rebind("B", "b1")
        # E15: issue 1, issue 2, receipt 2 counted, delayed receipt 1 late; then update 3 → behind until fresh.
        o.on_publish({"B": 2})
        o.on_issue("B", "b1", "e1", 1, 1, 100.0)
        o.on_issue("B", "b1", "e1", 2, 2, 102.0)
        self.assertTrue(o.on_receipt("B", "b1", "e1", 2, 2, True, 102.5))
        self.assertFalse(o.on_receipt("B", "b1", "e1", 1, 1, True, 103.0))
        self.assertEqual(o.state("B", 103.0), "current")
        o.on_publish({"B": 3})
        self.assertEqual(o.state("B", 104.0), "behind")
        o.on_issue("B", "b1", "e1", 3, 3, 105.0)
        self.assertTrue(o.on_receipt("B", "b1", "e1", 3, 3, True, 105.5))
        self.assertEqual(o.state("B", 106.0), "current")
        self.assertEqual(o.state("B", 106.0 + 31), "no_contact")
        o.on_restart("e2")
        self.assertEqual(o.state("B", 107.0), "unknown_since_restart")

    def test_E19_and_stage_table(self):
        o = Oracle(DOORS, "e1")
        o.on_rebind("A", "a1")
        o.on_rebind("B", "b1")
        o.on_publish({"A": 2, "B": 2})
        o.on_issue("A", "a1", "e1", 1, 2, 10.0)
        o.on_receipt("A", "a1", "e1", 1, 2, True, 10.1)
        o.on_issue("B", "b1", "e1", 1, 1, 10.0)
        o.on_receipt("B", "b1", "e1", 1, 1, True, 10.1)
        self.assertEqual(o.state("B", 11.0), "behind")
        o.on_sheet("S-B-2-01", "B", 2, "posted", True)
        self.assertFalse(o.covered("B", 11.0))          # E19: a current sheet does not cover a live screen
        o.on_screen_off("B")
        self.assertTrue(o.covered("B", 11.0))
        self.assertTrue(o.closed(11.0))
        o.on_publish({"B": 3})                           # the sheet is now stale
        self.assertFalse(o.closed(11.0))
        o.on_issue("B", "b1", "e1", 2, 3, 12.0)
        o.on_receipt("B", "b1", "e1", 2, 3, True, 12.1)  # B reconnects, current; the stale sheet still blocks
        self.assertFalse(o.closed(12.2))
        o.on_sheet("S-B-2-01", "B", 2, "removed", False)  # wrong code changes nothing
        self.assertFalse(o.closed(12.2))
        o.on_sheet("S-B-2-01", "B", 2, "removed", True)
        self.assertTrue(o.closed(12.2))

    def test_oracle_fixture_wall_role(self):
        o = Oracle(DOORS, "e1", event_kind="live")
        o.on_rebind("A", "a1", kind="wall")
        o.on_publish({"A": 2})
        o.on_issue("A", "a1", "e1", 1, 2, 10.0)
        self.assertTrue(o.on_receipt("A", "a1", "e1", 1, 2, True, 10.1))
        self.assertFalse(o.covered("A", 10.2))
        self.assertFalse(o.closed(10.2))

    def test_oracle_fixture_off_plus_current_report(self):
        o = Oracle(DOORS, "e1")
        o.on_rebind("B", "b1")
        o.on_publish({"B": 2})
        o.on_issue("B", "b1", "e1", 1, 2, 10.0)
        o.on_receipt("B", "b1", "e1", 1, 2, True, 10.1)
        o.on_screen_off("B")
        self.assertFalse(o.covered("B", 10.2))
        self.assertFalse(o.closed(10.2))

    def test_oracle_fixture_day_rollover(self):
        o = Oracle(DOORS, "e1", day="2025-02-01")
        o.on_rebind("B", "b1")
        o.on_publish({"B": 2})
        o.on_issue("B", "b1", "e1", 1, 2, 10.0, day="2025-02-01")
        o.on_receipt("B", "b1", "e1", 1, 2, True, 10.1)
        self.assertTrue(o.covered("B", 10.2))
        o.on_day("2025-02-02")
        self.assertFalse(o.covered("B", 10.2))
        self.assertEqual(o.state("B", 10.2), "waiting")

    def test_oracle_fixture_late_issue(self):
        o = Oracle(DOORS, "e1")
        o.on_rebind("B", "b1")
        o.on_publish({"B": 2})
        o.on_issue("B", "b1", "e1", 1, 2, 10.0)
        o.on_screen_off("B")
        o.on_receipt("B", "b1", "e1", 1, 2, True, 10.1)
        self.assertFalse(o.covered("B", 10.2))
        o.on_issue("B", "b1", "e1", 2, 2, 10.3)
        o.on_receipt("B", "b1", "e1", 2, 2, True, 10.4)
        self.assertTrue(o.covered("B", 10.5))

    def test_oracle_fixture_hidden_sign(self):
        o = Oracle({"A": False, "B": True}, "e1")
        o.on_rebind("A", "a1")
        o.on_publish({"A": 2})
        o.on_issue("A", "a1", "e1", 1, 2, 10.0)
        o.on_receipt("A", "a1", "e1", 1, 2, True, 10.1)
        self.assertFalse(o.covered("A", 10.2))
        o.on_sheet("S-A-2-01", "A", 2, "posted", True)
        self.assertTrue(o.covered("A", 10.2))
        # Quiet after 8 s on a live screen
        o.on_rebind("B", "b1")
        o.on_issue("B", "b1", "e1", 1, 1, 10.0)
        o.on_receipt("B", "b1", "e1", 1, 1, True, 10.1)
        self.assertEqual(o.state("B", 17.9), "current")
        self.assertEqual(o.state("B", 18.1), "quiet")
        self.assertEqual(o.state("B", 40.1), "no_contact")

    def test_oracle_fixture_stale_paper(self):
        o = Oracle(DOORS, "e1", day="2025-02-01")
        o.on_sheet("S-A-1-01", "A", 1, "posted", True, day="2025-01-31")
        self.assertIn("S-A-1-01", o.stale())
        self.assertFalse(o.closed(10.0))


class Seq01(unittest.TestCase):
    def check(self, seeds):
        bad = [r for r in (run_sequence(s) for s in seeds) if r.disagreements or r.invariant_errors]
        self.assertEqual(bad, [], bad[:1])

    def test_seq01_default(self):
        self.check(range(100))

    @unittest.skipUnless(os.environ.get("WRONGDOOR_FULL") == "1", "optional: 1,000 seeds run with WRONGDOOR_FULL=1")
    def test_seq01_full(self):
        began = time.monotonic()
        self.check(range(1000))
        took = time.monotonic() - began
        print(f"\nSEQ01: 1000/1000 seeds agreed with the oracle in {took:.1f} s")
        # The plan's 60 s holds on an idle machine (about 30 s here); a laptop under sustained load runs
        # about 3x slower. The backstop only catches a real regression.
        self.assertLess(took, 180.0)

    def test_seq01_catches_a_planted_bug(self):
        from wrongdoor import delivery

        real = delivery._verdict

        def counts_late(*args, **kwargs):
            verdict = real(*args, **kwargs)
            return "counted" if verdict == "late" else verdict

        with mock.patch.object(delivery, "_verdict", counts_late):
            found = next((r for r in (run_sequence(s) for s in range(100)) if r.disagreements), None)
        self.assertIsNotNone(found, "the harness could not tell a planted bug from correct code")


class Seq02(unittest.TestCase):
    def test_seq02_wrong_door_zero(self):
        from tests.naive_desk import run_baseline

        res = run_baseline(range(100))
        self.assertGreater(res.denominator, 0)
        self.assertEqual((res.wrong_door_false_current, res.wrong_door_false_closed), (0, 0))
        print(f"\nSEQ02 over {res.denominator} door-steps: naive false current {res.naive_false_current}, "
              f"naive false closed {res.naive_false_closed}; Wrong Door 0 and 0")


if __name__ == "__main__":
    unittest.main()
