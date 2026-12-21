# Build log

One entry per gate: time (IST), commit SHA, what a non-author verified, and what failed.

Early planning documents in the history (under `docs/superpowers/`, removed from the tree in `71e8b73`) were written from a template meant for several builders and mention members and roles that never existed. Wrong Door was built by one person.

| Gate | Time | SHA | Verified by a non-author | Failed / notes |
|---|---|---|---|---|
| Kickoff | Fri 18 Dec 23:30 | — | — | Repository created after kickoff (first commit 18:01 UTC). |
| G1 (L0) | Fri 18 Dec ~23:59 | 2d6ceef | Not yet by a non-author. Author check: `python -m wrongdoor` serves the desk and a sign; a sign in Chromium rendered the stored card and 4 receipts were counted | CI was not connected until Task 10 |
| CI | Sat 19 Dec 00:00 | 570a6ea | GitHub Actions run 50360018263: 6/6 jobs green (ubuntu, windows, macos × Python 3.10, 3.13) | — |
| G2 (L1) | pending | — | **Needs a non-author on a fresh Windows clone:** preview → pause B → publish → B outstanding → reconnect, then R01, R07 and one invalid edit | — |
| SOAK01 | pending (Sun 23:30) | s2 tag | **Owner action** (planned then; superseded, see docs/EVIDENCE.md): `git checkout s2 && python tools/soak.py --hours 6 --doors 20 --out evidence/`; read the JSON Monday 08:30. A 2-minute smoke run already passed (2 restarts, 5 publications, 0 lost, 0 oracle disagreements) | — |
| CI paused | Sat 19 Dec ~11:30 | 7761d19 | GitHub Actions disabled at the owner's request (90% of the account's minutes used). Re-enable with `gh workflow enable ci` | — |
| L3 + L4 | Sat 19 Dec afternoon | see git log | Author checks only: manual changes, import, re-import, demand prompt, no-screen doors, static site, LAN pairing, FOSDEM history, benchmark, sweep, round trip, API doc, tamper check, R21 | Non-author gates still pending |
| Endurance finish (T0, Lanes A–D, E1–E3) | Sat 19 Dec | see git log | Agent/automated verification only (unit + 27 Playwright E2E + `verify` sections); **human review and E6 physical checks still pending** | Final `verify --full --record` runs at Task F freeze |
| Contract change: V3 S1 physical cover | Sat 19 Dec | `a820803` | Automated regression (`PhysicalScreenCoverTests`); owner review pending | A polling browser behind a physical cover previously cleared `screen_off_confirmed`. Added distinct persistent `screen_states.state` values `'covered'` and `'restored'`; legacy `'off'` stays readable with auto-clear on post-off receipts (`docs/CONTRACTS.md`). |
| Revised V4 hardening (W1–W5, G1–G5) | Sun 20 Dec | `4f2fc7f`..`7ba3332` | Automated/agent verification only; physical LAN/phone, real Safari, non-author trial, and final soak pending | Overnight soak at `bf066b4` ended at 5 h 39 min of 9 h (Windows Update restart; 11 errors, 3 oracle disagreements, texts lost). Fixed volunteer draft pinning (`4f2fc7f`), archived ticket disambiguation (`7ccde65`), removed-talk UUID-to-title display + benchmark checks (`3ee81e5`), replay separation (`d24ffa9`), trace checker (`947c4c5`, `70512ce`), live demo preservation/install split (`c752de4`, `b97a1a0`), and half-open soak scheduler/fail-closed summary (`7ba3332`). |
