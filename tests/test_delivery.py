import tempfile
import unittest
from datetime import date
from pathlib import Path

from tests.scenarios import B
from wrongdoor import delivery
from wrongdoor.fixtures import load_sample
from wrongdoor.store import Store
from wrongdoor.views import card_fingerprint, door_card


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db")
        sample, now = load_sample()
        self.event = self.store.create_event("simulated-incident", sample, now)
        self.binding, _ = delivery.bind_door(self.store, self.event, B)

    def tearDown(self):
        self.tmp.cleanup()

    def card(self, door_rev=None):
        card = door_card(self.store.revisions(self.event), B, 1, date(2025, 2, 1))
        if door_rev is not None:
            from dataclasses import replace
            card = replace(card, door_rev=door_rev)
        return card

    def issue(self, mono, door_rev=None, binding=None):
        card = self.card(door_rev)
        return delivery.issue_card(self.store, self.event, B, binding or self.binding, card,
                                   card_fingerprint(card), mono)

    def receipt(self, issued, mono, binding="__default__", **override):
        body = {"binding": self.binding if binding == "__default__" else binding, "epoch": issued.epoch,
                "serve_seq": issued.serve_seq, "door_rev": issued.door_rev, "fingerprint": issued.fingerprint}
        body.update(override)
        return delivery.accept_receipt(self.store, self.event, B, body, mono)

    def status(self, current_rev, mono):
        return delivery.screen_status(self.store, self.event, B, current_rev, mono)

    def test_counted_receipt_makes_current(self):
        issued = self.issue(100.0)
        self.assertEqual(self.receipt(issued, 100.5), "counted")
        self.assertEqual(self.status(1, 101.0).kind, "current")

    def test_late_receipt_not_counted(self):
        issued = self.issue(100.0)
        self.assertEqual(self.receipt(issued, 111.0), "late")
        self.assertNotEqual(self.status(1, 111.0).kind, "current")

    def test_E15_out_of_order(self):
        first = self.issue(100.0, door_rev=1)
        second = self.issue(102.0, door_rev=2)
        self.assertEqual(self.receipt(second, 102.5), "counted")
        self.assertEqual(self.receipt(first, 103.0), "late")
        st = self.status(2, 103.0)
        self.assertEqual((st.kind, st.last_door_rev), ("current", 2))
        self.assertEqual(self.status(3, 104.0).kind, "behind")
        third = self.issue(105.0, door_rev=3)
        self.assertEqual(self.status(3, 105.5).kind, "behind")
        self.assertEqual(self.receipt(third, 105.5), "counted")
        self.assertEqual(self.status(3, 106.0).kind, "current")

    def test_age_from_issue_time(self):
        issued = self.issue(100.0)
        self.assertEqual(self.receipt(issued, 109.0), "counted")
        self.assertGreaterEqual(self.status(1, 109.0).age_s, 9.0)

    def test_rebind_revokes(self):
        issued = self.issue(100.0)
        delivery.bind_door(self.store, self.event, B)
        self.assertEqual(self.receipt(issued, 100.5), "rejected:binding")

    def test_mirror_cannot_ack(self):
        issued = self.issue(100.0)
        self.assertEqual(self.receipt(issued, 100.5, binding=None), "rejected:binding")

    def test_mismatch_and_not_issued(self):
        issued = self.issue(100.0)
        self.assertEqual(self.receipt(issued, 100.5, fingerprint="0" * 64), "rejected:mismatch")
        self.assertEqual(self.receipt(issued, 100.5, serve_seq=99), "rejected:not_issued")

    def test_epoch_change_unknown(self):
        issued = self.issue(100.0)
        self.assertEqual(self.receipt(issued, 100.5), "counted")
        delivery.reset_epoch()
        self.assertEqual(self.status(1, 5.0).kind, "unknown_since_restart")
        self.assertEqual(self.receipt(issued, 5.5), "rejected:epoch")
        fresh = self.issue(6.0)
        self.assertEqual(self.receipt(fresh, 6.5), "counted")
        self.assertEqual(self.status(1, 7.0).kind, "current")

    def test_waiting_unassigned_and_no_contact(self):
        self.assertEqual(self.status(1, 0.0).kind, "waiting")
        self.assertEqual(delivery.screen_status(self.store, self.event, "UB5.132", 1, 0.0).kind, "unassigned")
        issued = self.issue(100.0)
        self.receipt(issued, 100.5)
        self.assertEqual(self.status(1, 100.0 + 31).kind, "no_contact")

    def test_every_receipt_stored_with_verdict(self):
        issued = self.issue(100.0)
        self.receipt(issued, 100.5)
        self.receipt(issued, 100.6, binding=None)
        with self.store.read() as conn:
            verdicts = [r[0] for r in conn.execute("SELECT verdict FROM receipts ORDER BY id")]
        self.assertEqual(verdicts, ["counted", "rejected:binding"])


if __name__ == "__main__":
    unittest.main()
