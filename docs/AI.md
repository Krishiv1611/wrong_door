# AI use during implementation

The owner set the project direction, review priorities and evidence limits. This record attributes implementation to the AI tools named in the build log and commit history. It records only human checks the owner reported. A test run is automated evidence.

| Date (IST) | Change | AI author | Human verification |
|---|---|---|---|
| 2026-12-18 to 2026-12-19 | Initial implementation and tests (tasks 0–31) | Claude Code | No human review recorded. |
| 2026-12-19 | Endurance implementation, including delivery, archive provenance, attendee and volunteer flows, benchmark, load and release tooling | Antigravity | No human review recorded. |
| 2026-12-19 to 2026-12-20 | V3 and V4 hardening, including screen cover, versioned sheet observations, independent replay checks, Swift ticket disambiguation and soak reporting | Antigravity | No human review recorded. |
| 2026-12-20 | V5 audit fixes and restart supervisor (A1–A8 and B1) | Antigravity and the agents recorded in the hand-off | The owner reported checking and correcting this batch. The owner identified opt-in supervision, volunteer stale-ID handling and live reads waiting for saves to finish. The hand-off reports a regression test for live reads. A line-by-line review and the commands personally run were not reported. |
| 2026-12-20 | V5 judging commands, chaos and planted-bug checks, live landing and GIF, archive example, print/QR tests, audit checkpoint and README command runner | Claude Code (Claude Opus 5.5) | No human review recorded. |
| 2026-12-21 | V5 hand-off continuation and documentation | Codex | The owner changed the order of the evidence refresh and selected MIT. No human review recorded for the implementation. |

The [build log](BUILD_LOG.md) records earlier gates and decisions. The [walkthrough](WALKTHROUGH.md) is a study guide for explaining the system. The [limits](LIMITS.md) describe which checks used emulation and rendered output.
