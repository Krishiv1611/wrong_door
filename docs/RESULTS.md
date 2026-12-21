# Failures that changed the design

Every case below happened during the build and is recorded in git history.

## Three failures that shaped recovery

### 1. Delayed volunteer removal could erase a newer posting

- **What the user would see:** a volunteer typed a removal for an older observation of a sheet, the sheet was reposted, and submitting the stale form could take the new sheet down.
- **How we reproduced it:** a reviewer's reproduction in Chrome submitted a delayed removal after a newer posting of the same sheet.
- **What now prevents it:** each removal is pinned to the observation version it was typed for; the form keeps one observation and one unsent report together (`36ea771`, `4f2fc7f`, `be2458a`, `0817d76`; [`tests/test_delivery.py`](../tests/test_delivery.py), [`tests/e2e/test_e17.py`](../tests/e2e/test_e17.py)).

### 2. Failed browser save could expose unsaved state

- **What the user would see:** after a failed IndexedDB write, the live browser demo could display an update that had never been saved, so reloading would silently revert it.
- **How we reproduced it:** injecting a write failure into IndexedDB in a real browser (`tests/e2e/test_live.py`).
- **What now prevents it:** writes roll back to the last saved state, and reads wait for any save in progress (`81539a3`, `3598b39`; [`tests/e2e/test_live.py`](../tests/e2e/test_live.py)).

### 3. Reused retry key could suppress a legitimate removal

- **What the user would see:** after a sheet was reposted and removed again, the server answered "duplicate" and left the sheet recorded as posted.
- **How we reproduced it:** reading the server's reply during a `chaos` run where the harness reused one idempotency key per sheet and action.
- **What now prevents it:** one key per observed posting, matching the real volunteer view (`a46c203`; [`tests/test_chaos.py`](../tests/test_chaos.py)).

## Full record of changes

| What went wrong | How we found it | What changed |
|---|---|---|
| Delayed volunteer removal could erase a newer posting | A reviewer's reproduction in Chrome | Pinned to the posting's observation version; the form keeps one observation and one unsent report together (`36ea771`, `4f2fc7f`, `be2458a`, `0817d76`) |
| Failed browser-storage write could show an unsaved update | A fault injected into IndexedDB in a real browser | Writes roll back to the last saved state, and reads wait for a save in progress (`81539a3`, `3598b39`) |
| Chaos harness reused one idempotency key per sheet and action | Reading the server's reply during a chaos run | One key per observed posting, as the real volunteer view does (`a46c203`) |
| Naive status board could flip between "open" and "closed" on same-second ties | A test that forced a same-second tie | Paper is ordered by the update it was issued under, not by clock time (`daad571`) |
| Pyodide 314 refuses to run in a classic web worker | The two-hour spike before building the live demo | Live demo runs in a module service worker that imports Pyodide statically (`ffe1b49`) |
| Helper named `url()` was shadowed by local `url` variables in desk JS | Full browser suite run before committing path-prefix work | Renamed helper to `appUrl()` everywhere (`be71f56`) |
| Desk remembering a deleted event polled it forever and showed nothing | The live demo's reset test | A 404 for the remembered event falls back to the first event (`b1660cd`) |
| Overnight soak at `bf066b4` stopped after 5 h 39 min of 9 h when Windows restarted for an update, and the report was only written at the end | The Windows System log | The soak writes its report after every sample (`6ea9463`, `142b87d`). Its 11 recorded errors were the harness's own deliberate refusals; texts for its 3 oracle disagreements were lost when the report was not yet written. See [Run history](EVIDENCE.md#run-history). |
| *Historical guard comparison:* the judge's ten incident checks alone caught 1 of the 12 planted bugs; a 15-second chaos run without the oracle caught 4 | Running both with each bug planted | Stated as measured; dedicated guard tests catch all 12 (`ef16156`, `a46c203`). See [Planted faults](TESTING.md#planted-faults). |

---

Next: [Evidence](EVIDENCE.md) · [Run history](EVIDENCE.md#run-history) · [Testing](TESTING.md) · [Back to README](../README.md)
