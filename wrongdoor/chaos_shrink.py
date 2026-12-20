"""Minimize a deterministic old-sheet chaos trace using real loopback servers."""
from __future__ import annotations

import io
import json
import sys
import tempfile
from pathlib import Path

from wrongdoor import chaos, drillscript

SCENARIO = "old-sheet-current"
FAILURE = "previous-day paper missing from stale sheets"
CORRECT = "previous-day paper still marked stale"
MAX_TRIES = 200
OLD_SHEET_TRACE = [
    {"do": "report doors"}, {"do": "print sheet"}, {"do": "post old sheet"}, {"do": "kill"},
    {"do": "advance day"}, {"do": "report doors"}, {"do": "check stale paper"},
]


def replay(seed, slug, actions):
    old_command = drillscript.SERVER_CMD
    if slug:
        catalogue = Path(__file__).resolve().parents[1] / "tools" / "sabotage_catalogue.py"
        drillscript.SERVER_CMD = [sys.executable, str(catalogue), "serve", slug]
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            run = chaos._Run(seed, 0, Path(tmp), io.StringIO())
            try:
                return replay_steps(run, actions)
            finally:
                run.srv.stop()
    finally:
        drillscript.SERVER_CMD = old_command


def replay_steps(run, actions):
    printed_day = None
    for action in actions:
        name = action["do"]
        if name == "report doors":
            for door in sorted(run.doors):
                run.door_reports(door)
        elif name == "print sheet":
            run.issue_sheet()
            state = run.state()
            if not state or not run.sheets:
                return None
            printed_day = state["event_day"]
        elif name == "post old sheet":
            if not run.sheets:
                return None
            run.volunteer(run.sheets[-1], "posted")
        elif name == "kill":
            run.kill()
            run.srv.proc.wait(timeout=10)
            run.restart_if_dead()
        elif name == "advance day":
            status, _ = run.call("POST", f"/api/events/{run.ev}/clock", {"advance_minutes": 1440}, operator=True)
            if status != 200:
                return None
        elif name == "check stale paper":
            state = run.state()
            if not state or not run.sheets or state["event_day"] == printed_day:
                return None
            sheet = run.sheets[-1]
            paper = next(d["paper"] for d in state["doors"] if d["door"] == sheet["door"])
            if sheet["sheet_id"] in paper["posted"]:
                return CORRECT if sheet["sheet_id"] in paper["stale"] else FAILURE
        else:
            raise ValueError(f"Unknown shrink action: {name}")
    return None


def shrink_trace(seed, slug, actions):
    if slug != SCENARIO:
        raise ValueError(f"Shrink has a recorded reproduction for {SCENARIO}.")
    if replay(seed, None, actions) != CORRECT or replay(seed, slug, actions) != FAILURE:
        raise ValueError("The original trace must pass normally and reproduce the named failure with the fault.")
    reduced = list(actions)
    attempts = 0
    index = 0
    while index < len(reduced) and attempts < MAX_TRIES:
        candidate = reduced[:index] + reduced[index + 1:]
        attempts += 1
        if replay(seed, slug, candidate) == FAILURE:
            reduced = candidate
            index = 0
        else:
            index += 1
    if replay(seed, None, reduced) != CORRECT:
        raise ValueError("The reduced trace no longer passes with the normal rule.")
    return reduced


def main(seed, unsafe):
    try:
        reduced = chaos.shrink(seed, unsafe, OLD_SHEET_TRACE)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    path = Path(f"chaos-{seed}-{SCENARIO}.json")
    path.write_text(json.dumps({"seed": seed, "slug": SCENARIO, "failure": FAILURE, "actions": reduced}, indent=2)
                    + "\n", encoding="utf-8")
    print(f"CAUGHT: {FAILURE}. Retained {len(reduced)} of {len(OLD_SHEET_TRACE)} actions in {path}.")
    for action in reduced:
        print(f"  {action['do']}")
    return 3
