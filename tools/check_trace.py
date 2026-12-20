"""Independent checker for sanitized Wrong Door replay traces (standard library only).

    python tools/check_trace.py _pages/replay/trace.json
    python tools/check_trace.py --legacy old_v1_trace.json

Re-derives expected closure, naive status, stale paper, post-restart invalidation, and the E17
[1, 3] vs [1, 2, 3] historical comparison from ``observations`` alone without importing anything
from ``wrongdoor/``. Checks internal consistency of the ten-step E17 fixture (data_version 2); it
does NOT prove authenticity, physical paper state, or arbitrary live databases (use
``tools/audit_db.py`` for database history integrity).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SCENARIO = "e17-fosdem-2025-simulated"
TRACE_VERSION = 2
DOORS = ("UA2.220", "UB5.132", "UD2.120", "UD2.218A")
OTHERS = ("UA2.220", "UB5.132", "UD2.120")
SHEET_DOOR = "UD2.218A"
SHEET_ID = "S-UD2.218A-2-01"
GO_GUID = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
SPEGEL_GUID = "d7a77218-472c-5728-9fb6-a94cfa31c603"
EXPECTED_BRANCHES = ("reconnect_first", "remove_first")
EXPECTED_KEYS: Dict[str, Tuple[str, ...]] = {
    "reconnect_first": (
        "preview", "publish", "others_report", "issue_sheet", "second_change",
        "post_old_sheet", "reconnect_first", "remove_sheet", "restart", "fresh_reports",
    ),
    "remove_first": (
        "preview", "publish", "others_report", "issue_sheet", "second_change",
        "post_old_sheet", "remove_first", "reconnect_second", "restart", "fresh_reports",
    ),
}
EXPECTED_EXP_ENDPOINTS = {(SPEGEL_GUID, "UB5.132", "2025-02-01T10:30:00+01:00", "go_to")}
EXPECTED_EXP_FULL = {
    (SPEGEL_GUID, "UB5.132", "2025-02-01T10:30:00+01:00", "go_to"),
    (GO_GUID, "UD2.120", "2025-02-01T10:30:00+01:00", "go_to"),
}
EXPECTED_EXP_FULL_TITLES = {
    (SPEGEL_GUID, "Cache me if you can: P2P Image Sharing in Kubernetes with Spegel",
     "UB5.132", "2025-02-01T10:30:00+01:00", "go_to"),
    (GO_GUID, "The state of Go", "UD2.120", "2025-02-01T10:30:00+01:00", "go_to"),
}
EXPECTED_TICKETS = (
    ("go", GO_GUID, 2, "The state of Go", "UD2.120", "10:30"),
    ("spegel", SPEGEL_GUID, 1, "Spegel", "UB5.132", "10:30"),
)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_interval_delta(name: str, step_num: int, key: str, delta: List[Dict[str, Any]]) -> List[str]:
    errors: List[str] = []
    where = f"{name} step {step_num} ({key})"

    def expect_receipts(items: List[Dict[str, Any]], want_doors: Tuple[str, ...]) -> None:
        if len(items) != len(want_doors):
            errors.append(f"{where}: expected {len(want_doors)} receipts, got {len(items)}")
            return
        seen: List[str] = []
        for idx, ev in enumerate(items):
            if not isinstance(ev, dict) or ev.get("kind") != "receipt" or ev.get("counted") is not True:
                errors.append(f"{where}: delta[{idx}] must be a counted receipt")
                return
            door = ev.get("door")
            rev = ev.get("door_rev")
            if not isinstance(door, str) or not _is_int(rev):
                errors.append(f"{where}: delta[{idx}] has invalid receipt door or door_rev")
                return
            seen.append(door)
        if len(seen) != len(set(seen)):
            errors.append(f"{where}: duplicate door in receipt batch: {seen}")
        elif tuple(sorted(seen)) != want_doors:
            errors.append(f"{where}: receipt doors {sorted(seen)} != expected {list(want_doors)}")

    if key in ("preview", "reconnect_first", "reconnect_second", "fresh_reports"):
        expect_receipts(delta, DOORS)
    elif key == "others_report":
        expect_receipts(delta, OTHERS)
    elif key == "publish":
        if len(delta) != 1 or not isinstance(delta[0], dict) or delta[0].get("kind") != "publish":
            errors.append(f"{where}: expected exactly 1 publish observation")
        elif delta[0].get("rev") != 2:
            errors.append(f"{where}: expected publish rev=2, got {delta[0].get('rev')}")
    elif key == "issue_sheet":
        if (len(delta) != 1 or not isinstance(delta[0], dict) or delta[0].get("kind") != "issue_sheet"
                or delta[0].get("door") != SHEET_DOOR or delta[0].get("sheet_id") != SHEET_ID
                or delta[0].get("door_rev") != 2):
            errors.append(f"{where}: expected issue_sheet {SHEET_ID} for {SHEET_DOOR} rev 2")
    elif key == "second_change":
        if len(delta) != 4 or not isinstance(delta[0], dict) or delta[0].get("kind") != "publish":
            errors.append(f"{where}: expected publish rev=3 followed by 3 receipts")
        elif delta[0].get("rev") != 3:
            errors.append(f"{where}: expected publish rev=3, got {delta[0].get('rev')}")
        else:
            expect_receipts(delta[1:], OTHERS)
    elif key == "post_old_sheet":
        if (len(delta) != 1 or not isinstance(delta[0], dict) or delta[0].get("kind") != "sheet"
                or delta[0].get("action") != "posted" or delta[0].get("door") != SHEET_DOOR
                or delta[0].get("sheet_id") != SHEET_ID):
            errors.append(f"{where}: expected posted sheet {SHEET_ID} at {SHEET_DOOR}")
    elif key in ("remove_first", "remove_sheet"):
        if (len(delta) != 1 or not isinstance(delta[0], dict) or delta[0].get("kind") != "sheet"
                or delta[0].get("action") != "removed" or delta[0].get("door") != SHEET_DOOR
                or delta[0].get("sheet_id") != SHEET_ID):
            errors.append(f"{where}: expected removed sheet {SHEET_ID} at {SHEET_DOOR}")
    elif key == "restart":
        if len(delta) != 1 or not isinstance(delta[0], dict) or delta[0].get("kind") != "restart":
            errors.append(f"{where}: expected exactly 1 restart observation")
    else:
        errors.append(f"{where}: unexpected step key")
    return errors


def _apply_observation(name: str, idx: int, ev: Any, required: Dict[str, int],
                       reported: Dict[str, Optional[int]], issued: Dict[str, Tuple[str, int]],
                       posted: Set[str], naive_updated: Set[str], naive_printed: Set[str],
                       errors: List[str]) -> bool:
    if not isinstance(ev, dict):
        errors.append(f"{name} obs[{idx}]: observation must be an object")
        return False
    kind = ev.get("kind")
    if kind == "publish":
        revs = ev.get("door_revs")
        if not isinstance(revs, dict) or tuple(sorted(revs)) != DOORS:
            errors.append(f"{name} obs[{idx}]: publish door_revs must cover {list(DOORS)}")
            return False
        for d, rev in revs.items():
            if not _is_int(rev) or rev < 1:
                errors.append(f"{name} obs[{idx}]: invalid door_rev for {d}: {rev!r}")
                return False
            required[d] = rev
        naive_updated.clear()
        naive_printed.clear()
    elif kind == "receipt":
        door, rev = ev.get("door"), ev.get("door_rev")
        if not isinstance(door, str) or door not in required or not _is_int(rev):
            errors.append(f"{name} obs[{idx}]: invalid receipt {ev!r}")
            return False
        if ev.get("counted") is True:
            reported[door] = rev
            naive_updated.add(door)
    elif kind == "issue_sheet":
        sid, door, rev = ev.get("sheet_id"), ev.get("door"), ev.get("door_rev")
        if not isinstance(sid, str) or door not in required or not _is_int(rev):
            errors.append(f"{name} obs[{idx}]: invalid issue_sheet {ev!r}")
            return False
        if sid in issued:
            errors.append(f"{name} obs[{idx}]: duplicate sheet_id {sid}")
            return False
        issued[sid] = (door, rev)
        naive_printed.add(door)
    elif kind == "sheet":
        sid, door, action = ev.get("sheet_id"), ev.get("door"), ev.get("action")
        if not isinstance(sid, str) or sid not in issued:
            errors.append(f"{name} obs[{idx}]: sheet event for unissued sheet {sid!r}")
            return False
        s_door, _ = issued[sid]
        if door != s_door:
            errors.append(f"{name} obs[{idx}]: wrong door {door!r} for {sid} (expected {s_door})")
            return False
        if action == "posted":
            posted.add(sid)
        elif action == "removed":
            posted.discard(sid)
        else:
            errors.append(f"{name} obs[{idx}]: unknown sheet action {action!r}")
            return False
    elif kind == "restart":
        reported.clear()  # naive comparator deliberately retains prior reports across restart
    else:
        errors.append(f"{name} obs[{idx}]: unknown observation kind {kind!r}")
        return False
    return True


def _check_counted_card(name: str, step_num: int, door: str, seen: Optional[int],
                        actual: Dict[str, Any], errors: List[str]) -> None:
    wrapper = actual.get("last_counted_card")
    if seen is None:
        if wrapper is not None:
            errors.append(f"{name} step {step_num} door {door}: last_counted_card must be None without a report")
        return
    if not isinstance(wrapper, dict) or not _is_int(wrapper.get("door_rev")) or wrapper.get("door_rev") != seen:
        errors.append(f"{name} step {step_num} door {door}: invalid last_counted_card door_rev")
        return
    card = wrapper.get("card")
    if not isinstance(card, dict) or card.get("door") != door or card.get("door_rev") != seen:
        errors.append(f"{name} step {step_num} door {door}: last_counted_card inner card mismatch")
        return
    if door == SHEET_DOOR and seen == 3:
        redirects = card.get("redirects")
        if not isinstance(redirects, list):
            errors.append(f"{name} step {step_num} door {door}: last_counted_card redirects must be a list")
            return
        rows = []
        fields = ("guid", "title", "to_room", "to_start", "state")
        for r_idx, r in enumerate(redirects):
            if not isinstance(r, dict):
                errors.append(
                    f"{name} step {step_num} door {door}: last_counted_card redirect[{r_idx}] must be an object"
                )
                return
            for field in fields:
                if not isinstance(r.get(field), str):
                    errors.append(
                        f"{name} step {step_num} door {door}: "
                        f"last_counted_card redirect[{r_idx}] {field} must be a string"
                    )
                    return
            rows.append(tuple(r[f] for f in fields))
        if len(rows) != len(set(rows)) or set(rows) != EXPECTED_EXP_FULL_TITLES:
            errors.append(f"{name} step {step_num} door {door}: last_counted_card redirects mismatch: {rows}")


def _check_branch(name: str, branch: Any) -> Tuple[List[str], Optional[List[Dict[str, Any]]]]:
    if not isinstance(branch, dict):
        return [f"{name}: branch must be an object"], None
    obs = branch.get("observations")
    steps = branch.get("steps")
    if not isinstance(obs, list) or not obs:
        return [f"{name}: missing observations"], None
    if not isinstance(steps, list) or len(steps) != 10:
        got = len(steps) if isinstance(steps, list) else type(steps).__name__
        return [f"{name}: expected 10 steps, got {got}"], None
    errors: List[str] = []
    required: Dict[str, int] = {d: 1 for d in DOORS}
    reported: Dict[str, Optional[int]] = {}
    issued: Dict[str, Tuple[str, int]] = {}
    posted: Set[str] = set()
    naive_updated: Set[str] = set()
    naive_printed: Set[str] = set()
    prev = 0
    head = 1
    want_keys = EXPECTED_KEYS[name]

    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            errors.append(f"{name} steps[{idx}]: step must be an object")
            return errors, None
        step_num = step.get("step")
        if not _is_int(step_num) or step_num != idx + 1:
            errors.append(f"{name} steps[{idx}]: expected step {idx + 1}, got {step_num!r}")
            return errors, None
        key = step.get("key")
        if key != want_keys[idx]:
            errors.append(f"{name} step {step_num}: expected key {want_keys[idx]!r}, got {key!r}")
            return errors, None
        count = step.get("observation_count")
        if not _is_int(count) or count < prev or count > len(obs):
            errors.append(
                f"{name} step {step_num}: invalid observation_count {count!r} (prev={prev}, total={len(obs)})"
            )
            return errors, None
        delta = obs[prev:count]
        errors.extend(_check_interval_delta(name, step_num, key, delta))
        for j in range(prev, count):
            if _apply_observation(name, j, obs[j], required, reported, issued, posted,
                                  naive_updated, naive_printed, errors) and obs[j].get("kind") == "publish":
                pub_rev = obs[j].get("rev")
                if _is_int(pub_rev):
                    head = pub_rev
        prev = count

        if not _is_int(step.get("published_rev")) or step.get("published_rev") != head:
            errors.append(f"{name} step {step_num}: expected published_rev={head}, got {step.get('published_rev')!r}")
        stale = {sid for sid in posted if issued[sid][1] < required[issued[sid][0]]}
        affected = {d for d in required if required[d] > 1}
        expected_closed = not stale and all(reported.get(d) == required[d] for d in affected)
        if step.get("closed") is not expected_closed:
            errors.append(f"{name} step {step_num}: expected closed={expected_closed}, got {step.get('closed')!r}")
        expected_naive = all((d in naive_updated) or (d in naive_printed) for d in DOORS)
        if step.get("naive_closed") is not expected_naive:
            errors.append(f"{name} step {step_num}: expected naive_closed={expected_naive}, "
                          f"got {step.get('naive_closed')!r}")
        doors = step.get("doors")
        if not isinstance(doors, dict) or tuple(sorted(doors)) != DOORS:
            errors.append(f"{name} step {step_num}: doors must contain exactly {list(DOORS)}")
            continue
        for door, rev in required.items():
            actual = doors.get(door)
            if not isinstance(actual, dict):
                errors.append(f"{name} step {step_num} door {door}: must be an object")
                continue
            seen = reported.get(door)
            wanted_stale = sorted(sid for sid in stale if issued[sid][0] == door)
            if (actual.get("required_rev"), actual.get("reported_rev"), actual.get("paper_stale")) != (
                    rev, seen, wanted_stale):
                errors.append(
                    f"{name} step {step_num}: inconsistent door {door} "
                    f"(got required_rev={actual.get('required_rev')}, reported_rev={actual.get('reported_rev')}, "
                    f"paper_stale={actual.get('paper_stale')}; expected required_rev={rev}, "
                    f"reported_rev={seen}, paper_stale={wanted_stale})"
                )
            expected_kind = ("unknown_since_restart" if seen is None else "current" if seen == rev else "behind")
            expected_posted = sorted(sid for sid in posted if issued[sid][0] == door)
            for field, expected_value in (
                ("screen_kind", expected_kind), ("paper_posted", expected_posted),
                ("affected", rev > 1), ("display", seen == rev), ("covered", seen == rev),
            ):
                if type(actual.get(field)) is not type(expected_value) or actual.get(field) != expected_value:
                    errors.append(f"{name} step {step_num} door {door}: inconsistent {field} "
                                  f"(got {actual.get(field)!r}, expected {expected_value!r})")
            _check_counted_card(name, step_num, door, seen, actual, errors)

    if prev != len(obs):
        errors.append(f"{name}: {len(obs) - prev} unconsumed trailing observation(s)")
    if steps[7].get("closed") is not True:
        errors.append(f"{name} step 8: expected incident closed=True")
    if steps[8].get("closed") is not False:
        errors.append(f"{name} step 9: restart step must be closed=False")
    if steps[9].get("closed") is not True:
        errors.append(f"{name} step 10: recovered step must be closed=True")
    return errors, steps


def _fork_sig(step: Dict[str, Any]) -> Tuple[Any, ...]:
    doors = step.get("doors") if isinstance(step.get("doors"), dict) else {}
    return (
        step.get("published_rev"), step.get("closed"), step.get("naive_closed"),
        tuple((d, ds.get("required_rev"), ds.get("reported_rev"), ds.get("screen_kind"),
               tuple(ds.get("paper_stale") or ()), ds.get("covered"))
              for d, ds in sorted(doors.items()) if isinstance(ds, dict)),
    )


def _check_comparison(cmp: Any) -> List[str]:
    if not isinstance(cmp, dict):
        return ["comparison: must be an object"]
    errors: List[str] = []
    if cmp.get("door") != SHEET_DOOR:
        errors.append(f"comparison.door: expected {SHEET_DOOR}, got {cmp.get('door')!r}")
    et = cmp.get("event_time")
    if not isinstance(et, str) or not et.startswith("2025-02-01") or not et.endswith("+01:00"):
        errors.append(f"comparison.event_time: expected 2025-02-01 with +01:00 offset, got {et!r}")
    tickets = cmp.get("tickets")
    if not isinstance(tickets, list):
        errors.append("comparison.tickets: must be a list")
    else:
        got_tickets = tuple(
            (t.get("id"), t.get("guid"), t.get("issued_rev"), t.get("title"), t.get("expected_room"),
             t.get("expected_time"))
            if isinstance(t, dict) else None
            for t in tickets
        )
        if got_tickets != EXPECTED_TICKETS:
            errors.append(f"comparison.tickets: got {got_tickets!r}, expected {EXPECTED_TICKETS!r}")
    for field, expected in (("endpoints_only", EXPECTED_EXP_ENDPOINTS), ("full_history", EXPECTED_EXP_FULL)):
        block = cmp.get(field)
        if not isinstance(block, dict) or not isinstance(block.get("redirects"), list):
            errors.append(f"comparison.{field}.redirects: must be a list")
            continue
        got = set()
        for r in block["redirects"]:
            if not isinstance(r, dict):
                errors.append(f"comparison.{field}.redirects: entry must be an object")
                continue
            got.add((r.get("guid"), r.get("to_room"), r.get("to_start"), r.get("state")))
        if got != expected:
            errors.append(f"comparison.{field}.redirects: got {sorted(map(str, got))}, "
                          f"expected {sorted(map(str, expected))}")
    return errors


def _check_legacy_v1(doc: Dict[str, Any]) -> Tuple[int, List[str]]:
    branches = doc.get("branches")
    if not isinstance(branches, dict) or not branches:
        return 1, ["legacy v1: missing branches"]
    errors: List[str] = []
    for name, branch in sorted(branches.items()):
        steps = branch.get("steps") if isinstance(branch, dict) else None
        if not isinstance(steps, list) or not steps:
            errors.append(f"legacy v1 {name}: missing steps")
            continue
        for s in steps:
            if s.get("closed"):
                bad = [d for d, ds in (s.get("doors") or {}).items()
                       if ds.get("paper_stale") or (ds.get("affected") and not ds.get("covered"))]
                if bad:
                    errors.append(f"legacy v1 {name} step {s.get('step')}: unsafe doors while closed: {bad}")
    if errors:
        return 1, errors + ["RESULT: FAILED"]
    return 0, [f"LEGACY LIMITED CHECK (data_version 1, no intermediate interval verification): "
               f"{len(branches)} branch(es)", "RESULT: ok (legacy limited)"]


def check_trace(doc: Dict[str, Any], allow_legacy: bool = False) -> Tuple[int, List[str]]:
    if not isinstance(doc, dict):
        return 2, ["trace must be a JSON object"]
    version = doc.get("data_version")
    if version == 1:
        if allow_legacy:
            return _check_legacy_v1(doc)
        return 1, [
            "unsupported data_version: 1 (legacy traces lack observation_count boundaries; "
            "regenerate for full data_version 2 verification or pass --legacy for a limited check only)"
        ]
    if version != TRACE_VERSION:
        return 1, [f"unsupported data_version: {version!r} (expected {TRACE_VERSION})"]
    errors: List[str] = []
    if doc.get("scenario") != SCENARIO:
        errors.append(f"scenario: expected {SCENARIO!r}, got {doc.get('scenario')!r}")
    if doc.get("simulated") is not True:
        errors.append(f"simulated: expected True, got {doc.get('simulated')!r}")
    branches = doc.get("branches")
    if not isinstance(branches, dict) or tuple(sorted(branches)) != EXPECTED_BRANCHES:
        got = sorted(branches) if isinstance(branches, dict) else type(branches).__name__
        errors.append(f"branches: expected exactly {list(EXPECTED_BRANCHES)}, got {got}")
        return 1, errors + ["RESULT: FAILED"]
    checked: Dict[str, Optional[List[Dict[str, Any]]]] = {}
    for name in EXPECTED_BRANCHES:
        b_errs, steps = _check_branch(name, branches[name])
        errors.extend(b_errs)
        checked[name] = steps
    rf, rm = checked["reconnect_first"], checked["remove_first"]
    if rf and rm:
        if _fork_sig(rf[5]) != _fork_sig(rm[5]):
            errors.append("fork step 6: reconnect_first and remove_first diverged (including naive_closed)")
        rf_doors = rf[6].get("doors") if isinstance(rf[6].get("doors"), dict) else {}
        rm_doors = rm[6].get("doors") if isinstance(rm[6].get("doors"), dict) else {}
        rf7 = rf_doors.get(SHEET_DOOR)
        rm7 = rm_doors.get(SHEET_DOOR)
        if isinstance(rf7, dict) and isinstance(rm7, dict):
            rf_blockers = (bool(rf7.get("paper_stale")), bool(rf7.get("affected") and not rf7.get("covered")))
            rm_blockers = (bool(rm7.get("paper_stale")), bool(rm7.get("affected") and not rm7.get("covered")))
            if rf_blockers == rm_blockers:
                errors.append(f"step 7: remaining blockers at {SHEET_DOOR} must differ across branches")
    errors.extend(_check_comparison(doc.get("comparison")))
    if errors:
        return 1, errors + ["RESULT: FAILED"]
    return 0, [f"checked {len(branches)} branch(es), 10 steps each (data_version {TRACE_VERSION}): ok", "RESULT: ok"]


def main(argv: List[str]) -> int:
    args = list(argv)
    allow_legacy = False
    if "--legacy" in args:
        allow_legacy = True
        args.remove("--legacy")
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if args else 2
    path = Path(args[0])
    if not path.is_file():
        print(f"{path}: no such file")
        return 2
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"{path}: unreadable trace ({exc})")
        return 2
    code, lines = check_trace(doc, allow_legacy=allow_legacy)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
