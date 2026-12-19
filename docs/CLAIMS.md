# Claims

Every result below is read from an evidence file written by `python -m wrongdoor verify --record` on a clean,
committed tree (each file names its commit). `tools/fill_claims.py` fills the numbers; `tests/test_claims.py`
fails if any number here, in the README or in EVIDENCE differs from its file. Nothing in a Result column is
typed by hand.

| Claim | Result | Evidence | Command |
|---|---|---|---|
| The old-ticket benchmark: FOSDEM's real 30 Jan → final changes, Wrong Door's door sign | <!-- claim:benchmark#details.counts.wrong_door.correct -->0<!-- /claim --> of <!-- claim:benchmark#details.rows -->0<!-- /claim --> answered correctly, <!-- claim:benchmark#details.counts.wrong_door.direct -->0<!-- /claim --> at the door itself | `evidence/benchmark.json` | `verify --full --record` |
| Same tickets, searching the final timetable by title | <!-- claim:benchmark#details.counts.timetable_search.correct -->0<!-- /claim --> correct, <!-- claim:benchmark#details.counts.timetable_search.missing -->0<!-- /claim --> missing (every removed talk) | `evidence/benchmark.json` | `verify --full --record` |
| Same tickets, a now-and-next door sign | <!-- claim:benchmark#details.counts.current_only.correct -->0<!-- /claim --> correct, <!-- claim:benchmark#details.counts.current_only.missing -->0<!-- /claim --> missing | `evidence/benchmark.json` | `verify --full --record` |
| Close every FOSDEM Saturday room in every slot (CS01) | <!-- claim:sweep#details.denominator -->0<!-- /claim --> closures; <!-- claim:sweep#details.outcomes.plan_minimal -->0<!-- /claim --> proven-minimal plans, <!-- claim:sweep#details.outcomes.needs_decision -->0<!-- /claim --> need a person, <!-- claim:sweep#details.outcomes.inconclusive -->0<!-- /claim --> hit the time limit, <!-- claim:sweep#details.outcomes.no_plan_within_k -->0<!-- /claim --> have no plan within 6 moves, <!-- claim:sweep#details.outcomes.impossible -->0<!-- /claim --> proven impossible; <!-- claim:sweep#details.invalid_plans -->0<!-- /claim --> invalid plans | `evidence/sweep.json` | `verify --full --record` |
| Random sequences against an independent oracle (SEQ01) | <!-- claim:sequences#details.seq01_agreed -->0<!-- /claim --> of <!-- claim:sequences#details.seq01_seeds -->0<!-- /claim --> seeds agree at every step | `evidence/sequences.json` | `verify --full --record` |
| A naive status board on the same sequences (SEQ02) | <!-- claim:sequences#details.seq02_naive_false_current -->0<!-- /claim --> false "up to date" and <!-- claim:sequences#details.seq02_naive_false_closed -->0<!-- /claim --> false "all done" over <!-- claim:sequences#details.seq02_door_steps -->0<!-- /claim --> door-steps; Wrong Door <!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim --> and <!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim --> | `evidence/sequences.json` | `verify --full --record` |
| The planner against an independent brute force on 5,000 random cases | <!-- claim:differential#counts.passed -->0<!-- /claim --> of <!-- claim:differential#counts.automated -->0<!-- /claim --> checks pass | `evidence/differential.json` | `verify --full --record` |
| The full incident (E17) over HTTP, crash and restart included, repeated | <!-- claim:e17_http#counts.passed -->0<!-- /claim --> of <!-- claim:e17_http#counts.automated -->0<!-- /claim --> runs pass | `evidence/e17_http.json` | `verify --full --record` |
| Crash drills, including 50 kills at random points | <!-- claim:drills#counts.passed -->0<!-- /claim --> of <!-- claim:drills#counts.automated -->0<!-- /claim --> drill tests pass | `evidence/drills.json` | `verify --full --record` |
| 50 door signs polling for a minute | <!-- claim:load#details.polls -->0<!-- /claim --> polls, <!-- claim:load#details.errors -->0<!-- /claim --> errors; median <!-- claim:load#details.p50_ms -->0<!-- /claim --> ms, 95th percentile <!-- claim:load#details.p95_ms -->0<!-- /claim --> ms | `evidence/load.json` | `verify --full --record` |
| Security checks, including 10,000 fuzzed requests and pairing brute force | <!-- claim:security#counts.passed -->0<!-- /claim --> of <!-- claim:security#counts.automated -->0<!-- /claim --> pass | `evidence/security.json` | `verify --full --record` |
| Unit and HTTP tests | <!-- claim:unit#counts.passed -->0<!-- /claim --> of <!-- claim:unit#counts.automated -->0<!-- /claim --> pass | `evidence/unit.json` | `verify --full --record` |

## Not claimed

- **No claim** that anyone was confused at FOSDEM, or about attendance: the 30 Jan → final comparison only shows what changed between two published versions, and when it was published is unknown.
- **No claim** of adoption or time saved: the blind test and organizer conversations are case studies, recorded in EVIDENCE when they happen.
- **No claim** for the overnight soak or an outside organizer's schedule until they run (see EVIDENCE).
- Load and timing figures are "on this laptop" (Windows, Python 3.14), not a performance promise.
