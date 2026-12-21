# Wrong Door walkthrough

## Run the full incident locally

You’re at the conference desk. Two people have tickets for the same room, printed from different schedules. Can you get both to their talks and prove the door is safe to leave?

**[Watch the demo (2:21)](https://youtu.be/s0yJDaNV5qk)** · overview, real FOSDEM data, live demo

Use **Python 3.10 or newer** and a desktop browser. Run `python --version` first. If your system uses `py -3` on Windows or `python3` on macOS/Linux, substitute that launcher throughout. The local app uses the Python standard library. Once you have the files, the drill works offline on one computer. No account, phone, printer or network setup is required.

### 1. Choose a setup

**Full evaluation (release ZIP or source checkout).** Download the release ZIP (`wrong-door-*.zip`) from the [latest release](https://github.com/Krishiv1611/wrong_door/releases/latest) and extract it into a writable folder containing `README.md`, `wrongdoor`, `tests` and `tools` — or clone the repository:

```text
git clone https://github.com/Krishiv1611/wrong_door.git
cd wrong_door
```

Run each command separately. Wait for it to finish before starting the next.

```text
python -m wrongdoor judge
python -m wrongdoor drill
```

Look for **RESULT: ok (11/11)**. The drill starts its own local server, walks through eight steps (reconnect-first) and restarts the process. Step 7 stays open with both redirects visible. Step 8 closes after the sheet comes down. The restart keeps update 3 and closes again after fresh reports. Both commands should exit 0. To retain the drill report, run `python -m wrongdoor drill --data-dir judge-report` with a fresh directory and open the printed report path.

**Single-file trial (`wrongdoor.pyz`).** Download `wrongdoor.pyz` (and `SHA256SUMS.txt` if verifying checksums) from the [latest release](https://github.com/Krishiv1611/wrong_door/releases/latest) into the same folder. Compare the digest from `Get-FileHash .\wrongdoor.pyz -Algorithm SHA256` in PowerShell with its line in `SHA256SUMS.txt` (or download both listed files to run `sha256sum -c SHA256SUMS.txt` on Linux / `shasum -a 256 -c SHA256SUMS.txt` on macOS). Stop if the digest differs. Run `python wrongdoor.pyz drill` or `python wrongdoor.pyz verify --sections benchmark`, then use `python wrongdoor.pyz --data-dir judge-desk` for step 2. Full 11-check `judge`, `chaos`, the independent auditor, and the complete test suite require the release ZIP or a source checkout.

### 2. Open a fresh practice desk

In terminal A, from the project root, start the source version below. Skip this command if the single-file server is already running.

```text
python -m wrongdoor --data-dir judge-desk
```

Use a new directory name for a clean exercise. Leave terminal A running. Open the entire desk URL printed there, including the private fragment after `#`. Keep that link private. Use the four-room practice event at update 1. In **Tools**, choose **Open door wall** if the wall is hidden. Wait for UD2.218A to show **Up to date**. Enable **Compare with a naive status board** before issuing any sheets.

### 3. Create the disagreement

1. On the wall, pause **UD2.218A**. Its button changes to **Resume**.
2. In **Tools**, find the example where **The state of Go** needs **340** seats. Click **Preview**. The proposed closure of UD2.120 should show **Fewest moves (proven)** and three moves. Click **Publish this change**. Confirm update 2 and that the paused door still shows update 1.
3. In the desk row for **UD2.218A**, select **Print sheet**. Keep the new tab open. Copy the ID `S-UD2.218A-2-01` and its four-character code. Cancel the print dialog if it appears. Issuing the sheet alone leaves the incident open.
4. Back at the desk, select **Lose a room…**. Choose **UD2.218A**, keep 10:30–11:00 and check **UD2.120** under **In the same update, reopen**. Choose **Preview the fix**. Verify Go returns to UD2.120, then **Publish this change**. Confirm update 3.
5. Choose **Tools → Open volunteer view**. Enter a practice name, the sheet ID and its code. Select **I put it up**. Expect **Recorded · this sheet is old · take it down**. Leave this tab open.
6. Resume **UD2.218A** on the wall. Wait for fresh reports. The sign now marks the room unavailable and directs **Spegel to UB5.132** and **The state of Go to UD2.120**, both at 10:30. The naive board would close. Wrong Door still says **Not done yet** because the update-2 sheet remains posted.
7. Return to the volunteer tab, confirm the same sheet, re-enter its code and choose **I took it down**. The desk should say **All doors done**. The schedule stays at update 3.

Note: the editable live preset (`?moment=old-sheet-up`) starts at recovery with the old sheet already posted. The recorded replay (`step=7`) shows the already-reconnected state right before the sheet comes down.

### 4. Check the real archive

Open a separate tab on the same local origin using the scheme, host and port printed in terminal A followed by `/history/ticket`. Choose Saturday 1 February 2025, room `K.4.401`, time `15:10` and title `Swift`. Two talks match. Choose the IoT talk to see its new time of 15:25. The Embedded Swift talk moved to 15:10. This lookup uses the archived schedules. The room-loss drill uses scripted changes.

### 5. Verify the history and challenge recovery

For the source checkout, open terminal B in the same project root. Use the directory name from step 2. Check the desk’s SQLite file while terminal A stays open.

```text
python tools/audit_db.py judge-desk/wrongdoor.db
```

Expect exit 0 for an intact history. In the practice desk, **Tools → Try to break the history** changes a copy and shows which row the auditor flags. The next commands use separate disposable servers. Run them individually.

```text
python -m wrongdoor chaos --seed 7 --duration 30
python -m wrongdoor chaos --seed 7 --duration 15 --unsafe double-receipt
```

The normal run should recover and exit 0. The second deliberately counts a receipt twice. Look for **CAUGHT** and exit **3**. Immediately check with `$LASTEXITCODE` in PowerShell, `echo %ERRORLEVEL%` in Command Prompt or `echo $?` in a POSIX shell. A different outcome deserves investigation. Save the seed and checklist. For a broader local scorecard, run `python -m wrongdoor verify --full` from source. See [Testing](TESTING.md) for optional development tools and browser automation.

### 6. Stop, resume or start over

Press **Ctrl+C** in terminal A to stop serving. Rerun the same command with the same directory to resume the saved event. Open the freshly printed desk link and let signs report again. For a clean run choose another unused directory. Keep earlier records intact.

| Symptom | Next action |
|---|---|
| Python cannot find wrongdoor | Check the interpreter version and run from the folder containing the wrongdoor package. For the bundle, run from the folder containing the downloaded file. |
| Port occupied | Append `--port 0` to the server command and use the newly printed address. |
| Desk access refused | Open the complete current desk URL from terminal A on the same computer. |
| Sheet or volunteer tab missing | Allow pop-ups for the local address, then retry. Check the sheet ID before reporting. |
| Incident stays open | Inspect the affected door rows for paused screens, expired reports or another old sheet. Resume the wall and use the exact sheet code from the correct tab. |

## Follow one change through the app

For route shapes and normative rules, read [API](API.md) (issued card vs preview, operator vs volunteer sheet paths, supervised restart) and [Contracts](CONTRACTS.md) (revision transitions, R01, half-open intervals, check codes, observation versions).

| Module | Responsibility and rule to explain | Test to read |
|---|---|---|
| [`model.py`](../wrongdoor/model.py), [`rules.py`](../wrongdoor/rules.py) | The event model represents rooms, sessions and intervals. The rules module centralizes timing and display settings. | [Schedule](../tests/test_schedule.py), [rules](../tests/test_rules.py) |
| [`formats/`](../wrongdoor/formats/), [`eventsetup.py`](../wrongdoor/eventsetup.py) | Imports turn frab XML and the CSV template into the schedule model. The organizer can start an event with a different set of rooms and settings. | [Formats](../tests/test_formats.py), [HTTP integration](../tests/test_http_integration.py) |
| [`schedule.py`](../wrongdoor/schedule.py) | Validate room availability, overlaps, seat requirements, room tags and whether sessions can still move. Event intervals are half-open so two adjacent sessions can share a room. | [Schedule](../tests/test_schedule.py) |
| [`repair.py`](../wrongdoor/repair.py), [`baselines.py`](../wrongdoor/baselines.py) | Search in increasing move count and distinguish a proven minimum from a result with weaker bounds. The baseline planners supply comparisons for the sweep. | [Independent brute force comparison](../tests/test_repair_differential.py), [casebook](../tests/test_casebook.py) |
| [`publish.py`](../wrongdoor/publish.py) | A preview binds the base revision and inputs. Publish rechecks those inputs and uses an idempotency key and one transaction to advance the head. | [Publishing](../tests/test_publish.py) |
| [`reimport.py`](../wrongdoor/reimport.py) | A new schedule revision preserves identifiable sessions and records what happened to older tickets, including removed talks. | [Re-import](../tests/test_reimport.py) |
| [`store.py`](../wrongdoor/store.py), [`anchor.py`](../wrongdoor/anchor.py) | SQLite stores revisions and delivery facts. The history chain orders rows across event tables; `anchor.key` lives beside the local database and the checkpoint copy leaves the machine. | [Store](../tests/test_store.py), [database audit](../tests/test_audit_db.py) |
| [`views.py`](../wrongdoor/views.py), [`history.py`](../wrongdoor/history.py) | Build directions from earlier revisions. When ticket details match multiple talks, present choices before giving a direction. | [Door views](../tests/test_views.py), [archived tickets](../tests/test_history.py) |
| [`delivery.py`](../wrongdoor/delivery.py) | Count a screen report only for an issued card in the current binding and epoch. Close only when all affected doors have current coverage and no stale sheet remains posted. | [Delivery](../tests/test_delivery.py), [seeded sequences](../tests/test_sequences.py) |
| [`sheets.py`](../wrongdoor/sheets.py), [`qr.py`](../wrongdoor/qr.py) | A sheet is tied to a door revision. Volunteer sheet actions require a check code and observation version; an operator at the desk can record removal with a reason. The QR encodes the URL supplied for the sheet. | [Sheet lifecycle](../tests/test_delivery.py), [QR encoding](../tests/test_qr.py), [rendered print view](../tests/e2e/test_print.py) |
| [`pairing.py`](../wrongdoor/pairing.py) | Redeem a short-lived, single-use code for the sign or volunteer role. Restart expires unused pairing codes. | [Pairing and hardening](../tests/test_hardening.py) |
| [`web.py`](../wrongdoor/web.py), [`httpbase.py`](../wrongdoor/httpbase.py), [route handlers](../wrongdoor/) | Dispatch each request to the public, desk, attendee or tools routes. Shared HTTP handling enforces origin, host, role and input limits. | [Dispatch](../tests/test_dispatch.py), [HTTP integration](../tests/test_http_integration.py) |
| [`__main__.py`](../wrongdoor/__main__.py), [`supervisor.py`](../wrongdoor/supervisor.py) | The usual server is a single process. The opt-in supervisor replaces a stopped child and keeps the database on disk. | [CLI](../tests/test_entrypoint.py), [supervisor](../tests/test_supervisor.py) |
| [`drill.py`](../wrongdoor/drill.py), [`drillscript.py`](../wrongdoor/drillscript.py), [`naive.py`](../wrongdoor/naive.py) | The teaching incident derives progress from the same delivery facts. The comparison desk tracks last-known screen reports without the production stale-paper rule. | [Drills](../tests/test_drills.py), [naive board](../tests/test_naive_board.py) |
| [`desk.js`](../wrongdoor/static/desk.js), [`desk-plan.js`](../wrongdoor/static/desk-plan.js), [`desk-incident.js`](../wrongdoor/static/desk-incident.js), [`desk-sheets.js`](../wrongdoor/static/desk-sheets.js) | The desk wires the planner, incident view, sheet reporting and organizer tools. The incident view renders the server's verdict. | [Desk browser flows](../tests/e2e/test_e17.py) |
| [`volunteer.js`](../wrongdoor/static/volunteer.js), [`sign-render.js`](../wrongdoor/static/sign-render.js) | Volunteer reports stay tied to the displayed observation. The sign renderer is shared with replay. | [Volunteer browser flows](../tests/e2e/test_e17.py), [replay frames](../tests/test_pages.py) |
| [`boot.js`](../pages_src/live/boot.js), [`sw.js`](../pages_src/live/sw.js), [`server.py`](../pages_src/live/server.py) | The browser loads the same Python package through Pyodide. SQLite state is saved to IndexedDB. A failed save keeps the prior committed exercise available. | [Live demo browser flows](../tests/e2e/test_live.py) |
| [`site.py`](../wrongdoor/site.py), [`build_pages.py`](../tools/build_pages.py), [`check_trace.py`](../tools/check_trace.py) | Build public pages and replay previous observations. The trace checker recomputes the recorded verdicts from the observations. | [Pages build](../tests/test_pages.py), [trace checker](../tests/test_check_trace.py) |
| [`verify.py`](../wrongdoor/verify.py), [`sweep.py`](../wrongdoor/sweep.py), [`benchmark.py`](../wrongdoor/benchmark.py), [`heldout.py`](../wrongdoor/heldout.py), [`loadgen.py`](../wrongdoor/loadgen.py) | Keep clean-commit evidence, simulated room closures, real archive answers, held-out inputs and scripted door polling reproducible. | [Claims](../tests/test_claims.py), [sweep](../tests/test_sweep.py), [archive benchmark](../tests/test_benchmark.py), [held-out loader](../tests/test_heldout.py) |
| [`judge.py`](../wrongdoor/judge.py), [`chaos.py`](../wrongdoor/chaos.py), [`soak.py`](../tools/soak.py) | Run a short independent scorecard, a seeded process-kill drill, or the separate long-running monitor. Recovery requires fresh reports after the epoch changes. | [Judge](../tests/test_judge.py), [chaos](../tests/test_chaos.py), [soak harness](../tests/test_soak.py) |
| [`tools/audit_db.py`](../tools/audit_db.py), [`tools/check_plan.py`](../tools/check_plan.py) | Recheck database history and plan validity with the standard library. The checker re-searches plans up to three moves and can certify larger minimums by counting forced moves. | [Database audit](../tests/test_audit_db.py), [plan checker](../tests/test_check_plan.py) |

## Three questions to practice

**Why does the desk stay open after the new update goes live?** A successful publish changes the schedule. The incident still needs evidence at the affected doors. The desk stays open if a relevant screen has no fresh counted report or qualifying current sheet, or if an older posted sheet remains anywhere. In the drill, let the screen reconnect first and watch the old sheet keep closure blocked until a volunteer reports its removal.

**What survives a restart, and what has to happen again?** The committed schedule, revisions and recorded observations remain in SQLite. The new process has a new epoch. Screens count again after they fetch and acknowledge cards issued in that epoch. A record of an old posted sheet survives, as does a confirmed physical screen cover. The guided drill and process-kill checks exercise those distinctions.

**How do you know the result is right?** The planner validates constraints and searches lower move counts before calling a repair minimal. The independent checker revalidates the result and, within its bound, the move count. Ticket lookup follows the archived versions and asks for the talk when the ticket is ambiguous. The audit checks recorded history integrity, and an externally retained checkpoint lets you detect a rewritten prefix. A volunteer report is evidence of a report.

---

Next: [Design](../DESIGN.md) · [Testing](TESTING.md) · [Contracts](CONTRACTS.md) · [Evidence](EVIDENCE.md) · [Limits](LIMITS.md) · [Back to README](../README.md)
