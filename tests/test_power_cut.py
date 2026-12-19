"""J8: a simulated power cut in the sandbox. History and paper survive; screens must report again."""
import unittest

from tests.webtest import LiveServer
from wrongdoor.fixtures import load_sample
from wrongdoor.web import ensure_sandbox


class PowerCutTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        self.hdr = self.live.operator_headers()

    def tearDown(self):
        self.live.close()

    def test_power_cut_keeps_history_and_requires_fresh_reports(self):
        from tests.test_naive_board import report
        from wrongdoor import delivery
        ev = ensure_sandbox(self.live.store)
        binding = delivery.bind_door(self.live.store, ev, "UD2.218A")[0]
        self.assertEqual(report(self.live.store, ev, "UD2.218A", binding, 100.0), "counted")
        before = self.live.json("GET", f"/api/events/{ev}/state", headers=self.hdr)[1]
        status, res = self.live.json("POST", f"/api/events/{ev}/power-cut", {}, headers=self.hdr)
        self.assertEqual(status, 200, res)
        after = self.live.json("GET", f"/api/events/{ev}/state", headers=self.hdr)[1]
        self.assertEqual(after["head"], before["head"])
        self.assertIsNotNone(after["restart"])
        self.assertIn("simulated", res["note"])

    def test_power_cut_refused_on_a_real_event(self):
        sample, _ = load_sample()
        ev = self.live.store.create_event("live", sample, None, name="Real")
        self.assertEqual(self.live.json("POST", f"/api/events/{ev}/power-cut", {}, headers=self.hdr)[0], 409)


if __name__ == "__main__":
    unittest.main()
