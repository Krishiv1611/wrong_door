# Limits

Choose the deployment that matches the evidence you need. Wrong Door runs locally over loopback or a trusted LAN, or in the browser as a single-tab Pyodide sandbox.

## Local desk

- **Time zones:** One event uses one fixed UTC offset (CSV imports take an explicit `utc_offset` or default to the laptop's offset). Daylight-saving transitions within a single event are not handled.
- **Wall tiles:** Wall tiles bind doors **only** in `simulated-incident` and `teaching` sandbox events. On `rehearsal`, `live`, and `historical-real` events the wall endpoint is read-only and cannot report or close an incident.
- **Lost-contact clock (M1):** The desk's lost-contact banner displays the browser's wall clock rather than the server's clock.
- **LAN IP allowlist (M6):** Under `--lan`, the HTTP `Host` allowlist is computed once at startup from the detected LAN IP; if the laptop's DHCP address changes mid-event, restart Wrong Door.
- **Restart:** A local server started with `--supervised` can restart its process from the desk or the `restart` command. Drill and chaos exercise process interruption against a loopback server.

## Hosted browser demo

- **Browser coverage:** Current unittest discovery finds 21 tests in `tests.e2e.test_live.LiveDemo`; three call the Chromium-only worker-stop helper (`ServiceWorker.stopAllWorkers`) and skip on Firefox and WebKit. Real Safari on macOS/iOS has not been tested.
- **Download size:** First visit fetches Pyodide 314.0.8 core and stdlib (about 7 MB compressed; 13.5 MB raw) plus four prebuilt moment databases (`start`, `after-publish`, `old-sheet-up`, `closed`, 5.1 MB raw total) and `wrongdoor.zip`, cached by the service worker for offline reuse.
- **Storage and shared IDs:** All data stays in this browser (IndexedDB); nothing is sent to a server. Each browser creates its own sandbox event, so matching presets (`?moment=…`) share event IDs while edits stay separate per browser profile. Clearing site data or clicking **Reset** removes sandbox state.
- **Ticket preview:** Links matching the precomputed archive inputs can show a labelled answer while Python starts, then hand off to the live ticket checker once ready.
- **Single-browser scope:** Pairing a separate phone over Wi-Fi requires running `python -m wrongdoor --lan` locally.

## Schedule exchange

- **`schedule.xml` export (RT01):** Carries live talks' GUID, title, room (canonical ID and label), start with UTC offset, duration (keeping seconds when non-zero), and track. Not carried: removed talks (history stays in Wrong Door), seat counts/demands/locks/holds, abstracts, speakers, links, or languages.
- **Desk decisions and newer schedule files:** Loading a newer export preserves talks the desk cancelled and talks the desk added via revision provenance (`revisions.file_digest` and `revisions.desk_kept`). Talks the desk moved follow the newer file if the file still places them elsewhere; the preview flags every changed talk and requires explicit diff-hash acknowledgment before publishing.

## Independent checks

- **Physical reports:** Wrong Door records operator and volunteer declarations for covered screens (`covered` / `restored`) and posted/removed paper sheets. It has no hardware sensor confirming an unobstructed display, an attentive reader, or paper taped to a door.
- **Sheet observation ordering:** The volunteer form pins each report to the sheet version it displayed. A stale supplied version receives HTTP 409 (`rejected:stale_version`), and retrying the same recorded action with its original key is idempotent. Direct HTTP callers that omit `expected_version` on a later posting can still be recorded; see [`docs/CONTRACTS.md`](CONTRACTS.md). Request reordering is simulated in tests rather than measured under real venue Wi-Fi packet loss.
- **Trace checker scope:** `tools/check_trace.py` checks internal consistency of the ten-step `data_version 2` E17 recorded fixture across both branches, step boundaries (`observation_count`), naive comparator flags, and `[1, 3]` vs `[1, 2, 3]` comparison (older `data_version 1` files require explicit `--legacy`). It does not prove authenticity, physical paper reality, or live database integrity.
- **Plan checker scope:** `tools/check_plan.py` re-searches plans up to three moves and can certify larger minimums when closed rooms and sole feasible destinations force every move, or verify impossibility when a displaced talk has no eligible room. Other larger minimums remain beyond its independent bound.
- **Planted-bug controls:** Original short-run comparisons caught 1 of 12 in judge incident checks and 4 of 12 in chaos before the independent oracle was added; dedicated guard tests cover all 12 ([Testing](TESTING.md#planted-faults)).
- **Held-out cases:** The runner accepts individually sealed cases, and the registry currently holds zero independently authored cases ([`heldout/README.md`](../heldout/README.md)).

## Scope of physical and long-running evidence

- **Paper:** A4 and Letter PDFs are rendered by Chromium and checked as one page with nothing past the edge, and the QR code is decoded from a rendered image (`tests/e2e/test_print.py`); no sheet was printed on paper.
- **Phones:** Pixel 7 and iPhone 13 profiles are emulated in Playwright Chromium and WebKit, and one owner visit and laptop-screen QR scan are recorded in [Evidence](EVIDENCE.md#browser-and-phone-checks).
- **LAN pairing:** Evidence covers loopback and browser emulation only; no venue Wi-Fi or second-device pairing test was run.
- **Human study:** No comprehension study, first-user test, or event pilot was run.
- **Soak:** A 3-hour scripted soak at `8624d0b` passed with 0 errors and 2 restarts; earlier failed and interrupted runs remain in [Run history](EVIDENCE.md#run-history).

## Soak harness change after the 6-hour run (21 Dec 2026)

The 6-hour run at `aaaa06e` reported 2 oracle disagreements; both were a paused door whose age crossed the 8 s or 30 s threshold during the 0.2 s state request (8.17 s and 30.07 s), because the desk read its clock earlier in that request than the oracle was asked. That run's result stands as recorded. Later runs compare the desk with the oracle at both ends of the request window (`tools/soak.py` `judge_screen`), count such cases separately as boundary agreements, and still count any other mismatch as a disagreement.

---

Next: [Evidence](EVIDENCE.md) · [Threats](THREATS.md) · [Back to README](../README.md)
