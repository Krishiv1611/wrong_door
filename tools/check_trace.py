"""Independent checker for sanitized Wrong Door replay traces (standard library only).

    python tools/check_trace.py _pages/replay/trace.json

Re-derives expected closure, stale paper, and post-restart invalidation from ``observations`` alone
without importing anything from ``wrongdoor/`` and without trusting exported ``closed`` flags.
Verifies internal consistency of a recorded scenario; it does NOT prove authenticity, physical
paper state, or arbitrary live databases (use ``tools/audit_db.py`` for database history integrity).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


def _check_branch(name: str, branch: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    obs = branch.get("observations")
    steps = branch.get("steps")
    if not isinstance(obs, list) or not obs:
        return [f"{name}: missing observations"]
    if not isinstance(steps, list) or not steps:
        return [f"{name}: missing steps"]
    door_revs: Dict[str, int] = {}
    reported: Dict[str, Optional[int]] = {}
    sheets: Dict[str, Tuple[str, int]] = {}
    up: Set[str] = set()
    epoch = 1
    reported_epoch: Dict[str, int] = {}

    for i, ev in enumerate(obs):
        kind = ev.get("kind")
        if kind == "publish":
            for d, rev in (ev.get("door_revs") or {}).items():
                door_revs[d] = int(rev)
                reported.setdefault(d, None)
        elif kind == "receipt":
            if ev.get("counted"):
                d = ev["door"]
                reported[d] = int(ev["door_rev"])
                reported_epoch[d] = epoch
        elif kind == "issue_sheet":
            sheets[ev["sheet_id"]] = (ev["door"], int(ev["door_rev"]))
        elif kind == "sheet":
            sid = ev.get("sheet_id")
            if sid not in sheets:
                errors.append(f"{name} obs[{i}]: sheet event for unissued sheet {sid}")
                continue
            s_door, s_rev = sheets[sid]
            if ev.get("door") != s_door:
                errors.append(f"{name} obs[{i}]: wrong door {ev.get('door')} for {sid} (expected {s_door})")
                continue
            if ev.get("action") == "posted":
                up.add(sid)
            elif ev.get("action") == "removed":
                up.discard(sid)
            else:
                errors.append(f"{name} obs[{i}]: unknown sheet action {ev.get('action')}")
        elif kind == "restart":
            epoch += 1
            reported = {d: None for d in reported}
        else:
            errors.append(f"{name} obs[{i}]: unknown observation kind {kind}")

    stale = sorted(sid for sid in up if sheets[sid][1] < door_revs.get(sheets[sid][0], 1))
    affected = [d for d, rev in door_revs.items() if rev > 1]
    all_current = all(
        reported.get(d) == door_revs[d] and reported_epoch.get(d) == epoch for d in affected
    )
    derived_closed = all_current and not stale
    final_step = steps[-1]
    if final_step.get("closed") != derived_closed:
        errors.append(
            f"{name}: exported final closed={final_step.get('closed')} disagrees with derived {derived_closed} "
            f"(stale={stale}, all_current={all_current})"
        )
    # Every step claiming closed=True must have no stale paper and every affected door reporting required_rev.
    for s in steps:
        if s.get("closed"):
            doors = s.get("doors") or {}
            bad = [
                d for d, ds in doors.items()
                if ds.get("paper_stale") or (ds.get("affected") and not ds.get("covered"))
            ]
            if bad:
                errors.append(f"{name} step {s.get('step')}: claims closed=True while doors remain unsafe: {bad}")
        if s.get("key") == "restart" and s.get("closed"):
            errors.append(f"{name}: restart step cannot be closed before fresh reports arrive")
    return errors


def check_trace(doc: Dict[str, Any]) -> Tuple[int, List[str]]:
    if not isinstance(doc, dict):
        return 2, ["trace must be a JSON object"]
    if doc.get("data_version") != 1:
        return 1, [f"unsupported data_version: {doc.get('data_version')}"]
    branches = doc.get("branches")
    if not isinstance(branches, dict) or not branches:
        return 1, ["missing branches"]
    errors: List[str] = []
    for name, branch in sorted(branches.items()):
        errors.extend(_check_branch(name, branch))
    if errors:
        return 1, errors + ["RESULT: FAILED"]
    return 0, [f"checked {len(branches)} branch(es): internal consistency ok", "RESULT: ok"]


def main(argv: List[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    path = Path(argv[0])
    if not path.is_file():
        print(f"{path}: no such file")
        return 2
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"{path}: unreadable trace ({exc})")
        return 2
    code, lines = check_trace(doc)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
