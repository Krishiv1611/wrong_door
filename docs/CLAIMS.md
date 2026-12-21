# Claims

Every result below is read from an evidence file written by `python -m wrongdoor verify --full --record` on a clean,
committed tree (each file names its commit). `tools/fill_claims.py` fills the numbers; `tests/test_claims.py`
fails if any number here, in the README, or in [EVIDENCE](EVIDENCE.md) differs from its file. Nothing in a Result column is
typed by hand.

## Earlier tickets

| Claim | Result | Evidence | Command |
|---|---|---|---|
| The old-ticket benchmark: FOSDEM's real 30 Jan → final changes, Wrong Door's door sign | <!-- claim:benchmark#details.counts.wrong_door.correct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> answered correctly, <!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> at the door itself | [`evidence/benchmark.json`](../evidence/benchmark.json) | `verify --full --record` |
| Same tickets, matching the final timetable by session ID | <!-- claim:benchmark#details.counts.timetable_by_id.correct -->46<!-- /claim --> correct, <!-- claim:benchmark#details.counts.timetable_by_id.missing -->18<!-- /claim --> missing (every removed talk) | [`evidence/benchmark.json`](../evidence/benchmark.json) | `verify --full --record` |
| Same tickets, searching the final timetable by exact old title | <!-- claim:benchmark#details.counts.title_exact.correct -->42<!-- /claim --> correct, <!-- claim:benchmark#details.counts.title_exact.missing -->22<!-- /claim --> missing, <!-- claim:benchmark#details.counts.title_exact.ambiguous -->0<!-- /claim --> ambiguous | [`evidence/benchmark.json`](../evidence/benchmark.json) | `verify --full --record` |
| Same tickets, a now-and-next door sign | <!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim --> correct, <!-- claim:benchmark#details.counts.current_only.missing -->61<!-- /claim --> missing | [`evidence/benchmark.json`](../evidence/benchmark.json) | `verify --full --record` |

## Repair quality

Across <!-- claim:sweep#details.denominator -->455<!-- /claim --> simulated room closures (each room and half-hour where a session began on FOSDEM Saturday), Wrong Door returned <!-- claim:sweep#details.outcomes.plan_minimal -->246<!-- /claim --> proven-minimal plans. Greedy found <!-- claim:sweep#details.baselines.greedy.plans -->219<!-- /claim --> and largest-room-first found <!-- claim:sweep#details.baselines.largest_room_first.plans -->219<!-- /claim -->. The independent checker validated all <!-- claim:sweep#details.replan.valid -->246<!-- /claim --> returned plans and re-proved <!-- claim:sweep#details.replan.reproved -->240<!-- /claim --> minimums within its bounds.

| Claim | Result | Evidence | Command |
|---|---|---|---|
| Room and half-hour combinations where a session began on FOSDEM Saturday (CS01) | <!-- claim:sweep#details.denominator -->455<!-- /claim --> room-slot closures; <!-- claim:sweep#details.outcomes.plan_minimal -->246<!-- /claim --> proven-minimal plans, <!-- claim:sweep#details.outcomes.needs_decision -->109<!-- /claim --> need a person, <!-- claim:sweep#details.outcomes.inconclusive -->41<!-- /claim --> hit the time limit, <!-- claim:sweep#details.outcomes.no_plan_within_k -->49<!-- /claim --> have no plan within the move limit, <!-- claim:sweep#details.outcomes.impossible -->10<!-- /claim --> proven impossible; <!-- claim:sweep#details.invalid_plans -->0<!-- /claim --> invalid; <!-- claim:sweep#details.variable_cases.len -->1<!-- /claim --> cases sit at the search time limit and changed outcome between repeated runs (listed in `evidence/sweep.json`) | [`evidence/sweep.json`](../evidence/sweep.json) | `verify --full --record` |
| Independent re-prover on those plans (`tests.test_check_plan`) | <!-- claim:sweep#details.replan.valid -->246<!-- /claim --> of <!-- claim:sweep#details.replan.plans -->246<!-- /claim --> plans valid; minimality re-proved for <!-- claim:sweep#details.replan.reproved -->240<!-- /claim --> of <!-- claim:sweep#details.replan.proven_minimal -->246<!-- /claim --> (the rest are beyond its bound, listed) | [`evidence/sweep.json`](../evidence/sweep.json) | `verify --full --record` |
| Simple planners on the same closures (`tests.test_baselines`) | Plans found: Wrong Door <!-- claim:sweep#details.baselines.wrong_door.plans -->246<!-- /claim -->, greedy <!-- claim:sweep#details.baselines.greedy.plans -->219<!-- /claim -->, largest-room-first <!-- claim:sweep#details.baselines.largest_room_first.plans -->219<!-- /claim --> | [`evidence/sweep.json`](../evidence/sweep.json) | `verify --full --record` |
| Planner vs independent brute force (`tests.test_repair_differential`, 5,000 random cases) | <!-- claim:differential#counts.passed -->2<!-- /claim --> of <!-- claim:differential#counts.automated -->2<!-- /claim --> checks pass | [`evidence/differential.json`](../evidence/differential.json) | `verify --full --record` |

## Delivery and recovery

| Claim | Result | Evidence | Command |
|---|---|---|---|
| Random sequences against an independent oracle (SEQ01) | <!-- claim:sequences#details.seq01_agreed -->1,000<!-- /claim --> of <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeds agree at every step | [`evidence/sequences.json`](../evidence/sequences.json) | `verify --full --record` |
| A naive status board on the same sequences (SEQ02) | <!-- claim:sequences#details.seq02_naive_false_current -->19,600<!-- /claim --> false "up to date" over <!-- claim:sequences#details.seq02_door_steps -->160,000<!-- /claim --> screen observations and <!-- claim:sequences#details.seq02_naive_false_closed -->1,110<!-- /claim --> false "all done" over <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> × <!-- claim:sequences#details.steps_per_seed -->40<!-- /claim --> incident observations; Wrong Door <!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim --> and <!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim --> | [`evidence/sequences.json`](../evidence/sequences.json) | `verify --full --record` |
| The full incident (E17) over HTTP, crash and restart included | <!-- claim:e17_http#counts.passed -->20<!-- /claim --> of <!-- claim:e17_http#counts.automated -->20<!-- /claim --> runs pass | [`evidence/e17_http.json`](../evidence/e17_http.json) | `verify --full --record` |
| Crash drills (50 seeded crash runs over 4 fault hooks) | <!-- claim:drills#counts.passed -->15<!-- /claim --> of <!-- claim:drills#counts.automated -->15<!-- /claim --> drill tests pass | [`evidence/drills.json`](../evidence/drills.json) | `verify --full --record` |
| 3-hour scripted soak (historical commit `8624d0b`) | <!-- claim:soak_8624d0b#summary.total_polls -->49,065<!-- /claim --> polls, <!-- claim:soak_8624d0b#summary.changes -->30<!-- /claim --> changes, <!-- claim:soak_8624d0b#summary.restarts -->2<!-- /claim --> restarts, <!-- claim:soak_8624d0b#summary.errors -->0<!-- /claim --> errors, <!-- claim:soak_8624d0b#lost_publications -->0<!-- /claim --> lost publications | [`evidence/soak_8624d0b.json`](../evidence/soak_8624d0b.json) | `tools/soak.py` (historical) |

## Safety and load

| Claim | Result | Evidence | Command |
|---|---|---|---|
| Safety rules broken on purpose (`tests.test_mutations`) | <!-- claim:sabotage#details.caught -->12<!-- /claim --> of <!-- claim:sabotage#details.sabotages -->12<!-- /claim --> caught by a named guard test | [`evidence/sabotage.json`](../evidence/sabotage.json) | `verify --full --record` |
| Independent database auditor (`tests.test_audit_db`) | <!-- claim:audit#counts.passed -->13<!-- /claim --> of <!-- claim:audit#counts.automated -->13<!-- /claim --> checks pass, including a one-bit change in each history table | [`evidence/audit.json`](../evidence/audit.json) | `verify --full --record` |
| 50 simulated door signs polling for a minute | <!-- claim:load#details.polls -->1,102<!-- /claim --> polls, <!-- claim:load#details.errors -->0<!-- /claim --> errors; median <!-- claim:load#details.p50_ms -->296.54<!-- /claim --> ms, all but the slowest twentieth under <!-- claim:load#details.p95_ms -->1,339.87<!-- /claim --> ms | [`evidence/load.json`](../evidence/load.json) | `verify --full --record` |
| Security checks (10,000 fuzzed requests, hostile corpus, pairing brute force) | <!-- claim:security#counts.passed -->11<!-- /claim --> of <!-- claim:security#counts.automated -->11<!-- /claim --> pass | [`evidence/security.json`](../evidence/security.json) | `verify --full --record` |
| Unit, HTTP, format, re-import, and quality tests | <!-- claim:unit#counts.passed -->435<!-- /claim --> passed, <!-- claim:unit#counts.failed -->0<!-- /claim --> failed, <!-- claim:unit#counts.skipped -->0<!-- /claim --> skipped (of <!-- claim:unit#counts.automated -->435<!-- /claim -->) | [`evidence/unit.json`](../evidence/unit.json) | `verify --full --record` |

## What the measurements cover

The archive comparison measures displayed directions on one archived schedule change ([provenance](../wrongdoor/data/fosdem2025/PROVENANCE.md)); when that update was published is unknown, and attendance was not measured. Timing, load, and soak figures were measured on one Windows laptop (Python 3.14) with scripted doors. See [Evidence](EVIDENCE.md) for run conditions and history, and [Limits](LIMITS.md) for what the checks do not cover.

---

Next: [Evidence](EVIDENCE.md) · [Testing](TESTING.md) · [Limits](LIMITS.md) · [Back to README](../README.md)
