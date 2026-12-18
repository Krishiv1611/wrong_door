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


if __name__ == "__main__":
    unittest.main()
