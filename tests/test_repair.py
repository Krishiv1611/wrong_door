import unittest

from tests.scenarios import A, GO, SPEGEL, close, scenario
from tests.helpers import t
from wrongdoor.model import Room
from wrongdoor.repair import demand_for, repair


class RepairUnitTests(unittest.TestCase):
    def test_demand_for_given(self):
        s = scenario()
        self.assertEqual(demand_for(s.sessions[GO], s), 340)

    def test_demand_for_assumed_from_current_room(self):
        from dataclasses import replace

        s = scenario()
        go = replace(s.sessions[GO], demand=None, demand_kind=None)
        self.assertEqual(demand_for(go, s), 357)  # ceil(0.8 * 446)

    def test_unknown_seats_room_is_never_a_candidate(self):
        s = scenario(rooms=[Room("UA2.220", "Guillissen", None)])
        out = repair(scenario({GO: 290}, rooms=[Room("UA2.220", "Guillissen", None)]), [close(A)], t("10:20"))
        self.assertNotIn("UA2.220", {m.to_room for m in out.moves})
        self.assertIsNotNone(s)

    def test_outcome_fields(self):
        out = repair(scenario(), [close(A)], t("10:20"))
        self.assertEqual(out.searched_to_k, 3)
        self.assertTrue(out.explanation)
        self.assertEqual(out.needs_decision, ())
        self.assertIn(SPEGEL, {m.guid for m in out.moves})

    def test_unknown_room_seats_is_needs_seats(self):
        from tests.scenarios import B

        s = scenario({GO: 340}, rooms=[Room(B, B, None)])
        out = repair(s, [close(A)], t("10:20"))
        self.assertEqual(out.kind, "needs_seats", out)
        self.assertIn(B, out.needs_seats_rooms)
        self.assertIn("Enter seats for", " ".join(out.explanation))

    def test_unknown_demand_is_needs_seats(self):
        from dataclasses import replace

        s = scenario(rooms=[Room(A, "Chavanne", None)])
        s = replace(s, sessions={**s.sessions, GO: replace(s.sessions[GO], demand=None, demand_kind=None)})
        out = repair(s, [close(A)], t("10:20"))
        self.assertEqual(out.kind, "needs_seats", out)
        self.assertIn(A, out.needs_seats_rooms)
        self.assertIn("Enter seats for", " ".join(out.explanation))

    def test_293_340_364_with_all_numbers_known(self):
        o293 = repair(scenario({GO: 293}), [close(A)], t("10:20"))
        self.assertEqual((o293.kind, len(o293.moves)), ("plan_minimal", 2))
        o340 = repair(scenario({GO: 340}), [close(A)], t("10:20"))
        self.assertEqual((o340.kind, len(o340.moves)), ("plan_minimal", 3))
        o364 = repair(scenario({GO: 364}), [close(A)], t("10:20"))
        self.assertEqual(o364.kind, "impossible")

    def test_interrupted_tie_search_does_not_claim_best_margin(self):
        from unittest import mock
        from wrongdoor import repair as rep_mod

        calls = [0]
        orig = rep_mod._Planner.search

        def interrupt_after_solution(self, assign, placed, budget, solutions):
            res = orig(self, assign, placed, budget, solutions)
            if solutions:
                calls[0] += 1
                raise rep_mod._Interrupted()
            return res

        with mock.patch.object(rep_mod._Planner, "search", interrupt_after_solution):
            out = repair(scenario({GO: 340}), [close(A)], t("10:20"))
        self.assertEqual(out.kind, "plan_minimal")
        self.assertFalse(out.tie_break_checked)
        text = " ".join(out.explanation)
        self.assertIn("best seat margin among equal plans was not checked in time", text)

    def test_explanation_names_ruled_out_counts(self):
        out = repair(scenario({GO: 340}), [close(A)], t("10:20"))
        text = " ".join(out.explanation)
        self.assertIn("No plan with 1 or 2 moves exists", text)


if __name__ == "__main__":
    unittest.main()
