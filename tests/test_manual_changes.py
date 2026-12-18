"""Manual changes, spec §6 M01–M07."""
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from tests.helpers import t
from tests.scenarios import A, B, C, D, GO, ICEBERG, NOW, SPEGEL
from wrongdoor.fixtures import load_sample
from wrongdoor.model import Session
from wrongdoor.publish import ManualChange, preview_manual, publish
from wrongdoor.store import Store
from wrongdoor.views import door_card

DAY = date(2025, 2, 1)


class ManualChangeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, _ = load_sample()
        self.event = self.store.create_event("simulated-incident", sample, NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def ok(self, changes, key="k"):
        p = preview_manual(self.store, self.event, changes, NOW)
        res = publish(self.store, self.event, p.id, key, "d" + key, "desk", NOW)
        self.assertEqual(res.kind, "ok", (p.outcome, res))
        return res

    def card(self, door):
        return door_card(self.store.revisions(self.event), door, 1, DAY)

    def test_M01(self):
        res = self.ok([ManualChange("swap", SPEGEL, None, None, None, None, ICEBERG)])
        self.assertEqual(res.revision, 2)
        b = self.card(B)
        self.assertEqual([(x.guid, x.previously) for x in b.here], [(ICEBERG, C)])
        self.assertEqual([(r.guid, r.to_room) for r in b.redirects], [(SPEGEL, C)])
        c = self.card(C)
        self.assertEqual([(r.guid, r.to_room) for r in c.redirects], [(ICEBERG, B)])

    def test_M02(self):
        self.ok([ManualChange("retime", GO, None, t("11:00"), t("11:30"), None, None)])
        a = self.card(A)
        self.assertEqual([(r.guid, r.to_room, r.to_start) for r in a.redirects], [(GO, A, t("11:00"))])

    def test_M03(self):
        self.ok([ManualChange("cancel", SPEGEL, None, None, None, None, None)])
        b = self.card(B)
        self.assertEqual([(r.guid, r.state) for r in b.redirects], [(SPEGEL, "not_listed")])
        self.assertEqual(b.here, ())

    def test_M04(self):
        new = Session("replacement-talk", "Replacement talk", B, t("10:30"), t("11:00"), demand=150,
                      demand_kind="given")
        self.ok([ManualChange("cancel", SPEGEL, None, None, None, None, None),
                 ManualChange("add", None, None, None, None, new, None)])
        b = self.card(B)
        self.assertEqual([(x.guid, x.is_new) for x in b.here], [("replacement-talk", True)])
        self.assertEqual([(r.guid, r.state) for r in b.redirects], [(SPEGEL, "not_listed")])

    def test_M05(self):
        p = preview_manual(self.store, self.event, [ManualChange("move", GO, B, None, None, None, None)], NOW)
        self.assertEqual(p.outcome.kind, "impossible")
        self.assertTrue(any("overlap" in line for line in p.outcome.explanation), p.outcome.explanation)
        self.assertEqual(publish(self.store, self.event, p.id, "k", "d", "desk", NOW).kind, "rejected")
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_M06(self):
        move = ManualChange("move", GO, D, None, None, None, None)
        warned = preview_manual(self.store, self.event, [move], NOW)
        self.assertEqual(warned.outcome.kind, "needs_confirmation")
        self.assertTrue(any("292" in line and "340" in line for line in warned.outcome.explanation))
        self.assertEqual(publish(self.store, self.event, warned.id, "k1", "d1", "desk", NOW).kind, "rejected")
        res = self.ok([replace(move, confirm_shortfall=True)], key="k2")
        self.assertIn("seat", self.store.head(self.event).reason)
        self.assertEqual(res.revision, 2)

    def test_M07(self):
        p = preview_manual(self.store, self.event,
                           [ManualChange("move", GO, D, None, None, None, None, confirm_shortfall=True)], NOW)
        self.assertEqual(p.outcome.kind, "manual")
        head = self.store.head(self.event)
        heavier = replace(head.snapshot, sessions={**head.snapshot.sessions,
                                                   GO: replace(head.snapshot.sessions[GO], demand=400)})
        with self.store.transaction() as conn:
            self.store.append_revision(conn, self.event, heavier, (), 1, "seats", "Go now needs 400", "desk", "x", "x")
        res = publish(self.store, self.event, p.id, "k", "d", "desk", NOW)
        self.assertEqual(res.kind, "expired")
        self.assertIn("the seat warning you confirmed has changed", res.reason)
        self.assertEqual(self.store.head(self.event).number, 2)


class ManualChangeHttpTests(unittest.TestCase):
    def test_swap_and_add_over_http(self):
        from tests.webtest import LiveServer

        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now)
            hdr = live.operator_headers()
            body = {"changes": [{"kind": "swap", "guid": SPEGEL, "swap_with": ICEBERG},
                                {"kind": "add", "new": {"title": "Lightning talks", "room": D,
                                                        "start": "2025-02-01T10:30:00+01:00",
                                                        "end": "2025-02-01T11:00:00+01:00", "demand": 100}}]}
            status, prev = live.json("POST", f"/api/events/{ev}/preview", body, headers=hdr)
            self.assertEqual((status, prev["outcome"]["kind"]), (200, "manual"))
            status, res = live.json("POST", f"/api/events/{ev}/publish", {"preview_id": prev["id"], "idem_key": "m"},
                                    headers=hdr)
            self.assertEqual((status, res["revision"]), (200, 2))
            bad = {"changes": [{"kind": "add", "new": {"title": ""}}]}
            self.assertEqual(live.json("POST", f"/api/events/{ev}/preview", bad, headers=hdr)[0], 400)
        finally:
            live.close()


if __name__ == "__main__":
    unittest.main()
