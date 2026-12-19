"""Held-out incident cases: written by people who did not write the code, sealed by hash, then run (plan P2.4).

A case is a JSON file in heldout/cases/ (format in heldout/README.md). heldout/SEALED.md lists each case's
SHA-256, file, author and date, committed *before* the case is first run. A case whose file no longer matches
its sealed hash, or that is not sealed at all, is refused rather than run, so nobody can adjust a case to the code.
Run with: python -m wrongdoor heldout [folder]
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from wrongdoor import delivery, publish, views
from wrongdoor.model import Closure


@dataclass
class CaseResult:
    name: str
    author: str
    passed: bool
    failures: List[str] = field(default_factory=list)


@dataclass
class HeldoutReport:
    results: List[CaseResult]

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.passed)


class CaseError(Exception):
    pass


def seal_hash(path: Path) -> str:
    """SHA-256 of the case with line endings normalised, so a case sealed on Windows matches a Linux clone."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _sealed(folder: Path) -> Dict[str, str]:
    """cases/<file> -> sealed SHA-256, from SEALED.md lines '<sha256>  cases/<file>  <author>  <date>'."""
    seals: Dict[str, str] = {}
    path = folder / "SEALED.md"
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and len(parts[0]) == 64 and parts[1].startswith("cases/"):
                seals[parts[1][len("cases/"):]] = parts[0]
    return seals


class _Run:
    """One case against a fresh, private database."""

    def __init__(self, case: Dict[str, Any], data_dir: Path):
        from wrongdoor.fixtures import load_sample
        from wrongdoor.schedule import schedule_from_dict
        from wrongdoor.store import Store

        self.path = data_dir / "wd.db"
        self.store = Store.open(self.path, durable=False)
        self.now = datetime.fromisoformat(_need(case, "now", 0))
        if self.now.tzinfo is None:
            raise CaseError("now must include a UTC offset")
        raw = _need(case, "schedule", 0)
        schedule = load_sample()[0] if raw == "sample" else schedule_from_dict(raw)
        self.ev = self.store.create_event("simulated-incident", schedule, self.now, name=case.get("title", "case"))
        self.bindings: Dict[str, str] = {}
        self.tickets: Dict[str, List[Any]] = {}
        self.mono = 1000.0

    def revs(self):
        return self.store.revisions(self.ev)

    def step(self, n: int, s: Dict[str, Any]) -> None:
        self.mono += 1.0
        action = s.get("do")
        handler = getattr(self, f"_do_{action}", None) if action else self._expect
        if handler is None:
            raise CaseError(f"step {n}: unknown action {action!r}")
        handler(n, s)

    def _do_pair(self, n, s):
        for door in _need(s, "doors", n):
            self.bindings[door] = delivery.bind_door(self.store, self.ev, door)[0]

    def _do_close(self, n, s):
        c = Closure(_need(s, "room", n), datetime.fromisoformat(_need(s, "start", n)),
                    datetime.fromisoformat(_need(s, "end", n)))
        p = publish.preview_closure(self.store, self.ev, [c], s.get("demands") or {}, self.now,
                                    reopen=s.get("reopen") or [])
        want = s.get("expect") or {}
        if "kind" in want and p.outcome.kind != want["kind"]:
            raise CaseError(f"step {n}: expected outcome {want['kind']}, got {p.outcome.kind}")
        if "moves" in want and len(p.outcome.moves) != want["moves"]:
            raise CaseError(f"step {n}: expected {want['moves']} moves, got {len(p.outcome.moves)}")
        if s.get("publish"):
            res = publish.publish(self.store, self.ev, p.id, f"case-{n}", f"case-{n}", "case", self.now)
            if res.kind != "ok":
                raise CaseError(f"step {n}: publish was {res.kind}: {res.reason}")

    def _do_report(self, n, s):
        for door in _need(s, "doors", n):
            if door not in self.bindings:
                raise CaseError(f"step {n}: {door} has no paired screen (use a pair step first)")
            card = views.door_card(self.revs(), door, 1, self.store.event_time(self.ev).date())
            issued = delivery.issue_card(self.store, self.ev, door, self.bindings[door], card,
                                         views.card_fingerprint(card), self.mono)
            delivery.accept_receipt(self.store, self.ev, door, {
                "binding": self.bindings[door], "epoch": issued.epoch, "serve_seq": issued.serve_seq,
                "door_rev": issued.door_rev, "fingerprint": issued.fingerprint}, self.mono + 0.1)

    def _do_print(self, n, s):
        door = _need(s, "door", n)
        ticket = delivery.create_sheet(self.store, self.ev, door, views.door_rev(self.revs(), door, 1), self.mono)
        self.tickets.setdefault(door, []).append(ticket)

    def _do_sheet(self, n, s):
        door, action = _need(s, "door", n), _need(s, "action", n)
        printed = self.tickets.get(door)
        if not printed:
            raise CaseError(f"step {n}: no sheet has been printed for {door}")
        ticket = printed[0] if s.get("which") == "first" else printed[-1]
        ver = delivery.sheet_versions(self.store, self.ev).get(ticket.sheet_id, 0)
        verdict = delivery.record_sheet_event(self.store, self.ev, ticket.sheet_id, action, "case",
                                              f"case-{n}", s.get("code", ticket.check_code), expected_version=ver)
        if verdict not in ("recorded", "duplicate") and not s.get("expect_rejected"):
            raise CaseError(f"step {n}: sheet {action} was {verdict}")

    def _do_screen_off(self, n, s):
        delivery.confirm_screen_off(self.store, self.ev, _need(s, "door", n), "case")

    def _do_restart(self, n, s):
        from wrongdoor.store import Store
        delivery.reset_epoch()
        self.store = Store.open(self.path, durable=False)

    def _do_advance(self, n, s):
        self.store.advance_replay(self.ev, int(_need(s, "minutes", n)))
        self.now = self.store.event_time(self.ev)

    def _do_hold(self, n, s):
        res = publish.hold(self.store, self.ev, _need(s, "talk", n), "case", f"case-{n}", self.now)
        if res.kind != "ok":
            raise CaseError(f"step {n}: hold was {res.kind}: {res.reason}")

    def _expect(self, n, s):
        want = _need(s, "expect", n)
        state = delivery.incident_state(self.store, self.ev, self.mono + 0.5)
        if "closed" in want and state.closed != want["closed"]:
            raise CaseError(f"step {n}: expected closed={want['closed']}, got {state.closed} "
                            f"(open because: {'; '.join(state.actions) or 'a door is not covered'})")
        day = self.store.event_time(self.ev).date()
        for door, checks in (want.get("door") or {}).items():
            ds = state.doors.get(door)
            if ds is None:
                raise CaseError(f"step {n}: unknown door {door}")
            text = " | ".join(t for _, t in views.card_lines(views.door_card(self.revs(), door, 1, day), day))
            for key, value in checks.items():
                got = {"covered": ds.covered, "paper": ds.paper.kind, "screen": ds.screen.kind}.get(key)
                if key == "lines_contain":
                    missing = [v for v in value if v not in text]
                    if missing:
                        raise CaseError(f"step {n}: {door} does not show {missing} (it shows: {text})")
                elif key == "lines_not_contain":
                    present = [v for v in value if v in text]
                    if present:
                        raise CaseError(f"step {n}: {door} still shows {present}")
                elif got is None:
                    raise CaseError(f"step {n}: unknown check {key!r} for {door}")
                elif got != value:
                    raise CaseError(f"step {n}: {door} {key} expected {value!r}, got {got!r}")


def _need(d: Dict[str, Any], key: str, n: int) -> Any:
    if key not in d:
        raise CaseError(f"step {n}: missing {key!r}" if n else f"case: missing {key!r}")
    return d[key]


def run_case(path: Path) -> CaseResult:
    try:
        case = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return CaseResult(path.name, "?", False, [f"cannot read the case: {exc}"])
    author = str(case.get("author", "?"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        try:
            run = _Run(case, Path(tmp))
            for n, s in enumerate(_need(case, "steps", 0), start=1):
                run.step(n, s)
        except CaseError as exc:
            return CaseResult(path.name, author, False, [str(exc)])
        except (KeyError, ValueError, TypeError) as exc:
            return CaseResult(path.name, author, False, [f"the case could not be run: {exc!r}"])
    return CaseResult(path.name, author, True)


def run_folder(folder: Path) -> HeldoutReport:
    """Run every sealed case under folder/cases; refuse unsealed or changed files."""
    seals = _sealed(folder)
    results = []
    for path in sorted((folder / "cases").glob("*.json")):
        digest = seal_hash(path)
        if path.name not in seals:
            results.append(CaseResult(path.name, "?", False, [f"{path.name} is not in SEALED.md: seal it first"]))
        elif seals[path.name] != digest:
            results.append(CaseResult(path.name, "?", False,
                                      [f"{path.name} does not match its sealed hash: it changed after sealing"]))
        else:
            results.append(run_case(path))
    return HeldoutReport(results)


def main(folder: Optional[str]) -> int:
    where = Path(folder or "heldout")
    report = run_folder(where)
    for r in report.results:
        print(f"{'PASS' if r.passed else 'FAIL'}  {r.name}  ({r.author})")
        for f in r.failures:
            print(f"      {f}")
    print(f"{report.passed}/{len(report.results)} held-out cases passed")
    return 0 if report.results and report.passed == len(report.results) else 1


