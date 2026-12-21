# Wrong Door · Endurance

> **You wrote down "Swift, K.4.401, 15:10". Before the day, two Swift talks in that room swapped times. Which one are you about to walk into?**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.svg">
  <img src="docs/img/hero.svg" alt="At door UD2.218A every screen shows update 3, so a naive status board says the incident is closed; Wrong Door keeps it open because old sheet S-UD2.218A-2-01 is still on the door">
</picture>

**[Try it in your browser](https://krishiv1611.github.io/wrong_door/live/)** · [Take the old sheet down](https://krishiv1611.github.io/wrong_door/live/?moment=old-sheet-up) · **Run it locally:** `python -m wrongdoor` · **Check it in about 11 s:** `python -m wrongdoor judge` · **Kill it while it works:** `python -m wrongdoor chaos`

**Code Olympics Winter 2026 · Endurance lane** · Python 3.10+, standard library only, offline · [![CI](https://github.com/Krishiv1611/wrong_door/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Krishiv1611/wrong_door/actions/workflows/ci.yml) · [Live site](https://krishiv1611.github.io/wrong_door/) · [Design](DESIGN.md) · [Evidence](docs/EVIDENCE.md) · [Limits](docs/LIMITS.md)

| Start here | What happens |
|---|---|
| [Check my Swift ticket](https://krishiv1611.github.io/wrong_door/live/?go=history/ticket%3Froom%3DK.4.401%26day%3D2025-02-01%26time%3D15%3A10%26title%3DSwift) | Opens the archived FOSDEM 2025 lookup prefilled with `K.4.401`, `15:10`, `Swift` |
| [Resolve the old sheet](https://krishiv1611.github.io/wrong_door/live/?moment=old-sheet-up) | Opens update 3 with `S-UD2.218A-2-01` still up so you can compare the naive board and close it safely |
| [Try to fool it](https://krishiv1611.github.io/wrong_door/live/#rule-demo) | Compares the normal rule against four deliberately broken rules in disposable practice incidents |
| [Run locally](https://github.com/Krishiv1611/wrong_door/releases/tag/v0.1.0) | `python wrongdoor.pyz drill` (single file) or `python -m wrongdoor` from a clone |

That happened at FOSDEM 2025: in K.4.401 on Saturday, *Why Swift is the Next Big Thing for IoT* moved from 15:10 to 15:25 and *Blink them to death using Embedded Swift* moved from 15:25 to 15:10 (30 January schedule → final schedule, [archived](wrongdoor/data/fosdem2025/PROVENANCE.md)). Someone holding the earlier schedule finds the right door and the wrong talk.

It gets worse when a room is lost and the schedule changes twice. In the simulated incident on the real FOSDEM schedule, one attendee at **UD2.218A** carries an update-2 ticket for **The state of Go** (moved there in update 2, now back in **UD2.120**); another carries an update-1 ticket for **Spegel** (originally there, now in **UB5.132**). Comparing only the first and final schedules drops **The state of Go** completely. Wrong Door repairs the schedule with the **fewest moves it can prove**, commits one schedule revision, then tracks each door as it catches up, keeps **both directions on that one sign**, and closes an incident **only when every affected door has current directions and no outdated paper sheet is still reported up**: an active screen needs a fresh report; a door with no usable screen needs current paper and any stale visible display must be taken out of service. No "mark done" button, ever.

**On FOSDEM 2025's historical schedule change, Wrong Door accounts for <!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> changed tickets at their old doors** (<!-- claim:benchmark#details.counts.wrong_door.individual_direct -->17<!-- /claim --> individual directions, <!-- claim:benchmark#details.counts.wrong_door.grouped_direct -->29<!-- /claim --> shared track notices, and <!-- claim:benchmark#details.counts.wrong_door.not_listed_direct -->18<!-- /claim --> no-longer-listed notices; no attendance effect has been measured, and not-listed does not prove cancellation). Looking the talk up in the final timetable finds <!-- claim:benchmark#details.counts.timetable_by_id.correct -->46<!-- /claim --> by ID and <!-- claim:benchmark#details.counts.title_exact.correct -->42<!-- /claim --> by title; a now-and-next door sign helps <!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim -->.

<details>
<summary>Watch the automated walkthrough (GIF, no audio)</summary>

![Automated recording of the real app, four steps: the Swift question on the landing page; the archive lookup asking which of two talks was meant; the desk with every screen on update 3, a naive board that would already close and Wrong Door keeping it open for the old sheet; the sheet reported down and All doors done](docs/media/demo.gif)

<sub>Automated recording of the real app (no narration, made by <a href="tools/record_demo.py">tools/record_demo.py</a>).</sub>

</details>

<details>
<summary>See the full desk screenshot</summary>

![The desk: an open incident, the selected sign UD2.218A with both directions, and the one old sheet still up](docs/img/desk-1366.png)

</details>

## Judging in five minutes

Python **3.10+**, standard library only, nothing to install, offline after cloning.

```powershell
git clone https://github.com/Krishiv1611/wrong_door
cd wrong_door
python -m wrongdoor
```

**The fastest check, no browser needed:**

```powershell
python -m wrongdoor judge
python -m wrongdoor chaos --seed 7 --duration 30
python -m wrongdoor chaos --seed 7 --duration 15 --unsafe double-receipt
```

`judge` runs eleven fresh checks against the real code in about 11 s (planner, a real server in both recovery orders, a real kill and restart, a lost reply, the independent auditor, the real FOSDEM Swift swap, and the 12 planted bugs each caught by its guard test). `chaos` kills the real server at seeded moments while four doors and a volunteer keep working, some of them misbehaving on purpose, then checks the resulting observations against an independent delivery model and prints an audit checklist. `--unsafe` plants one bug from [`tools/sabotage_catalogue.py`](tools/sabotage_catalogue.py) in every process: exit 3 means it was caught. In the original control before the independent oracle, a 15 s chaos run caught 4 of the 12 planted bugs by itself (`restart-ignored`, `fingerprint`, `sheet-code`, `double-receipt`) and the judge caught `newest-only`; dedicated guard tests cover all 12.

| Command | Exit codes |
|---|---|
| `python -m wrongdoor judge` | 0 all checks pass · 1 a check failed · with `--unsafe`: 3 caught, 1 missed, 2 unknown bug |
| `python -m wrongdoor chaos` | 0 every check passed · 1 a check failed · 2 bad arguments · with `--unsafe`: 3 caught, 1 missed |
| `python -m wrongdoor drill` | 0 every rule held · 1 a rule failed |
| `python tools/audit_db.py <db>` | 0 history and schedules check out · 1 a problem, named · 2 no such file |
| `python tools/check_trace.py <trace.json>` | 0 consistent · 1 a problem, named · 2 unreadable input |
| `python tools/check_plan.py <plans.json>` | 0 every plan valid and every checked minimum re-proved · 1 a problem, named · 2 unreadable input |

Then the whole system in a browser:

1. **Open the desk link it prints** and tick **Compare with a naive status board** before printing any sheet.
2. Follow the guided drill at the top: lose a room, pause a door, preview — open **Try your own moves** to test a double booking (refused) or a valid longer plan (told the proven minimum) — then publish, print its sheet, change again, put the old sheet up, resume, and take it down in **either order**. Watch the naive board claim "closed" too early while Wrong Door stays open.
3. **Tools → Try alternate venue** loads a separate 4-room venue (`HALL-1`–`HALL-4`, no FOSDEM room IDs) so you can trigger your own A → B → A swap and verify the same rules.
4. **Tools → Try to break the history** flips one bit in a copy of the database; the independent auditor names the row. Start with `python -m wrongdoor --supervised` and **Tools → Restart the server now** triggers a real process restart (exit 75, respawned by the supervisor on the same port) and shows what survives.
5. In a second terminal, with the desk still open:

```powershell
python -m wrongdoor drill
python -m wrongdoor verify
python tools/audit_db.py wrongdoor-data/wrongdoor.db
python tools/history_study.py
python tools/soak.py --smoke --doors 3
```

`drill` runs the whole incident over real HTTP, kills and restarts the server, and checks every rule. `verify` is the scorecard. `audit_db.py` imports nothing from Wrong Door: copy it next to any `wrongdoor.db` to check the history chain and every published schedule yourself. `tools/check_trace.py` independently checks sanitized replay traces generated by `tools/build_pages.py` (standard library only, zero Wrong Door imports). `tools/history_study.py` runs nine synthetic scenarios (kept separate from the 64 real FOSDEM tickets) comparing final-only, first-and-final, and full published history.

Download [`wrongdoor.pyz`](https://github.com/Krishiv1611/wrong_door/releases/latest/download/wrongdoor.pyz) and run `python wrongdoor.pyz`. The single-file bundle also runs `python wrongdoor.pyz drill` and `python wrongdoor.pyz verify --sections benchmark`. Use a source checkout for full multi-section verification or to build the bundle with `python tools/build_release.py`. To check a historical ticket, open `/history/ticket` on the running desk. Try **Nextcloud BOF**, `AW1.121`, Saturday `14:00` → **H.3244 at 17:00**.

| On screen | Real or simulated |
|---|---|
| FOSDEM 2025 rooms, talks, times and seat capacities | **Real** (CC BY 2.0 BE) |
| The closed room and each talk's seat demand in the sandbox | **Simulated** |
| The "FOSDEM 2025 history" event (30 January schedule → final schedule) | **Real** ([provenance](wrongdoor/data/fosdem2025/PROVENANCE.md)) |
| Door wall tiles, the naive board, and the tamper button | Sandbox only; never on a live or historical event |

## Try to break it

Every row is replayed by the named test (`tests/test_readme.py` checks that each one exists).

| Do this | What happens | Replayed by |
|---|---|---|
| Close a room with a talk needing 364 seats | *Impossible (proven)*, and the single changes that would make a plan possible, each re-checked | `tests.test_what_would_help.WhatWouldHelpTests.test_364_says_which_room_and_how_many_seats` |
| Plan it yourself with a double booking | Refused, naming the two talks and the room | `tests.test_own_plan.OwnPlanTests.test_own_plan_double_booking_refused` |
| Upload a newer schedule with one bad time | The whole file is refused; nothing is cancelled by omission | `tests.test_reimport.ReimportTests.test_partial_import_cannot_cancel_a_talk` |
| Mark a screen as switched off while it keeps polling | It stops counting at once; the door needs paper | `tests.test_delivery.DeliveryTests.test_off_screen_stops_covering_immediately` |
| Mark a screen physically covered while it keeps polling and restarts | Stays covered across polling, restarts, and rebinds until explicitly restored plus a fresh receipt | `tests.test_delivery.PhysicalScreenCoverTests.test_cover_persists_across_restart_and_rebind_until_restored` |
| Send a delayed or out-of-order volunteer sheet report | Refused with `409 rejected:stale_version`; duplicate retries stay idempotent | `tests.test_delivery.SheetObservationVersionTests.test_delayed_removal_cannot_undo_repost` |
| Leave the desk wall open on a live event | Tiles are read-only previews; they can never close a real incident | `tests.test_review_fixes.A2WallRehearsalOnlyTests.test_live_event_never_closed_by_tiles` |
| Send the same door report twice | Counted once (`duplicate`) | `tests.test_hardening.A2DuplicateReceiptTests.test_duplicate_serve_seq_never_recounts` |
| Take a sheet down with a wrong check code | Refused; the incident stays open | `tests.test_delivery.SheetLifecycleTests.test_E21_wrong_code_rejected` |
| Send hostile bodies and queries to every route | No route ever answers 500 | `tests.test_hostile_http.HostileHttpTests.test_no_route_ever_returns_500` |
| Change one byte of the history | The auditor names the table and row | `tests.test_audit_db.AuditDbTests.test_one_byte_tamper_named_in_each_table` |
| Restart with an old sheet still up | History and paper survive; screens must report again before anything closes | `tests.test_drills.DurableDrillTests.test_restart_with_stale_sheet_up` |

## Claims and proof

| Claim | Where in the code | Test that proves it | Limit |
|---|---|---|---|
| "Fewest moves (proven)" means no smaller plan exists | [`repair.py`](wrongdoor/repair.py) (iterative deepening) | `tests.test_repair_differential.DifferentialTests.test_differential_5000_seeds` against an independent brute force; [`tools/check_plan.py`](tools/check_plan.py) re-proves recorded plans | The search stops at 2 s; an interrupted tie search is labelled |
| Old tickets resolve after any number of changes | [`views.py`](wrongdoor/views.py) (published history) | `tests.test_benchmark.BenchmarkTests.test_wrong_door_never_wrong_and_answers_removed_talks` | Scored on the text a person reads, on one real event |
| An incident closes only when every affected door is covered and no old sheet is up | [`delivery.py`](wrongdoor/delivery.py) `incident_state` | `tests.test_sequences` (independent oracle, random sequences) | A screen report means the page rendered, not that someone saw it |
| Each safety rule is really tested | [`tools/sabotage_catalogue.py`](tools/sabotage_catalogue.py), [`tests/test_mutations.py`](tests/test_mutations.py) | `tests.test_mutations.SabotageTests.test_every_sabotage_is_caught` breaks each rule on purpose | The listed rules only |
| The seeded restart drill checks loss of accepted publishes, invalid reports and early closure | [`chaos.py`](wrongdoor/chaos.py) (real kill -9, misbehaving clients, an audit checklist) | `tests.test_chaos.ChaosTests.test_chaos_short_run_passes`; `tests.test_chaos.ChaosTests.test_chaos_catches_a_planted_bug` | Seeded runs on one machine |
| A judge can check the whole system fresh in about 11 s | [`judge.py`](wrongdoor/judge.py) | `tests.test_judge.JudgeTests.test_judge_passes_and_is_fast`; `tests.test_judge.JudgeTests.test_judge_catches_a_planted_bug` | Its incident checks alone catch 1 of the 12 planted bugs; check 11 runs the guard tests that catch all 12 |
| An impossible or unchecked plan cannot be published | [`publish.py`](wrongdoor/publish.py) | `tests.test_publish.PublishTests.test_rejected_repair_leaves_head` | — |
| Organizer decisions survive newer schedule files | [`reimport.py`](wrongdoor/reimport.py) | `tests.test_review_fixes.I4ReimportKeepsDeskDecisionsTests.test_decisions_survive_two_imports_and_restart` | A desk *move* follows the newer file ([LIMITS](docs/LIMITS.md)) |
| History edits are caught without trusting Wrong Door | [`tools/audit_db.py`](tools/audit_db.py) | `tests.test_audit_db.AuditDbTests.test_auditor_imports_nothing_from_wrongdoor` | A full rewrite of the chain is caught only against a printed history checkpoint (`--anchor`), and not for rows written after the last printed one ([THREATS](docs/THREATS.md)) |

## What it guarantees, and what it does not

Each guarantee is pinned by the named test.

- A door counts as showing the current update only for a receipt from the current server process and its active pairing: `tests.test_delivery.DeliveryTests.test_epoch_change_unknown`, `tests.test_delivery.DeliveryTests.test_rebind_revokes`.
- The incident closes only when every affected door is covered and no outdated sheet is reported up: `tests.test_delivery.SheetLifecycleTests.test_closed_only_when_all_covered_and_no_stale`.
- A publish retried with the same key after a lost reply is recorded once: `tests.test_drills.Drills.test_E07_after_commit`.
- The same door report is never counted twice: `tests.test_hardening.A2DuplicateReceiptTests.test_duplicate_serve_seq_never_recounts`.
- A sheet cannot be reported down without its check code, and a delayed report cannot undo a newer posting: `tests.test_delivery.SheetLifecycleTests.test_E21_wrong_code_rejected`, `tests.test_delivery.SheetObservationVersionTests.test_delayed_removal_cannot_undo_repost`.
- A changed byte in the stored history is found by a checker that shares no code with Wrong Door: `tests.test_audit_db.AuditDbTests.test_one_byte_tamper_named_in_each_table`.

It does **not** guarantee that a sheet reported down is physically gone (a report is what a person said), that someone read a sign (a receipt means the page rendered), or that a rewrite of the history after the last printed history checkpoint is caught ([THREATS](docs/THREATS.md)). What did not work during the build, and what changed because of it: [docs/RESULTS.md](docs/RESULTS.md).

## Results linked to tests and evidence

Every number inside a marker comes from `evidence/*.json` (written by `python -m wrongdoor verify --full --record` on a clean commit) through `python tools/fill_claims.py`; `tests/test_claims.py` fails if any number drifts.

| Claim | Result | Test / evidence |
|---|---|---|
| Old-ticket benchmark, Wrong Door's visible text (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.wrong_door.correct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> correct, <!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> at the door | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, final timetable by session ID (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.timetable_by_id.correct -->46<!-- /claim --> correct, <!-- claim:benchmark#details.counts.timetable_by_id.missing -->18<!-- /claim --> missing | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, final timetable by exact old title (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.title_exact.correct -->42<!-- /claim --> correct, <!-- claim:benchmark#details.counts.title_exact.missing -->22<!-- /claim --> missing, <!-- claim:benchmark#details.counts.title_exact.ambiguous -->0<!-- /claim --> ambiguous | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, a now-and-next door sign (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim --> correct, <!-- claim:benchmark#details.counts.current_only.missing -->61<!-- /claim --> missing | `evidence/benchmark.json` · `verify --full --record` |
| Every room closed in every slot of FOSDEM's real Saturday (`tests.test_sweep`, CS01) | <!-- claim:sweep#details.denominator -->455<!-- /claim --> room-slot closures; <!-- claim:sweep#details.outcomes.plan_minimal -->248<!-- /claim --> proven-minimal, <!-- claim:sweep#details.outcomes.needs_decision -->109<!-- /claim --> need a person, <!-- claim:sweep#details.outcomes.inconclusive -->50<!-- /claim --> inconclusive, <!-- claim:sweep#details.outcomes.no_plan_within_k -->38<!-- /claim --> none within move limit, <!-- claim:sweep#details.outcomes.impossible -->10<!-- /claim --> impossible; <!-- claim:sweep#details.invalid_plans -->0<!-- /claim --> invalid; <!-- claim:sweep#details.variable_cases.len -->0<!-- /claim --> cases sit at the search time limit and changed outcome between repeated runs (listed in `evidence/sweep.json`) | `evidence/sweep.json` · `verify --full --record` |
| The same plans re-checked by an independent re-prover (`tests.test_check_plan`) | <!-- claim:sweep#details.replan.valid -->248<!-- /claim --> of <!-- claim:sweep#details.replan.plans -->248<!-- /claim --> plans valid; minimality re-proved for <!-- claim:sweep#details.replan.reproved -->240<!-- /claim --> of <!-- claim:sweep#details.replan.proven_minimal -->248<!-- /claim --> (the rest are beyond its bound, listed) | `evidence/sweep.json` · `verify --full --record` |
| Simple planners on the same closures (`tests.test_baselines`) | Plans found: Wrong Door <!-- claim:sweep#details.baselines.wrong_door.plans -->248<!-- /claim -->, greedy <!-- claim:sweep#details.baselines.greedy.plans -->219<!-- /claim -->, largest-room-first <!-- claim:sweep#details.baselines.largest_room_first.plans -->219<!-- /claim --> | `evidence/sweep.json` · `verify --full --record` |
| Random sequences against an independent oracle (`tests.test_sequences`, SEQ01) | <!-- claim:sequences#details.seq01_agreed -->1,000<!-- /claim --> of <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeds agree at every step | `evidence/sequences.json` · `verify --full --record` |
| A naive status board on the same sequences (`tests.test_sequences`, SEQ02) | <!-- claim:sequences#details.seq02_naive_false_current -->19,600<!-- /claim --> false "up to date" and <!-- claim:sequences#details.seq02_naive_false_closed -->1,110<!-- /claim --> false "all done" over <!-- claim:sequences#details.seq02_door_steps -->160,000<!-- /claim --> door-steps; Wrong Door <!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim --> and <!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim --> | `evidence/sequences.json` · `verify --full --record` |
| Safety rules broken on purpose (`tests.test_mutations`) | <!-- claim:sabotage#details.caught -->12<!-- /claim --> of <!-- claim:sabotage#details.sabotages -->12<!-- /claim --> caught by a named test | `evidence/sabotage.json` · `verify --full --record` |
| Independent database auditor (`tests.test_audit_db`) | <!-- claim:audit#counts.passed -->13<!-- /claim --> of <!-- claim:audit#counts.automated -->13<!-- /claim --> checks pass, including a one-bit change in each history table | `evidence/audit.json` · `verify --full --record` |
| Planner vs brute force on random cases (`tests.test_repair_differential`) | <!-- claim:differential#counts.passed -->2<!-- /claim --> of <!-- claim:differential#counts.automated -->2<!-- /claim --> checks pass | `evidence/differential.json` · `verify --full --record` |
| The scripted incident over HTTP with a restart (`tests.test_e17_http`) | <!-- claim:e17_http#counts.passed -->20<!-- /claim --> of <!-- claim:e17_http#counts.automated -->20<!-- /claim --> runs pass | `evidence/e17_http.json` · `verify --full --record` |
| Crash drills, seeded crash runs over four fault hooks (`tests.test_drills`) | <!-- claim:drills#counts.passed -->15<!-- /claim --> of <!-- claim:drills#counts.automated -->15<!-- /claim --> drill tests pass | `evidence/drills.json` · `verify --full --record` |
| Simulated headless doors polling for a minute (`tests.test_verify`) | <!-- claim:load#details.polls -->1,108<!-- /claim --> polls, <!-- claim:load#details.errors -->0<!-- /claim --> errors; median <!-- claim:load#details.p50_ms -->311.24<!-- /claim --> ms, all but the slowest twentieth under <!-- claim:load#details.p95_ms -->826.34<!-- /claim --> ms | `evidence/load.json` · `verify --full --record` |
| Security checks, including fuzzed requests and every route under hostile input (`tests.test_security`) | <!-- claim:security#counts.passed -->11<!-- /claim --> of <!-- claim:security#counts.automated -->11<!-- /claim --> pass | `evidence/security.json` · `verify --full --record` |
| Unit, HTTP, format, re-import and quality tests (`tests.test_code_quality`) | <!-- claim:unit#counts.passed -->434<!-- /claim --> of <!-- claim:unit#counts.automated -->435<!-- /claim --> pass | `evidence/unit.json` · `verify --full --record` |

Not run or pending, and said so in [EVIDENCE](docs/EVIDENCE.md): the overnight soak at `bf066b4` ran 5 h 39 min of a planned 9 h before a Windows Update restart (11 request errors and 3 oracle disagreements, texts lost), a 6-hour run at `aaaa06e` completed but failed its strict checks (1 request timeout, 2 oracle disagreements at a timing boundary), a 3-hour run at `8624d0b` with the corrected harness passed (0 errors, 0 oracle disagreements, 2 restarts), a phone on venue Wi-Fi, a printed sheet and a first-time-user test were not possible for this solo build (no LAN, printer or participants), and [`heldout/`](heldout/README.md) currently contains zero sealed independent cases.

## How it works

```mermaid
flowchart LR
  A[schedule.xml or CSV] --> B[(Store: SQLite WAL,<br/>immutable updates,<br/>hash-chained history)]
  D[Desk] -- preview --> C[Planner: fewest moves,<br/>proven or labelled]
  C -- one atomic publish --> B
  B --> V[Views: one card per door per day,<br/>every old ticket redirected]
  V --> S[Door signs: cards and receipts]
  V --> P[Paper sheets: check codes, QR]
  S --> L[Delivery: covered? stale? closed?]
  P -- volunteers --> L
  B -.-> X[tools/audit_db.py and tools/check_plan.py:<br/>re-check without Wrong Door's code]
```

Start reading at [DESIGN.md](DESIGN.md): the module map, the invariants, where each is enforced and which test holds it. The HTTP routes are in [docs/API.md](docs/API.md), generated from the route table.

## Use it at your own event

1. **Tools → Use my schedule…**: pretalx `schedule.xml` or the CSV template (give the event's UTC offset for a CSV). Every row is accounted for: imported, rejected with the reason, or blank.
2. **Tools → Rooms and settings…**: seats, screens, the notice window, assumed demand and an optional public link for paper; one save, one update.
3. **Tools → Print all doors** at the start of each day. A sheet is for one day, never prints a loopback address, and carries a QR code when it has an address a phone can reach.
4. **Tools → Pair a phone…** with `python -m wrongdoor --lan`. Read [SETUP_AT_A_VENUE](docs/SETUP_AT_A_VENUE.md) first: venue Wi-Fi often isolates clients.
5. **Tools → Load a newer version…** compares a newer export talk by talk; the desk's cancellations and additions are kept, and you tick that you checked the list.
6. A rehearsal becomes real through **Go live…** (type the event's name): a fresh live event with no old pairings, sheets or codes.
7. **Tools → Publish for your website** writes a plain HTML copy for people off the venue network, keeping the last good copy if a write fails.

## Testing

```powershell
python -m unittest discover -s tests -v
python -m wrongdoor verify --full
python -m wrongdoor heldout
$env:WRONGDOOR_E2E="1"; python -m unittest discover -s tests/e2e -t . -v; Remove-Item Env:WRONGDOOR_E2E
```

The browser tests need `pip install -r requirements-dev.txt` and `python -m playwright install chromium` (development only). CI runs the unit tests on Linux, Windows and macOS with Python 3.10, 3.12 and 3.14, the scorecard, and the browser tests in Chromium (blocking), Firefox and WebKit (reported).

## Main decisions

- **Standard library only, one process, one SQLite file**, so a laptop with no internet can run a venue.
- **Derive, never declare**: covered and closed are computed from stored reports each time.
- **History is never deleted**: removed talks stay `removed`, so every old ticket still resolves.
- **Say what was proven**: missing seats ask for data instead of claiming "impossible"; an interrupted tie search is labelled.
- **Independent checks share no code** with what they check.

## How AI tools were used, and limits

The [release readiness check](docs/EVIDENCE.md#release-readiness) records the test results for a clean candidate.

Claude Code (Anthropic), Antigravity (Google) and Codex (OpenAI) implemented and tested Wrong Door under the owner's direction. The [AI-use record](docs/AI.md) documents those contributions for Rule R7. The [design](DESIGN.md) and [walkthrough](docs/WALKTHROUGH.md) connect the system's rules to the implementation and tests. The sandbox uses simulated closures and demand. A local deployment uses a trusted network and one UTC offset per event. See the [threat model](docs/THREATS.md) and [limits](docs/LIMITS.md). The project uses FOSDEM 2025 data (CC BY 2.0 BE) and an Internet Archive capture ([provenance](wrongdoor/data/fosdem2025/PROVENANCE.md)). See the [build log](docs/BUILD_LOG.md).
