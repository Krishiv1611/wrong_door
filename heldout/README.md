# Held-out incident cases

These cases are meant to be written by someone who did **not** write the code, from `docs/CONTRACTS.md` and the
README alone. Wrong Door is a solo project and no such person was available, so `cases/` holds no sealed cases and
no held-out result is claimed (docs/LIMITS.md); the runner and the sealing rules are ready for one. Each one is sealed by its SHA-256 in `SEALED.md` and committed **before** it is run for the first time,
so nobody can adjust a case to fit the code. The first run's result is recorded as it happened.

## How to write and seal a case

1. Read `docs/CONTRACTS.md` and the README. Do not read `wrongdoor/` or the tests.
2. Write `cases/<your-name>-<short-title>.json` (format below). Say what *should* happen.
3. Seal it, and commit only the case and its seal line, under your own git name:

```
python -c "import sys; from pathlib import Path; from wrongdoor.heldout import seal_hash; print(seal_hash(Path(sys.argv[1])))" heldout/cases/<file>.json
```

   Add `<sha256>  cases/<file>.json  <your name>  <YYYY-MM-DD>` to `SEALED.md`, then
   `git add heldout && git commit -m "heldout: seal <file>"`.
4. Only after the commit, run every case: `python -m wrongdoor heldout`. Record the first result in `SEALED.md`
   under "First run". Never edit a sealed case. A fix to the code goes in its own commit.

## Case format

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

`schedule` is `"sample"` (the FOSDEM 2025 four-room sample at Saturday 10:20) or a whole schedule in the
format of `schedule.xml` export's JSON twin (`rooms`, `sessions`, as in `docs/CONTRACTS.md`).

| Step | Fields | What it does |
|---|---|---|
| `pair` | `doors` | pairs a real screen to each door |
| `close` | `room`, `start`, `end`, optional `demands`, `reopen`, `expect` (`kind`, `moves`), `publish` | previews a room loss; checks the plan; publishes it if `publish` is true |
| `report` | `doors` | each named screen shows its current card and reports it |
| `print` | `door` | prints a sheet for the door's current update |
| `sheet` | `door`, `action` (`posted`/`removed`), optional `which` (`first`/`last`), `code` | a volunteer reports that sheet, with its printed check code unless `code` is given |
| `screen_off` | `door` | the desk confirms the door's screen is covered or off |
| `restart` | | the server restarts |
| `advance` | `minutes` | the event clock moves forward |
| `hold` | `talk` | puts a talk on hold |
| `expect` | `closed`, `door` → `covered`, `paper` (`none`/`current`/`stale_present`), `screen`, `lines_contain`, `lines_not_contain` | checks what Wrong Door says now |

Talk ids in the sample: The state of Go `10fe3dac-5ae0-526e-b23a-e5fac70816ee`, Spegel
`d7a77218-472c-5728-9fb6-a94cfa31c603`, Iceberg `d1bd257c-0076-58ea-9e50-3037060c32f8`.
A worked example (not a held-out case) is in `tests/data/heldout_example/`.
