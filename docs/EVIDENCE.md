# Evidence

The scorecard and generated claim values come from the clean-commit JSON under `evidence/`. Browser checks and measurements from separate commands are identified alongside the relevant run.

## Release readiness

In a clean checkout with a Pages build for the same commit, set `WRONGDOOR_LIVE_SITE` to the parent of the built `wrong_door/` directory. Run `python tools/release_check.py --record-tests` to record the full unit and Chromium desk and live browser runs. Run `python tools/release_check.py` to recheck readiness using that recorded output. The latest local result is written to `evidence/scratch/release-check.txt`.

## Automated checks

- **Full local scorecard** (`python -m wrongdoor verify --full --record`). Measured clean code commit <!-- claim:unit#commit -->dce30fc4ca08fc1432053f2c123196d01d954e12<!-- /claim -->. The unit section passed <!-- claim:unit#counts.passed -->366<!-- /claim --> of <!-- claim:unit#counts.automated -->366<!-- /claim --> checks. The security section passed <!-- claim:security#counts.passed -->10<!-- /claim --> of <!-- claim:security#counts.automated -->10<!-- /claim --> in <!-- claim:security#counts.seconds -->114.89<!-- /claim --> s.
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

- **Date (UTC):** 2026-12-19
- **Latest passing code commit:** `dce30fc` ([run `50515812145`](https://github.com/Krishiv1611/wrong_door/actions/runs/50515812145), `success`, 3m39s)
  - `test (ubuntu-latest, 3.10)`: pass
  - `test (ubuntu-latest, 3.12)`: pass
  - `test (ubuntu-latest, 3.14)`: pass
  - `test (windows-latest, 3.10)`: pass
  - `test (windows-latest, 3.12)`: pass
  - `test (windows-latest, 3.14)`: pass
  - `test (macos-latest, 3.10)`: pass
  - `test (macos-latest, 3.12)`: pass
  - `test (macos-latest, 3.14)`: pass
  - `verify`: pass
  - `e2e (chromium)`: pass (40/40)
  - `e2e (webkit, informational)`: pass (40/40)
  - `e2e (firefox, informational)`: fail (38/40; details under **Browsers** below; non-blocking)
- **Prior CI runs:**
  - `50503486605` (`efb8a23`, cancelled): exposed 3 defects fixed in `68b35a2` (drill directory outside `tempfile.gettempdir()`, post-hold auto-re-preview clearing `#publish-result`, and `socket.getfqdn()` 35 s stall per server bind on macOS).
  - `50506175060` (`68b35a2`, `success`, 3m29s): 11/11 blocking jobs + WebKit passed; Firefox failed during `apt-get update` with HTTP `403 Forbidden` from `packages.microsoft.com`.
  - `50515039876` (`0261ac2`, `failure`, 4m24s): 10/11 blocking jobs + WebKit passed; `test (windows-latest, 3.12)` failed in `wrongdoor/drillscript.py:_restart_check` (`expected closed after fresh post-restart reports`) due to sequential 4-door polling; fixed in `dce30fc` by polling concurrently in `_report_all` (regression test in `tests/test_check_trace.py`).

## Browsers

- **Accessibility and phone profiles (21 Dec 2026, Windows):** Chromium and Playwright WebKit passed accessible-name, contrast and sign-size assertions on the loopback app and the local live landing page. In both engines, the Pixel 7 and iPhone 13 profiles ran against the native loopback app. They rendered the door sign, sent a volunteer sheet report by touch and resolved the archived Swift ticket. The owner's mobile-data visit and camera scan have not been recorded.

- **Chromium (`e2e (chromium)`, blocking):** 40/40 pass on CI (`50515812145`) and locally on Windows.
- **WebKit (`e2e (webkit, informational)`):** 40/40 pass on CI (`50515812145`).
- **Firefox (`e2e (firefox, informational)`):** 38/40 pass on CI (`50515812145`). Two tests failed (left informational):
  - `tests.e2e.test_e17.BrowserE17.test_e17`: `AssertionError: Locator expected to have text 'All doors done' Actual value: Not done yet` (line 141, after stopping and restarting the server while `wall-frame` iframes re-poll).
  - `tests.e2e.test_e17.BrowserE17.test_naive_board_says_closed_too_early`: `AssertionError: Locator expected to contain text 'would call this incident closed now' Actual value: Naive board: open · Wrong Door: open (they agree right now).` (line 715, after opening the `Print sheet` popup).

## Manual and physical checks (Task E6 — team only)

Nothing is pre-filled here. Record who, when (UTC/IST), device/OS, outcome, and first wrong answer if any.

| Check | Who | When | Device / OS | Outcome | First failure / notes |
|---|---|---|---|---|---|
| Phone on trusted LAN (`--lan`): pair door, volunteer post/remove, Wi-Fi drop & retry | _pending_ | _pending_ | _pending_ | Not run | — |
| Blind retest (`BLIND_TEST_FINAL.md`, sheet `S-UD2.218A-2-01`, 4 characters; targets ≤30 s preview / ≤2 min completion) | _pending_ | _pending_ | _pending_ | Not run | — |
| 6-hour soak (`python tools/soak.py --hours 6 --doors 20 --out evidence/`) | _pending_ | _pending_ | _pending_ | Not run | — |
| Fresh clone + release ZIP on second machine (Windows + macOS or Linux) | _pending_ | _pending_ | _pending_ | Not run | — |
| Unprompted teammate explanation (solver min bound, receipt expiry, restart preservation) | _pending_ | _pending_ | _pending_ | Not run | — |
| Anonymous GitHub access, Pages check, release download, registration details | _pending_ | _pending_ | _pending_ | Not run | — |

### Prior author-run manual browser notes (19 Dec, Task 11–12)

Earlier Chromium browser-pane notes from Tasks 11–12 remain in git history; they predate the Endurance finish plan and are superseded by the E6 checks and Playwright suite.

## Not run yet (no claim is made)

- **SOAK01 (6 hours overnight):** not run. Only the deterministic smoke soak (`tools/soak.py --smoke`) ran.
- **O1 (outside organizer's real schedule):** not run.
- **Held-out cases (`python -m wrongdoor heldout`):** no independently authored cases were sealed or run in this pass.
- **QR codes on printed sheets:** built from the specification with the standard library (`wrongdoor/qr.py`); tested against the published Reed-Solomon example and the format-information table, plus a decode of every size (`tests/test_qr.py`). A sheet carries a code only when it has an address a phone can reach (a public URL or `--lan`). Scanning a printed sheet with a real phone: not done yet (manual check H6).
- **GitHub Pages live URL:** static bundle built and verified locally under `/wrong_door/` subpath; not published externally yet.
