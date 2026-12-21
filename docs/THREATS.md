# Threats and trust boundary

Wrong Door runs on one trusted laptop at the desk, optionally serving door, volunteer, and attendee pages to devices on a trusted venue LAN, while keeping operator routes loopback-only. The built-in `http.server` is a local boundary; we make no internet-facing production claims for it.

## What is protected, and how

| Threat | Defence | Checked by |
|---|---|---|
| Another website in the organizer's browser calls the desk API | Operator routes need the `X-Operator-Key` header (from the desk link's `#fragment`, kept in `sessionStorage`, never a cookie) and refuse a foreign `Origin` | D02, D03 |
| A device on the venue network calls desk routes | Operator routes answer this computer only, even with the right key | D02, [`test_lan_operator_refused`](../tests/test_security.py) |
| DNS rebinding | Every request's `Host` must be `127.0.0.1`, `localhost`, `[::1]` (or the LAN address with `--lan`) on our port; anything else gets 421 | D08 |
| A stale or rogue sign claims a door is up to date | A receipt counts only from the door's current pairing, in this process, for a card we issued, matching its update and fingerprint, within 10 s | E04, E15, SEQ01 ([`test_delivery.py`](../tests/test_delivery.py)) |
| A volunteer mis-taps, or someone who never held the sheet reports it | Volunteer sheet reports need the four-character code printed on that sheet; an operator at the desk can record removal only with a logged reason | E21 ([`test_E21_wrong_code_rejected`](../tests/test_delivery.py)) |
| Brute-forcing a pairing code | Single use, 2 minutes, 5 wrong tries a minute per client, every code burned after 10 wrong tries in total; a restart invalidates every code | D07 ([`test_hardening.py`](../tests/test_hardening.py)) |
| Oversized request bodies | JSON bodies over 64 KiB are refused after reading at most 64 KiB | D10 ([`test_drain_reads_at_most_64_kib`](../tests/test_hardening.py)) |
| Path traversal to files | Static files come from an allowlist; request paths are never joined onto the filesystem | D04 |
| Script injection through talk titles | Output is escaped; browser code uses `textContent` only; titles are never rejected for their characters | E10, A02, U06 |
| Oversized or hostile uploads | 8 MiB cap, UTF-8 only, `DOCTYPE` and `ENTITY` refused, row and room caps | U03 ([`test_doctype_after_4kb_comment_rejected`](../tests/test_hardening.py)) |
| The product phones home | No outbound network connections; a spy test fails if one happens | D09 ([`test_security.py`](../tests/test_security.py)) |
| Secrets leaking into pages, logs or exports | Tokens never appear in rendered pages, reports, or logs | D05 |

## The history chain (T01): detection, not prevention

Revisions, receipts, sheet events, and screen confirmations are chained: each row stores the hash of the previous row and of itself. `python -m wrongdoor verify` checks the hash chain on its own fixture databases; it does not read your event database.

**Limit, and what narrows it:** the chain has no secret key. Someone with write access to the database file who rewrites the chain from the edited row onward, recomputing every hash after it, is not detected by the chain alone (`tests.test_audit_db.AnchorTests.test_full_chain_rewrite_is_caught_by_anchor` performs that attack and shows the plain audit passing). A key in the same data directory would not stop that person, and we do not claim it does.

What narrows the gap is a copy that leaves the computer: the desk shows, and every printed sheet carries, a **history checkpoint** `<row>:<16 hex>` (an HMAC-SHA256 of the chain head at that moment, keyed by `anchor.key` beside the database). For example, a checkpoint kept at row 120 lets the operator check the recorded prefix through row 120; later rows need a later checkpoint. Rewriting any row at or before that checkpoint changes the row's hash, so:

```text
python tools/audit_db.py wrongdoor.db --event ID --anchor TOKEN --key anchor.key
```

reports `ANCHOR MISMATCH` (even if the attacker holds `anchor.key`, because the printed token cannot be changed). Not caught: rewriting only rows written after the last checkpoint that left the building, or replacing every copy of the token. The live demo creates a new key each time its in-browser server starts, so its checkpoints are for show only.

## Out of scope

A malicious organizer, a compromised laptop, a hostile network (there is no TLS), and multiple tenants.

---

Next: [Limits](LIMITS.md) · [Contracts](CONTRACTS.md) · [Back to README](../README.md)
