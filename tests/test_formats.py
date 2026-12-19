"""Use my schedule: schedule.xml and the CSV template (spec §2 F2; §6 U01–U07, U10)."""
import tempfile
import unicodedata
import unittest
from datetime import date, timedelta
from pathlib import Path

from tests.helpers import t
from wrongdoor.formats import export_frab, parse_csv, parse_frab

DATA = Path(__file__).parent / "data"
TITLES = [ln for ln in (DATA / "odd_titles.txt").read_text(encoding="utf-8").splitlines() if ln]

FRAB = """<?xml version="1.0" encoding="UTF-8"?>
<schedule>
  <conference><title>Mini Conf</title></conference>
  <day index="1" date="2025-02-01">
    <room name="UD2.120 (Chavanne)">
      <event guid="g-go" id="1"><date>2025-02-01T10:30:00+01:00</date><start>10:30</start><duration>00:30</duration>
        <room>UD2.120 (Chavanne)</room><title>The state of Go</title><track>Go</track></event>
    </room>
    <room name="UD2.218A">
      <event guid="g-spegel" id="2"><date>2025-02-01T10:30:00+01:00</date><start>10:30</start><duration>00:30</duration>
        <room>UD2.218A</room><title>Spegel</title><track>Containers</track></event>
    </room>
    <room name="UB5.132">
      <event guid="g-iceberg" id="3"><date>2025-02-01T11:00:00+01:00</date><start>11:00</start>
        <duration>01:00</duration><room>UB5.132</room><title>Iceberg</title></event>
    </room>
  </day>
</schedule>
"""

HEADER = "date,start,end,room,title,track,id,seats_needed"


def csv_bytes(lines, bom=True, crlf=True):
    text = ("\r\n" if crlf else "\n").join(lines) + ("\r\n" if crlf else "\n")
    return (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")


class FrabTests(unittest.TestCase):
    def test_U01_frab(self):
        res = parse_frab(FRAB.encode("utf-8"))
        self.assertEqual(res.errors, ())
        s = res.schedule
        self.assertEqual(sorted(s.rooms), ["UB5.132", "UD2.120", "UD2.218A"])
        self.assertEqual(s.rooms["UD2.120"].label, "Chavanne")
        self.assertIsNone(s.rooms["UD2.120"].seats)
        self.assertEqual(res.summary.unknown_seat_rooms, ("UB5.132", "UD2.120", "UD2.218A"))
        go = s.sessions["g-go"]
        self.assertEqual((go.start, go.end, go.track), (t("10:30"), t("11:00"), "Go"))
        self.assertEqual(s.sessions["g-iceberg"].end, t("12:00"))
        self.assertEqual((res.summary.rows_read, res.summary.imported), (3, 3))

    def test_zero_duration_is_rejected(self):
        zero = FRAB.replace("<duration>00:30</duration>", "<duration>00:00</duration>", 1).encode("utf-8")
        res = parse_frab(zero)
        self.assertNotIn("g-go", res.schedule.sessions)
        self.assertTrue(any("duration" in e.message.lower() for e in res.errors), res.errors)
        too_long = FRAB.replace("<duration>00:30</duration>", "<duration>24:01</duration>", 1).encode("utf-8")
        res2 = parse_frab(too_long)
        self.assertNotIn("g-go", res2.schedule.sessions)
        self.assertTrue(any("duration" in e.message.lower() for e in res2.errors), res2.errors)

    def test_minutes_over_59_rejected(self):
        bad_frab = FRAB.replace("<duration>00:30</duration>", "<duration>00:65</duration>", 1).encode("utf-8")
        res = parse_frab(bad_frab)
        self.assertNotIn("g-go", res.schedule.sessions)
        self.assertTrue(res.errors)
        bad_sec = FRAB.replace("<duration>00:30</duration>", "<duration>00:30:75</duration>", 1).encode("utf-8")
        self.assertNotIn("g-go", parse_frab(bad_sec).schedule.sessions)
        bad_csv = csv_bytes([HEADER, "2025-02-01,10:60,11:00,A1,One,,t1,",
                             "2025-02-01,10:00,11:00:61,A1,Two,,t2,"])
        cres = parse_csv(bad_csv, None)
        self.assertEqual(cres.summary.rejected, 2)

    def test_seconds_survive_round_trip(self):
        secs = FRAB.replace("<duration>00:30</duration>", "<duration>00:30:45</duration>", 1).encode("utf-8")
        parsed = parse_frab(secs).schedule
        self.assertEqual((parsed.sessions["g-go"].end - parsed.sessions["g-go"].start).total_seconds(), 30 * 60 + 45)
        exported = export_frab(parsed, {"title": "Secs"})
        again = parse_frab(exported).schedule
        self.assertEqual(again.sessions["g-go"].end, parsed.sessions["g-go"].end)
        csv_sec = parse_csv(csv_bytes([HEADER, "2025-02-01,10:30:15,11:00:45,A1,Sec talk,,s1,"]), None).schedule
        self.assertEqual(csv_sec.sessions["s1"].start.second, 15)
        self.assertEqual(csv_sec.sessions["s1"].end.second, 45)

    def test_U01_planner_skips_unknown_seats(self):
        from tests.scenarios import close
        from wrongdoor.repair import repair
        res = parse_frab(FRAB.encode("utf-8"))
        out = repair(res.schedule, [close("UD2.120")], t("10:20"))
        self.assertNotEqual(out.kind, "plan_minimal")
        self.assertTrue(any("seat" in line for line in out.explanation), out.explanation)

    def test_times_stay_event_local(self):
        """Review Focus 2: +01:00 times stay 10:30 whatever the laptop's zone."""
        from wrongdoor.store import Revision
        from wrongdoor.views import card_to_dict, door_card
        s = parse_frab(FRAB.encode("utf-8")).schedule
        card = card_to_dict(door_card([Revision("e", 1, s, (), None, "", "", "", "", None, None)], "UD2.120", 1,
                                      date(2025, 2, 1)))
        self.assertEqual(card["here"][0]["start"][11:16], "10:30")
        self.assertTrue(card["here"][0]["start"].endswith("+01:00"))


class CsvTests(unittest.TestCase):
    def test_U02_csv_google_export(self):
        rows = [HEADER,
                '2025-02-01,10:30,11:00,A1,"Hello, world",Web,t1,80',
                "2025-02-01,11:00,11:30,A1,Second,Web,t2,",
                "2025-02-01,10:30,11:00,B2,Third,,t3,40",
                "2025-02-02,09:00,09:45,A1,Day two,,t4,",
                "2025-02-02,10:00,10:30,B2,Day two again,,t5,",
                "2025-02-02,25:00,10:30,B2,Bad time,,t6,"]
        res = parse_csv(csv_bytes(rows), None, utc_offset=timedelta(hours=1))
        self.assertEqual([e.where for e in res.errors], ["row 7, column start"])
        s = res.schedule
        self.assertEqual(s.sessions["t1"].title, "Hello, world")
        self.assertEqual((s.sessions["t1"].demand, s.sessions["t1"].demand_kind), (80, "given"))
        self.assertEqual(s.sessions["t4"].start.date(), date(2025, 2, 2))
        self.assertEqual(s.sessions["t1"].start.utcoffset(), timedelta(hours=1))

    def test_U03_hostile(self):
        bad = {
            "doctype": b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><schedule/>',
            "entity": b'<?xml version="1.0"?><schedule><!ENTITY a "b"></schedule>',
            "big": b"<schedule>" + b" " * (9 * 2**20) + b"</schedule>",
            "utf8": b"<schedule><title>\xff\xfe</title></schedule>",
            "dupe": FRAB.replace('guid="g-spegel"', 'guid="g-go"').encode("utf-8"),
        }
        for name, data in bad.items():
            res = parse_frab(data)
            self.assertIsNone(res.schedule, name)
            self.assertTrue(res.errors and res.errors[0].where, name)
        overlap = parse_csv(csv_bytes([HEADER, "2025-02-01,10:30,11:00,A1,One,,a,",
                                       "2025-02-01,10:45,11:15,A1,Two,,b,"]), None)
        self.assertIsNone(overlap.schedule)
        self.assertEqual(overlap.errors[0].where, "rows 2 and 3")

    def test_U06_odd_titles_survive(self):
        rows = [HEADER] + [f'2025-02-01,{9 + i // 4:02d}:{(i % 4) * 15:02d},{9 + i // 4:02d}:{(i % 4) * 15 + 14:02d},'
                           f'R{i},"{title.replace(chr(34), chr(34) * 2)}",,o{i},'
                           for i, title in enumerate(TITLES)]
        res = parse_csv(csv_bytes(rows), None)
        self.assertEqual(res.errors, ())
        self.assertEqual(res.summary.imported, 12)
        got = {res.schedule.sessions[f"o{i}"].title for i in range(12)}
        nfc = lambda xs: {unicodedata.normalize("NFC", x) for x in xs}  # noqa: E731
        self.assertEqual(nfc(got), nfc(TITLES))
        cancelled = next(f"o{i}" for i, x in enumerate(TITLES) if "cancelled" in x)
        self.assertEqual(res.schedule.sessions[cancelled].status, "scheduled")
        self.assertIn(cancelled, res.summary.needs_review)
        again = parse_frab(export_frab(res.schedule, {"title": "Odd titles"}))
        self.assertEqual(again.errors, ())
        self.assertEqual({g: x.title for g, x in again.schedule.sessions.items()},
                         {g: x.title for g, x in res.schedule.sessions.items()})

    def test_U07_summary_accounts_for_rows(self):
        rows = [HEADER + ",notes",
                "2025-02-01,10:30,11:00,A1,One,,a,,x",
                ",,,,,,,,",
                "2025-02-01,11:00,11:30,A1,Two,,b,,",
                "2025-02-01,11:30,12:00,A1,Dupe,,a,,",
                "2025-02-01,12:00,12:30,A1,Three,,c,,",
                "2025-02-01,1x:00,12:30,B1,Bad,,d,,"]
        res = parse_csv(csv_bytes(rows), None)
        sm = res.summary
        self.assertEqual(sm.rows_read, sm.imported + sm.rejected + sm.blank)
        self.assertEqual((sm.rows_read, sm.imported, sm.rejected, sm.blank), (6, 3, 2, 1))
        self.assertEqual(sm.ignored_columns, ("notes",))
        self.assertEqual(sorted(e.where.split(",")[0] for e in res.errors), ["row 5", "row 7"])
        self.assertIn("A1", sm.unknown_seat_rooms)

    def test_rooms_csv_and_derived_ids(self):
        rooms = csv_bytes(["room,seats,screen", "A1,120,yes", "B1,40,no"])
        res = parse_csv(csv_bytes(["date,start,end,room,title", "2025-02-01,10:30,11:00,A1,One",
                                   "2025-02-01,10:30,11:00,B1,Two"]), rooms)
        self.assertEqual((res.schedule.rooms["A1"].seats, res.schedule.rooms["B1"].has_screen), (120, False))
        self.assertEqual(res.summary.derived_ids, 2)
        self.assertEqual(res.summary.unknown_seat_rooms, ())


class SettingsAndSeatsTests(unittest.TestCase):
    def setUp(self):
        from wrongdoor.fixtures import load_sample
        from wrongdoor.store import Store
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, now = load_sample()
        self.event = self.store.create_event("simulated-incident", sample, now)

    def tearDown(self):
        self.tmp.cleanup()

    def test_U10_settings(self):
        from dataclasses import replace

        from tests.scenarios import GO, close
        from wrongdoor.publish import event_settings, preview_closure, update_settings
        from wrongdoor.repair import demand_for
        res = update_settings(self.store, self.event, {"notice_min": 10, "name": "My Fest"}, "desk")
        self.assertEqual((res.kind, res.revision), ("ok", 2))
        self.assertEqual(self.store.event(self.event)["name"], "My Fest")
        p = preview_closure(self.store, self.event, [close("UD2.120")], {}, t("10:25"))
        self.assertEqual(p.outcome.kind, "needs_decision")
        update_settings(self.store, self.event, {"assumed_demand_pct": 70}, "desk")
        settings = event_settings(self.store, self.event)
        self.assertEqual((settings.notice_min, settings.assumed_demand_pct), (10, 70))
        s = self.store.head(self.event).snapshot
        self.assertEqual(demand_for(replace(s.sessions[GO], demand=None), s, settings.assumed_demand_pct), 313)
        self.assertEqual(demand_for(s.sessions[GO], s, 70), 340)

    def test_seat_reduction_below_demand(self):
        from tests.scenarios import B, close
        from wrongdoor.publish import preview_closure, update_rooms
        warned = update_rooms(self.store, self.event, [{"id": B, "seats": 250}], False, "desk")
        self.assertEqual(warned.kind, "rejected")
        self.assertIn("300", warned.reason)
        ok = update_rooms(self.store, self.event, [{"id": B, "seats": 250}], True, "desk")
        self.assertEqual(ok.kind, "ok")
        self.assertIn("confirmed", self.store.head(self.event).reason)
        # I2: the confirmed shortfall is named in later plans, never a reason to refuse them.
        p = preview_closure(self.store, self.event, [close("UD2.120")], {}, t("10:20"))
        self.assertTrue(any("seat shortfall" in line for line in p.outcome.explanation))
        from wrongdoor.store import check_invariants
        self.assertEqual(check_invariants(self.store, self.event), [])


def multipart(fields):
    """fields: name -> (filename or None, bytes)."""
    boundary = "wdboundary7x"
    parts = []
    for name, (filename, data) in fields.items():
        disp = f'form-data; name="{name}"' + (f'; filename="{filename}"' if filename else "")
        parts.append(f"--{boundary}\r\nContent-Disposition: {disp}\r\n\r\n".encode() + data + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


class ImportHttpTests(unittest.TestCase):
    def setUp(self):
        from tests.webtest import LiveServer
        from wrongdoor.fixtures import load_sample
        self.live = LiveServer()
        sample, now = load_sample()
        self.old = self.live.store.create_event("simulated-incident", sample, now)
        self.hdr = self.live.operator_headers()

    def tearDown(self):
        self.live.close()

    def upload(self, fields):
        import json as _json
        body, ctype = multipart(fields)
        status, raw, _ = self.live.request("POST", "/api/events/import", raw=body,
                                           headers={**self.hdr, "Content-Type": ctype})
        return status, _json.loads(raw)

    def test_U04_isolated(self):
        before = self.live.store.head(self.old).number
        status, res = self.upload({"schedule": ("s.xml", FRAB.encode()), "name": (None, b"Mini Conf")})
        self.assertEqual(status, 200, res)
        self.assertNotEqual(res["event_id"], self.old)
        self.assertEqual(self.live.store.head(self.old).number, before)
        self.assertEqual(self.live.store.event(res["event_id"])["name"], "Mini Conf")
        self.assertEqual(res["summary"]["imported"], 3)

    def test_csv_import_with_rooms_and_summary(self):
        rows = csv_bytes([HEADER + ",notes", "2025-02-01,10:30,11:00,A1,One,,a,50,x", ",,,,,,,,",
                          "2025-02-01,1x:00,12:30,B1,Bad,,d,,"])
        rooms = csv_bytes(["room,seats,screen", "A1,100,yes"])
        status, res = self.upload({"schedule": ("s.csv", rows), "rooms": ("rooms.csv", rooms),
                                   "accept_partial": (None, b"true")})
        self.assertEqual(status, 200, res)
        sm = res["summary"]
        self.assertEqual((sm["rows_read"], sm["imported"], sm["rejected"], sm["blank"]), (3, 1, 1, 1))
        self.assertEqual(sm["ignored_columns"], ["notes"])
        self.assertEqual(res["errors"][0]["where"], "row 4, column start")

    def test_xml_import_reports_rooms_csv_errors(self):
        rooms = csv_bytes(["room,seats,screen", "UD2.120,notanumber,yes"])
        status, res = self.upload({"schedule": ("s.xml", FRAB.encode()), "rooms": ("rooms.csv", rooms)})
        self.assertEqual(status, 200, res)
        self.assertTrue(any("rooms.csv" in e["where"] for e in res["errors"]), res["errors"])

    def test_initial_partial_import_needs_acceptance(self):
        count = len(self.live.store.list_events())
        rows = csv_bytes([HEADER, "2025-02-01,10:30,11:00,A1,One,,a,",
                          "2025-02-01,1x:00,12:30,B1,Bad,,d,"])
        status, res = self.upload({"schedule": ("s.csv", rows)})
        self.assertEqual(status, 422, res)
        self.assertTrue(res["errors"])
        self.assertEqual(len(self.live.store.list_events()), count)
        ok_status, ok_res = self.upload({"schedule": ("s.csv", rows), "accept_partial": (None, b"true")})
        self.assertEqual(ok_status, 200, ok_res)
        self.assertEqual(len(self.live.store.list_events()), count + 1)

    def test_import_rejects_hostile_without_creating_event(self):
        count = len(self.live.store.list_events())
        status, res = self.upload({"schedule": ("s.xml", b'<!DOCTYPE x><schedule/>')})
        self.assertEqual(status, 422)
        self.assertTrue(res["errors"])
        self.assertEqual(len(self.live.store.list_events()), count)

    def test_rooms_and_settings_routes(self):
        edit = {"rooms": [{"id": "UA2.220", "seats": 300, "has_screen": False}]}
        status, res = self.live.json("POST", f"/api/events/{self.old}/rooms", edit, headers=self.hdr)
        self.assertEqual((status, res["kind"]), (200, "ok"))
        room = self.live.store.head(self.old).snapshot.rooms["UA2.220"]
        self.assertEqual((room.seats, room.has_screen), (300, False))
        status, res = self.live.json("POST", f"/api/events/{self.old}/rooms",
                                     {"rooms": [{"id": "UD2.218A", "seats": 250}]}, headers=self.hdr)
        self.assertEqual(status, 422)
        status, res = self.live.json("POST", f"/api/events/{self.old}/settings", {"notice_min": 10}, headers=self.hdr)
        self.assertEqual((status, res["kind"]), (200, "ok"))
        _, state = self.live.json("GET", f"/api/events/{self.old}/state", headers=self.hdr)
        self.assertEqual(state["settings"]["notice_min"], 10)

    def test_templates_download(self):
        for path in ("/template.csv", "/template-rooms.csv"):
            status, body, headers = self.live.request("GET", path)
            self.assertEqual(status, 200)
            self.assertIn("text/csv", headers["content-type"])
        self.assertTrue(self.live.request("GET", "/template.csv")[1].startswith(b"date,start,end,room,title"))

    def test_U06_titles_on_card_attendee_and_print(self):
        rows = [HEADER] + [f'2025-02-01,{9 + i // 4:02d}:{(i % 4) * 15:02d},{9 + i // 4:02d}:{(i % 4) * 15 + 14:02d},'
                           f'R{i},"{title.replace(chr(34), chr(34) * 2)}",,o{i},' for i, title in enumerate(TITLES)]
        status, res = self.upload({"schedule": ("s.csv", csv_bytes(rows))})
        self.assertEqual(status, 200, res)
        ev = res["event_id"]
        import html as _html
        import json as _json
        nfc = lambda x: unicodedata.normalize("NFC", x)  # noqa: E731
        from wrongdoor import delivery

        for i, title in enumerate(TITLES):
            door = f"R{i}"
            b_id, tok = delivery.bind_door(self.live.store, ev, door, kind="device")
            _, card = self.live.json("GET", f"/api/doors/{ev}/{door}/card?binding={b_id}&token={tok}")
            self.assertEqual(nfc(card["card"]["here"][0]["title"]), nfc(title))
            _, sheet = self.live.json("POST", f"/api/events/{ev}/sheets", {"door": door}, headers=self.hdr)
            page = self.live.request("GET", sheet["url"], headers=self.hdr)[1].decode("utf-8")
            self.assertIn(nfc(_html.escape(title, quote=True)), nfc(page))
            talk = self.live.request("GET", f"/t/o{i}")[1].decode("utf-8")
            self.assertIn(nfc(_html.escape(title, quote=True)), nfc(talk))
        self.assertIsNotNone(_json)


class RoundTripTests(unittest.TestCase):
    def check(self, s):
        again = parse_frab(export_frab(s, {"title": "Round trip"}))
        self.assertEqual(again.errors, ())
        live = {g: x for g, x in s.sessions.items() if x.status != "removed"}
        got = again.schedule.sessions
        self.assertEqual(set(got), set(live))
        for g, x in live.items():
            y = got[g]
            self.assertEqual((y.title, y.room, y.start, y.end, y.track), (x.title, x.room, x.start, x.end, x.track), g)
        self.assertEqual({r: again.schedule.rooms[r].label for r in again.schedule.rooms},
                         {r: s.rooms[r].label for r in again.schedule.rooms})

    def test_RT01_fosdem_A(self):
        from wrongdoor.history import load_schedule
        a = load_schedule("A")
        self.assertEqual(len(a.sessions), 1105)
        self.check(a)

    def test_RT01_sandbox_after_rev3(self):
        from tests.scenarios import A, B, close
        from wrongdoor.fixtures import load_sample
        from wrongdoor.publish import preview_closure, publish
        from wrongdoor.store import Store
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            publish(store, ev, preview_closure(store, ev, [close(A)], {}, now).id, "2", "d", "desk", now)
            publish(store, ev, preview_closure(store, ev, [close(B)], {}, now, reopen=[A]).id, "3", "d", "desk", now)
            head = store.head(ev)
            self.assertEqual(head.number, 3)
            self.check(head.snapshot)

    def test_export_route(self):
        from tests.webtest import LiveServer
        from wrongdoor.fixtures import load_sample
        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now, name="Sandbox")
            path = f"/api/events/{ev}/schedule.xml"
            status, body, headers = live.request("GET", path, headers=live.operator_headers())
            self.assertEqual(status, 200)
            self.assertIn("xml", headers["content-type"])
            self.assertEqual(len(parse_frab(body).schedule.sessions), 3)
            self.assertEqual(live.request("GET", f"/api/events/{ev}/schedule.xml")[0], 403)
        finally:
            live.close()


if __name__ == "__main__":
    unittest.main()
