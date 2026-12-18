# Wrong Door · Endurance

**Lane: Endurance** (Code Olympics Winter 2026).

Wrong Door is an offline, local day-of change desk for conferences. When a room is lost or a talk moves, it publishes one atomic update to every door sign, tells people holding an older schedule where and when to go, tracks which screens reported the change, and keeps flagging obsolete paper signs until a volunteer removes them.

> Work in progress. This README grows with each layer; the full version lands at the final submission.

## Start here

Requirements: Python 3.10 or newer. Nothing to install.

```
python -m wrongdoor --version
python -m unittest discover -s tests -v
```

## AI use

Planning (17–18 Dec, before kickoff) used AI for research, data checks and the plan. Implementation (in the window only) is logged in [docs/AI.md](docs/AI.md); every AI-generated change gets a human review.
