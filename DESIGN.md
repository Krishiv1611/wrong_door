# Wrong Door · design

How the parts fit, where each rule lives, and where to start reading.

## Reading in ten minutes

Every rule a judge would check lives in seven files, about 2,400 of the package's 10,700 lines. Read them in this order; each row names one test to read alongside.

| File | Lines | What it decides | Read with |
|---|---:|---|---|
| [`wrongdoor/repair.py`](wrongdoor/repair.py) | 528 | The fewest room moves that fix a lost room, proven minimal or honestly not | `tests/test_repair.py::test_293_340_364_with_all_numbers_known` |
| [`wrongdoor/publish.py`](wrongdoor/publish.py) | 585 | Previews and the single atomic publish; nothing half-applies | `tests/test_publish.py::test_rejected_repair_leaves_head` |
| [`wrongdoor/views.py`](wrongdoor/views.py) | 515 | What each door says to every old ticket, in both directions | `tests/test_views.py::test_R12_cards` |
| [`wrongdoor/delivery.py`](wrongdoor/delivery.py) | 589 | What screens, paper and volunteers have confirmed, and when an incident is really closed | `tests/test_delivery.py::test_closed_only_when_all_covered_and_no_stale` |
| [`wrongdoor/sheets.py`](wrongdoor/sheets.py) | 72 | Issuing paper sheets, check codes, and screen cover sequence lookups | `tests/test_delivery.py::test_stale_sheet_on_unaffected_door_blocks_closure` |
| [`wrongdoor/pairing.py`](wrongdoor/pairing.py) | 74 | Single-use 6-digit codes that pair a phone or tablet to a door | `tests/test_hardening.py::test_pairing_code_dies_with_its_server` |
| [`wrongdoor/static/sign-render.js`](wrongdoor/static/sign-render.js) | 95 | How a door card is drawn, shared by the live sign and the replay | `tests/test_pages.py::test_replay_frames_match_drill` |

Everything else is **plumbing** (HTTP routes, storage, file formats, the desk UI, tools) or **evidence** (`verify`, the sweep, the benchmark, held-out cases). The rules themselves are not in it: it stores, carries and displays what the seven files decide.

## Start reading here

1. [`wrongdoor/model.py`](wrongdoor/model.py): rooms, talks, closures. Plain frozen data.
2. [`wrongdoor/schedule.py`](wrongdoor/schedule.py): the rules a published schedule must satisfy (`validate`), who may move (`may_move`), the canonical JSON form.
3. [`wrongdoor/repair.py`](wrongdoor/repair.py): the planner. Fewest moves by iterative deepening, proven or honestly not; "try your own plan"; "what would make it possible".
4. [`wrongdoor/publish.py`](wrongdoor/publish.py): previews and the single atomic publish.
5. [`wrongdoor/views.py`](wrongdoor/views.py): what each door says. The old-ticket rule turns history into directions.
6. [`wrongdoor/delivery.py`](wrongdoor/delivery.py): what the doors, paper and volunteers have actually confirmed, and when an incident is really closed.
7. [`wrongdoor/web.py`](wrongdoor/web.py): the server and the route table; handlers are in `routes_*.py`.

Then [`tests/test_casebook.py`](tests/test_casebook.py) (the planner cases) and [`tests/test_e17_http.py`](tests/test_e17_http.py) (the whole incident over HTTP).

## Data flow

```
schedule.xml / CSV ──► formats/ ──► store (SQLite WAL, immutable revisions, hash-chained history)
                                       │
desk ── preview ──► repair (planner) ──┤ publish: one transaction, idempotent
                                       ▼
                        views: one card per door per day (old tickets → directions)
                           │                         │
                 door signs (cards, receipts)   paper sheets (check codes, volunteers)
                           └────────► delivery: covered? stale? closed? ◄────────┘
                                       │
                 tools/audit_db.py and tools/check_plan.py re-check it all without this code
```

## The invariants, where they are enforced and where they are tested

| Invariant | Enforced in | Tested by |
|---|---|---|
| A published schedule never double-books a room, uses a closed room, lacks seats (unless confirmed) or a required tag | `schedule.validate`, `publish.publish` | `tests/test_schedule.py`, `tests/test_sweep.py`, `tools/check_plan.py` |
| A plan called "fewest moves (proven)" has no smaller plan | `repair._repair` (iterative deepening) | `tests/test_repair_differential.py` (independent brute force), `tools/check_plan.py` |
| Someone holding any earlier schedule is told where their talk went | `views._build` (published history) | `tests/test_views.py`, `tests/test_benchmark.py` (64 real FOSDEM tickets) |
| A door counts as covered only by a trusted, switched-on, uncovered screen showing the current card, or a current posted sheet | `delivery.incident_state` | `tests/test_delivery.py`, `tests/test_sequences.py` (independent oracle) |
| Delayed/reordered sheet reports never silently overwrite newer state | `delivery.record_sheet_event` (`expected_version`) | `tests/test_delivery.py`, `tests/test_drills.py` |
| Crowded doors respect one 4-line redirect budget across groups and individual lines | `views._apply_line_budget` | `tests/test_views.py` |
| An incident closes only when every affected door is covered and no old sheet is up anywhere | `delivery.incident_state` | `tests/test_e17_http.py`, `tests/test_mutations.py` |
| History cannot be edited or deleted unnoticed | `store.chain_append` | `tests/test_store.py`, `tests/test_audit_db.py` |

`tests/test_mutations.py` breaks each of twelve such rules on purpose and checks that a named test notices.

## Modules

| Module | Responsibility |
|---|---|
| `model.py`, `schedule.py`, `rules.py` | Data, schedule rules, every tunable number |
| `repair.py`, `baselines.py` | The planner; two simple planners for comparison only |
| `publish.py`, `reimport.py`, `eventsetup.py` | Previews and publishing; newer schedule files; rooms and settings |
| `views.py`, `site.py` | What doors, sheets and attendee pages say; the static website |
| `delivery.py`, `pairing.py`, `sheets.py`, `drill.py`, `naive.py`, `tamper.py` | Coverage, physical cover persistence, sheet observation versions, and closure; LAN pairing; sheet creation/history; the guided drill; naive-board comparison; tamper demo |
| `store.py` | SQLite, revisions, the hash chain, additive migrations |
| `web.py`, `httpbase.py`, `routes_*.py` | The HTTP server, shared request handling, and the route handlers by audience |
| `formats/` | `schedule.xml` and the CSV template, both ways |
| `fixtures/` | Alternate editable 4-room venue (`alt_4room.json`) separate from FOSDEM room IDs |
| `verify.py`, `sweep.py`, `benchmark.py`, `history.py`, `heldout.py`, `loadgen.py`, `drillscript.py` | The scorecard, recorded two-branch trace capture, and evidence behind every number in the README |
| `static/sign-render.js` | Pure DOM renderer shared by live `/sign` and the static offline replay (zero timers, listeners, or fetches) |
| `tools/check_trace.py`, `tools/history_study.py`, `tools/soak.py` | Zero-import trace consistency checker, controlled 9-scenario history study, and deterministic smoke/long soak harness |

## Main decisions

- **Standard library only, one process, one SQLite file.** A conference laptop with no internet must run it. WAL and `BEGIN IMMEDIATE` give one atomic publish.
- **Derive, never declare.** "Covered" and "closed" are computed from stored reports every time; there is no "mark done" button.
- **History is never deleted.** Removed talks stay as `removed` so old tickets still resolve; migrations only add columns.
- **The planner proves what it says or says what it could not prove.** "Impossible" needs every number known; missing seats ask for data; an interrupted tie search is labelled.
- **Independent checks share no code.** The auditor and the plan re-prover import only the standard library, so a bug in Wrong Door cannot hide itself.

## The live demo (Pyodide)

The optional GitHub Pages demo runs the unchanged `wrongdoor` package inside the visitor's browser via Pyodide 314.0.8 ([pages_src/live/PROVENANCE.md](pages_src/live/PROVENANCE.md)); Pyodide is never committed to the repository and is fetched and SHA-256 checked only when building the Pages output.

- **Request flow:** Page (`desk`, `wall`, `sign`, `volunteer`, `print`) → module service worker ([pages_src/live/sw.js](pages_src/live/sw.js), scoped to `/wrong_door/live/`) → [pages_src/live/server.py](pages_src/live/server.py) (`handle`) → `App.dispatch` with `base_path="/wrong_door/live"` and no sockets. Browser code sends every app path through `appUrl()` from [wrongdoor/static/base.js](wrongdoor/static/base.js).
- **Where state lives:** SQLite runs in Pyodide's in-memory filesystem (`/home/pyodide/live/wrongdoor.db`). After every non-GET request, `snapshot()` serializes the database into IndexedDB (`wrongdoor-live/db`), so a restarted service worker restores where the visitor left off. A generation counter stops in-flight writes from overwriting a reset or `?moment=<name>` switch.
- **Caching and offline use:** On install, the service worker precaches the demo files, `wrongdoor.zip`, the four prebuilt moment databases (`start`, `after-publish`, `old-sheet-up`, `closed`), and the five Pyodide runtime files into a hash-named cache (`wrongdoor-live-<hash>`). It serves those files cache-first and intercepts `self.fetch` for Pyodide's own internal downloads, so after one visit the demo starts offline.
- **Same-origin rule:** Only requests whose `Origin` matches the service worker's scope origin are rewritten to the virtual loopback origin before reaching `App.dispatch`. Any other `Origin` passes through unchanged and is refused by `App.check_auth` (HTTP 403), preserving the same cross-site boundary as the laptop server.
- **What differs from the laptop server:** There is no real network between processes (every tab shares one browser profile and one in-memory server), no LAN pairing for phones (`--lan` requires `python -m wrongdoor --lan` on a laptop), and every top-level HTML response carries the live-demo banner saying that data stays in the browser.
