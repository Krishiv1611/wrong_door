"""Differential test: the planner against an independent brute force (spec §3, Task 7)."""
import random
import time
import unittest
from datetime import timedelta

from tests.helpers import t
from tests.reference import brute_force_min_moves
from wrongdoor.model import Closure, Room, Schedule, Session
from wrongdoor.repair import repair
from wrongdoor.schedule import validate

GRID = [t("10:00") + timedelta(minutes=5 * i) for i in range(25)]  # 10:00 .. 12:00


def make_instance(rng: random.Random):
    rooms = []
    for i in range(rng.randint(2, 5)):
        tags = frozenset({"av"}) if rng.random() < 0.2 else frozenset()
        rooms.append(Room(f"R{i}", f"R{i}", rng.choice([40, 60, 80, 100, 120]), tags=tags))
    sessions = []
    for i in range(rng.randint(1, 6)):
        for _ in range(20):
            room = rng.choice(rooms)
            a = rng.randrange(0, len(GRID) - 2)
            b = rng.randrange(a + 1, min(a + 7, len(GRID)))
            start, end = GRID[a], GRID[b]
            clash = any(x.room == room.id and x.start < end and start < x.end for x in sessions)
            if clash:
                continue
            needs = room.tags if room.tags and rng.random() < 0.5 else frozenset()
            sessions.append(Session(
                guid=f"s{i}", title=f"s{i}", room=room.id, start=start, end=end,
                demand=rng.randint(10, room.seats), demand_kind="given",
                locked=rng.random() < 0.1, needs=needs, status="held" if rng.random() < 0.08 else "scheduled"))
            break
    closures = []
    for _ in range(rng.randint(1, 2)):
        a = rng.randrange(0, len(GRID) - 1)
        b = rng.randrange(a + 1, len(GRID))
        closures.append(Closure(rng.choice(rooms).id, GRID[a], GRID[b]))
    now = t("09:50") + timedelta(minutes=5 * rng.randrange(0, 15))
    return rooms, sessions, closures, now


class DifferentialTests(unittest.TestCase):
    def test_differential_5000_seeds(self):
        began = time.monotonic()
        compared = 0
        for seed in range(5000):
            rooms, sessions, closures, now = make_instance(random.Random(seed))
            s = Schedule(rooms={r.id: r for r in rooms}, sessions={x.guid: x for x in sessions})
            out = repair(s, closures, now, notice_min=5)
            expected = brute_force_min_moves(rooms, sessions, closures, now, 5)
            feasible = out.kind in ("plan_minimal", "plan_unproven")
            self.assertEqual(feasible, expected is not None,
                             f"seed {seed}: planner {out.kind} {out.explanation}, brute force {expected}")
            if feasible:
                moved = {m.guid: m.to_room for m in out.moves}
                result = Schedule(rooms=s.rooms, sessions={
                    g: (x if g not in moved else Session(**{**x.__dict__, "room": moved[g]}))
                    for g, x in s.sessions.items()})
                self.assertEqual(validate(result, closures), [], f"seed {seed}")
                if out.kind == "plan_minimal":
                    self.assertEqual(len(out.moves), expected, f"seed {seed}")
                    compared += 1
        self.assertGreater(compared, 500, "too few feasible instances to mean anything")
        self.assertLess(time.monotonic() - began, 20.0)


class R26BruteForceTests(unittest.TestCase):
    def test_R26_needs_exactly_seven_moves(self):
        rooms = [Room(f"R{i}", f"R{i}", 100, tags=frozenset({f"t{i}", f"t{i + 1}"})) for i in range(8)]
        sessions = [Session(guid=f"s{i}", title=f"s{i}", room=f"R{i}", start=t("10:30"), end=t("11:00"),
                            demand=50, demand_kind="given", needs=frozenset({f"t{i + 1}"})) for i in range(7)]
        self.assertEqual(brute_force_min_moves(rooms, sessions, [Closure("R0", t("10:30"), t("11:00"))],
                                               t("10:20"), 5), 7)


if __name__ == "__main__":
    unittest.main()
