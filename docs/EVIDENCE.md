# Evidence

The scorecard and generated claim values come from the clean-commit JSON under `evidence/`. Browser checks and measurements from separate commands are identified alongside the relevant run.

## Release readiness

In a clean checkout with a Pages build for the same commit, set `WRONGDOOR_LIVE_SITE` to the parent of the built `wrong_door/` directory. Run `python tools/release_check.py --record-tests` to record the full unit and Chromium desk and live browser runs. Run `python tools/release_check.py` to recheck readiness using that recorded output. The latest local result is written to `evidence/scratch/release-check.txt`.

## Automated checks

- **Full local scorecard** (`python -m wrongdoor verify --full --record`). Measured clean code commit <!-- claim:unit#commit -->b18b774f4c068d2e4ec5a9936e8f40e7beea331b<!-- /claim -->. The unit section passed <!-- claim:unit#counts.passed -->427<!-- /claim --> of <!-- claim:unit#counts.automated -->428<!-- /claim --> checks. The security section passed <!-- claim:security#counts.passed -->11<!-- /claim --> of <!-- claim:security#counts.automated -->11<!-- /claim --> in <!-- claim:security#counts.seconds -->174.54<!-- /claim --> s.
- Planner differential check against an independent brute force (`evidence/differential.json`).
- Playwright browser suite (`tests/e2e/test_e17.py`: `WRONGDOOR_E2E=1 python -m unittest discover -s tests/e2e -t . -v`), covering plain HTTP volunteer flow, stale previews, serialized sign polling, durable drill milestones, responsive viewports (320/390/420/1024/1366), 200% zoom, 35 doors, focus persistence, and all 64 historical sign lines.

## Replayed and simulated checks (`simulated: true` in evidence JSON)

- **CS01 closure sweep (`evidence/sweep.json`):** 455 room-slot closures on FOSDEM 2025 Saturday (A), simulated closures and 80%-of-room assumed demand, 3 repetitions, every returned plan validated in every repetition, variable cases reported explicitly.
- **SEQ01 / SEQ02 (`evidence/sequences.json`):** 1,000 seeded 40-step sequences (160,000 simulated freshness door-steps and 40,000 four-door closure steps; not people) against an independent oracle and naive desk baseline (starts unknown).
- **Report ordering:** SEQ01 compares randomized observations to the independent oracle at every step. The E17 replay exercises both recovery orders after the old sheet goes up. The checks cover sampled orderings and both recorded E17 recovery orders.
- **LD01 load check (`evidence/load.json`):** 50 simulated headless doors on one machine, reporting GET latency, full cycle latency, publish-to-counted latency from the SQLite `receipts` ledger, and missed polls.
- **E17 HTTP & crash drills (`evidence/e17_http.json`, `evidence/drills.json`):** deterministic HTTP drill, 50 seeded crash runs over 4 fault hooks (`before_commit`, `after_commit_before_response`, `mid_receipt`, `mid_sheet_event`), and an overlapping publish-lost-reply + volunteer sheet-post restart reconciliation test (`tests/test_drills.py`).
- **Deterministic smoke soak (`tools/soak.py --smoke`):** real subprocess server exercising publish, sheet post/removal, forced restart, polling, invariant checks, and oracle agreement with token redaction and strict failure checks (`tests/test_soak.py`). Not a 6-hour soak.
- **Synthetic history study (`tools/history_study.py`):** 9 controlled scenarios strictly separate from FOSDEM 64 comparing `final_only` (2 direct, 1 fallback, 5 missing, 1 wrong, 0 phantom), `first_and_final` (6 direct, 1 fallback, 2 missing, 0 wrong, 0 phantom), and `full_history` (8 direct, 1 fallback, 0 missing, 0 wrong, 0 phantom).
- **Two-branch static replay & checker (`tools/build_pages.py`, `tools/check_trace.py`):** records real HTTP states for both recovery orders (`reconnect_first` and `remove_first`) with zero exported secrets; `tools/check_trace.py` (standard library only, zero Wrong Door imports) verifies internal consistency from `observations` alone (`tests/test_check_trace.py`).
- **Incident parity:** `python tools/parity.py --site <site>` compares the local desk, live demo and replay at the same four checkpoints. It also checks the printed sheet's ID and update against the sheet that later becomes stale, and submits a stale preview to both servers.
- **Input validation corpus:** `python tools/attack.py --seed 1 --n 4000` checks CSV and frab XML import, re-import sequences, HTTP dispatch and user-supplied plans against a disposable event. Each outcome records a digest, expected verdict and named reason.
- **Schedule scale:** `python tools/scale.py --doors all --minutes 10` loads the full 30 January FOSDEM schedule. It repairs the first occupied half-hour in the Saturday room with the most talks, then runs a scripted loopback sign for each archived room.
- **Historical benchmark (`evidence/benchmark.json`, `evidence/history.json`):** real FOSDEM 2025 30 Jan → final schedule changes across the 64 committed expected answers, scoring visible text with strict room, day, time, and outcome parsing across `current_only`, `timetable_by_id`, `title_exact`, and `wrong_door` (17 individual redirects, 29 shared track notices, 18 removed talks).

## CI

- **Latest runs:** see [GitHub Actions (`ci.yml`)](https://github.com/Krishiv1611/wrong_door/actions/workflows/ci.yml) on `main`.
- **Recorded milestones:**
  - `1c02935` ([run `50774922107`](https://github.com/Krishiv1611/wrong_door/actions/runs/50774922107), `success`): 17/17 jobs passed after re-running queue-cancelled `readme-cold-run (macos-latest)`.
  - `a810ce0` ([tag `v0.1.0` run `50780040678`](https://github.com/Krishiv1611/wrong_door/actions/runs/50780040678), `success`): 17/17 jobs passed.
  - `a810ce0` ([`main` run `50779915514`](https://github.com/Krishiv1611/wrong_door/actions/runs/50779915514), `failure`): `test (ubuntu-latest, 3.14)` failed `chaos` (`head 29, last accepted 28` after a lost publish reply) and `readme-cold-run (windows-latest)` failed `security` (`test_fuzz_after_load_is_stable`, `19 != 0 : round 2: timed out`, `load p95 2883.88 ms`). Both investigated and addressed on `main` (preview reuse on publish retry in `wrongdoor/chaos.py`; `Server.request_queue_size = 128` in `wrongdoor/web.py`).
  - `dce30fc` ([run `50515812145`](https://github.com/Krishiv1611/wrong_door/actions/runs/50515812145), `success`, 3m39s): earlier baseline before `e2e-live` was added.
  - `50503486605` (`efb8a23`, cancelled), `50506175060` (`68b35a2`, `success`), `50515039876` (`0261ac2`, `failure`, fixed in `dce30fc`): prior history kept in GitHub Actions.

## Browsers

- **Accessibility and phone profiles (21 Dec 2026, Windows):** Chromium and Playwright WebKit passed accessible-name, contrast and sign-size assertions on the loopback app and the local live landing page. In both engines, the Pixel 7 and iPhone 13 profiles ran against the native loopback app. They rendered the door sign, sent a volunteer sheet report by touch and resolved the archived Swift ticket. The owner's mobile-data visit and camera scan have not been recorded.

- **Chromium (`e2e (chromium)`, blocking):** 40/40 pass on CI (`50515812145`) and locally on Windows.
- **WebKit (`e2e (webkit, informational)`):** 40/40 pass on CI (`50515812145`).
- **Firefox (`e2e (firefox, informational)`):** 38/40 pass on CI (`50515812145`). Two tests failed (left informational):
  - `tests.e2e.test_e17.BrowserE17.test_e17`: `AssertionError: Locator expected to have text 'All doors done' Actual value: Not done yet` (line 141, after stopping and restarting the server while `wall-frame` iframes re-poll).
  - `tests.e2e.test_e17.BrowserE17.test_naive_board_says_closed_too_early`: `AssertionError: Locator expected to contain text 'would call this incident closed now' Actual value: Naive board: open · Wrong Door: open (they agree right now).` (line 715, after opening the `Print sheet` popup).

## Manual and physical checks

Wrong Door is a solo project. The owner has one laptop (Windows 11) and one phone, and no second machine, LAN,
printer or test participants. Each check below says what was possible, what replaced it, and what was not done.
Nothing here is claimed until its result is recorded.

| Check | Status | What was done instead, or why not |
|---|---|---|
| Phone paired over a venue LAN (`--lan`): door sign, volunteer post/remove, Wi-Fi drop and retry | **Not possible** (no LAN or second device) | Android and iPhone browser profiles emulated on loopback (`tests/e2e/test_mobile.py`); no real phone paired as a sign or volunteer |
| Real phone opens the live demo over mobile data | Pending (owner, after the repo and Pages are public) | Phone model, browser, time to "Ready" and anything that failed will be recorded here as reported |
| Real phone camera scans a sheet's QR code | Pending (owner; from the laptop screen, no printer) | The QR is already decoded from a rendered image (`tests/e2e/test_print.py`); the camera result will be recorded as reported |
| Printed sheet on paper | **Not possible** (no printer) | A4 and Letter PDFs rendered by Chromium and checked: one page, nothing past the edge (`tests/e2e/test_print.py`) |
| First-time user / blind comprehension test | **Not run** (no participants) | None; no claim about how people read the signs |
| Held-out cases by a non-author | **Not run** (no second person) | None; see `heldout/README.md` |
| Fresh clone and release ZIP on a second machine | **Not possible** (one laptop) | CI job `readme-cold-run` runs every README command on a fresh checkout on Linux, Windows and macOS |
| Explaining every part without notes | Owner's own check | `docs/WALKTHROUGH.md` is the study guide; no claim that a review happened beyond `docs/AI.md` |
| Soak | Overnight run at `bf066b4`: 5 h 39 min of 9 h, ended by a Windows Update restart (11 harness errors, 3 oracle disagreements not reproduced). Six-hour run at `aaaa06e`: archived as failed historical evidence in [`evidence/history/soak_aaaa06e.json`](../evidence/history/soak_aaaa06e.json) | 3-hour run at `8624d0b` with the corrected harness: **passed**, 3.00 h, 0 errors, 0 oracle disagreements, 0 invariant failures, 2 restarts ([`evidence/soak_8624d0b.json`](../evidence/soak_8624d0b.json), block above) |
| Anonymous GitHub access, Pages, release download | Verified | Repo HTTP `200`, Pages live at `https://krishiv1611.github.io/wrong_door/`, release [`v0.1.0`](https://github.com/Krishiv1611/wrong_door/releases/tag/v0.1.0) published |

## Historical machine evidence

| Record | Measured commit | Scope |
|---|---|---|
| `evidence/soak_8624d0b.json` | `8624d0bf7f64ffd7a90cae912342e4fcf3bbc870` | Owner-run scripted soak before the server writer lock changed |

### Soak run (`evidence/soak_8624d0b.json`, commit `8624d0b`)

run at commit 8624d0b (complete=True, passed=True).
All actors are scripted or simulated on one machine with serial polling. Other development work used the same laptop during part of the run, so the latency figures include that load.

- Duration: achieved 3.00 h (10802.18 s) vs planned 3.00 h (10800 s)
- Shape: 20 doors, 30 changes, 2 restarts
- Polls and errors: 49,065 total polls, 0 errors, 0 invariant failures, 0 oracle disagreements, 0 failed state reads
- Per-sample percentiles (not global): p50 median 107.35 ms, worst 135.62 ms; p95 median 138.97 ms, worst 182.92 ms
- Server memory: 30.6 MB at the start, 27.2 MB at the end, peak 45.6 MB; trend +2.22 MB per hour over 180 samples (a trend, not a leak verdict)
- Screen states that matched the oracle only at the start of the 0.2 s state read (an age crossed 8 s or 30 s during it): 3
- Database size: 0.391 MB -> 33.918 MB
- Log: `soak-3h.log` (186 lines)

**Soak issue: runner reported passed=False; dirty git tree; 1 error; 2 oracle disagreements; first failure: S01: timed out; unexplained request errors: 1; oracle disagreements: 2.**

### Soak run (archived: `evidence/history/soak_aaaa06e.json`, commit `aaaa06e`)

Indexed in [`evidence/history/INDEX.json`](../evidence/history/INDEX.json) as a failed historical run (kept byte-for-byte; never satisfies a current release gate).

run at commit aaaa06e (complete=True, passed=False).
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

## Not run yet (no claim is made)

- **Soak:** see the table and archived `evidence/history/soak_aaaa06e.json` block above (one partial overnight run at `bf066b4`; 6-hour run at `aaaa06e` finished `complete=True`, `passed=False`).
- **O1 (outside organizer's real schedule):** not run.
- **Held-out cases (`python -m wrongdoor heldout`):** no independently authored cases were sealed or run in this pass.
- **QR codes on printed sheets:** built from the specification with the standard library (`wrongdoor/qr.py`); tested against the published Reed-Solomon example and the format-information table, plus a decode of every size (`tests/test_qr.py`). A sheet carries a code only when it has an address a phone can reach (a public URL or `--lan`). No printer is available; the QR is decoded from a rendered image, and a real-phone scan from the screen is pending (table above).
- **GitHub Pages live URL:** deployed via `pages.yml` at `https://krishiv1611.github.io/wrong_door/` (`live: true` verified via `build.json`).
