# Limits

What Wrong Door does not do, or does only partly.

## `schedule.xml` export (round trip, RT01)

The export carries live talks' GUID, title, room (canonical ID and label), start with UTC offset, duration (keeping seconds when non-zero), and track. Re-importing gives identical GUIDs, titles, rooms, and intervals.

Not carried: removed talks (history remains in Wrong Door), seat counts/demands/locks/holds, abstracts, speakers, links, languages.

## Desk decisions and newer schedule files

Loading a newer export preserves talks the desk cancelled and talks the desk added via revision provenance (`revisions.file_digest` and `revisions.desk_kept`). Talks the desk moved follow the newer file if the file still places them elsewhere; the preview displays every changed talk with flags and requires explicit diff-hash acknowledgment before publishing.

## The desk's door wall

Wall tiles bind doors **only** in `simulated-incident` and `teaching` sandbox events. On `rehearsal`, `live`, and `historical-real` events the wall endpoint is read-only and cannot report or close an incident.

## Live browser demo

- **Browser coverage:** Tested in Chromium, Firefox, and Playwright WebKit 27.2 on Windows (`tests.e2e.test_live`: Chromium 8/8; Firefox and WebKit each 5 passed + 3 skipped that need Chromium's DevTools protocol). Real Safari on macOS/iOS has not yet been tested.
- **Download size:** First visit fetches Pyodide 314.0.8 core and stdlib (about 7 MB compressed; 13.5 MB raw) plus four prebuilt moment databases (`start`, `after-publish`, `old-sheet-up`, `closed`, 5.1 MB raw total) and `wrongdoor.zip`, cached by the service worker for offline reuse.
- **Storage:** All data stays in this browser (IndexedDB); nothing is sent to a server. Clearing site data or clicking **Reset** removes the sandbox state.
- **Ticket preview:** Links matching the precomputed archive inputs can show a labelled answer while Python starts. The preview uses the archived FOSDEM schedule and hands off to the live ticket checker when it is ready.
- **Restart and offline tests:** Automated tests that force a service-worker restart or load offline after shutdown (`test_live_state_survives_worker_restart`, `test_live_reset_restores_sandbox`, `test_live_works_offline_after_first_load`) require Chromium's DevTools protocol (`ServiceWorker.stopAllWorkers`) and are skipped on Firefox.
- **Single-browser scope:** The in-browser demo runs in a module service worker inside one browser profile; pairing a separate phone over Wi-Fi requires running `python -m wrongdoor --lan` locally.

## Time zones

One event uses one fixed UTC offset (CSV imports take an explicit `utc_offset` or default to the laptop's offset). Daylight-saving transitions in the middle of a single event are not handled.

## Known limitations

- **Physical sensors:** Wrong Door tracks operator/volunteer declarations for a physically covered screen (`covered` / `restored`) and posted/removed paper sheets. It has no hardware sensor confirming that a screen is unobstructed, that a person looked at a sign, or that a paper sheet is actually taped to a door.
- **Sheet observation ordering:** Delayed or reordered volunteer reports are guarded by per-sheet observation versions (`expected_version`) derived from recorded sheet events plus idempotency keys. Request arrival order is simulated in tests rather than tested on real venue Wi-Fi packet loss.
- **Restart:** A local server started with `--supervised` can restart its process from the desk or the `restart` command. The browser demo restarts its in-browser Python runtime. The drill and chaos commands exercise process interruption against a loopback server.
- **Trace checker scope:** `tools/check_trace.py` checks internal consistency of the ten-step `data_version 2` E17 recorded fixture across both branches, step boundaries (`observation_count`), naive comparator flags, and the `[1, 3]` vs `[1, 2, 3]` comparison (older `data_version 1` files require explicit `--legacy` for a limited check only). It does not prove authenticity, physical paper reality, or live database integrity (use `tools/audit_db.py` for SQLite databases).
- **Plan checker scope:** `tools/check_plan.py` re-searches plans up to three moves. It can also check a larger minimum when closed rooms and sole feasible destinations force every move, or verify impossibility when a displaced talk has no eligible room. Other larger minimums remain beyond its independent bound.
- **M1:** The desk's lost-contact banner displays the browser's wall clock time rather than the server's clock.
- **M6:** Under `--lan`, the HTTP `Host` allowlist is computed once at startup from the detected LAN IP; if the laptop's DHCP address changes mid-event, restart Wrong Door.

## Paper, phones and the live demo (checked 20 Dec 2026)

- **Paper:** sheets are rendered to A4 and Letter PDFs by Chromium and checked (one page, nothing past the edge), and the QR code is decoded from a rendered image (`tests/e2e/test_print.py`). No sheet was printed on paper and no phone camera scanned a printed sheet.
- **Phones:** Pixel 7 and iPhone 13 profiles are emulated in Playwright Chromium and WebKit. No physical phone was paired as a sign or a volunteer over a venue network.
- **LAN pairing:** the current evidence covers loopback and browser emulation. No venue network, second device or same-machine LAN-address run was available for this pass.
- **Human study:** no comprehension study, first-user test or event pilot was run.
- **Soak:** the owner runs long soaks separately. The overnight attempt completed 5 h 39 min of 9 h, ended by an OS restart, recorded 11 harness errors and had 3 unreproduced oracle disagreements.
- **A sheet's QR code and the live demo:** each browser's live demo creates its own sandbox event, so a QR code printed from one browser's demo points to an event another browser does not have (it shows "Unknown event"). Two browsers share event IDs only when both open the same prebuilt moment (`?moment=…`).
- **Planted-bug coverage:** the original short-run comparison caught 1 of 12 in the judge incident checks and 4 of 12 in chaos before the independent oracle was added. Each planted fault has a dedicated guard test.
- **Held-out cases:** the runner accepts individually sealed cases. This pass has no blind case author with isolated access to the specifications.

## Soak harness change after the 6-hour run (21 Dec 2026)

The 6-hour run at `aaaa06e` reported 2 oracle disagreements; both were a paused door whose age crossed the 8 s or 30 s threshold during the 0.2 s state request (8.17 s and 30.07 s), because the desk read its clock earlier in that request than the oracle was asked. That run's result stands as recorded. Later runs compare the desk with the oracle at both ends of the request window (`tools/soak.py` `judge_screen`), count such cases separately as boundary agreements, and still count any other mismatch as a disagreement.
