import unittest
from dataclasses import replace
from datetime import date

from tests.helpers import t
from tests.scenarios import A, B, C, D, GO, ICEBERG, SPEGEL, close, scenario, talk
from wrongdoor.model import Room, Schedule
from wrongdoor.store import Revision
from wrongdoor.views import attendee_lookup, card_fingerprint, door_card, door_rev, published_history

DAY = date(2025, 2, 1)


def revs_of(*steps):
    """steps: (schedule, closures) pairs → revisions 1..n."""
    return [Revision("ev", i, s, tuple(cl), i - 1 or None, "test", "", "t", "", None, None)
            for i, (s, cl) in enumerate(steps, start=1)]


def moved(s: Schedule, **rooms) -> Schedule:
    sess = dict(s.sessions)
    for guid, room in rooms.items():
        sess[guid] = replace(sess[guid], room=room)
    return replace(s, sessions=sess)


def r01_revs():
    base = scenario()
    rev2 = moved(base, **{GO: B, SPEGEL: C, ICEBERG: D})
    return base, rev2, revs_of((base, []), (rev2, [close(A)]))


class DoorCardTests(unittest.TestCase):
    def test_R01_cards(self):
        _, _, revs = r01_revs()
        b = door_card(revs, B, 1, DAY)
        self.assertEqual([(x.guid, x.previously) for x in b.here], [(GO, A)])
        self.assertEqual([(r.guid, r.to_room, r.to_start, r.state) for r in b.redirects],
                         [(SPEGEL, C, t("10:30"), "go_to")])
        a = door_card(revs, A, 1, DAY)
        self.assertEqual(a.unavailable, ((t("10:30"), t("11:00")),))
        self.assertEqual([(r.guid, r.to_room) for r in a.redirects], [(GO, B)])
        self.assertEqual(a.here, ())
        self.assertEqual((door_rev(revs, B), door_rev(revs, D)), (2, 2))
        self.assertEqual(b.door_rev, 2)

    def test_unaffected_door_keeps_door_rev(self):
        base = scenario()
        later = replace(base, sessions={**base.sessions, "noon": talk("noon", A, "12:00", "12:30", 50)})
        revs = revs_of((base, []), (later, []))
        self.assertEqual(door_rev(revs, A), 2)
        self.assertEqual([door_rev(revs, d) for d in (B, C, D)], [1, 1, 1])

    def test_R12_cards(self):
        base, rev2, _ = r01_revs()
        rev3 = moved(rev2, **{GO: A})
        revs = revs_of((base, []), (rev2, [close(A)]), (rev3, [close(B)]))
        b = door_card(revs, B, 1, DAY)
        self.assertEqual(b.unavailable, ((t("10:30"), t("11:00")),))
        self.assertEqual({(r.guid, r.to_room) for r in b.redirects}, {(GO, A), (SPEGEL, C)})
        self.assertEqual(b.here, ())
        a = door_card(revs, A, 1, DAY)
        self.assertEqual([x.guid for x in a.here], [GO])
        self.assertEqual(a.redirects, ())
        self.assertEqual(door_rev(revs, B), 3)

    def test_retime_same_room_not_dropped(self):
        k = "K.4.401"
        rooms = {k: Room(k, k, 80)}
        one = talk("swift-a", k, "15:10", "15:25", 40)
        two = talk("swift-b", k, "15:25", "15:40", 40)
        before = Schedule(rooms, {one.guid: one, two.guid: two})
        after = Schedule(rooms, {one.guid: replace(one, start=t("15:25"), end=t("15:40")),
                                 two.guid: replace(two, start=t("15:10"), end=t("15:25"))})
        card = door_card(revs_of((before, []), (after, [])), k, 1, DAY)
        self.assertEqual({(r.guid, r.to_room, r.to_start) for r in card.redirects},
                         {("swift-a", k, t("15:25")), ("swift-b", k, t("15:10"))})

    def test_overflow(self):
        rooms = {"X": Room("X", "X", 500), "Y": Room("Y", "Y", 500)}
        talks = [talk(f"t{i:02d}", "X", f"{9 + i // 4:02d}:{(i % 4) * 15:02d}",
                      f"{9 + i // 4:02d}:{(i % 4) * 15 + 15:02d}" if i % 4 != 3 else f"{10 + i // 4:02d}:00", 10)
                 for i in range(20)]
        before = Schedule(rooms, {x.guid: x for x in talks})
        after = Schedule(rooms, {x.guid: replace(x, room="Y") for x in talks})
        card = door_card(revs_of((before, []), (after, [])), "X", 1, DAY)
        self.assertEqual((len(card.redirects), card.more_count), (4, 16))

    def test_grouping_only_when_safe(self):
        rooms = {r: Room(r, r, 300) for r in ("X", "Y", "Z")}
        talks = [talk(f"j{i}", "X", f"1{i}:00", f"1{i}:30", 50, track="Java") for i in range(4)]
        before = Schedule(rooms, {x.guid: x for x in talks})
        together = Schedule(rooms, {x.guid: replace(x, room="Y") for x in talks})
        grouped = door_card(revs_of((before, []), (together, [])), "X", 1, DAY)
        self.assertEqual([(g.track, g.to_room, g.count, g.same_times) for g in grouped.grouped],
                         [("Java", "Y", 4, True)])
        self.assertEqual(grouped.redirects, ())
        split = Schedule(rooms, {x.guid: replace(x, room="Y" if i % 2 else "Z") for i, x in enumerate(talks)})
        card = door_card(revs_of((before, []), (split, [])), "X", 1, DAY)
        self.assertEqual(card.grouped, ())
        self.assertEqual(len(card.redirects) + card.more_count, 4)

    def test_five_groups_respect_single_max_lines_budget(self):
        """V3 S4A: 5 tracks x 3 talks moved at unchanged times must show at most 4 lines and count all 3 hidden."""
        rooms = {A: Room(A, A, 500), B: Room(B, B, 500)}
        sess = {}
        hour = 9
        for ti in range(5):
            for k in range(3):
                g = f"t{ti}-{k}"
                s = f"{hour + k // 2:02d}:{(k % 2) * 30:02d}"
                e = f"{hour + k // 2:02d}:{(k % 2) * 30 + 20:02d}"
                sess[g] = talk(g, B, s, e, 50, track=f"Track{ti}")
            hour += 2
        before = Schedule(rooms, sess)
        after = moved(before, **{g: A for g in sess})
        card = door_card(revs_of((before, []), (after, [])), B, 1, DAY)
        self.assertEqual(len(card.grouped) + len(card.redirects), 4, card)
        self.assertEqual(card.more_count, 3, card)

    def test_urgent_removal_beats_fifth_group(self):
        rooms = {A: Room(A, A, 500), B: Room(B, B, 500)}
        sess = {}
        hour = 9
        for ti in range(4):
            for k in range(3):
                g = f"t{ti}-{k}"
                s = f"{hour + k // 2:02d}:{(k % 2) * 30:02d}"
                e = f"{hour + k // 2:02d}:{(k % 2) * 30 + 20:02d}"
                sess[g] = talk(g, B, s, e, 50, track=f"Track{ti}")
            hour += 2
        rem = talk("removed-talk", B, "18:00", "18:20", 50)
        sess[rem.guid] = rem
        before = Schedule(rooms, sess)
        after_sess = {g: replace(x, room=A) for g, x in sess.items() if g != rem.guid}
        after_sess[rem.guid] = replace(rem, status="removed")
        after = Schedule(rooms, after_sess)
        card = door_card(revs_of((before, []), (after, [])), B, 1, DAY)
        self.assertEqual(len(card.grouped) + len(card.redirects), 4, card)
        self.assertTrue(any(r.guid == rem.guid and r.state == "not_listed" for r in card.redirects), card)
        self.assertEqual(card.more_count, 3, card)

    def test_card_scoped_to_event_day(self):
        rooms = {"X": Room("X", "X", 100)}
        late = talk("late", "X", "23:00", "23:50", 10)
        tomorrow = replace(talk("tomorrow", "X", "09:00", "09:30", 10),
                           start=t("09:00", day=2), end=t("09:30", day=2))
        s = Schedule(rooms, {late.guid: late, tomorrow.guid: tomorrow})
        card = door_card(revs_of((s, [])), "X", 1, DAY)
        self.assertEqual([x.guid for x in card.here], ["late"])

    def test_fingerprint_ignores_clock(self):
        _, _, revs = r01_revs()
        early = door_card(revs, B, 1, DAY, now=t("10:20"))
        later = door_card(revs, B, 1, DAY, now=t("10:25"))
        self.assertEqual(card_fingerprint(early), card_fingerprint(later))

    def test_redirect_to_started_talk(self):
        _, _, revs = r01_revs()
        card = door_card(revs, B, 1, DAY, now=t("10:40"))
        self.assertEqual([r.state for r in card.redirects], ["started"])

    def test_removed_and_new(self):
        base = scenario()
        rev2 = replace(base, sessions={**base.sessions, SPEGEL: replace(base.sessions[SPEGEL], status="removed"),
                                       "new": talk("new", B, "10:30", "11:00", 100)})
        card = door_card(revs_of((base, []), (rev2, [])), B, 1, DAY)
        self.assertEqual([(r.guid, r.state) for r in card.redirects], [(SPEGEL, "not_listed")])
        self.assertEqual([(x.guid, x.is_new) for x in card.here], [("new", True)])

    def test_published_history(self):
        _, _, revs = r01_revs()
        hist = published_history(revs, 1)
        self.assertEqual([(p.room, p.rev) for p in hist[GO]], [(A, 1), (B, 2)])

    def test_hidden_day_two_change_bumps_the_door(self):
        day2 = date(2025, 2, 2)
        rooms = {r: Room(r, r, 100) for r in (A, B, C)}
        d1_talks = [talk(f"d1-{i}", A, f"{10 + i}:00", f"{10 + i}:30", 20) for i in range(4)]
        d2_talk = replace(talk("d2-0", A, "10:00", "10:30", 20), start=t("10:00", day=2), end=t("10:30", day=2))
        base = Schedule(rooms, {x.guid: x for x in [*d1_talks, d2_talk]})
        rev2 = moved(base, **{x.guid: B for x in [*d1_talks, d2_talk]})
        rev3 = moved(rev2, **{"d2-0": C})
        revs = revs_of((base, []), (rev2, []), (rev3, []))
        self.assertEqual(door_rev(revs, A, 1, day2), 3)
        self.assertEqual(door_rev(revs, A, 1, DAY), 2)
        self.assertEqual(door_card(revs, A, 1, day2).door_rev, 3)
        self.assertEqual(door_card(revs, A, 1, DAY).door_rev, 2)

    def test_fifth_redirect_change_bumps_the_door(self):
        rooms = {r: Room(r, r, 100) for r in (A, B, C)}
        talks = [talk(f"t{i}", A, f"{10 + i}:00", f"{10 + i}:30", 20) for i in range(5)]
        base = Schedule(rooms, {x.guid: x for x in talks})
        rev2 = moved(base, **{x.guid: B for x in talks})
        rev3 = moved(rev2, t4=C)
        revs = revs_of((base, []), (rev2, []), (rev3, []))
        self.assertEqual(door_rev(revs, A, 1, DAY), 3)
        self.assertEqual(door_card(revs, A, 1, DAY).door_rev, 3)


class AttendeeLookupTests(unittest.TestCase):
    def test_lookup_by_old_room(self):
        _, _, revs = r01_revs()
        found = {a.guid: (a.room, a.state) for a in attendee_lookup(revs, "ud2.218a", 1, t("10:20"))}
        self.assertEqual(found[SPEGEL], (C, "go_to"))
        self.assertEqual(found[GO], (B, "go_to"))

    def test_E13_title_change(self):
        base, rev2, _ = r01_revs()
        renamed = replace(rev2, sessions={**rev2.sessions, GO: replace(rev2.sessions[GO], title="Go in 2025")})
        revs = revs_of((base, []), (rev2, [close(A)]), (renamed, [close(A)]))
        by_old = attendee_lookup(revs, "state of go", 1, t("10:20"))
        self.assertEqual([(a.guid, a.title) for a in by_old], [(GO, "Go in 2025")])
        self.assertEqual([a.guid for a in attendee_lookup(revs, GO, 1, t("10:20"))], [GO])

    def test_lookup_removed_and_started(self):
        _, rev2, revs = r01_revs()
        self.assertEqual([a.state for a in attendee_lookup(revs, "spegel", 1, t("10:40"))], ["started"])
        gone = replace(rev2, sessions={**rev2.sessions, SPEGEL: replace(rev2.sessions[SPEGEL], status="removed")})
        revs3 = revs + [Revision("ev", 3, gone, (), 2, "t", "", "t", "", None, None)]
        self.assertEqual([(a.state, a.room) for a in attendee_lookup(revs3, "spegel", 1, t("10:20"))],
                         [("not_listed", None)])


class ReportTests(unittest.TestCase):
    def test_report_after_E17_midpoint(self):
        import tempfile
        from pathlib import Path

        from wrongdoor import delivery
        from wrongdoor.fixtures import load_sample
        from wrongdoor.publish import preview_closure, publish
        from wrongdoor.store import Store
        from wrongdoor.views import report

        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            publish(store, ev, preview_closure(store, ev, [close(A)], {}, now).id, "r2", "d", "desk", now)
            ticket = delivery.create_sheet(store, ev, B, 2, 0.0)
            publish(store, ev, preview_closure(store, ev, [close(B)], {}, now, reopen=[A]).id, "r3", "d", "desk", now)
            delivery.record_sheet_event(store, ev, ticket.sheet_id, "posted", "vol:sam", "p", ticket.check_code)
            rep = report(store, ev, 0.0)
            row = next(r for r in rep.rows if r.door == B)
            self.assertIn("S-UD2.218A-2-01 (old)", row.sheets_up)
            self.assertTrue(any("remove" in a.lower() for a in row.action_needed), row.action_needed)
            self.assertIn("Cache me if you can", " ".join(row.old_assignment))
            self.assertEqual(row.revisions, (2, 3))
            self.assertEqual(row.latest_counted, "No screen paired")
            self.assertFalse(rep.closed)
            self.assertEqual({r.door for r in rep.rows}, {A, B, C, D})

    def _fresh_store(self, tmp):
        from pathlib import Path
        from wrongdoor.fixtures import load_sample
        from wrongdoor.store import Store

        store = Store.open(Path(tmp) / "wd.db", durable=False)
        sample, now = load_sample()
        return store, store.create_event("simulated-incident", sample, now), now

    def test_report_lists_stale_sheet_on_unaffected_door(self):
        import tempfile
        from wrongdoor import delivery
        from wrongdoor.views import report

        with tempfile.TemporaryDirectory() as tmp:
            store, ev, _ = self._fresh_store(tmp)
            tk = delivery.create_sheet(store, ev, D, 1, 0.0, day=date(2025, 1, 31))
            delivery.record_sheet_event(store, ev, tk.sheet_id, "posted", "vol:sam", "p", tk.check_code)
            rep = report(store, ev, 0.0)
            self.assertEqual([r.door for r in rep.rows], [D])
            self.assertIn(tk.sheet_id, rep.rows[0].stale_sheets)

    def test_report_has_no_duplicate_sheet_notes(self):
        import tempfile
        from wrongdoor import delivery
        from wrongdoor.publish import preview_closure, publish
        from wrongdoor.views import report

        with tempfile.TemporaryDirectory() as tmp:
            store, ev, now = self._fresh_store(tmp)
            publish(store, ev, preview_closure(store, ev, [close(A)], {}, now).id, "r2", "d", "desk", now)
            tk = delivery.create_sheet(store, ev, B, 2, 0.0)
            publish(store, ev, preview_closure(store, ev, [close(B)], {}, now, reopen=[A]).id, "r3", "d", "desk", now)
            delivery.record_sheet_event(store, ev, tk.sheet_id, "posted", "desk", "p", None,
                                        desk_reason="volunteer phoned in")
            rep = report(store, ev, 0.0)
            row = next(r for r in rep.rows if r.door == B)
            self.assertEqual(len(row.sheet_notes), 1, row.sheet_notes)
            self.assertIn("recorded at the desk without code: volunteer phoned in", row.sheet_notes[0])

    def test_report_keeps_closure_reason_after_removal(self):
        import tempfile
        from wrongdoor import delivery
        from wrongdoor.publish import preview_closure, publish
        from wrongdoor.views import report

        with tempfile.TemporaryDirectory() as tmp:
            store, ev, now = self._fresh_store(tmp)
            publish(store, ev, preview_closure(store, ev, [close(A)], {}, now).id, "r2", "d", "desk", now)
            tk = delivery.create_sheet(store, ev, B, 2, 0.0)
            publish(store, ev, preview_closure(store, ev, [close(B)], {}, now, reopen=[A]).id, "r3", "d", "desk", now)
            delivery.record_sheet_event(store, ev, tk.sheet_id, "posted", "vol:sam", "p", tk.check_code,
                                        expected_version=0)
            delivery.record_sheet_event(store, ev, tk.sheet_id, "removed", "desk", "r", None,
                                        desk_reason="verified on video call", expected_version=1)
            rep = report(store, ev, 0.0)
            row = next(r for r in rep.rows if r.door == B)
            self.assertEqual([(s, a) for s, a, _ in row.removal], [(tk.sheet_id, "desk")])
            self.assertTrue(any("verified on video call" in n for n in row.blockers_history), row.blockers_history)

    def test_report_agrees_with_desk_after_restart(self):
        import tempfile
        from wrongdoor import delivery
        from wrongdoor.publish import preview_closure, publish
        from wrongdoor.views import card_fingerprint, door_card, report

        with tempfile.TemporaryDirectory() as tmp:
            store, ev, now = self._fresh_store(tmp)
            publish(store, ev, preview_closure(store, ev, [close(A)], {}, now).id, "r2", "d", "desk", now)
            b_id, _ = delivery.bind_door(store, ev, B)
            card = door_card(store.revisions(ev), B, 1, now.date())
            issued = delivery.issue_card(store, ev, B, b_id, card, card_fingerprint(card), 10.0)
            delivery.accept_receipt(store, ev, B, {
                "binding": b_id, "epoch": issued.epoch, "serve_seq": issued.serve_seq,
                "door_rev": issued.door_rev, "fingerprint": issued.fingerprint,
            }, 10.1)
            delivery.reset_epoch()
            inc = delivery.incident_state(store, ev, 11.0)
            rep = report(store, ev, 11.0)
            row = next(r for r in rep.rows if r.door == B)
            self.assertEqual(rep.closed, inc.closed)
            self.assertEqual(row.required_rev, inc.doors[B].required_rev)
            self.assertEqual(row.reported_rev, inc.doors[B].reported_rev)
            self.assertEqual(row.source, inc.doors[B].source)
            self.assertIn("restart", row.restart_state.lower())

    def test_ended_line_names_where_it_was(self):
        from wrongdoor.views import Redirect, redirect_text
        r = Redirect("g1", "Demo talk", "H.3244", t("17:00"), "ended")
        line = redirect_text(r, DAY)
        self.assertEqual(line, "Demo talk has ended · it was held in H.3244 at 17:00")
        self.assertNotIn("go to", line.lower())


if __name__ == "__main__":
    unittest.main()
