import time
import unittest
from datetime import date
from unittest import mock

from tests.webtest import LiveServer
from wrongdoor import delivery
from wrongdoor.fixtures import load_sample

B = "UD2.218A"


class WalkingSkeletonTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now)
        self.binding, self.token = delivery.bind_door(self.live.store, self.event, B)

    def tearDown(self):
        self.live.close()

    def card_path(self):
        return f"/api/doors/{self.event}/{B}/card?binding={self.binding}&token={self.token}"

    def test_card_then_receipt_recorded(self):
        status, body = self.live.json("GET", self.card_path())
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"card", "fingerprint", "door_rev", "epoch", "serve_seq", "event_time"})
        self.assertEqual(body["card"]["door"], B)
        self.assertEqual(body["event_time"], "2025-02-01T10:20:00+01:00")
        receipt = {k: body[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
        receipt["binding"] = self.binding
        status, _, _ = self.live.request("POST", f"/api/doors/{self.event}/{B}/receipt", receipt,
                                         headers={"X-Door-Token": self.token})
        self.assertEqual(status, 204)
        with self.live.store.read() as conn:
            rows = conn.execute("SELECT verdict FROM receipts WHERE event_id=?", (self.event,)).fetchall()
        self.assertEqual([r["verdict"] for r in rows], ["counted"])

    def test_card_needs_token(self):
        bad = f"/api/doors/{self.event}/{B}/card?binding={self.binding}&token=wrong"
        self.assertEqual(self.live.json("GET", bad)[0], 403)

    def test_sign_page_served(self):
        status, body, headers = self.live.request("GET", "/sign")
        self.assertEqual(status, 200)
        self.assertIn(b"/static/sign.js", body)
        self.assertEqual(self.live.request("GET", "/static/sign.js")[0], 200)


class SignLogicTests(unittest.TestCase):
    def test_sign_ignores_device_clock(self):
        from tests.helpers import t
        from wrongdoor.views import classify, door_card
        from wrongdoor.store import Revision

        sample, _ = load_sample()
        revs = [Revision("ev", 1, sample, (), None, "t", "", "t", "", None, None)]
        card = door_card(revs, B, 1, date(2025, 2, 1))
        with mock.patch("time.time", return_value=0.0):
            before = classify(card, t("10:20"))
            during = classify(card, t("10:45"))
            after = classify(card, t("11:05"))
        self.assertEqual((before[0], before[1].title[:8]), (None, "Cache me"))
        self.assertEqual((during[0].title[:8], during[1]), ("Cache me", None))
        self.assertEqual(after, (None, None))


class WallTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now)

    def tearDown(self):
        self.live.close()

    def test_wall_bindings(self):
        status, body = self.live.json("POST", f"/api/events/{self.event}/wall", {},
                                      headers=self.live.operator_headers())
        self.assertEqual(status, 200)
        self.assertEqual([d["door"] for d in body["doors"]], ["UA2.220", "UB5.132", "UD2.120", "UD2.218A"])
        self.assertTrue(all(d["binding"] and d["token"] for d in body["doors"]))

    def test_pause_stops_requests(self):
        binding, token = delivery.bind_door(self.live.store, self.event, B)
        path = f"/api/doors/{self.event}/{B}/card?binding={binding}&token={token}"
        for _ in range(3):
            self.assertEqual(self.live.json("GET", path)[0], 200)
        key = f"card:{binding}"
        self.assertEqual(self.live.app.request_counts[key], 3)
        time.sleep(3)  # paused: the client sends nothing
        self.assertEqual(self.live.app.request_counts[key], 3)
        self.assertEqual(self.live.request("GET", "/wall")[0], 200)


if __name__ == "__main__":
    unittest.main()
