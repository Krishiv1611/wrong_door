# Build log

One entry per gate: time (IST), commit SHA, verification source, and notes or failures.

Wrong Door was built by one person (early planning documents removed in `71e8b73` came from a multi-builder template and referenced roles that never existed).

| Gate | Time | SHA | Verification source | Failed / notes |
|---|---|---|---|---|
| Kickoff | Fri 18 Dec 23:30 | — | — | Repository created after kickoff (first commit 18:01 UTC). |
| G1 (L0) | Fri 18 Dec ~23:59 | `2d6ceef` | Author check only: `python -m wrongdoor` served the desk and a sign; a sign in Chromium rendered the stored card and 4 receipts were counted | CI was not connected until Task 10. |
| CI | Sat 19 Dec 00:00 | `570a6ea` | GitHub Actions run `50360018263`: 6/6 jobs green (ubuntu, windows, macos × Python 3.10, 3.13) | — |
| G2 (L1) | — | — | No independent Windows trial recorded. | Original L1 checklist covered preview → pause B → publish → B outstanding → reconnect, R01, R07, and one invalid edit. |
| SOAK01 | — | `s2` tag | Superseded plan; see [Run history](EVIDENCE.md#run-history). | An early 2-minute smoke run passed (2 restarts, 5 publications, 0 lost, 0 oracle disagreements). |
| CI paused | Sat 19 Dec ~11:30 | `7761d19` | GitHub Actions was temporarily disabled at the owner's request (90% of account minutes used). | Re-enabled in later milestones below. |
| L3 + L4 | Sat 19 Dec afternoon | see git log | Author and automated checks: manual changes, import, re-import, demand prompt, no-screen doors, static site, LAN pairing, FOSDEM history, benchmark, sweep, round trip, API doc, tamper check, R21 | No non-author walkthrough recorded. |
| Endurance finish (T0, Lanes A–D, E1–E3) | Sat 19 Dec | see git log | Agent/automated checks (unit + 27 Playwright E2E + `verify` sections) | Physical checks deferred to venue/owner list in [EVIDENCE](EVIDENCE.md#scope-summary). |
| Contract change: V3 S1 physical cover | Sat 19 Dec | `a820803` | Automated regression (`PhysicalScreenCoverTests`) | A polling browser behind a physical cover previously cleared `screen_off_confirmed`. Added distinct persistent `screen_states.state` values `'covered'` and `'restored'`; legacy `'off'` stays readable with auto-clear on post-off receipts ([CONTRACTS](CONTRACTS.md)). |
| Revised V4 hardening (W1–W5, G1–G5) | Sun 20 Dec | `4f2fc7f`..`7ba3332` | Agent/automated checks | Overnight soak at `bf066b4` ended at 5 h 39 min of 9 h (Windows Update restart; 11 errors, 3 oracle disagreements, texts lost). See [Failures that changed the design](RESULTS.md) for bug fixes and regressions. |

## Later milestones

- **CI re-enabled & public release `v0.1.0`:** [`v0.1.0`](https://github.com/Krishiv1611/wrong_door/releases/tag/v0.1.0) at `a810ce0` passed CI run [`50780040678`](https://github.com/Krishiv1611/wrong_door/actions/runs/50780040678) (17/17 jobs). GitHub Pages deploys via `.github/workflows/pages.yml`.
- **Three-hour soak (`8624d0b`):** completed 3.00 h with 49,065 polls, 30 changes, 2 restarts, 0 errors, and 0 oracle disagreements; earlier 6-hour (`aaaa06e`) and overnight (`bf066b4`) attempts remain in [Run history](EVIDENCE.md#run-history).
- **Verified scorecard (`baa2c34` / `738baa9`):** `verify --full --record` passed all 16 sections (`evidence/*.json`); CI run [`50802175790`](https://github.com/Krishiv1611/wrong_door/actions/runs/50802175790) passed.
- **Owner phone observations (21 Dec 2026):** mobile-data repeat visit and laptop-screen QR scan recorded in [Browser and phone checks](EVIDENCE.md#browser-and-phone-checks).

---

Next: [AI use](AI.md) · [Failures that changed the design](RESULTS.md) · [Evidence](EVIDENCE.md) · [Back to README](../README.md)
