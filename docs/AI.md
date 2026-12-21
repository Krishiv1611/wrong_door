# How AI tools were used

Wrong Door is a solo project. AI tools wrote the code, the tests and most of the documentation; the owner directed
the work and decided what it would and would not claim.

**What the owner did.** Chose the Endurance lane, the problem (people at the wrong door after a schedule changes) and
the scope. Directed every round of work through written plans, set the priorities between rounds, and chose which
agent took which part. Brought in outside reviews and decided which findings to act on. Set the honesty rules the
project follows: no invented checks, numbers or people; real data labelled real and simulations labelled simulated;
a limit stated rather than hidden. Approved the Pyodide download for the live demo, chose the MIT licence and
decided when to run the soaks on the owner's laptop.

**Code Olympics Rule R7.** The owner directed the work through written plans and acceptance checks.
The [design](../DESIGN.md) explains the architecture and its invariants. The [walkthrough](WALKTHROUGH.md)
follows a schedule change through the implementation and links each rule to the code and tests that check it.

**What the AI tools did.**

| Tool | Main work |
|---|---|
| Claude Code (Anthropic) | The first implementation and tests; the live demo in the browser (path prefix, service worker, Pyodide); `judge`, `chaos` and the planted-bug catalogue; the README's first screen, demo GIF and checkpoint for the history; checking other agents' work, where it found and fixed an opt-in gap in the restart supervisor, a volunteer form that could get stuck, and live-demo reads that could show an unsaved change |
| Antigravity (Google) | Delivery and paper rules, archive provenance, attendee and volunteer flows, the benchmark, load and release tooling, replay checks, the soak reporting, and most audit fixes |
| Codex (OpenAI) | The later V5 work: release readiness, quality gates, accessibility and phone-emulation tests, the cross-surface comparison, the full-schedule run, the attack corpus, plan certificates, the oracle inside `chaos`, the desk code split and the walkthrough |
| Astra | External design reviews and plan extensions that the owner passed to the coding agents |

The commit history shows which tool made each change, and the [build log](BUILD_LOG.md) records the decisions.

**How the work was checked.** Not by trusting the authors. Every rule has tests; `python -m wrongdoor judge` reruns
eleven checks against the real code; `python -m wrongdoor chaos` kills the real server while clients keep working;
twelve planted bugs must each be caught by a test; the history and the replay are re-checked by tools that import
nothing from Wrong Door; and CI runs the suite and every README command on Linux, Windows and macOS. Agents reviewed
each other's work in rounds, and every finding was confirmed by a failing test or a command before it was fixed.
What this does not cover (people, paper, real phones on a venue network) is listed in [LIMITS](LIMITS.md) and
[EVIDENCE](EVIDENCE.md).
