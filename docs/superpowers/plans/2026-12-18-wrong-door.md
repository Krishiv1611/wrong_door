# Wrong Door Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Hackathon rule.** This plan was written before kickoff. It contains **no project code**. Tests are written as tables: the test name, the inputs, and the exact expected values. Everything, tests included, is written **after Fri 18 Dec 23:30 IST**. After kickoff, copy this file to `docs/superpowers/plans/2026-12-18-wrong-door.md` in the repo.

**Goal:** Build Wrong Door: an offline, local day-of change desk for conferences. It repairs room losses with the fewest moves, takes manual changes, and publishes atomic revisions to independent door signs. Each sign tells holders of an old schedule where and when to go. The desk tracks which screens reported each change and which paper sheets are stale, and derives when the incident is closed.

**Architecture:**
- One Python process serving loopback HTTP, with SQLite (WAL) holding immutable revisions and every observation.
- Pure domain modules (`schedule`, `repair`, `views`) never touch I/O.
- `publish` and `store` own writes. `delivery` decides when an observation is trusted.
- Browser pages only render JSON decisions.

**Tech Stack:**
- Runtime: Python 3.10+ standard library only (`sqlite3`, `http.server.ThreadingHTTPServer`, `json`, `xml.etree.ElementTree`, `csv`, `hashlib`, `secrets`, `html`, `unittest`), plus plain HTML, CSS and ES-module JavaScript.
- Dev and CI only: ruff and Playwright (`requirements-dev.txt`).

**Spec:** `WRONG_DOOR_FINAL_PLAN.md` (rules, casebook values, UI wording, layers, gates) and `BLIND_TEST_FINAL.md`. Test IDs such as R01, E17 and M04 refer to the spec's §6 tables. **Read the spec row before writing the test.** The upgrades K1–K11 come from the spec's §0.6, which is drawn from the AgentWare judges' written remarks. Their tasks are marked **(K‹n›)** below.

## Global Constraints

- Python **≥ 3.10** (K1). On anything older, print one line and exit with code 2. CI runs 3.10 and 3.13. Don't use 3.11-only APIs (`tomllib`, `enum.StrEnum`, `datetime.UTC`, `hashlib.file_digest`, `contextlib.chdir`, `sqlite3.Blob`, exception groups, `fromisoformat` with a trailing `Z`). SQL avoids `RETURNING`, `STRICT` and `->>`. ruff uses `target-version = "py310"` with the `F` rules on.
- Runtime is standard library only, enforced by HY01. **No outbound network connections from the product.** A test enforces this (D09).
- Console output is ASCII-safe. No emoji or `→` in terminal output.
- Times use **half-open intervals** `[start, end)` in event-local time, taking the offset from the source. **Never use `zoneinfo`.**
- Room IDs are canonical: `"UD2.120 (Chavanne)"` → id `UD2.120`, label `Chavanne`.
- Assumed demand = **⌈0.8 × seats of the session's current room⌉**, marked `assumed`.
- Planner defaults: notice **5 min** (a start exactly at now + 5 counts as movable), **K = 6**, time limit **2.0 s**, room order by canonical ID, session ties broken by GUID.
- Timing: sign poll **2 s**; directions hidden after **8 s** without contact; a receipt counts only if it arrives within **10 s** of issue.
- Port: default **8765**, persisted in the data directory and reused on restart. If it's busy, print one line with a `--port` hint and exit with code 3.
- Request limits: JSON body **64 KiB**; uploads **8 MiB**; socket timeout **15 s**.
- Import limits: titles **≤ 300** characters; **≤ 5,000** sessions; **≤ 200** rooms; DOCTYPE or ENTITY rejected; UTF-8 only.
- Host allowlist: `127.0.0.1:<port>`, `localhost:<port>`, `[::1]:<port>` (plus the LAN IP only with `--lan`). Anything else gets **421**.
- Pairing: 6-digit code, single use, valid **120 s**. At most **5 failures per minute per client**; the code is burned after **10** failures.
- UI wording follows the spec's §2 table exactly. **None of these strings may appear in any UI:** `door_rev`, `epoch`, `serve_seq`, `ledger`, `binding`, `fingerprint` (W01).
- Sheet IDs: `S-<door>-<door_rev>-<nn>`, with `nn` two digits starting at `01`.
- **Sheet check codes (K4):** 4 characters from `23456789ABCDEFGHJKMNPQRSTUVWXYZ`, drawn with `secrets.choice`, printed under the ID and never returned by any task-list route. Compare case-insensitively, after stripping spaces.
- **Every tunable lives in `wrongdoor/rules.py` (K9).** No other module repeats one of these numbers as a literal. Only `notice_min` and `assumed_demand_pct` can be overridden per event.
- **Titles are never rejected for their characters (K9).** They are only escaped on output.
- **Actors:** a person's typed name, `script:<name>` or `simulated-door:<door>` (K11). Never record a script as a person.
- **History chain (K10):** each row of `revisions`, `receipts`, `sheet_events` and `screen_states` stores `prev_hash` and `row_hash = sha256(prev_hash + canonical_json(row without the two hash columns))`. There is one chain per event, appended in the same transaction as the row. The first `prev_hash` is 64 zeros.
- **Evidence (K10):** numbers in docs come only from `python -m wrongdoor verify --record` on a clean tree.
- **No silent failure (K5):** every failure path ends in a message a person sees. Handlers never let an exception kill the server.
- Git: merge or rebase, never squash. The casebook tests (`tests/test_casebook.py`) and `tests/oracle.py` need approval from both owners named in the spec. Commit expected answers, the CS01 counting rules and the SEQ02 naive-desk definition **before** the code that scores them.

## Review Focus

These are inputs the spec implies but no casebook row exercises, most likely first. Each has a test in its owning task.

1. **A door device with the wrong clock** (phones set 3 hours off). The sign must take "here now / up next" from the server's event time plus elapsed time since that response, never from the device clock. → Task 11, test `test_sign_ignores_device_clock`.
2. **A schedule whose offset differs from the laptop's timezone** (FOSDEM is +01:00, the laptop is in IST). Every surface shows 10:30, never 15:00. → Task 22, `test_times_stay_event_local`.
3. **A day boundary in a multi-day event.** A door at 23:59 on day 1 must not list day 2's sessions as "here now". → Task 8, `test_card_scoped_to_event_day`.
4. **A data directory with Unicode characters on Windows** (`C:\Users\Kŕish\…`). Start, publish and restart all work. → Task 10, `test_unicode_data_dir`.
5. **Seats reduced below a given demand.** The edit warns and requires confirmation, the confirmation is recorded, and previews then refuse to treat the over-capacity session as valid until it's resolved. → Task 22, `test_seat_reduction_below_demand`.

---

## File structure

| Path | Responsibility | Owner |
|---|---|---|
| `wrongdoor/__main__.py` | CLI: serve (default), `verify`, `--reset-demo`, `--lan`, `--port`, `--version` | P4 |
| `wrongdoor/model.py` | Frozen dataclasses only | P1 |
| `wrongdoor/rules.py` | Every tunable with its default and a one-line reason; `EventSettings` (K9) | P1 |
| `wrongdoor/schedule.py` | Intervals, canonical rooms, `validate`, `may_move`, `assumed_demand`, `diff` | P1 |
| `wrongdoor/repair.py`, `wrongdoor/baseline.py` | Planner, plus the direct and greedy baselines | P1 |
| `wrongdoor/formats/frab.py`, `wrongdoor/formats/csvtemplate.py` | Parsers and the `schedule.xml` exporter | P1 |
| `wrongdoor/fixtures/sample_4room.json` | The 4-room teaching sandbox (hand-written in-window) | P1 |
| `wrongdoor/store.py` | SQLite schema, migrations, transactions, `check_invariants` | P2 |
| `wrongdoor/publish.py` | Preview, publish, hold, manual changes | P2 |
| `wrongdoor/views.py` | Door cards, `door_rev`, the old-ticket rule, grouping, attendee and report projections, static-site render | P2 |
| `wrongdoor/delivery.py` | Bindings, issued cards, receipt validity, screen, paper and incident state, pairing | P4 |
| `wrongdoor/web.py` | Server, route table, access rules, Host allowlist, caps, static allowlist | P4 |
| `wrongdoor/verify.py` | Scorecard | P4 |
| `wrongdoor/history.py`, `wrongdoor/benchmark.py`, `wrongdoor/sweep.py` | L4 historical scenario, the old-ticket benchmark, and the CS01 closure sweep (K2) | P1 |
| `wrongdoor/loadgen.py` | `HeadlessDoor`, the scripted door client shared by LD01 and SOAK01 | P2 |
| `wrongdoor/static/` | `desk.html`, `desk.js`, `wall.html`, `sign.html`, `sign.js`, `volunteer.html`, `volunteer.js`, `drill.js`, `styles.css` | P3 (`drill.js`: P4) |
| `wrongdoor/templates/` | `attendee_*.html`, `print_sheet.html`, `report.html`, `static_site/*.html` | P3 |
| `tools/prepare_fosdem.py` | Dev-only: fetch J and A, check hashes, reduce, write provenance | P1 |
| `tools/soak.py` | Dev-only: SOAK01 (K7) | P2 |
| `evidence/` | `verify --record` output only: stamped JSON (K10) | P4 |
| `tests/` | One `test_<module>.py` per module, plus `test_casebook.py`, `reference.py`, `test_http_integration.py`, `test_drills.py`, `test_security.py`, `test_hygiene.py`; **`oracle.py`, `sequences.py`, `test_sequences.py`, `naive_desk.py`** (K6); `test_claims.py` (K10); `e2e/test_e17.py` (Playwright, dev only) | each owner (`oracle.py`: P2, reviewed by P4, because P4 wrote `delivery`) |
| `docs/` | `CONTRACTS.md`, `BUILD_LOG.md`, `CLAIMS.md`, `LIMITS.md`, `THREATS.md`, `EVIDENCE.md`, `AI.md`, `SETUP_AT_A_VENUE.md`, `API.md` | as in the spec |

**Every verification command** runs from the repo root, in this form:
```bash
python -m unittest discover -s tests -p "test_<module>.py" -v
```

---

## Layer 0 · Skeleton (H0 → Sat 05:00)

### Task 0: Repository, CI and contracts

**Files:**
- Create:
  - `README.md` (stub naming **Endurance**)
  - `.gitattributes` (`* text=auto eol=lf`)
  - `.github/workflows/ci.yml`
  - `CODEOWNERS`
  - `requirements-dev.txt`, `ruff.toml` (`target-version = "py310"`, rules `E`, `F`)
  - `.gitignore` (data directories, `*.db`, `*-wal`, `*-shm`, `*.log`, `evidence/scratch/`)
  - `docs/CONTRACTS.md`, `docs/BUILD_LOG.md`
  - `wrongdoor/__init__.py` (`__version__ = "0.1.0"`)
  - `wrongdoor/__main__.py`
  - `tests/__init__.py`
- Test: `tests/test_entrypoint.py`, `tests/test_hygiene.py`

**Interfaces:**
- Produces: `python -m wrongdoor --version` prints `wrongdoor 0.1.0`.
- `docs/CONTRACTS.md` freezes, in prose plus the tables from this plan: identifiers, the access table, the revision transition, the shapes of card, receipt and sheet, the outcome labels, and the R01 expected door cards.

- [ ] **Step 1: Write the failing tests**

| Test | Input | Expected |
|---|---|---|
| `test_version_flag` | `python -m wrongdoor --version` in a subprocess | exit code 0; stdout `wrongdoor 0.1.0` |
| `test_old_python_message` | call `check_python((3, 9))` | raises `SystemExit(2)`; message contains `Python 3.10` |
| `test_supported_python_passes` | `check_python((3, 10))` | returns `None` |
| `test_stdlib_only_imports` (HY01, K1) | parse every `wrongdoor/**/*.py` with `ast`; collect top-level names from `import` and `from` (skip relative imports) | every name is in `sys.stdlib_module_names` or equals `wrongdoor` |

- [ ] **Step 2:** `python -m unittest discover -s tests -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `check_python(version_info: tuple[int, int]) -> None` and an `argparse` CLI in `wrongdoor/__main__.py`.
- [ ] **Step 4: Set up CI.** The workflow runs on `ubuntu-latest`, `windows-latest` and `macos-latest`, each with Python `3.10` and `3.13` (K1). Steps: `ruff check .`, then `python -m unittest discover -s tests -v`. A guard step fails the job if the run reports `Ran 0 tests`.
- [ ] **Step 5:** Run the tests locally (PASS) and push. Expected: CI green on all 6 jobs.
- [ ] **Step 6: Commit**: `chore: repo, CI matrix, contracts, entrypoint, stdlib-only check`, from all four members' first commits. The first commit's time must be after 18:00 UTC on 18 Dec.

### Task 1: Model and schedule rules

**Files:**
- Create: `wrongdoor/model.py`, `wrongdoor/rules.py`, `wrongdoor/schedule.py`
- Test: `tests/test_schedule.py`, `tests/test_rules.py`

**Interfaces (Produces).** All dataclasses are frozen.

- `Room(id: str, label: str, seats: int | None, tags: frozenset[str] = frozenset(), has_screen: bool = True)`
- `Session(guid: str, title: str, room: str, start: datetime, end: datetime, demand: int | None = None, demand_kind: str | None = None, locked: bool = False, status: str = "scheduled", track: str | None = None, aliases: tuple[str, ...] = ())`
  - `status` is one of `scheduled`, `held`, `removed`.
  - `demand_kind` is `given` or `assumed`.
  - Datetimes are timezone-aware, carrying the source offset.
- `Closure(room: str, start: datetime, end: datetime, reason: str = "")`
- `Schedule(rooms: Mapping[str, Room], sessions: Mapping[str, Session])`
- `Violation(code: str, subject: str, message: str)`
  - Codes: `double_booked`, `over_capacity`, `missing_tag`, `room_closed`, `unknown_room`, `bad_interval`, `unknown_seats`.
- `canonical_room(raw: str) -> tuple[str, str]`
- `overlaps(a: tuple[datetime, datetime], b: tuple[datetime, datetime]) -> bool`
- `validate(s: Schedule, closures: Sequence[Closure] = ()) -> list[Violation]`
- `assumed_demand(seats: int, pct: int = rules.ASSUMED_DEMAND_PCT) -> int`: computes `(seats * pct + 99) // 100` with integer arithmetic only.
- `rules.py` (K9) holds module constants:
  - `NOTICE_MIN = 5`, `ASSUMED_DEMAND_PCT = 80`, `MAX_MOVES = 6`, `TIME_LIMIT_S = 2.0`;
  - `POLL_S = 2`, `HIDE_AFTER_S = 8`, `RECEIPT_WINDOW_S = 10`;
  - `JSON_CAP = 65536`, `UPLOAD_CAP = 8 * 2**20`, `SOCKET_TIMEOUT_S = 15`;
  - `PER_EVENT = ("notice_min", "assumed_demand_pct")`.
- `EventSettings(name: str, notice_min: int = NOTICE_MIN, assumed_demand_pct: int = ASSUMED_DEMAND_PCT)`. Each module reads its defaults from here.
- `may_move(sess: Session, now: datetime, notice_min: int = 5) -> str`
  - Returns `ok`, `running`, `locked` or `within_notice`.
- `diff(a: Schedule, b: Schedule) -> ScheduleDiff`
  - `ScheduleDiff(moved: tuple[str, ...], retimed: tuple[str, ...], added: tuple[str, ...], removed: tuple[str, ...])`, each holding sorted GUIDs.

- [ ] **Step 1: Write the failing tests**

| Test | Input | Expected |
|---|---|---|
| `test_canonical_room_with_nickname` | `"UD2.120 (Chavanne)"` | `("UD2.120", "Chavanne")` |
| `test_canonical_room_plain` | `"UD2.218A"` | `("UD2.218A", "UD2.218A")` |
| `test_half_open_adjacent` | 10:30–11:00 vs 11:00–11:10 | `False` |
| `test_overlap` | 10:30–11:10 vs 11:00–11:30 | `True` |
| `test_assumed_demand_rounds_up` | 446 / 363 / 532 | 357 / 291 / 426 |
| `test_assumed_demand_pct` | 446 at 70% | 313 |
| `test_no_duplicated_tunables` (`test_rules.py`) | grep `wrongdoor/**/*.py`, except `rules.py`, for the literals `8765`, `65536` and `0.8` | zero hits |
| `test_may_move_boundary` | start 10:30; now 10:25; notice 5 | `ok` |
| `test_may_move_within_notice` | start 10:30; now 10:26 | `within_notice` |
| `test_may_move_running` | start 10:30; now 10:35 | `running` |
| `test_may_move_locked` | `locked=True`; now 10:20 | `locked` |
| `test_validate_double_booked` | two sessions in B, 10:30–11:00 | one `Violation("double_booked", "UD2.218A", …)` |
| `test_validate_over_capacity_given_only` | given demand 400 in a 363-seat room → violation; assumed demand 400 → **no** violation | as stated |
| `test_validate_closed_room` | Go in A; closure A 10:30–11:00 | `room_closed` for Go's GUID |
| `test_diff_counts` | a schedule pair with 1 move, 1 retime, 1 add, 1 remove | each tuple has length 1 |

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3: Implement** the signatures above. In `validate`, check capacity only against `demand_kind == "given"`. Assumed demand is a planning input only, never a validity rule. This is the spec's "replays are structural" rule.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5: Commit**: `feat(schedule): model, half-open intervals, validate, may_move, diff`.

### Task 2: Teaching sandbox fixture

**Files:**
- Create: `wrongdoor/fixtures/sample_4room.json`, `wrongdoor/fixtures/__init__.py`
- Test: `tests/test_fixtures.py`

**Interfaces:**
- Produces: `load_sample() -> tuple[Schedule, datetime]`, returning the schedule plus the replay "now" of **2025-02-01T10:20:00+01:00**.

**The fixture**, hand-written in-window, with values from the spec's §2 table:

| Room | Seats | Screen | Session | Start–end | Demand |
|---|---|---|---|---|---|
| A = UD2.120 | 446 | yes | Go, "The state of Go" | 10:30–11:00 | 340 given |
| B = UD2.218A | 363 | yes | Spegel | 10:30–11:00 | 300 given |
| C = UB5.132 | 306 | yes | Iceberg | 10:30–11:00 | 280 given |
| D = UA2.220 | 292 | yes | — | — | — |

GUIDs are the real FOSDEM GUIDs, re-read in-window from the archive XML. Each session has `"source": "FOSDEM 2025 (CC BY 2.0 BE)"`, and demand is marked `"simulated": true`.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_sample_loads_and_is_valid` | `validate(sample) == []` |
| `test_sample_values` | rooms and seats exactly as in the table; replay now is 10:20 +01:00 |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Write the fixture and `load_sample`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat(fixtures): 4-room FOSDEM sandbox`.

### Task 3: Store and revisions

**Files:**
- Create: `wrongdoor/store.py`
- Test: `tests/test_store.py`

**Interfaces (Produces):**
- `Store.open(path: Path) -> Store`
  - Opens with WAL, `synchronous=FULL`, `busy_timeout=2000`. Runs migrations. Creates the data directory if needed.
- `Store.transaction() -> ContextManager[sqlite3.Connection]`
  - Issues `BEGIN IMMEDIATE`. Commits on success; rolls back on exception.
- `Store.create_event(kind: str, schedule: Schedule, replay_now: datetime | None) -> str`
  - Returns the event ID and writes **revision 1**.
- `Store.head(event_id) -> Revision`
- `Store.revisions(event_id) -> list[Revision]` (ascending)
- `Store.append_revision(conn, event_id, snapshot: Schedule, closures: tuple[Closure, ...], parent: int, source: str, reason: str, actor: str, idem_key: str, request_digest: str) -> Revision`
- `Store.find_by_idem_key(event_id, idem_key) -> Revision | None`
- `Revision(event_id, number, snapshot, closures, parent, source, reason, actor, published_at, idem_key, request_digest)`
- Tables: `events`, `revisions`, `issued_cards`, `receipts`, `sheets` (with `check_code`), `sheet_events`, `screen_states`, `bindings`, `settings` (holds the port).
- **Chain columns (K10):** `prev_hash` and `row_hash` on `revisions`, `receipts`, `sheet_events` and `screen_states`, written by `Store.chain_append(conn, event_id, table, row: dict) -> str` inside the caller's transaction. The walk that checks them comes in Task 29b.
- `check_invariants(store, event_id) -> list[str]`: returns an empty list when healthy.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_create_event_writes_rev1` | `head().number == 1`; its snapshot equals the input |
| `test_append_is_immutable` | appending rev 2 leaves rev 1's stored snapshot byte-identical |
| `test_transaction_rollback` | an exception inside `transaction()` leaves the head at 1 |
| `test_invariants_clean` | a fresh event gives `check_invariants == []` |
| `test_invariant_detects_double_booking` | rev 2 inserted directly with a double booking → one message containing `double_booked` |
| `test_chain_links_rows` | append revs 2 and 3 → rev 2's `prev_hash` equals rev 1's `row_hash`; rev 3's equals rev 2's; rev 1's `prev_hash` is 64 zeros |
| `test_chain_rolls_back_with_row` | an exception after `chain_append` inside `transaction()` → neither the row nor its hash persists; the next append links to the last committed row |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Snapshots are stored as canonical JSON (sorted keys, ISO datetimes with offsets).
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat(store): sqlite revisions, transactions, invariants`.

### Task 4: Web skeleton with Host allowlist and port persistence

**Files:**
- Create: `wrongdoor/web.py`
- Modify: `wrongdoor/__main__.py`
- Test: `tests/test_web.py`

**Interfaces (Produces):**
- `Route(method: str, pattern: str, handler: Callable, auth: str, lan_ok: bool)`
  - `auth` is one of `operator`, `door`, `volunteer`, `public`.
- `ROUTES: list[Route]`. This is the single route table; J7 generates the API doc from it.
- `make_server(store: Store, port: int, lan: bool) -> ThreadingHTTPServer`
- `resolve_port(store, requested: int | None) -> int`
  - Priority: the requested port, then the saved port, then 8765.
  - Saves the result.
- `serve(data_dir: Path, port: int | None, lan: bool) -> None`
  - Prints `Desk: http://127.0.0.1:<port>/desk#k=<operator_key>`. The key is 32 URL-safe characters from `secrets`.
- Route in this task: `GET /api/health` → `{"ok": true, "version": "0.1.0"}`.
- The static allowlist is a dict mapping URL path to a file under `wrongdoor/static/`.

- [ ] **Step 1: Failing tests** (a real server on a random free port in a thread)

| Test | Request | Expected |
|---|---|---|
| `test_health` | `GET /api/health`, `Host: 127.0.0.1:<p>` | 200 with the JSON above |
| `test_foreign_host_421` | same, with `Host: evil.example` | 421 and an empty body (D08) |
| `test_static_allowlist` | `GET /static/desk.js` | 200; `GET /static/../wrongdoor/store.py` and `/static/%2e%2e/x` → 404 (D04) |
| `test_body_cap` | `POST` with a 65 KiB JSON body to any API route | 413 |
| `test_port_persisted` | `resolve_port(store, None)` twice | both return the same port; a value is stored in `settings` |
| `test_busy_port_exits_3` | bind port P elsewhere, then `serve(port=P)` | `SystemExit(3)`; the message contains `--port` |
| `test_handler_error_is_visible` (K5) | a test-only route that raises `RuntimeError` | 500 with JSON `{"error": "internal", "error_id": <8 hex>}`; that `error_id` appears in the server log; the next `GET /api/health` → 200 |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Set the socket timeout to 15 s, and cap concurrent handlers with a `threading.BoundedSemaphore(64)`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat(web): server skeleton, host allowlist, static allowlist, port persistence`.

### Task 5: Door card round trip (the walking skeleton)

**Files:**
- Create: minimal `wrongdoor/views.py`, `wrongdoor/delivery.py`, `wrongdoor/static/sign.html`, `wrongdoor/static/sign.js`
- Modify: `web.py`
- Test: `tests/test_http_integration.py`

**Interfaces (Produces):**
- `GET /api/doors/{event}/{door}/card?binding=<id>&token=<t>` → `{card, fingerprint, door_rev, epoch, serve_seq, event_time}`
- `POST /api/doors/{event}/{door}/receipt` with `{binding, epoch, serve_seq, door_rev, fingerprint}` → `204`
- `delivery.issue_card(...)` and `delivery.accept_receipt(...)`, both completed in Task 9.

- [ ] **Step 1: Failing test.** `test_card_then_receipt_recorded`: create the sample event, bind door B, GET the card, POST its receipt. Expected: 204, and one row in `receipts`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the thinnest version: the card is a door ID plus its sessions; the sign polls every 2 s and posts a receipt after rendering.
- [ ] **Step 4:** Run → PASS. Then do it by hand: `python -m wrongdoor`, open `/sign?...`, and watch a receipt appear.
- [ ] **Step 5: Commit**: `feat: walking skeleton, stored card renders and reports` (the **G1 handoff**).

---

## Layer 1 · First incident (→ G2, Sat 20:00)

### Task 6: Planner (closed spec, honest outcomes)

**Files:**
- Create: `wrongdoor/repair.py`
- Test: `tests/test_repair.py`, `tests/test_casebook.py` (planner rows)

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `Move(guid: str, from_room: str, to_room: str)`
  - `RepairOutcome(kind: str, moves: tuple[Move, ...], tie_break_checked: bool, searched_to_k: int, explanation: tuple[str, ...], needs_decision: tuple[str, ...])`
    - `kind` is one of `plan_minimal`, `plan_unproven`, `no_plan_within_k`, `impossible`, `inconclusive`, `needs_decision`.
  - `repair(s: Schedule, closures: Sequence[Closure], now: datetime, notice_min: int = 5, max_moves: int = 6, time_limit_s: float = 2.0, clock: Callable[[], float] = time.monotonic) -> RepairOutcome`
  - `demand_for(sess: Session, s: Schedule) -> int`: given demand if present, otherwise `assumed_demand(seats of its room)`.

**Algorithm.** Not determined by the signature; follow the spec's §3 "The planner: closed spec" exactly:
- `placed` sessions are never displaced again;
- candidate rooms are tried in canonical-ID order;
- MRV selection, with ties broken by GUID;
- iterative deepening from |displaced| to K;
- prune when |homeless| > budget;
- cache only dead ends proven by an uninterrupted search;
- enumerate every solution at the minimal k (up to 200) for the tie-break, choosing **lexicographically largest sorted spare seats, smallest first**, then room IDs.

**Outcome rules:**
- `impossible` when a displaced session has zero eligible rooms ignoring occupants, **or** the search was exhausted up to (number of movable sessions) ≤ K.
- `inconclusive` when the clock passed the limit before any plan was found and before the search was exhausted.

- [ ] **Step 1: Failing tests.** In `tests/test_casebook.py`, one test per spec row, with the spec's exact values: `test_R01` … `test_R11`, `test_R14` … `test_R20`, `test_R22` … `test_R26`. For example:

| Test | Expected `kind` · moves |
|---|---|
| `test_R01` | `plan_minimal` · Go→UD2.218A, Spegel→UB5.132, Iceberg→UA2.220 · `tie_break_checked=True` |
| `test_R04` | `plan_minimal` · Go→UB5.132, Iceberg→UA2.220 |
| `test_R06` | `impossible` · explanation contains `364` |
| `test_R07` | `impossible` · explanation names UD2.218A as needed by both |
| `test_R18` | `needs_decision` · `needs_decision == (Go GUID,)` |
| `test_R19` | `needs_decision` · all three GUIDs |
| `test_R25` | `inconclusive`, with `clock` stubbed to jump 3 s after the first call |
| `test_R26` | K=6 → `no_plan_within_k`; K=7 → `plan_minimal` with 7 moves |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `repair` per the spec.
- [ ] **Step 4:** Run → PASS. **Never edit an expected value to make a test pass.** Disagreements go to P1 and P4.
- [ ] **Step 5: Commit**: `feat(repair): closed-spec planner with honest outcomes`.

### Task 7: Reference solver and differential test

**Files:**
- Create: `tests/reference.py`, which has **its own** eligibility code and imports nothing from `schedule.py` or `repair.py`
- Test: `tests/test_repair_differential.py`

**Interfaces:**
- Produces: `brute_force_min_moves(rooms, sessions, closures, now, notice) -> int | None`

- [ ] **Step 1: Failing test.** `test_differential_5000_seeds`, using `random.Random(seed)` for seeds 0–4999:
  - instances with ≤ 6 sessions and ≤ 5 rooms;
  - random intervals on a 5-minute grid, 10:00–12:00;
  - 10% locked sessions, random `now`.

  Assert: `repair(...)` is feasible exactly when the brute force is; when both are feasible and the outcome is `plan_minimal`, the move counts are equal; `validate(result) == []`. The whole test must finish in **< 20 s**.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the brute force as full enumeration over rooms.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `test(repair): independent brute-force differential` (P4 reviews).

### Task 8: Door projection and the old-ticket rule

**Files:**
- Modify: `wrongdoor/views.py`
- Test: `tests/test_views.py`

**Interfaces (Produces):**
- `Placement(room: str, start: datetime, end: datetime, rev: int)`
- `published_history(revs: Sequence[Revision], baseline_rev: int) -> dict[str, list[Placement]]`
- `door_rev(revs, door: str) -> int`
- `DoorCard(door: str, door_label: str, door_rev: int, unavailable: tuple[tuple[datetime, datetime], ...], here: tuple[CardSession, ...], redirects: tuple[Redirect, ...], grouped: tuple[TrackRedirect, ...], more_count: int)`
- `CardSession(guid, title, start, end, previously: str | None, is_new: bool, status: str)`
- `Redirect(guid, title, to_room: str | None, to_start: datetime | None, state: str)`
  - `state` is one of `go_to`, `started`, `ended`, `not_listed`, `on_hold`.
- `TrackRedirect(track, to_room, count, first_titles: tuple[str, str], same_times: bool)`
- `door_card(revs, door, baseline_rev, event_day: date) -> DoorCard`
- `card_fingerprint(card: DoorCard) -> str`
  - `sha256` of canonical JSON, including `door_rev`, excluding any clock or age.

**Rules, all from the spec:**
- compare **(room, start, end)**;
- drop a self-redirect only when room *and* time both match the current state;
- show at most 4 redirect lines, with `more_count` for the rest;
- group a track only when every session of that track that day is in one room with unchanged starts, and at least 3 of them moved away from this door.

- [ ] **Step 1: Failing tests**

| Test | Setup | Expected |
|---|---|---|
| `test_R01_cards` | revs 1 → 2 (the R01 plan) | B: here = Go, previously UD2.120; redirects = [Spegel → UB5.132 at 10:30]. A: unavailable 10:30–11:00 and Go → UD2.218A. `door_rev(B) == 2`; `door_rev(D) == 2` |
| `test_unaffected_door_keeps_door_rev` | a revision that only touches A | `door_rev` for B, C and D unchanged |
| `test_R12_cards` | revs 1 → 2 → 3 (reopen A, close B) | B: unavailable, Go → UD2.120, Spegel → UB5.132. A: here = Go, **no** redirects |
| `test_retime_same_room_not_dropped` | Swift pattern: 15:10 ↔ 15:25 in K.4.401 | two redirects in K.4.401, each with its new start |
| `test_overflow` | 20 redirects | 4 lines and `more_count == 16` |
| `test_grouping_only_when_safe` | a track split across 2 rooms | no grouped line |
| `test_card_scoped_to_event_day` (Review Focus 3) | door at 23:59 on day 1 | none of day 2's sessions in `here` |
| `test_fingerprint_ignores_clock` | the same card rendered at two event times | equal fingerprints |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat(views): door cards, door_rev, old-ticket rule, overflow, grouping`.

### Task 9: Delivery: bindings, issued cards, receipt validity, screen status

**Files:**
- Modify: `wrongdoor/delivery.py`
- Test: `tests/test_delivery.py`

**Interfaces (Produces):**
- `bind_door(store, event_id, door) -> tuple[str, str]`
  - Returns `(binding_id, token)`. Revokes any earlier binding for that door.
- `issue_card(store, event_id, door, binding_id, card: DoorCard, fingerprint: str, mono: float) -> IssuedCard`
- `IssuedCard(epoch: str, serve_seq: int, door_rev: int, fingerprint: str, issued_mono: float)`
- `accept_receipt(store, event_id, door, receipt: dict, mono: float) -> str`
  - Returns `counted`, `late`, or `rejected:<reason>`.
  - `<reason>` is one of `binding`, `epoch`, `not_issued`, `mismatch`.
  - **`late`** means either of two things: it arrived more than 10 s after its card was issued, **or** its `serve_seq` is lower than one already counted for this binding. A late receipt is stored and never counted.
- `screen_status(store, event_id, door, current_door_rev: int, mono: float) -> ScreenStatus`
  - `ScreenStatus(kind: str, last_door_rev: int | None, age_s: float | None)`
  - `kind` is one of `current`, `behind`, `no_contact`, `waiting`, `unassigned`, `unknown_since_restart`.
- `EPOCH`: a random hex string per process, read through `current_epoch() -> str`. `reset_epoch() -> str` starts a new one. Tests use it to simulate a restart in-process (Task 9's `test_epoch_change_unknown`, SEQ01).

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_counted_receipt_makes_current` | issue → receipt within 1 s → `counted`; status `current` |
| `test_late_receipt_not_counted` | receipt 11 s after issue → `late`; status not `current` |
| `test_E15_out_of_order` | issue #1, issue #2, receipt #2 → `counted`. Then the delayed receipt #1 arrives → `late`, and status still reflects #2. After update 3, status is `behind` until a fresh receipt #3 is `counted` |
| `test_age_from_issue_time` | a receipt counted 9 s after issue → age is measured from the issue time, so `age_s ≥ 9` |
| `test_rebind_revokes` | bind twice; a receipt from the first binding → `rejected:binding` (D01) |
| `test_mirror_cannot_ack` | a receipt with no binding → `rejected:binding` (E04) |
| `test_epoch_change_unknown` | after `reset_epoch()` (a simulated restart) → status `unknown_since_restart` until a new counted receipt |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Store every receipt, including late and rejected ones, with its verdict.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat(delivery): bindings, receipt ledger, screen status`.

### Task 10: Preview and publish

**Files:**
- Create: `wrongdoor/publish.py`
- Modify: `web.py` (routes)
- Test: `tests/test_publish.py`

**Interfaces (Produces):**
- `Preview(id: str, base_rev: int, inputs_hash: str, event_time: datetime, outcome: RepairOutcome | None, draft: Schedule, closures: tuple[Closure, ...])`
- `preview_closure(store, event_id, closures, demands: Mapping[str, int], now: datetime, notice_override_reason: str | None = None) -> Preview`
  - `inputs_hash` covers demands, closures, holds, locks, notice, the override reason and any confirmed shortfall (K8).
  - An override applies only to this preview. Nothing about it is stored on the event.
- `PublishResult(kind: str, revision: int | None, reason: str)`
  - `kind` is one of `ok`, `duplicate`, `conflict`, `expired`, `rejected`, `not_saved`.
  - `not_saved` (K5): the transaction failed (`sqlite3.OperationalError` or `OSError`). The head is unchanged. `web` maps it to **503**, with `reason` starting `Nothing was published:` and naming the cause.
- `publish(store, event_id, preview_id, idem_key, request_digest, actor, now) -> PublishResult`
  - Order of checks: idempotency key first, then head == base, then `inputs_hash`, then `may_move` for every moved session at `now`, then one transaction.
- `hold(store, event_id, guid, actor, idem_key, now) -> PublishResult`

**Routes:**
- `POST /api/events/{e}/preview`
- `POST /api/events/{e}/publish`
- `POST /api/events/{e}/hold`

All three use `auth="operator"`, which needs the `X-Operator-Key` header, a same-origin check, and a loopback client.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_publish_R01` | preview → publish → head 2; the snapshot matches R01 |
| `test_E05_conflict` | two previews from base 1; the first publishes; the second → `conflict` |
| `test_E06_duplicate_after_head_moved` | publish with key K → rev 2; another change → rev 3; re-send K with the same digest → `duplicate`, revision 2 |
| `test_same_key_other_digest` | key K with a new digest → `rejected` |
| `test_E16_expiry` | preview at 10:20; publish with `now` = 10:27 → `expired`, reason contains `starts in 3 minutes` |
| `test_operator_route_needs_key` | publish without the header → 403; from a non-loopback client with the key → 403 (D02); a cross-origin `Origin` header → 403 (D03) |
| `test_rejected_repair_leaves_head` | preview with Go 364 → outcome `impossible`; publish → `rejected`; head unchanged |
| `test_R27_override_scoped` (K8) | at 10:27, preview the R01 closure with `notice_override_reason="speakers agreed"` and publish (rev 2). Then, still at 10:27, preview closing UB5.132 10:30–11:00 with no override → the second outcome is `needs_decision`, naming Spegel |
| `test_write_failure_not_saved` (K5) | publish with a store whose `transaction()` raises `sqlite3.OperationalError("database or disk is full")` → `PublishResult("not_saved", None, …)`; the reason contains `Nothing was published`; head unchanged |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat(publish): preview binding, idempotency-first atomic publish, hold`.

### Task 11: Sign client and wall

**Files:**
- Modify: `static/sign.html`, `static/sign.js`
- Create: `static/wall.html`
- Test: `tests/test_http_integration.py` (protocol side); manual checklist in `docs/EVIDENCE.md`

**Interfaces:**
- Consumes: Task 5 routes.
- Produces: `classify(card: DoorCard, event_time: datetime) -> tuple[CardSession | None, CardSession | None]` in `views.py`, returning `(here_now, up_next)`. `sign.js` mirrors it exactly; the Playwright job checks they agree on the R01 and R12 cards.
- The sign keeps `{epoch, serve_seq, door_rev, fingerprint}` from the last card. It renders with `textContent` only.
- It posts its receipt after rendering. It hides directions after 8 s without a successful poll, and after `visibilitychange` back to visible until a fresh card arrives.
- **The event time shown = `event_time` from the response + `performance.now()` elapsed since that response.** Never `Date.now()`.
- The wall embeds 4 iframes, each with its own binding. Each has a **Pause** control that stops its requests entirely.

- [ ] **Step 1: Failing tests (headless protocol client in Python)**

| Test | Expected |
|---|---|
| `test_sign_ignores_device_clock` (Review Focus 1) | the sign's "here now / up next" logic, ported as a pure function `classify(card, event_time)` in `views.py` and mirrored in JS, gives the same result whatever the device clock says; a JS unit check runs in the Playwright job |
| `test_pause_stops_requests` | with the tile paused, the server log shows 0 requests from that binding for 10 s (an HTTP-level check, using the server's request counter) |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Run the manual checklist in Chromium: render, pause, resume, hidden-tab return.
- [ ] **Step 5: Commit**: `feat(sign): polling client, receipts, stale blanking, wall with pause`.

### Task 12: Desk: first screen, preview, slider, publish, delivery panel

**Files:**
- Create: `static/desk.html`, `static/desk.js`, `static/styles.css`
- Modify: `web.py` (`GET /api/events/{e}/state`)
- Test: `tests/test_http_integration.py`; Playwright later (Task 20)

**Interfaces:**
- `GET /api/events/{e}/state` → `{head, doors: [{door, label, here, screen: ScreenStatus, paper: PaperStatus}], replay_now, labels}`
- `PaperStatus` is filled in by Task 14. Until then it is `none`.
- Copy: **exactly** the spec's §2 wording table and first-screen sketch.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_state_wording_keys` | state JSON exposes `screen.kind` values only from the allowed set |
| `test_W01_no_internal_terms` | GET every desk, sign and attendee page and its JS → none of the 6 banned strings appears in rendered text or user-visible string literals. The check scans the files listed in a `UI_FILES` constant |
| `test_breakpoints_api` | `POST preview` with Go at 292 / 293 / 306 / 307 / 363 / 364 → moves 1 / 2 / 2 / 3 / 3 / `impossible` |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the desk, including the scenario label, replay badge, doors panel, **Lose a room…** and the Go demand slider. Add the **lost-contact banner** (K5): `desk.js` polls `GET /api/health` every 2 s, shows the banner after 2 consecutive failures, and clears it on the next success. Task 20 tests it in a browser.
- [ ] **Step 4:** Run → PASS. Manual check: keyboard-only flow; narrow width.
- [ ] **Step 5: Commit**: `feat(desk): first screen, preview, slider, publish, delivery panel`.

### Task 13: Attendee lookup and print sheet

**Files:**
- Create: `templates/attendee_search.html`, `templates/attendee_talk.html`, `templates/print_sheet.html`
- Modify: `views.py`, `web.py`
- Test: `tests/test_views.py`, `tests/test_http_integration.py`

**Interfaces (Produces):**
- `attendee_lookup(revs, query: str, baseline_rev: int, now: datetime) -> list[AttendeeAnswer]`
  - Matches title, aliases, old room or GUID.
- `AttendeeAnswer(guid, title, room: str | None, start: datetime | None, state: str)`
- `SheetTicket(sheet_id: str, check_code: str)`
- `create_sheet(store, event_id, door, door_rev, mono) -> SheetTicket`
  - The sheet ID looks like `S-UD2.218A-2-01`. The check code is 4 characters from the alphabet in Global Constraints (K4).
- Routes:
  - `GET /t/{guid}`: public, server-rendered, works without JavaScript.
  - `GET /find?q=`: public.
  - `POST /api/events/{e}/sheets`: operator; returns `{sheet_id, url}`. The code appears only on the print page.
  - `GET /print/{sheet_id}`: operator.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_lookup_by_old_room` | after R01, `q="UD2.218A"` → includes Spegel (now UB5.132) and Go (arriving) |
| `test_E13_title_change` | rename Go in rev 3; `/t/<go-guid>` resolves; the old title still finds it |
| `test_sheet_ids_increment` | two sheets for B at `door_rev` 2 → `-01`, `-02` |
| `test_print_has_id_and_revision` | the print HTML contains the sheet ID in large text, the check code under it, `Update 2`, and the generation time |
| `test_check_code_alphabet` | 200 sheets → every code has 4 characters, all from the alphabet; none contains `0`, `O`, `1`, `I` or `L` |
| `test_E10_html_title_literal` | title `<script>alert(1)</script>` → escaped in every template |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat: attendee lookup by old room, print sheets with IDs`.

> **Gate G2 (Sat 20:00).** A non-author, from a fresh clone on Windows, goes: preview → pause B → publish → B outstanding → reconnect. Then R01, R07 and one invalid edit. Record the result in `BUILD_LOG.md`. **S1** follows by 23:00.

---

## Layer 2 · Protect the core (→ G3 Sun 11:30, G4 Sun 20:00)

### Task 14: Sheets, screens and derived closure

**Files:**
- Modify: `delivery.py`, `static/desk.js`
- Create: `static/volunteer.html`, `static/volunteer.js`
- Test: `tests/test_delivery.py`, `tests/test_drills.py`

**Interfaces (Produces):**
- `record_sheet_event(store, event_id, sheet_id, action: str, actor: str, idem_key: str, check_code: str | None, desk_reason: str | None = None) -> str` (K4)
  - `action` is `posted` or `removed`.
  - Returns `recorded`, `duplicate`, `rejected:code` or `rejected:reason_required`.
  - The volunteer route always passes `check_code`. The operator route may pass `None` only with a non-empty `desk_reason`, and the event is stored with `via_desk=True`.
  - A rejected attempt is stored with its verdict and never changes paper status.
- `confirm_screen_off(store, event_id, door, actor) -> None`
- `PaperStatus(kind: str, posted_sheets: tuple[str, ...], stale_sheets: tuple[str, ...])`
  - `kind` is one of `none`, `current`, `stale_present`.
- `IncidentState(doors: Mapping[str, DoorState], closed: bool, actions: tuple[str, ...])`
- `DoorState(screen: ScreenStatus, paper: PaperStatus, screen_off_confirmed: bool, covered: bool)`
- `incident_state(store, event_id, mono) -> IncidentState`, using the spec's covered-door rule. Until Task 24 adds the no-screen flag, the third branch of that rule stays inactive.
- Volunteer routes: `GET /api/vol/{e}/tasks` and `POST /api/vol/{e}/sheet`, both with `auth="volunteer"`.
- `create_volunteer_link(store, event_id) -> str` (operator route `POST /api/events/{e}/volunteer-link`) returns a local URL carrying a volunteer token in the `#fragment`. The desk's **Open volunteer view** button uses it. LAN pairing (Task 26) issues the same kind of token.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_E08_print_does_nothing` | create a sheet only → paper `none` |
| `test_posted_current` | post `S-B-2-01` at `door_rev` 2 → `current` |
| `test_E18_two_sheets` | post `-2-01` and `-3-01`, remove only `-3-01` → `stale_present` with `stale_sheets == ("S-UD2.218A-2-01",)` |
| `test_duplicate_post_idempotent` | post twice with the same key → second call returns `duplicate` |
| `test_E19_sheet_does_not_cover_live_behind_screen` | screen `behind`, current sheet posted, no confirmation → `covered=False`; after `confirm_screen_off` → `True` |
| `test_closed_only_when_all_covered_and_no_stale` | the stage table from the spec |
| `test_E21_wrong_code_rejected` (K4) | S-B-2-01 is posted and stale; report `removed` with a wrong code → `rejected:code`; still `stale_present`; incident not closed; one rejected row stored |
| `test_E21_right_code_removes` | the same with the printed code typed in lower case with a space (for example `"k7 qx"`) → `recorded`; stale cleared |
| `test_E21_desk_override_needs_reason` | operator call with `check_code=None` and no reason → `rejected:reason_required`; with a reason → `recorded`, and the report row says `marked at the desk without the code` |
| `test_tasks_never_expose_codes` | the `GET /api/vol/{e}/tasks` JSON contains no check code |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the logic, the desk wording (⚠ **OLD SHEET STILL UP**), and the volunteer task list.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat(delivery): sheet lifecycle, screen-off confirmation, derived incident closure`.

### Task 15: The second change in one publish

**Files:**
- Modify: `publish.py`, `static/desk.js`
- Test: `tests/test_casebook.py`, `tests/test_publish.py`

**Interfaces:**
- `preview_closure` accepts `reopen: Sequence[str]` (room IDs whose closures to remove) together with new `closures`, and computes the repair **from the current head**.
- Rollback goes through `preview_restore(store, event_id, target_rev, now) -> Preview`. That returns `rejected`, with the violated constraint named, if the target arrangement is invalid today.

- [ ] **Step 1: Failing tests**: `test_R12` (one publish produces rev 3 with the spec's door texts, via Task 8's cards), `test_R13` (restoring rev 1 while A is closed → `rejected`; head unchanged), `test_R20_hold_then_replan`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the logic and the desk UI.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit**: `feat(publish): reopen-and-close in one revision, guarded restore`.

### Task 16: Restart and crash drills

**Files:**
- Create: `tests/test_drills.py` (subprocess server)
- Modify: `web.py` (fault points enabled only when the env var `WRONGDOOR_FAULT` is set **and** the store is in a temp directory)

**Interfaces:**
- Fault names: `before_commit`, `after_commit_before_response`, `mid_receipt`, `mid_sheet_event` (kill), and `write_fails`, which raises `sqlite3.OperationalError("database or disk is full")` inside the publish transaction instead of killing (K5).
- `run_kill_drill(seed: int) -> KillResult(seed, fault, head_ok: bool, partial_writes: int, duplicate_revisions: int, same_port: bool)` in `tests/test_drills.py`: picks a fault point and a moment with `random.Random(seed)`.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_E07_before_commit` | kill at `before_commit` → restart → head 1 |
| `test_E07_after_commit` | kill after commit → head 2; a retry with the same key → `duplicate` |
| `test_E07_mid_receipt` | kill mid-receipt → restart on the **same port** → statuses `unknown_since_restart` → doors report again → `current` |
| `test_unicode_data_dir` (Review Focus 4) | data directory `tmp/Kŕish dir/` → start, publish, restart all OK |
| `test_E23_write_fails_http` (K5) | `write_fails` set; `POST publish` → 503 with `Nothing was published`; `GET state` → 200 with the old head; one stderr line containing `disk is full` |
| `test_E24_random_kills` (K6) | `run_kill_drill` for seeds 0–4 in the default suite, and 0–49 under `WRONGDOOR_FULL=1` → every result has `head_ok`, `partial_writes == 0`, `duplicate_revisions == 0` and `same_port`; the test prints `N/N recovered` |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the fault points (no-ops unless both conditions hold) and use `Popen.kill()`.
- [ ] **Step 4:** Run → PASS on Windows and Linux in CI.
- [ ] **Step 5: Commit**: `test(drills): crash at three points, same-port restart`.

### Task 17: Incident report

**Files:**
- Create: `templates/report.html`
- Modify: `views.py`, `web.py`
- Test: `tests/test_views.py`

**Interfaces:**
- `report(store, event_id, mono) -> Report`
  - One row per affected door: `old_assignment`, `new_assignment`, `latest_counted` (`door_rev` and age), `sheets_up`, `action_needed`, `revisions`.
- `GET /report/{e}`: operator. HTML, with a **Download HTML** button.

- [ ] **Step 1: Failing test**: `test_report_after_E17_midpoint`. Row B shows `S-UD2.218A-2-01` stale and an action that contains `remove`.
- [ ] **Steps 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit**: `feat(report): compact incident report`.

### Task 18: `verify` scorecard and load check

**Files:**
- Create: `wrongdoor/verify.py`
- Modify: `__main__.py`
- Test: `tests/test_verify.py`

**Interfaces:**
- `run_verify(sections: Sequence[str] | None = None, full: bool = False) -> VerifyReport`
- `git_state() -> GitState(commit: str | None, dirty: bool | None)`, read with `git rev-parse HEAD` and `git status --porcelain` in a subprocess. Both are `None` when there is no `.git`.
- `record_evidence(report: VerifyReport, out_dir: Path) -> list[Path]` (K10) writes one `evidence/<section>.json` per section: `{section, commit, dirty, python, sqlite, os, date_utc, command, counts, details}`. It raises `SystemExit(4)` with one line when `dirty` is not `False` or `commit` is `None`.
- `HeadlessDoor(base_url, event_id, door, token)` in `wrongdoor/loadgen.py`, with `poll_once() -> float` (card latency in seconds; it posts the receipt). LD01 and SOAK01 both use it.
- `VerifyReport(sections: tuple[SectionResult, ...], ok: bool)`
- `SectionResult(name, automated, passed, failed, skipped, unsupported, seconds, first_failure: str | None)`

**Sections:**
- `unit` (runs the unittest suite in-process);
- `differential`;
- `drills` (E15–E19, E06, E07);
- `e17_http`;
- `load` (LD01: 50 headless doors). **Duration is my call**, because the spec's 60 s doesn't fit inside its own 90 s budget. `verify` runs it for **20 s** by default. `python -m wrongdoor verify --load-seconds 60` runs the spec's full 60 s, and that run's figure is the one recorded in `EVIDENCE.md`. With `--quick`, it runs for 5 s and is used in the unit tests;
- `security` (D01–D06, D08, D09);
- `wording` (W01).

`--full` adds E17 × 20 and E24 × 50, and runs the load check for 60 s. Later tasks add sections `sequences` (20b), `real_event`, `roundtrip`, `api_doc`, `benchmark`, `sweep` (27b) and `chain` (29b). The **first** line printed is `wrongdoor <version> · commit <sha or unknown> · tree clean|dirty|unknown · Python <x.y.z> · SQLite <x.y.z>`. The last line printed is exactly:
*"Not covered here: browser rendering (see the Playwright CI job), printing, human comprehension (see the blind test), video access."*

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_zero_collected_fails` | a section that collects 0 checks → `ok=False` |
| `test_required_skip_fails` | a required check skipped → `ok=False` |
| `test_ascii_output` | the printed report encodes as ASCII |
| `test_load_section_reports_latency` | the `load` section (quick mode) has `failed == 0` and a `first_failure` of `None`, and its output includes `p50` and `p95` |
| `test_header_line` (K10) | the first printed line matches the format above |
| `test_record_refuses_dirty_tree` (K10) | in a temp git repo with an uncommitted file, `--record` → `SystemExit(4)`, and no file is written |
| `test_record_stamps_commit` | in a clean temp repo, every written JSON has `commit` equal to `HEAD` and `dirty: false` |

- [ ] **Steps 2–4:** FAIL → implement → PASS. The full `python -m wrongdoor verify` must run in **< 90 s**.
- [ ] **Step 5: Commit**: `feat(verify): scorecard, load check, stamped evidence, honest coverage line`.

### Task 19: Guided drill (J1)

**Files:**
- Create: `static/drill.js`
- Modify: `delivery.py`, which gains `drill_checks(store, event_id, mono) -> tuple[DrillCheck, ...]`
- Test: `tests/test_delivery.py`

**Interfaces:**
- `DrillCheck(step: int, text: str, ok: bool, why: str)` for the 7 steps of E17. The text for the sheet steps tells the judge that the check code is on the print view (K4).
- `GET /api/events/{e}/drill`: operator.

- [ ] **Step 1: Failing tests**: `test_E20_checks_from_state` covers two cases.
  - Run the E17 steps over HTTP: each `ok` flips only after the real state change.
  - Skip actually pausing B: step 3's check stays `ok=False`, and `why` contains `B has reported update 2`.
- [ ] **Steps 2–4:** FAIL → implement (the panel only *displays* the checks and never triggers actions) → PASS.
- [ ] **Step 5: Commit**: `feat(drill): guided drill with live checks from real state`.

### Task 20: Browser run of E17 (dev and CI only)

**Files:**
- Create: `tests/e2e/test_e17.py`
- Modify: `.github/workflows/ci.yml`, adding an `e2e` job on Ubuntu that installs `requirements-dev.txt` and runs `playwright install chromium`

- [ ] **Step 1: Failing tests.**
  - `test_e17`: the full E17 in Chromium. The volunteer types the code read from the print page. Assert on the **rendered text** of door B at each stage (wording taken from the spec), the amber stale-sheet state, and the restart behaviour.
  - `test_E22_lost_contact_banner` (K5): with the desk open, kill the server. Within 5 s the banner text contains `Lost contact with Wrong Door` and `python -m wrongdoor`. Restart on the same port: the banner disappears within 5 s, with no page reload.
- [ ] **Steps 2–4:** FAIL → fix whatever the browser reveals → PASS.
- [ ] **Step 5: Commit**: `test(e2e): E17 and the lost-contact banner in a real browser`.

### Task 20b: Sequence fuzz with an independent oracle (SEQ01) (K6)

**Files:**
- Create: `tests/oracle.py` (imports nothing from `wrongdoor.delivery`), `tests/sequences.py`, `tests/test_sequences.py`
- Modify: `wrongdoor/verify.py` (section `sequences`)

**Interfaces:**
- Consumes: Tasks 9, 10, 14 and 21's manual changes, if they exist yet; until then the step list leaves them out. Also `delivery.reset_epoch()`.
- Produces:
  - `Oracle()`, restating the spec's §3 receipt and closure rules in its own code. Its methods:
    - `on_publish(door_revs: Mapping[str, int])`, `on_issue(door, binding, epoch, serve_seq, door_rev, mono)`, `on_receipt(door, binding, epoch, serve_seq, door_rev, fingerprint_ok: bool, mono)`;
    - `on_rebind(door, binding)`, `on_restart(epoch)`, `on_sheet(sheet_id, door, door_rev, action, code_ok: bool)`, `on_screen_off(door)`;
    - `state(door, mono) -> str` (the `ScreenStatus.kind` values);
    - `closed(mono) -> bool`.
  - `STEP_KINDS = ("publish", "pause", "resume", "poll", "receipt_now", "receipt_late", "receipt_drop", "receipt_dup", "receipt_reorder", "rebind", "restart", "print", "post", "remove", "wrong_code", "screen_off", "advance_clock")`
  - `run_sequence(seed: int, steps: int = 40) -> SequenceResult(seed, steps_run, disagreements: tuple[str, ...], invariant_errors: tuple[str, ...])`. It drives the real `store`, `publish` and `delivery` in a temp directory on a fake monotonic clock, and feeds the oracle what it did.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_oracle_matches_spec_examples` | the oracle alone reproduces E15's and E19's expected states, and the spec's stage table for closure |
| `test_seq01_default` | seeds 0–99 → every result has empty `disagreements` and `invariant_errors` |
| `test_seq01_full` | under `WRONGDOOR_FULL=1`, seeds 0–999, the same. The test prints the count and finishes in < 60 s |
| `test_seq01_catches_a_planted_bug` | with `delivery` monkeypatched to count late receipts, some seed in 0–99 reports a disagreement. This proves the harness can fail |

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement the oracle from the spec text, not from `delivery.py`, then the driver. A failing seed is printed as `SEQ01 seed=<n> step=<k>: <door> oracle=<a> desk=<b>`. Copy it into `tests/test_sequences.py` as a named regression test.
- [ ] **Step 4:** Run → PASS. P2 writes `oracle.py` and P4 writes the driver. Each reviews the other's file line by line against the spec.
- [ ] **Step 5: Commit**: `test(sequences): SEQ01 random sequences against an independent oracle`.

### Task 20c: Soak harness (SOAK01) (K7)

**Files:**
- Create: `tools/soak.py`
- Modify: `web.py` (operator route `GET /api/events/{e}/invariants` → `{"errors": [...]}`)
- Test: `tests/test_soak.py`

**Interfaces:**
- `python tools/soak.py --hours H --doors 20 --change-every 300 --restart-every 3600 --out evidence/`. It also takes `--minutes M` for short runs.
- **What it drives:**
  - It starts the server as a subprocess on a fresh data directory, with `HeadlessDoor` clients.
  - It acts as `script:soak-operator`, making a manual change or repair every `--change-every` seconds.
  - It acts as `script:soak-volunteer`, posting and removing sheets with their codes.
  - It pauses a random door for 30–90 s every 10 minutes.
  - It kills (`Popen.kill`) and restarts the server every `--restart-every` seconds.
- **Every 60 s it samples:**
  - `rss_mb`, from `/proc/<pid>/status` on Linux; `null` elsewhere, and the report says so;
  - `db_mb`, card latency p50 and p95, and errors;
  - `invariants_ok`, from the route above;
  - `oracle_disagreements`: an `Oracle` fed by the harness's own doors, compared with the desk's `state` JSON.
- **Output:** `evidence/soak-<sha>.json` with `{commit, dirty, started_utc, hours, samples: [...], restarts: [{t, down_s}], publications, lost_publications, actors}`.

- [ ] **Step 1: Failing test.** `test_soak_smoke`: `--minutes 2 --doors 3 --change-every 20 --restart-every 45`. Expected:
  - the JSON exists, with at least 2 samples and at least 2 restarts;
  - `lost_publications == 0` and every `invariants_ok` is true;
  - `actors` lists only `script:` and `simulated-door:` names.
- [ ] **Steps 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit**: `tools: SOAK01 overnight soak harness`.
- [ ] **Step 6 (Sun 23:30, L pair):** on the spare machine, check out the `s2` tag, run `--hours 6`, and leave it running. On Monday at 08:30 the E pair reads the JSON. Any invariant violation, oracle disagreement or lost publication is a stop-the-line finding.

> **Gates.** **G3 (Sun 11:30):** Tasks 14–16 are green. **G4 (Sun 16:00–20:00):** E17 passes in the browser and over HTTP, SEQ01 is green at 1,000 seeds, and the outsider pilot runs (`BLIND_TEST_FINAL.md`). **S2** by 23:00, then Task 20c Step 6.

---

## Layer 3 · Real event (Sunday, in this order, each after the previous is green)

### Task 21: Manual changes

**Files:**
- Modify: `publish.py`, `static/desk.js`
- Test: `tests/test_manual_changes.py`

**Interfaces:**
- `ManualChange(kind: str, guid: str | None, to_room: str | None, to_start: datetime | None, to_end: datetime | None, new_session: Session | None, swap_with: str | None, confirm_shortfall: bool = False)`
  - `kind` is one of `move`, `swap`, `retime`, `cancel`, `add`.
- `preview_manual(store, event_id, changes: Sequence[ManualChange], now) -> Preview`
  - The draft goes through `validate`. Double-booking is **always** rejected. A seat shortfall is rejected unless `confirm_shortfall`, and a confirmed shortfall is written into the revision reason.
  - The confirmation and the demands it covered are part of `inputs_hash` (K8), so a later demand change makes publish return `expired` with the reason `the seat warning you confirmed has changed`.

- [ ] **Step 1: Failing tests**: `test_M01` … `test_M07`, with the spec's expected results. M01 swaps two talks in one revision. M04 cancels and adds in the same slot (the new talk is marked `is_new`; the old one is `not_listed`).
- [ ] **Steps 2–4:** FAIL → implement, including the editor UI → PASS.
- [ ] **Step 5: Commit**: `feat: manual move, swap, retime, cancel, add`.

### Task 22: Use my schedule (formats, upload, seats)

**Files:**
- Create: `wrongdoor/formats/__init__.py`, `wrongdoor/formats/frab.py`, `wrongdoor/formats/csvtemplate.py`
- Modify: `web.py`, `static/desk.js`
- Test: `tests/test_formats.py`, `tests/test_security.py`

**Interfaces:**
- `parse_frab(data: bytes) -> ParseResult`
- `parse_csv(data: bytes, rooms_csv: bytes | None) -> ParseResult`
- `ParseResult(schedule: Schedule | None, errors: tuple[ParseError, ...], summary: ImportSummary)`
- `ImportSummary(rows_read: int, imported: int, rejected: int, blank: int, ignored_columns: tuple[str, ...], unknown_seat_rooms: tuple[str, ...], derived_ids: int)`, where `rows_read == imported + rejected + blank` always holds (K9)
- `ParseError(where: str, message: str)`, for example `row 7, column start`
- `export_frab(s: Schedule, meta: Mapping[str, str]) -> bytes` (used by Task 28)
- CSV columns and the `rooms.csv` format are exactly as in the spec's F2 table.
- `POST /api/events/import` (operator, multipart, ≤ 8 MiB) → `{event_id}` or `{errors}`
- `POST /api/events/{e}/rooms` (operator): seats, label and screen edits, recorded as a revision
- `POST /api/events/{e}/settings` (operator) with an `EventSettings` body (K9): recorded as a revision; `notice_min` and `assumed_demand_pct` feed every later preview
- The desk shows the `ImportSummary` after every import, with each rejected row and its reason

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_U01_frab` | a minimal 3-room `schedule.xml` written in-window → schedule; any room missing seats → `unknown_seats` flag, and the planner skips it |
| `test_U02_csv_google_export` | BOM + CRLF + a quoted comma + a 2-day file → parsed; a bad time in row 7 → error `row 7, column start` |
| `test_U03_hostile` | DOCTYPE, ENTITY, a 9 MiB file, invalid UTF-8, duplicate GUIDs → each rejected with a located error; no event created |
| `test_U06_odd_titles_survive` (K9) | the spec's 12-title fixture (written in-window) → all imported; every title is equal after `unicodedata.normalize("NFC", …)` on the card JSON, the attendee page text, the static site and the print page, and after `export_frab` plus re-import once Task 28 exists; the *cancelled* title is flagged `needs_review`, and its status stays `scheduled` |
| `test_U07_summary_accounts_for_rows` (K9) | a CSV with 1 blank row, 1 duplicate `id`, an extra column `notes` and a bad time in row 7 → `rows_read == imported + rejected + blank`; `rejected == 2`; `ignored_columns == ("notes",)`; both rejected rows listed with reasons |
| `test_U10_settings` (K9) | set `notice_min=10` → a new revision; the R24 case at 10:25 → `needs_decision`. Set `assumed_demand_pct=70` → assumed demand for a 446-seat room becomes 313; given demands unchanged |
| `test_U04_isolated` | import alongside an existing event → a new event ID; the old head unchanged |
| `test_times_stay_event_local` (Review Focus 2) | a +01:00 file on a machine with `TZ=Asia/Kolkata` → card times are `10:30` |
| `test_seat_reduction_below_demand` (Review Focus 5) | lower B to 250 while Spegel's demand is 300 (given) → warning; confirm → recorded; a preview then reports `over_capacity` for Spegel |

- [ ] **Steps 2–4:** FAIL → implement (parser, import summary, seats-and-settings table UI, a downloadable template) → PASS.
- [ ] **Step 5: Commit**: `feat: import schedule.xml or CSV template, import summary, seats and settings`.

### Task 22b: Load a newer version (K3)

**Files:**
- Modify: `wrongdoor/formats/__init__.py`, `publish.py`, `web.py`, `static/desk.js`
- Test: `tests/test_reimport.py`

**Interfaces:**
- Consumes: Task 22's parsers, Task 1's `diff`, and Task 21's manual-change rules.
- Produces:
  - `ReimportSummary(moved: tuple[str, ...], retimed: tuple[str, ...], added: tuple[str, ...], removed: tuple[str, ...], looks_replaced: int, new_rooms: tuple[str, ...])` (P1)
  - `reimport_summary(old: Schedule, new: Schedule, had_ids: bool) -> ReimportSummary` (P1). `looks_replaced` counts removed/added pairs with the same title on the same date. Such pairs arise only when `had_ids` is false.
  - `preview_reimport(store, event_id, data: bytes, fmt: str, now: datetime) -> tuple[Preview, ReimportSummary]` (P2). `fmt` is `frab` or `csv`.
- **Rules:**
  - Seats carry over by canonical room ID; new rooms get `seats=None`.
  - Removed sessions become `status="removed"`, never deleted, so old tickets still resolve to *no longer on the schedule*.
  - The draft obeys exactly the Task 21 rules.
- **Route:** `POST /api/events/{e}/reimport` (operator, multipart, ≤ 8 MiB) → `{preview, summary}`. The desk's **Load a newer version…** shows the summary before Publish.

- [ ] **Step 1: Failing tests**

| Test | Expected |
|---|---|
| `test_reimport_counts_fixture` | an in-window 4-room pair with 1 move, 1 retime, 1 add and 1 remove → each tuple has length 1; `looks_replaced == 0` |
| `test_U09_csv_without_ids` | change one talk's room in a CSV without `id` → `removed` and `added` each have length 1, `moved` is empty, and `looks_replaced == 1`. The same edit with an `id` column → `moved` has length 1 |
| `test_reimport_keeps_seats` | seats entered for UD2.218A survive; a room new in the file has `seats is None` |
| `test_reimport_removed_become_not_listed` | after publishing, a removed talk's old door shows the `not_listed` redirect |
| `test_U08_fosdem_j_to_a` | **only if** `validate` passes for both J and A (otherwise `skipTest` with the violation count, and the spec's fallback applies): create from J at Fri 31 Jan 12:00 +01:00, reimport A → 31 / 16 / 34 / 18 as in H01, with 1 talk in both `moved` and `retimed`; after publishing, AW1.121's card at 13:55 Saturday answers the Nextcloud BOF with H.3244 · 17:00 |

- [ ] **Steps 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit**: `feat: load a newer version of the schedule as one reviewed draft`.

### Task 23: Ask for demand only at the incident

- **Files:** modify `static/desk.js` and `publish.py`. Test: `tests/test_publish.py`.
- **Interfaces:** `preview_closure(..., demands=...)` treats any missing entry as `assumed_demand`. The response lists every affected session with `demand` and `demand_kind`.
- [ ] **Steps:** test `test_P03` (only affected talks are prompted, with defaults labelled `assumed`; entering 340, 300 and 280 reproduces R01) → FAIL → implement → PASS → commit `feat: demand prompt for affected talks only`.

### Task 24: Doors without screens, and start-of-day sheets

- **Files:** modify `delivery.py`, `publish.py` (**Print all doors**) and `static/desk.js`. Test: `tests/test_delivery.py`.
- **Interfaces:** `Room.has_screen`. `create_start_of_day_sheets(store, event_id) -> tuple[SheetTicket, ...]` creates `S-<door>-1-01` for every door, each with its own check code.
- [ ] **Steps:** tests `test_P01` and `test_P02` → FAIL → implement → PASS → commit `feat: no-screen doors, tracked start-of-day sheets`.

### Task 25: Static attendee site (J3)

- **Files:** create `templates/static_site/` and add `render_static_site(revs, baseline_rev, out_dir: Path, base_url: str | None) -> list[Path]` to `views.py`. Route `POST /api/events/{e}/static-site` (operator) writes `<data_dir>/site/<event>/`. Test: `tests/test_static_site.py`.
- QR codes appear on sheets only when `base_url` is set, using a vendored MIT JS encoder with its licence file recorded. Without one, the sheet prints the short URL.
- [ ] **Steps:** tests `test_A01`, `test_A02` and `test_A03` → FAIL → implement → PASS → commit `feat: static attendee site for the organizer's website`.

### Task 26: Phones and tablets over the LAN

- **Files:** modify `web.py` and `delivery.py` (`create_pairing_code`, `redeem_pairing_code`), and create `static/pair.html`. P1 writes `docs/SETUP_AT_A_VENUE.md`. Test: `tests/test_security.py`.
- **Interfaces:**
  - `--lan` adds the LAN IP to the Host allowlist and serves only routes with `lan_ok=True`.
  - `create_pairing_code(store, event_id, role: str, door: str | None) -> str`, where `role` is `door` or `volunteer`.
  - `redeem_pairing_code(store, code, client_ip, mono) -> tuple[str, str] | None`
- [ ] **Steps:**
  - tests `test_D07_bruteforce` (5 failures per minute, burned after 10, never succeeds);
  - `test_D10_spread_over_clients` (K8): 10 wrong guesses from 3 client IPs, each staying under its per-client limit → the code is burned, and the right code then fails;
  - `test_lan_operator_refused` (an operator route from the LAN IP → 403);
  - `test_pair_then_card`.

  → FAIL → implement → PASS → commit `feat: LAN pairing for door devices with hardening`.

> **Gate G4b (by Sun 20:00).** A non-author takes the sample sheet CSV (4 rooms, 12 talks, created in-window by P1) from upload to a closed incident in **≤ 15 min**, without help. Record the result in `BUILD_LOG.md`. Feature stop at 20:00.

---

## Layer 4 · Proof (Mon 07:30–10:30, only if L3 is green)

### Task 27: FOSDEM history and the old-ticket benchmark

- **Files:** create `tools/prepare_fosdem.py`, `wrongdoor/history.py`, `wrongdoor/benchmark.py`, `wrongdoor/data/fosdem2025/{J,A}.json` and `PROVENANCE.md`. Tests: `tests/test_history.py`, `tests/test_benchmark.py`.
- **Interfaces:**
  - `load_history() -> tuple[Revision, Revision]` (J as baseline rev 1, A as rev 2).
  - `run_benchmark() -> BenchmarkResult(rows: tuple[Row, ...], counts: Mapping[str, Mapping[str, int]])`
  - Systems compared: `current_only`, `timetable_search`, `wrong_door`.
  - Outcomes: `correct`, `wrong`, `missing`, `needs_review`.
- **Pinned SHA-256 values** (spec §2):
  - J: `e46b3a8e2587e0ddc56c5fb5bc506f2c2f54e1d2e699d3f3831a41fc7a8a98b1`
  - A: `958c70712f080ba4e55a35f9eb6bbec9e00c7e4482f7e2724d894ccc3cb45d94`

  `prepare_fosdem.py` refuses to write if a hash differs. **If that happens in-window** (the archive changed, or the capture is gone), stop Task 27. Record it in `EVIDENCE.md`, remove every historical claim from the README and video, and keep the 4-room simulation, as the spec's provenance rule requires.
- [ ] **Steps:** tests H01–H06 with the spec's exact values: 1,071 / 34 / 18 / 31 / 16 / 1 / 46; Nextcloud GUID `300f8a08-5aea-5a74-81bf-7eca3dc24f9c` resolves to H.3244 at 17:00. → FAIL → implement → PASS → add the `benchmark` section to `verify` → commit `feat: FOSDEM history scenario and old-ticket benchmark`.
- **Scenario H on the desk:** if Task 22b shipped and `test_U08_fosdem_j_to_a` runs rather than skips, Scenario H is just *create from J, load newer version A*, with no separate desk switch. Otherwise, build the Scenario H desk switch as originally planned.
- **Order:** commit the benchmark's expected answers in their own commit, **before** the commit that adds `run_benchmark` (K10).

### Task 27b: Real-data closure sweep (CS01) and naive-desk baseline (SEQ02) (K2, K6)

- **Files:** create `wrongdoor/sweep.py` and `tests/naive_desk.py`. Modify `verify.py` (section `sweep`; `sequences` gains SEQ02 under `--full`). Tests: `tests/test_sweep.py`, `tests/test_sequences.py`.
- **Order (K10):** these each get a commit of their own, **before** any code that runs them:
  - the CS01 counting rules (the spec's row, copied into `EVIDENCE.md`);
  - the naive-desk definition.
- **Interfaces:**
  - `closure_cases(s: Schedule, day: date) -> tuple[Closure, ...]`: every (room, 30-minute slot) in which that room hosts a session starting in the slot, in canonical order.
  - `run_sweep(s, day, reps: int = 3, sample: int | None = None) -> SweepResult(denominator, outcomes: Mapping[str, int], moves_hist: Mapping[int, int], p50_s, p95_s, max_s, invalid_plans: int, nondeterministic: tuple[str, ...])`. Event time = slot start − 10 min. Demand follows the rules module.
  - `NaiveDesk`: the same `on_*` methods as `Oracle`, with the spec's naive rules.
  - `run_baseline(seeds: range) -> BaselineResult(denominator, wrong_door_false_current, wrong_door_false_closed, naive_false_current, naive_false_closed)`.
- [ ] **Steps:**
  - Tests:
    - `test_cases_are_canonical`: 3 calls give the same list;
    - `test_sweep_small_fixture`: the 4-room sandbox closing A at 10:30 → one case, outcome `plan_minimal`, 3 moves;
    - `test_sweep_no_invalid_plans`: on FOSDEM A Saturday with `sample=10`, `invalid_plans == 0`;
    - `test_seq02_wrong_door_zero`: seeds 0–99, both Wrong Door counts are 0, and the naive counts are reported, not asserted.
  - → FAIL → implement → PASS → `verify --record --full` writes `evidence/sweep.json` and `evidence/sequences.json` → commit `feat: real-data closure sweep and protections-off baseline`.

### Task 28: `schedule.xml` round trip

- **Files:** modify `formats/frab.py` (`export_frab`). Test: `tests/test_formats.py`.
- [ ] **Steps:** test `test_RT01` (sandbox after rev 3, and FOSDEM A: identical GUIDs, titles, canonical rooms and intervals; any field not carried is listed in `LIMITS.md`) → FAIL → implement → PASS → add the `roundtrip` section to `verify` → commit `feat: schedule.xml export with round-trip check`.

### Task 29: API doc from the route table (J7)

- **Files:** create `tools/gen_api_doc.py` and `docs/API.md`. Test: `tests/test_api_doc.py`.
- [ ] **Steps:** test `test_api_doc_in_sync` (the regenerated doc equals the committed `docs/API.md`; every route's method, path and auth is present) → FAIL → implement → PASS → commit `docs: API reference generated from ROUTES`.

### Task 29b: Tamper check (T01) (K10)

- **Files:** modify `store.py` and `verify.py` (section `chain`). Test: `tests/test_store.py`.
- **Interfaces:**
  - `verify_chain(store, event_id) -> ChainBreak | None`
  - `ChainBreak(table: str, row_id: int, reason: str)`, where `reason` is `hash_mismatch` or `broken_link`
- [ ] **Steps:**
  - Tests:
    - `test_T01_edit_detected`: change one receipt's `door_rev` with raw `sqlite3` → `ChainBreak("receipts", <id>, "hash_mismatch")`;
    - `test_T01_delete_detected`: delete one sheet event → `ChainBreak` on the following row, with `broken_link`;
    - `test_chain_clean`: after E17 over HTTP → `None`.
  - → FAIL → implement → PASS. The `verify` line names the table and row.
  - Add the unkeyed-chain limit to `THREATS.md`.
  - Commit `feat(verify): tamper-evident history check`.

### Task 30: Full-Saturday repair (R21)

- **Files:** test only, `tests/test_casebook.py::test_R21`, using A data and the spec's demand rule.
- [ ] **Steps:** write the test (3 moves; the same chain; exhaustive search finds nothing at k ≤ 2) → run → if it fails, investigate the planner or the data and **do not edit the expected value** → commit `test: R21 full Saturday`.

---

## Layer 5 · Finish (Mon, no new features after 10:30)

### Task 31: Release

- **Files:** `README.md`, plus the docs listed in the spec's §8 README order (the 15-minute path, the reading guide, the real-vs-simulated table and Try to break it), `docs/CLAIMS.md`, `LIMITS.md`, `THREATS.md`, `EVIDENCE.md`, `AI.md`, `BUILD_LOG.md`. Create `tests/test_claims.py` (CL01).
- [ ] **Step 1:** The P3 polish pass, 07:30–09:30. The wording test W01 and the manual accessibility checklist must still pass afterwards.
- [ ] **Step 2:** The blind retest per `BLIND_TEST_FINAL.md`. Fix every misleading state, and rerun the affected sequence.
- [ ] **Step 3:** Fresh clones by non-authors on Windows, macOS and Linux, following only the README. Then run `python -m wrongdoor verify`. Expected: `ok`, with the coverage line printed.
- [ ] **Step 4:** Regenerate every number with `python -m wrongdoor verify --record` on a clean tree. Wrap each public number in `<!-- claim:<file>#<json.path> -->…<!-- /claim -->`.
- [ ] **Step 5: CL01.** Write `test_claims_match_evidence`: for every marker in `README.md`, `docs/CLAIMS.md` and `docs/EVIDENCE.md`, the text equals the value at that path in `evidence/<file>.json`, formatted with thousands separators. Any digit inside a results table that has no marker fails. FAIL → fix the docs, never the evidence → PASS.
- [ ] **Step 6: The README's first screen (K11).** It is at most about 40 lines and holds the commands, the real-vs-simulated table, and Try to break it. Run each of the five refusals on a fresh clone and confirm the exact text.
- [ ] **Step 7: Record O1** (if it ran) and the soak result in `EVIDENCE.md`, with every actor labelled. Otherwise write *not run* for each.
- [ ] **Step 8: Hygiene (K1).**
  - `git status --porcelain --ignored` shows nothing unexpected;
  - no logs, databases or `-wal`/`-shm` files in history;
  - the README's `git log --reverse --format="%ad %an" | head -1` line shows a time after kickoff.
- [ ] **Step 9:** Record the video to the spec's §8 recording rules (one uncut take for the critical sequence, captions, labels, no stat slides). Tag `s3`, create the GitHub release `s3` with the video attached, and upload the same file to YouTube. Open both links signed out, from another network and on a phone. Then submit S3 by 17:30 and save the confirmation.

---

## Self-review (done before handing over)

1. **Spec coverage.** Every spec item maps to a task:
   - L0 → Tasks 0–5; L1 → 6–13; L2 → 14–20, 20b, 20c; L3 → 21, 22, 22b, 23–26 (items 1, 2, 2b, 3–6 in order); L4 → 27, 27b, 28, 29, 29b, 30; L5 → 31.
   - Casebook: R01–R26 → Tasks 6, 15 and 30; R27 → Task 10.
   - Sequences: E01–E20 → Tasks 8–20; E21 → 14; E22 → 12 and 20; E23 → 10 and 16; E24 → 16.
   - M, U, P, A, D and W → Tasks 21–26, 4, 10 and 12; M07 → 21; U06, U07 and U10 → 22; U08 and U09 → 22b; D10 → 26.
   - H and RT → Tasks 27 and 28; CS01 and SEQ02 → 27b; T01 → 29b; LD01 → 18; SEQ01 → 20b; SOAK01 → 20c; HY01 → 0; CL01 → 31.
   - J1–J7 → Tasks 19, 12, 25, 18, 31, 31 and 29.
   - K1–K11 (spec §0.6):
     - K1 → 0 and 31; K2 → 27b and 31 (O1); K3 → 22b and 27; K4 → 13, 14 and 24; K5 → 4, 10, 12, 16 and 20; K6 → 16, 20b and 27b;
     - K7 → 20c; K8 → 10, 21 and 26; K9 → 1 and 22; K10 → 3, 18, 27, 27b, 29b and 31; K11 → 31.
   - E01 (end to end) is covered by Task 20 together with Task 22's import path.
2. **Step scan.** No step says "TBD" or "handle edge cases". Every test row names its inputs and exact expected values, or points to a spec row that holds them. U08 has an explicit skip condition with the spec's fallback, so it can't silently pass.
3. **Type consistency.** These names are used identically everywhere:
   - `RepairOutcome.kind` values; `ScreenStatus.kind` values; `PaperStatus.kind` values;
   - `door_rev`; `IssuedCard`; `Preview`; `PublishResult.kind` (now including `not_saved`);
   - the sheet-ID format; **`SheetTicket`** (returned by Tasks 13 and 24, consumed by 14, 20b and 20c); `record_sheet_event`'s verdicts, `rejected:code` and `rejected:reason_required`;
   - `ManualChange.kind`; `Room.has_screen`; `EventSettings`; `ImportSummary`; `ReimportSummary`;
   - `Oracle` and `NaiveDesk`'s shared `on_*` methods; `HeadlessDoor`; `GitState`; `ChainBreak`.
4. **Review Focus.** Each of the five items has a named test in its owning task (Tasks 11, 22, 8, 16, 22). The K-upgrades are now spec rows with their own tests, so they are not Review Focus items.
5. **Proportion.** The plan contains no code blocks except shell commands. It is a set of decisions, not a transcript. Its new tasks (20b, 20c, 22b, 27b, 29b) give interfaces and assertions, not bodies.
