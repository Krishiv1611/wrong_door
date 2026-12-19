# Wrong Door · Endurance finish (team plan) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A judge can launch from a clean checkout with the desk open, change a real schedule, watch one display fail, see the stale paper still matter, restart, and close the incident honestly. Every number they read is produced by text a person can actually see.

**Architecture:** Keep the stdlib server, the SQLite revision log and the single atomic publish. Derive every delivery verdict on the server from one policy, separate rehearsal tiles from venue screens, carry the event identity through every link, form and browser state, and make the desk a single current decision with a durable drill. Work is split into five lanes that own disjoint files, so four people (or parallel agent sessions in separate worktrees) can run at once.

**Tech Stack:** Python 3.10+ standard library, SQLite (WAL), plain HTML/CSS and ES modules, unittest; Playwright and ruff for development only.

**Spec:** `docs/superpowers/specs/WRONG_DOOR_FINAL_PLAN.md`, `docs/superpowers/specs/BLIND_TEST_FINAL.md`, `docs/CONTRACTS.md`. Review sources (not committed, private): `Wrong Door Plan/Endurance Review/Review.md`, its probes, `Desk-prototype.html`, and Astra's draft `docs/superpowers/plans/2026-12-19-endurance-finish.md`. Every ID below (P0.n, P1-row, Proof n, §n) refers to those.

## Global Constraints

- Deadline **Mon 21 Dec 2026 18:00 UTC (23:30 IST)**. Release candidate (code freeze) **Sun 20 Dec 18:00 UTC**. Repository public through **8 Jan 2027**. Nothing pushed after the cutoff counts.
- Endurance only. One-command offline runtime. No paid services, external fonts, new frameworks, AI features, accounts, public hosting, new formats, decorative animation, or copied third-party code.
- Preserve: existing history (additive migrations only, never delete ledger rows), operator-only permissions, loopback default, the single atomic publish boundary, idempotent requests.
- Python 3.10+ stdlib only at runtime; ruff line-length 120, target py310, rules E,F.
- Each task: failing test first, run it and read the failure, smallest coherent change, rerun the named modules, review the diff, commit. One ledger line per task in `.superpowers/sdd/2026-12-18-wrong-door/progress.md`, plus `Ruling:` lines for choices the plan leaves open.
- Simulated facts are labelled every time they appear (closures, demand, receipts, volunteers in the sandbox). Real facts name their source.
- Evidence only from a clean tree; evidence commits are separate from code commits; README numbers only through `tools/fill_claims.py`.
- No secrets, venue data, check codes, tokens, private review files or rival material in Git or the release ZIP. `Wrong Door Plan/` stays ignored; Astra's draft stays uncommitted.
- GitHub Actions stays disabled until the team re-enables it (Task E5). Making the repository public is a team decision (Task E5).

## Review Focus

- The desk is open on 8765 and the judge runs `python -m wrongdoor verify` and the test suite in a second terminal: every section passes (T0 `test_verify_servers_avoid_an_open_desk`).
- A live event with the desk wall open and zero venue screens never says "All doors done" (A2 `test_live_event_never_closed_by_tiles`).
- A volunteer's phone on plain `http://192.168.x.x` posts and removes a sheet, including after a dropped response (D1 `test_volunteer_over_plain_http`).
- An organizer loads the same newer file twice, with a restart between: every desk decision survives and the second load shows no work (B2 `test_decisions_survive_two_imports_and_restart`).
- An attendee follows a sandbox link while the FOSDEM history event shares the talk IDs: they never land in the other event (C1 `test_talk_link_stays_in_its_event`).

## Lanes, owners and schedule

| Lane | Owner | Owns (exclusive write) | Tasks |
|---|---|---|---|
| A · delivery core | Person 1 | `delivery.py` (except drill), `store.py`, `views.py` card identity (`_build`, `door_rev*`), `rules.py`, `tests/oracle.py`, `tests/naive_desk.py` | A1–A8 |
| B · inputs and changes | Person 2 | `publish.py`, `repair.py`, `schedule.py`, `formats/*` | B1–B8 |
| C · web, attendee, paper, site | Person 3 | `web.py` attendee/print/static/serve sections, `templates/*`, `views.py` static site + attendee | T0, C1–C6 |
| D · browser | Person 4 | `static/*` (desk, sign, volunteer, wall, pair, styles), new `wrongdoor/drill.py` | D1–D6 |
| E · evidence and release | Person 3 after C, whole team for human items | `benchmark.py`, `verify.py`, `loadgen.py`, `sweep.py`, `tools/*`, `pages_src/*`, docs, README | E1–E8, F |

Shared-file rule: `web.py` routes are added as new functions appended to `ROUTES`; rebase on `main` before every commit; `views.redirect_text`/`sign.js redirectText` are changed only in E1. Each lane works on its own branch (`lane-a`, …) in its own worktree, merges to `main` by fast-forward after its task's tests pass, and runs the full suite before merging.

| When (UTC) | Milestone |
|---|---|
| Sat 19 Dec 12:00 | T0 merged (every lane can run tests with a desk open); repo-access decision made (E5 step 1) |
| Sun 20 Dec 06:00 | All P0 tasks merged: A1 A2 A3 A4, B1 B2 B3, C1, D1 D4, E1 |
| Sun 20 Dec 18:00 | Code freeze: every A–D task merged; D5 at least through its viewport test |
| Mon 21 Dec 06:00 | E2–E4, E8 merged; `verify --full --record` on the frozen commit; ZIP built and checked on a second machine; GitHub Pages published from the frozen commit |
| Mon 21 Dec 12:00 | Human checks recorded (E6); repo public; Pages live and checked logged-out; CI green; submission filed |
| Mon 21 Dec 18:00 | Cutoff (6 h buffer above) |

---

## Task T0: Test servers never take the desk's port; startup errors stay readable (P0.8, §1)

**Files:**
- Modify: `wrongdoor/web.py` (`resolve_port`, `serve`), `tests/test_drills.py` (`Server`), `tools/soak.py` (server start), `README.md` (separate launch and verify blocks)
- Test: `tests/test_drills.py`, `tests/test_entrypoint.py`

**Interfaces:**
- Produces: `resolve_port(store, requested: Optional[int]) -> int` (requested if given, 0 allowed; else saved; else `rules.DEFAULT_PORT`; saves nothing). `remember_port(store, port: int) -> None`, called by `serve` only after a successful bind and never with 0. `serve` prints and saves the actually bound port. On `OSError` at bind: prints `Port {port} is in use. Close the other Wrong Door or start with --port <another>.` to stderr and exits 2.
- `tests.test_drills.Server(data_dir, port=None)`: when `port is None` and the data dir has no saved port it passes `--port 0`; it reads the subprocess's stderr before closing it; startup wait bounded at 15 s, and the child is killed on failure.

- [ ] **Step 1: Write the failing tests** `test_verify_servers_avoid_an_open_desk` (hold a listening socket on 8765; two `Server`s on fresh dirs get distinct ports, neither 8765); `test_restart_keeps_its_port` (same dir → same port, the event survives); `test_port_in_use_names_the_port` (in `test_entrypoint`: run `python -m wrongdoor --port <busy> --data-dir <tmp>`; exit 2; stderr contains the port number and not `I/O operation on closed file`).
- [ ] **Step 2: Run** `python -m unittest tests.test_drills tests.test_entrypoint -v` → the first fails (server on 8765 or not started).
- [ ] **Step 3: Implement.** Persistence happens after bind. `tools/soak.py` uses the same port-0 start.
- [ ] **Step 4: Run** `python -m unittest tests.test_entrypoint tests.test_drills tests.test_e17_http -v`; then by hand start `python -m wrongdoor` and run `python -m wrongdoor verify --full` in a second terminal: `RESULT: ok`.
- [ ] **Step 5: Commit** `fix: isolate test ports and keep startup errors readable`.

---

## Lane A · delivery core

### Task A1: One coverage rule; an off screen never covers (P0.2 first half, §2)

**Files:** Modify `wrongdoor/delivery.py` (`DoorState`, `incident_state`); Test `tests/test_delivery.py`, `tests/test_review_fixes.py`

**Interfaces:**
- Produces: `DoorState` gains `display: bool`, `paper_ok: bool`, `source: Optional[str]` ("device" | "wall" | None), `required_rev: int`, `reported_rev: Optional[int]`. `covered = display or paper_ok`, computed once:

```text
display  = has_screen AND trusted_source AND NOT screen_off_confirmed AND fresh_current_report
paper_ok = current_sheet AND (screen_off_confirmed OR NOT has_screen)
closed   = every affected door covered AND no stale sheet anywhere (any door, affected or not)
```

- A report that counts after an off confirmation must be for a card issued after it (compare `issued_cards.issued_at`/chain order with the off row).

- [ ] **Step 1: Failing tests** `test_off_screen_stops_covering_immediately` (Astra §2 code: receipt at 100.1, confirm off, at 101.0 `screen_off_confirmed` true and `covered` false); `test_delayed_pre_off_receipt_does_not_requalify` (card issued before off, receipt arrives after off → still not display); `test_stale_sheet_on_unaffected_door_blocks_closure`.
- [ ] **Step 2: Run** `python -m unittest tests.test_delivery -v` → `True is not false`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python -m unittest tests.test_delivery tests.test_http_integration tests.test_review_fixes tests.test_e17_http -v`.
- [ ] **Step 5: Commit** `fix: an off screen stops covering at once; one coverage rule`.

### Task A2: Wall tiles are rehearsal-only, including old rows (P0.1, §2)

**Files:** Modify `wrongdoor/delivery.py` (`bind_door`, `incident_state`), `wrongdoor/web.py` (`_wall` only), `wrongdoor/store.py` (migration); Test `tests/test_review_fixes.py`, `tests/test_http_integration.py`

**Interfaces:**
- Produces: `delivery.WALL_EVENT_KINDS = ("simulated-incident", "teaching")`. In any other kind: `bind_door(kind="wall")` raises `PermissionError`; `POST /api/events/{e}/wall` returns 200 with `{"doors": [...], "read_only": true}` whose tiles carry **no** binding (they render `GET /api/doors/{e}/{door}/preview`, a read-only card that records nothing); `trusted_source` is false for every `kind='wall'` binding, so existing wall rows lose authority after upgrade.
- New route `GET /api/doors/{event}/{door}/preview` (operator): the card JSON without `issue_card`.

- [ ] **Step 1: Failing tests** `test_live_event_never_closed_by_tiles` (live event, `load_sample()` shifted 50 min into the future; publish a room loss; mount the desk wall over HTTP; poll twice; zero `receipts` rows for the event, `closed` false); `test_old_wall_row_has_no_authority` (insert a `kind='wall'` binding and counted receipt directly in a live event → door not `display`); `test_sandbox_wall_still_works` (E17 unchanged); then the same live test with a real device receipt (display true) and with a valid paper fallback (covered true).
- [ ] **Step 2: Run** `python -m unittest tests.test_review_fixes tests.test_http_integration -v` → live event closes.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python -m unittest tests.test_delivery tests.test_http_integration tests.test_review_fixes tests.test_e17_http tests.test_sequences -v`.
- [ ] **Step 5: Commit** `fix: desk wall tiles never speak for a venue door`. Ledger: Final ruling "wall tile counts" REVERSED.

### Task A3: Fresh evidence within the display deadline; policy served to clients (P0.2 second half, §2 ages, P2 tunables row)

**Files:** Modify `wrongdoor/rules.py`, `wrongdoor/delivery.py` (`_screen_status`), `wrongdoor/web.py` (new policy route); Test `tests/test_delivery.py`, `tests/test_rules.py`

**Interfaces:**
- `display` needs the last counted receipt for the required card to be at most `rules.HIDE_AFTER_S` (8 s) old: the desk counts a screen exactly as long as the sign itself still shows directions. `RECEIPT_WINDOW_S` (10) still decides whether a receipt counts at all; `NO_CONTACT_S` (30) is only a contact warning.
- New screen kind `"quiet"` (reported the required update, last report 8–30 s ago, not counted). Desk words: `Quiet · last report {age}s ago · not counted`.
- New public route `GET /api/policy` → `{"poll_s": 2, "hide_after_s": 8, "receipt_window_s": 10, "no_contact_s": 30}`; clients (Task D3) read it instead of copies.

- [ ] **Step 1: Failing test** `test_display_lapses_after_hide_deadline`: a counted receipt issued at t, `incident_state` at t+7.9 → display true; t+8.1 → `quiet`, display false; a receipt arriving at issue+10.1 → not counted; t+30.1 → `no_contact`. Plus `test_policy_route_matches_rules`.
- [ ] **Step 2: Run** `python -m unittest tests.test_delivery tests.test_rules -v`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** lane A modules + `tests.test_sequences` (SEQ01 must still agree after A6 updates the oracle; run A6 in the same branch before merging A3).
- [ ] **Step 5: Commit** `fix: a screen counts only while its sign still shows directions`.

### Task A4: Door identity per day, before grouping and truncation; receipts bound to the day (P0.11, §2 midnight)

**Files:** Modify `wrongdoor/views.py` (`_build`, `_advance`, `_door_revs`, `door_rev`, `door_revs`, `door_card`), `wrongdoor/delivery.py` (`issue_card`, `_verdict`, `_paper`, `create_sheet`), `wrongdoor/store.py` (add `issued_cards.day`); Test `tests/test_views.py`, `tests/test_delivery.py`

**Interfaces:**
- `views.door_rev(revs, door, baseline_rev, day: date) -> int` and `door_revs(revs, baseline_rev, day: date) -> Dict[str, int]`: the latest revision that changed that door's **logical facts for that day** (here list, every redirect, unavailability), compared via `_build(..., day, None, truncate=False)` before grouping and line caps. `door_card(...).door_rev` uses the same day.
- `issue_card` stores `day` (event-local date of the card). A receipt counts for coverage only if its issued card's `day` equals the event's day now; rows with `day IS NULL` (older builds) require a fresh report. Sheets already carry `day` (I8).

- [ ] **Step 1: Failing tests** `test_hidden_day_two_change_bumps_the_door` (Astra probe: five talks leave A — four on day 1, one on day 2; revision 3 moves only the day-2 talk B→C; `door_rev(revs, A, 1, day2) == 3`, `door_rev(revs, A, 1, day1) == 2`); `test_fifth_redirect_change_bumps_the_door` (five same-day redirects, change only the fifth); `test_yesterdays_receipt_does_not_cover_today` (receipt for a day-1 card, clock moved to day 2 → not display).
- [ ] **Step 2: Run** `python -m unittest tests.test_views tests.test_delivery -v` → `2 != 3`.
- [ ] **Step 3: Implement.** The memo key adds `day`. Old sheets stay readable (additive column).
- [ ] **Step 4: Run** `python -m unittest tests.test_views tests.test_delivery tests.test_review_fixes tests.test_casebook tests.test_e17_http tests.test_benchmark -v`.
- [ ] **Step 5: Commit** `fix: a door's update covers every line for its day, shown or not`.

### Task A5: One consistent snapshot per response (P1 risk row, §2 snapshot)

**Files:** Modify `wrongdoor/store.py` (new `snapshot`), `wrongdoor/delivery.py` (`incident_state`), `wrongdoor/web.py` (`_state`, `_report`, volunteer tasks route), `wrongdoor/views.py` (`report`); Test `tests/test_http_integration.py`

**Interfaces:**
- `Store.snapshot() -> ContextManager[sqlite3.Connection]`: one read connection inside `BEGIN` (deferred) for the whole response; `revisions`, `head`, `event_time`, `incident_state`, `report` accept `conn: Optional[sqlite3.Connection] = None` and use it when given.

- [ ] **Step 1: Failing test** `test_state_is_never_half_old`: patch `delivery.incident_state` to publish a new revision mid-call (via a second store) and assert the `/state` response has `head` equal to every door's `required_rev` source revision set (all old or all new), repeated 20 times.
- [ ] **Step 2: Run** → mixed versions.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python -m unittest tests.test_http_integration tests.test_web tests.test_delivery -v`.
- [ ] **Step 5: Commit** `fix: desk, report and volunteer views read one snapshot`.

### Task A6: Independent oracle and calibrated baseline (Proof 5, §2 last bullet)

**Files:** Modify `tests/oracle.py`, `tests/sequences.py`, `tests/naive_desk.py`, `docs/EVIDENCE.md` (SEQ02 definition); Test `tests/test_sequences.py`

**Interfaces:**
- The oracle re-implements A1–A4 from the rule text (not by calling `delivery`): wall role, off + current report, day rollover, late issue, hidden sign, stale paper. Sequences gain steps: confirm off, post stale sheet, advance past midnight, add a wall binding (sandbox kind), hide a sign.
- `naive_desk` stays deliberately naive but starts with every screen **unknown** (not current); EVIDENCE states both door-step denominators (160,000 freshness door-steps; 40,000 four-door closure steps) and that these are not people.

- [ ] **Step 1: Failing tests** fixtures `test_oracle_fixture_<name>` for the six cases above, each asserting the oracle's verdict independently of `delivery`.
- [ ] **Step 2: Run** `python -m unittest tests.test_sequences -v`.
- [ ] **Step 3: Implement**; `WRONGDOOR_FULL=1` SEQ01 1000/1000.
- [ ] **Step 4: Run** `python -m unittest tests.test_sequences -v` and `WRONGDOOR_FULL=1 python -m unittest tests.test_sequences.Seq01Full -v`.
- [ ] **Step 5: Commit** `test: oracle and naive baseline follow the new coverage policy`.

### Task A7: The incident report is a complete receipt (P1 report row, §9 receipt bullet)

**Files:** Modify `wrongdoor/views.py` (`report`, `ReportRow`), `wrongdoor/templates/report.html`, `wrongdoor/web.py` (`_report`); Test `tests/test_views.py`, `tests/test_http_integration.py`

**Interfaces:**
- `ReportRow` adds `required_rev`, `reported_rev`, `source`, `age_s`, `stale_sheets`, `removal` (`(sheet_id, actor, at)`), `blockers_history`, `restart_state`. Rows exist for **every** door with a stale sheet or affected status. Sheet IDs deduplicated; dates shown; desk overrides marked "recorded at the desk without code: <reason>". No check codes or tokens anywhere in the report.

- [ ] **Step 1: Failing tests** `test_report_lists_stale_sheet_on_unaffected_door`, `test_report_has_no_duplicate_sheet_notes`, `test_report_keeps_closure_reason_after_removal`, `test_report_has_no_codes_or_tokens` (regex over HTML for every issued check code and token), `test_report_agrees_with_desk_after_restart`.
- [ ] **Step 2–4:** run `python -m unittest tests.test_views tests.test_http_integration -v` red → implement → green.
- [ ] **Step 5: Commit** `feat: incident report shows required vs reported updates and every blocker`.

### Task A8: Ledger growth and history cost, measured first (P2 rows 1–2, §10 profiling)

**Files:** Modify `wrongdoor/store.py` (indexes via `_ADDED_INDEXES`), `wrongdoor/web.py` (`_state` caching), `wrongdoor/schedule.py` (interval lists per room) only if measurements show the need; Create `tools/profile_desk.py`; Test `tests/test_store.py`, `tests/test_repair_differential.py`

- [ ] **Step 1:** `tools/profile_desk.py` builds a 35-room FOSDEM event with 1,105 live talks, 50 bound doors, simulates 6 h of polls at 2 s (540,000 issues + receipts) into a temp DB, and prints: `EXPLAIN QUERY PLAN` for the receipt queries, p50/p95 of `/state`, `/card`, receipt POST at start and end, `/state` bytes. Record the numbers in the ledger.
- [ ] **Step 2: Failing test** `test_receipt_queries_use_an_index`: `EXPLAIN QUERY PLAN` for the counted-receipt and latest-receipt queries contains `USING INDEX`.
- [ ] **Step 3: Implement** `CREATE INDEX IF NOT EXISTS receipts_binding ON receipts(binding_id, epoch, verdict, serve_seq)` and `receipts_door ON receipts(event_id, door, verdict, chain_seq)`; cache the history part of `/state` per head revision; per-room interval lists in `validate`/planner occupancy only if Step 1 shows them in the top 5 costs (differential tests must stay green). Never delete chained rows.
- [ ] **Step 4: Run** `python -m unittest tests.test_store tests.test_repair_differential tests.test_http_integration -v`; rerun the profile; late-run p95 recorded.
- [ ] **Step 5: Commit** `perf: index the receipt ledger and cache desk history per update`.

---

## Lane B · inputs and changes

### Task B1: Replacement files fail closed; the diff is per talk and acknowledged (P0.4, §4 first bullets, §5 diff bullet)

**Files:** Modify `wrongdoor/publish.py` (`preview_reimport`, `publish`), `wrongdoor/formats/{__init__,csvtemplate,frab}.py`, `wrongdoor/web.py` (`_reimport`, `_publish` body), `wrongdoor/static/desk.js` (re-import panel only, coordinate with D); Test `tests/test_reimport.py`, `tests/test_formats.py`

**Interfaces:**
- `class ReimportRefused(ValueError)` with `problems: Tuple[str, ...]` ("row 7: end 12:62 is not a time"). Raised when the parse rejected any row, the file has no talks, or a fatal diagnostic exists; route → 422 `{"error", "problems"}`; head and previews unchanged.
- `TalkChange(guid, title, changes: Tuple[Tuple[str, str, str], ...], flags: FrozenSet[str])`, `changes` = (field, old, new) for room, start, end, title, track, status, demand; flags ⊆ {"destructive", "near_start", "started", "locked", "held"}. `preview_reimport` returns them in `Preview.diff` and a `diff_hash`.
- Publishing a re-import preview requires body field `ack_diff_hash == preview.diff_hash`; else `rejected` "Review the list of changes and tick that you checked it." A preview with zero changes is `"unchanged"` (not publishable).
- Initial imports keep partial results, but list every rejected row and require `accept_partial: true` to create the event when any row was rejected.

- [ ] **Step 1: Failing tests** `test_partial_import_cannot_cancel_a_talk` (Astra §4 code); `test_header_only_replacement_is_refused`; `test_bad_time_replacement_is_refused` (template.csv with 12:62, HTTP 422, head 1, no publishable preview); `test_rename_only_names_the_talk` (diff row with title old/new); `test_reimport_needs_exact_ack`; `test_same_file_twice_is_unchanged`; `test_initial_partial_import_needs_acceptance`.
- [ ] **Step 2: Run** `python -m unittest tests.test_reimport tests.test_formats -v`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python -m unittest tests.test_formats tests.test_reimport tests.test_publish tests.test_http_integration tests.test_history -v` (FOSDEM J→A: 31 moved, 16 retimed, 34 added, 18 removed).
- [ ] **Step 5: Commit** `fix: a replacement file with any bad row changes nothing; every change is listed and acknowledged`.

### Task B2: Desk decisions survive any number of imports (P0.5, §5)

**Files:** Modify `wrongdoor/publish.py` (`preview_reimport`, new `desk_decisions`), `wrongdoor/store.py` (`revisions.file_digest` column); Test `tests/test_review_fixes.py`, `tests/test_reimport.py`

**Interfaces:**
- `desk_decisions(revs: Sequence[Revision]) -> DeskDecisions(cancelled: FrozenSet[str], added: FrozenSet[str], ambiguous: FrozenSet[str])`: walk every `source == "manual"` revision against its parent; a desk restore removes a GUID from `cancelled`; a GUID both desk-added and later present in a file is no longer `added`. Revisions from older builds whose reason ends "Newer version of the schedule." count as file revisions; anything else unclear goes to `ambiguous` and is flagged in the preview ("check: <title>") rather than guessed.
- Re-import revisions store `file_digest` in the same transaction as the publish.

- [ ] **Step 1: Failing test** `test_decisions_survive_two_imports_and_restart` (Astra §5 code; the first file renames Iceberg so it publishes; restart; second preview keeps Spegel removed, `added-1` scheduled, `unchanged`). Plus `test_upstream_removal_then_return` (file 2 drops a talk, file 3 brings it back → scheduled), `test_hold_and_demand_survive`, `test_addition_guid_collision` (file later contains the desk-added GUID → file version wins, flagged).
- [ ] **Step 2: Run** → `'scheduled' != 'removed'`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python -m unittest tests.test_reimport tests.test_review_fixes tests.test_history tests.test_store -v`.
- [ ] **Step 5: Commit** `fix: keep organizer decisions across multiple files`.

### Task B3: Previews validate every input at the boundary (P0.9, §4 HTTP table)

**Files:** Modify `wrongdoor/web.py` (`_closures`, `_preview`, `_changes`, settings/rooms parsing), `wrongdoor/publish.py` (domain checks in `preview_closure`, `preview_manual`, `update_rooms`, `update_settings`); Test `tests/test_http_integration.py`, `tests/test_publish.py`

**Interfaces:**
- Rejected with 400 (shape/type) or 422 (meaning), head and signs unchanged: closure `end <= start`; unknown room; naive datetime; offset different from the event's; duplicate closure; demand not an `int` (incl. `bool`, `2.5`, `"5"`) or < 1; override reason empty after strip; reopen of a room with no closure; seats not int ≥ 0; notice_min not int in 0–120; pct not int in 1–100.
- Allowed: reopen-only request (no new closure); touching half-open intervals (10:30–11:00 then 11:00–11:30).
- The same checks run inside `publish.py` (domain boundary), not only in HTTP parsing.

- [ ] **Step 1: Failing test** `test_bad_preview_inputs` as a table over HTTP (each row: body → expected status, head still 1); `test_reopen_only_is_allowed`; `test_touching_intervals_are_fine`; `test_domain_rejects_reversed_closure` (direct `preview_closure`).
- [ ] **Step 2: Run** → reversed closure currently `plan_minimal` and publishable.
- [ ] **Step 3: Implement.** Closes deferred minor M2.
- [ ] **Step 4: Run** `python -m unittest tests.test_http_integration tests.test_publish tests.test_security tests.test_manual_changes -v`.
- [ ] **Step 5: Commit** `fix: reject invalid closures, demands and settings before they become previews`.

### Task B4: Time precision and offset policy in both formats (P1 frab row, §4)

**Files:** Modify `wrongdoor/formats/frab.py`, `wrongdoor/formats/csvtemplate.py`, `wrongdoor/web.py` (`_import` keeps XML room diagnostics); Test `tests/test_formats.py`

**Interfaces:**
- Durations must be > 0 and ≤ 24 h; `HH:MM` and `HH:MM:SS` fields must have minutes and seconds < 60; seconds are kept (export writes them when non-zero, so round trip is exact). One fixed-offset policy, stated in LIMITS: the file's offset if it has one (frab), else the stated `utc_offset` (CSV), else the laptop's, always shown in the summary.
- Rooms-CSV diagnostics are returned for XML imports too.

- [ ] **Step 1: Failing tests** `test_zero_duration_is_rejected` (FRAB with `00:00` duration → row error), `test_minutes_over_59_rejected`, `test_seconds_survive_round_trip`, `test_xml_import_reports_rooms_csv_errors`.
- [ ] **Step 2–4:** `python -m unittest tests.test_formats tests.test_reimport -v` red → implement → green.
- [ ] **Step 5: Commit** `fix: durations and times are validated and kept exactly`.

### Task B5: Missing data is not a proof (P1 repair row, §4 capacity bullet, rival-borrow "293/340/364")

**Files:** Modify `wrongdoor/repair.py` (`OUTCOME_KINDS`, `_repair`, `_no_room_reason`, `_plan` explanation), `wrongdoor/sweep.py` (tally), `wrongdoor/web.py` (outcome JSON gains `needs_seats_rooms`); Test `tests/test_repair.py`, `tests/test_casebook.py`

**Interfaces:**
- New outcome `"needs_seats"` (not publishable): a displaced talk has no seat need (unknown demand and unknown current-room seats) or an open, tag-compatible room with unknown seats could be the only fit. `RepairOutcome.needs_decision` carries the room IDs to fill in; explanation `"Enter seats for <rooms> (and/or a seat need for <talk>) — the planner can't rule them in or out."`
- `"impossible"` only when every relevant number is known. When the tie search was interrupted (`tie_break_checked` false) the explanation never claims the most-spare-seats choice; it says `"Fewest moves proven; the best seat margin among equal plans was not checked in time."`
- The explanation always lists the smaller move counts ruled out ("No plan with 1 or 2 moves exists").

- [ ] **Step 1: Failing tests** `test_unknown_room_seats_is_needs_seats` (B's seats → None, close A with Go 340 → `needs_seats`, rooms include B); `test_unknown_demand_is_needs_seats`; `test_293_340_364_with_all_numbers_known` (2 moves plan_minimal, 3 moves plan_minimal, impossible); `test_interrupted_tie_search_does_not_claim_best_margin` (fake clock); `test_explanation_names_ruled_out_counts`.
- [ ] **Step 2–4:** `python -m unittest tests.test_repair tests.test_casebook tests.test_repair_differential tests.test_sweep -v` red → implement → green. The 2 s limit and 6-move budget stay in `rules.py`, named in the explanation.
- [ ] **Step 5: Commit** `fix: unknown seats ask for data instead of claiming impossible`.

### Task B6: Bulk files can't slip past near-start talks (P1 publish row)

**Files:** Modify `wrongdoor/publish.py` (`preview_reimport`, `publish`, revision reason); Test `tests/test_reimport.py`, `tests/test_publish.py`

**Interfaces:**
- Re-import previews keep the manual-change notice exemption, but every changed talk that is started, locked, held or within `notice_min` is flagged (B1 flags) and listed first; the ack (B1) covers them.
- The revision `reason` stores the full explanation (all lines joined), never `explanation[:-1]`.
- A publish whose draft equals the head is `"unchanged"`, writes no revision.

- [ ] **Step 1: Failing tests** `test_near_start_change_is_flagged_first`, `test_revision_reason_keeps_every_line`, `test_zero_change_publish_writes_nothing` (manual change that sets a talk to its own room).
- [ ] **Step 2–4:** run `python -m unittest tests.test_reimport tests.test_publish tests.test_manual_changes -v` red → implement → green.
- [ ] **Step 5: Commit** `fix: flag near-start changes in files; never publish nothing`.

### Task B7: Rooms and settings save as one transaction (P1 save row, §8)

**Files:** Modify `wrongdoor/publish.py` (new `update_event_setup`), `wrongdoor/web.py` (new route), `wrongdoor/static/desk.js` (save handler only, coordinate with D); Test `tests/test_publish.py`, `tests/test_http_integration.py`

**Interfaces:**
- `update_event_setup(store, event_id, base_rev: int, rooms: Sequence[Mapping], settings: Mapping, confirm_shortfall: bool, actor: str) -> PublishResult`: validates everything first, any warning without consent rejects the whole save, one transaction, one revision (or `"unchanged"` with no revision). Route `PUT /api/events/{event}/setup` (operator). Old `/rooms` and `/settings` routes stay.

- [ ] **Step 1: Failing tests** `test_setup_rejected_changes_nothing` (bad seats + valid notice → head and settings unchanged); `test_setup_no_op_has_no_revision`; `test_setup_success_is_one_revision`; `test_setup_stale_base_rev_conflicts`.
- [ ] **Step 2–4:** `python -m unittest tests.test_publish tests.test_http_integration -v` red → implement → green; `python tools/gen_api_doc.py`.
- [ ] **Step 5: Commit** `fix: one save for rooms and settings`.

### Task B8: Deliberate go-live (P1 event-mode row, §8 mode bullet)

**Files:** Modify `wrongdoor/store.py` (`create_event` from snapshot), `wrongdoor/publish.py` (new `go_live`), `wrongdoor/web.py` (route), desk mode label (coordinate with D); Test `tests/test_publish.py`, `tests/test_http_integration.py`

**Interfaces:**
- `go_live(store, event_id, confirm_name: str, actor: str) -> str` (new event ID): only from `rehearsal`; `confirm_name` must equal the event name; creates a **new** `live` event from the head snapshot and closures, with no bindings, sheets, pairing codes or volunteer tokens; the rehearsal stays untouched. Never automatic. Route `POST /api/events/{event}/go-live`.
- `/state` exposes `mode` ∈ {"rehearsal", "live", "sandbox", "history"} and the desk shows it in the header.

- [ ] **Step 1: Failing tests** `test_go_live_makes_fresh_event`, `test_go_live_needs_exact_name`, `test_live_event_has_no_old_bindings`, `test_go_live_refused_from_sandbox`.
- [ ] **Step 2–4:** red → implement → green (`python -m unittest tests.test_publish tests.test_http_integration -v`).
- [ ] **Step 5: Commit** `feat: an explicit, confirmed rehearsal-to-live step`.

---

## Lane C · web, attendee, paper, site

### Task C1: Every attendee link and form keeps its event (P0.6, §6)

**Files:** Modify `wrongdoor/web.py` (`_find`, `_talk`, `_answers_html`, `_latest_event_with`), `wrongdoor/templates/attendee*.html`, `wrongdoor/views.py` (new `talk_url`); Test `tests/test_http_integration.py`

**Interfaces:**
- `views.talk_url(event_id: str, guid: str) -> str` = `"/t/" + quote(guid, safe="") + "?" + urlencode({"e": event_id})`; HTML-escape after building.
- `/t/{guid}?e=<id>`: only that event; unknown event or GUID not in it → 404. No `e`: resolve only if exactly one event has the GUID; else a page listing the events (name + day) to choose. `/find` form carries `e` hidden; results link with `talk_url`.

- [ ] **Step 1: Failing test** `test_talk_link_stays_in_its_event` (Astra §6: two template imports, k1 "Opening keynote" vs "Other event"; follow the link from `/find?e=<first>&q=k1`; resubmit search; both name the first event's keynote). Plus sandbox vs FOSDEM history shared GUID, changed room, removed talk; `/t/k1?e=nope` → 404; unscoped ambiguous → chooser page.
- [ ] **Step 2–4:** `python -m unittest tests.test_http_integration -v` red → implement → green.
- [ ] **Step 5: Commit** `fix: keep every ticket in its own event`.

### Task C2: IDs are URL components everywhere (P1 print row, §6 encoding, §3 fragments)

**Files:** Modify `wrongdoor/web.py` (sheet, pairing, sign URLs), `wrongdoor/delivery.py` (`redeem_pairing_code` return — coordinate with A), `wrongdoor/static/{pair.html,sign.js}` (fragment parsing — coordinate with D); Test `tests/test_http_integration.py`, `tests/e2e/test_e17.py`

**Interfaces:**
- One helper `web.path_url(*parts: str, **query: str) -> str` (each part `quote(part, safe="")`, query `urlencode`). Fragments are built with `urlencode` and read with `URLSearchParams`.

- [ ] **Step 1: Failing test** `test_awkward_ids_round_trip`: rooms and talks named `A B`, `A+B`, `R&D`, `x/y`, `Salle é`, `#5`: print URL 200, pairing URL opens the right door, `/t/` link resolves, static site links resolve.
- [ ] **Step 2–4:** red → implement → green (`python -m unittest tests.test_http_integration -v` + the e2e pairing test). Closes deferred minor M4.
- [ ] **Step 5: Commit** `fix: room and talk IDs are encoded in every URL`.

### Task C3: Paper a person can act on (P1 print row, §6 paper bullet)

**Files:** Modify `wrongdoor/templates/print_sheet.html`, `wrongdoor/web.py` (`_print_sheet`, new `/door/{event}/{door}` page), `wrongdoor/views.py` (`card_lines` overflow), settings (`public_base_url`); Test `tests/test_http_integration.py`, `tests/test_views.py`

**Interfaces:**
- Sheet layout order: room and day, then each direction with the time first, then sheet ID and check code at the bottom (smaller), then the link line.
- Link line: `public_base_url` setting if set (desk "Rooms and settings"), else the LAN URL when serving with `--lan`, else `"Ask at the information desk for other talks."` — never a loopback URL.
- `+N more` becomes `+N more · <link>/door/<event>/<door>` (event-scoped page listing every line for that door and day).
- More than 12 lines → multiple pages labelled `page k of n`, each with the sheet ID.

- [ ] **Step 1: Failing tests** `test_sheet_has_no_loopback_url`, `test_sheet_uses_public_base_url`, `test_sheet_overflow_links_door_page`, `test_long_sheet_is_paged`, `test_door_page_lists_every_line`.
- [ ] **Step 2–4:** red → implement → green (`python -m unittest tests.test_http_integration tests.test_views -v`).
- [ ] **Step 5: Commit** `feat: sheets lead with directions and link to an event-scoped door page`.

### Task C4: Static site export that never loses the last good copy (P1 static row, §6 static bullet)

**Files:** Modify `wrongdoor/views.py` (`render_static_site`, `_slug`), `wrongdoor/web.py` (`_static_site`); Test `tests/test_static_site.py`

**Interfaces:**
- `_slug(room_id, taken: Set[str]) -> str`: ASCII slug, lower-cased for case-insensitive filesystems, with `-<6 hex of sha1(id)>` appended when the slug is empty, non-ASCII was dropped, or it collides (case-insensitively) with one already taken. Stable across runs.
- Export writes into `site.new/`, verifies every `href` target exists, then renames `site/` → `site.prev/` and `site.new/` → `site/`; on any failure `site/` is untouched. Index shows each day and a "Removed talks" section.

- [ ] **Step 1: Failing tests** `test_slugs_unique_case_insensitively` ("A B", "A_B", "a b", "Salle é", "Sälle e" → all distinct, count == rooms), `test_every_href_resolves`, `test_failed_export_keeps_last_good` (simulate `OSError` mid-write), `test_index_lists_days_and_removed`.
- [ ] **Step 2–4:** `python -m unittest tests.test_static_site -v` red → implement → green. Closes deferred minor M5.
- [ ] **Step 5: Commit** `fix: unique stable site filenames and staged export`.

### Task C5: Try an old ticket from real history (§9 entry point, Product direction "let the judge choose")

**Files:** Modify `wrongdoor/web.py` (new `/history/ticket` page + JSON), `wrongdoor/templates/history_ticket.html` (new), `wrongdoor/history.py`; Test `tests/test_history.py`, `tests/test_http_integration.py`

**Interfaces:**
- `history.old_ticket_answer(store, event_id, room: str, day: date, hhmm: str, title_part: str) -> TicketAnswer(title, old_room, old_start, answer_line, source)` using the history event's revisions at arrival 5 minutes before the old start. `source` = "FOSDEM 2025: schedule of 30 Jan 09:56 UTC vs final schedule (archive.fosdem.org)".
- Page: room, day, time, title fields; answer shows the visible sign line and the source; no drill controls in historical mode.

- [ ] **Step 1: Failing test** `test_nextcloud_bof_old_ticket`: room AW1.121, Saturday, 14:00, "Nextcloud" → answer names H.3244 and 17:00, source names both schedules.
- [ ] **Step 2–4:** `python -m unittest tests.test_history tests.test_http_integration -v` red → implement → green.
- [ ] **Step 5: Commit** `feat: try a real old FOSDEM ticket`.

### Task C6: A deterministic drill command (rival-borrow "deterministic local drill command")

**Files:** Create `wrongdoor/drillscript.py` (moved from `tests/test_e17_http.run_e17`), modify `wrongdoor/__main__.py` (`drill` subcommand), `tests/test_e17_http.py` (imports it); Test `tests/test_entrypoint.py`

**Interfaces:**
- `python -m wrongdoor drill [--data-dir DIR]` runs the E17 incident over real HTTP against a fresh temp data dir (port 0), printing one line per step (`step 3 · B reported update 1 (behind) · open`), then the incident report path; exit 0 only if the incident closed with every rule satisfied, else 1. `drillscript.run(data_dir: Path, out: TextIO, frames: Optional[List[Dict]] = None) -> bool`; when `frames` is given it appends, after every step, one record per door `{"step", "door", "card", "event_time", "door_rev"}` (the cards exactly as served), which Task E8 writes to `replay/e17.json`.

- [ ] **Step 1: Failing test** `test_drill_command_runs_and_closes` (subprocess, exit 0, output contains `closed` and every step number 1–8).
- [ ] **Step 2–4:** red → implement → green (`python -m unittest tests.test_entrypoint tests.test_e17_http -v`). HY01 (no `tests` import from the package) stays green.
- [ ] **Step 5: Commit** `feat: python -m wrongdoor drill`.

---

## Lane D · browser

### Task D1: Request keys and volunteer handoff over plain HTTP (P0.3, §3, P1 request-key row)

**Files:** Create `wrongdoor/static/request-key.js`; modify `static/{volunteer.js,volunteer.html,desk.js,pair.html}`, static allowlist in `web.py`; Test `tests/e2e/test_e17.py`, `tests/test_security.py`

**Interfaces:**
- `export function requestKey(): string` (Astra §3 code). `export function intentKey(store: Map, intent: string): string` returns the same key for the same pending intent (action + sheet ID + code, or the publish body digest) until a terminal response clears it.
- Volunteer form: uses `event.submitter`; shows "Confirming <action> of <sheet> at <room>…"; on network loss keeps fields and says `Not confirmed · retry`; an accepted stale posting reads `Recorded · this sheet is old · take it down` (from server state). Label `Check code (4 characters)`. Pair fragments via `URLSearchParams`.

- [ ] **Step 1: Failing browser test** `test_volunteer_over_plain_http`: `page.route("http://venue.test/**")` proxies to the test server; `isSecureContext === false`; redeem a volunteer code; post with the printed ID and code → desk shows it posted; wrong code → error and fields kept; drop the first response (`route.abort` once) → retry records exactly one sheet event; removal works; IDs "A+B" and "R&D" work.
- [ ] **Step 2: Run** `WRONGDOOR_E2E=1 python -m unittest tests.e2e.test_e17 -v` → `crypto.randomUUID is not a function`.
- [ ] **Step 3–4:** implement → green, plus `python -m unittest tests.test_security -v`.
- [ ] **Step 5: Commit** `fix: make volunteer handoff work over plain HTTP`. Human check in E6.

### Task D2: One preview lifecycle bound to one visible intent (all desk P1 rows, §8)

**Files:** Create `wrongdoor/static/desk-state.js`; modify `static/desk.js`, `web.py` static allowlist; Test `tests/e2e/test_e17.py`

**Interfaces:**
- `desk-state.js` exports `eventGen`, `editGen`, `begin(kind) -> token`, `isCurrent(token) -> bool`, `invalidate(reason)`. Every edit to closure, change, seat, demand, override, file inputs, any head change, error, successful write or event switch calls `invalidate`; responses whose token is not current are dropped; `#publish` is hidden whenever the shown preview is not current.
- Consent (`confirm_shortfall`, re-import ack) is bound to the exact affected list; it resets when the list changes.
- Demand edits, notice override reason and hold re-plans preserve one another: explicit demands are kept separately from auto-filled ones; an unchanged auto-filled value is never sent as "given".
- Event switching clears event-scoped state synchronously (forms, pair codes, consent, preview); the selector value follows the switched event after import; in-flight reads are aborted with `AbortController`.
- Publish reuses its pending idempotency key on retry after a lost response and reconciles with the returned revision; buttons disabled while pending; non-JSON and offline errors reported; downloads check status and revoke object URLs; when a popup is blocked an ordinary link is shown.

- [ ] **Step 1: Failing browser tests** `test_edit_after_preview_hides_publish` (preview 340, edit to 364 → publish hidden); `test_late_preview_is_dropped` (delay the first response); `test_override_keeps_364` (364 inside notice, override → preview still 364); `test_switch_event_mid_poll`; `test_import_selects_new_event`; `test_publish_retry_after_lost_response` (fault `after_commit_before_response` → one revision, desk shows it); `test_popup_blocked_shows_link`.
- [ ] **Step 2–4:** red → implement → green (all e2e + `python -m unittest tests.test_desk -v`).
- [ ] **Step 5: Commit** `fix: bind every desk action to one visible intent`.

### Task D3: The sign tells the truth about its own freshness (P1 sign row, §2 sign bullets)

**Files:** Modify `static/sign.js`, `static/sign.html`; Test `tests/e2e/test_e17.py`

**Interfaces:**
- Reads `/api/policy` (A3) once; polls are serialized (one in flight, `AbortController` timeout = `poll_s * 2`), each response tagged with a sequence and ignored if older than the newest rendered; a hidden page stops polling and on return shows nothing actionable until a fresh visible render; first-connect failure shows "Can't reach the desk"; stale state (older than `hide_after_s`) hides directions **and** Now/Next routing.

- [ ] **Step 1: Failing browser tests** `test_old_response_never_repaints` (route delays response 1 past response 2), `test_first_connect_failure_is_shown`, `test_stale_hides_now_next_too`, `test_hidden_page_stops_polling` (request count while hidden == 0).
- [ ] **Step 2–4:** red → implement → green; the classify-parity test stays green.
- [ ] **Step 5: Commit** `fix: signs serialize polls and never show stale routing`.

### Task D4: A durable drill with recorded milestones (P0.7, §7 milestones)

**Files:** Create `wrongdoor/drill.py`; modify `wrongdoor/store.py` (table `drill_milestones` — coordinate with A), `wrongdoor/web.py` (milestone hooks in preview/publish/sheet/wall-pause routes, new pause route), `static/{drill.js,wall.html}`; remove `delivery.drill_checks` after porting; Test `tests/test_drills.py` (new class), `tests/e2e/test_e17.py`

**Interfaces:**
- Table `drill_milestones(event_id, exercise_id, step, at, evidence)`. `drill.record(store, event_id, step: str, evidence: str) -> None`; `drill.progress(store, event_id) -> DrillProgress(steps: Tuple[DrillStep, ...], next_step: Optional[str], done: bool)`. Steps in README order: `preview`, `pause`, `publish`, `print`, `second_change`, `post_old_sheet` (before resume), `resume`, `remove_old_sheet`. Only events of kind `simulated-incident`/`teaching` have a drill; history and live events have none.
- Wall pause/resume calls `POST /api/events/{e}/wall/{door}/pause|resume` (records the rehearsal pause); publish records `pause` as satisfied only if the door was paused at publish time.
- Completed milestones never revert; current health (screens, paper) is shown separately. After a restart milestones stay; fresh receipts are required for health. "Start a new exercise" creates a new sandbox event (never clears data).

- [ ] **Step 1: Failing tests** `test_drill_stays_done_after_resume_and_restart` (Astra P0.7: complete all steps, resume, poll twice, restart → `done` true, no step reverts); `test_history_event_has_no_drill`; `test_out_of_order_post_after_resume_is_not_counted`; browser `expect(page.locator("#drill-title")).to_contain_text("done")` and `#drill-steps li.todo` count 0 (Astra §7 code).
- [ ] **Step 2–4:** red → implement → green (`python -m unittest tests.test_drills -v` + e2e).
- [ ] **Step 5: Commit** `fix: the drill records milestones and never un-finishes`.

### Task D5: The first screen shows one incident (§7, Product direction, Desk-prototype)

**Files:** Modify `static/{desk.html,desk.js,styles.css,wall.html}`; Test `tests/e2e/test_e17.py`, `tests/test_desk.py`

**Interfaces (from `Desk-prototype.html`, the design reference — its buttons are simulated and are never shipped):**
- Layout: left = current problem (mode · room · time · update), heading, one next action, then the preview table or door reports; right = the selected affected sign rendered large, then the paper ticket (sheet ID, state, explanation). Narrow screens: decision, button, selected sign, compact door rows.
- Preview table: one row per move `talk · old → new · needed / available seats`, plus the minimality line ("No plan with fewer moves"). After publish it becomes door reports: `door · required update · reported update · source · age`, busiest door first. "Screen reported", "Sheet posted" and "Door covered" are separate columns; Paper never says "Done" when empty.
- Both directions at the affected door in urgency order ("Go · 10:30 → UD2.120", "Spegel · 10:30 → UB5.132"), full titles in an expandable view.
- "Why still open?" lists every blocker. Every other control (import, export, settings, pairing, site, volunteer link, wall) goes into a **Tools** area; the full wall opens only on a deliberate control (and is rehearsal-only, A2).
- "Lose a room" defaults to UD2.120 only in the sandbox drill; after a publish the form closes, rebuilds the reopen checkboxes and highlights the next door.
- Colours: ink `#122638`, sign `#0b3774`, action `#0748ac`, caution `#ffdc52` (dark text), confirmed `#126348`; text always accompanies colour; 44 px controls, 16 px base text, visible focus; stale warnings above actionable text; door rows keyed so focus survives polls.

- [ ] **Step 1: Failing browser tests** `test_first_screen_fits` (Astra §7 viewport loop for 320×680, 390×844, 420×850, 1024×768, 1366×768: no horizontal scroll, `#lose-open` and `#drill-title` in viewport); `test_e17_with_lose_a_room` (Astra §7: first preview via **Lose a room** with UD2.120, reopen checkbox visible immediately on the second closure, wrong code keeps the sheet open, correct code closes, guide complete after another poll and restart); `test_keyboard_only_flow` (Tab/Enter through preview → publish → print); `test_focus_survives_two_polls`; `test_35_doors_long_titles` (FOSDEM history event, no overflow); `test_zoom_200` (`device_scale_factor=2`, width 683); `test_paper_cell_never_done_when_empty`; `test_two_directions_in_order`.
- [ ] **Step 2: Run** → drill at y≈1330 on 1366 and page width 446 on 390.
- [ ] **Step 3: Implement** in this order (stop at any point with tests green): layout + Tools area → preview table → door reports → sign panel → paper ticket → colours/focus.
- [ ] **Step 4: Run** all e2e and `python -m unittest tests.test_desk -v`; take `docs/img/desk-1366.png` and `docs/img/desk-390.png` screenshots for the README.
- [ ] **Step 5: Commit** `feat: make recovery and the remaining paper visible on the first screen`.

### Task D6: Show what a restart kept (Product direction "deliberate restart")

**Files:** Modify `wrongdoor/web.py` (`_state` adds `restart`), `wrongdoor/delivery.py` (restart facts — coordinate with A), `static/desk.js`; Test `tests/test_drills.py`, `tests/e2e/test_e17.py`

**Interfaces:**
- `/state.restart = {"at": iso, "kept": {"updates": n, "sheets_up": [...], "stale_sheets": [...], "history_rows": n}, "needs_fresh_report": [doors]}` for the current server epoch. Desk banner: "Restarted at HH:MM · kept: N updates, sheets up, history · screens must report again: …".

- [ ] **Step 1: Failing test** `test_restart_with_stale_sheet_up` (E17 to the stale-sheet point, kill and restart: stale sheet still blocks, screens `unknown_since_restart`, reconnecting screens alone cannot close, removal with code closes).
- [ ] **Step 2–4:** red → implement → green.
- [ ] **Step 5: Commit** `feat: the desk says what survived a restart`.

---

## Lane E · evidence and release

### Task E1: Score the directions a person can read (Proof 1–2, §9 first two bullets)

**Files:** Modify `wrongdoor/views.py` (`redirect_text` ended), `wrongdoor/static/sign.js` (`redirectText` mirror), `wrongdoor/benchmark.py`, `README.md`, `docs/CLAIMS.md`; Test `tests/test_benchmark.py`, `tests/test_views.py`, `tests/e2e/test_e17.py`

**Interfaces:**
- Ended line: `"<title> has ended · it was held in <room> at <HH:MM>"` (never "go to").
- Systems: `wrong_door` (visible line text must contain the expected room and HH:MM, or "no longer on the schedule"; grouped lines credited only when the old ticket's track matches and the line says "same times"; otherwise the attendee lookup counts as **not at the door**), `timetable_by_id` (was `timetable_search`), `title_exact` (case-folded exact old title; ambiguous titles counted as `ambiguous`), `current_only`. Same 64 rows; denominators never change.
- Results computed through both paths (in-memory J/A and the imported history event) and asserted equal.

- [ ] **Step 1: Failing tests** `test_ended_line_names_where_it_was`, `test_benchmark_uses_visible_text` (an ended row whose text lacks the room → `wrong`), `test_title_exact_counts` (42 of 64 exist by exact title), `test_benchmark_same_through_import_path`; browser `test_all_64_lines_render` (Astra `probe-display.py` as a test: every expected line present in `#directions` at its arrival time).
- [ ] **Step 2–4:** red → implement → green (`python -m unittest tests.test_benchmark tests.test_history tests.test_views -v` + e2e; `python -m wrongdoor verify --sections history,benchmark`).
- [ ] **Step 5: Commit** `fix: score visible directions; name the baselines truthfully`.

### Task E2: Verify reports exactly what it ran (Proof 4, §10 first bullet, P2 THREATS row)

**Files:** Modify `wrongdoor/verify.py`, `wrongdoor/sweep.py`, `tests/test_hygiene.py`, `tests/test_verify.py`, `docs/THREATS.md`; Test those

**Interfaces:**
- `verify.SECTIONS["unit"]` gains `tests.test_review_fixes`; `verify.SEPARATE = ("tests.test_verify", "tests.test_claims", "tests.test_soak", "tests.test_sweep")` printed as "run separately"; recursion guard (a section can't run `verify`).
- Evidence JSON records the actual argv, elapsed seconds per section, git state **before and after** (`tree_changed_during_run`), and `"simulated": true` for load/sequences/drills.
- Sweep validates every returned plan in **every** repetition, reports cases whose outcome varied across repetitions (`variable_cases`), counts per distinct closure; README wording: "455 room-slot closures", "50 seeded crash runs over 4 fault hooks".
- THREATS: "verify checks the hash chain on its own fixture databases; it does not read your event database".

- [ ] **Step 1: Failing tests** `test_every_test_module_has_a_home`, `test_evidence_records_argv_and_tree_change`, `test_sweep_validates_every_repetition`, `test_sweep_reports_variable_outcomes`.
- [ ] **Step 2–4:** red → implement → green (`python -m unittest tests.test_hygiene tests.test_verify tests.test_sweep -v`).
- [ ] **Step 5: Commit** `fix: verify reports exactly what it ran and how it was run`.

### Task E3: Measure delivery, not just GET (Proof 3, §10 second bullet)

**Files:** Modify `wrongdoor/loadgen.py`, `tools/soak.py`, `tests/test_soak.py`, `wrongdoor/verify.py` (load section fields)

**Interfaces:**
- `loadgen` reports `get_ms` (p50/p95), `cycle_ms` (GET + receipt), `publish_to_counted_ms` (p50/p95/max across doors after a publish during the run), `missed_polls`, and counts only receipts the server **counted** (from the ledger, not HTTP 204).
- `soak.py` times each request from its own start, validates volunteer responses, includes paused clients in the closure comparison, fails on any unexplained error, zero activity for a claimed operation or a lost revision; planned outages listed separately.

- [ ] **Step 1: Failing tests** `test_soak_fails_on_one_error` (synthetic sample with errors=1), `test_soak_fails_on_zero_volunteer_activity`, `test_loadgen_reports_publish_to_counted`.
- [ ] **Step 2–4:** red → implement → green (`python -m unittest tests.test_soak tests.test_verify -v`; `python -m wrongdoor verify --sections load`).
- [ ] **Step 5: Commit** `fix: load and soak measure publish-to-counted and fail on real errors`.

### Task E4: Documents a stranger can trust (§10 README bullet, P0.10 AI statement, rival-borrow "claims linked to tests")

**Files:** Modify `README.md`, `docs/{AI,BUILD_LOG,CLAIMS,CONTRACTS,EVIDENCE,LIMITS,SETUP_AT_A_VENUE,THREATS}.md`; Create `tests/test_readme.py`

**Interfaces:**
- README first screen: names the **Endurance** lane; the two-people-at-one-door story (Go → UD2.120 and Spegel → UB5.132 at the same sign); one launch command; a real-vs-simulated table; one drill (`python -m wrongdoor drill`) and one historical example (C5); results table with each row linking its named test and evidence file; long tables moved down.
- `docs/AI.md` states today's facts: what AI wrote, which human reviewed which module and when (only real sign-offs; "not yet reviewed" where true). No "every change is reviewed" sentence unless it is true at submission.
- EVIDENCE separates **automated**, **replayed/simulated**, **manual** (who, when, device) and **physical** checks, and lists what was not run.
- `tests/test_readme.py`: every command in README code blocks is a real entry point (`python -m wrongdoor --help`, `verify --help`, `drill --help` parse); every relative link resolves; every result row links an existing test name and evidence file.

- [ ] **Step 1: Failing test** `test_readme_commands_and_links`.
- [ ] **Step 2–4:** red → write docs → green (`python -m unittest tests.test_readme tests.test_claims -v`).
- [ ] **Step 5: Commit** `docs: README first screen, factual AI statement, evidence by kind`.

### Task E5: Release build, public access, CI (P0.10, §10 release bullets)

**Files:** Create `tools/build_release.py`, `tests/test_release.py`; modify `.github/workflows/ci.yml` (matrix only), `README.md` (download link)

**Interfaces:**
- `python tools/build_release.py` → `dist/wrong-door-<version>.zip` from a clean commit: `wrongdoor/` (with package dirs for `Path`-based static/template access), `tests/`, `tools/`, `docs/`, `evidence/`, `README.md`, `LICENSE`, a `run.bat`/`run.sh` launcher, `VERSION` with the commit; excludes `.git`, data dirs, `Wrong Door Plan/`, caches, `*.db`, `.superpowers/`.

- [ ] **Step 1 (team decision, before Sat 12:00 UTC):** decide to make `Krishiv1611/wrong_door` public now; whoever owns the repo runs `gh repo edit Krishiv1611/wrong_door --visibility public --accept-visibility-change-consequences` and checks anonymous access (`curl -s -o /dev/null -w "%{http_code}" https://github.com/Krishiv1611/wrong_door` → 200). Claude does not change visibility.
- [ ] **Step 2: Failing tests** `test_release_zip_contents` (no excluded paths, required files present), `test_unpacked_release_runs_without_git` (unzip to temp, run `python -m wrongdoor verify --sections unit,wording` with `PATH` lacking git → `RESULT: ok`, header says `commit unknown`).
- [ ] **Step 3–4:** red → implement → green.
- [ ] **Step 5:** re-enable CI (team: `gh workflow enable ci -R Krishiv1611/wrong_door`), matrix Python 3.10/3.12/3.14 × Ubuntu/Windows/macOS, Playwright job; record exact environments that passed in EVIDENCE. Commit `build: release zip and CI matrix`.

### Task E8: GitHub Pages: a public window onto real output (team request)

**Files:** Create `tools/build_pages.py`, `pages_src/index.html`, `pages_src/replay.html`, `pages_src/pages.css`, `tests/test_pages.py`; modify `.gitignore` (`/_pages/`), `README.md` (Pages link), `wrongdoor/static/sign.js` (replay mode — coordinate with D)

**Interfaces:**
- `python tools/build_pages.py [--out _pages]` builds a fully static site from a clean commit, using only the product's own code paths, and writes `_pages/`:
  - `index.html`: the README first screen (Endurance, two people at one door, one launch command, download links for the release ZIP and `git clone`, real-vs-simulated table, results table with numbers from `evidence/*.json` via the same claim markers as README, screenshots from D5).
  - `demo/site/`: the attendee static site (`render_static_site`, C4) exported from the end state of `drillscript.run` (C6) on the sandbox. Labelled "Snapshot of a simulated incident on the real FOSDEM 2025 schedule."
  - `demo/report.html`: that drill's incident report (A7).
  - `history/index.html`: the 64 old-ticket rows (E1): old room/time, the visible sign line at arrival, each system's verdict, and the source of both schedules.
  - `replay.html`: a read-only door-sign replay. `sign.js` gains a `#replay=<file>` mode that renders recorded cards from `replay/e17.json` (frames captured by `drillscript.run`: per step, per door, the card, `event_time`, `door_rev`) with step buttons. Labelled "Replay of recorded cards · no server". Replay mode never polls or posts.
  - `evidence/`: each `evidence/*.json` plus a rendered `evidence/index.html` (section, commit, date, counts, `simulated` flag).
  - `.nojekyll`.
- Every page: relative links only, no external fonts, scripts or CDNs, no loopback URLs, no check codes, tokens, operator keys or pairing codes. Footer on every page: commit SHA, build date, "The app runs offline on your own laptop; this site is a static snapshot."
- Deployment: branch `gh-pages` holding only `_pages/` contents, pushed by `tools/build_pages.py --publish` (uses `git worktree`; refuses a dirty tree or a commit without recorded evidence). Pages source: `gh-pages` / root. URL: `https://krishiv1611.github.io/wrong_door/`.

- [ ] **Step 1: Failing tests** in `tests/test_pages.py`: `test_pages_build_is_complete` (index, demo/site/index.html, demo/report.html, history/index.html, replay.html, evidence/index.html, .nojekyll exist); `test_every_href_resolves` (all relative `href`/`src` inside `_pages` exist); `test_no_external_or_loopback_urls` (no `http://127.`, `localhost`, `http(s)://` except the repo, release and Pages URLs); `test_no_secrets_in_pages` (none of the drill's check codes, tokens, operator key or pairing codes appear in any file); `test_numbers_match_evidence` (index claim markers equal `evidence/*.json`, reusing `tools/fill_claims` logic); `test_history_has_64_rows`; `test_replay_frames_match_drill` (frame count = drill steps × doors; replay page's door B at step 3 shows update 1); browser `test_replay_page_steps` (open `_pages/replay.html` via `file://` or a static server, click through steps, door B shows "Go · 10:30 → UD2.120" and "Spegel · 10:30 → UB5.132" at the final step, no network requests to `/api/`).
- [ ] **Step 2: Run** `python -m unittest tests.test_pages -v` → missing tool.
- [ ] **Step 3: Implement** (after C4, C6, A7, E1 and D5 screenshots are merged).
- [ ] **Step 4: Run** `python -m unittest tests.test_pages -v` and the e2e replay test; open `_pages/index.html` locally and click every link.
- [ ] **Step 5: Commit** `feat: GitHub Pages build of real drill output, history and evidence`.
- [ ] **Step 6 (team, after the repo is public, Task E5 step 1):** enable Pages: `gh api -X POST repos/Krishiv1611/wrong_door/pages -f "source[branch]=gh-pages" -f "source[path]=/"`; publish from the frozen commit in Task F; check `https://krishiv1611.github.io/wrong_door/` from a logged-out browser (200, every link works). Record the check in EVIDENCE.

### Task E6: Human checks, recorded as they happen (§3 phone, §7 blind test, §10 soak/second machine/explanations)

**Owner:** whole team. Each result goes into `docs/EVIDENCE.md` → "Manual and physical checks" with who, when, device, outcome, and the first failure if any. Nothing is written in advance.

- [ ] Phone on a trusted LAN (`python -m wrongdoor --lan`): pair a door, post and remove a sheet as a volunteer, disconnect Wi-Fi mid-post and retry.
- [ ] Blind retest with `BLIND_TEST_FINAL.md` prompts, corrected sample sheet ID `S-UD2.218A-2-01` and "4 characters"; targets (first preview ≤ 30 s, unaided completion ≤ 2 min) recorded as measured, first wrong answer kept.
- [ ] 6 h soak on a spare machine: `python tools/soak.py --hours 6 --doors 20 --out evidence/` after E3; if not completed by Mon 06:00 UTC it is "not run".
- [ ] Fresh clone and the ZIP on a second machine (Windows + one of macOS/Linux): launch, drill, verify.
- [ ] Each teammate explains, unprompted: the solver's minimum bound, why receipts expire, what a restart preserves. Gaps become README/LIMITS fixes.
- [ ] Registration details for each teammate and the submission form checked.

### Task E7: Code tidy touched by the fixes (P2 structure row)

**Files:** only files already changed above

- [ ] **Step 1:** remove task-number comments made outdated by these changes; keep `ROUTES` as the registry; client timing comes only from `/api/policy`.
- [ ] **Step 2:** `python -m ruff check .` and the full suite green. Commit `refactor: remove outdated comments; one source for timing policy`.

---

## Task F: Freeze, record, merge, submit (§10 commands)

- [ ] **Step 1 (Sun 18:00 UTC):** all lane branches merged to `main`; `git diff --check` clean; tag `rc1`.
- [ ] **Step 2:** in an isolated dev environment, inspecting every exit code:

```powershell
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m ruff check .
python -m unittest discover -s tests -t . -v
$env:WRONGDOOR_E2E="1"; python -m unittest discover -s tests/e2e -t . -v; Remove-Item Env:WRONGDOOR_E2E
python -m wrongdoor verify
python -m wrongdoor verify --full --record
python tools/fill_claims.py
python -m unittest tests.test_claims tests.test_api_doc tests.test_readme -v
python tools/build_release.py
python tools/build_pages.py
python -m unittest tests.test_pages -v
```

- [ ] **Step 3:** review the evidence diff; commit evidence separately (`evidence: verify --full --record at <sha>`); push `main`; attach the ZIP to a GitHub release `v1.0.0` and run `python tools/build_pages.py --publish` (team authorizes both).
- [ ] **Step 4:** anonymous clone + ZIP download + launch + every Pages link checked from a machine not logged in to GitHub; submission filed with the repository URL, release link and Pages URL before **Mon 21 Dec 12:00 UTC**; no pushes after 18:00 UTC.

## Coverage map (every review item → task)

| Review item | Task |
|---|---|
| P0.1 wall closes live event | A2, D5 (wall behind Tools) |
| P0.2 off screen covers; 8 s vs 30 s | A1, A3, D3 |
| P0.3 volunteer over HTTP | D1, E6 |
| P0.4 partial/empty files, lost diagnostics, rename zeros | B1, B4 |
| P0.5 provenance across imports | B2 |
| P0.6 attendee event identity | C1, C2 |
| P0.7 drill reverts, history gets a drill | D4 |
| P0.8 ports, hidden stderr, port 0 printed | T0 |
| P0.9 reversed/unknown-room closures published | B3 |
| P0.10 private repo, AI statement, CI paused | E4, E5 |
| P0.11 per-day identity before truncation; midnight receipts | A4 |
| P1 lose-room defaults, reopen checkboxes | D5 |
| P1 stale preview/consent; demand/override/hold inputs; event switching | D2 |
| P1 two-write save, no-op revisions | B7, B6 |
| P1 request keys, exports, popups | D1, D2 |
| P1 sign polling | D3 |
| P1 coherent snapshot | A5 |
| P1 permanent rehearsal clock, go-live | B8 |
| P1 static site collisions and staging | C4 |
| P1 encoding, print layout, short URL, overflow, pages | C2, C3 |
| P1 report completeness | A7 |
| P1 frab durations, precision, XML diagnostics | B4 |
| P1 unknown seats as "impossible" | B5 |
| P1 bulk-file notice exemption, sliced reason, zero-change publish | B6 |
| P2 ledger growth, indexes | A8 |
| P2 history cost, interval lists, 35-room benchmark | A8, D5 (35 doors test) |
| P2 structure, timing copies, comments | A3, E7 |
| P2 THREATS wording | E2 |
| Proof 1–2 benchmark text, baselines, ended, grouped credit, both paths | E1 |
| Proof 3 load/soak measurement | E3 |
| Proof 4 verify scope, sweep reps, wording | E2 |
| Proof 5 oracle and naive calibration | A6 |
| Product: first 30 s / next 90 s, prototype, colours, viewports, keyboard | D5 |
| Product: historical ticket | C5 |
| Product: deliberate restart | D6 |
| Rival-borrow: ruled-out move counts, 293/340/364 | B5, D5 |
| Rival-borrow: deterministic drill command | C6 |
| Rival-borrow: claims linked to tests, README path tested | E4 |
| §10 ZIP, public repo, CI matrix, submission | E5, F |
| §3/§7/§10 human checks | E6 |
| Team request: GitHub Pages (landing page, attendee-site snapshot, incident report, 64-ticket history, sign replay, evidence) | E8, F |
