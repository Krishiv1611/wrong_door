# How AI tools were used

The owner chose the problem, set the acceptance checks and directed the build. AI tools implemented the software, wrote tests and drafted most documentation.

Wrong Door is a solo project.

**What the owner did.** Chose the Endurance lane, the wrong-door scheduling problem, and the scope. Directed each round through written plans, set priorities, and chose which agent handled each part. Brought in outside reviews and decided which findings to act on. Set the honesty rules: no invented checks, numbers, or people; real data labelled real and simulations labelled simulated; limits stated plainly. Approved the Pyodide download for the live demo, chose the MIT licence, decided when to run multi-hour soaks on the laptop, and performed the mobile-data demo visit and laptop-screen QR scan recorded in [Evidence](EVIDENCE.md#browser-and-phone-checks).

**Code Olympics Rule R7.** The owner directed the work through written plans and acceptance checks.
The [design](../DESIGN.md) explains the architecture and its invariants. The [walkthrough](WALKTHROUGH.md)
follows a schedule change through the implementation and links each rule to the code and tests that check it.

**What the AI tools did.**

| Tool | Main work |
|---|---|
| Claude Code (Anthropic) | Initial implementation and tests; browser live demo (path prefix, service worker, Pyodide); `judge`, `chaos`, and the planted-bug catalogue; README hero, demo GIF, and history checkpoint; cross-checking other agents' patches (fixed an opt-in restart supervisor gap, a stuck volunteer form, and live-demo reads that could expose an unsaved change) |
| Antigravity (Google) | Delivery and paper rules, archive provenance, attendee and volunteer flows, benchmark, load and release tooling, replay checks, soak reporting, audit fixes, and the UI polish and documentation passes |
| Codex (OpenAI) | Release readiness gates, accessibility and phone-emulation tests, cross-surface comparison, full-schedule scale run, attack corpus, plan certificates, the independent oracle inside `chaos`, desk module split, and the walkthrough |
| Astra | External design reviews and plan extensions that the owner passed to the coding agents |

The commit history records which tool made each change, and the [build log](BUILD_LOG.md) summarizes decisions and milestones.

**How the work was checked.** Rules are backed by automated tests and independent checks rather than author assertions. For example, `python -m wrongdoor judge` runs eleven checks against the real code; `python -m wrongdoor chaos` interrupts a real server while clients keep working; twelve planted faults each have a dedicated guard test; `tools/audit_db.py`, `tools/check_plan.py`, and `tools/check_trace.py` import nothing from Wrong Door; and CI runs the unit suite and extracted README commands across Linux, Windows, and macOS. When an agent flagged a defect, it was confirmed with a failing test or command before fixing. For boundaries not covered by automation (physical printing, venue Wi-Fi pairing, a comprehension study), see [Limits](LIMITS.md) and [Evidence](EVIDENCE.md).

---

Next: [Build log](BUILD_LOG.md) · [Design](../DESIGN.md) · [Walkthrough](WALKTHROUGH.md) · [Back to README](../README.md)
