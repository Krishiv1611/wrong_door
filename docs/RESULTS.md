# What did not work (and what changed because of it)

Every item here happened during the build and is in the git history; none is invented for the page.

| What went wrong | How we found it | What changed |
|---|---|---|
| The naive status board could flip between "open" and "closed" for the same history, because sheets and updates are timestamped to the second and a tie counted as "after" | A test that forced a same-second tie | Paper is ordered by the update it was issued under, not by clock time (`daad571`) |
| Pyodide 314 refuses to run in a classic web worker, so the first in-browser server design could not start | The two-hour spike before building the live demo | The live demo runs in a module service worker that imports Pyodide statically (`ffe1b49`) |
| A helper named `url()` was shadowed by local variables called `url` in the desk code, so five desk actions threw before sending anything | The full browser suite, run at the root before committing the path-prefix work | The helper became `appUrl()` everywhere (`be71f56`) |
| A desk that remembered an event which no longer existed polled it forever and showed nothing | The live demo's reset test | A 404 for the remembered event makes the desk fall back to the first event (`b1660cd`) |
| A typed removal could follow a newer posting of the same sheet, so an old observation could take a new sheet down | A reviewer's reproduction in Chrome | Each removal is pinned to the posting it was typed for; the volunteer view keeps one observation and one pending report (`36ea771`, `4f2fc7f`, `be2458a`, `0817d76`) |
| After a failed browser-storage write the live demo could show an update that was never saved | A fault injected into IndexedDB in a real browser | Writes roll back to the last saved state, and reads wait for a save in progress (`81539a3`, `3598b39`) |
| The overnight soak at `bf066b4` stopped after 5 h 39 min of 9 h: Windows restarted the laptop for an update, and the report was only written at the end | The Windows System log | The soak now writes its report after every sample; its 11 errors were the harness's own deliberate refusals (`6ea9463`, `142b87d`) |
| The chaos harness reused one idempotency key per sheet and action, so a second legitimate removal was answered "duplicate" and nothing came down | The chaos run itself, by reading the server's reply | One key per observed posting, as the real volunteer view does (`a46c203`) |
| The judge's ten incident checks alone catch only 1 of the 12 planted bugs; a 15-second chaos run catches 4 | Running both with each bug planted | Stated as measured in the README; the guard tests catch all 12 (`ef16156`, `a46c203`) |
