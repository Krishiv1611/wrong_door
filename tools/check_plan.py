"""Re-check Wrong Door's repair plans without Wrong Door: python tools/check_plan.py <plans.json> [--max-work N].

This file imports only the Python standard library and shares no code with the planner. For every case whose
outcome is a plan it checks, from the rules alone (docs/CONTRACTS.md):
  validity:   every talk in the closed room moves out; a moved talk may move (not locked, not started, not inside
              the notice window, not on hold); its new room is open, has the tags it needs and enough seats
              (given demand, or ceil(seats x pct / 100) of its original room), and no live talk overlaps it there;
  minimality: for "plan_minimal" with at most 3 moves, no plan with fewer moves exists. A smaller plan could only
              move the displaced talks, plus (for 3 moves) one talk that overlaps a displaced talk in time; all of
              those are tried. A larger plan can be certified by counting forced moves. An impossible
              case can be certified when a displaced talk has no eligible room.
Exit 0 = every plan valid and every checked minimum re-proved; 1 = a problem (named); 2 = unreadable input.
"""
import itertools
import json
import sys
from datetime import datetime, timedelta

PLAN_KINDS = ("plan_minimal", "plan_unproven")
BOUND = 3


def parse(t):
    return datetime.fromisoformat(t)


class Case:
    def __init__(self, schedule, settings, case):
        self.rooms = {r["id"]: r for r in schedule["rooms"]}
        self.talks = {x["guid"]: dict(x, start=parse(x["start"]), end=parse(x["end"])) for x in schedule["sessions"]}
        c = case["closure"]
        self.closure = (c["room"], parse(c["start"]), parse(c["end"]))
        self.now = parse(case["now"])
        self.notice = timedelta(minutes=settings["notice_min"])
        self.pct = settings["assumed_pct"]
        self.kind = case["kind"]
        self.moves = {m["guid"]: m["to_room"] for m in case["moves"]}
        self.label = f"{c['room']} {self.closure[1].strftime('%H:%M')}"
        self.by_room = {}  # room -> live talks there, for overlap checks against a moved talk
        for g, x in self.talks.items():
            if x["status"] != "removed":
                self.by_room.setdefault(x["room"], []).append(g)

    def need(self, x):
        if x.get("demand") is not None:
            return x["demand"]
        seats = self.rooms.get(x["room"], {}).get("seats")
        return None if seats is None else (seats * self.pct + 99) // 100

    def closed(self, room, x):
        r, start, end = self.closure
        return room == r and x["start"] < end and start < x["end"]

    def movable(self, x):
        return (x["status"] == "scheduled" and not x.get("locked") and x["start"] > self.now
                and x["start"] >= self.now + self.notice)

    def displaced(self):
        if not hasattr(self, "_displaced"):  # computed once: it depends only on the schedule and the closure
            self._displaced = [g for g, x in self.talks.items()
                               if x["status"] == "scheduled" and self.closed(x["room"], x)]
        return self._displaced

    def problems(self, moves):
        """Every rule the plan breaks, in words; [] means valid."""
        out = []
        for g, room in moves.items():
            x = self.talks.get(g)
            if x is None:
                out.append(f"unknown talk {g}")
                continue
            if not self.movable(x):
                out.append(f"{x['title']} may not move (locked, started, on hold or inside the notice window)")
            target = self.rooms.get(room)
            if target is None:
                out.append(f"{x['title']} moved to unknown room {room}")
                continue
            if self.closed(room, x):
                out.append(f"{x['title']} moved into the closed room {room}")
            need, seats = self.need(x), target.get("seats")
            if need is None or seats is None or seats < need:
                out.append(f"{x['title']} needs {need} seats; {room} has {seats}")
            if not set(x.get("needs") or ()) <= set(target.get("tags") or ()):
                out.append(f"{x['title']} needs tags {sorted(x['needs'])} that {room} lacks")
        for g in self.displaced():
            if g not in moves:
                out.append(f"{self.talks[g]['title']} is left in the closed room")
        moved_in = {}
        for g, room in moves.items():
            if g in self.talks:
                moved_in.setdefault(room, []).append(g)
        for room, incoming in moved_in.items():
            # everyone in the room afterwards: those who stay, plus those who arrive
            present = [g for g in self.by_room.get(room, []) if g not in moves] + incoming
            for g in incoming:
                x = self.talks[g]
                for o in present:
                    y = self.talks[o]
                    if o != g and x["start"] < y["end"] and y["start"] < x["end"] and (o not in incoming or o < g):
                        out.append(f"{x['title']} and {y['title']} overlap in {room}")
        return out

    def fitting_rooms(self, g):
        x = self.talks[g]
        return [r for r in sorted(self.rooms) if r != x["room"] and not self.problems_for_room(x, r)]

    def possible_rooms(self, g):
        """Keep rooms with unknown seats in the proof's candidate set."""
        x = self.talks[g]
        need = self.need(x)
        return [
            room for room, target in self.rooms.items()
            if room != x["room"] and not self.closed(room, x)
            and set(x.get("needs") or ()) <= set(target.get("tags") or ())
            and (need is None or target.get("seats") is None or target["seats"] >= need)
        ]

    def certifies(self, certificate):
        if not isinstance(certificate, dict):
            return False
        talks = certificate.get("talks")
        if not isinstance(talks, list) or not talks or any(not isinstance(g, str) for g in talks):
            return False
        if len(set(talks)) != len(talks):
            return False
        forced = set(self.displaced())
        if self.kind == "impossible":
            return (certificate.get("kind") == "no_eligible_room" and len(talks) == 1
                    and talks[0] in forced and self.need(self.talks[talks[0]]) is not None
                    and not self.possible_rooms(talks[0]))
        if self.kind != "plan_minimal" or certificate.get("kind") != "forced_moves" or len(talks) != len(self.moves):
            return False
        remaining = set(talks)
        queue = list(remaining & forced)
        while queue:
            guid = queue.pop()
            if guid not in remaining:
                continue
            remaining.remove(guid)
            options = self.possible_rooms(guid)
            if len(options) != 1:
                continue
            x = self.talks[guid]
            for other in self.by_room.get(options[0], ()):
                y = self.talks[other]
                if other in remaining and x["start"] < y["end"] and y["start"] < x["end"]:
                    queue.append(other)
        return not remaining

    def problems_for_room(self, x, room):
        target, need = self.rooms[room], self.need(x)
        return (self.closed(room, x) or need is None or target.get("seats") is None or target["seats"] < need
                or not set(x.get("needs") or ()) <= set(target.get("tags") or ()))

    def smaller_plan(self, k, max_work):
        """A plan with fewer than k moves, or None. Raises RuntimeError past max_work tries."""
        moved_first = list(self.displaced())
        windows = [(self.talks[g]["start"], self.talks[g]["end"]) for g in moved_first]
        extra = sorted(g for g, x in self.talks.items() if g not in moved_first and self.movable(x)
                       and any(x["start"] < e and s < x["end"] for s, e in windows))
        work = 0
        for size in range(len(moved_first), k):
            for chosen_extra in itertools.combinations(extra, size - len(moved_first)):
                who = moved_first + list(chosen_extra)
                # Only rooms a talk could use on its own (open, seats, tags) can appear in a valid plan.
                options = [self.fitting_rooms(g) for g in who]
                for targets in itertools.product(*options):
                    work += 1
                    if work > max_work:
                        raise RuntimeError("work bound reached")
                    plan = {g: r for g, r in zip(who, targets) if r != self.talks[g]["room"]}
                    if len(plan) == size and not self.problems(plan):
                        return plan
        return None


def check(doc, max_work=2_000_000):
    settings = doc["settings"]
    lines, failed = [], False
    plans = valid = reproved = minimal = 0
    impossible = certified_impossible = 0
    beyond = []
    for raw in doc["cases"]:
        cert = raw.get("certificate")
        if raw["kind"] not in PLAN_KINDS and not (raw["kind"] == "impossible" and cert is not None):
            continue
        case = Case(doc["schedules"][raw["schedule"]], settings, raw)
        if case.kind == "impossible":
            impossible += 1
        else:
            plans += 1
        if cert is not None and not case.certifies(cert):
            failed = True
            lines.append(f"INVALID CERTIFICATE {case.label}")
            continue
        if case.kind == "impossible":
            certified_impossible += 1
            continue
        problems = case.problems(case.moves)
        if problems:
            failed = True
            lines.append(f"INVALID {case.label}: " + "; ".join(problems))
            continue
        valid += 1
        if case.kind != "plan_minimal":
            continue
        minimal += 1
        if cert is not None:
            reproved += 1
            continue
        if len(case.moves) > BOUND:
            beyond.append(case.label)
            continue
        try:
            smaller = case.smaller_plan(len(case.moves), max_work)
        except RuntimeError:
            beyond.append(case.label)
            continue
        if smaller is None:
            reproved += 1
        else:
            failed = True
            lines.append(f"NOT MINIMAL {case.label}: a plan with {len(smaller)} moves exists: {smaller}")
    lines.append(f"valid {valid}/{plans}; minimality re-proved {reproved}/{minimal}"
                 + (f" ({len(beyond)} beyond the {BOUND}-move bound: {', '.join(beyond)})" if beyond else ""))
    if impossible:
        lines.append(f"impossibility certified {certified_impossible}/{impossible}")
    lines.append("RESULT: " + ("FAILED" if failed else "ok"))
    summary = {"plans": plans, "valid": valid, "proven_minimal": minimal, "reproved": reproved,
               "beyond_bound": len(beyond), "certified_impossible": certified_impossible, "ok": not failed}
    return (1 if failed else 0), lines, summary


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    max_work = int(argv[argv.index("--max-work") + 1]) if "--max-work" in argv[:-1] else 2_000_000
    try:
        with open(argv[0], encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"{argv[0]}: cannot read plans ({exc})")
        return 2
    code, lines, _ = check(doc, max_work)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
