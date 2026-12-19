"""Regression tests for the final whole-branch review's findings (C1, C2, I1–I9). Each failed first."""
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from tests.helpers import t
from tests.scenarios import A, B, C, D, GO, NOW, close
from tests.webtest import LiveServer
from wrongdoor import delivery
from wrongdoor.fixtures import load_sample
from wrongdoor.model import Room, Schedule, Session
from wrongdoor.store import Store


def store_with_sample(tmp):
    store = Store.open(Path(tmp) / "wd.db", durable=False)
    sample, now = load_sample()
    return store, store.create_event("simulated-incident", sample, now)


class C2LiveClockTests(unittest.TestCase):
    """C2: a live event's clock runs in the event's own UTC offset, not UTC."""

    def test_live_event_time_carries_event_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            west = timezone(timedelta(hours=-7))
            today = datetime.now(west).replace(hour=19, minute=0, second=0, microsecond=0)
            s = Schedule({"R": Room("R", "R", 50)},
                         {"x": Session("x", "Evening talk", "R", today, today + timedelta(minutes=30))})
            ev = store.create_event("live", s, None)
            now = store.event_time(ev)
            self.assertEqual(now.utcoffset(), timedelta(hours=-7))
            self.assertEqual(now.date(), datetime.now(west).date())
            self.assertEqual(now.microsecond, 0)

    def test_state_gives_event_day_and_offset(self):
        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now)
            _, state = live.json("GET", f"/api/events/{ev}/state", headers=live.operator_headers())
            self.assertEqual((state["event_day"], state["utc_offset"]), ("2025-02-01", "+01:00"))
            self.assertEqual(state["event_time"], "2025-02-01T10:20:00+01:00")
        finally:
            live.close()


class C1WallPairingTests(unittest.TestCase):
    """C1: the desk's wall never revokes a door paired to a real device."""

    def test_wall_never_unpairs_a_device(self):
        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now)
            hdr = live.operator_headers()
            code = delivery.create_pairing_code(live.store, ev, "door", B)
            _, paired = live.json("POST", "/api/pair", {"code": code})
            frag = dict(p.split("=", 1) for p in paired["url"].split("#", 1)[1].split("&"))
            device = f"/api/doors/{ev}/{B}/card?binding={frag['binding']}&token={frag['token']}"
            for _ in range(2):  # the desk loads (and reloads) the wall
                status, wall = live.json("POST", f"/api/events/{ev}/wall", {}, headers=hdr)
                self.assertEqual(status, 200)
                tile = next(d for d in wall["doors"] if d["door"] == B)
                self.assertTrue(tile["paired_device"])
                self.assertIsNone(tile["token"])
                self.assertEqual(live.json("GET", device)[0], 200)
            free = next(d for d in wall["doors"] if d["door"] == A)
            self.assertFalse(free["paired_device"])
            self.assertTrue(free["token"])
        finally:
            live.close()


def _shifted_sample(minutes_ahead: int = 50):
    from dataclasses import replace

    sample, sample_now = load_sample()
    target = datetime.now(sample_now.tzinfo).replace(second=0, microsecond=0) + timedelta(minutes=minutes_ahead)
    delta = target - sample_now
    sessions = {
        g: replace(x, start=x.start + delta, end=x.end + delta)
        for g, x in sample.sessions.items()
    }
    return replace(sample, sessions=sessions), target


class A2WallRehearsalOnlyTests(unittest.TestCase):
    """A2: wall tiles are rehearsal-only; live events never close via wall bindings."""

    def _publish_closure(self, live, ev, start_dt):
        hdr = live.operator_headers()
        body = {"closures": [{"room": A, "start": (start_dt + timedelta(minutes=10)).isoformat(),
                              "end": (start_dt + timedelta(minutes=40)).isoformat()}], "demands": {}}
        _, prev = live.json("POST", f"/api/events/{ev}/preview", body, headers=hdr)
        st, res = live.json("POST", f"/api/events/{ev}/publish", {"preview_id": prev["id"], "idem_key": "a2-pub"},
                            headers=hdr)
        self.assertEqual((st, res["kind"]), (200, "ok"), res)

    def test_live_event_never_closed_by_tiles(self):
        live = LiveServer()
        try:
            sample, when = _shifted_sample(50)
            ev = live.store.create_event("live", sample, None, name="Live conf")
            hdr = live.operator_headers()
            self._publish_closure(live, ev, when)
            st, wall = live.json("POST", f"/api/events/{ev}/wall", {}, headers=hdr)
            self.assertEqual(st, 200)
            self.assertTrue(wall.get("read_only"), wall)
            self.assertTrue(all(d["binding"] is None and d["token"] is None for d in wall["doors"]), wall)
            for _ in range(2):
                p_st, prev = live.json("GET", f"/api/doors/{ev}/{B}/preview", headers=hdr)
                self.assertEqual(p_st, 200)
                self.assertEqual(prev["card"]["door"], B)
            with live.store.read() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM receipts WHERE event_id=?", (ev,)).fetchone()[0], 0)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM issued_cards WHERE event_id=?",
                                              (ev,)).fetchone()[0], 0)
            inc = delivery.incident_state(live.store, ev, time.monotonic())
            self.assertFalse(inc.closed)
            # With a real device receipt on every affected door, display is True.
            for door_id, ds in inc.doors.items():
                if not ds.affected:
                    continue
                b_id, tok = delivery.bind_door(live.store, ev, door_id, kind="device")
                _, card = live.json("GET", f"/api/doors/{ev}/{door_id}/card?binding={b_id}&token={tok}")
                body = {k: card[k] for k in ("epoch", "serve_seq", "door_rev", "fingerprint")}
                body["binding"] = b_id
                self.assertIn(live.request("POST", f"/api/doors/{ev}/{door_id}/receipt", body,
                                           headers={"X-Door-Token": tok})[0], (200, 204))
            inc_dev = delivery.incident_state(live.store, ev, time.monotonic())
            self.assertTrue(inc_dev.doors[B].display)
            # With screen off + current paper fallback, covered is True.
            delivery.confirm_screen_off(live.store, ev, B, "desk")
            ticket = delivery.create_sheet(live.store, ev, B, inc_dev.doors[B].required_rev, time.monotonic(),
                                           day=live.store.event_time(ev).date())
            delivery.record_sheet_event(live.store, ev, ticket.sheet_id, "posted", "vol", "a2-post", ticket.check_code)
            inc_paper = delivery.incident_state(live.store, ev, time.monotonic())
            self.assertFalse(inc_paper.doors[B].display)
            self.assertTrue(inc_paper.doors[B].paper_ok)
            self.assertTrue(inc_paper.doors[B].covered)
        finally:
            live.close()

    def test_old_wall_row_has_no_authority(self):
        from wrongdoor.store import utc_now
        from wrongdoor.views import card_fingerprint, door_card

        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, when = _shifted_sample(50)
            ev = store.create_event("live", sample, None, name="Live conf")
            with self.assertRaises(PermissionError):
                delivery.bind_door(store, ev, B, kind="wall")
            with store.transaction() as conn:
                conn.execute(
                    "INSERT INTO bindings (id, event_id, door, token_hash, active, created_at, kind) "
                    "VALUES ('b_oldwall', ?, ?, 'h', 1, ?, 'wall')", (ev, B, utc_now()))
            card = door_card(store.revisions(ev), B, 1, store.event_time(ev).date())
            issued = delivery.issue_card(store, ev, B, "b_oldwall", card, card_fingerprint(card), 100.0)
            verdict = delivery.accept_receipt(store, ev, B, {
                "binding": "b_oldwall", "epoch": issued.epoch, "serve_seq": issued.serve_seq,
                "door_rev": issued.door_rev, "fingerprint": issued.fingerprint,
            }, 100.2)
            self.assertEqual(verdict, "counted")
            ds = delivery.incident_state(store, ev, 100.5).doors[B]
            self.assertEqual(ds.source, "wall")
            self.assertFalse(ds.display)
            self.assertFalse(ds.covered)

    def test_sandbox_wall_still_works(self):
        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now)
            st, wall = live.json("POST", f"/api/events/{ev}/wall", {}, headers=live.operator_headers())
            self.assertEqual(st, 200)
            self.assertFalse(wall.get("read_only", False))
            self.assertTrue(all(d["binding"] and d["token"] for d in wall["doors"]))
        finally:
            live.close()


class I1DoorRevCostTests(unittest.TestCase):
    """I1: door updates must not be recomputed from scratch for every prefix of history on every poll."""

    def test_incident_state_fast_after_many_updates_on_fosdem(self):
        from wrongdoor.history import load_schedule
        from wrongdoor.publish import ManualChange, preview_manual, publish
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            a = load_schedule("A")
            ev = store.create_event("historical-real", a, t("08:00"))
            talks = sorted((x for x in a.sessions.values() if x.start.date() == date(2025, 2, 1)),
                           key=lambda x: x.guid)[:9]
            for i, x in enumerate(talks):
                p = preview_manual(store, ev, [ManualChange("cancel", x.guid, None, None, None, None, None)],
                                   t("08:00"))
                publish(store, ev, p.id, f"k{i}", "d", "desk", t("08:00"))
            self.assertEqual(store.head(ev).number, 10)
            began = time.perf_counter()
            delivery.incident_state(store, ev, 0.0)
            first = time.perf_counter() - began
            began = time.perf_counter()
            delivery.incident_state(store, ev, 0.0)
            second = time.perf_counter() - began
            self.assertLess(first, 15.0)
            self.assertLess(second, 0.5 * max(first, 0.2) + 0.5)

    def test_door_rev_unchanged_by_the_speedup(self):
        from tests.test_views import r01_revs, moved, revs_of
        from wrongdoor.views import door_rev, door_revs
        base, rev2, revs = r01_revs()
        rev3 = moved(rev2, **{GO: A})
        many = revs_of((base, []), (rev2, [close(A)]), (rev3, [close(B)]))
        self.assertEqual(door_revs(many, 1), {d: door_rev(many, d, 1) for d in (A, B, C, D)})
        self.assertEqual(door_revs(many, 1)[B], 3)


class I2ShortfallTests(unittest.TestCase):
    """I2: a confirmed seat shortfall is flagged, not a reason to refuse every later repair."""

    def test_repair_works_with_a_confirmed_shortfall(self):
        from wrongdoor.publish import preview_closure, update_rooms
        with tempfile.TemporaryDirectory() as tmp:
            store, ev = store_with_sample(tmp)
            self.assertEqual(update_rooms(store, ev, [{"id": B, "seats": 250}], True, "desk").kind, "ok")
            p = preview_closure(store, ev, [close(A)], {}, NOW)
            self.assertIn(p.outcome.kind, ("plan_minimal", "impossible", "needs_decision", "no_plan_within_k"))
            self.assertTrue(any("seat shortfall" in line.lower() and "250" in line for line in p.outcome.explanation),
                            p.outcome.explanation)
            self.assertNotIn(B, {m.to_room for m in p.outcome.moves if m.guid == GO})


class I3SheetCaseTests(unittest.TestCase):
    """I3: sheet IDs match whatever case the volunteer types."""

    def test_lowercase_room_sheet_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            s = Schedule({"Janson": Room("Janson", "Janson", 1400)},
                         {"k": Session("k", "Keynote", "Janson", t("10:00"), t("11:00"))})
            ev = store.create_event("teaching", s, t("09:00"))
            ticket = delivery.create_sheet(store, ev, "Janson", 1, 0.0)
            self.assertEqual(ticket.sheet_id, "S-Janson-1-01")
            for typed in ("S-JANSON-1-01", "s-janson-1-01"):
                verdict = delivery.record_sheet_event(store, ev, typed, "posted", "vol", typed, ticket.check_code)
                self.assertIn(verdict, ("recorded", "duplicate"), typed)
            self.assertEqual(delivery.incident_state(store, ev, 0.0).doors["Janson"].paper.posted_sheets,
                             ("S-Janson-1-01",))


class I4ReimportKeepsDeskDecisionsTests(unittest.TestCase):
    """I4: a newer export does not undo the desk's cancellations or drop talks the desk added."""

    def test_desk_cancel_and_add_survive_reimport(self):
        from tests.test_formats import FRAB
        from wrongdoor.formats import parse_frab
        from wrongdoor.publish import ManualChange, preview_manual, preview_reimport, publish
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            first = parse_frab(FRAB.encode()).schedule
            when = first.sessions["g-go"].start.replace(hour=9)
            ev = store.create_event("rehearsal", first, when)
            added = Session("added-1", "Lightning talks", "UB5.132", when.replace(hour=13, minute=0),
                            when.replace(hour=13, minute=30))
            p = preview_manual(store, ev, [ManualChange("cancel", "g-spegel", None, None, None, None, None),
                                           ManualChange("add", None, None, None, None, added, None, True)], when)
            self.assertEqual(publish(store, ev, p.id, "m", "d", "desk", when).kind, "ok")
            q, summary = preview_reimport(store, ev, FRAB.encode(), "frab", when)
            self.assertEqual(q.draft.sessions["g-spegel"].status, "removed")
            self.assertEqual(q.draft.sessions["added-1"].status, "scheduled")
            self.assertEqual((summary.added, summary.removed), ((), ()))
            text = " ".join(q.outcome.explanation)
            self.assertIn("Spegel", text)
            self.assertIn("Lightning talks", text)

    def test_decisions_survive_two_imports_and_restart(self):
        from tests.test_formats import FRAB
        from wrongdoor.formats import parse_frab
        from wrongdoor.publish import ManualChange, preview_manual, preview_reimport, publish
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wd.db"
            store = Store.open(path, durable=False)
            first = parse_frab(FRAB.encode()).schedule
            when = first.sessions["g-go"].start.replace(hour=9)
            ev = store.create_event("rehearsal", first, when)
            added = Session("added-1", "Lightning talks", "UB5.132", when.replace(hour=13, minute=0),
                            when.replace(hour=13, minute=30))
            p = preview_manual(store, ev, [ManualChange("cancel", "g-spegel", None, None, None, None, None),
                                           ManualChange("add", None, None, None, None, added, None, True)], when)
            self.assertEqual(publish(store, ev, p.id, "m", "d", "desk", when).kind, "ok")
            file1 = FRAB.replace("<title>Iceberg</title>", "<title>Iceberg v2</title>").encode()
            q, _ = preview_reimport(store, ev, file1, "frab", when)
            self.assertEqual(publish(store, ev, q.id, "file1", "d1", "desk", when,
                                     ack_diff_hash=q.diff_hash).kind, "ok")
            self.assertIsNotNone(store.head(ev).file_digest)
            store.close()
            store = Store.open(path, durable=False)
            again, _ = preview_reimport(store, ev, file1, "frab", when)
            self.assertEqual(again.draft.sessions["g-spegel"].status, "removed")
            self.assertEqual(again.draft.sessions["added-1"].status, "scheduled")
            self.assertEqual(again.outcome.kind, "unchanged")


class I6HoldReleaseTests(unittest.TestCase):
    """I6 / E09: hold, restart, then release; directions stay withdrawn until a valid release."""

    def test_E09_hold_restart_release(self):
        from wrongdoor.publish import hold, release
        from wrongdoor.views import door_card
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wd.db"
            store = Store.open(path, durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            self.assertEqual(hold(store, ev, GO, "desk", "h", now).kind, "ok")
            card = door_card(store.revisions(ev), A, 1, date(2025, 2, 1))
            self.assertEqual([x.status for x in card.here], ["held"])
            delivery.reset_epoch()
            store = Store.open(path, durable=False)  # restart
            self.assertEqual(store.head(ev).snapshot.sessions[GO].status, "held")
            self.assertEqual(release(store, ev, GO, "desk", "r", now).kind, "ok")
            card = door_card(store.revisions(ev), A, 1, date(2025, 2, 1))
            self.assertEqual([x.status for x in card.here], ["scheduled"])
            self.assertEqual(release(store, ev, GO, "desk", "r2", now).kind, "rejected")

    def test_release_refused_while_its_room_is_closed(self):
        from wrongdoor.publish import hold, preview_closure, publish, release
        with tempfile.TemporaryDirectory() as tmp:
            store, ev = store_with_sample(tmp)
            hold(store, ev, GO, "desk", "h", NOW)
            p = preview_closure(store, ev, [close(A)], {}, NOW)
            self.assertEqual(publish(store, ev, p.id, "c", "d", "desk", NOW).kind, "ok", p.outcome)
            res = release(store, ev, GO, "desk", "r", NOW)
            self.assertEqual(res.kind, "rejected")
            self.assertIn("closed", res.reason)

    def test_release_route(self):
        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now)
            hdr = live.operator_headers()
            live.json("POST", f"/api/events/{ev}/hold", {"guid": GO, "idem_key": "h"}, headers=hdr)
            status, res = live.json("POST", f"/api/events/{ev}/release", {"guid": GO, "idem_key": "r"}, headers=hdr)
            self.assertEqual((status, res["revision"]), (200, 3))
        finally:
            live.close()


class I7DayInDirectionsTests(unittest.TestCase):
    """I7: a redirect to another day says which day."""

    def test_redirect_and_answer_name_the_day(self):
        from wrongdoor.views import AttendeeAnswer, Redirect, answer_text, redirect_text
        sunday = t("10:30", day=2)
        line = redirect_text(Redirect("x", "Talk", "E1", sunday, "go_to"), date(2025, 2, 1))
        self.assertEqual(line, "Looking for Talk? Go to E1 · Sun 2 Feb 10:30")
        same_day = redirect_text(Redirect("x", "Talk", "E1", t("10:30"), "go_to"), date(2025, 2, 1))
        self.assertEqual(same_day, "Looking for Talk? Go to E1 · 10:30")
        self.assertEqual(answer_text(AttendeeAnswer("x", "Talk", "E1", sunday, "go_to")), "Talk: E1 · Sun 2 Feb 10:30")


class I8SheetDayTests(unittest.TestCase):
    """I8: a sheet is printed for a day, and yesterday's paper is stale today."""

    def test_sheet_from_another_day_is_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, ev = store_with_sample(tmp)
            tickets = delivery.create_start_of_day_sheets(store, ev, day=date(2025, 2, 1))
            for tk in tickets:
                delivery.record_sheet_event(store, ev, tk.sheet_id, "posted", "vol", tk.sheet_id, tk.check_code)
            self.assertEqual(delivery.incident_state(store, ev, 0.0).doors[B].paper.kind, "current")
            store.set_replay_now(ev, datetime(2025, 2, 2, 8, 30, tzinfo=timezone(timedelta(hours=1))))
            st = delivery.incident_state(store, ev, 0.0)
            self.assertEqual(st.doors[B].paper.kind, "stale_present")
            self.assertTrue(any("Remove old sheet" in a for a in st.actions))

    def test_print_shows_the_day(self):
        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now)
            hdr = live.operator_headers()
            _, made = live.json("POST", f"/api/events/{ev}/start-of-day", {"day": "2025-02-01"}, headers=hdr)
            page = live.request("GET", made["sheets"][0]["url"], headers=hdr)[1].decode("utf-8")
            self.assertIn("Sat 1 Feb", page)
        finally:
            live.close()


class I9CsvOffsetTests(unittest.TestCase):
    """I9: the organizer states the event's UTC offset for a CSV import; the summary shows it."""

    def test_csv_import_uses_stated_offset(self):
        import json

        from tests.test_formats import csv_bytes, multipart
        live = LiveServer()
        try:
            body, ctype = multipart({"schedule": ("s.csv", csv_bytes(["date,start,end,room,title",
                                                                      "2025-02-01,10:30,11:00,A1,One"])),
                                     "utc_offset": (None, b"+01:00")})
            status, raw, _ = live.request("POST", "/api/events/import", raw=body,
                                          headers={**live.operator_headers(), "Content-Type": ctype})
            res = json.loads(raw)
            self.assertEqual(status, 200, res)
            self.assertEqual(res["summary"]["utc_offset"], "+01:00")
            start = live.store.head(res["event_id"]).snapshot.sessions
            self.assertEqual(next(iter(start.values())).start.utcoffset(), timedelta(hours=1))
        finally:
            live.close()


    def test_bad_offset_is_a_400(self):
        from tests.test_formats import csv_bytes, multipart
        live = LiveServer()
        try:
            body, ctype = multipart({"schedule": ("s.csv", csv_bytes(["date,start,end,room,title",
                                                                      "2025-02-01,10:30,11:00,A1,One"])),
                                     "utc_offset": (None, b"Brussels")})
            status, _, _ = live.request("POST", "/api/events/import", raw=body,
                                        headers={**live.operator_headers(), "Content-Type": ctype})
            self.assertEqual(status, 400)
        finally:
            live.close()


class ClockRaceTests(unittest.TestCase):
    """Found while testing I6 in a browser: two quick "advance" clicks could both read 10:25 and write 10:26."""

    def test_concurrent_advances_all_count(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            store, ev = store_with_sample(tmp)
            start = store.event_time(ev)
            threads = [threading.Thread(target=store.advance_replay, args=(ev, 1)) for _ in range(20)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            self.assertEqual(store.event_time(ev), start + timedelta(minutes=20))


if __name__ == "__main__":
    unittest.main()
