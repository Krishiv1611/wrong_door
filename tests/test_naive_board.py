"""J3: the desk can show what a naive status board would claim, next to what Wrong Door knows."""
import tempfile
import unittest
from pathlib import Path

from tests.scenarios import A, B, C, D, NOW, close
from tests.webtest import LiveServer
from wrongdoor import delivery, naive, views
from wrongdoor.fixtures import load_sample
from wrongdoor.publish import preview_closure, publish
from wrongdoor.store import Store


def report(store, ev, door, binding, mono):
    revs = store.revisions(ev)
    card = views.door_card(revs, door, 1, store.event_time(ev).date())
    issued = delivery.issue_card(store, ev, door, binding, card, views.card_fingerprint(card), mono)
    return delivery.accept_receipt(store, ev, door, {"binding": binding, "epoch": issued.epoch,
                                                     "serve_seq": issued.serve_seq, "door_rev": issued.door_rev,
                                                     "fingerprint": issued.fingerprint}, mono + 0.1)


class NaiveBoardTests(unittest.TestCase):
    def test_naive_board_lies_at_printed_and_stale_sheets(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            binds = {d: delivery.bind_door(store, ev, d)[0] for d in (A, B, C, D)}
            p = preview_closure(store, ev, [close(A)], {}, NOW)
            self.assertEqual(publish(store, ev, p.id, "u2", "u2", "desk", NOW).kind, "ok")
            for d in (A, C, D):  # every door but B reports update 2; B is paused
                self.assertEqual(report(store, ev, d, binds[d], 100.0), "counted")
            ticket = delivery.create_sheet(store, ev, B, views.door_rev(store.revisions(ev), B, 1), 100.0)
            board = naive.board_state(store, ev)
            truth = delivery.incident_state(store, ev, 101.0)
            self.assertTrue(board.closed)  # printing counts as done on a naive board
            self.assertFalse(truth.closed)  # a printed sheet is not a posted one; B's screen is behind
            text = naive.discrepancy(board, truth)
            self.assertIn(B, text)
            # Post that sheet, then publish again (B's sheet goes stale); B reports the new update.
            delivery.record_sheet_event(store, ev, ticket.sheet_id, "posted", "vol", "post", ticket.check_code)
            p2 = preview_closure(store, ev, [close(B)], {}, NOW, reopen=[A])
            self.assertEqual(publish(store, ev, p2.id, "u3", "u3", "desk", NOW).kind, "ok")
            stamp = store.head(ev).published_at
            with store.transaction() as conn:
                conn.execute("UPDATE sheets SET created_at=? WHERE event_id=? AND sheet_id=?",
                             (stamp, ev, ticket.sheet_id))
            self.assertFalse(naive.board_state(store, ev).done[B])
            for d in (A, B, C, D):
                report(store, ev, d, binds[d], 200.0)
            board, truth = naive.board_state(store, ev), delivery.incident_state(store, ev, 201.0)
            self.assertTrue(board.closed)
            self.assertFalse(truth.closed)  # the old sheet is still up
            self.assertIn(ticket.sheet_id, naive.discrepancy(board, truth))

    def test_sheet_issued_after_head_counts_even_in_same_second(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            p = preview_closure(store, ev, [close(A)], {}, NOW)
            self.assertEqual(publish(store, ev, p.id, "u2", "u2", "desk", NOW).kind, "ok")
            p2 = preview_closure(store, ev, [close(B)], {}, NOW, reopen=[A])
            self.assertEqual(publish(store, ev, p2.id, "u3", "u3", "desk", NOW).kind, "ok")
            # C's door revision is still 2 (or 1) while event head is 3; issuing under head 3 credits C.
            self.assertLess(views.door_rev(store.revisions(ev), C, 1), store.head(ev).number)
            t_after = delivery.create_sheet(store, ev, C, views.door_rev(store.revisions(ev), C, 1), 300.0)
            stamp = store.head(ev).published_at
            with store.transaction() as conn:
                conn.execute("UPDATE sheets SET created_at=? WHERE event_id=? AND sheet_id=?",
                             (stamp, ev, t_after.sheet_id))
            board = naive.board_state(store, ev)
            self.assertTrue(board.done[C])

    def test_legacy_equal_timestamp_sheet_withheld_and_explained(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            p = preview_closure(store, ev, [close(A)], {}, NOW)
            self.assertEqual(publish(store, ev, p.id, "u2", "u2", "desk", NOW).kind, "ok")
            ticket = delivery.create_sheet(store, ev, B, views.door_rev(store.revisions(ev), B, 1), 100.0)
            stamp = store.head(ev).published_at
            with store.transaction() as conn:
                conn.execute(
                    "UPDATE sheets SET issued_at_head=NULL, created_at=? WHERE event_id=? AND sheet_id=?",
                    (stamp, ev, ticket.sheet_id),
                )
            board = naive.board_state(store, ev)
            self.assertFalse(board.done[B])
            self.assertIn(B, board.legacy_ambiguous)
            self.assertTrue(board.note)

    def test_state_route_offers_the_comparison_only_in_the_sandbox(self):
        live = LiveServer()
        try:
            sample, now = load_sample()
            sandbox = live.store.create_event("simulated-incident", sample, now)
            real = live.store.create_event("live", sample, None, name="Real")
            hdr = live.operator_headers()
            sb = live.json("GET", f"/api/events/{sandbox}/state", headers=hdr)[1]
            self.assertEqual(set(sb["naive_comparison"]), {"naive_closed", "wrong_door_closed", "discrepancy"})
            self.assertIsNone(live.json("GET", f"/api/events/{real}/state", headers=hdr)[1].get("naive_comparison"))
        finally:
            live.close()

    def test_seq02_uses_the_same_rule(self):
        from tests import naive_desk
        self.assertIs(naive_desk.NaiveDesk, naive.NaiveDesk)


if __name__ == "__main__":
    unittest.main()
