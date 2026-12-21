# Testing

## Challenge a result in three tasks

1. **Run the eleven checks.** `python -m wrongdoor judge` exits `0` with `RESULT: ok (11/11)` after checking planning, both recovery orders, restart recovery, lost-reply retry, the independent auditor, the archived Swift swap, and the 12 planted-fault guards ([`tests/test_judge.py`](../tests/test_judge.py)).
2. **Walk reconnect-first, or compare both orders.** Run `python -m wrongdoor drill` or follow [Run the full incident locally](WALKTHROUGH.md#run-the-full-incident-locally) for the reconnect-first path (step 7 stays open with both redirects visible; step 8 closes only after the old sheet is reported removed). To compare both recovery orders, use the two-branch replay or `python -m wrongdoor judge` ([`tests/test_drills.py`](../tests/test_drills.py), [`tests/test_e17_http.py`](../tests/test_e17_http.py)).
3. **Run a deliberate fault.** `python -m wrongdoor chaos --seed 7 --duration 15 --unsafe double-receipt` plants a double-receipt bug in a real server; expect `CAUGHT` and exit `3` ([`tests/test_chaos.py`](../tests/test_chaos.py)).

The independent delivery model re-computes door coverage and incident closure directly from recorded observations without calling `wrongdoor/delivery.py` ([`tests/test_sequences.py`](../tests/test_sequences.py)).

## HTTP subprocess tests vs direct module tests

- **Real HTTP subprocess servers:** `tests/e2e/test_e17.py`, `tests/e2e/test_mobile.py`, `tests/e2e/test_print.py`, `tests/e2e/test_a11y.py`, `tests/test_drills.py`, `tests/test_chaos.py`, and `tests/test_soak.py` launch real `wrongdoor` server processes and speak HTTP over loopback.
- **Direct module and in-process tests:** planner differential tests (`tests/test_repair_differential.py`), schedule/view/delivery rules (`tests/test_schedule.py`, `tests/test_views.py`, `tests/test_delivery.py`), and the sequence oracle (`tests/test_sequences.py`) exercise the real Python modules directly with no stand-in database or planner.

## Planted faults

The 12 planted bugs used by [`tests/test_mutations.py`](../tests/test_mutations.py), `python -m wrongdoor chaos --unsafe`, and `python -m wrongdoor judge` live in [`tools/sabotage_catalogue.py`](../tools/sabotage_catalogue.py) (`python tools/sabotage_catalogue.py list`).

- **Dedicated guard tests:** catch **12 of 12** planted faults (`evidence/sabotage.json`).
- **Original short-run controls (before later additions):** the judge's incident-only checks caught **1 of 12** (`newest-only`), and a 15-second chaos run without the independent oracle caught **4 of 12** (`restart-ignored`, `fingerprint`, `sheet-code`, `double-receipt`).

## Test doubles

Tests that exercise Wrong Door run the real server, database, and planner rather than mocking them. The doubles below cover bundle fixtures, clock/timing controls, spies, and deliberate failure injection that real code cannot trigger on demand. `tests/test_code_quality.py` fails if a test file adds a double without updating this table (the count is the number of `patch(...)`, `patch.object(...)` and `MagicMock(...)` uses in the file).

| File | Count | What is forced, and why |
|---|---:|---|
| `tests/test_check_trace.py` | 1 | `drillscript._report_one` returns a wrong report, to prove the trace checker rejects it |
| `tests/test_hardening.py` | 1 | `secrets.randbelow` returns a chosen sequence, to force a pairing-code collision and prove the retry |
| `tests/test_hostile_http.py` | 1 | `delivery.incident_state` raises, to prove an internal error becomes a logged 500 with an id, never a crash |
| `tests/test_http_integration.py` | 2 | `delivery.incident_state` publishes mid-call, to force a race the desk must survive; `time.time` pinned, to test an exact clock boundary |
| `tests/test_live.py` | 6 | `build_pages.provenance_hashes` returns hashes for small fake files, so the bundle checks run without the 13 MB Pyodide download |
| `tests/test_release.py` | 2 | Injects checkout status and subprocess failures to verify the release gate rejects each failure independently |
| `tests/test_repair.py` | 1 | `_Planner.search` is interrupted after a solution, to prove an interrupted tie-break search does not claim the best margin |
| `tests/test_security.py` | 1 | `socket.connect` is spied on, to prove nothing in the code opens an outside connection |
| `tests/test_sequences.py` | 1 | `delivery._verdict` counts late receipts, to prove the sequence check catches that bug |
| `tests/test_soak.py` | 8 | A door's request fails, the oracle is forced to disagree, a reply says "late": each proves the soak records the fault. The server in these tests is real |
| `tests/test_static_site.py` | 1 | `Path.write_text` fails midway, to prove a half-written static site is never left behind |
| `tests/test_sweep.py` | 2 | The planner returns an invalid plan, then different answers on repeats, to prove the sweep's validator and variability report catch them |
| `tests/test_web.py` | 1 | `socket.getfqdn` raises if called, to prove the server never makes the slow lookup that stalled macOS CI |

---

Next: [Walkthrough](WALKTHROUGH.md) · [Evidence](EVIDENCE.md) · [Back to README](../README.md)
