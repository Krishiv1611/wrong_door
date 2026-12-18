import unittest

from tests.helpers import t
from wrongdoor.model import Closure, Room, Schedule, Session
from wrongdoor.schedule import (
    assumed_demand,
    canonical_room,
    diff,
    may_move,
    overlaps,
    validate,
)


def room(rid, seats, **kw):
    return Room(id=rid, label=rid, seats=seats, **kw)


def sess(guid, rid, start="10:30", end="11:00", **kw):
    return Session(guid=guid, title=guid, room=rid, start=t(start), end=t(end), **kw)


def sched(rooms, sessions):
    return Schedule(rooms={r.id: r for r in rooms}, sessions={s.guid: s for s in sessions})


class CanonicalRoomTests(unittest.TestCase):
    def test_canonical_room_with_nickname(self):
        self.assertEqual(canonical_room("UD2.120 (Chavanne)"), ("UD2.120", "Chavanne"))

    def test_canonical_room_plain(self):
        self.assertEqual(canonical_room("UD2.218A"), ("UD2.218A", "UD2.218A"))


class IntervalTests(unittest.TestCase):
    def test_half_open_adjacent(self):
        self.assertFalse(overlaps((t("10:30"), t("11:00")), (t("11:00"), t("11:10"))))

    def test_overlap(self):
        self.assertTrue(overlaps((t("10:30"), t("11:10")), (t("11:00"), t("11:30"))))


class DemandTests(unittest.TestCase):
    def test_assumed_demand_rounds_up(self):
        self.assertEqual([assumed_demand(n) for n in (446, 363, 532)], [357, 291, 426])

    def test_assumed_demand_pct(self):
        self.assertEqual(assumed_demand(446, pct=70), 313)


class MayMoveTests(unittest.TestCase):
    def test_may_move_boundary(self):
        self.assertEqual(may_move(sess("go", "A"), t("10:25"), notice_min=5), "ok")

    def test_may_move_within_notice(self):
        self.assertEqual(may_move(sess("go", "A"), t("10:26"), notice_min=5), "within_notice")

    def test_may_move_running(self):
        self.assertEqual(may_move(sess("go", "A"), t("10:35")), "running")

    def test_may_move_locked(self):
        self.assertEqual(may_move(sess("go", "A", locked=True), t("10:20")), "locked")


class ValidateTests(unittest.TestCase):
    def test_validate_double_booked(self):
        s = sched([room("UD2.218A", 363)], [sess("a", "UD2.218A"), sess("b", "UD2.218A")])
        found = validate(s)
        self.assertEqual([(v.code, v.subject) for v in found], [("double_booked", "UD2.218A")])

    def test_validate_over_capacity_given_only(self):
        given = sched([room("B", 363)], [sess("x", "B", demand=400, demand_kind="given")])
        self.assertEqual([v.code for v in validate(given)], ["over_capacity"])
        assumed = sched([room("B", 363)], [sess("x", "B", demand=400, demand_kind="assumed")])
        self.assertEqual(validate(assumed), [])

    def test_validate_closed_room(self):
        s = sched([room("A", 446)], [sess("go", "A")])
        found = validate(s, [Closure(room="A", start=t("10:30"), end=t("11:00"))])
        self.assertEqual([(v.code, v.subject) for v in found], [("room_closed", "go")])

    def test_removed_sessions_never_conflict(self):
        s = sched([room("B", 363)], [sess("a", "B"), sess("b", "B", status="removed")])
        self.assertEqual(validate(s), [])

    def test_unknown_room_and_bad_interval(self):
        s = sched([room("B", 363)], [sess("a", "Z"), sess("b", "B", start="11:00", end="10:30")])
        self.assertEqual(sorted(v.code for v in validate(s)), ["bad_interval", "unknown_room"])


class DiffTests(unittest.TestCase):
    def test_diff_counts(self):
        rooms = [room("A", 100), room("B", 100)]
        a = sched(rooms, [sess("mv", "A"), sess("rt", "B"), sess("gone", "A", "12:00", "12:30")])
        b = sched(rooms, [sess("mv", "B", "11:30", "12:00"), sess("rt", "B", "13:00", "13:30"),
                          sess("new", "A", "14:00", "14:30")])
        d = diff(a, b)
        # "mv" changed room and time, so it is both moved and retimed.
        self.assertEqual(d.moved, ("mv",))
        self.assertEqual(d.retimed, ("mv", "rt"))
        self.assertEqual(d.added, ("new",))
        self.assertEqual(d.removed, ("gone",))

    def test_diff_one_of_each(self):
        rooms = [room("A", 100), room("B", 100)]
        a = sched(rooms, [sess("mv", "A"), sess("rt", "B"), sess("gone", "A", "12:00", "12:30")])
        b = sched(rooms, [sess("mv", "B"), sess("rt", "B", "13:00", "13:30"),
                          sess("new", "A", "14:00", "14:30")])
        d = diff(a, b)
        self.assertEqual(
            (len(d.moved), len(d.retimed), len(d.added), len(d.removed)), (1, 1, 1, 1)
        )


if __name__ == "__main__":
    unittest.main()
