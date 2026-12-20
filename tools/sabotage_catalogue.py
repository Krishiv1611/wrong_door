"""The catalogue of planted bugs: each switches one safety rule off, so a check can prove it catches it.

Used by tests/test_mutations.py (each bug must make a named guard test fail), by `python -m wrongdoor chaos
--unsafe SLUG` (a real server runs with one bug planted and the audit must fail), and by the judge command.
Nothing in the shipped wrongdoor/ package can switch a rule off; only this tool can, and only in its own process.

    python tools/sabotage_catalogue.py list
    python tools/sabotage_catalogue.py serve SLUG [python -m wrongdoor arguments...]
      (for example `serve old-sheet-current judge`: the judge and every server it starts run with the bug)
"""
from __future__ import annotations

import inspect
import sys
import textwrap
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, ContextManager, Dict, List, Tuple
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wrongdoor import delivery, reimport, repair, rules, views  # noqa: E402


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

SABOTAGES: List[Tuple[str, str, Callable[[], ContextManager], List[str]]] = [
    ("receipt-window", "receipt window ignored", lambda: setting("RECEIPT_WINDOW_S", 10 ** 9),
     ["tests.test_delivery.DeliveryTests.test_late_receipt_not_counted"]),
    ("restart-ignored", "server restart ignored", lambda: rewritten(
        delivery, "_verdict", 'if r.get("epoch") != effective_epoch(conn, event_id):', "if False:"),
     ["tests.test_delivery.DeliveryTests.test_epoch_change_unknown"]),
    ("old-binding", "re-paired door's old binding still counts", lambda: rewritten(
        delivery, "_verdict", 'if not binding or active is None or active["id"] != binding:', "if not binding:"),
     ["tests.test_delivery.DeliveryTests.test_rebind_revokes"]),
    ("fingerprint", "card fingerprint not compared", lambda: rewritten(
        delivery, "_verdict",
        'if issued["door_rev"] != r.get("door_rev") or issued["fingerprint"] != r.get("fingerprint"):', "if False:"),
     ["tests.test_delivery.DeliveryTests.test_mismatch_and_not_issued"]),
    ("sheet-code", "sheet check code not compared", lambda: rewritten(
        delivery, "record_sheet_event",
        'elif check_code is not None and _normalise_code(check_code) != sheet["check_code"]:', "elif False:"),
     ["tests.test_delivery.SheetLifecycleTests.test_E21_wrong_code_rejected"]),
    ("move-near-start", "talks about to start may be moved",
     lambda: mock.patch.object(repair, "may_move", lambda *a, **k: "ok"),
     ["tests.test_casebook.CasebookTests.test_R18"]),
    ("newest-only", "old tickets forgotten (only the newest schedule kept)", lambda: mock.patch.object(
        views, "published_history", last_line_published_history),
     ["tests.test_views.DoorCardTests.test_R01_cards"]),
    ("double-receipt", "the same receipt counted twice", lambda: rewritten(
        delivery, "_verdict", 'if best is not None and r.get("serve_seq") == best:', "if False:"),
     ["tests.test_hardening.A2DuplicateReceiptTests"]),
    ("wall-tiles-live", "desk wall tiles trusted on a live event", lambda: rewritten(
        delivery, "incident_state",
        'trusted_source = source == "device" or (source == "wall" and event_kind in WALL_EVENT_KINDS)',
        'trusted_source = source in ("device", "wall")'),
     ["tests.test_review_fixes.A2WallRehearsalOnlyTests.test_old_wall_row_has_no_authority"]),
    ("screen-off-covers", "a screen marked off still covers its door", lambda: rewritten(
        delivery, "incident_state",
        "display = (has_screen and trusted_source and not off_or_covered",
        "display = (has_screen and trusted_source"),
     ["tests.test_delivery.DeliveryTests.test_off_screen_stops_covering_immediately"]),
    ("old-sheet-current", "yesterday's sheet counts as current", lambda: rewritten(
        delivery, "_paper", "return d is not None and today is not None and d != today.isoformat()", "return False"),
     ["tests.test_review_fixes.I8SheetDayTests.test_sheet_from_another_day_is_stale"]),
    ("newer-file-undoes", "a newer file undoes the desk's decisions", lambda: mock.patch.object(
        reimport, "desk_decisions", lambda revs: reimport.DeskDecisions(frozenset(), frozenset(), frozenset())),
     ["tests.test_review_fixes.I4ReimportKeepsDeskDecisionsTests.test_decisions_survive_two_imports_and_restart"]),
]



CATALOGUE: Dict[str, Callable[[], ContextManager]] = {slug: make for slug, _name, make, _guards in SABOTAGES}
NAMES: Dict[str, str] = {slug: name for slug, name, _make, _guards in SABOTAGES}


@contextmanager
def apply(slug: str):
    """Plant one catalogued bug for the duration of the block (unknown slug: KeyError naming the choices)."""
    if slug not in CATALOGUE:
        raise KeyError(f"unknown sabotage {slug!r}; choose from {', '.join(CATALOGUE)}")
    views._MEMO.clear()
    try:
        with CATALOGUE[slug]():
            yield
    finally:
        views._MEMO.clear()


def main(argv: List[str]) -> int:
    if not argv or argv[0] not in ("list", "serve"):
        print(__doc__.strip().splitlines()[-2:][0].strip(), file=sys.stderr)
        return 2
    if argv[0] == "list":
        for slug, name, _make, _guards in SABOTAGES:
            print(f"{slug:20} {name}")
        return 0
    if len(argv) < 2 or argv[1] not in CATALOGUE:
        print(f"choose a bug: {', '.join(CATALOGUE)}", file=sys.stderr)
        return 2
    from wrongdoor import drillscript
    from wrongdoor.__main__ import main as wrongdoor_main

    drillscript.SERVER_CMD = [sys.executable, str(Path(__file__).resolve()), "serve", argv[1]]
    with apply(argv[1]):
        print(f"PLANTED BUG: {NAMES[argv[1]]} ({argv[1]})", file=sys.stderr, flush=True)
        return wrongdoor_main(argv[2:])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
