# Evidence

Recorded results come from clean-commit JSON under `evidence/` written by `python -m wrongdoor verify --full --record`. Separate runs, browser checks, and manual observations are labelled beside each entry.

## When is it safe to close

The seeded comparison replays the same 1,000 random sequences through Wrong Door and a naive status board that marks a door updated on any receipt after publish, treats printing as done, and closes once every door is updated or printed ([`wrongdoor/naive.py`](../wrongdoor/naive.py), [`tests/naive_desk.py`](../tests/naive_desk.py)). A stale posted sheet defeats it whenever screens look updated or a sheet was merely printed.

| Observation in the seeded comparison | Naive board | Wrong Door |
|---|---:|---:|
| Incident reported closed too early | <!-- claim:sequences#details.seq02_naive_false_closed -->1,110<!-- /claim --> | **<!-- claim:sequences#details.seq02_wrong_door_false_closed -->0<!-- /claim -->** |
| Individual screen reported current too early | <!-- claim:sequences#details.seq02_naive_false_current -->19,600<!-- /claim --> | **<!-- claim:sequences#details.seq02_wrong_door_false_current -->0<!-- /claim -->** |

[`tests/test_sequences.py`](../tests/test_sequences.py) tallies closure once per step and freshness once per door across <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeds × <!-- claim:sequences#details.steps_per_seed -->40<!-- /claim --> steps = 40,000 incident observations and four doors × 40,000 = 160,000 screen observations ([`evidence/sequences.json`](../evidence/sequences.json)). These are repeated observations, not unique incidents, attendees, or prevented mistakes. SEQ01 agreed with the independent oracle on <!-- claim:sequences#details.seq01_agreed -->1,000<!-- /claim --> of <!-- claim:sequences#details.seq01_seeds -->1,000<!-- /claim --> seeds at every step.

## Old tickets

On FOSDEM 2025's archived 30 January → final schedule change ([provenance](../wrongdoor/data/fosdem2025/PROVENANCE.md), [`expected_answers.json`](../wrongdoor/data/fosdem2025/expected_answers.json), [`tests/test_benchmark.py`](../tests/test_benchmark.py)), the unit is whether the expected answer is visible to a reader at the old door ([`evidence/benchmark.json`](../evidence/benchmark.json)):

- **Wrong Door door sign:** <!-- claim:benchmark#details.counts.wrong_door.correct -->64<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> correct, all <!-- claim:benchmark#details.counts.wrong_door.direct -->64<!-- /claim --> at the door itself (<!-- claim:benchmark#details.counts.wrong_door.individual_direct -->17<!-- /claim --> individual directions, <!-- claim:benchmark#details.counts.wrong_door.grouped_direct -->29<!-- /claim --> shared track notices, <!-- claim:benchmark#details.counts.wrong_door.not_listed_direct -->18<!-- /claim --> no-longer-listed notices; not-listed does not prove cancellation).
- **Final timetable by session ID:** <!-- claim:benchmark#details.counts.timetable_by_id.correct -->46<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> correct, <!-- claim:benchmark#details.counts.timetable_by_id.missing -->18<!-- /claim --> missing.
- **Final timetable by exact old title:** <!-- claim:benchmark#details.counts.title_exact.correct -->42<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> correct, <!-- claim:benchmark#details.counts.title_exact.missing -->22<!-- /claim --> missing, <!-- claim:benchmark#details.counts.title_exact.ambiguous -->0<!-- /claim --> ambiguous.
- **Now-and-next door sign:** <!-- claim:benchmark#details.counts.current_only.correct -->3<!-- /claim --> of <!-- claim:benchmark#details.rows -->64<!-- /claim --> correct, <!-- claim:benchmark#details.counts.current_only.missing -->61<!-- /claim --> missing.

The archive comparison measures displayed directions. Attendance was not measured. Separately, the synthetic history study (`python tools/history_study.py`) tests 9 controlled scenarios kept apart from FOSDEM 64: `final_only` (2 direct, 1 fallback, 5 missing, 1 wrong, 0 phantom), `first_and_final` (6 direct, 1 fallback, 2 missing, 0 wrong, 0 phantom), and `full_history` (8 direct, 1 fallback, 0 missing, 0 wrong, 0 phantom).

## Three hours on one laptop

> Twenty scripted doors polled the server **<!-- claim:soak_8624d0b#summary.total_polls -->49,065<!-- /claim --> times** through **<!-- claim:soak_8624d0b#summary.changes -->30<!-- /claim --> publications** and **<!-- claim:soak_8624d0b#summary.restarts -->2<!-- /claim --> restarts**. Every publication survived (<!-- claim:soak_8624d0b#lost_publications -->0<!-- /claim --> lost). Across **<!-- claim:soak_8624d0b#summary.comparisons -->49,340<!-- /claim --> comparisons** with the independent model, the run recorded **<!-- claim:soak_8624d0b#summary.oracle_disagreements -->0<!-- /claim --> disagreements, <!-- claim:soak_8624d0b#summary.invariant_failures -->0<!-- /claim --> invariant failures and <!-- claim:soak_8624d0b#summary.errors -->0<!-- /claim --> request errors**.

Record: [`evidence/soak_8624d0b.json`](../evidence/soak_8624d0b.json) (commit `8624d0b`, before later writer-lock changes). Full details (serial polling, concurrent laptop use, per-sample percentiles, memory trend, database growth, 60 volunteer events, and three timing-boundary agreements) appear under [Historical machine evidence](#historical-machine-evidence). The short smoke drill (`tools/soak.py --smoke`) and the 1-minute concurrent load check ([`evidence/load.json`](../evidence/load.json)) are separate checks.

## Run history

| Run | Commit | Duration | Outcome | Record |
|---|---|---|---|---|
| 3-hour soak (corrected harness) | `8624d0b` | 3.00 h (10,802.18 s) | **Passed** — <!-- claim:soak_8624d0b#summary.total_polls -->49,065<!-- /claim --> polls, <!-- claim:soak_8624d0b#summary.changes -->30<!-- /claim --> changes, <!-- claim:soak_8624d0b#summary.restarts -->2<!-- /claim --> restarts, <!-- claim:soak_8624d0b#summary.errors -->0<!-- /claim --> errors, <!-- claim:soak_8624d0b#summary.invariant_failures -->0<!-- /claim --> invariant failures, <!-- claim:soak_8624d0b#summary.oracle_disagreements -->0<!-- /claim --> oracle disagreements, <!-- claim:soak_8624d0b#summary.boundary_agreements -->3<!-- /claim --> boundary agreements | [`evidence/soak_8624d0b.json`](../evidence/soak_8624d0b.json) |
| 6-hour soak (strict prior harness) | `aaaa06e` | 6.00 h (21,602.15 s) | **Failed** — 113,794 polls, 42 changes, 5 restarts, 1 timeout error, 2 timing-window oracle disagreements, 0 invariant failures | [`evidence/history/soak_aaaa06e.json`](../evidence/history/soak_aaaa06e.json) |
| Overnight soak (Windows Update restart) | `bf066b4` | 5 h 39 min of 9 h | **Interrupted** — ended by an OS restart; 11 recorded harness errors and 3 unresolved oracle disagreements (texts lost) | See [RESULTS](RESULTS.md) and [LIMITS](LIMITS.md) |

## Browser and phone checks

One owner observation on a real phone used the shared preset; emulated profiles, single-page PDF renders, and camera scans are distinct checks.

> **Phone over mobile data.** On a repeat visit in Chrome, the owner estimated just over two seconds from page load to Ready.
>
> **Screen-to-phone QR.** The owner scanned the sheet displayed on the laptop. The phone opened UD2.218A at update 3, marked unavailable from 10:30 to 11:00, with Spegel directed to UB5.132 and The state of Go to UD2.120 at 10:30.

The QR code opens a matching preset in a separate browser; it does not synchronize the laptop's edits.

- **Accessibility and phone profiles (21 Dec 2026, Windows):** Chromium and Playwright WebKit passed accessible-name, contrast, and sign-size assertions on the loopback app and the local live landing page. In both engines, the Pixel 7 and iPhone 13 profiles rendered the door sign, sent a volunteer sheet report by touch, and resolved the archived Swift ticket against the native loopback app.
- **Browser suites by run:**
  - `dce30fc` ([run `50515812145`](https://github.com/Krishiv1611/wrong_door/actions/runs/50515812145), before `e2e-live` was added): Chromium 40/40 pass, WebKit 40/40 pass, Firefox 38/40 pass (two informational failures retained below).
  - Historical Firefox failures (left informational in `50515812145`): `tests.e2e.test_e17.BrowserE17.test_e17` (`AssertionError: Locator expected to have text 'All doors done' Actual value: Not done yet`, line 141, while `wall-frame` iframes re-poll after restart) and `tests.e2e.test_e17.BrowserE17.test_naive_board_says_closed_too_early` (`AssertionError: Locator expected to contain text 'would call this incident closed now' Actual value: Naive board: open · Wrong Door: open (they agree right now).`, line 715, after opening the `Print sheet` popup).
  - Live demo browser coverage (`tests.e2e.test_live.LiveDemo`): current unittest discovery finds 21 tests. Three call the Chromium-only worker-stop helper (`ServiceWorker.stopAllWorkers`) and skip on Firefox and WebKit. Real Safari on macOS/iOS has not been tested.

## Distribution checks

- **GitHub Pages:** deployed via `.github/workflows/pages.yml` at `https://krishiv1611.github.io/wrong_door/` (`live: true` confirmed via `build.json`).
- **Release download:** public repository HTTP `200`, current distribution at [latest release](https://github.com/Krishiv1611/wrong_door/releases/latest) (earlier milestone [`v0.1.0`](https://github.com/Krishiv1611/wrong_door/releases/tag/v0.1.0) preserved).

## Scope summary

| Check | Status | Details |
|---|---|---|
| Paper on physical sheets | PDF rendered, not printed | A4 and Letter single-page PDFs checked and QR decoded from image ([`tests/e2e/test_print.py`](../tests/e2e/test_print.py)); owner scanned from screen above. See [LIMITS](LIMITS.md). |
| Venue LAN pairing (`--lan`) | Loopback and emulation only | No venue Wi-Fi or second device tested. See [SETUP_AT_A_VENUE](SETUP_AT_A_VENUE.md) and [LIMITS](LIMITS.md). |
| Human study / outside schedule (O1) | Not run | No comprehension study, first-user test, or outside organizer schedule. See [LIMITS](LIMITS.md). |
| Independently sealed held-out cases | Zero sealed cases | Runner ready in [`heldout/README.md`](../heldout/README.md). |
| Fresh clone on other OSes | Automated in CI | `readme-cold-run` runs extracted README commands on Linux, Windows, and macOS. |

## Release readiness

In a clean checkout with a Pages build for the same commit, set `WRONGDOOR_LIVE_SITE` to the parent of the built `wrong_door/` directory. Run `python tools/release_check.py --record-tests` to record the full unit and Chromium desk and live browser runs. Run `python tools/release_check.py` to recheck readiness using that recorded output. The latest local result is written to `evidence/scratch/release-check.txt`.

## Automated checks

- **Full local scorecard** (`python -m wrongdoor verify --full --record`). Measured clean code commit <!-- claim:unit#commit -->fd0e0e1fc4a3b9e12a6cc3bd495134db544ee3a9<!-- /claim -->. The unit section recorded <!-- claim:unit#counts.passed -->435<!-- /claim --> passed, <!-- claim:unit#counts.failed -->0<!-- /claim --> failed, and <!-- claim:unit#counts.skipped -->0<!-- /claim --> skipped (of <!-- claim:unit#counts.automated -->435<!-- /claim -->; that skip was the optional video check before the YouTube link was added). The security section passed <!-- claim:security#counts.passed -->11<!-- /claim --> of <!-- claim:security#counts.automated -->11<!-- /claim --> in <!-- claim:security#counts.seconds -->138.03<!-- /claim --> s.
- **Planner differential check:** [`evidence/differential.json`](../evidence/differential.json) against an independent brute force.
- **Playwright browser suite** ([`tests/e2e/test_e17.py`](../tests/e2e/test_e17.py): `WRONGDOOR_E2E=1 python -m unittest discover -s tests/e2e -t . -v`): covers plain HTTP volunteer flow, stale previews, serialized sign polling, durable drill milestones, responsive viewports (320/390/420/1024/1366), 200% zoom, 35 doors, focus persistence, and all 64 historical sign lines.

## Replayed and simulated checks (`simulated: true` in evidence JSON)

- **CS01 closure sweep (`evidence/sweep.json`):** 455 simulated closures covering each room and half-hour where a session began on FOSDEM 2025 Saturday (A), with 80%-of-room assumed demand, 3 repetitions; every returned plan validated in every repetition, variable cases reported explicitly.
- **SEQ01 / SEQ02 (`evidence/sequences.json`):** 1,000 seeded 40-step sequences (160,000 simulated freshness door-steps and 40,000 four-door closure steps) against the independent oracle and naive desk baseline.
- **Report ordering:** SEQ01 compares randomized observations to the independent oracle at every step. The E17 replay exercises both recovery orders after the old sheet goes up.
- **LD01 load check (`evidence/load.json`):** 50 simulated headless doors on one machine, reporting GET latency, full cycle latency, publish-to-counted latency from the SQLite `receipts` ledger, and missed polls.
- **E17 HTTP & crash drills (`evidence/e17_http.json`, `evidence/drills.json`):** deterministic HTTP drill, 50 seeded crash runs over 4 fault hooks (`before_commit`, `after_commit_before_response`, `mid_receipt`, `mid_sheet_event`), and an overlapping publish-lost-reply + volunteer sheet-post restart reconciliation test ([`tests/test_drills.py`](../tests/test_drills.py)).
- **Deterministic smoke soak (`tools/soak.py --smoke`):** real subprocess server exercising publish, sheet post/removal, forced restart, polling, invariant checks, and oracle agreement with token redaction and strict failure checks ([`tests/test_soak.py`](../tests/test_soak.py)). Not a multi-hour soak.
- **Two-branch static replay & checker (`tools/build_pages.py`, `tools/check_trace.py`):** records real HTTP states for both recovery orders (`reconnect_first` and `remove_first`) with zero exported secrets; [`tools/check_trace.py`](../tools/check_trace.py) (standard library only, zero Wrong Door imports) verifies internal consistency from `observations` alone ([`tests/test_check_trace.py`](../tests/test_check_trace.py)).
- **Standalone diagnostic commands (run separately, not part of `verify --full`):**
  - *Incident parity:* `python tools/parity.py --site <site>` compares the local desk, live demo, and replay at the same four checkpoints, checks the printed sheet's ID and update against the sheet that later becomes stale, and submits a stale preview to both servers.
  - *Input validation corpus:* `python tools/attack.py --seed 1 --n 4000` checks CSV and frab XML import, re-import sequences, HTTP dispatch, and user-supplied plans against a disposable event, recording a digest, expected verdict, and named reason per outcome.
  - *Schedule scale:* `python tools/scale.py --doors all --minutes 10` loads the full 30 January FOSDEM schedule, repairs the first occupied half-hour in the Saturday room with the most talks, and runs a scripted loopback sign for each archived room.

## CI

Latest runs: [GitHub Actions (`ci.yml`)](https://github.com/Krishiv1611/wrong_door/actions/workflows/ci.yml) on `main`.

<details>
<summary>Recorded CI milestones</summary>

- `1c02935` ([run `50774922107`](https://github.com/Krishiv1611/wrong_door/actions/runs/50774922107), `success`): 17/17 jobs passed after re-running queue-cancelled `readme-cold-run (macos-latest)`.
- `a810ce0` ([tag `v0.1.0` run `50780040678`](https://github.com/Krishiv1611/wrong_door/actions/runs/50780040678), `success`): 17/17 jobs passed.
- `a810ce0` ([`main` run `50779915514`](https://github.com/Krishiv1611/wrong_door/actions/runs/50779915514), `failure`): `test (ubuntu-latest, 3.14)` failed `chaos` (`head 29, last accepted 28` after a lost publish reply) and `readme-cold-run (windows-latest)` failed `security` (`test_fuzz_after_load_is_stable`, `19 != 0 : round 2: timed out`, `load p95 2883.88 ms`). Both were addressed on `main` (preview reuse on publish retry in `wrongdoor/chaos.py`; `Server.request_queue_size = 128` in `wrongdoor/web.py`).
- `dce30fc` ([run `50515812145`](https://github.com/Krishiv1611/wrong_door/actions/runs/50515812145), `success`, 3m39s): earlier baseline before `e2e-live` was added.
- `50503486605` (`efb8a23`, cancelled), `50506175060` (`68b35a2`, `success`), `50515039876` (`0261ac2`, `failure`, fixed in `dce30fc`): prior history kept in GitHub Actions.

</details>

## Historical machine evidence

| Record | Measured commit | Scope |
|---|---|---|
| [`evidence/soak_8624d0b.json`](../evidence/soak_8624d0b.json) | `8624d0bf7f64ffd7a90cae912342e4fcf3bbc870` | Owner-run scripted soak before the server writer lock changed |

### Soak run (`evidence/soak_8624d0b.json`, commit `8624d0b`)

Run at commit `8624d0b` (`complete=True`, `passed=True`).
All actors are scripted or simulated on one machine with serial polling. Other development work used the same laptop during part of the run, so the latency figures include that load.

- Duration: achieved 3.00 h (10802.18 s) vs planned 3.00 h (10800 s)
- Shape: 20 doors, 30 changes, 2 restarts, 60 volunteer events
- Polls and errors: 49,065 total polls, 0 errors, 0 invariant failures, 0 oracle disagreements, 0 failed state reads, 0 lost publications
- Independent comparisons: 49,340
- Per-sample percentiles (not global): p50 median 107.35 ms, worst 135.62 ms; p95 median 138.97 ms, worst 182.92 ms
- Server memory: 30.6 MB at the start, 27.2 MB at the end, peak 45.6 MB; trend +2.22 MB per hour over 180 samples (a trend, not a leak verdict)
- Screen states that matched the oracle only at the start of the 0.2 s state read (an age crossed 8 s or 30 s during it): 3
- Database size: 0.391 MB -> 33.918 MB
- Log: `soak-3h.log` (186 lines)

### Soak run (archived: `evidence/history/soak_aaaa06e.json`, commit `aaaa06e`)

Indexed in [`evidence/history/INDEX.json`](../evidence/history/INDEX.json) as a failed historical run (kept byte-for-byte; never satisfies a current release gate).

**Soak issue: runner reported passed=False; dirty git tree; 1 error; 2 oracle disagreements; first failure: S01: timed out; unexplained request errors: 1; oracle disagreements: 2.**

Run at commit `aaaa06e` (`complete=True`, `passed=False`).
All actors are scripted or simulated on one machine with serial polling.

`dirty: true` in this file means only the soak's own output: the run wrote its report into `soak-out/` inside the clone it ran from, which git lists as untracked. In that clone, `git status --short` shows `?? soak-out/` and no tracked file changed, so the soaked code is exactly `aaaa06e` (checked 21 Dec 2026). `tools/soak.py` no longer counts its own output folder from commit `8624d0b` on. The two oracle disagreements are explained in [LIMITS](LIMITS.md#soak-harness-change-after-the-6-hour-run-21-dec-2026).

- Duration: achieved 6.00 h (21602.15 s) vs planned 6.00 h (21600 s)
- Shape: 20 doors, 42 changes, 5 restarts
- Polls and errors: 113,794 total polls, 1 errors, 0 invariant failures, 2 oracle disagreements, 0 failed state reads
- Per-sample percentiles (not global): p50 median 79.41 ms, worst 99.30 ms; p95 median 105.12 ms, worst 133.19 ms
- Server memory: 30.3 MB at the start, 60.8 MB at the end, peak 61.2 MB; trend +6.72 MB per hour over 360 samples (a trend, not a leak verdict)
- Database size: 0.391 MB -> 76.840 MB
- Log: `soak-6h.log` (374 lines)

### Prior author-run manual browser notes (19 Dec, Task 11–12)

Earlier Chromium browser-pane notes from Tasks 11–12 remain in git history; they predate the Endurance finish plan and are superseded by the E6 checks and Playwright suite.

---

Next: [Claims index](CLAIMS.md) · [Testing and planted faults](TESTING.md) · [Operating limits](LIMITS.md) · [Back to README](../README.md)
