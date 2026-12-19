"""J4: for an impossible repair, name the smallest single changes that would make a plan exist, re-verified."""
import unittest

from tests.helpers import t
from tests.scenarios import A, B, GO, close, scenario
from wrongdoor.repair import repair, what_would_make_it_possible


class WhatWouldHelpTests(unittest.TestCase):
    def test_364_says_which_room_and_how_many_seats(self):
        s = scenario({GO: 364})
        self.assertEqual(repair(s, [close(A)], t("10:20")).kind, "impossible")
        ideas = what_would_make_it_possible(s, [close(A)], t("10:20"))
        texts = [i.text for i in ideas]
        self.assertIn(f"If {B} had 364 seats (1 more), a 3-move plan exists.", texts)
        self.assertTrue(any("The state of Go needed at most 363 seats" in x for x in texts), texts)

    def test_suggestions_are_reverified(self):
        s = scenario({GO: 364})
        for idea in what_would_make_it_possible(s, [close(A)], t("10:20")):
            changed_schedule, changed_closures = idea.apply(s, [close(A)])
            out = repair(changed_schedule, changed_closures, t("10:20"))
            self.assertIn(out.kind, ("plan_minimal", "plan_unproven"), idea.text)
            self.assertEqual(len(out.moves), idea.moves, idea.text)

    def test_suggestions_respect_a_time_budget(self):
        ticks = iter(range(0, 10 ** 6, 5))  # every clock read advances 5 s: the budget is gone at once
        ideas = what_would_make_it_possible(scenario({GO: 364}), [close(A)], t("10:20"), budget_s=3.0,
                                            clock=lambda: next(ticks))
        self.assertEqual(ideas, ())

    def test_nothing_suggested_when_a_plan_exists(self):
        self.assertEqual(what_would_make_it_possible(scenario(), [close(A)], t("10:20")), ())

    def test_preview_carries_the_suggestions(self):
        import tempfile
        from pathlib import Path

        from wrongdoor.fixtures import load_sample
        from wrongdoor.publish import preview_closure
        from wrongdoor.store import Store
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            p = preview_closure(store, ev, [close(A)], {GO: 364}, now)
            self.assertEqual(p.outcome.kind, "impossible")
            self.assertTrue(p.outcome.suggestions)


if __name__ == "__main__":
    unittest.main()
