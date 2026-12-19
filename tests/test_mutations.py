"""P2.3: break one safety rule at a time on purpose; the named guard tests must notice every time.

Each sabotage rewrites one line of the real function (or one setting), runs the guard tests in-process,
and passes only if at least one guard fails. A sabotage that no test notices would mean the rule is not
really tested. Every guard set also passes on the unbroken code (checked first).
"""
import inspect
import textwrap
import unittest
from contextlib import contextmanager
from unittest import mock

from wrongdoor import delivery, reimport, repair, rules, views


@contextmanager
def rewritten(module, func_name, old, new):
    """Replace one exact line fragment inside module.func_name for the duration (a source-level mutation)."""
    source = textwrap.dedent(inspect.getsource(getattr(module, func_name)))
    if source.count(old) != 1:
        raise AssertionError(f"{module.__name__}.{func_name}: fragment not found exactly once: {old!r}")
    namespace = {}
    exec(compile(source.replace(old, new), f"<mutated {func_name}>", "exec"), module.__dict__, namespace)
    with mock.patch.object(module, func_name, namespace[func_name]):
        yield


@contextmanager
def setting(name, value):
    with mock.patch.object(rules, name, value):
        yield


def last_line_published_history(revs, baseline_rev):
    """Sabotage for the old-ticket rule: forget every published placement except the newest."""
    return views.__dict__["_REAL_PUBLISHED_HISTORY"](revs[-1:], revs[-1].number)


views._REAL_PUBLISHED_HISTORY = views.published_history

SABOTAGES = [
    ("receipt window ignored", lambda: setting("RECEIPT_WINDOW_S", 10 ** 9),
     ["tests.test_delivery.DeliveryTests.test_late_receipt_not_counted"]),
    ("server restart ignored", lambda: rewritten(
        delivery, "_verdict", 'if r.get("epoch") != current_epoch():', "if False:"),
     ["tests.test_delivery.DeliveryTests.test_epoch_change_unknown"]),
    ("re-paired door's old binding still counts", lambda: rewritten(
        delivery, "_verdict", 'if not binding or active is None or active["id"] != binding:', "if not binding:"),
     ["tests.test_delivery.DeliveryTests.test_rebind_revokes"]),
    ("card fingerprint not compared", lambda: rewritten(
        delivery, "_verdict",
        'if issued["door_rev"] != r.get("door_rev") or issued["fingerprint"] != r.get("fingerprint"):', "if False:"),
     ["tests.test_delivery.DeliveryTests.test_mismatch_and_not_issued"]),
    ("sheet check code not compared", lambda: rewritten(
        delivery, "record_sheet_event",
        'elif check_code is not None and _normalise_code(check_code) != sheet["check_code"]:', "elif False:"),
     ["tests.test_delivery.SheetLifecycleTests.test_E21_wrong_code_rejected"]),
    ("talks about to start may be moved", lambda: mock.patch.object(repair, "may_move", lambda *a, **k: "ok"),
     ["tests.test_casebook.CasebookTests.test_R18"]),
    ("old tickets forgotten (only the newest schedule kept)", lambda: mock.patch.object(
        views, "published_history", last_line_published_history),
     ["tests.test_views.DoorCardTests.test_R01_cards"]),
    ("the same receipt counted twice", lambda: rewritten(
        delivery, "_verdict", 'if best is not None and r.get("serve_seq") == best:', "if False:"),
     ["tests.test_hardening.A2DuplicateReceiptTests"]),
    ("desk wall tiles trusted on a live event", lambda: rewritten(
        delivery, "incident_state",
        'trusted_source = source == "device" or (source == "wall" and event_kind in WALL_EVENT_KINDS)',
        'trusted_source = source in ("device", "wall")'),
     ["tests.test_review_fixes.A2WallRehearsalOnlyTests.test_old_wall_row_has_no_authority"]),
    ("a screen marked off still covers its door", lambda: rewritten(
        delivery, "incident_state", "display = has_screen and trusted_source and not off and fresh_current_report",
        "display = has_screen and trusted_source and fresh_current_report"),
     ["tests.test_delivery.DeliveryTests.test_off_screen_stops_covering_immediately"]),
    ("yesterday's sheet counts as current", lambda: rewritten(
        delivery, "_paper", "return d is not None and today is not None and d != today.isoformat()", "return False"),
     ["tests.test_review_fixes.I8SheetDayTests.test_sheet_from_another_day_is_stale"]),
    ("a newer file undoes the desk's decisions", lambda: mock.patch.object(
        reimport, "desk_decisions", lambda revs: reimport.DeskDecisions(frozenset(), frozenset(), frozenset())),
     ["tests.test_review_fixes.I4ReimportKeepsDeskDecisionsTests.test_decisions_survive_two_imports_and_restart"]),
]


def run_guards(names):
    views._MEMO.clear()  # door-update memo must not carry results across a sabotage
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = unittest.TestResult()
    suite.run(result)
    views._MEMO.clear()
    return result


class SabotageTests(unittest.TestCase):
    def test_every_sabotage_is_caught(self):
        for name, sabotage, guards in SABOTAGES:
            with self.subTest(sabotage=name):
                clean = run_guards(guards)
                self.assertTrue(clean.wasSuccessful() and clean.testsRun > 0,
                                f"guards for {name!r} must pass on the real code: {clean.failures + clean.errors}")
                with sabotage():
                    broken = run_guards(guards)
                self.assertFalse(broken.wasSuccessful(), f"no guard noticed the sabotage {name!r}")

    def test_sabotage_list_covers_the_safety_rules(self):
        self.assertGreaterEqual(len(SABOTAGES), 12)


if __name__ == "__main__":
    unittest.main()
