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

    def test_sandbox_power_cut_does_not_affect_live_rehearsal_or_other_sandbox(self):
        from tests.test_naive_board import report
        from wrongdoor import delivery
        from wrongdoor import views

        sandbox = ensure_sandbox(self.live.store)
        sample, now = load_sample()
        live_ev = self.live.store.create_event("live", sample, now, name="Real live")
        reh_ev = self.live.store.create_event("rehearsal", sample, now, name="Rehearsal")
        other_sb = self.live.store.create_event("simulated-incident", sample, now, name="Other sandbox")

        b_sb = delivery.bind_door(self.live.store, sandbox, "UD2.218A")[0]
        b_live = delivery.bind_door(self.live.store, live_ev, "UD2.218A")[0]
        b_reh = delivery.bind_door(self.live.store, reh_ev, "UD2.218A")[0]
        b_other = delivery.bind_door(self.live.store, other_sb, "UD2.218A")[0]

        self.assertEqual(report(self.live.store, sandbox, "UD2.218A", b_sb, 100.0), "counted")
        self.assertEqual(report(self.live.store, live_ev, "UD2.218A", b_live, 100.0), "counted")
        self.assertEqual(report(self.live.store, reh_ev, "UD2.218A", b_reh, 100.0), "counted")
        self.assertEqual(report(self.live.store, other_sb, "UD2.218A", b_other, 100.0), "counted")
        # Issue an in-flight card on the sandbox before the simulated power cut.
        revs = self.live.store.revisions(sandbox)
        card = views.door_card(revs, "UD2.218A", 1, now.date(), now=now)
        inflight = delivery.issue_card(self.live.store, sandbox, "UD2.218A", b_sb, card,
                                       views.card_fingerprint(card), 100.5, day=now.date())
        # Post a sheet on the sandbox to confirm paper survives.
        sheet = delivery.create_sheet(self.live.store, sandbox, "UD2.218A", 1, 100.0, day=now.date())
        delivery.record_sheet_event(self.live.store, sandbox, sheet.sheet_id, "posted", "vol", "p1", sheet.check_code)
        store_before = self.live.app.store

        status, res = self.live.json("POST", f"/api/events/{sandbox}/power-cut", {}, headers=self.hdr)
        self.assertEqual(status, 200, res)
        self.assertIs(self.live.app.store, store_before)

        # Sandbox door resets to unknown_since_restart, paper survives, in-flight receipt rejected.
        sb_st = delivery.incident_state(self.live.store, sandbox, 101.0)
        self.assertEqual(sb_st.doors["UD2.218A"].screen.kind, "unknown_since_restart")
        self.assertEqual(sb_st.doors["UD2.218A"].paper.posted_sheets, (sheet.sheet_id,))
        verdict = delivery.accept_receipt(self.live.store, sandbox, "UD2.218A", {
            "binding": b_sb, "epoch": inflight.epoch, "serve_seq": inflight.serve_seq,
            "door_rev": inflight.door_rev, "fingerprint": inflight.fingerprint}, 101.0)
        self.assertEqual(verdict, "rejected:epoch")

        # Live, rehearsal, and the second sandbox remain completely untouched.
        for label, ev in (("live", live_ev), ("rehearsal", reh_ev), ("other_sandbox", other_sb)):
            st = delivery.incident_state(self.live.store, ev, 101.0)
            self.assertEqual(st.doors["UD2.218A"].screen.kind, "current", label)

        # A real process restart still invalidates ALL events.
        delivery.reset_epoch()
        for label, ev in (("sandbox", sandbox), ("live", live_ev), ("rehearsal", reh_ev), ("other_sandbox", other_sb)):
            st = delivery.incident_state(self.live.store, ev, 102.0)
            self.assertEqual(st.doors["UD2.218A"].screen.kind, "unknown_since_restart", label)


if __name__ == "__main__":
    unittest.main()
