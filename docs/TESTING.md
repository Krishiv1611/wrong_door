# Testing

## Test doubles

No test replaces the server, the database or the planner with a stand-in. Every test that talks to Wrong Door
talks to the real code; the end-to-end, drill and soak tests start a real server process. The only doubles are
deliberate faults: each forces one exact failure that real code cannot be made to produce on demand, so a test
can prove the failure is caught. `tests/test_code_quality.py` fails if a test file adds a double without updating
this table (the count is the number of `patch(...)`, `patch.object(...)` and `MagicMock(...)` uses in the file).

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
| `tests/test_sweep.py` | 2 | The planner returns an invalid plan, then different answers on repeats, to prove the sweep's validator and variability report catch them (the real planner never does either) |
| `tests/test_web.py` | 1 | `socket.getfqdn` raises if called, to prove the server never makes the slow lookup that stalled macOS CI |

The 12 planted bugs used by `tests/test_mutations.py`, `python -m wrongdoor chaos --unsafe` and the judge command
live in `tools/sabotage_catalogue.py` (each switches one safety rule off; `python tools/sabotage_catalogue.py list`).
