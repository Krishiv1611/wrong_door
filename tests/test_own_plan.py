"""J2: try your own plan. A judge's own moves are checked against the same rules, then against the proof."""
import unittest

from tests.helpers import t
from tests.scenarios import A, B, C, D, GO, ICEBERG, SPEGEL, close, scenario
from tests.webtest import LiveServer
from wrongdoor.repair import Move
from wrongdoor.repair import evaluate_manual_plan

R01 = (Move(GO, A, B), Move(SPEGEL, B, C), Move(ICEBERG, C, D))  # the proven 3-move plan at 340 seats


def check(moves, go=340, now="10:20"):
    return evaluate_manual_plan(scenario({GO: go}), [close(A)], t(now), moves)


class OwnPlanTests(unittest.TestCase):
    def test_own_plan_double_booking_refused(self):
        v = check([Move(GO, A, C)], go=293)
        self.assertEqual(v.status, "invalid")
        self.assertTrue(any("overlap in UB5.132" in x for x in v.violations), v.violations)

    def test_own_plan_seat_shortfall_refused(self):
        v = check([Move(GO, A, D)])
        self.assertEqual(v.status, "invalid")
        self.assertIn("The state of Go needs 340 seats; UA2.220 has 292", v.violations)

    def test_own_plan_inside_notice_refused(self):
        v = check(R01, now="10:27")
        self.assertEqual(v.status, "invalid")
        self.assertTrue(any("The state of Go starts in 3 minutes" in x for x in v.violations), v.violations)

    def test_own_plan_leaving_a_talk_in_the_closed_room_refused(self):
        v = check([])
        self.assertEqual(v.status, "invalid")
        self.assertTrue(any("still in UD2.120, which is closed" in x for x in v.violations), v.violations)

    def test_own_plan_suboptimal_vs_minimum(self):
        v = check(R01, go=293)
        self.assertEqual((v.status, v.manual_moves, v.optimal_moves), ("suboptimal", 3, 2))
        self.assertEqual(len(v.optimal), 2)

    def test_own_plan_optimal(self):
        v = check(R01)
        self.assertEqual((v.status, v.manual_moves, v.optimal_moves, v.violations), ("optimal", 3, 3, ()))

    def test_unknown_talk_or_room_named(self):
        v = check([Move("nope", A, B), Move(GO, A, "Narnia")])
        self.assertEqual(v.status, "invalid")
        self.assertTrue(any("nope" in x for x in v.violations) and any("Narnia" in x for x in v.violations))


class OwnPlanHttpTests(unittest.TestCase):
    def test_check_plan_route(self):
        from wrongdoor.fixtures import load_sample
        from wrongdoor.schedule import closures_to_list
        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now)
            body = {"closures": closures_to_list([close(A)]), "demands": {GO: 293},
                    "moves": [{"guid": m.guid, "to_room": m.to_room} for m in R01]}
            status, res = live.json("POST", f"/api/events/{ev}/check-plan", body, headers=live.operator_headers())
            self.assertEqual(status, 200, res)
            self.assertEqual((res["status"], res["manual_moves"], res["optimal_moves"]), ("suboptimal", 3, 2))
            self.assertEqual(live.store.head(ev).number, 1)  # checking publishes nothing
            bad = dict(body, moves=[{"guid": GO}])
            self.assertEqual(live.json("POST", f"/api/events/{ev}/check-plan", bad,
                                       headers=live.operator_headers())[0], 400)
        finally:
            live.close()


if __name__ == "__main__":
    unittest.main()
