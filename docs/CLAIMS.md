# Claims

Every result below is read from an evidence file written by `python -m wrongdoor verify --record` on a clean,
committed tree (each file names its commit). `tools/fill_claims.py` fills the numbers; `tests/test_claims.py`
fails if any number here, in the README or in EVIDENCE differs from its file. Nothing in a Result column is
typed by hand.

| Claim | Result | Evidence | Command |
|---|---|---|---|
| The old-ticket benchmark: FOSDEM's real 30 Jan → final changes, Wrong Door's door sign | <!-- claim:benchmark#details.counts.wrong_door.correct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> answered correctly, <!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> at the door itself | `evidence/benchmark.json` | `verify --full --record` |
| Same tickets, matching the final timetable by session ID | <!-- claim:benchmark#details.counts.timetable_by_id.correct -->46<!-- /claim --> correct, <!-- claim:benchmark#details.counts.timetable_by_id.missing -->18<!-- /claim --> missing (every removed talk) | `evidence/benchmark.json` | `verify --full --record` |
| Same tickets, searching the final timetable by exact old title | <!-- claim:benchmark#details.counts.title_exact.correct -->42<!-- /claim --> correct, <!-- claim:benchmark#details.counts.title_exact.missing -->22<!-- /claim --> missing, <!-- claim:benchmark#details.counts.title_exact.ambiguous -->0<!-- /claim --> ambiguous | `evidence/benchmark.json` | `verify --full --record` |
| Same tickets, a now-and-next door sign | <!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim --> correct, <!-- claim:benchmark#details.counts.current_only.missing -->61<!-- /claim --> missing | `evidence/benchmark.json` | `verify --full --record` |
| Close every FOSDEM Saturday room in every slot (CS01) | <!-- claim:sweep#details.denominator -->455<!-- /claim --> room-slot closures; <!-- claim:sweep#details.outcomes.plan_minimal -->248<!-- /claim --> proven-minimal plans, <!-- claim:sweep#details.outcomes.needs_decision -->109<!-- /claim --> need a person, <!-- claim:sweep#details.outcomes.inconclusive -->50<!-- /claim --> hit the time limit, <!-- claim:sweep#details.outcomes.no_plan_within_k -->38<!-- /claim --> have no plan within the move limit, <!-- claim:sweep#details.outcomes.impossible -->10<!-- /claim --> proven impossible; <!-- claim:sweep#details.invalid_plans -->0<!-- /claim --> invalid; <!-- claim:sweep#details.variable_cases.len -->0<!-- /claim --> cases sit at the search time limit and changed outcome between repeated runs (listed in `evidence/sweep.json`) plans | `evidence/sweep.json` | `verify --full --record` |
| Random sequences against an independent oracle (SEQ01) | <!-- claim:sequences#details.seq01_agreed -->1,000<!-- /claim --> of <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeds agree at every step | `evidence/sequences.json` | `verify --full --record` |
| A naive status board on the same sequences (SEQ02) | <!-- claim:sequences#details.seq02_naive_false_current -->19,600<!-- /claim --> false "up to date" and <!-- claim:sequences#details.seq02_naive_false_closed -->1,110<!-- /claim --> false "all done" over <!-- claim:sequences#details.seq02_door_steps -->160,000<!-- /claim --> door-steps; Wrong Door <!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim --> and <!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim --> | `evidence/sequences.json` | `verify --full --record` |
| The planner against an independent brute force on 5,000 random cases | <!-- claim:differential#counts.passed -->2<!-- /claim --> of <!-- claim:differential#counts.automated -->2<!-- /claim --> checks pass | `evidence/differential.json` | `verify --full --record` |
| The full incident (E17) over HTTP, crash and restart included, repeated | <!-- claim:e17_http#counts.passed -->20<!-- /claim --> of <!-- claim:e17_http#counts.automated -->20<!-- /claim --> runs pass | `evidence/e17_http.json` | `verify --full --record` |
| Crash drills: 50 seeded crash runs over 4 fault hooks | <!-- claim:drills#counts.passed -->15<!-- /claim --> of <!-- claim:drills#counts.automated -->15<!-- /claim --> drill tests pass | `evidence/drills.json` | `verify --full --record` |
| 50 door signs polling for a minute | <!-- claim:load#details.polls -->1,108<!-- /claim --> polls, <!-- claim:load#details.errors -->0<!-- /claim --> errors; median <!-- claim:load#details.p50_ms -->311.24<!-- /claim --> ms, all but the slowest twentieth under <!-- claim:load#details.p95_ms -->826.34<!-- /claim --> ms | `evidence/load.json` | `verify --full --record` |
| Security checks, including 10,000 fuzzed requests and pairing brute force | <!-- claim:security#counts.passed -->11<!-- /claim --> of <!-- claim:security#counts.automated -->11<!-- /claim --> pass | `evidence/security.json` | `verify --full --record` |
| Unit and HTTP tests | <!-- claim:unit#counts.passed -->434<!-- /claim --> of <!-- claim:unit#counts.automated -->435<!-- /claim --> pass | `evidence/unit.json` | `verify --full --record` |

## Not claimed

- **No claim** that anyone was confused at FOSDEM, or about attendance: the 30 Jan → final comparison only shows what changed between two published versions, and when it was published is unknown.
- **No claim** of adoption or time saved: the blind test and organizer conversations are case studies, recorded in EVIDENCE when they happen.
- **No claim** for the overnight soak or an outside organizer's schedule until they run (see EVIDENCE).
- Load and timing figures are "on this laptop" (Windows, Python 3.14), not a performance promise.
