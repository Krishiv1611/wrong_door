"""Validation and atomic JSON output for the soak runner."""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict


_TOKEN_RE = re.compile(r"(token=|k=|X-Door-Token[:=]\s*|X-Volunteer-Token[:=]\s*|X-Operator-Key[:=]\s*)[^&\s'\"]+",
                       re.IGNORECASE)


def redact(text: str) -> str:
    """Never write tokens or desk keys into soak logs or artifacts."""
    return _TOKEN_RE.sub(r"\1<redacted>", str(text))


def evaluate_soak(report: dict) -> list[str]:
    """Fail on absent data, skipped restarts/comparisons, lost revisions, errors, or oracle/invariant mismatch."""
    failures: list[str] = []
    samples = report.get("samples") or []
    if not samples:
        failures.append("zero samples recorded")
    if report.get("lost_publications", 0):
        failures.append(f"lost publications: {report['lost_publications']}")
    total_polls = sum(s.get("polls", 0) for s in samples)
    if total_polls == 0:
        failures.append("zero completed polls recorded")
    expected_doors = report.get("doors", 0)
    doors_seen = set(report.get("doors_seen") or [])
    if expected_doors > 0 and len(doors_seen) < expected_doors:
        failures.append(f"missing participating doors: saw {len(doors_seen)} of {expected_doors}")
    failed_state = report.get("failed_state_reads", sum(s.get("failed_state_reads", 0) for s in samples))
    state_reads = report.get("state_reads", sum(s.get("state_reads", 0) for s in samples))
    if failed_state:
        failures.append(f"state read failures: {failed_state}")
    if state_reads == 0:
        failures.append("zero state reads recorded")
    comparisons = report.get("comparisons", sum(s.get("comparisons", 0) for s in samples))
    if comparisons == 0:
        failures.append("zero oracle comparisons recorded")
    expected_restarts = report.get("expected_restarts", 0)
    observed_restarts = len(report.get("restarts") or [])
    if expected_restarts > 0 and observed_restarts < expected_restarts:
        failures.append(f"skipped restarts: observed {observed_restarts} of {expected_restarts}")
    total_errors = sum(s.get("errors", 0) for s in samples)
    if total_errors:
        failures.append(f"unexplained request errors: {total_errors}")
    if report.get("failed_writes", 0):
        failures.append(f"failed writes: {report['failed_writes']}")
    if samples and any(not s.get("invariants_ok", False) for s in samples):
        failures.append("invariant check failed")
    disagreements = sum(s.get("oracle_disagreements", 0) for s in samples)
    if disagreements:
        failures.append(f"oracle disagreements: {disagreements}")
    if report.get("publications", 0) == 0:
        failures.append("zero publications recorded")
    if report.get("volunteer_events", 0) == 0:
        failures.append("zero volunteer events recorded")
    if report.get("runner_error"):
        failures.append(f"runner error: {redact(report['runner_error'])}")
    return failures


def write_report(path: Path, report: Dict[str, Any]) -> None:
    """Atomically write a soak JSON report so a killed process never leaves a torn file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
