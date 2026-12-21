"""Read-only single-rule control: Wrong Door vs the same checks minus ONLY the global stale-sheet veto.

Never wired to operational closure. Proves that removing just `and not any_stale` produces a
reproducible premature closure at update 3 when every screen is current and an old sheet is still up.
"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wrongdoor import delivery, publish, views
from wrongdoor.drillscript import A, B, R01_BODY, REV3_BODY
from wrongdoor.history import load_schedule
from wrongdoor.model import Closure
from wrongdoor.store import Store


def closed_without_stale_sheet_veto(state: delivery.IncidentState) -> bool:
    """Read-only test control: identical pairing, epoch, rev, freshness and coverage; drops only stale-sheet veto."""
    return all(d.covered for d in state.doors.values() if d.affected)


class SingleRuleControlTests(unittest.TestCase):
    def _ack_all(self, store, ev, bindings, mono, day):
        revs = store.revisions(ev)
        for rid, binding_id in sorted(bindings.items()):
            card = views.door_card(revs, rid, 1, day)
            issued = delivery.issue_card(store, ev, rid, binding_id, card, views.card_fingerprint(card), mono, day=day)
            body = {
                "binding": binding_id,
                "epoch": issued.epoch,
                "serve_seq": issued.serve_seq,
                "door_rev": issued.door_rev,
                "fingerprint": issued.fingerprint,
            }
            verdict = delivery.accept_receipt(store, ev, rid, body, mono + 0.05)
            self.assertEqual(verdict, "counted")

    def _setup_update3_with_old_sheet(self, tmp: str):
        store = Store.open(Path(tmp) / "control.db")
        now = datetime(2025, 2, 1, 9, 20, tzinfo=timezone(timedelta(hours=1)))
        day = now.date()
        sched = load_schedule("A")
        ev = store.create_event("sandbox", sched, now, name="Control")
        cl1 = [Closure(r["room"], datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"]), "c1")
               for r in R01_BODY["closures"]]
        p2 = publish.preview_closure(store, ev, cl1, {}, now)
        r2 = publish.publish(store, ev, p2.id, "k2", "k2", "op", now)
        self.assertEqual(r2.kind, "ok")

        # Issue and post a sheet for update 2 on door B.
        sheet = delivery.create_sheet(store, ev, B, 2, 100.0, day=day)
        self.assertEqual(
            delivery.record_sheet_event(store, ev, sheet.sheet_id, "posted", "vol", "post-1", sheet.check_code),
            "recorded",
        )

        # Bind all doors and acknowledge update 2 on a fake monotonic clock.
        bindings = {rid: delivery.bind_door(store, ev, rid)[0] for rid in sorted(sched.rooms)}
        mono = 100.0
        self._ack_all(store, ev, bindings, mono, day)

        # Publish update 3 (closes B, reopens A); sheet for B@2 is now stale.
        cl2 = [Closure(r["room"], datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"]), "c2")
               for r in REV3_BODY["closures"]]
        p3 = publish.preview_closure(store, ev, cl2, {}, now, reopen=REV3_BODY["reopen"])
        r3 = publish.publish(store, ev, p3.id, "k3", "k3", "op", now)
        self.assertEqual(r3.kind, "ok")

        return store, ev, bindings, sheet, mono + 1.0, day

    def test_reconnect_first_exposes_single_rule_false_closure(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, ev, bindings, sheet, mono, day = self._setup_update3_with_old_sheet(tmp)
            # 1) Screens still behind, old sheet up: both policies stay open.
            st1 = delivery.incident_state(store, ev, mono)
            self.assertFalse(st1.closed)
            self.assertFalse(closed_without_stale_sheet_veto(st1))
            # 2) All screens report update 3 while old sheet is still up: single-rule divergence.
            self._ack_all(store, ev, bindings, mono, day)
            st2 = delivery.incident_state(store, ev, mono + 0.2)
            self.assertFalse(st2.closed)
            self.assertTrue(closed_without_stale_sheet_veto(st2))
            self.assertIn(sheet.sheet_id, " ".join(st2.actions))
            # 3) Remove old sheet: both policies agree on closed=True.
            vers = delivery.sheet_versions(store, ev)
            self.assertEqual(
                delivery.record_sheet_event(store, ev, sheet.sheet_id, "removed", "vol", "rm-1", sheet.check_code,
                                            expected_version=vers[sheet.sheet_id]),
                "recorded",
            )
            st3 = delivery.incident_state(store, ev, mono + 0.3)
            self.assertTrue(st3.closed)
            self.assertTrue(closed_without_stale_sheet_veto(st3))

    def test_remove_first_keeps_both_open_until_screens_catch_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, ev, bindings, sheet, mono, day = self._setup_update3_with_old_sheet(tmp)
            vers = delivery.sheet_versions(store, ev)
            self.assertEqual(
                delivery.record_sheet_event(store, ev, sheet.sheet_id, "removed", "vol", "rm-1", sheet.check_code,
                                            expected_version=vers[sheet.sheet_id]),
                "recorded",
            )
            # Paper is gone, but screens are still behind: both stay open.
            st1 = delivery.incident_state(store, ev, mono)
            self.assertFalse(st1.closed)
            self.assertFalse(closed_without_stale_sheet_veto(st1))
            # Screens catch up: both agree closed=True.
            self._ack_all(store, ev, bindings, mono, day)
            st2 = delivery.incident_state(store, ev, mono + 0.2)
            self.assertTrue(st2.closed)
            self.assertTrue(closed_without_stale_sheet_veto(st2))

    def test_delayed_removal_after_repost_keeps_divergence_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, ev, bindings, sheet, mono, day = self._setup_update3_with_old_sheet(tmp)
            v1 = delivery.sheet_versions(store, ev)[sheet.sheet_id]
            self.assertEqual(
                delivery.record_sheet_event(store, ev, sheet.sheet_id, "removed", "vol", "rm-1", sheet.check_code,
                                            expected_version=v1),
                "recorded",
            )
            v2 = delivery.sheet_versions(store, ev)[sheet.sheet_id]
            self.assertEqual(
                delivery.record_sheet_event(store, ev, sheet.sheet_id, "posted", "vol", "post-2", sheet.check_code,
                                            expected_version=v2),
                "recorded",
            )
            # Delayed removal carrying the pre-repost version must be rejected.
            self.assertEqual(
                delivery.record_sheet_event(store, ev, sheet.sheet_id, "removed", "vol", "rm-late", sheet.check_code,
                                            expected_version=v1),
                "rejected:stale_version",
            )
            self._ack_all(store, ev, bindings, mono, day)
            st = delivery.incident_state(store, ev, mono + 0.2)
            self.assertFalse(st.closed)
            self.assertTrue(closed_without_stale_sheet_veto(st))

    def test_restart_before_recovery_preserves_divergence_after_fresh_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, ev, bindings, sheet, mono, day = self._setup_update3_with_old_sheet(tmp)
            db_path = Path(tmp) / "control.db"
            # Re-open the store and advance the server epoch to simulate a process restart.
            restarted = Store.open(db_path)
            delivery.reset_epoch()
            st_after_restart = delivery.incident_state(restarted, ev, mono + 0.5)
            self.assertFalse(st_after_restart.closed)
            self.assertFalse(closed_without_stale_sheet_veto(st_after_restart))
            self.assertIn(sheet.sheet_id, st_after_restart.doors[B].paper.stale_sheets)
            self.assertEqual(st_after_restart.doors[A].screen.kind, "unknown_since_restart")
            # Fresh receipts in the new epoch without removing old sheet: single-rule divergence again.
            self._ack_all(restarted, ev, bindings, mono + 1.0, day)
            st_reconnected = delivery.incident_state(restarted, ev, mono + 1.2)
            self.assertFalse(st_reconnected.closed)
            self.assertTrue(closed_without_stale_sheet_veto(st_reconnected))
            # Removing the sheet closes both.
            vers = delivery.sheet_versions(restarted, ev)
            self.assertEqual(
                delivery.record_sheet_event(restarted, ev, sheet.sheet_id, "removed", "vol", "rm-1", sheet.check_code,
                                            expected_version=vers[sheet.sheet_id]),
                "recorded",
            )
            st_closed = delivery.incident_state(restarted, ev, mono + 1.3)
            self.assertTrue(st_closed.closed)
            self.assertTrue(closed_without_stale_sheet_veto(st_closed))


if __name__ == "__main__":
    unittest.main()
