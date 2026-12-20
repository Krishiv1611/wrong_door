import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from tests.helpers import t
from tests.scenarios import A, B, C, D, GO, ICEBERG, SPEGEL, close
from tests.webtest import LiveServer
from wrongdoor.fixtures import load_sample
from wrongdoor.publish import hold, preview_closure, publish
from wrongdoor.store import Store
from wrongdoor.web import HTTPError, Request


class FailingStore(Store):
    fail_writes = False

    @contextmanager
    def transaction(self):
        if self.fail_writes:
            raise sqlite3.OperationalError("database or disk is full")
        with super().transaction() as conn:
            yield conn


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = FailingStore.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, now = load_sample()
        self.event = self.store.create_event("simulated-incident", sample, now)

    def tearDown(self):
        self.tmp.cleanup()

    def r01_preview(self, now=t("10:20"), **kw):
        return preview_closure(self.store, self.event, [close(A)], {}, now, **kw)

    def test_publish_R01(self):
        p = self.r01_preview()
        self.assertEqual(p.outcome.kind, "plan_minimal")
        res = publish(self.store, self.event, p.id, "k1", "d1", "desk", t("10:20"))
        self.assertEqual((res.kind, res.revision), ("ok", 2))
        head = self.store.head(self.event)
        self.assertEqual({g: head.snapshot.sessions[g].room for g in (GO, SPEGEL, ICEBERG)},
                         {GO: B, SPEGEL: C, ICEBERG: D})
        self.assertEqual([c.room for c in head.closures], [A])

    def test_E05_conflict(self):
        first, second = self.r01_preview(), self.r01_preview()
        self.assertEqual(publish(self.store, self.event, first.id, "k1", "d1", "desk", t("10:20")).kind, "ok")
        res = publish(self.store, self.event, second.id, "k2", "d2", "desk", t("10:20"))
        self.assertEqual(res.kind, "conflict")
        self.assertEqual(self.store.head(self.event).number, 2)

    def test_E06_duplicate_after_head_moved(self):
        p = self.r01_preview()
        self.assertEqual(publish(self.store, self.event, p.id, "K", "dK", "desk", t("10:20")).revision, 2)
        self.assertEqual(hold(self.store, self.event, GO, "desk", "k-hold", t("10:20")).revision, 3)
        res = publish(self.store, self.event, p.id, "K", "dK", "desk", t("10:20"))
        self.assertEqual((res.kind, res.revision), ("duplicate", 2))

    def test_same_key_other_digest(self):
        p = self.r01_preview()
        publish(self.store, self.event, p.id, "K", "dK", "desk", t("10:20"))
        self.assertEqual(publish(self.store, self.event, p.id, "K", "other", "desk", t("10:20")).kind, "rejected")

    def test_E16_expiry(self):
        p = self.r01_preview()
        res = publish(self.store, self.event, p.id, "k1", "d1", "desk", t("10:27"))
        self.assertEqual(res.kind, "expired")
        self.assertIn("starts in 3 minutes", res.reason)
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_rejected_repair_leaves_head(self):
        p = preview_closure(self.store, self.event, [close(A)], {GO: 364}, t("10:20"))
        self.assertEqual(p.outcome.kind, "impossible")
        self.assertEqual(publish(self.store, self.event, p.id, "k1", "d1", "desk", t("10:20")).kind, "rejected")
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_R27_override_scoped(self):
        p = self.r01_preview(now=t("10:27"), notice_override_reason="speakers agreed")
        self.assertEqual(p.outcome.kind, "plan_minimal")
        self.assertEqual(publish(self.store, self.event, p.id, "k1", "d1", "desk", t("10:27")).revision, 2)
        q = preview_closure(self.store, self.event, [close(C)], {}, t("10:27"))
        self.assertEqual(q.outcome.kind, "needs_decision")
        self.assertIn(SPEGEL, q.outcome.needs_decision)

    def test_write_failure_not_saved(self):
        p = self.r01_preview()
        self.store.fail_writes = True
        res = publish(self.store, self.event, p.id, "k1", "d1", "desk", t("10:20"))
        self.store.fail_writes = False
        self.assertEqual((res.kind, res.revision), ("not_saved", None))
        self.assertIn("Nothing was published", res.reason)
        self.assertIn("disk is full", res.reason)
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_P03(self):
        """Seats are asked for the affected talks only, defaults labelled assumed; 340/300/280 reproduces R01."""
        from dataclasses import replace
        head = self.store.head(self.event)
        unknown = replace(head.snapshot, sessions={g: replace(x, demand=None, demand_kind=None)
                                                   for g, x in head.snapshot.sessions.items()})
        with self.store.transaction() as conn:
            self.store.append_revision(conn, self.event, unknown, (), 1, "t", "no demands", "t", "u", "u")
        p = self.r01_preview()
        # With assumed demands (80% of the current room) only Go and Spegel are affected: Spegel's 291 fits UA2.220.
        self.assertEqual({(g, d, kind) for g, d, kind in p.affected}, {(GO, 357, "assumed"), (SPEGEL, 291, "assumed")})
        q = preview_closure(self.store, self.event, [close(A)], {GO: 340, SPEGEL: 300}, t("10:20"))
        # Spegel's real 300 no longer fits UA2.220, so Iceberg joins the chain and is asked about next.
        self.assertIn((ICEBERG, 245, "assumed"), q.affected)
        r = preview_closure(self.store, self.event, [close(A)], {GO: 340, SPEGEL: 300, ICEBERG: 280}, t("10:20"))
        self.assertEqual({(m.guid, m.to_room) for m in r.outcome.moves}, {(GO, B), (SPEGEL, C), (ICEBERG, D)})
        self.assertEqual({kind for _, _, kind in r.affected}, {"given"})

    def test_hold(self):
        res = hold(self.store, self.event, GO, "desk", "h1", t("10:20"))
        self.assertEqual((res.kind, res.revision), ("ok", 2))
        self.assertEqual(self.store.head(self.event).snapshot.sessions[GO].status, "held")

    def test_domain_rejects_reversed_closure(self):
        from wrongdoor.model import Closure
        with self.assertRaises(ValueError):
            preview_closure(self.store, self.event, [Closure(A, t("11:00"), t("10:30"))], {}, t("10:20"))
        with self.assertRaises(ValueError):
            preview_closure(self.store, self.event, [Closure(A, t("10:30"), t("10:30"))], {}, t("10:20"))
        with self.assertRaises(ValueError):
            preview_closure(self.store, self.event, [Closure("NOPE", t("10:30"), t("11:00"))], {}, t("10:20"))
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_revision_reason_keeps_every_line(self):
        p = self.r01_preview()
        res = publish(self.store, self.event, p.id, "all-lines", "dall", "desk", t("10:20"))
        self.assertEqual(res.kind, "ok")
        reason = self.store.head(self.event).reason
        for line in p.outcome.explanation:
            self.assertIn(line, reason)

    def test_zero_change_publish_writes_nothing(self):
        from wrongdoor.publish import ManualChange, preview_manual

        p = preview_manual(self.store, self.event, [ManualChange("move", GO, A, None, None, None, None)], t("10:20"))
        res = publish(self.store, self.event, p.id, "noop", "dnoop", "desk", t("10:20"))
        self.assertEqual(res.kind, "unchanged")
        self.assertEqual(self.store.head(self.event).number, 1)


class PublishHttpTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now)

    def tearDown(self):
        self.live.close()

    def body(self):
        return {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
                "demands": {}}

    def test_preview_then_publish_over_http(self):
        hdr = self.live.operator_headers()
        status, prev = self.live.json("POST", f"/api/events/{self.event}/preview", self.body(), headers=hdr)
        self.assertEqual(status, 200)
        self.assertEqual(prev["outcome"]["kind"], "plan_minimal")
        status, res = self.live.json("POST", f"/api/events/{self.event}/publish",
                                     {"preview_id": prev["id"], "idem_key": "k1"}, headers=hdr)
        self.assertEqual((status, res["kind"], res["revision"]), (200, "ok", 2))

    def test_reopen_and_close_over_http(self):
        hdr = self.live.operator_headers()
        _, prev = self.live.json("POST", f"/api/events/{self.event}/preview", self.body(), headers=hdr)
        self.live.json("POST", f"/api/events/{self.event}/publish", {"preview_id": prev["id"], "idem_key": "1"},
                       headers=hdr)
        second = {"closures": [{"room": B, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
                  "reopen": [A]}
        status, prev = self.live.json("POST", f"/api/events/{self.event}/preview", second, headers=hdr)
        self.assertEqual((status, [m["to_room"] for m in prev["outcome"]["moves"]]), (200, [A]))
        status, restore = self.live.json("POST", f"/api/events/{self.event}/preview", {"restore_rev": 1}, headers=hdr)
        self.assertEqual((status, restore["outcome"]["kind"]), (200, "impossible"))

    def test_operator_route_needs_key(self):
        path = f"/api/events/{self.event}/preview"
        self.assertEqual(self.live.json("POST", path, self.body())[0], 403)
        cross = dict(self.live.operator_headers(), Origin="http://evil.example")
        self.assertEqual(self.live.json("POST", path, self.body(), headers=cross)[0], 403)
        app = self.live.app
        route, _ = app.match("POST", path)
        remote = Request("POST", path, {}, {}, {"x-operator-key": app.operator_key}, b"", "192.168.1.50")
        with self.assertRaises(HTTPError) as ctx:
            app.check_auth(route, remote)
        self.assertEqual(ctx.exception.status, 403)

    def test_bad_preview_inputs(self):
        hdr = self.live.operator_headers()
        base_c = {"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}
        cases = [
            ("reversed", f"/api/events/{self.event}/preview",
             {"closures": [{"room": A, "start": "2025-02-01T11:00:00+01:00", "end": "2025-02-01T10:30:00+01:00"}]}),
            ("equal", f"/api/events/{self.event}/preview",
             {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T10:30:00+01:00"}]}),
            ("unknown_room", f"/api/events/{self.event}/preview",
             {"closures": [{"room": "NOPE", "start": base_c["start"], "end": base_c["end"]}]}),
            ("naive", f"/api/events/{self.event}/preview",
             {"closures": [{"room": A, "start": "2025-02-01T10:30:00", "end": "2025-02-01T11:00:00"}]}),
            ("wrong_offset", f"/api/events/{self.event}/preview",
             {"closures": [{"room": A, "start": "2025-02-01T10:30:00+02:00", "end": "2025-02-01T11:00:00+02:00"}]}),
            ("duplicate_closure", f"/api/events/{self.event}/preview",
             {"closures": [base_c, base_c]}),
            ("bool_demand", f"/api/events/{self.event}/preview", {"closures": [base_c], "demands": {GO: True}}),
            ("float_demand", f"/api/events/{self.event}/preview", {"closures": [base_c], "demands": {GO: 2.5}}),
            ("str_demand", f"/api/events/{self.event}/preview", {"closures": [base_c], "demands": {GO: "5"}}),
            ("zero_demand", f"/api/events/{self.event}/preview", {"closures": [base_c], "demands": {GO: 0}}),
            ("blank_override", f"/api/events/{self.event}/preview",
             {"closures": [base_c], "notice_override_reason": "   "}),
            ("unknown_reopen", f"/api/events/{self.event}/preview", {"closures": [], "reopen": [A]}),
            ("bool_seats", f"/api/events/{self.event}/rooms", {"rooms": [{"id": A, "seats": True}]}),
            ("neg_seats", f"/api/events/{self.event}/rooms", {"rooms": [{"id": A, "seats": -1}]}),
            ("bool_notice", f"/api/events/{self.event}/settings", {"notice_min": True}),
            ("high_notice", f"/api/events/{self.event}/settings", {"notice_min": 121}),
            ("zero_pct", f"/api/events/{self.event}/settings", {"assumed_demand_pct": 0}),
            ("high_pct", f"/api/events/{self.event}/settings", {"assumed_demand_pct": 101}),
        ]
        for label, path, body in cases:
            st, res = self.live.json("POST", path, body, headers=hdr)
            self.assertIn(st, (400, 422), (label, st, res))
        self.assertEqual(self.live.store.head(self.event).number, 1)

    def test_reopen_only_is_allowed(self):
        hdr = self.live.operator_headers()
        _, prev = self.live.json("POST", f"/api/events/{self.event}/preview", self.body(), headers=hdr)
        self.assertEqual(self.live.json("POST", f"/api/events/{self.event}/publish",
                                        {"preview_id": prev["id"], "idem_key": "c1"}, headers=hdr)[0], 200)
        st, reopen = self.live.json("POST", f"/api/events/{self.event}/preview",
                                    {"closures": [], "reopen": [A]}, headers=hdr)
        self.assertEqual(st, 200, reopen)
        self.assertEqual(reopen["outcome"]["kind"], "plan_minimal")

    def test_touching_intervals_are_fine(self):
        hdr = self.live.operator_headers()
        st, res = self.live.json("POST", f"/api/events/{self.event}/preview", {"closures": [
            {"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"},
            {"room": A, "start": "2025-02-01T11:00:00+01:00", "end": "2025-02-01T11:30:00+01:00"},
        ]}, headers=hdr)
        self.assertEqual(st, 200, res)

    def test_setup_rejected_changes_nothing(self):
        hdr = self.live.operator_headers()
        st, res = self.live.json("PUT", f"/api/events/{self.event}/setup", {
            "base_rev": 1, "rooms": [{"id": A, "seats": -5}],
            "settings": {"notice_min": 15}, "confirm_shortfall": False,
        }, headers=hdr)
        self.assertEqual(st, 422, res)
        self.assertEqual(self.live.store.head(self.event).number, 1)
        self.assertNotEqual(self.live.store.event(self.event)["notice_min"], 15)
        # Shortfall warning without consent rejects the whole save (settings unchanged too).
        st2, res2 = self.live.json("PUT", f"/api/events/{self.event}/setup", {
            "base_rev": 1, "rooms": [{"id": "UD2.218A", "seats": 250}],
            "settings": {"notice_min": 20}, "confirm_shortfall": False,
        }, headers=hdr)
        self.assertEqual(st2, 422, res2)
        self.assertEqual(self.live.store.head(self.event).number, 1)
        self.assertNotEqual(self.live.store.event(self.event)["notice_min"], 20)

    def test_setup_no_op_has_no_revision(self):
        hdr = self.live.operator_headers()
        st, res = self.live.json("PUT", f"/api/events/{self.event}/setup", {
            "base_rev": 1, "rooms": [{"id": A, "seats": 446}],
            "settings": {"notice_min": 5, "assumed_demand_pct": 80}, "confirm_shortfall": False,
        }, headers=hdr)
        self.assertEqual((st, res["kind"]), (200, "unchanged"), res)
        self.assertEqual(self.live.store.head(self.event).number, 1)

    def test_setup_success_is_one_revision(self):
        hdr = self.live.operator_headers()
        st, res = self.live.json("PUT", f"/api/events/{self.event}/setup", {
            "base_rev": 1, "rooms": [{"id": "UA2.220", "seats": 300, "has_screen": False}],
            "settings": {"notice_min": 12, "assumed_demand_pct": 75, "name": "New Name"},
            "confirm_shortfall": False,
        }, headers=hdr)
        self.assertEqual((st, res["kind"], res["revision"]), (200, "ok", 2), res)
        self.assertEqual(self.live.store.head(self.event).snapshot.rooms["UA2.220"].seats, 300)
        self.assertEqual(self.live.store.event(self.event)["notice_min"], 12)
        self.assertEqual(self.live.store.event(self.event)["name"], "New Name")

    def test_setup_stale_base_rev_conflicts(self):
        hdr = self.live.operator_headers()
        st, res = self.live.json("PUT", f"/api/events/{self.event}/setup", {
            "base_rev": 99, "rooms": [], "settings": {"notice_min": 10}, "confirm_shortfall": False,
        }, headers=hdr)
        self.assertEqual((st, res["kind"]), (409, "conflict"), res)
        self.assertEqual(self.live.store.head(self.event).number, 1)

    def _make_rehearsal(self, name="My Conf"):
        from wrongdoor import delivery
        sample, now = load_sample()
        ev = self.live.store.create_event("rehearsal", sample, now, name=name)
        delivery.bind_door(self.live.store, ev, A, kind="device")
        delivery.create_sheet(self.live.store, ev, A, 1, 0.0)
        delivery.create_pairing_code(self.live.store, ev, "door", A)
        delivery.create_volunteer_token(self.live.store, ev)
        return ev

    def test_go_live_makes_fresh_event(self):
        hdr = self.live.operator_headers()
        reh = self._make_rehearsal("Autumn Conf")
        _, prev = self.live.json("POST", f"/api/events/{reh}/preview", self.body(), headers=hdr)
        self.live.json("POST", f"/api/events/{reh}/publish", {"preview_id": prev["id"], "idem_key": "r"}, headers=hdr)
        st, res = self.live.json("POST", f"/api/events/{reh}/go-live", {"confirm_name": "Autumn Conf"}, headers=hdr)
        self.assertEqual(st, 200, res)
        live_ev = res["event_id"]
        self.assertNotEqual(live_ev, reh)
        info = self.live.store.event(live_ev)
        self.assertEqual((info["kind"], info["replay_now"], info["name"]), ("live", None, "Autumn Conf"))
        self.assertEqual(self.live.store.head(live_ev).closures, self.live.store.head(reh).closures)
        self.assertEqual(self.live.store.event(reh)["kind"], "rehearsal")
        _, state = self.live.json("GET", f"/api/events/{live_ev}/state", headers=hdr)
        self.assertEqual(state["mode"], "live")
        _, rstate = self.live.json("GET", f"/api/events/{reh}/state", headers=hdr)
        self.assertEqual(rstate["mode"], "rehearsal")

    def test_go_live_needs_exact_name(self):
        hdr = self.live.operator_headers()
        reh = self._make_rehearsal("Autumn Conf")
        st, _ = self.live.json("POST", f"/api/events/{reh}/go-live", {"confirm_name": "autumn conf"}, headers=hdr)
        self.assertEqual(st, 422)
        st2, _ = self.live.json("POST", f"/api/events/{reh}/go-live", {"confirm_name": ""}, headers=hdr)
        self.assertEqual(st2, 422)

    def test_live_event_has_no_old_bindings(self):
        hdr = self.live.operator_headers()
        reh = self._make_rehearsal("Autumn Conf")
        _, res = self.live.json("POST", f"/api/events/{reh}/go-live", {"confirm_name": "Autumn Conf"}, headers=hdr)
        live_ev = res["event_id"]
        with self.live.store.read() as conn:
            for tbl in ("bindings", "sheets", "pairing_codes", "volunteer_tokens"):
                cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE event_id=?", (live_ev,)).fetchone()[0]
                self.assertEqual(cnt, 0, tbl)

    def test_go_live_refused_from_sandbox(self):
        hdr = self.live.operator_headers()
        name = self.live.store.event(self.event)["name"]
        st, _ = self.live.json("POST", f"/api/events/{self.event}/go-live", {"confirm_name": name}, headers=hdr)
        self.assertIn(st, (403, 409, 422))
        _, state = self.live.json("GET", f"/api/events/{self.event}/state", headers=hdr)
        self.assertEqual(state["mode"], "sandbox")

    def test_alternate_venue_full_unseeded_journey(self):
        import http.client
        import json
        import tempfile
        from pathlib import Path
        from urllib.parse import quote
        from tests.test_formats import multipart
        from wrongdoor.drillscript import _Server

        rooms_csv = b"room,seats,screen\nHALL-A,120,yes\nANNEX-2,120,yes\n"
        talks_csv = (
            "id,date,start,end,room,title,demand,track,utc_offset\n"
            "t-01:alpha,2026-05-01,10:00,10:30,HALL-A,Opening: Signals & Noise,80,Core,+02:00\n"
            "t-02:beta,2026-05-01,11:00,11:30,ANNEX-2,Opening: Signals (Part 2),60,Core,+02:00\n"
        ).encode("utf-8")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            data_dir = Path(tmp) / "data"
            srv = _Server(data_dir, port=0)
            try:
                raw_body, ctype = multipart({
                    "schedule": ("talks.csv", talks_csv),
                    "rooms": ("rooms.csv", rooms_csv),
                    "name": (None, b"City Meet"),
                    "utc_offset": (None, b"+02:00"),
                })
                con = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
                try:
                    con.request("POST", "/api/events/import", raw_body, {
                        "Host": f"127.0.0.1:{srv.port}", "Origin": f"http://127.0.0.1:{srv.port}",
                        "X-Operator-Key": srv.key, "Content-Type": ctype,
                    })
                    resp = con.getresponse()
                    st, imp = resp.status, json.loads(resp.read())
                finally:
                    con.close()
                self.assertEqual(st, 200, imp)
                ev = imp["event_id"]
                _, st0 = srv.call("GET", f"/api/events/{ev}/state", operator=True)
                self.assertEqual(st0["mode"], "rehearsal")
                # Two competing previews at head 1 -> A wins, B conflicts (409).
                cl_a = {"closures": [{"room": "HALL-A", "start": "2026-05-01T10:00:00+02:00",
                                      "end": "2026-05-01T10:30:00+02:00"}], "demands": {}}
                cl_b = {"closures": [{"room": "HALL-A", "start": "2026-05-01T10:00:00+02:00",
                                      "end": "2026-05-01T10:45:00+02:00"}], "demands": {}}
                spa, pa = srv.call("POST", f"/api/events/{ev}/preview", cl_a, operator=True)
                spb, pb = srv.call("POST", f"/api/events/{ev}/preview", cl_b, operator=True)
                self.assertEqual(spa, 200, pa)
                self.assertEqual(spb, 200, pb)
                self.assertEqual(srv.call("POST", f"/api/events/{ev}/publish",
                                          {"preview_id": pa["id"], "idem_key": "pub-a"}, operator=True)[0], 200)
                self.assertEqual(srv.call("POST", f"/api/events/{ev}/publish",
                                          {"preview_id": pb["id"], "idem_key": "pub-b"}, operator=True)[0], 409)
                # Print sheet for rev 2, then publish rev 3 (reopen HALL-A, close ANNEX-2).
                _, sh = srv.call("POST", f"/api/events/{ev}/sheets", {"door": "HALL-A"}, operator=True)
                _, pg = srv.call("GET", sh["url"], operator=True)
                code = pg.decode("utf-8").split('class="sheet-code">')[1].split("<")[0]
                _, vlink = srv.call("POST", f"/api/events/{ev}/volunteer-link", {}, operator=True)
                vol = {"X-Volunteer-Token": vlink["url"].split("token=")[1]}
                _, p3 = srv.call("POST", f"/api/events/{ev}/preview", {
                    "closures": [{"room": "ANNEX-2", "start": "2026-05-01T10:00:00+02:00",
                                  "end": "2026-05-01T10:30:00+02:00"}], "reopen": ["HALL-A"],
                }, operator=True)
                self.assertEqual(srv.call("POST", f"/api/events/{ev}/publish",
                                          {"preview_id": p3["id"], "idem_key": "pub-3"}, operator=True)[0], 200)
                # Bind HALL-A, receive receipt, post & remove stale sheet with check code.
                _, pair_code = srv.call("POST", f"/api/events/{ev}/pairing-code",
                                        {"role": "door", "door": "HALL-A"}, operator=True)
                _, paired = srv.call("POST", "/api/pair", {"code": pair_code["code"]})
                frag = paired["url"].split("#", 1)[1]
                qs = dict(x.split("=", 1) for x in frag.split("&"))
                _, card = srv.call("GET", f"/api/doors/{ev}/HALL-A/card?binding={qs['binding']}&token={qs['token']}")
                self.assertEqual(srv.call("POST", f"/api/doors/{ev}/HALL-A/receipt", {
                    "binding": qs["binding"], "epoch": card["epoch"], "serve_seq": card["serve_seq"],
                    "door_rev": card["door_rev"], "fingerprint": card["fingerprint"],
                }, headers={"X-Door-Token": qs["token"]})[0], 200)
                st_p, _ = srv.call("POST", f"/api/vol/{ev}/sheet", {
                    "sheet_id": sh["sheet_id"], "action": "posted", "code": code,
                    "actor": "Jo", "idem_key": "vp", "expected_version": 0,
                }, headers=vol)
                self.assertEqual(st_p, 200)
                st_r, _ = srv.call("POST", f"/api/vol/{ev}/sheet", {
                    "sheet_id": sh["sheet_id"], "action": "removed", "code": code,
                    "actor": "Jo", "idem_key": "vr", "expected_version": 1,
                }, headers=vol)
                self.assertEqual(st_r, 200)
            finally:
                srv.stop()
            # Restart real subprocess on the same data directory and recheck original talk link.
            again = _Server(data_dir)
            try:
                _, st_after = again.call("GET", f"/api/events/{ev}/state", operator=True)
                self.assertEqual(st_after["head"], 3)
                ha = next(d for d in st_after["doors"] if d["door"] == "HALL-A")
                self.assertEqual(ha["screen"]["kind"], "unknown_since_restart")
                tst, tbody = again.call("GET", f"/t/{quote('t-01:alpha', safe='')}?e={ev}")
                self.assertEqual(tst, 200)
                self.assertIn("Opening: Signals &amp; Noise", tbody.decode("utf-8"))
            finally:
                again.stop()


if __name__ == "__main__":
    unittest.main()
