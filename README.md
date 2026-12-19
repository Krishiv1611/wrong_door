# Wrong Door · Endurance

**Code Olympics Winter 2026 · Endurance lane · a team of four**

> **The sign remembers which wrong room you were told to visit.**

When a conference loses a room or reshuffles talks, people holding yesterday's schedule walk to the wrong door. Wrong Door is an offline desk on one laptop that repairs the schedule with the **fewest moves**, publishes it to every door as **one update**, makes each door tell old-schedule holders **where and when** their talk went, and keeps the incident **open until every screen has caught up and every outdated paper sign is down**.

![Door UD2.218A at update 3: the room is unavailable, and both earlier audiences are sent on](docs/img/door-b-update-3.png)

## Start here

Python **3.10+**, nothing to install, works offline after cloning.

```
git clone https://github.com/Krishiv1611/wrong_door && cd wrong_door
python -m wrongdoor                       # prints the desk link; open it
```

In a second terminal (leaving the desk running is fine):

```
python -m wrongdoor verify                # the scorecard (~90 s); it lists what it does not cover
python -m unittest discover -s tests -v   # the test suite (~1-2 min)
```

| On screen | Real or simulated |
|---|---|
| Talks, rooms, times and seat counts | **Real**: FOSDEM 2025 (CC BY 2.0 BE) |
| The lost room and the seats each talk needs | **Simulated** |
| The four door signs on the desk | Real browser clients on this computer, labelled |
| The clock | A replay clock you advance by hand |
| The "FOSDEM 2025 history" event | **Real**: FOSDEM's 30 Jan schedule, then its final one |

**Try to break it**

| Do this | What happens |
|---|---|
| Advance the clock 7 minutes, then publish the 10:20 preview | Refused: *The state of Go now starts in 3 minutes. Re-preview.* |
| Report the old sheet taken down with a wrong code | Refused: *That code doesn't match S-UD2.218A-2-01…* The incident stays open |
| Re-pair door UD2.218A, then use its old link | The old link gets nothing; the old sign says it may be out of date |
| Ask for 364 seats for "The state of Go" | *Impossible (proven)*: no open room has 364 seats. Nothing is published |
| Stop the server with the desk open | Within 5 s: *Lost contact with Wrong Door*, with the restart command |

---

## The two-minute drill

The desk opens with a **guided drill**. Every check it shows is computed from real state, and it never clicks anything for you:

1. **Lose a room…** UD2.120, 10:30–11:00 → **Preview the fix**: three moves, *fewest moves (proven)*.
2. **Pause** door UD2.218A on the wall, then **Publish this change**. Three doors report update 2; UD2.218A does not.
3. **Print sheet** for UD2.218A. Note the ID and the 4-letter code under it.
4. **Lose a room…** UD2.218A, tick *reopen UD2.120*: one update does both.
5. **Open volunteer view** → report the sheet *put up* with its code. The desk turns it amber: **old sheet still up**.
6. **Resume** UD2.218A. It shows both directions at once, but the incident is not done.
7. Report the sheet *taken down* → **All doors done**.

![The desk mid-incident: one screen behind, an old sheet still up](docs/img/desk-mid-incident.png)

## Use it at your own event

1. **Use my schedule…** — upload pretalx's `schedule.xml`, or the CSV template (download it from the desk) exported from any spreadsheet; for a CSV, give the event's UTC offset (e.g. `+01:00`). The import summary accounts for every row and says which offset it used.
2. **Rooms and settings…** — enter seats and the notice window.
3. **Print all doors** at the start of each day and put each sheet up. A sheet is for one day; the desk flags yesterday's as old.
4. **Pair a phone…** for each door (start with `python -m wrongdoor --lan`). Read [SETUP_AT_A_VENUE](docs/SETUP_AT_A_VENUE.md) first: venue Wi-Fi often blocks phones from reaching the laptop.
5. Make changes with **Make a change…**, or keep editing in pretalx and use **Load a newer version…** (talks you cancelled or added at the desk stay that way). Preview, then publish.
6. A talk about to start is never moved automatically. The preview asks you: **Put on hold** (every sign says "on hold · check the desk" until you **Release** it), or move it anyway with a reason that goes into the history.
7. When a screen dies: mark it **covered/off** and post its sheet.
8. **Publish for your website** writes plain HTML pages you can upload, for people not on the venue network.

## How it works

```
 schedule.xml / CSV ──► store (SQLite, immutable updates, hash-chained history)
                              │
 desk ── preview ──► planner ─┤ publish: one transaction, idempotent, crash-safe
                              ▼
                     views: one card per door ──► door signs ── receipts ──► delivery
                     (the old-ticket rule)          paper sheets ── volunteers ──┘
                                                         │
                                       incident closed only when derived from the facts
```

- **Planner** (`repair.py`) — iterative deepening over the number of moved talks. If any valid repair moves the talks in set M, the search at budget |M| finds one with at most |M| moves, so the first budget that succeeds is the minimum. That, and nothing more, is claimed. Running, locked and soon-starting talks are never moved automatically: the desk asks a person.
- **Old-ticket rule** (`views.py`) — each door shows the current state of every talk it ever hosted whose room or time changed, directly, never as a chain of redirects.
- **Receipts** (`delivery.py`) — a screen is up to date only if its current pairing, in this server process, reports the exact card it was issued, within 10 seconds. Late or out-of-order reports never count.
- **Paper and closure** (`delivery.py`) — every sheet has an ID and a check code; a sheet for an older update of its door is stale. The incident closes only when every affected door is covered and no stale sheet is up.
- **Publishing** (`publish.py`) — a preview is bound to the update and inputs it was made from. Publish checks the request key, then that nothing changed, then that every moved talk may still move, then writes one transaction.

**Start reading here:** `wrongdoor/schedule.py` → `repair.py` → `views.py` → `delivery.py` → `publish.py`, then `tests/test_casebook.py`. The HTTP API is in [docs/API.md](docs/API.md), generated from the route table.

<details><summary>Project map</summary>

```
wrongdoor/
  schedule.py   rules of a valid schedule, intervals, diff
  repair.py     the planner and its outcomes
  views.py      door cards, the old-ticket rule, attendee pages, report, static site
  delivery.py   pairings, receipts, screens, sheets, check codes, incident closure, pairing codes
  publish.py    preview, publish, hold, manual changes, re-import, rooms and settings
  store.py      SQLite storage, history chain, invariants
  web.py        the HTTP server and its single route table
  verify.py     the scorecard
  formats/      schedule.xml and the CSV template
  history.py, benchmark.py, sweep.py   FOSDEM's real history and the evidence runs
  static/, templates/                  the desk, signs, volunteer and attendee pages
tests/          one test file per module, plus the casebook, sequences, drills and browser tests
tools/          data preparation, the soak harness, the API doc generator
```
</details>

## Testing

| Command | What it runs |
|---|---|
| `python -m unittest discover -s tests -v` | Everything below except the browser tests, at default sizes |
| `python -m wrongdoor verify` | The scorecard by section, with what it does not cover |
| `python -m wrongdoor verify --full` | Adds 1,000 random sequences, 50 random crashes, 10,000 fuzz requests, E17 ×20, the 60 s load check and all 455 closures |
| `WRONGDOOR_E2E=1 python -m unittest discover -s tests/e2e -t . -v` | The browser tests (Playwright; `pip install -r requirements-dev.txt` and `python -m playwright install chromium`) |

## Claims and evidence

Every number here is read from a file written by `python -m wrongdoor verify --record` on a clean tree, and `tests/test_claims.py` fails if any of them drifts. Each file names the commit it was recorded on. Times are "on this laptop".

| Claim | Result | Evidence | Command |
|---|---|---|---|
| The old-ticket benchmark: FOSDEM's real 30 Jan → final changes, Wrong Door's door sign | <!-- claim:benchmark#details.counts.wrong_door.correct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> answered correctly, <!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> at the door itself | `evidence/benchmark.json` | `verify --full --record` |
| Same tickets, matching the final timetable by session ID | <!-- claim:benchmark#details.counts.timetable_by_id.correct -->46<!-- /claim --> correct, <!-- claim:benchmark#details.counts.timetable_by_id.missing -->18<!-- /claim --> missing (every removed talk) | `evidence/benchmark.json` | `verify --full --record` |
| Same tickets, searching the final timetable by exact old title | <!-- claim:benchmark#details.counts.title_exact.correct --><!-- /claim --> correct, <!-- claim:benchmark#details.counts.title_exact.missing --><!-- /claim --> missing, <!-- claim:benchmark#details.counts.title_exact.ambiguous --><!-- /claim --> ambiguous | `evidence/benchmark.json` | `verify --full --record` |
| Same tickets, a now-and-next door sign | <!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim --> correct, <!-- claim:benchmark#details.counts.current_only.missing -->61<!-- /claim --> missing | `evidence/benchmark.json` | `verify --full --record` |
| Close every FOSDEM Saturday room in every slot (CS01) | <!-- claim:sweep#details.denominator -->455<!-- /claim --> closures; <!-- claim:sweep#details.outcomes.plan_minimal -->249<!-- /claim --> proven-minimal plans, <!-- claim:sweep#details.outcomes.needs_decision -->109<!-- /claim --> need a person, <!-- claim:sweep#details.outcomes.inconclusive -->52<!-- /claim --> hit the time limit, <!-- claim:sweep#details.outcomes.no_plan_within_k -->35<!-- /claim --> have no plan within the move limit, <!-- claim:sweep#details.outcomes.impossible -->10<!-- /claim --> proven impossible; <!-- claim:sweep#details.invalid_plans -->0<!-- /claim --> invalid plans | `evidence/sweep.json` | `verify --full --record` |
| Random sequences against an independent oracle (SEQ01) | <!-- claim:sequences#details.seq01_agreed -->1,000<!-- /claim --> of <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeds agree at every step | `evidence/sequences.json` | `verify --full --record` |
| A naive status board on the same sequences (SEQ02) | <!-- claim:sequences#details.seq02_naive_false_current -->77,306<!-- /claim --> false "up to date" and <!-- claim:sequences#details.seq02_naive_false_closed -->2,345<!-- /claim --> false "all done" over <!-- claim:sequences#details.seq02_door_steps -->160,000<!-- /claim --> door-steps; Wrong Door <!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim --> and <!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim --> | `evidence/sequences.json` | `verify --full --record` |
| The planner against an independent brute force on 5,000 random cases | <!-- claim:differential#counts.passed -->2<!-- /claim --> of <!-- claim:differential#counts.automated -->2<!-- /claim --> checks pass | `evidence/differential.json` | `verify --full --record` |
| The full incident (E17) over HTTP, crash and restart included, repeated | <!-- claim:e17_http#counts.passed -->20<!-- /claim --> of <!-- claim:e17_http#counts.automated -->20<!-- /claim --> runs pass | `evidence/e17_http.json` | `verify --full --record` |
| Crash drills, including 50 kills at random points | <!-- claim:drills#counts.passed -->6<!-- /claim --> of <!-- claim:drills#counts.automated -->6<!-- /claim --> drill tests pass | `evidence/drills.json` | `verify --full --record` |
| 50 door signs polling for a minute | <!-- claim:load#details.polls -->1,352<!-- /claim --> polls, <!-- claim:load#details.errors -->0<!-- /claim --> errors; median <!-- claim:load#details.p50_ms -->101.24<!-- /claim --> ms, all but the slowest twentieth under <!-- claim:load#details.p95_ms -->288.49<!-- /claim --> ms | `evidence/load.json` | `verify --full --record` |
| Security checks, including 10,000 fuzzed requests and pairing brute force | <!-- claim:security#counts.passed -->8<!-- /claim --> of <!-- claim:security#counts.automated -->8<!-- /claim --> pass | `evidence/security.json` | `verify --full --record` |
| Unit and HTTP tests | <!-- claim:unit#counts.passed -->190<!-- /claim --> of <!-- claim:unit#counts.automated -->190<!-- /claim --> pass | `evidence/unit.json` | `verify --full --record` |

More in [CLAIMS](docs/CLAIMS.md) and [EVIDENCE](docs/EVIDENCE.md), including what has **not** been run yet.

## Limits

- In the sandbox, closures and seat demand are simulated; the schedule and capacities are real.
- A screen's report means the page rendered the card, not that anyone saw it. A frozen display can keep old pixels; that is why paper exists.
- Attendee pages reach phones on the same network only. For everyone else: doors, paper and the static website copy.
- A local tool on a trusted laptop: no TLS, no accounts. See [THREATS](docs/THREATS.md) and [LIMITS](docs/LIMITS.md).

## Disclosure

- **AI use.** Planning (17–18 Dec, before kickoff): AI helped with research, data checks and the plan. Implementation (in the window): AI-written changes, each reviewed by a person — see [docs/AI.md](docs/AI.md).
- **Data.** FOSDEM 2025 schedule and room capacities (CC BY 2.0 BE) and the Internet Archive's 30 January capture; transformations in [PROVENANCE](wrongdoor/data/fosdem2025/PROVENANCE.md).
- **Build history.** [docs/BUILD_LOG.md](docs/BUILD_LOG.md). The first commit is after kickoff: `git log --reverse --format="%ad %s" | head -1`.
