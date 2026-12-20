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
        res = publish(self.store, self.event, p.id, "re1", "d", "desk", self.now, ack_diff_hash=p.diff_hash)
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
        self.assertEqual(publish(self.store, ev, p.id, "u8", "d", "desk", dt(2025, 1, 31, 12, 0, tzinfo=tz),
                                 ack_diff_hash=p.diff_hash).kind, "ok")
        card = door_card(self.store.revisions(ev), "AW1.121", 1, date(2025, 2, 1),
                         now=dt(2025, 2, 1, 13, 55, tzinfo=tz))
        r = next(r for r in card.redirects if r.guid == "300f8a08-5aea-5a74-81bf-7eca3dc24f9c")
        self.assertEqual((r.to_room, r.to_start.strftime("%H:%M")), ("H.3244", "17:00"))

    def test_partial_import_cannot_cancel_a_talk(self):
        bad = FRAB.replace("<title>Spegel</title>", "<title></title>").encode()
        with self.assertRaises(ValueError):
            preview_reimport(self.store, self.event, bad, "frab", self.now)
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_header_only_replacement_is_refused(self):
        empty_csv = csv_bytes([HEADER])
        with self.assertRaises(ValueError):
            preview_reimport(self.store, self.event, empty_csv, "csv", self.now)
        empty_xml = b'<?xml version="1.0"?><schedule></schedule>'
        with self.assertRaises(ValueError):
            preview_reimport(self.store, self.event, empty_xml, "frab", self.now)
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_rename_only_names_the_talk(self):
        renamed = FRAB.replace("<title>Spegel</title>", "<title>Spegel v2</title>").encode()
        p, _ = preview_reimport(self.store, self.event, renamed, "frab", self.now)
        self.assertEqual(len(p.diff), 1, p.diff)
        tc = p.diff[0]
        self.assertEqual(tc.guid, "g-spegel")
        self.assertIn(("title", "Spegel", "Spegel v2"), tc.changes)
        self.assertTrue(p.diff_hash)

    def test_reimport_needs_exact_ack(self):
        renamed = FRAB.replace("<title>Spegel</title>", "<title>Spegel v2</title>").encode()
        p, _ = preview_reimport(self.store, self.event, renamed, "frab", self.now)
        no_ack = publish(self.store, self.event, p.id, "ack0", "d0", "desk", self.now)
        self.assertEqual(no_ack.kind, "rejected")
        self.assertIn("checked", no_ack.reason)
        bad_ack = publish(self.store, self.event, p.id, "ack1", "d1", "desk", self.now, ack_diff_hash="wrong")
        self.assertEqual(bad_ack.kind, "rejected")
        ok = publish(self.store, self.event, p.id, "ack2", "d2", "desk", self.now, ack_diff_hash=p.diff_hash)
        self.assertEqual(ok.kind, "ok")

    def test_same_file_twice_is_unchanged(self):
        p, _ = preview_reimport(self.store, self.event, FRAB.encode(), "frab", self.now)
        self.assertEqual(p.outcome.kind, "unchanged")
        self.assertEqual(p.diff, ())
        res = publish(self.store, self.event, p.id, "same", "d", "desk", self.now, ack_diff_hash=p.diff_hash)
        self.assertEqual(res.kind, "rejected")
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_upstream_removal_then_return(self):
        dropped = FRAB.replace(
            '    <room name="UB5.132">\n      <event guid="g-iceberg" id="3">'
            '<date>2025-02-01T11:00:00+01:00</date><start>11:00</start>\n        <duration>01:00</duration>'
            '<room>UB5.132</room><title>Iceberg</title></event>\n    </room>\n',
            "",
        ).encode()
        p1, _ = preview_reimport(self.store, self.event, dropped, "frab", self.now)
        self.assertEqual(p1.draft.sessions["g-iceberg"].status, "removed")
        self.assertEqual(publish(self.store, self.event, p1.id, "u1", "d1", "desk", self.now,
                                 ack_diff_hash=p1.diff_hash).kind, "ok")
        p2, _ = preview_reimport(self.store, self.event, FRAB.encode(), "frab", self.now)
        self.assertEqual(p2.draft.sessions["g-iceberg"].status, "scheduled")

    def test_hold_and_demand_survive(self):
        from wrongdoor.publish import ManualChange, hold, preview_manual

        self.assertEqual(hold(self.store, self.event, "g-go", "desk", "h1", self.now).kind, "ok")
        # Give g-spegel an explicit demand via a manual add? Or direct update on revision via store.
        head = self.store.head(self.event)
        from dataclasses import replace
        s_dem = replace(head.snapshot, sessions={
            **head.snapshot.sessions,
            "g-spegel": replace(head.snapshot.sessions["g-spegel"], demand=123, demand_kind="given"),
        })
        with self.store.transaction() as conn:
            self.store.append_revision(conn, self.event, s_dem, head.closures, head.number, "manual",
                                       "set demand", "desk", "dm1", "dm1")
        _ = (ManualChange, preview_manual)
        renamed = FRAB.replace("<title>Iceberg</title>", "<title>Iceberg v2</title>").encode()
        p, _ = preview_reimport(self.store, self.event, renamed, "frab", self.now)
        self.assertEqual(p.draft.sessions["g-go"].status, "held")
        self.assertEqual(p.draft.sessions["g-spegel"].demand, 123)
        self.assertEqual(publish(self.store, self.event, p.id, "f1", "df1", "desk", self.now,
                                 ack_diff_hash=p.diff_hash).kind, "ok")
        p2, _ = preview_reimport(self.store, self.event, renamed, "frab", self.now)
        self.assertEqual(p2.draft.sessions["g-go"].status, "held")
        self.assertEqual(p2.draft.sessions["g-spegel"].demand, 123)

    def test_addition_guid_collision(self):
        from wrongdoor.model import Session
        from wrongdoor.publish import ManualChange, preview_manual

        added = Session("added-1", "Desk talk", "UB5.132", self.now.replace(hour=13, minute=0),
                        self.now.replace(hour=13, minute=30))
        p = preview_manual(self.store, self.event, [ManualChange("add", None, None, None, None, added, None, True)],
                           self.now)
        self.assertEqual(publish(self.store, self.event, p.id, "add1", "d", "desk", self.now).kind, "ok")
        collided = FRAB.replace(
            "</day>",
            '  <room name="UB5.132"><event guid="added-1" id="99"><date>2025-02-01T13:00:00+01:00</date>'
            '<start>13:00</start><duration>00:30</duration><room>UB5.132</room>'
            '<title>File talk</title></event></room>\n  </day>',
        ).encode()
        q, _ = preview_reimport(self.store, self.event, collided, "frab", self.now)
        self.assertEqual(q.draft.sessions["added-1"].title, "File talk")
        self.assertTrue(any("check:" in line.lower() and "file talk" in line.lower()
                            for line in q.outcome.explanation), q.outcome.explanation)

    def test_near_start_change_is_flagged_first(self):
        # g-go starts at 10:30; move now to 10:27 (within 5 min notice). Rename both Iceberg (11:00) and Go (10:30).
        near_now = self.now.replace(hour=10, minute=27)
        both = (FRAB
                .replace("<title>Iceberg</title>", "<title>Iceberg v2</title>")
                .replace("<title>The state of Go</title>", "<title>Go v2</title>")).encode()
        p, _ = preview_reimport(self.store, self.event, both, "frab", near_now)
        self.assertGreaterEqual(len(p.diff), 2)
        self.assertEqual(p.diff[0].guid, "g-go")
        self.assertIn("near_start", p.diff[0].flags)
        self.assertNotIn("near_start", p.diff[1].flags)

    def test_reimport_matrix(self):
        """A8: 8-cell re-import matrix checks diff, refusal immutability, old tickets, and idempotent re-import."""
        from datetime import datetime as dt, timedelta, timezone

        from wrongdoor.formats import export_frab
        from wrongdoor.history import load_history
        from wrongdoor.schedule import schedule_to_dict

        iceberg_xml = (
            '    <room name="UB5.132">\n      <event guid="g-iceberg" id="3">'
            '<date>2025-02-01T11:00:00+01:00</date><start>11:00</start>\n        <duration>01:00</duration>'
            '<room>UB5.132</room><title>Iceberg</title></event>\n    </room>\n'
        )
        added_xml = (
            '    <room name="UB5.132">\n      <event guid="g-new" id="9">'
            '<date>2025-02-01T15:00:00+01:00</date><start>15:00</start>\n        <duration>00:30</duration>'
            '<room>UB5.132</room><title>Brand new</title></event>\n    </room>\n  </day>'
        )
        cases = (
            ("moved", FRAB.replace("<room>UD2.218A</room><title>Spegel</title>",
                                   "<room>H.3244</room><title>Spegel</title>").encode(),
             {"g-spegel"}, ("UD2.218A", "g-spegel", "go_to", "H.3244")),
            ("retimed", FRAB.replace(
                '<event guid="g-go" id="1"><date>2025-02-01T10:30:00+01:00</date><start>10:30</start>',
                '<event guid="g-go" id="1"><date>2025-02-01T12:00:00+01:00</date><start>12:00</start>').encode(),
             {"g-go"}, ("UD2.120", "g-go", "go_to", "UD2.120")),
            ("removed", FRAB.replace(iceberg_xml, "").encode(),
             {"g-iceberg"}, ("UB5.132", "g-iceberg", "not_listed", None)),
            ("added", FRAB.replace("  </day>", added_xml).encode(),
             {"g-new"}, None),
            ("id_changed_same_title", FRAB.replace(
                '<event guid="g-spegel" id="2"><date>2025-02-01T10:30:00+01:00</date><start>10:30</start>'
                '<duration>00:30</duration>\n        <room>UD2.218A</room><title>Spegel</title>',
                '<event guid="g-spegel-2" id="22"><date>2025-02-01T10:30:00+01:00</date><start>10:30</start>'
                '<duration>00:30</duration>\n        <room>H.3244</room><title>Spegel</title>').encode(),
             {"g-spegel", "g-spegel-2"}, ("UD2.218A", "g-spegel", "not_listed", None)),
            ("whole_file_malformed", b"<<<not valid xml", None, None),
            ("one_row_malformed", FRAB.replace("<title>Spegel</title>", "<title></title>").encode(), None, None),
        )
        for name, data, want_guids, ticket in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                store = Store.open(Path(tmp) / "wd.db", durable=False)
                try:
                    first = parse_frab(FRAB.encode()).schedule
                    ev = store.create_event("rehearsal", first, self.now)
                    before_head = store.head(ev)
                    before_dict = schedule_to_dict(before_head.snapshot)
                    if want_guids is None:
                        with self.assertRaises(ValueError):
                            preview_reimport(store, ev, data, "frab", self.now)
                        after_head = store.head(ev)
                        self.assertEqual(after_head.number, before_head.number)
                        self.assertEqual(schedule_to_dict(after_head.snapshot), before_dict)
                        continue
                    p, _ = preview_reimport(store, ev, data, "frab", self.now)
                    self.assertEqual({tc.guid for tc in p.diff}, want_guids, p.diff)
                    res = publish(store, ev, p.id, f"m-{name}", "d", "desk", self.now, ack_diff_hash=p.diff_hash)
                    self.assertEqual(res.kind, "ok", res)
                    if ticket is not None:
                        old_door, guid, want_state, want_room = ticket
                        card = door_card(store.revisions(ev), old_door, 1, date(2025, 2, 1))
                        redir = next((r for r in card.redirects if r.guid == guid), None)
                        self.assertIsNotNone(redir, (name, card.redirects))
                        self.assertEqual(redir.state, want_state)
                        if want_room is not None:
                            self.assertEqual(redir.to_room, want_room)
                    again, _ = preview_reimport(store, ev, data, "frab", self.now)
                    self.assertEqual(again.outcome.kind, "unchanged")
                    self.assertEqual(again.diff, ())
                finally:
                    store.close()

        with self.subTest(case="swift_swap_real"), tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            try:
                j, a = load_history()
                tz = timezone(timedelta(hours=1))
                when = dt(2025, 1, 31, 12, 0, tzinfo=tz)
                ev = store.create_event("historical-real", j.snapshot, when)
                data = export_frab(a.snapshot, {"title": "FOSDEM 2025"})
                p, _ = preview_reimport(store, ev, data, "frab", when)
                swift = [tc for tc in p.diff if "swift" in tc.title.lower()
                         and j.snapshot.sessions.get(tc.guid)
                         and j.snapshot.sessions[tc.guid].room == "K.4.401"]
                self.assertEqual(len(swift), 2, swift)
                swift_guids = {tc.guid for tc in swift}
                self.assertEqual(publish(store, ev, p.id, "sw1", "d", "desk", when,
                                         ack_diff_hash=p.diff_hash).kind, "ok")
                card = door_card(store.revisions(ev), "K.4.401", 1, date(2025, 2, 1))
                found = {r.guid: r.to_start.strftime("%H:%M") for r in card.redirects if r.guid in swift_guids}
                self.assertEqual(set(found.values()), {"15:10", "15:25"})
                again, _ = preview_reimport(store, ev, data, "frab", when)
                self.assertEqual(again.outcome.kind, "unchanged")
                self.assertEqual(again.diff, ())
            finally:
                store.close()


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
                                    {"preview_id": res["preview"]["id"], "idem_key": "r",
                                     "ack_diff_hash": res["preview"]["diff_hash"]}, headers=hdr)
            self.assertEqual((status, pub["revision"]), (200, 2))
            bad, ctype = multipart({"schedule": ("x.xml", b"<!DOCTYPE x><schedule/>")})
            self.assertEqual(live.request("POST", f"/api/events/{ev}/reimport", raw=bad,
                                          headers={**hdr, "Content-Type": ctype})[0], 422)
        finally:
            live.close()

    def test_bad_time_replacement_is_refused(self):
        from tests.test_formats import multipart
        from tests.webtest import LiveServer
        import json

        live = LiveServer()
        try:
            first = parse_csv(csv_bytes([HEADER, "2025-02-01,10:30,11:00,A1,One,,t1,"]), None).schedule
            ev = live.store.create_event("rehearsal", first, first.sessions["t1"].start.replace(hour=9))
            hdr = live.operator_headers()
            bad_csv = csv_bytes([HEADER, "2025-02-01,10:30,11:00,A1,One,,t1,",
                                 "2025-02-01,12:00,12:62,A1,Bad,,t2,"])
            body, ctype = multipart({"schedule": ("bad.csv", bad_csv)})
            status, raw, _ = live.request("POST", f"/api/events/{ev}/reimport", raw=body,
                                          headers={**hdr, "Content-Type": ctype})
            res = json.loads(raw)
            self.assertEqual(status, 422, res)
            self.assertTrue(res.get("problems"), res)
            self.assertEqual(live.store.head(ev).number, 1)
            with live.store.read() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM previews WHERE event_id=?", (ev,)).fetchone()[0], 0)
        finally:
            live.close()


if __name__ == "__main__":
    unittest.main()
