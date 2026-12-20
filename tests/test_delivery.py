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
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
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

    def test_off_screen_stops_covering_immediately(self):
        self.receipt(self.issue(100.0), 100.1)
        delivery.confirm_screen_off(self.store, self.event, B, "desk")
        door = delivery.incident_state(self.store, self.event, 101.0).doors[B]
        self.assertTrue(door.screen_off_confirmed)
        self.assertFalse(door.covered)
        self.assertFalse(door.display)

    def test_delayed_pre_off_receipt_does_not_requalify(self):
        issued = self.issue(100.0)
        delivery.confirm_screen_off(self.store, self.event, B, "desk")
        self.assertEqual(self.receipt(issued, 100.5), "counted")
        door = delivery.incident_state(self.store, self.event, 101.0).doors[B]
        self.assertTrue(door.screen_off_confirmed)
        self.assertFalse(door.display)
        self.assertFalse(door.covered)

    def test_stale_sheet_on_unaffected_door_blocks_closure(self):
        ticket = delivery.create_sheet(self.store, self.event, "UB5.132", 1, 0.0, day=date(2025, 1, 31))
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, ticket.sheet_id, "posted", "vol", "stale-u",
                                        ticket.check_code),
            "recorded",
        )
        state = delivery.incident_state(self.store, self.event, 100.0)
        self.assertFalse(state.doors["UB5.132"].affected)
        self.assertTrue(state.doors["UB5.132"].paper.stale_sheets)
        self.assertFalse(state.closed)

    def test_display_lapses_after_hide_deadline(self):
        issued = self.issue(100.0)
        self.assertEqual(self.receipt(issued, 100.5), "counted")
        at_79 = delivery.incident_state(self.store, self.event, 107.9).doors[B]
        self.assertEqual(at_79.screen.kind, "current")
        self.assertTrue(at_79.display)
        at_81 = delivery.incident_state(self.store, self.event, 108.1).doors[B]
        self.assertEqual(at_81.screen.kind, "quiet")
        self.assertFalse(at_81.display)
        late = self.issue(200.0)
        self.assertEqual(self.receipt(late, 210.1), "late")
        at_301 = delivery.incident_state(self.store, self.event, 130.1).doors[B]
        self.assertEqual(at_301.screen.kind, "no_contact")
        self.assertFalse(at_301.display)

    def test_yesterdays_receipt_does_not_cover_today(self):
        from datetime import datetime, timedelta, timezone

        issued = self.issue(100.0)
        self.assertEqual(self.receipt(issued, 100.5), "counted")
        self.assertTrue(delivery.incident_state(self.store, self.event, 101.0).doors[B].display)
        self.store.set_replay_now(self.event, datetime(2025, 2, 2, 9, 0, tzinfo=timezone(timedelta(hours=1))))
        day2 = delivery.incident_state(self.store, self.event, 101.0).doors[B]
        self.assertFalse(day2.display)
        self.assertFalse(day2.covered)
        # Legacy rows with NULL day require a fresh report too.
        with self.store.transaction() as conn:
            conn.execute("UPDATE issued_cards SET day=NULL WHERE event_id=?", (self.event,))
        self.store.set_replay_now(self.event, datetime(2025, 2, 1, 10, 20, tzinfo=timezone(timedelta(hours=1))))
        legacy = delivery.incident_state(self.store, self.event, 101.0).doors[B]
        self.assertFalse(legacy.display)


if __name__ == "__main__":
    unittest.main()


class SheetLifecycleTests(unittest.TestCase):
    """Sheets, screens and derived incident closure (spec §3), on the sandbox after R01 (update 2)."""

    def setUp(self):
        from tests.scenarios import A, C, D, GO, ICEBERG, SPEGEL
        from wrongdoor.publish import preview_closure, publish
        from tests.scenarios import close
        from tests.helpers import t

        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, now = load_sample()
        self.event = self.store.create_event("simulated-incident", sample, now)
        self.doors = [A, B, C, D]
        self.bindings = {d: delivery.bind_door(self.store, self.event, d)[0] for d in self.doors}
        self.mono = 100.0
        self.report_all()  # every door reports update 1
        p = preview_closure(self.store, self.event, [close(A)], {}, t("10:20"))
        publish(self.store, self.event, p.id, "k-r01", "d", "desk", t("10:20"))
        self.ids = (GO, SPEGEL, ICEBERG)

    def tearDown(self):
        self.tmp.cleanup()

    def report(self, door):
        revs = self.store.revisions(self.event)
        card = door_card(revs, door, 1, date(2025, 2, 1))
        self.mono += 0.1
        issued = delivery.issue_card(self.store, self.event, door, self.bindings[door], card,
                                     card_fingerprint(card), self.mono)
        body = {"binding": self.bindings[door], "epoch": issued.epoch, "serve_seq": issued.serve_seq,
                "door_rev": issued.door_rev, "fingerprint": issued.fingerprint}
        return delivery.accept_receipt(self.store, self.event, door, body, self.mono + 0.1)

    def report_all(self, skip=()):
        for d in self.doors:
            if d not in skip:
                self.assertEqual(self.report(d), "counted")

    def state(self):
        self.mono += 0.1
        return delivery.incident_state(self.store, self.event, self.mono)

    def sheet(self, door=B):
        from wrongdoor.views import door_rev as dr
        return delivery.create_sheet(self.store, self.event, door, dr(self.store.revisions(self.event), door, 1),
                                     self.mono)

    def post(self, ticket, action="posted", key=None, code="__right__"):
        ver = delivery.sheet_versions(self.store, self.event).get(ticket.sheet_id, 0)
        return delivery.record_sheet_event(self.store, self.event, ticket.sheet_id, action, "vol:sam",
                                           key or f"{ticket.sheet_id}:{action}:{self.mono}",
                                           ticket.check_code if code == "__right__" else code, expected_version=ver)

    def test_E08_print_does_nothing(self):
        self.sheet()
        self.assertEqual(self.state().doors[B].paper.kind, "none")

    def test_posted_current(self):
        ticket = self.sheet()
        self.assertEqual(ticket.sheet_id, "S-UD2.218A-2-01")
        self.assertEqual(self.post(ticket), "recorded")
        paper = self.state().doors[B].paper
        self.assertEqual((paper.kind, paper.posted_sheets), ("current", ("S-UD2.218A-2-01",)))

    def test_E18_two_sheets(self):
        from tests.scenarios import A
        old = self.sheet()
        self.post(old)
        self._rev3()
        new = self.sheet()
        self.assertEqual(new.sheet_id, "S-UD2.218A-3-01")
        self.post(new)
        self.post(new, "removed")
        paper = self.state().doors[B].paper
        self.assertEqual((paper.kind, paper.stale_sheets), ("stale_present", ("S-UD2.218A-2-01",)))
        self.assertEqual(self.post(old, key="again"), "duplicate")
        self.assertIsNotNone(A)

    def _rev3(self):
        from dataclasses import replace
        from tests.scenarios import A, B as door_b, GO, close
        head = self.store.head(self.event)
        rev3 = replace(head.snapshot, sessions={**head.snapshot.sessions,
                                                GO: replace(head.snapshot.sessions[GO], room=A)})
        with self.store.transaction() as conn:
            self.store.append_revision(conn, self.event, rev3, (close(door_b),), 2, "test", "reopen A, close B",
                                       "desk", "k-r12", "d")

    def test_duplicate_post_idempotent(self):
        ticket = self.sheet()
        self.assertEqual(self.post(ticket, key="same"), "recorded")
        self.assertEqual(self.post(ticket, key="same"), "duplicate")

    def test_E19_sheet_does_not_cover_live_behind_screen(self):
        ticket = self.sheet()
        self.post(ticket)
        st = self.state().doors[B]
        self.assertEqual((st.screen.kind, st.covered), ("behind", False))
        delivery.confirm_screen_off(self.store, self.event, B, "vol:sam")
        st = self.state().doors[B]
        self.assertEqual((st.screen_off_confirmed, st.covered), (True, True))
        self.assertEqual(self.report(B), "counted")  # the screen reports again: confirmation ends
        self.assertFalse(self.state().doors[B].screen_off_confirmed)

    def test_closed_only_when_all_covered_and_no_stale(self):
        # Stage 2: B paused before publish → B owes update 2.
        self.report_all(skip=(B,))
        s = self.state()
        self.assertEqual((s.doors[B].screen.kind, s.closed), ("behind", False))
        old = self.sheet()                      # printing changes nothing
        self.assertFalse(self.state().closed)
        # Stage 3: reopen A and close B in one publish; B still dark; the old sheet is posted late.
        self._rev3()
        self.report_all(skip=(B,))
        self.post(old)
        s = self.state()
        self.assertEqual((s.doors[B].paper.kind, s.closed), ("stale_present", False))
        self.assertTrue(any("S-UD2.218A-2-01" in a and "Remove" in a for a in s.actions), s.actions)
        # B reconnects and reports update 3; the stale sheet still blocks closure.
        self.assertEqual(self.report(B), "counted")
        s = self.state()
        self.assertEqual((s.doors[B].screen.kind, s.closed), ("current", False))
        # The volunteer removes the old sheet → closed, derived.
        self.assertEqual(self.post(old, "removed"), "recorded")
        self.assertTrue(self.state().closed)

    def test_E21_wrong_code_rejected(self):
        old = self.sheet()
        self.post(old)
        self._rev3()
        self.report_all()
        self.assertEqual(self.post(old, "removed", code="ZZZZ"), "rejected:code")
        s = self.state()
        self.assertEqual((s.doors[B].paper.kind, s.closed), ("stale_present", False))
        with self.store.read() as conn:
            verdicts = [r[0] for r in conn.execute("SELECT verdict FROM sheet_events ORDER BY id")]
        self.assertEqual(verdicts, ["recorded", "rejected:code"])

    def test_E21_right_code_removes(self):
        old = self.sheet()
        self.post(old)
        self._rev3()
        self.report_all()
        typed = f"{old.check_code[:2].lower()} {old.check_code[2:].lower()}"
        self.assertEqual(self.post(old, "removed", code=typed), "recorded")
        self.assertEqual(self.state().doors[B].paper.kind, "none")
        self.assertTrue(self.state().closed)

    def test_E21_desk_override_needs_reason(self):
        old = self.sheet()
        self.post(old)
        no_reason = delivery.record_sheet_event(self.store, self.event, old.sheet_id, "removed", "desk", "d1", None)
        self.assertEqual(no_reason, "rejected:reason_required")
        ok = delivery.record_sheet_event(self.store, self.event, old.sheet_id, "removed", "desk", "d2", None,
                                         desk_reason="volunteer phoned it in", expected_version=1)
        self.assertEqual(ok, "recorded")
        labels = [h["label"] for h in delivery.sheet_history(self.store, self.event, old.sheet_id)]
        self.assertIn("removed · marked at the desk without the code", labels)


class DrillTests(unittest.TestCase):
    """E20: the guided drill's checks come only from real state, driven over HTTP."""

    def setUp(self):
        import time as _time

        from tests.webtest import LiveServer

        self.time = _time
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now)
        self.hdr = self.live.operator_headers()
        _, wall = self.live.json("POST", f"/api/events/{self.event}/wall", {}, headers=self.hdr)
        self.doors = {d["door"]: d for d in wall["doors"]}

    def tearDown(self):
        self.live.close()

    def report(self, skip=()):
        for door, d in self.doors.items():
            if door in skip:
                continue
            _, card = self.live.json("GET", f"/api/doors/{self.event}/{door}/card?binding={d['binding']}"
                                            f"&token={d['token']}")
            body = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
            body["binding"] = d["binding"]
            self.live.request("POST", f"/api/doors/{self.event}/{door}/receipt", body,
                              headers={"X-Door-Token": d["token"]})

    def checks(self):
        from wrongdoor import drill
        return {c.step: c for c in drill.progress(self.live.store, self.event).steps}

    def preview(self, body):
        return self.live.json("POST", f"/api/events/{self.event}/preview", body, headers=self.hdr)[1]["id"]

    def publish(self, pid, key):
        self.live.json("POST", f"/api/events/{self.event}/publish", {"preview_id": pid, "idem_key": key},
                       headers=self.hdr)

    A_BODY = {"closures": [{"room": "UD2.120", "start": "2025-02-01T10:30:00+01:00",
                            "end": "2025-02-01T11:00:00+01:00"}]}
    B_BODY = {"closures": [{"room": B, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
              "reopen": ["UD2.120"]}

    def test_E20_checks_from_state(self):
        self.report()
        c = self.checks()
        self.assertEqual([c[i].ok for i in range(1, 9)], [False] * 8)
        self.assertIn("print view", c[4].text)
        pid = self.preview(self.A_BODY)
        self.assertTrue(self.checks()[1].ok)
        self.assertFalse(self.checks()[2].ok)
        self.live.json("POST", f"/api/events/{self.event}/wall/{B}/pause", {}, headers=self.hdr)
        self.assertTrue(self.checks()[2].ok)
        self.publish(pid, "r2")
        self.report(skip=(B,))
        self.assertTrue(self.checks()[3].ok)
        self.assertFalse(self.checks()[4].ok)
        _, sheet = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": B}, headers=self.hdr)
        self.assertTrue(self.checks()[4].ok)
        self.assertFalse(self.checks()[5].ok)
        self.publish(self.preview(self.B_BODY), "r3")
        self.assertTrue(self.checks()[5].ok)
        self.assertFalse(self.checks()[6].ok)
        with self.live.store.read() as conn:
            code = conn.execute("SELECT check_code FROM sheets WHERE sheet_id=?", (sheet["sheet_id"],)).fetchone()[0]
        self.live.json("POST", f"/api/events/{self.event}/sheets/{sheet['sheet_id']}/events",
                       {"action": "posted", "reason": "drill", "idem_key": "p"}, headers=self.hdr)
        self.assertTrue(self.checks()[6].ok)
        self.assertFalse(self.checks()[7].ok)
        self.live.json("POST", f"/api/events/{self.event}/wall/{B}/resume", {}, headers=self.hdr)
        self.report()
        self.assertTrue(self.checks()[7].ok)
        self.assertFalse(self.checks()[8].ok)
        vol_url = self.live.json("POST", f"/api/events/{self.event}/volunteer-link", {}, headers=self.hdr)[1]["url"]
        vtok = vol_url.split("token=")[1]
        self.live.json("POST", f"/api/vol/{self.event}/sheet",
                       {"sheet_id": sheet["sheet_id"], "code": code, "action": "removed",
                        "actor": "vol:sam", "idem_key": "r",
                        "expected_version": delivery.sheet_versions(self.live.store, self.event)[sheet["sheet_id"]]},
                       headers={"X-Volunteer-Token": vtok})
        self.assertTrue(self.checks()[8].ok)
        status, body = self.live.json("GET", f"/api/events/{self.event}/drill", headers=self.hdr)
        self.assertEqual((status, body["done"]), (200, True))

    def test_E20_without_pausing_B(self):
        self.report()
        self.publish(self.preview(self.A_BODY), "r2")
        self.report()
        step3 = self.checks()[3]
        self.assertFalse(step3.ok)


class NoScreenAndStartOfDayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, now = load_sample()
        self.now = now
        self.event = self.store.create_event("simulated-incident", sample, now)

    def tearDown(self):
        self.tmp.cleanup()

    def swap(self):
        from wrongdoor.publish import ManualChange, preview_manual, publish
        from tests.scenarios import ICEBERG, SPEGEL
        p = preview_manual(self.store, self.event, [ManualChange("swap", SPEGEL, None, None, None, None, ICEBERG)],
                           self.now)
        self.assertEqual(publish(self.store, self.event, p.id, "sw", "d", "desk", self.now).kind, "ok")

    def test_P01(self):
        from wrongdoor.publish import update_rooms
        from wrongdoor.views import door_rev
        update_rooms(self.store, self.event, [{"id": B, "has_screen": False}, {"id": "UB5.132", "has_screen": False}],
                     False, "desk")
        self.swap()
        st = delivery.incident_state(self.store, self.event, 0.0)
        self.assertFalse(st.doors[B].covered)
        self.assertTrue(any(a.startswith(f"{B}: post a sheet") for a in st.actions), st.actions)
        self.assertFalse(any("screen" in a for a in st.actions if a.startswith(B)), st.actions)
        for door in (B, "UB5.132"):
            rev = door_rev(self.store.revisions(self.event), door, 1)
            ticket = delivery.create_sheet(self.store, self.event, door, rev, 0)
            delivery.record_sheet_event(self.store, self.event, ticket.sheet_id, "posted", "vol", "p" + door,
                                        ticket.check_code)
        st = delivery.incident_state(self.store, self.event, 0.0)
        self.assertTrue(st.doors[B].covered)
        self.assertTrue(st.closed)

    def test_P02(self):
        tickets = delivery.create_start_of_day_sheets(self.store, self.event)
        self.assertEqual(sorted(t.sheet_id for t in tickets),
                         ["S-UA2.220-1-01", "S-UB5.132-1-01", "S-UD2.120-1-01", "S-UD2.218A-1-01"])
        for t in tickets:
            delivery.record_sheet_event(self.store, self.event, t.sheet_id, "posted", "vol", "p" + t.sheet_id,
                                        t.check_code)
        self.assertEqual(delivery.incident_state(self.store, self.event, 0.0).doors[B].paper.kind, "current")
        self.swap()
        st = delivery.incident_state(self.store, self.event, 0.0)
        self.assertEqual(st.doors[B].paper.stale_sheets, ("S-UD2.218A-1-01",))
        self.assertIn("Remove old sheet S-UD2.218A-1-01 at UD2.218A", st.actions)
        self.assertEqual(st.doors["UA2.220"].paper.kind, "current")  # untouched doors keep a current sheet


class PhysicalScreenCoverTests(unittest.TestCase):
    """V3 S1: a physically covered screen stays covered even if it keeps polling."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, now = load_sample()
        self.now = now
        self.event = self.store.create_event("simulated-incident", sample, now)
        self.bindings = {r: delivery.bind_door(self.store, self.event, r)[0]
                         for r in ("UA2.220", "UB5.132", "UD2.120", B)}
        self.mono = 100.0

    def tearDown(self):
        self.tmp.cleanup()

    def issue(self, door, binding=None):
        from wrongdoor import views
        revs = self.store.revisions(self.event)
        card = views.door_card(revs, door, 1, self.now.date(), now=self.now)
        b = binding or self.bindings[door]
        return delivery.issue_card(self.store, self.event, door, b, card, views.card_fingerprint(card),
                                   self.mono, day=self.now.date())

    def accept(self, door, issued, binding=None):
        b = binding or self.bindings[door]
        return delivery.accept_receipt(self.store, self.event, door, {
            "binding": b, "epoch": issued.epoch, "serve_seq": issued.serve_seq,
            "door_rev": issued.door_rev, "fingerprint": issued.fingerprint}, self.mono)

    def report_all(self, skip=()):
        for d in sorted(self.bindings):
            if d in skip:
                continue
            self.accept(d, self.issue(d))

    def make_affected(self):
        from dataclasses import replace
        from tests.scenarios import A, close
        head = self.store.head(self.event)
        go = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
        s = replace(head.snapshot, sessions={**head.snapshot.sessions,
                                             go: replace(head.snapshot.sessions[go], room=B)})
        with self.store.transaction() as conn:
            self.store.append_revision(conn, self.event, s, (close(A),), 1, "test", "close A", "desk", "k-s1", "d")

    def state(self):
        return delivery.incident_state(self.store, self.event, self.mono)

    def test_polling_receipt_does_not_clear_physical_cover(self):
        self.make_affected()
        self.report_all()
        self.assertTrue(self.state().doors[B].covered)
        self.assertEqual(delivery.confirm_screen_covered(self.store, self.event, B, "desk"), "recorded")
        # Duplicate cover confirmation is idempotent.
        self.assertEqual(delivery.confirm_screen_covered(self.store, self.event, B, "desk"), "duplicate")
        # Polling continues behind the physical cover!
        self.mono += 1.0
        self.report_all()
        st = self.state()
        ds = st.doors[B]
        self.assertTrue(ds.screen_covered)
        self.assertFalse(ds.display)
        self.assertFalse(ds.covered)
        self.assertFalse(st.closed)
        self.assertTrue(any("Screen covered" in a or "screen covered" in a for a in st.actions), st.actions)

    def test_cover_persists_across_restart_and_rebind_until_restored(self):
        self.make_affected()
        self.report_all()
        delivery.confirm_screen_covered(self.store, self.event, B, "vol:sam")
        # Valid current paper covers a physically covered door; stale paper still blocks closure.
        old_sheet = delivery.create_sheet(self.store, self.event, B, 1, self.mono, day=self.now.date())
        delivery.record_sheet_event(self.store, self.event, old_sheet.sheet_id, "posted", "vol", "p-old",
                                    old_sheet.check_code)
        cur_sheet = delivery.create_sheet(self.store, self.event, B, 2, self.mono, day=self.now.date())
        delivery.record_sheet_event(self.store, self.event, cur_sheet.sheet_id, "posted", "vol", "p-cur",
                                    cur_sheet.check_code)
        st = self.state()
        self.assertTrue(st.doors[B].paper_ok)
        self.assertFalse(st.closed)  # stale old sheet blocks closure
        # Restart (new epoch) and rebind do NOT clear physical cover.
        delivery.reset_epoch()
        new_binding = delivery.bind_door(self.store, self.event, B)[0]
        self.bindings[B] = new_binding
        self.report_all()
        self.assertTrue(self.state().doors[B].screen_covered)
        # Pre-restore card issued now; then restore; delayed receipt from before restore must NOT restore display.
        pre_restore_card = self.issue(B)
        self.assertEqual(delivery.confirm_screen_restored(self.store, self.event, B, "desk"), "recorded")
        self.assertEqual(delivery.confirm_screen_restored(self.store, self.event, B, "desk"), "duplicate")
        self.assertFalse(self.state().doors[B].screen_covered)
        self.assertFalse(self.state().doors[B].display)
        self.assertEqual(self.accept(B, pre_restore_card), "counted")
        self.assertFalse(self.state().doors[B].display)
        # Fresh card issued AFTER restoration restores display.
        self.accept(B, self.issue(B))
        self.assertTrue(self.state().doors[B].display)
        # Remove the stale sheet -> incident closes.
        ver = delivery.sheet_versions(self.store, self.event)[old_sheet.sheet_id]
        delivery.record_sheet_event(self.store, self.event, old_sheet.sheet_id, "removed", "vol", "r-old",
                                    old_sheet.check_code, expected_version=ver)
        self.assertTrue(self.state().closed)


class SheetObservationVersionTests(unittest.TestCase):
    """V3 S3A: a delayed older removal must never clear a newer posting of the same sheet."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, now = load_sample()
        self.now = now
        self.event = self.store.create_event("simulated-incident", sample, now)
        self.sheet = delivery.create_sheet(self.store, self.event, B, 1, 0.0, day=now.date())

    def tearDown(self):
        self.tmp.cleanup()

    def test_delayed_removal_cannot_undo_repost(self):
        # First posting (version 0 -> 1).
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "posted", "A", "p1",
                                        self.sheet.check_code, expected_version=0),
            "recorded")
        # Both clients observed version 1. Client B removes (1 -> 2), someone reposts (2 -> 3).
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "removed", "B", "rB",
                                        self.sheet.check_code, expected_version=1),
            "recorded")
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "posted", "C", "p2",
                                        self.sheet.check_code, expected_version=2),
            "recorded")
        # Client A's delayed removal (still carrying expected_version=1) must be rejected.
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "removed", "A", "rA",
                                        self.sheet.check_code, expected_version=1),
            "rejected:stale_version")
        st = delivery.incident_state(self.store, self.event, 0.0)
        self.assertEqual(st.doors[B].paper.posted_sheets, (self.sheet.sheet_id,))
        # Missing version on an already-observed sheet must also be refused for removal.
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "removed", "A", "rMissing",
                                        self.sheet.check_code),
            "rejected:stale_version")
        # Re-checking version 3 allows genuine removal.
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "removed", "A", "rFresh",
                                        self.sheet.check_code, expected_version=3),
            "recorded")
        self.assertEqual(delivery.incident_state(self.store, self.event, 0.0).doors[B].paper.posted_sheets, ())

    def test_idem_key_checked_before_version_and_conflict_refused(self):
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "posted", "A", "k1",
                                        self.sheet.check_code, expected_version=0),
            "recorded")
        # Same key + same action is duplicate even with old expected_version=0.
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "posted", "A", "k1",
                                        self.sheet.check_code, expected_version=0),
            "duplicate")
        # Same key + different action is rejected as conflict.
        self.assertEqual(
            delivery.record_sheet_event(self.store, self.event, self.sheet.sheet_id, "removed", "A", "k1",
                                        self.sheet.check_code, expected_version=1),
            "rejected:idem_conflict")

    def test_screen_cover_stale_seq_rejected(self):
        from wrongdoor import sheets
        self.assertEqual(sheets.screen_cover_seqs(self.store, self.event), {})
        self.assertEqual(delivery.confirm_screen_covered(self.store, self.event, B, "A", expected_seq=0), "recorded")
        seq1 = sheets.screen_cover_seqs(self.store, self.event)[B]
        self.assertEqual(delivery.confirm_screen_restored(self.store, self.event, B, "desk"), "recorded")
        seq2 = sheets.screen_cover_seqs(self.store, self.event)[B]
        self.assertGreater(seq2, seq1)
        self.assertEqual(
            delivery.confirm_screen_covered(self.store, self.event, B, "stale-vol", expected_seq=0),
            "rejected:stale_screen")
        self.assertEqual(delivery.confirm_screen_covered(self.store, self.event, B, "fresh-vol", expected_seq=seq2),
                         "recorded")
