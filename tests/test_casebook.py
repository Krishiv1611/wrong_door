"""Planner casebook, spec §6. Expected values are the spec's. Never edit one to make a test pass."""
import unittest

from tests.helpers import t
from tests.scenarios import (
    A, B, C, D, E, GO, ICEBERG, NOW, SPEGEL, close, scenario, talk,
)
from wrongdoor.model import Room, Session
from wrongdoor.repair import repair


def moves(outcome):
    return {(m.guid, m.to_room) for m in outcome.moves}


R01_PLAN = {(GO, B), (SPEGEL, C), (ICEBERG, D)}


class CasebookTests(unittest.TestCase):
    def test_R01(self):
        out = repair(scenario(), [close(A)], NOW)
        self.assertEqual(out.kind, "plan_minimal")
        self.assertEqual(moves(out), R01_PLAN)
        self.assertTrue(out.tie_break_checked)
        self.assertEqual({(m.guid, m.from_room) for m in out.moves}, {(GO, A), (SPEGEL, B), (ICEBERG, C)})

    def test_R02(self):
        out = repair(scenario({GO: 290}), [close(A)], NOW)
        self.assertEqual((out.kind, moves(out)), ("plan_minimal", {(GO, D)}))

    def test_R03(self):
        out = repair(scenario({GO: 292}), [close(A)], NOW)
        self.assertEqual((out.kind, moves(out)), ("plan_minimal", {(GO, D)}))

    def test_R04(self):
        out = repair(scenario({GO: 293}), [close(A)], NOW)
        self.assertEqual((out.kind, moves(out)), ("plan_minimal", {(GO, C), (ICEBERG, D)}))

    def test_R05(self):
        out = repair(scenario({GO: 307}), [close(A)], NOW)
        self.assertEqual((out.kind, len(out.moves)), ("plan_minimal", 3))

    def test_R06(self):
        out = repair(scenario({GO: 364}), [close(A)], NOW)
        self.assertEqual(out.kind, "impossible")
        self.assertEqual(out.moves, ())
        self.assertTrue(any("364" in line for line in out.explanation), out.explanation)

    def test_R07(self):
        out = repair(scenario({SPEGEL: 307}), [close(A)], NOW)
        self.assertEqual(out.kind, "impossible")
        text = " ".join(out.explanation)
        self.assertIn(B, text)
        self.assertIn("961", text)
        self.assertIn("927", text)

    def test_R08(self):
        out = repair(scenario(changes={ICEBERG: {"locked": True}}), [close(A)], NOW)
        self.assertEqual(out.kind, "impossible")
        self.assertTrue(any("locked" in line and "Iceberg" in line for line in out.explanation), out.explanation)

    def test_R09(self):
        rooms = [Room(A, "Chavanne", 446, tags=frozenset({"stage"}))]
        out = repair(scenario(rooms=rooms, changes={GO: {"needs": frozenset({"stage"})}}), [close(A)], NOW)
        self.assertEqual(out.kind, "impossible")
        self.assertTrue(any("stage" in line for line in out.explanation), out.explanation)

    def test_R10(self):
        out = repair(scenario(), [close(D)], NOW)
        self.assertEqual((out.kind, out.moves), ("plan_minimal", ()))

    def test_R11(self):
        twin = Room("UA2.221", "UA2.221", 292)
        first = repair(scenario(rooms=[twin]), [close(A)], NOW)
        second = repair(scenario(rooms=[twin]), [close(A)], NOW)
        self.assertEqual(moves(first), R01_PLAN)
        self.assertEqual(first.moves, second.moves)

    def test_R14(self):
        later = talk("later-in-A", A, "11:00", "11:30", 100)
        out = repair(scenario(sessions=[later]), [close(A)], NOW)
        self.assertEqual((out.kind, moves(out)), ("plan_minimal", R01_PLAN))

    def test_R15(self):
        later = talk("later-in-B", B, "11:00", "11:10", 100)
        out = repair(scenario(sessions=[later]), [close(A)], NOW)
        self.assertEqual((out.kind, moves(out)), ("plan_minimal", R01_PLAN))

    def test_R16(self):
        generics = talk("generics", A, "11:00", "11:30", 300)
        out = repair(scenario(sessions=[generics]), [close(A, "10:30", "11:30")], NOW)
        self.assertEqual((out.kind, moves(out)), ("plan_minimal", R01_PLAN | {("generics", B)}))

    def test_R17(self):
        webperf = talk("webperf", D, "11:00", "11:30", 150)
        s = scenario(rooms=[Room(E, E, 207)], sessions=[webperf], changes={ICEBERG: {"end": t("11:10")}})
        out = repair(s, [close(A, "10:30", "11:30")], NOW)
        self.assertEqual((out.kind, moves(out)), ("plan_minimal", R01_PLAN | {("webperf", B)}))

    def test_R18(self):
        out = repair(scenario(), [close(A, "10:35", "11:00")], t("10:35"))
        self.assertEqual((out.kind, out.needs_decision), ("needs_decision", (GO,)))
        self.assertEqual(out.moves, ())

    def test_R19(self):
        out = repair(scenario(), [close(A)], t("10:27"))
        self.assertEqual(out.kind, "needs_decision")
        self.assertEqual(set(out.needs_decision), {GO, SPEGEL, ICEBERG})
        self.assertTrue(any("notice" in line for line in out.explanation), out.explanation)
        override = repair(scenario(), [close(A)], t("10:27"), notice_min=0)
        self.assertEqual(moves(override), R01_PLAN)

    def test_R20(self):
        both = repair(scenario(), [close(A), close(B)], NOW)
        self.assertEqual(both.kind, "impossible")
        held = repair(scenario(changes={GO: {"status": "held"}}), [close(A), close(B)], NOW)
        self.assertEqual((held.kind, moves(held)), ("plan_minimal", {(SPEGEL, C), (ICEBERG, D)}))

    def test_held_talk_keeps_its_room(self):
        """Found by SEQ01 seed 0: a held talk is paused, not gone; nothing may be moved on top of it."""
        out = repair(scenario(changes={ICEBERG: {"status": "held"}}), [close(A)], NOW)
        # Go needs UD2.218A; Spegel could only go to UB5.132, which held Iceberg still occupies.
        self.assertEqual((out.kind, out.moves), ("impossible", ()))
        lighter = repair(scenario({SPEGEL: 250}, changes={ICEBERG: {"status": "held"}}), [close(A)], NOW)
        self.assertNotIn(C, {m.to_room for m in lighter.moves})

    def test_held_talk_in_closed_room_is_valid(self):
        from wrongdoor.schedule import validate
        self.assertEqual(validate(scenario(changes={GO: {"status": "held"}}), [close(A)]), [])

    def test_R21(self):
        """Full FOSDEM Saturday (final schedule A), others at 80% of their room: the same 3-move chain."""
        from dataclasses import replace

        from wrongdoor.history import load_schedule
        a = load_schedule("A")
        free_d = [x for x in a.sessions.values() if x.room == D and x.start < t("11:00") and t("10:30") < x.end]
        self.assertEqual(free_d, [], "precondition: UA2.220 is free 10:30-11:00 in A")
        given = {GO: 340, SPEGEL: 300, ICEBERG: 280}
        s = replace(a, sessions={g: replace(x, demand=given[g], demand_kind="given") if g in given else x
                                 for g, x in a.sessions.items()})
        out = repair(s, [close(A)], NOW)
        self.assertEqual(out.kind, "plan_minimal", out.explanation)  # every budget k <= 2 was exhausted
        self.assertEqual(moves(out), R01_PLAN)
        self.assertEqual(out.searched_to_k, 3)
        self.assertTrue(out.tie_break_checked)

    def test_R22(self):
        x = talk("x-in-e-prime", "UB4.136", "10:30", "11:00", 310)
        out = repair(scenario(rooms=[Room("UB4.136", "E prime", 320)], sessions=[x]), [close(A)], NOW)
        self.assertEqual((out.kind, moves(out)), ("plan_minimal", R01_PLAN))
        self.assertEqual(len({m.guid for m in out.moves}), len(out.moves))

    def test_R23(self):
        out = repair(scenario(changes={GO: {"locked": True}}), [close(A)], NOW)
        self.assertEqual((out.kind, out.needs_decision, out.moves), ("needs_decision", (GO,), ()))

    def test_R24(self):
        at_boundary = repair(scenario(), [close(A)], t("10:25"))
        self.assertEqual((at_boundary.kind, moves(at_boundary)), ("plan_minimal", R01_PLAN))
        inside = repair(scenario(), [close(A)], t("10:26"))
        self.assertEqual((inside.kind, inside.moves), ("needs_decision", ()))

    def test_R25(self):
        calls = []

        def clock():
            calls.append(1)
            return 0.0 if len(calls) == 1 else 3.0

        out = repair(scenario(), [close(A)], NOW, clock=clock)
        self.assertEqual((out.kind, out.moves), ("inconclusive", ()))

    def test_R26(self):
        rooms, sessions = [], []
        for i in range(8):
            rooms.append(Room(f"R{i}", f"R{i}", 100, tags=frozenset({f"t{i}", f"t{i + 1}"})))
        for i in range(7):
            sessions.append(Session(guid=f"s{i}", title=f"s{i}", room=f"R{i}", start=t("10:30"),
                                    end=t("11:00"), demand=50, demand_kind="given",
                                    needs=frozenset({f"t{i + 1}"})))
        from wrongdoor.model import Schedule

        s = Schedule(rooms={r.id: r for r in rooms}, sessions={x.guid: x for x in sessions})
        within6 = repair(s, [close("R0")], NOW, max_moves=6)
        self.assertEqual(within6.kind, "no_plan_within_k")
        self.assertEqual(within6.searched_to_k, 6)
        within7 = repair(s, [close("R0")], NOW, max_moves=7)
        self.assertEqual(within7.kind, "plan_minimal")
        self.assertEqual(moves(within7), {(f"s{i}", f"R{i + 1}") for i in range(7)})


class SecondChangeTests(unittest.TestCase):
    """R12, R13 and R20 through preview and publish (Task 15)."""

    def setUp(self):
        import tempfile
        from pathlib import Path

        from wrongdoor.fixtures import load_sample
        from wrongdoor.store import Store

        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, _ = load_sample()
        self.event = self.store.create_event("simulated-incident", sample, NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def publish_preview(self, p, key):
        from wrongdoor.publish import publish
        return publish(self.store, self.event, p.id, key, "d-" + key, "desk", NOW)

    def test_R12(self):
        from datetime import date

        from wrongdoor.publish import preview_closure
        from wrongdoor.views import door_card

        first = preview_closure(self.store, self.event, [close(A)], {}, NOW)
        self.assertEqual(self.publish_preview(first, "r2").revision, 2)
        p = preview_closure(self.store, self.event, [close(B)], {}, NOW, reopen=[A])
        self.assertEqual((p.outcome.kind, moves(p.outcome)), ("plan_minimal", {(GO, A)}))
        self.assertEqual(self.publish_preview(p, "r3").revision, 3)
        revs = self.store.revisions(self.event)
        self.assertEqual([c.room for c in revs[-1].closures], [B])
        b = door_card(revs, B, 1, date(2025, 2, 1))
        self.assertEqual(b.unavailable, ((t("10:30"), t("11:00")),))
        self.assertEqual({(r.guid, r.to_room) for r in b.redirects}, {(GO, A), (SPEGEL, C)})
        a = door_card(revs, A, 1, date(2025, 2, 1))
        self.assertEqual(([x.guid for x in a.here], a.redirects), ([GO], ()))

    def test_R13(self):
        from wrongdoor.publish import preview_closure, preview_restore

        self.publish_preview(preview_closure(self.store, self.event, [close(A)], {}, NOW), "r2")
        p = preview_restore(self.store, self.event, 1, NOW)
        self.assertEqual(p.outcome.kind, "impossible")
        self.assertTrue(any(A in line and "closed" in line for line in p.outcome.explanation), p.outcome.explanation)
        res = self.publish_preview(p, "restore")
        self.assertEqual(res.kind, "rejected")
        self.assertEqual(self.store.head(self.event).number, 2)

    def test_restore_when_valid(self):
        from wrongdoor.publish import preview_closure, preview_restore

        self.publish_preview(preview_closure(self.store, self.event, [close(A)], {}, NOW), "r2")
        self.publish_preview(preview_closure(self.store, self.event, [], {}, NOW, reopen=[A]), "r3")
        p = preview_restore(self.store, self.event, 1, NOW)
        self.assertEqual(p.outcome.kind, "restore")
        self.assertEqual(moves(p.outcome), {(GO, A), (SPEGEL, B), (ICEBERG, C)})
        self.assertEqual(self.publish_preview(p, "restore").revision, 4)

    def test_R20_hold_then_replan(self):
        from wrongdoor.publish import hold, preview_closure

        self.assertEqual(preview_closure(self.store, self.event, [close(A), close(B)], {}, NOW).outcome.kind,
                         "impossible")
        self.assertEqual(hold(self.store, self.event, GO, "desk", "h", NOW).revision, 2)
        p = preview_closure(self.store, self.event, [close(A), close(B)], {}, NOW)
        self.assertEqual((p.outcome.kind, moves(p.outcome)), ("plan_minimal", {(SPEGEL, C), (ICEBERG, D)}))


if __name__ == "__main__":
    unittest.main()
