"""Scenario H, FOSDEM 2025's real history (spec §6 H01–H05). Values pinned by the spec."""
import unittest
from datetime import date, datetime, timedelta, timezone

from wrongdoor.history import load_history
from wrongdoor.schedule import diff
from wrongdoor.views import door_card

TZ = timezone(timedelta(hours=1))
SAT = date(2025, 2, 1)
NEXTCLOUD = "300f8a08-5aea-5a74-81bf-7eca3dc24f9c"


def at(hhmm, day=1):
    return datetime(2025, 2, day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=TZ)


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.j, cls.a = load_history()
        cls.revs = [cls.j, cls.a]

    def test_H01_counts(self):
        d = diff(self.j.snapshot, self.a.snapshot)
        shared = set(self.j.snapshot.sessions) & set(self.a.snapshot.sessions)
        self.assertEqual((len(shared), len(d.added), len(d.removed)), (1071, 34, 18))
        self.assertEqual((len(d.moved), len(d.retimed), len(set(d.moved) & set(d.retimed))), (31, 16, 1))
        self.assertEqual(len(set(d.moved) | set(d.retimed)), 46)

    def test_H02_nextcloud(self):
        card = door_card(self.revs, "AW1.121", 1, SAT, now=at("13:55"))
        r = next(r for r in card.redirects if r.guid == NEXTCLOUD)
        self.assertEqual((r.to_room, r.to_start, r.state), ("H.3244", at("17:00"), "go_to"))

    def test_H03_openjdk_grouped(self):
        card = door_card(self.revs, "UD2.208", 1, SAT, now=at("10:20"))
        self.assertEqual([(g.track, g.to_room, g.same_times) for g in card.grouped], [("Free Java", "UA2.118", True)])
        self.assertFalse(any(r.to_room == "UA2.118" for r in card.redirects))
        self.assertTrue(all(g.track == "Free Java" for g in card.grouped))

    def test_H04_swift_swap(self):
        card = door_card(self.revs, "K.4.401", 1, SAT, now=at("15:00"))
        got = {(r.guid, r.to_room, r.to_start) for r in card.redirects}
        self.assertIn(("18cf17f5-b91d-5513-8ccd-58d9974bcbd0", "K.4.401", at("15:25")), got)
        self.assertIn(("66bfd556-dd26-5a4d-9291-12387a8b97db", "K.4.401", at("15:10")), got)

    def test_H05_removed(self):
        guid = "151f2f91-a2b1-564e-bdd9-73b3c3591a91"
        room = self.j.snapshot.sessions[guid].room
        day = self.j.snapshot.sessions[guid].start.date()
        card = door_card(self.revs, room, 1, day)
        states = {r.guid: r.state for r in card.redirects}
        if guid in states:
            self.assertEqual(states[guid], "not_listed")
        else:
            self.assertGreater(card.more_count, 0)
        from wrongdoor.views import redirect_text, Redirect
        self.assertNotIn("cancel", redirect_text(Redirect(guid, "x", None, None, "not_listed")).lower())

    def test_nextcloud_bof_old_ticket(self):
        import tempfile
        from pathlib import Path
        from wrongdoor.history import create_history_event, old_ticket_answer
        from wrongdoor.store import Store

        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            ev = create_history_event(store)
            ans = old_ticket_answer(store, ev, "AW1.121", SAT, "14:00", "Nextcloud")
            self.assertIsNotNone(ans)
            self.assertIn("H.3244", ans.answer_line)
            self.assertIn("17:00", ans.answer_line)
            self.assertIn("30 Jan", ans.source)
            self.assertIn("final schedule", ans.source)
            self.assertIn("archive.fosdem.org", ans.source)


if __name__ == "__main__":
    unittest.main()
