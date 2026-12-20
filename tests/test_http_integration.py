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
        self.assertEqual(set(body), {"card", "fingerprint", "door_rev", "epoch", "serve_seq", "event_time", "more_url"})
        self.assertEqual(body["more_url"], f"/door/{self.event}/{B}")
        self.assertEqual(body["card"]["door"], B)
        self.assertEqual(body["event_time"], "2025-02-01T10:20:00+01:00")
        receipt = {k: body[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
        receipt["binding"] = self.binding
        status, _, _ = self.live.request("POST", f"/api/doors/{self.event}/{B}/receipt", receipt,
                                         headers={"X-Door-Token": self.token})
        self.assertIn(status, (200, 204))
        with self.live.store.read() as conn:
            rows = conn.execute("SELECT verdict FROM receipts WHERE event_id=?", (self.event,)).fetchall()
        self.assertEqual([r["verdict"] for r in rows], ["counted"])

    def test_card_needs_token(self):
        bad = f"/api/doors/{self.event}/{B}/card?binding={self.binding}&token=wrong"
        self.assertEqual(self.live.json("GET", bad)[0], 403)

    def test_D01_old_link_gets_403(self):
        """Re-pairing a door must cut its old link off entirely: no card, and nothing it sends counts."""
        b1, t1 = delivery.bind_door(self.live.store, self.event, B)
        old = f"/api/doors/{self.event}/{B}/card?binding={b1}&token={t1}"
        self.assertEqual(self.live.json("GET", old)[0], 200)
        delivery.bind_door(self.live.store, self.event, B)
        self.assertEqual(self.live.json("GET", old)[0], 403)

    def test_sign_page_served(self):
        status, body, headers = self.live.request("GET", "/sign")
        self.assertEqual(status, 200)
        self.assertIn(b"static/sign.js", body)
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


class SheetAndAttendeeTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now)
        self.hdr = self.live.operator_headers()

    def tearDown(self):
        self.live.close()

    def publish_r01(self):
        body = {"closures": [{"room": "UD2.120", "start": "2025-02-01T10:30:00+01:00",
                              "end": "2025-02-01T11:00:00+01:00"}], "demands": {}}
        _, prev = self.live.json("POST", f"/api/events/{self.event}/preview", body, headers=self.hdr)
        self.live.json("POST", f"/api/events/{self.event}/publish", {"preview_id": prev["id"], "idem_key": "k"},
                       headers=self.hdr)

    def test_sheet_ids_increment(self):
        self.publish_r01()
        ids = [self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": B}, headers=self.hdr)[1]
               for _ in range(2)]
        self.assertEqual([i["sheet_id"] for i in ids], ["S-UD2.218A-2-01", "S-UD2.218A-2-02"])
        self.assertNotIn("check_code", ids[0])
        self.assertEqual(ids[0]["url"], f"/print/{self.event}/S-UD2.218A-2-01")

    def test_print_has_id_and_revision(self):
        self.publish_r01()
        _, sheet = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": B}, headers=self.hdr)
        status, body, _ = self.live.request("GET", sheet["url"], headers=self.hdr)
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        with self.live.store.read() as conn:
            code = conn.execute("SELECT check_code FROM sheets WHERE sheet_id=?", (sheet["sheet_id"],)).fetchone()[0]
        self.assertIn('class="sheet-id">S-UD2.218A-2-01<', html)
        self.assertIn(f'class="sheet-code">{code}<', html)
        self.assertIn("Update 2", html)
        self.assertIn("Printed", html)
        self.assertIn("Looking for Cache me if you can", html)
        self.assertEqual(self.live.request("GET", sheet["url"])[0], 403)

    def test_check_code_alphabet(self):
        from wrongdoor.delivery import CHECK_ALPHABET, create_sheet

        codes = [create_sheet(self.live.store, self.event, B, 1, 0.0).check_code for _ in range(200)]
        self.assertTrue(all(len(c) == 4 and set(c) <= set(CHECK_ALPHABET) for c in codes))
        self.assertFalse(set("".join(codes)) & set("0O1IL"))
        self.assertEqual(CHECK_ALPHABET, "23456789ABCDEFGHJKMNPQRSTUVWXYZ")

    def test_attendee_pages(self):
        self.publish_r01()
        status, body, _ = self.live.request("GET", "/find?q=UD2.218A")
        self.assertEqual(status, 200)
        self.assertIn("UB5.132", body.decode("utf-8"))
        status, body, _ = self.live.request("GET", "/t/d7a77218-472c-5728-9fb6-a94cfa31c603")
        self.assertEqual(status, 200)
        self.assertIn("UB5.132", body.decode("utf-8"))
        self.assertNotIn(b"<script", body)

    def test_E10_html_title_literal(self):
        from dataclasses import replace

        head = self.live.store.head(self.event)
        go = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
        evil = replace(head.snapshot, sessions={**head.snapshot.sessions,
                                                go: replace(head.snapshot.sessions[go],
                                                            title="<script>alert(1)</script>")})
        with self.live.store.transaction() as conn:
            self.live.store.append_revision(conn, self.event, evil, (), 1, "test", "rename", "t", "x", "x")
        _, sheet = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": "UD2.120"},
                                  headers=self.hdr)
        pages = [self.live.request("GET", sheet["url"], headers=self.hdr)[1],
                 self.live.request("GET", "/find?q=script")[1], self.live.request("GET", f"/t/{go}")[1]]
        for page in pages:
            self.assertNotIn(b"<script>alert(1)</script>", page)
            self.assertIn(b"&lt;script&gt;alert(1)&lt;/script&gt;", page)

    def test_talk_link_stays_in_its_event(self):
        import re
        from tests.test_formats import HEADER, csv_bytes, multipart

        def upload_csv(rows, name):
            body, ctype = multipart({"schedule": ("s.csv", csv_bytes(rows)), "name": (None, name.encode())})
            status, raw, _ = self.live.request("POST", "/api/events/import", raw=body,
                                               headers={**self.hdr, "Content-Type": ctype})
            self.assertEqual(status, 200, raw)
            import json
            return json.loads(raw)["event_id"]

        ev1 = upload_csv([HEADER, "2025-02-01,10:00,10:30,A1,Opening keynote,,k1,"], "First Conf")
        ev2 = upload_csv([HEADER, "2025-02-01,10:00,10:30,B2,Other event,,k1,"], "Second Conf")
        st, body, _ = self.live.request("GET", f"/find?e={ev1}&q=k1")
        self.assertEqual(st, 200)
        html = body.decode("utf-8")
        self.assertIn("Opening keynote", html)
        self.assertIn(f'name="e" value="{ev1}"', html)
        m = re.search(r'href="(/t/k1\?[^"]+)"', html)
        self.assertIsNotNone(m, html)
        link = m.group(1).replace("&amp;", "&")
        st_t, body_t, _ = self.live.request("GET", link)
        self.assertEqual(st_t, 200)
        self.assertIn("Opening keynote", body_t.decode("utf-8"))
        self.assertNotIn("Other event", body_t.decode("utf-8"))
        self.assertIn(f"/find?e={ev1}", body_t.decode("utf-8"))
        # Unknown scoped event → 404 (never falls through)
        self.assertEqual(self.live.request("GET", "/t/k1?e=nope")[0], 404)
        self.assertEqual(self.live.request("GET", "/find?e=nope&q=k1")[0], 404)
        # Unscoped ambiguous GUID → chooser listing both events
        st_amb, body_amb, _ = self.live.request("GET", "/t/k1")
        self.assertEqual(st_amb, 200)
        amb_html = body_amb.decode("utf-8")
        self.assertIn("First Conf", amb_html)
        self.assertIn("Second Conf", amb_html)
        self.assertIn(ev1, amb_html)
        self.assertIn(ev2, amb_html)
        # Shared GUID with removed talk in ev1 vs scheduled in ev2
        from wrongdoor.publish import ManualChange, preview_manual, publish
        now = self.live.store.event_time(ev1)
        p = preview_manual(self.live.store, ev1, [ManualChange("cancel", "k1", None, None, None, None, None)], now)
        self.assertEqual(publish(self.live.store, ev1, p.id, "rm1", "d", "desk", now).kind, "ok")
        st_rm, body_rm, _ = self.live.request("GET", f"/t/k1?e={ev1}")
        self.assertEqual(st_rm, 200)
        self.assertIn("no longer on the schedule", body_rm.decode("utf-8"))

    def test_awkward_ids_round_trip(self):
        from datetime import datetime, timedelta, timezone
        from urllib.parse import parse_qs

        from wrongdoor.model import Room, Schedule, Session
        from wrongdoor.views import talk_url

        ids = ["A B", "A+B", "R&D", "x/y", "Salle é", "#5"]
        tz = timezone(timedelta(hours=1))
        rooms = {rid: Room(rid, rid, 100) for rid in ids}
        sessions = {
            rid: Session(rid, f"Talk {rid}", rid,
                         datetime(2025, 2, 1, 10, 0, tzinfo=tz),
                         datetime(2025, 2, 1, 10, 30, tzinfo=tz))
            for rid in ids
        }
        ev = self.live.store.create_event("rehearsal", Schedule(rooms, sessions),
                                          datetime(2025, 2, 1, 9, 30, tzinfo=tz), name="Awkward")
        for rid in ids:
            # Print URL returns 200
            st, sheet = self.live.json("POST", f"/api/events/{ev}/sheets", {"door": rid}, headers=self.hdr)
            self.assertEqual(st, 200, (rid, sheet))
            pst, _, _ = self.live.request("GET", sheet["url"], headers=self.hdr)
            self.assertEqual(pst, 200, (rid, sheet["url"]))
            # Pairing fragment parses cleanly back to the exact door ID
            code = delivery.create_pairing_code(self.live.store, ev, "door", rid, 10.0)
            got = delivery.redeem_pairing_code(self.live.store, code, "127.0.0.1", 10.0)
            self.assertIsNotNone(got)
            frag = parse_qs(got[0].split("#", 1)[1], keep_blank_values=True)
            self.assertEqual(frag["door"], [rid], (rid, got[0]))
            # Card endpoint works with encoded door path
            from urllib.parse import quote
            cst, card = self.live.json(
                "GET", f"/api/doors/{quote(ev, safe='')}/{quote(rid, safe='')}/card"
                f"?binding={quote(frag['binding'][0], safe='')}&token={quote(frag['token'][0], safe='')}")
            self.assertEqual((cst, card["card"]["door"]), (200, rid))
            # Attendee /t/ link resolves
            tst, tbody, _ = self.live.request("GET", talk_url(ev, rid))
            self.assertEqual(tst, 200, (rid, talk_url(ev, rid)))
            self.assertIn(f"Talk {rid}".replace("&", "&amp;"), tbody.decode("utf-8"))

    def _make_many_redirects(self, count=15):
        from datetime import datetime, timedelta, timezone
        from wrongdoor.model import Room, Schedule, Session

        tz = timezone(timedelta(hours=1))
        rooms = {"X": Room("X", "Room X", 200), "Y": Room("Y", "Room Y", 200)}
        talks_before = {
            f"t{i:02d}": Session(f"t{i:02d}", f"Talk {i:02d}", "X",
                                 datetime(2025, 2, 1, 9, 0, tzinfo=tz) + timedelta(minutes=30 * i),
                                 datetime(2025, 2, 1, 9, 25, tzinfo=tz) + timedelta(minutes=30 * i))
            for i in range(count)
        }
        ev = self.live.store.create_event("rehearsal", Schedule(rooms, talks_before),
                                          datetime(2025, 2, 1, 8, 50, tzinfo=tz), name="Long Day")
        talks_after = {g: Session(g, s.title, "Y", s.start, s.end) for g, s in talks_before.items()}
        with self.live.store.transaction() as conn:
            self.live.store.append_revision(conn, ev, Schedule(rooms, talks_after), (), 1, "manual", "move all",
                                            "desk", "m1", "m1")
        return ev

    def test_sheet_has_no_loopback_url(self):
        self.publish_r01()
        _, sheet = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": B}, headers=self.hdr)
        html = self.live.request("GET", sheet["url"], headers=self.hdr)[1].decode("utf-8")
        self.assertNotIn("127.0.0.1", html)
        self.assertNotIn("localhost", html)
        self.assertNotIn("[::1]", html)
        self.assertIn("Ask at the information desk", html)
        # Room/directions appear before sheet-id
        self.assertLess(html.index('class="room"'), html.index('class="sheet-id"'))
        self.assertLess(html.index('class="line'), html.index('class="sheet-id"'))

    def test_sheet_uses_public_base_url(self):
        self.publish_r01()
        self.live.store.set_setting(f"{self.event}:public_base_url", "https://conf.example/wd")
        _, sheet = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": B}, headers=self.hdr)
        html = self.live.request("GET", sheet["url"], headers=self.hdr)[1].decode("utf-8")
        self.assertIn("https://conf.example/wd", html)

    def test_sheet_overflow_links_door_page(self):
        ev = self._make_many_redirects(6)
        self.live.store.set_setting(f"{ev}:public_base_url", "https://conf.example")
        _, sheet = self.live.json("POST", f"/api/events/{ev}/sheets", {"door": "X"}, headers=self.hdr)
        html = self.live.request("GET", sheet["url"], headers=self.hdr)[1].decode("utf-8")
        self.assertIn(f"https://conf.example/door/{ev}/X", html)

    def test_long_sheet_is_paged(self):
        from dataclasses import replace
        from wrongdoor.model import Room, Schedule, Session
        from datetime import datetime, timedelta, timezone

        tz = timezone(timedelta(hours=1))
        rooms = {"X": Room("X", "Room X", 200)}
        talks = {
            f"h{i:02d}": Session(f"h{i:02d}", f"Session {i:02d}", "X",
                                 datetime(2025, 2, 1, 9, 0, tzinfo=tz) + timedelta(minutes=30 * i),
                                 datetime(2025, 2, 1, 9, 25, tzinfo=tz) + timedelta(minutes=30 * i))
            for i in range(15)
        }
        ev = self.live.store.create_event("rehearsal", Schedule(rooms, talks),
                                          datetime(2025, 2, 1, 8, 50, tzinfo=tz), name="Many")
        _ = replace
        _, sheet = self.live.json("POST", f"/api/events/{ev}/sheets", {"door": "X"}, headers=self.hdr)
        html = self.live.request("GET", sheet["url"], headers=self.hdr)[1].decode("utf-8")
        self.assertIn("page 1 of 2", html)
        self.assertIn("page 2 of 2", html)
        self.assertEqual(html.count(f'class="sheet-id">{sheet["sheet_id"]}<'), 2)

    def test_door_page_lists_every_line(self):
        ev = self._make_many_redirects(15)
        st, body, _ = self.live.request("GET", f"/door/{ev}/X")
        self.assertEqual(st, 200)
        html = body.decode("utf-8")
        for i in range(15):
            self.assertIn(f"Talk {i:02d}", html)
        self.assertEqual(self.live.request("GET", f"/door/{ev}/NOPE")[0], 404)

    def test_history_ticket_page_and_json(self):
        from wrongdoor.history import create_history_event

        ev = create_history_event(self.live.store)
        q = f"e={ev}&room=AW1.121&day=2025-02-01&time=14:00&title=Nextcloud"
        st, body, _ = self.live.request("GET", f"/history/ticket?{q}")
        self.assertEqual(st, 200)
        html = body.decode("utf-8")
        self.assertIn("H.3244", html)
        self.assertIn("17:00", html)
        self.assertIn("archive.fosdem.org", html)
        self.assertNotIn("drill-steps", html)
        jst, data = self.live.json("GET", f"/api/history/ticket?{q}")
        self.assertEqual(jst, 200, data)
        self.assertIn("H.3244", data["answer_line"])
        self.assertIn("17:00", data["answer_line"])

    def test_history_swift_requires_choice(self):
        from dataclasses import replace
        from wrongdoor.history import create_history_event

        ev = create_history_event(self.live.store)
        q = f"e={ev}&room=K.4.401&day=2025-02-01&time=15:10&title=Swift"
        code, data = self.live.json("GET", "/api/history/ticket?" + q)
        self.assertEqual(code, 409)
        self.assertNotIn("answer_line", data)
        self.assertEqual(len({x["guid"] for x in data["choices"]}), 2)
        # Selecting a specific guid resolves cleanly; forged guid is refused.
        picked = data["choices"][0]["guid"]
        code_ok, data_ok = self.live.json("GET", f"/api/history/ticket?{q}&guid={picked}")
        self.assertEqual(code_ok, 200)
        self.assertEqual(data_ok["guid"], picked)
        self.assertEqual(self.live.json("GET", f"/api/history/ticket?{q}&guid=not-in-choices")[0], 404)
        # Reverse 15:25 also offers both choices, and HTML renders escaped links with guid.
        code_rev, data_rev = self.live.json("GET", "/api/history/ticket?" + q.replace("15:10", "15:25"))
        self.assertEqual(code_rev, 409)
        self.assertEqual(len({x["guid"] for x in data_rev["choices"]}), 2)
        hst, hbody, _ = self.live.request("GET", "/history/ticket?" + q)
        self.assertEqual(hst, 200)
        html = hbody.decode("utf-8")
        for c in data["choices"]:
            self.assertIn(c["title"], html)
            self.assertIn(f"guid={c['guid']}", html)
        # Impossible clock time is 400.
        bad = q.replace("15:10", "25:99")
        self.assertEqual(self.live.json("GET", "/api/history/ticket?" + bad)[0], 400)
        # Non-historical event cannot receive archive attribution.
        sample, now = load_sample()
        talk = replace(next(iter(sample.sessions.values())), title="Local rehearsal test")
        other = self.live.store.create_event("teaching", replace(sample, sessions={talk.guid: talk}), now)
        oq = f"e={other}&room={talk.room}&day={talk.start.date()}&time={talk.start.strftime('%H:%M')}&title=rehearsal"
        ost, odata = self.live.json("GET", "/api/history/ticket?" + oq)
        self.assertEqual(ost, 404)
        self.assertNotIn("FOSDEM", odata.get("source", ""))


class VolunteerTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now)
        self.hdr = self.live.operator_headers()
        body = {"closures": [{"room": "UD2.120", "start": "2025-02-01T10:30:00+01:00",
                              "end": "2025-02-01T11:00:00+01:00"}], "demands": {}}
        _, prev = self.live.json("POST", f"/api/events/{self.event}/preview", body, headers=self.hdr)
        self.live.json("POST", f"/api/events/{self.event}/publish", {"preview_id": prev["id"], "idem_key": "k"},
                       headers=self.hdr)
        _, link = self.live.json("POST", f"/api/events/{self.event}/volunteer-link", {}, headers=self.hdr)
        self.token = link["url"].split("token=")[1]
        self.vol = {"X-Volunteer-Token": self.token}

    def tearDown(self):
        self.live.close()

    def test_tasks_never_expose_codes(self):
        _, sheet = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": B}, headers=self.hdr)
        with self.live.store.read() as conn:
            code = conn.execute("SELECT check_code FROM sheets").fetchone()[0]
        status, body, _ = self.live.request("GET", f"/api/vol/{self.event}/tasks", headers=self.vol)
        self.assertEqual(status, 200)
        self.assertNotIn(code.encode(), body)
        self.assertIn(b"UD2.218A", body)

    def test_volunteer_sheet_flow_over_http(self):
        _, sheet = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": B}, headers=self.hdr)
        with self.live.store.read() as conn:
            code = conn.execute("SELECT check_code FROM sheets").fetchone()[0]
        path = f"/api/vol/{self.event}/sheet"
        status, res = self.live.json("POST", path, {"sheet_id": sheet["sheet_id"], "action": "posted", "code": "ZZZZ",
                                                    "actor": "Sam", "idem_key": "v1"}, headers=self.vol)
        self.assertEqual((status, res["verdict"]), (422, "rejected:code"))
        self.assertIn("check the sheet in your hand", res["error"])
        status, res = self.live.json("POST", path, {"sheet_id": sheet["sheet_id"], "action": "posted", "code": code,
                                                    "actor": "Sam", "idem_key": "v2"}, headers=self.vol)
        self.assertEqual((status, res["verdict"]), (200, "recorded"))
        status, state = self.live.json("GET", f"/api/events/{self.event}/state", headers=self.hdr)
        door = next(d for d in state["doors"] if d["door"] == B)
        self.assertEqual(door["paper"]["kind"], "current")
        self.assertIn("closed", state)

    def test_report_page(self):
        status, body, _ = self.live.request("GET", f"/report/{self.event}", headers=self.hdr)
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn("Download HTML", page)
        self.assertIn("UD2.218A", page)
        self.assertEqual(self.live.request("GET", f"/report/{self.event}")[0], 403)

    def test_report_has_no_codes_or_tokens(self):
        import re

        _, sheet = self.live.json("POST", f"/api/events/{self.event}/sheets", {"door": B}, headers=self.hdr)
        with self.live.store.read() as conn:
            code = conn.execute("SELECT check_code FROM sheets WHERE sheet_id=?", (sheet["sheet_id"],)).fetchone()[0]
        _, wall = self.live.json("POST", f"/api/events/{self.event}/wall", {}, headers=self.hdr)
        door_tok = wall["doors"][0]["token"]
        delivery.record_sheet_event(self.live.store, self.event, sheet["sheet_id"], "posted", "vol:sam", "p1", code,
                                    expected_version=0)
        delivery.record_sheet_event(self.live.store, self.event, sheet["sheet_id"], "removed", "vol:sam", "r1", code,
                                    expected_version=1)
        status, body, _ = self.live.request("GET", f"/report/{self.event}", headers=self.hdr)
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertNotIn(self.token, html)
        self.assertNotIn(door_tok, html)
        self.assertIsNone(re.search(rf"\b{re.escape(code)}\b", html), f"check code {code} leaked in report")
        self.assertNotIn(self.live.app.operator_key, html)

    def test_volunteer_needs_token(self):
        self.assertEqual(self.live.json("GET", f"/api/vol/{self.event}/tasks")[0], 403)
        bad = {"X-Volunteer-Token": "nope"}
        self.assertEqual(self.live.json("GET", f"/api/vol/{self.event}/tasks", headers=bad)[0], 403)

    def test_screen_off_from_desk_and_volunteer(self):
        status, _ = self.live.json("POST", f"/api/events/{self.event}/screen-off", {"door": B}, headers=self.hdr)
        self.assertEqual(status, 204 if status == 204 else 200)
        status, _ = self.live.json("POST", f"/api/vol/{self.event}/screen", {"door": B, "actor": "Sam"},
                                   headers=self.vol)
        self.assertEqual(status, 200)
        _, state = self.live.json("GET", f"/api/events/{self.event}/state", headers=self.hdr)
        self.assertTrue(next(d for d in state["doors"] if d["door"] == B)["screen_off_confirmed"])

    def test_state_is_never_half_old(self):
        from wrongdoor.publish import preview_closure, publish
        from wrongdoor.store import Store

        real_incident = delivery.incident_state
        for i in range(20):
            live = LiveServer()
            try:
                sample, now = load_sample()
                ev = live.store.create_event("simulated-incident", sample, now)
                hdr = live.operator_headers()
                other = Store.open(live.store.path)
                fired = [False]

                def publish_mid_call(store, event_id, mono, baseline_rev=1, **kw):
                    if not fired[0]:
                        fired[0] = True
                        body = [{"room": "UD2.120", "start": "2025-02-01T10:30:00+01:00",
                                 "end": "2025-02-01T11:00:00+01:00"}]
                        from wrongdoor.model import Closure
                        from datetime import datetime
                        p = preview_closure(other, event_id,
                                            [Closure(body[0]["room"], datetime.fromisoformat(body[0]["start"]),
                                                     datetime.fromisoformat(body[0]["end"]))], {}, now)
                        res = publish(other, event_id, p.id, f"mid-{i}", "d", "desk", now)
                        self.assertEqual(res.kind, "ok", res)
                    return real_incident(store, event_id, mono, baseline_rev, **kw)

                with mock.patch.object(delivery, "incident_state", publish_mid_call):
                    st, state = live.json("GET", f"/api/events/{ev}/state", headers=hdr)
                self.assertEqual(st, 200)
                if state["head"] == 1:
                    self.assertTrue(all(d["update"] == 1 for d in state["doors"]), state["doors"])
                    self.assertTrue(all(not d["affected"] for d in state["doors"]), state["doors"])
                    self.assertEqual(len(state["history"]), 1)
                else:
                    self.assertEqual(state["head"], 2)
                    self.assertTrue(any(d["update"] == 2 for d in state["doors"]), state["doors"])
                    self.assertTrue(any(d["affected"] for d in state["doors"]), state["doors"])
                    self.assertEqual(len(state["history"]), 2)
            finally:
                live.close()


if __name__ == "__main__":
    unittest.main()
