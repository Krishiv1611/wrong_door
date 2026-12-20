"""Audit seeded input validation against a disposable local event and its real routes."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter
from contextlib import closing
from dataclasses import replace
from http import HTTPStatus
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wrongdoor import formats, publish, repair  # noqa: E402
from wrongdoor.drillscript import R01_BODY  # noqa: E402
from wrongdoor.fixtures import load_sample  # noqa: E402
from wrongdoor.schedule import closures_from_list  # noqa: E402
from wrongdoor.store import Store  # noqa: E402
from wrongdoor.verify import git_state  # noqa: E402
from wrongdoor.web import ROUTES, App  # noqa: E402


class Trial(NamedTuple):
    surface: str
    raw: bytes
    expected: str
    outcome: str
    reason: str


class Corpus:
    def __init__(self, store, seed):
        self.rng = random.Random(seed)
        self.sample, self.now = load_sample()
        self.store = store
        self.event = store.create_event("teaching", self.sample, self.now)
        self.app = App(store, False)
        self.app.set_port(8000)
        self.routes = list(ROUTES)
        self.rng.shuffle(self.routes)
        self.http_index = 0
        self.current_input = b""
        self.closures = closures_from_list(R01_BODY["closures"])
        self.valid_plan = repair.repair(self.sample, self.closures, self.now).moves

    def title(self):
        return self.rng.choice(("Conference notes", "Café talk", "Rooms & updates", "Long session " + "x" * 90))

    def parser(self, surface):
        valid = self.rng.randrange(3) == 0
        title = self.title()
        begin = "10:30" if valid else self.rng.choice(("25:00", "10:93", "bad time"))
        if surface == "csv":
            raw = ("date,start,end,room,title,track,id,seats_needed\n"
                   f"2025-02-01,{begin},11:00,UD2.120,{title},Tools,corp-01,40\n").encode()
            self.current_input = raw
            result = formats.parse_csv(raw, None, self.now.utcoffset())
        else:
            from xml.sax.saxutils import escape

            raw = ("<schedule><day date='2025-02-01'><room name='UD2.120'><event guid='corp-01'>"
                   f"<date>2025-02-01T{begin}:00+01:00</date><start>{begin}</start>"
                   f"<duration>00:30</duration><room>UD2.120</room><title>{escape(title)}</title>"
                   "</event></room></day></schedule>").encode()
            self.current_input = raw
            result = formats.parse_frab(raw)
        if result.errors:
            outcome, reason = "refused", result.errors[0].message
        else:
            outcome, reason = "accepted", f"{result.summary.imported} rows imported"
        return Trial(surface, raw, "accepted" if valid else "refused", outcome, reason)

    def reimport(self, index):
        valid = self.rng.randrange(3) == 0
        update = dict(self.sample.sessions)
        first = sorted(update)[0]
        update[first] = replace(update[first], title=f"{self.title()} {index}")
        raw = b"<"
        if valid:
            raw = formats.export_frab(replace(self.sample, sessions=update), {"title": "Seeded validation"})
        self.current_input = raw
        before = self.store.head(self.event)
        try:
            preview, _ = publish.preview_reimport(self.store, self.event, raw, "frab", self.now)
            result = publish.publish(self.store, self.event, preview.id, f"reimport-{index}", f"reimport-{index}",
                                     "script:validation", self.now, ack_diff_hash=preview.diff_hash)
            outcome = "accepted" if result.kind in ("ok", "unchanged") else "refused"
            reason = result.reason or result.kind
        except ValueError as exc:
            outcome, reason = "refused", str(exc)
        after = self.store.head(self.event)
        if set(after.snapshot.sessions) != set(before.snapshot.sessions) or (
            outcome == "refused" and after.number != before.number
        ):
            outcome, reason = "crashed", "Re-import changed identities or published a refused draft."
        return Trial("reimport", raw, "accepted" if valid else "refused", outcome, reason)

    def http(self):
        route = self.routes[self.http_index % len(self.routes)]
        self.http_index += 1
        path = re.sub(r"\{[^}]+\}", "sample", route.pattern)
        body = b"" if route.method == "GET" else self.rng.choice((b"{", b"[]", b"null", b'"incomplete"'))
        raw = f"{route.method} {path}\n".encode() + body
        self.current_input = raw
        response = self.app.dispatch(route.method, path, {"Host": "127.0.0.1:8000",
                                     "Content-Type": "application/json"}, body, "127.0.0.1")
        if response.status >= 500:
            return Trial("http", raw, "handled", "crashed", f"HTTP {response.status} {route.pattern}")
        if response.status >= 400:
            outcome = "refused"
            reason = HTTPStatus(response.status).phrase
            if response.content_type.startswith("application/json"):
                reason = json.loads(response.body).get("error") or reason
        else:
            outcome, reason = "accepted", f"HTTP {response.status}"
        expected = "accepted" if route.pattern == "/api/health" else (
            "refused" if route.auth != "public" or route.method != "GET" else "handled"
        )
        return Trial("http", raw, expected, outcome, str(reason))

    def own_plan(self):
        valid = self.rng.randrange(3) == 0
        moves = self.valid_plan
        if not valid:
            broken = list(moves)
            index = self.rng.randrange(len(broken))
            broken[index] = replace(broken[index], to_room="nonexistent room")
            moves = tuple(broken)
        raw = json.dumps([m.__dict__ for m in moves], sort_keys=True).encode()
        self.current_input = raw
        judgment = repair.evaluate_manual_plan(self.sample, self.closures, self.now, moves)
        outcome = "refused" if judgment.status == "invalid" else "accepted"
        reason = judgment.violations[0] if judgment.violations else judgment.status
        return Trial("own_plan", raw, "accepted" if valid else "refused", outcome, reason)


def run(seed, n):
    cases = []
    with closing(Store.open(Path(":memory:"), durable=False, reuse_connection=True)) as store:
        corpus = Corpus(store, seed)
        operations = {
            "csv": lambda _: corpus.parser("csv"), "xml": lambda _: corpus.parser("xml"),
            "reimport": corpus.reimport, "http": lambda _: corpus.http(), "own_plan": lambda _: corpus.own_plan(),
        }
        order = list(operations)
        for index in range(n):
            if index % len(order) == 0:
                corpus.rng.shuffle(order)
            surface = order[index % len(order)]
            corpus.current_input = f"{seed}:{index}:{surface}".encode()
            try:
                case = operations[surface](index)
            except Exception as exc:
                case = Trial(surface, corpus.current_input, "handled", "crashed", repr(exc))
            agrees = (case.outcome == case.expected or case.expected == "handled" and case.outcome != "crashed")
            cases.append({"surface": case.surface, "input_hash": hashlib.sha256(case.raw).hexdigest(),
                          "outcome": case.outcome, "expected": case.expected, "reason": case.reason,
                          "agrees": bool(agrees and case.reason)})
    counts = Counter({"accepted": 0, "refused": 0, "crashed": 0})
    counts.update(case["outcome"] for case in cases)
    disagreements = sum(not case["agrees"] for case in cases)
    return {"seed": seed, "n": n, "counts": dict(counts), "disagreements": disagreements,
            "ok": not disagreements, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--n", type=int, default=4000)
    parser.add_argument("--out", type=Path, help="Write the case record from a clean checkout.")
    args = parser.parse_args()
    if args.n <= 0:
        parser.error("--n must be positive")
    before = git_state()
    if args.out and (before.commit is None or before.dirty is not False):
        parser.error("Corpus evidence needs a clean checkout.")
    report = run(args.seed, args.n)
    if args.out and before != git_state():
        parser.error("Checkout changed during the corpus run.")
    report.update(commit=before.commit, dirty=before.dirty, simulated=True)
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{args.n} cases, {report['counts']}, {report['disagreements']} disagreements")
    for case in [case for case in report["cases"] if not case["agrees"]][:5]:
        print(case)
    return int(not report["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
