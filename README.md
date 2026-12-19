# Wrong Door · Endurance

**Code Olympics Winter 2026 · Endurance lane · a team of four**

> **The sign remembers which wrong room you were told to visit.**

Two people walk up to **UD2.218A** holding different versions of the schedule: one expects **The state of Go** (moved there in update 2, now back in **UD2.120**); the other expects **Spegel** (originally there, now in **UB5.132**). Wrong Door keeps **both directions on the same sign**, repairs closures with the **fewest moves**, publishes one atomic update, and keeps the incident **open until every screen has caught up and every outdated paper sheet is down**.

![The Wrong Door desk showing an open incident, selected sign UD2.218A with both directions, and the remaining old sheet](docs/img/desk-1366.png)

## Start here

Python **3.10+**, standard library only, offline after cloning.

```powershell
git clone https://github.com/Krishiv1611/wrong_door
cd wrong_door
python -m wrongdoor
```

Or download the unpack-and-run release ZIP from GitHub Releases (`v1.0.0`, built with `python tools/build_release.py`) and run `run.bat` (Windows) or `./run.sh` (macOS/Linux). A static snapshot of real drill output, 64-ticket history, door-sign replay, and evidence lives on GitHub Pages at https://krishiv1611.github.io/wrong_door/.

Run the scripted E17 incident over HTTP (with crash/restart checks) or the scorecard in a second terminal while the desk stays open:

```powershell
python -m wrongdoor drill
python -m wrongdoor verify
python -m unittest discover -s tests -v
```

| On screen | Real or simulated |
|---|---|
| FOSDEM 2025 rooms, talks, times and seat capacities | **Real** (CC BY 2.0 BE) |
| The closed room (`UD2.120`) and per-talk seat demand | **Simulated** |
| The "FOSDEM 2025 history" event (`30 Jan → final`) | **Real** (`archive.fosdem.org` capture vs final schedule) |
| Door wall tiles in the sandbox drill | Local browser clients on this computer, sandbox-only |
| The sandbox clock | A replay clock you advance by hand |

**One real old ticket (try `/history/ticket` on the running server):** holding the 30 January FOSDEM 2025 schedule for **Nextcloud BOF** (`AW1.121`, Saturday `14:00`) and arriving at `13:55`, Wrong Door directs you to **H.3244 at 17:00**, naming both schedule sources.

## Results linked to tests and evidence

Every number inside markers is populated from `evidence/*.json` by `python tools/fill_claims.py` after `python -m wrongdoor verify --full --record` on a clean commit. `tests/test_claims.py` fails if any number drifts.

| Claim | Result | Test / evidence |
|---|---|---|
| Old-ticket benchmark: Wrong Door visible text (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.wrong_door.correct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> correct, <!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> at the door | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, matching final timetable by session ID (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.timetable_by_id.correct -->46<!-- /claim --> correct, <!-- claim:benchmark#details.counts.timetable_by_id.missing -->18<!-- /claim --> missing | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, searching final timetable by exact old title (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.title_exact.correct -->42<!-- /claim --> correct, <!-- claim:benchmark#details.counts.title_exact.missing -->22<!-- /claim --> missing, <!-- claim:benchmark#details.counts.title_exact.ambiguous -->0<!-- /claim --> ambiguous | `evidence/benchmark.json` · `verify --full --record` |
| Same tickets, a now-and-next door sign (`tests.test_benchmark`) | <!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim --> correct, <!-- claim:benchmark#details.counts.current_only.missing -->61<!-- /claim --> missing | `evidence/benchmark.json` · `verify --full --record` |
| Real-data closure sweep (`tests.test_sweep`, CS01) | <!-- claim:sweep#details.denominator -->455<!-- /claim --> room-slot closures; <!-- claim:sweep#details.outcomes.plan_minimal -->247<!-- /claim --> proven-minimal, <!-- claim:sweep#details.outcomes.needs_decision -->109<!-- /claim --> need a person, <!-- claim:sweep#details.outcomes.inconclusive -->57<!-- /claim --> inconclusive, <!-- claim:sweep#details.outcomes.no_plan_within_k -->32<!-- /claim --> none within move limit, <!-- claim:sweep#details.outcomes.impossible -->10<!-- /claim --> impossible; <!-- claim:sweep#details.invalid_plans -->0<!-- /claim --> invalid; <!-- claim:sweep#details.variable_cases.len -->5<!-- /claim --> cases sit at the search time limit and changed outcome between repeated runs (listed in `evidence/sweep.json`) | `evidence/sweep.json` · `verify --full --record` |
| Random sequences vs independent oracle (`tests.test_sequences`, SEQ01) | <!-- claim:sequences#details.seq01_agreed -->1,000<!-- /claim --> of <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeds agree at every step | `evidence/sequences.json` · `verify --full --record` |
| Naive status board on the same sequences (`tests.test_sequences`, SEQ02) | <!-- claim:sequences#details.seq02_naive_false_current -->19,600<!-- /claim --> false "up to date" and <!-- claim:sequences#details.seq02_naive_false_closed -->1,110<!-- /claim --> false "all done" over <!-- claim:sequences#details.seq02_door_steps -->160,000<!-- /claim --> door-steps; Wrong Door <!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim --> and <!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim --> | `evidence/sequences.json` · `verify --full --record` |
| Planner vs brute force on 5,000 random cases (`tests.test_repair_differential`) | <!-- claim:differential#counts.passed -->2<!-- /claim --> of <!-- claim:differential#counts.automated -->2<!-- /claim --> checks pass | `evidence/differential.json` · `verify --full --record` |
| Scripted incident E17 over HTTP with restart (`tests.test_e17_http`) | <!-- claim:e17_http#counts.passed -->20<!-- /claim --> of <!-- claim:e17_http#counts.automated -->20<!-- /claim --> runs pass | `evidence/e17_http.json` · `verify --full --record` |
| Crash drills: 50 seeded crash runs over 4 fault hooks (`tests.test_drills`) | <!-- claim:drills#counts.passed -->12<!-- /claim --> of <!-- claim:drills#counts.automated -->12<!-- /claim --> drill tests pass | `evidence/drills.json` · `verify --full --record` |
| 50 simulated headless doors polling for a minute (`tests.test_verify`) | <!-- claim:load#details.polls -->1,358<!-- /claim --> polls, <!-- claim:load#details.errors -->0<!-- /claim --> errors; median <!-- claim:load#details.p50_ms -->130.59<!-- /claim --> ms, all but the slowest twentieth under <!-- claim:load#details.p95_ms -->223.04<!-- /claim --> ms | `evidence/load.json` · `verify --full --record` |
| Security checks incl. 10,000 fuzzed requests (`tests.test_security`) | <!-- claim:security#counts.passed -->8<!-- /claim --> of <!-- claim:security#counts.automated -->8<!-- /claim --> pass | `evidence/security.json` · `verify --full --record` |
| Unit, HTTP, format, re-import, review and static-site tests (`tests.test_store`, `tests.test_delivery`, `tests.test_publish`, `tests.test_review_fixes`, `tests.test_readme`) | <!-- claim:unit#counts.passed -->277<!-- /claim --> of <!-- claim:unit#counts.automated -->277<!-- /claim --> pass | `evidence/unit.json` · `verify --full --record` |

More detail in [CLAIMS](docs/CLAIMS.md) and [EVIDENCE](docs/EVIDENCE.md), including checks that are **not run yet**.

---

## Mobile view

![Mobile desk layout at 390px wide](docs/img/desk-390.png)

## The two-minute guided drill

The desk opens with a durable **guided drill** (sandbox events only; live and historical events show none). Completed milestones persist across polls and restarts:

1. **Lose a room…** `UD2.120`, `10:30–11:00` → **Preview the fix** (defaults to `UD2.120` in the sandbox).
2. Open **Tools → Open door wall** and **Pause** `UD2.218A`.
3. **Publish this change** (update 2). Three doors report update 2; `UD2.218A` stays behind.
4. **Print sheet** for `UD2.218A`. Note the sheet ID (`S-UD2.218A-2-01`) and its 4-character check code.
5. **Lose a room…** `UD2.218A`, tick *reopen UD2.120*, preview and publish (update 3).
6. **Tools → Open volunteer view** → report the old sheet *put up* with its code before resuming. The desk warns **old sheet still up**.
7. **Resume** `UD2.218A`. It shows both directions at once, while the incident stays open.
8. Report the old sheet *taken down* with its code → **All doors done**.

![Door UD2.218A at update 3](docs/img/door-b-update-3.png)

## Try to break it

| Do this | What happens |
|---|---|
| Advance the clock 7 minutes, then publish a 10:20 preview | Refused: notice window expired; re-preview |
| Report a sheet taken down with a wrong 4-character code | Refused; incident stays open |
| Re-pair door `UD2.218A`, then use its old link | Old link gets 403; sign hides routing |
| Set demand for "The state of Go" to 364 seats | *Impossible (proven)*; nothing published |
| Edit demand from 340 to 364 after previewing | Publish hides immediately until re-previewed |
| Stop the server with the desk open | *Lost contact with Wrong Door* banner with restart command |
| Restart after a stale sheet is up | Restart banner lists kept updates, sheets up, history rows, and screens that must report again |

## Use it at your own event

1. Open **Tools → Use my schedule…** and upload pretalx `schedule.xml` or the downloadable CSV template (specify UTC offset for CSV; one fixed offset per event).
2. Open **Tools → Rooms and settings…** to save rooms, seats, notice window, assumed demand, and optional public link URL (`PUT /api/events/{event}/setup` in one transaction).
3. Use **Tools → Print all doors** at start of day; sheets are scoped to one day and never print loopback links.
4. Use **Tools → Pair a phone…** with `python -m wrongdoor --lan`. Read [SETUP_AT_A_VENUE](docs/SETUP_AT_A_VENUE.md) first (client isolation).
5. Use **Tools → Load a newer version…** to compare exports while preserving desk cancellations and additions.
6. Rehearsal events expose **Go live…**, which requires typing the exact event name and creates a fresh `live` event with no old paired screens, sheets, or codes.
7. Open **Tools → Publish for your website** for a staged static attendee site export that preserves the last good copy on error.

## Architecture and reading order

Start here: `wrongdoor/schedule.py` → `repair.py` → `views.py` → `delivery.py` → `drill.py` → `publish.py` → `store.py` → `web.py`. HTTP routes are documented in [docs/API.md](docs/API.md) (generated from `ROUTES`).

| Module | Role |
|---|---|
| `wrongdoor/schedule.py` | Schedule model, interval rules, validation, diff |
| `wrongdoor/repair.py` | Iterative-deepening minimum-move repair planner (`needs_seats`, `impossible`, ruled-out counts) |
| `wrongdoor/views.py` | Day-scoped door cards, old-ticket rule, attendee pages, incident report, staged static site |
| `wrongdoor/delivery.py` | Pairings, receipts, `current`/`quiet`/`behind`/`no_contact`, paper lifecycle, restart facts |
| `wrongdoor/drill.py` | Durable guided-drill milestones (sandbox-only) |
| `wrongdoor/drillscript.py` | Deterministic HTTP E17 drill (`python -m wrongdoor drill`) |
| `wrongdoor/publish.py` | Preview, atomic idempotent publish, manual edits, holds, re-import provenance, `go_live` |
| `wrongdoor/store.py` | SQLite WAL storage, additive migrations, chained history, invariants |
| `wrongdoor/web.py` | Loopback-default HTTP server, single `ROUTES` table, allowlisted static assets |
| `wrongdoor/benchmark.py` / `sweep.py` / `verify.py` / `loadgen.py` | Real-history benchmark, closure sweep, scorecard, load metrics |

## Testing commands

```powershell
python -m unittest discover -s tests -v
python -m wrongdoor verify --full
$env:WRONGDOOR_E2E="1"; python -m unittest discover -s tests/e2e -t . -v; Remove-Item Env:WRONGDOOR_E2E
```

## Limits and disclosure

- In the sandbox, closures and seat demand are simulated; rooms, schedules, and capacities are real.
- Wall tiles bind doors only in sandbox/teaching events; live and historical events show read-only previews.
- No TLS, no user accounts, one fixed UTC offset per event. See [THREATS](docs/THREATS.md) and [LIMITS](docs/LIMITS.md).
- **AI use:** see [docs/AI.md](docs/AI.md) for factual status (human review status per module).
- **Data:** FOSDEM 2025 (CC BY 2.0 BE) and Internet Archive 30 Jan capture; see [PROVENANCE](wrongdoor/data/fosdem2025/PROVENANCE.md).
- **Build history:** [docs/BUILD_LOG.md](docs/BUILD_LOG.md).
