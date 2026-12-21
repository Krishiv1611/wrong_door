# Wrong Door · Endurance

> **Every screen shows the new schedule. Can you close the incident?**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.svg">
  <img src="docs/img/hero.svg" alt="At UD2.218A every screen shows update 3. The naive board says closed. Wrong Door stays open because sheet S-UD2.218A-2-01 still shows update 2.">
</picture>

**[Watch the demo (2:21)](https://youtu.be/s0yJDaNV5qk)** · how it works, real FOSDEM data, live demo

**One old sheet can still send someone to the wrong room.** Wrong Door repairs a conference schedule, gives directions for earlier tickets and keeps the incident open until every affected door is covered and every outdated sheet is reported down.

**[Try it in your browser](https://krishiv1611.github.io/wrong_door/live/)** · [Take the old sheet down](https://krishiv1611.github.io/wrong_door/live/?moment=old-sheet-up) · `python -m wrongdoor` · `python -m wrongdoor judge` · `python -m wrongdoor chaos`

**[<!-- claim:sequences#details.seq02_naive_false_closed -->1,110<!-- /claim --> false “all done” readings on the naive board. <!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim --> on Wrong Door.](docs/EVIDENCE.md#when-is-it-safe-to-close)** Same <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> simulated sequences, checked against an independent model.

**Code Olympics Winter 2026 · Endurance lane** · [![CI](https://github.com/Krishiv1611/wrong_door/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Krishiv1611/wrong_door/actions/workflows/ci.yml)

**[<!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim -->/<!-- claim:benchmark#details.rows -->64<!-- /claim --> changed FOSDEM tickets accounted for at the old door](docs/EVIDENCE.md#old-tickets)** · **[<!-- claim:soak_8624d0b#summary.achieved_hours -->3<!-- /claim --> hours, <!-- claim:soak_8624d0b#doors -->20<!-- /claim --> scripted doors, <!-- claim:soak_8624d0b#summary.restarts -->2<!-- /claim --> restarts, <!-- claim:soak_8624d0b#lost_publications -->0<!-- /claim --> lost publications](docs/EVIDENCE.md#three-hours-on-one-laptop)** · **[<!-- claim:sabotage#details.caught -->12<!-- /claim -->/<!-- claim:sabotage#details.sabotages -->12<!-- /claim --> planted faults caught by guard tests](docs/TESTING.md#planted-faults)**

| Start here | What to look for |
|---|---|
| [See the decisive moment](https://krishiv1611.github.io/wrong_door/replay.html#branch=reconnect_first&step=7&door=UD2.218A&view=full&ticket=go) | At step 7 the screens are current. Select **Next step**. The sheet comes down and the incident closes without another schedule change. |
| [Check my Swift ticket](https://krishiv1611.github.io/wrong_door/live/?go=history/ticket%3Froom%3DK.4.401%26day%3D2025-02-01%26time%3D15%3A10%26title%3DSwift) | Entering Swift, K.4.401 and 15:10 finds two possible talks. Choose the IoT talk to see its new time. |
| [Try to fool it](https://krishiv1611.github.io/wrong_door/live/#rule-demo) | Choose one of four altered rules. Compare what the two versions accept on the same practice incident. |
| [Run on my laptop](https://github.com/Krishiv1611/wrong_door/releases/latest) | Python 3.10+ and the standard library. Extract the release ZIP (or clone) for `python -m wrongdoor judge` (11/11) and `chaos`; use `wrongdoor.pyz` for a single-file `drill` and desk trial. |

## Two tickets. One door.

In the scripted drill, two people arrive at UD2.218A at 10:30. One has the first schedule and wants Spegel. The other has update 2 and wants The state of Go. Both tickets once pointed here.

Update 3 sends Spegel to **UB5.132** and Go back to **UD2.120**. Compare just the first and last schedules and Go appears never to have moved. Its update-2 ticket is the reason this door needs a second direction.

The screen catches up. The paper beside it still says update 2. Wrong Door keeps the incident open until the removal is reported.

![Automated recording of the real app: Swift swap lookup, door UD2.218A with every screen current while the naive board closes too early and Wrong Door stays open for sheet S-UD2.218A-2-01, then sheet removal and All doors done](docs/media/demo.gif)

<sub>Automated recording of the real app (no narration, made by <a href="tools/record_demo.py">tools/record_demo.py</a>).</sub>

<details>
<summary>See the full desk screenshot</summary>

![The desk: an open incident, the selected sign UD2.218A with both directions, and the one old sheet still up](docs/img/desk-1366.png)

</details>

## How a real ticket went stale

At FOSDEM 2025, “Swift, K.4.401, 15:10” described two different talks depending on which schedule you saved. *Why Swift is the Next Big Thing for IoT* moved from 15:10 to 15:25 and *Blink them to death using Embedded Swift* moved from 15:25 to 15:10 (30 January schedule → final schedule, [archived](wrongdoor/data/fosdem2025/PROVENANCE.md)).

Across the 30 January and final schedules, Wrong Door accounted for **<!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> changed tickets** at the old door (scored on visible text in [`evidence/benchmark.json`](evidence/benchmark.json)). A now-and-next sign covered **<!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim -->**. The <!-- claim:benchmark#details.rows -->64<!-- /claim --> answers comprised <!-- claim:benchmark#details.counts.wrong_door.individual_direct -->17<!-- /claim --> individual directions, <!-- claim:benchmark#details.counts.wrong_door.grouped_direct -->29<!-- /claim --> shared track notices and <!-- claim:benchmark#details.counts.wrong_door.not_listed_direct -->18<!-- /claim --> notices that the talk was no longer listed (not-listed does not prove cancellation). The room-loss drill above is scripted on this real schedule.

## Judging in five minutes

**[Run the full incident locally](docs/WALKTHROUGH.md#run-the-full-incident-locally)**

Python **3.10+**, standard library only, nothing to install, offline after cloning.

```powershell
git clone https://github.com/Krishiv1611/wrong_door
cd wrong_door
python -m wrongdoor
```

`python -m wrongdoor` starts the server and occupies this terminal; open the full desk link it prints (including `#...`), and use a second terminal for the commands below.

```powershell
python -m wrongdoor judge
python -m wrongdoor chaos --seed 7 --duration 30
python -m wrongdoor chaos --seed 7 --duration 15 --unsafe double-receipt
```

- `judge` runs eleven checks against the real code (planner, both recovery orders, restart, lost reply, independent auditor, archived Swift swap, and the 12 planted-fault guards). Expect `RESULT: ok (11/11)` and exit `0`.
- `chaos --seed 7 --duration 30` interrupts a real server at seeded moments while four doors and a volunteer keep working, then checks recovery against the independent delivery model. Expect exit `0`.
- `chaos --seed 7 --duration 15 --unsafe double-receipt` plants one fault from [`tools/sabotage_catalogue.py`](tools/sabotage_catalogue.py) in every process. Expect `CAUGHT` and exit **`3`**.

| Command | Exit codes |
|---|---|
| `python -m wrongdoor judge` | 0 all checks pass · 1 a check failed · with `--unsafe`: 3 caught, 1 missed, 2 unknown bug |
| `python -m wrongdoor chaos` | 0 every check passed · 1 a check failed · 2 bad arguments · with `--unsafe`: 3 caught, 1 missed |
| `python -m wrongdoor drill` | 0 every rule held · 1 a rule failed |
| `python tools/audit_db.py <db>` | 0 history and schedules check out · 1 a problem, named · 2 no such file |
| `python tools/check_trace.py <trace.json>` | 0 consistent · 1 a problem, named · 2 unreadable input |
| `python tools/check_plan.py <plans.json>` | 0 every plan valid and every checked minimum re-proved · 1 a problem, named · 2 unreadable input |

In a second terminal, with the desk still open:

```powershell
python -m wrongdoor drill
python -m wrongdoor verify
python tools/audit_db.py wrongdoor-data/wrongdoor.db
python tools/history_study.py
python tools/soak.py --smoke --doors 3
```

`drill` runs the scripted incident over real HTTP with a restart; `verify` prints the scorecard; `audit_db.py` checks the database history with zero Wrong Door imports; `history_study.py` runs 9 synthetic scenarios kept apart from FOSDEM 64; `soak.py --smoke` runs a short subprocess smoke test.

## Try to break it

Every row is replayed by the named test (`tests/test_readme.py` checks that each exists).

| Do this | What happens | Replayed by |
|---|---|---|
| Restart with an old sheet still up | History and paper survive; screens must report again before anything closes | `tests.test_drills.DurableDrillTests.test_restart_with_stale_sheet_up` |
| Send the same door report twice | Counted once (`duplicate`) | `tests.test_hardening.A2DuplicateReceiptTests.test_duplicate_serve_seq_never_recounts` |
| Change one byte of the history | The independent auditor names the table and row | `tests.test_audit_db.AuditDbTests.test_one_byte_tamper_named_in_each_table` |

<details>
<summary>See 9 more checks you can break</summary>

| Do this | What happens | Replayed by |
|---|---|---|
| Close a room with a talk needing 364 seats | *Impossible (proven)*, and the single changes that would make a plan possible, each re-checked | `tests.test_what_would_help.WhatWouldHelpTests.test_364_says_which_room_and_how_many_seats` |
| Plan it yourself with a double booking | Refused, naming the two talks and the room | `tests.test_own_plan.OwnPlanTests.test_own_plan_double_booking_refused` |
| Upload a newer schedule with one bad time | The whole file is refused; nothing is cancelled by omission | `tests.test_reimport.ReimportTests.test_partial_import_cannot_cancel_a_talk` |
| Mark a screen as switched off while it keeps polling | It stops counting at once; the door needs paper | `tests.test_delivery.DeliveryTests.test_off_screen_stops_covering_immediately` |
| Mark a screen physically covered while it keeps polling and restarts | Stays covered across polling, restarts, and rebinds until explicitly restored plus a fresh receipt | `tests.test_delivery.PhysicalScreenCoverTests.test_cover_persists_across_restart_and_rebind_until_restored` |
| Send a delayed or out-of-order volunteer sheet report | The volunteer form pins each report to the sheet version it displayed; a stale version receives `409 rejected:stale_version`, and retrying the same action with its original key is idempotent | `tests.test_delivery.SheetObservationVersionTests.test_delayed_removal_cannot_undo_repost` |
| Leave the desk wall open on a live event | Tiles are read-only previews; they can never close a real incident | `tests.test_review_fixes.A2WallRehearsalOnlyTests.test_live_event_never_closed_by_tiles` |
| Take a sheet down as a volunteer with a wrong check code | Refused; the incident stays open (an operator at the desk can record removal with a written reason) | `tests.test_delivery.SheetLifecycleTests.test_E21_wrong_code_rejected` |
| Send the tested hostile request corpus to every route | No route answers 500 | `tests.test_hostile_http.HostileHttpTests.test_no_route_ever_returns_500` |

</details>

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

**Publishing changes the schedule in one transaction. Each door catches up separately.**

- **Local server:** Python HTTP + SQLite WAL on one laptop (optional `--lan` for venue devices).
- **Browser live demo:** the same `wrongdoor` package running in a Pyodide service worker inside one browser tab (IndexedDB storage; separate from any laptop server).
- **Interactive replay:** recorded HTTP states served as static JSON with zero server required.

Read [DESIGN.md](DESIGN.md) for the module map and invariants, or [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) to step through one incident end to end.

## Claims and proof

Wrong Door derives closure from stored observations rather than a "mark done" button, never deletes history, runs offline with the Python standard library, states what was proven, and checks key outputs with tools that import nothing from Wrong Door.

| Area | Claim | Test / check |
|---|---|---|
| Planning | "Fewest moves (proven)" means no smaller plan exists (2 s search cap; interrupted tie search labelled) | [`repair.py`](wrongdoor/repair.py) · `tests.test_repair_differential.DifferentialTests.test_differential_5000_seeds` · [`tools/check_plan.py`](tools/check_plan.py) |
| Delivery | Incident closes only when every affected door is covered and no old sheet is up | [`delivery.py`](wrongdoor/delivery.py) · `tests.test_delivery.SheetLifecycleTests.test_closed_only_when_all_covered_and_no_stale` · `tests.test_sequences` |
| Recovery | A publish retried after a lost reply is saved once; a restart forces fresh screen reports | [`publish.py`](wrongdoor/publish.py) · `tests.test_drills.Drills.test_E07_after_commit` · `tests.test_delivery.DeliveryTests.test_epoch_change_unknown` |

<details>
<summary>Full enforcement and guarantee map</summary>

- Re-paired door tokens are revoked immediately: `tests.test_delivery.DeliveryTests.test_rebind_revokes`.
- Old tickets resolve after any number of changes (scored on visible text on one real event): `tests.test_benchmark.BenchmarkTests.test_wrong_door_never_wrong_and_answers_removed_talks`.
- An impossible or unchecked plan cannot be published: `tests.test_publish.PublishTests.test_rejected_repair_leaves_head`.
- Organizer cancellations and additions survive newer schedule files (desk moves follow the newer file, [LIMITS](docs/LIMITS.md)): `tests.test_review_fixes.I4ReimportKeepsDeskDecisionsTests.test_decisions_survive_two_imports_and_restart`.
- Each listed safety rule is switched off on purpose and caught by a named guard: `tests.test_mutations.SabotageTests.test_every_sabotage_is_caught`.
- Seeded crash recovery checks lost publishes, invalid reports, and early closure on one machine: `tests.test_chaos.ChaosTests.test_chaos_short_run_passes`, `tests.test_chaos.ChaosTests.test_chaos_catches_a_planted_bug`.
- Judge checks pass fresh and catch a planted bug (check 11 runs all 12 guards): `tests.test_judge.JudgeTests.test_judge_passes_and_is_fast`, `tests.test_judge.JudgeTests.test_judge_catches_a_planted_bug`.
- History edits are flagged by an auditor sharing zero code with Wrong Door (full rewrite caught only up to the last external checkpoint, [THREATS](docs/THREATS.md)): `tests.test_audit_db.AuditDbTests.test_auditor_imports_nothing_from_wrongdoor`.

It does **not** guarantee that a sheet reported down is physically gone, that someone read a screen (a receipt means the page rendered), or that rows written after the last external checkpoint were untouched.

</details>

## Results

Method and definitions: [When is it safe to close](docs/EVIDENCE.md#when-is-it-safe-to-close) (40,000 incident observations and 160,000 screen observations across the same <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeded sequences; repeated observations, not unique incidents or people).

| Observation in the seeded comparison | Naive board | Wrong Door |
|---|---:|---:|
| Incident reported closed too early | <!-- claim:sequences#details.seq02_naive_false_closed -->1,110<!-- /claim --> | **<!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim -->** |
| Individual screen reported current too early | <!-- claim:sequences#details.seq02_naive_false_current -->19,600<!-- /claim --> | **<!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim -->** |

Across <!-- claim:sweep#details.denominator -->455<!-- /claim --> simulated room closures (each room and half-hour where a session began on FOSDEM Saturday), Wrong Door found <!-- claim:sweep#details.outcomes.plan_minimal -->246<!-- /claim --> proven-minimal repairs. Greedy found <!-- claim:sweep#details.baselines.greedy.plans -->219<!-- /claim --> and largest-room-first found <!-- claim:sweep#details.baselines.largest_room_first.plans -->219<!-- /claim -->.

The three-hour run completed with zero lost publications. [Run history, including the interrupted and failed attempts](docs/EVIDENCE.md#run-history).

**Verified on a physical phone.** On a repeat Chrome visit over mobile data, the live demo reached Ready in what I estimated as just over two seconds. Scanning the sheet's QR code from the laptop screen opened UD2.218A at update 3, with both redirects (Spegel → UB5.132, The state of Go → UD2.120). [Phone observations](docs/EVIDENCE.md#browser-and-phone-checks).

<details>
<summary>Full generated results table (all markers checked by <code>tests/test_claims.py</code>)</summary>

Every number inside a marker comes from `evidence/*.json` via `python tools/fill_claims.py`.

| Claim | Result | Test / evidence |
|---|---|---|
| Old-ticket benchmark, Wrong Door's visible text (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.wrong_door.correct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> correct, <!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> at the door | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, final timetable by session ID (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.timetable_by_id.correct -->46<!-- /claim --> correct, <!-- claim:benchmark#details.counts.timetable_by_id.missing -->18<!-- /claim --> missing | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, final timetable by exact old title (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.title_exact.correct -->42<!-- /claim --> correct, <!-- claim:benchmark#details.counts.title_exact.missing -->22<!-- /claim --> missing, <!-- claim:benchmark#details.counts.title_exact.ambiguous -->0<!-- /claim --> ambiguous | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, a now-and-next door sign (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim --> correct, <!-- claim:benchmark#details.counts.current_only.missing -->61<!-- /claim --> missing | `evidence/benchmark.json` · `verify --full --record` |
| Room and half-hour combinations where a session began on FOSDEM's real Saturday (`tests.test_sweep`, CS01) | <!-- claim:sweep#details.denominator -->455<!-- /claim --> room-slot closures; <!-- claim:sweep#details.outcomes.plan_minimal -->246<!-- /claim --> proven-minimal, <!-- claim:sweep#details.outcomes.needs_decision -->109<!-- /claim --> need a person, <!-- claim:sweep#details.outcomes.inconclusive -->41<!-- /claim --> inconclusive, <!-- claim:sweep#details.outcomes.no_plan_within_k -->49<!-- /claim --> none within move limit, <!-- claim:sweep#details.outcomes.impossible -->10<!-- /claim --> impossible; <!-- claim:sweep#details.invalid_plans -->0<!-- /claim --> invalid; <!-- claim:sweep#details.variable_cases.len -->1<!-- /claim --> cases sit at the search time limit and changed outcome between repeated runs (listed in `evidence/sweep.json`) | `evidence/sweep.json` · `verify --full --record` |
| The same plans re-checked by an independent re-prover (`tests.test_check_plan`) | <!-- claim:sweep#details.replan.valid -->246<!-- /claim --> of <!-- claim:sweep#details.replan.plans -->246<!-- /claim --> plans valid; minimality re-proved for <!-- claim:sweep#details.replan.reproved -->240<!-- /claim --> of <!-- claim:sweep#details.replan.proven_minimal -->246<!-- /claim --> (the rest are beyond its bound, listed) | `evidence/sweep.json` · `verify --full --record` |
| Simple planners on the same closures (`tests.test_baselines`) | Plans found: Wrong Door <!-- claim:sweep#details.baselines.wrong_door.plans -->246<!-- /claim -->, greedy <!-- claim:sweep#details.baselines.greedy.plans -->219<!-- /claim -->, largest-room-first <!-- claim:sweep#details.baselines.largest_room_first.plans -->219<!-- /claim --> | `evidence/sweep.json` · `verify --full --record` |
| Random sequences against an independent oracle (`tests.test_sequences`, SEQ01) | <!-- claim:sequences#details.seq01_agreed -->1,000<!-- /claim --> of <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeds agree at every step | `evidence/sequences.json` · `verify --full --record` |
| A naive status board on the same sequences (`tests.test_sequences`, SEQ02) | <!-- claim:sequences#details.seq02_naive_false_current -->19,600<!-- /claim --> false "up to date" over <!-- claim:sequences#details.seq02_door_steps -->160,000<!-- /claim --> screen observations and <!-- claim:sequences#details.seq02_naive_false_closed -->1,110<!-- /claim --> false "all done" over <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> × <!-- claim:sequences#details.steps_per_seed -->40<!-- /claim --> incident observations; Wrong Door <!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim --> and <!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim --> | `evidence/sequences.json` · `verify --full --record` |
| Safety rules broken on purpose (`tests.test_mutations`) | <!-- claim:sabotage#details.caught -->12<!-- /claim --> of <!-- claim:sabotage#details.sabotages -->12<!-- /claim --> caught by a named test | `evidence/sabotage.json` · `verify --full --record` |
| Independent database auditor (`tests.test_audit_db`) | <!-- claim:audit#counts.passed -->13<!-- /claim --> of <!-- claim:audit#counts.automated -->13<!-- /claim --> checks pass, including a one-bit change in each history table | `evidence/audit.json` · `verify --full --record` |
| Planner vs brute force on random cases (`tests.test_repair_differential`) | <!-- claim:differential#counts.passed -->2<!-- /claim --> of <!-- claim:differential#counts.automated -->2<!-- /claim --> checks pass | `evidence/differential.json` · `verify --full --record` |
| The scripted incident over HTTP with a restart (`tests.test_e17_http`) | <!-- claim:e17_http#counts.passed -->20<!-- /claim --> of <!-- claim:e17_http#counts.automated -->20<!-- /claim --> runs pass | `evidence/e17_http.json` · `verify --full --record` |
| Crash drills, seeded crash runs over four fault hooks (`tests.test_drills`) | <!-- claim:drills#counts.passed -->15<!-- /claim --> of <!-- claim:drills#counts.automated -->15<!-- /claim --> drill tests pass | `evidence/drills.json` · `verify --full --record` |
| Simulated headless doors polling for a minute (`tests.test_verify`) | <!-- claim:load#details.polls -->1,102<!-- /claim --> polls, <!-- claim:load#details.errors -->0<!-- /claim --> errors; median <!-- claim:load#details.p50_ms -->296.54<!-- /claim --> ms, all but the slowest twentieth under <!-- claim:load#details.p95_ms -->1,339.87<!-- /claim --> ms | `evidence/load.json` · `verify --full --record` |
| Security checks, including fuzzed requests and every route under hostile input (`tests.test_security`) | <!-- claim:security#counts.passed -->11<!-- /claim --> of <!-- claim:security#counts.automated -->11<!-- /claim --> pass | `evidence/security.json` · `verify --full --record` |
| Unit, HTTP, format, re-import and quality tests (`tests.test_code_quality`) | <!-- claim:unit#counts.passed -->435<!-- /claim --> passed, <!-- claim:unit#counts.failed -->0<!-- /claim --> failed, <!-- claim:unit#counts.skipped -->0<!-- /claim --> skipped (of <!-- claim:unit#counts.automated -->435<!-- /claim -->) | `evidence/unit.json` · `verify --full --record` |

</details>

## Use it at your own event

Start with `python -m wrongdoor --lan` and read [Setting up Wrong Door at a venue](docs/SETUP_AT_A_VENUE.md) (venue Wi-Fi often isolates devices).

<details>
<summary>Venue setup steps</summary>

1. **Tools → Use my schedule…**: pretalx `schedule.xml` or the CSV template (with the event's UTC offset for a CSV). Every row is imported, rejected with a reason, or blank.
2. **Tools → Rooms and settings…**: seats, screens, notice window, assumed demand, and optional public link for paper.
3. **Tools → Print all doors** at the start of each day (one day per sheet; never prints a loopback address).
4. **Tools → Pair a phone…** with `python -m wrongdoor --lan` on a trusted isolated network.
5. **Tools → Load a newer version…** compares exports talk by talk; desk cancellations and additions stay kept after diff acknowledgment.
6. **Go live…** promotes a rehearsal into a fresh live event with new pairings, sheets, and codes.
7. **Tools → Publish for your website** writes a plain HTML snapshot for people off the venue network.

</details>

## Testing

```powershell
python -m unittest discover -s tests -v
python -m wrongdoor verify --full
python -m wrongdoor heldout
$env:WRONGDOOR_E2E="1"; python -m unittest discover -s tests/e2e -t . -v; Remove-Item Env:WRONGDOOR_E2E
```

Browser tests require `pip install -r requirements-dev.txt` and `python -m playwright install chromium` (development only). CI runs the unit suite across Linux, Windows, and macOS (Python 3.10, 3.12, and 3.14), the scorecard, and Chromium (blocking) plus Firefox and WebKit (informational) browser tests.

## Reading guide

| Guide | What it covers |
|---|---|
| [Walkthrough](docs/WALKTHROUGH.md) | Step-by-step local judging guide and module-to-test map |
| [Venue setup](docs/SETUP_AT_A_VENUE.md) | Readiness checklist, LAN pairing, stale-screen recovery, paper paths |
| [Design](DESIGN.md) | Architecture, seven core files, invariants, live demo design |
| [Testing](docs/TESTING.md) | Three tasks to challenge results, planted faults, test doubles |
| [Claims](docs/CLAIMS.md) & [Evidence](docs/EVIDENCE.md) | Generated scorecard, run history, browser and phone observations |
| [Limits](docs/LIMITS.md) & [Threats](docs/THREATS.md) | Operating scope, trust boundary, external history checkpoint |
| [Failures that changed the design](docs/RESULTS.md) | Bugs found during development and the fixes that followed |
| [AI use (Rule R7)](docs/AI.md) & [Build log](docs/BUILD_LOG.md) | Authorship, owner direction, gates, and later milestones |
| [Contracts](docs/CONTRACTS.md) & [API](docs/API.md) | Frozen rules and generated HTTP route reference |
| [Data provenance](wrongdoor/data/fosdem2025/PROVENANCE.md) | Archived FOSDEM 2025 schedules (`J.json` / `A.json`) and capacities |

Software licence: [MIT](LICENSE). FOSDEM 2025 schedule content: CC BY 2.0 BE (attribution: FOSDEM 2025; change publication time unknown). Built by one person; Claude Code (Anthropic), Antigravity (Google), and Codex (OpenAI) implemented and tested Wrong Door under the owner's direction ([AI use](docs/AI.md)).
