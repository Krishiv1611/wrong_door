# FOSDEM 2025 schedule data: provenance

Prepared 2026-12-19 07:31 UTC by `python tools/prepare_fosdem.py`.

| File | Source | SHA-256 of the downloaded file | Talks | Rooms |
|---|---|---|---:|---:|
| J.json | Internet Archive capture of fosdem.org/2025/schedule/xml, 2025-01-30 09:56:51 UTC: https://web.archive.org/web/20250130095651id_/https://fosdem.org/2025/schedule/xml | `e46b3a8e2587e0ddc56c5fb5bc506f2c2f54e1d2e699d3f3831a41fc7a8a98b1` | 1089 | 35 |
| A.json | FOSDEM 2025 final schedule, archive.fosdem.org: https://archive.fosdem.org/2025/schedule/xml | `958c70712f080ba4e55a35f9eb6bbec9e00c7e4482f7e2724d894ccc3cb45d94` | 1105 | 35 |

Room capacities: https://archive.fosdem.org/2025/schedule/rooms/ (SHA-256 of the page `a6bfe3cbe76e123b503e7802a7e6ec8f190f664be2e4fb848830a242e635a294`), joined by canonical
room ID. Rooms without a listed capacity: 0.

**Licence.** FOSDEM schedule content is published under CC BY 2.0 BE. Attribution: FOSDEM 2025.

**Transformations.** Each `<event>` is reduced to its guid, title, room, start (from `<date>`, with its UTC
offset), end (start + `<duration>`) and track. Room names are split into a canonical ID and a label
("UD2.120 (Chavanne)" → UD2.120 / Chavanne). Nothing else is kept: no abstracts, persons or links.

**What this data is not.** The publication time of the change between J and A is unknown. The comparison says
nothing about attendance, confusion or adoption. Closures and seat demand used elsewhere are simulated.
