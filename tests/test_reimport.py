"""Load a newer version (K3): spec §6 U08, U09, and the Task 22b rules."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

from tests.test_formats import FRAB, HEADER, csv_bytes
from wrongdoor.formats import parse_csv, parse_frab, reimport_summary
from wrongdoor.publish import preview_reimport, publish, update_rooms
from wrongdoor.store import Store
from wrongdoor.views import door_card

NEWER = (FRAB
         .replace("<room>UD2.218A</room><title>Spegel</title>", "<room>H.3244</room><title>Spegel</title>")
         .replace("<date>2025-02-01T10:30:00+01:00</date><start>10:30</start><duration>00:30</duration>\n"
                  "        <room>UD2.120 (Chavanne)</room>",
                  "<date>2025-02-01T12:00:00+01:00</date><start>12:00</start><duration>00:30</duration>\n"
                  "        <room>UD2.120 (Chavanne)</room>")
         .replace('    <room name="UB5.132">\n      <event guid="g-iceberg" id="3">'
                  '<date>2025-02-01T11:00:00+01:00</date><start>11:00</start>\n        <duration>01:00</duration>'
                  '<room>UB5.132</room><title>Iceberg</title>'
                  '</event>\n    </room>\n',
                  '    <room name="UB5.132">\n      <event guid="g-new" id="9">'
                  '<date>2025-02-01T15:00:00+01:00</date><start>15:00</start>\n        <duration>00:30</duration>'
                  '<room>UB5.132</room><title>Brand new</title></event>\n    </room>\n'))


class ReimportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        first = parse_frab(FRAB.encode()).schedule
        self.event = self.store.create_event("rehearsal", first, first.sessions["g-go"].start.replace(hour=9))
        self.now = first.sessions["g-go"].start.replace(hour=9)

    def tearDown(self):
        self.tmp.cleanup()

    def test_fixture_pair_is_what_the_test_says(self):
        new = parse_frab(NEWER.encode())
        self.assertEqual(new.errors, ())
        self.assertEqual(sorted(new.schedule.sessions), ["g-go", "g-new", "g-spegel"])

    def test_reimport_counts_fixture(self):
        old = parse_frab(FRAB.encode()).schedule
        new = parse_frab(NEWER.encode()).schedule
        s = reimport_summary(old, new, had_ids=True)
        self.assertEqual((s.moved, s.retimed, s.added, s.removed),
                         (("g-spegel",), ("g-go",), ("g-new",), ("g-iceberg",)))
        self.assertEqual(s.looks_replaced, 0)
        self.assertEqual(s.new_rooms, ("H.3244",))

    def test_U09_csv_without_ids(self):
        before = csv_bytes(["date,start,end,room,title", "2025-02-01,10:30,11:00,A1,Talk one",
                            "2025-02-01,11:00,11:30,A1,Talk two"])
        after = csv_bytes(["date,start,end,room,title", "2025-02-01,10:30,11:00,B1,Talk one",
                           "2025-02-01,11:00,11:30,A1,Talk two"])
        s = reimport_summary(parse_csv(before, None).schedule, parse_csv(after, None).schedule, had_ids=False)
        self.assertEqual((len(s.removed), len(s.added), s.moved, s.looks_replaced), (1, 1, (), 1))
        with_ids = [HEADER, "2025-02-01,10:30,11:00,A1,Talk one,,t1,", "2025-02-01,11:00,11:30,A1,Talk two,,t2,"]
        moved = [HEADER, "2025-02-01,10:30,11:00,B1,Talk one,,t1,", "2025-02-01,11:00,11:30,A1,Talk two,,t2,"]
        s2 = reimport_summary(parse_csv(csv_bytes(with_ids), None).schedule, parse_csv(csv_bytes(moved), None).schedule,
                              had_ids=True)
        self.assertEqual((s2.moved, s2.looks_replaced), (("t1",), 0))

    def test_reimport_keeps_seats(self):
        update_rooms(self.store, self.event, [{"id": "UD2.218A", "seats": 200}], False, "desk")
        p, summary = preview_reimport(self.store, self.event, NEWER.encode(), "frab", self.now)
        self.assertEqual(p.draft.rooms["UD2.218A"].seats, 200)
        self.assertIsNone(p.draft.rooms["H.3244"].seats)
        self.assertEqual(p.outcome.kind, "manual")
        self.assertEqual(summary.new_rooms, ("H.3244",))

    def test_reimport_removed_become_not_listed(self):
        p, _ = preview_reimport(self.store, self.event, NEWER.encode(), "frab", self.now)
        self.assertEqual(p.draft.sessions["g-iceberg"].status, "removed")
        res = publish(self.store, self.event, p.id, "re1", "d", "desk", self.now)
        self.assertEqual(res.kind, "ok", res)
        card = door_card(self.store.revisions(self.event), "UB5.132", 1, date(2025, 2, 1))
        self.assertIn(("g-iceberg", "not_listed"), [(r.guid, r.state) for r in card.redirects])
        spegel = door_card(self.store.revisions(self.event), "UD2.218A", 1, date(2025, 2, 1))
        self.assertEqual([(r.guid, r.to_room) for r in spegel.redirects], [("g-spegel", "H.3244")])

    def test_U08_fosdem_j_to_a(self):
        from datetime import timedelta, timezone, datetime as dt

        from wrongdoor.formats import export_frab
        from wrongdoor.history import load_history
        from wrongdoor.schedule import validate

        j, a = load_history()
        self.assertEqual((validate(j.snapshot), validate(a.snapshot)), ([], []))  # the precondition holds
        tz = timezone(timedelta(hours=1))
        ev = self.store.create_event("historical-real", j.snapshot, dt(2025, 1, 31, 12, 0, tzinfo=tz))
        p, summary = preview_reimport(self.store, ev, export_frab(a.snapshot, {"title": "FOSDEM 2025"}), "frab",
                                      dt(2025, 1, 31, 12, 0, tzinfo=tz))
        self.assertEqual((len(summary.moved), len(summary.retimed), len(summary.added), len(summary.removed)),
                         (31, 16, 34, 18))
        self.assertEqual(len(set(summary.moved) & set(summary.retimed)), 1)
        self.assertEqual(publish(self.store, ev, p.id, "u8", "d", "desk", dt(2025, 1, 31, 12, 0, tzinfo=tz)).kind, "ok")
        card = door_card(self.store.revisions(ev), "AW1.121", 1, date(2025, 2, 1),
                         now=dt(2025, 2, 1, 13, 55, tzinfo=tz))
        r = next(r for r in card.redirects if r.guid == "300f8a08-5aea-5a74-81bf-7eca3dc24f9c")
        self.assertEqual((r.to_room, r.to_start.strftime("%H:%M")), ("H.3244", "17:00"))


class ReimportHttpTests(unittest.TestCase):
    def test_reimport_route_then_publish(self):
        from tests.test_formats import multipart
        from tests.webtest import LiveServer
        import json

        live = LiveServer()
        try:
            first = parse_frab(FRAB.encode()).schedule
            ev = live.store.create_event("rehearsal", first, first.sessions["g-go"].start.replace(hour=9))
            hdr = live.operator_headers()
            body, ctype = multipart({"schedule": ("newer.xml", NEWER.encode())})
            status, raw, _ = live.request("POST", f"/api/events/{ev}/reimport", raw=body,
                                          headers={**hdr, "Content-Type": ctype})
            res = json.loads(raw)
            self.assertEqual(status, 200, res)
            self.assertEqual(res["summary"]["moved"], ["g-spegel"])
            self.assertEqual(res["preview"]["outcome"]["kind"], "manual")
            status, pub = live.json("POST", f"/api/events/{ev}/publish",
                                    {"preview_id": res["preview"]["id"], "idem_key": "r"}, headers=hdr)
            self.assertEqual((status, pub["revision"]), (200, 2))
            bad, ctype = multipart({"schedule": ("x.xml", b"<!DOCTYPE x><schedule/>")})
            self.assertEqual(live.request("POST", f"/api/events/{ev}/reimport", raw=bad,
                                          headers={**hdr, "Content-Type": ctype})[0], 422)
        finally:
            live.close()


if __name__ == "__main__":
    unittest.main()
