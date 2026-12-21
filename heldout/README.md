# Held-out incident cases

The runner checks cases sealed before their first execution. The registry currently contains zero independently authored cases.

Cases are meant to be written by someone who did **not** write the code, from [`docs/CONTRACTS.md`](../docs/CONTRACTS.md) and the README alone. Each case is sealed by its SHA-256 in [`SEALED.md`](SEALED.md) and committed **before** it is run for the first time, so nobody can adjust a case to fit the code. The first run's result is recorded as it happened.

## How to write and seal a case

1. Read `docs/CONTRACTS.md` and the README. Do not read `wrongdoor/` or the tests.
2. Write `cases/<your-name>-<short-title>.json` (format below). Say what *should* happen.
3. Seal it, and commit only the case and its seal line, under your own git name:

```text
python -c "import sys; from pathlib import Path; from wrongdoor.heldout import seal_hash; print(seal_hash(Path(sys.argv[1])))" heldout/cases/<file>.json
```

   Add `<sha256>  cases/<file>.json  <your name>  <YYYY-MM-DD>` to `SEALED.md`, then
   `git add heldout && git commit -m "heldout: seal <file>"`.
4. Only after the commit, run every case: `python -m wrongdoor heldout`. Record the first result in `SEALED.md`
   under "First run". Never edit a sealed case. A fix to the code goes in its own commit.

## Case format (schema illustration)

The JSON below illustrates the schema only (it is not a sealed case).

```json
{
  "title": "what this case checks, in one sentence",
  "author": "your name",
  "schedule": "sample",
  "now": "2025-02-01T10:20:00+01:00",
  "steps": [
    {"do": "pair", "doors": ["UD2.120", "UD2.218A"]},
    {"do": "close", "room": "UD2.120", "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00",
     "demands": {"<talk id>": 340}, "expect": {"kind": "plan_minimal", "moves": 3}, "publish": true},
    {"expect": {"closed": false, "door": {"UD2.218A": {"covered": false, "lines_contain": ["Go to UB5.132"]}}}}
  ]
}
```

`schedule` is `"sample"` (the FOSDEM 2025 four-room sample at Saturday 10:20) or an object with `rooms` and `sessions` arrays matching `schedule_from_dict`:

- Each entry in `rooms` requires `id`; optional fields are `label` (defaults to `id`), `seats` (int or `null`), `tags` (list of strings), and `has_screen` (bool, default `true`).
- Each entry in `sessions` requires `guid`, `title`, `room`, `start` (ISO-8601 timestamp with UTC offset), and `end` (ISO-8601 timestamp with UTC offset); optional fields are `demand` (int or `null`), `demand_kind` (string or `null`), `locked` (bool, default `false`), `status` (string, default `"scheduled"`), `track` (string or `null`), `aliases` (list of strings), and `needs` (list of strings).

| Step | Fields | What it does |
|---|---|---|
| `pair` | `doors` | programmatically pairs a screen binding to each named door |
| `close` | `room`, `start`, `end`, optional `demands`, `reopen`, `expect` (`kind`, `moves`), `publish` | previews a room loss; checks the plan; publishes it if `publish` is true |
| `report` | `doors` | programmatically issues the current card and records its receipt for each named door |
| `print` | `door` | issues a sheet for the door's current update |
| `sheet` | `door`, `action` (`posted`/`removed`), optional `which` (`first`/`last`), `code` | records a volunteer report for that sheet using its check code unless `code` is given |
| `screen_off` | `door` | calls the desk's off confirmation (`state='off'`) for the door's screen |
| `restart` | | reopens the store with a fresh epoch (for real process-kill evidence, see the drill in [`docs/WALKTHROUGH.md`](../docs/WALKTHROUGH.md)) |
| `advance` | `minutes` | moves the event clock forward |
| `hold` | `talk` | puts a talk on hold |
| `expect` | `closed`, `door` → `covered`, `paper` (`none`/`current`/`stale_present`), `screen`, `lines_contain`, `lines_not_contain` | checks what Wrong Door reports now |

Talk IDs in the sample: *The state of Go* `10fe3dac-5ae0-526e-b23a-e5fac70816ee`, *Spegel*
`d7a77218-472c-5728-9fb6-a94cfa31c603`, *Iceberg* `d1bd257c-0076-58ea-9e50-3037060c32f8`.
A worked fixture (not a sealed case) is in [`tests/data/heldout_example/r01-paper-matters.json`](../tests/data/heldout_example/r01-paper-matters.json).

---

Next: [Sealed registry](SEALED.md) · [Limits](../docs/LIMITS.md) · [Back to README](../README.md)
