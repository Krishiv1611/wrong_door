"""B1: POST /api/restart replaces the old simulated power cut with a real supervised restart."""
import unittest

from tests.webtest import LiveServer


class RestartRouteTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        self.hdr = self.live.operator_headers()

    def tearDown(self):
        self.live.close()

    def test_restart_requires_operator_key(self):
        status, _ = self.live.json("POST", "/api/restart", {})
        self.assertEqual(status, 403)

    def test_restart_refused_without_supervisor(self):
        status, res = self.live.json("POST", "/api/restart", {}, headers=self.hdr)
        self.assertEqual(status, 409, res)
        self.assertIn("supervisor", res["error"].lower())

    def test_restart_triggers_callback_and_returns_202(self):
        called = []
        self.live.app.on_restart = lambda: called.append(True)
        status, res = self.live.json("POST", "/api/restart", {}, headers=self.hdr)
        self.assertEqual(status, 202, res)
        self.assertEqual(res, {"restarting": True})
        self.assertEqual(called, [True])

    def test_old_power_cut_route_is_gone(self):
        from wrongdoor.web import ensure_sandbox

        ev = ensure_sandbox(self.live.store)
        status, _ = self.live.json("POST", f"/api/events/{ev}/power-cut", {}, headers=self.hdr)
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
