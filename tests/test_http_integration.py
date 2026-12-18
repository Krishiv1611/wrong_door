import unittest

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


if __name__ == "__main__":
    unittest.main()
