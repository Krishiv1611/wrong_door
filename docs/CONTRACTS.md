# Contracts (frozen at H2)

Source of truth for the rules: `docs/superpowers/specs/WRONG_DOOR_FINAL_PLAN.md` (§2–§3).
After H2, a change here needs the affected owners' approval plus a `BUILD_LOG.md` note.

## Identifiers

| Thing | Format | Example |
|---|---|---|
| Event ID | opaque string from the store | `ev_3f9a…` |
| Revision | integer, starting at 1, increasing by 1 | `3` |
| Room ID | canonical code, label separate | `UD2.120` (label `Chavanne`) |
| Session | source GUID | `300f8a08-5aea-5a74-81bf-7eca3dc24f9c` |
| `door_rev` | latest revision that changed this door's card | `2` |
| Epoch | random hex per server process | `9c1e…` |
| `serve_seq` | integer per binding, increasing | `17` |
| Sheet ID | `S-<door>-<door_rev>-<nn>`, `nn` from `01` | `S-UD2.218A-2-01` |
| Sheet check code | 4 chars from `23456789ABCDEFGHJKMNPQRSTUVWXYZ` | `K7QX` |
| Actor | typed name, `script:<name>`, or `simulated-door:<door>` | `script:soak-operator` |

Times are half-open `[start, end)` in event-local time with the source's UTC offset. No `zoneinfo`.

## Access, route by route

| Route family | Who | Auth | Reachable from |
|---|---|---|---|
| Preview, publish, hold, edits, print, confirm screen off, report, settings, reimport, pairing codes | Organizer | `X-Operator-Key` header + same origin + Host allowlist | Loopback only |
| `GET` card, `POST` receipt | Door | door binding token (event, door, binding); one authoritative binding per door | Loopback (LAN with `--lan`) |
| `GET` tasks, `POST` sheet or screen report | Volunteer | volunteer token (event); sheet reports also need the sheet's check code | Loopback (LAN with `--lan`) |
| Attendee pages | Anyone | none, read only | Loopback (LAN with `--lan`) |
| Redeem pairing code | Device | single-use 6 digits, 120 s, 5 failures/min/client, burned after 10 total | LAN |

Every route: Host allowlist (else 421), JSON body ≤ 64 KiB, uploads ≤ 8 MiB, socket timeout 15 s.

## Revision transition

`preview` binds `{base_rev, inputs_hash, event_time, plan}`. `publish` checks, in order: authorize → idempotency key (same key + digest returns the original; different digest is rejected) → head == base_rev → recompute `inputs_hash` and recheck move permission at the current event time → one `BEGIN IMMEDIATE` transaction writing the snapshot, history, `door_rev` values, chain hashes and the key, then advancing the head. Results: `ok`, `duplicate`, `conflict`, `expired`, `rejected`, `not_saved` (503, nothing published).

## Shapes

- **Card:** `{door, door_label, door_rev, unavailable[], here[], redirects[], grouped[], more_count}`; at most 4 redirect lines.
- **Card response:** `{card, fingerprint, door_rev, epoch, serve_seq, event_time}`; `fingerprint = sha256(canonical card JSON incl. door_rev)`, no clocks.
- **Receipt:** `{binding, epoch, serve_seq, door_rev, fingerprint}` → verdict `counted`, `late`, or `rejected:<binding|epoch|not_issued|mismatch>`. Counts only within 10 s of issue.
- **Sheet:** `{sheet_id, door, door_rev, check_code}`; events `posted` / `removed` with actor and time; verdicts `recorded`, `duplicate`, `rejected:code`, `rejected:reason_required`.

## Planner outcome labels

`plan_minimal` · `plan_unproven` · `no_plan_within_k` · `impossible` · `inconclusive` · `needs_decision`

## R01 expected door cards (sandbox, after revision 2)

Close UD2.120 (A) 10:30–11:00 at event time 10:20; Go 340, Spegel 300, Iceberg 280.

| Door | Here 10:30 | Redirects |
|---|---|---|
| A · UD2.120 | unavailable 10:30–11:00 | The state of Go → UD2.218A · 10:30 |
| B · UD2.218A | The state of Go (previously UD2.120) | Spegel → UB5.132 · 10:30 |
| C · UB5.132 | Spegel (previously UD2.218A) | Apache Iceberg → UA2.220 · 10:30 |
| D · UA2.220 | Apache Iceberg (previously UB5.132) | — |

All four doors have `door_rev = 2`.
