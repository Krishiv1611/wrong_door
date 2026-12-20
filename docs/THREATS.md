# Threats and trust boundary

Wrong Door is a local tool: one laptop at the desk, optionally serving door, volunteer and attendee pages
to devices on a venue network. The built-in `http.server` is a local demo boundary; we make no production
claims for it.

## What is protected, and how

| Threat | Defence | Checked by |
|---|---|---|
| Another website in the organizer's browser calls the desk API | Operator routes need the `X-Operator-Key` header (from the desk link's `#fragment`, kept in `sessionStorage`, never a cookie) and refuse a foreign `Origin` | D02, D03 |
| A device on the venue network calls desk routes | Operator routes answer this computer only, even with the right key | D02, `test_lan_operator_refused` |
| DNS rebinding | Every request's `Host` must be `127.0.0.1`, `localhost`, `[::1]` (or the LAN address with `--lan`) on our port; anything else gets 421 | D08 |
| A stale or rogue sign claims a door is up to date | A receipt counts only from the door's current pairing, in this process, for a card we issued, matching its update and fingerprint, within 10 s | E04, E15, SEQ01 |
| A volunteer mis-taps, or someone who never held the sheet reports it | Sheet reports need the 4-letter code printed on that sheet | E21 |
| Brute-forcing a pairing code | Single use, 2 minutes, 5 wrong tries a minute per client, every code burned after 10 wrong tries in total; a restart invalidates every code; a request body over the cap is refused after reading at most 64 KiB | D07, D10 |
| Path traversal to files | Static files come from an allowlist; request paths are never joined onto the filesystem | D04 |
| Script injection through talk titles | Output is escaped; the browser code uses `textContent` only; titles are never rejected for their characters | E10, A02, U06 |
| Oversized or hostile uploads | 8 MiB cap, UTF-8 only, DOCTYPE and ENTITY refused, row and room caps | U03 |
| The product phones home | No outbound network connections; a test fails if one happens | D09 |
| Secrets leaking into pages, logs or exports | Tokens never appear in rendered pages, reports or logs | D05 |

## The history chain (T01): detection, not prevention

Revisions, receipts, sheet events and screen confirmations are chained: each row stores the hash of the
previous row and of itself. `python -m wrongdoor verify` checks the hash chain on its own fixture databases; it does not read your event database.

**Limit, and what narrows it:** the chain has no secret key. Someone with write access to the database file
who rewrites the chain from the edited row onward, recomputing every hash after it, is not detected by the chain
alone (`tests.test_audit_db.AnchorTests.test_full_chain_rewrite_is_caught_by_anchor` performs exactly that attack
and shows the plain audit passing). A key in the same data directory would not stop that person, and we do not
claim it does. What narrows the gap is a copy that leaves the computer: the desk shows, and every printed sheet
carries, a **history checkpoint** `<row>:<16 hex>` (an HMAC-SHA256 of the chain head at that moment, keyed by
`anchor.key` beside the database). Rewriting any row at or before that checkpoint changes the row's hash, so
`python tools/audit_db.py wrongdoor.db --event ID --anchor TOKEN --key anchor.key` reports `ANCHOR MISMATCH`
(the same test shows this), even if the attacker holds the key, because the printed token cannot be changed. Not
caught: rewriting only rows written after the last checkpoint that left the building, or replacing every copy of
the token. The live demo creates a new key each time its in-browser server starts, so its checkpoints are for show.

## Out of scope

A malicious organizer, a compromised laptop, a hostile network (there is no TLS), and multiple tenants.
