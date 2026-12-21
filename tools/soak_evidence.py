"""Convert a tools/soak.py result JSON into stamped evidence JSON plus a docs/EVIDENCE.md block.

Standard library only. Never modifies the input soak file or log.

    python tools/soak_evidence.py <result.json> [--log <soak.log>] [--out-dir evidence]
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent


def _metric_stats(samples: List[Dict[str, Any]], key: str) -> Optional[Dict[str, float]]:
    vals = [float(s[key]) for s in samples if isinstance(s.get(key), (int, float))]
    if not vals:
        return None
    return {
        "median": round(float(statistics.median(vals)), 2),
        "worst": round(max(vals), 2),
    }


def _collect_issues(data: Dict[str, Any], summary: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    if summary.get("complete") is False:
        if summary["planned_hours"] > 0:
            issues.append(f"incomplete: ran {summary['achieved_hours']:.2f} h of {summary['planned_hours']:.2f} h")
        else:
            issues.append(f"incomplete: ran {summary['elapsed_s']:.2f} s")
    elif summary.get("complete") is not True:
        issues.append("missing or non-true complete flag (unverified)")
    if summary.get("complete") is not False and summary["short_run"]:
        issues.append(f"achieved {summary['achieved_hours']:.2f} h < planned {summary['planned_hours']:.2f} h")
    if not summary.get("commit") or summary["commit"] == "unknown":
        issues.append("unknown commit revision")
    if data.get("passed") is False:
        issues.append("runner reported passed=False")
    if data.get("dirty") is True:
        issues.append("dirty git tree")
    if summary["total_samples"] == 0:
        issues.append("zero samples recorded")
    if summary["total_polls"] == 0:
        issues.append("zero completed polls")
    if summary["total_samples"] > 0 and summary["changes"] <= 0:
        issues.append("zero publications")
    if summary["total_samples"] > 0 and summary.get("volunteer_events", 0) <= 0:
        issues.append("zero volunteer events")
    if summary["doors"] > 0 and summary["doors_seen_count"] < summary["doors"]:
        issues.append(f"missing doors: saw {summary['doors_seen_count']} of {summary['doors']}")
    if summary["errors"] > 0:
        n = summary["errors"]
        issues.append(f"{n} error{'s' if n != 1 else ''}")
    if summary["invariant_failures"] > 0:
        n = summary["invariant_failures"]
        issues.append(f"{n} invariant failure{'s' if n != 1 else ''}")
    if summary["invariant_unknown"] > 0:
        n = summary["invariant_unknown"]
        issues.append(f"{n} sample{'s' if n != 1 else ''} with unknown invariant result")
    if summary["oracle_disagreements"] > 0:
        n = summary["oracle_disagreements"]
        issues.append(f"{n} oracle disagreement{'s' if n != 1 else ''}")
    if summary["failed_state_reads"] > 0:
        issues.append(f"{summary['failed_state_reads']} failed state reads")
    if summary["failed_writes"] > 0:
        issues.append(f"{summary['failed_writes']} failed writes")
    if summary["lost_publications"] > 0:
        issues.append(f"{summary['lost_publications']} lost publications")
    if summary["missed_samples"] > 0:
        issues.append(f"{summary['missed_samples']} missed samples")
    if summary["expected_restarts"] > 0 and summary["restarts"] < summary["expected_restarts"]:
        issues.append(f"skipped restarts: {summary['restarts']} of {summary['expected_restarts']}")
    if summary["total_samples"] > 0 and summary["comparisons"] == 0:
        issues.append("zero oracle comparisons")
    if data.get("runner_error"):
        issues.append(f"runner error: {data['runner_error']}")
    if data.get("first_failure"):
        issues.append(f"first failure: {data['first_failure']}")
    for err in data.get("validation_errors") or []:
        if err not in issues:
            issues.append(str(err))
    return issues


def memory_trend(samples: List[Dict[str, Any]]) -> Optional[Dict[str, float]]:
    """First, last and peak server memory (MB) and the least-squares slope in MB per hour; None if unmeasured."""
    pts = [(float(s["t"]), float(s["rss_mb"])) for s in samples
           if isinstance(s.get("rss_mb"), (int, float)) and isinstance(s.get("t"), (int, float))]
    if len(pts) < 2:
        return None
    n = len(pts)
    mt = sum(t for t, _ in pts) / n
    mr = sum(r for _, r in pts) / n
    var = sum((t - mt) ** 2 for t, _ in pts)
    slope = (sum((t - mt) * (r - mr) for t, r in pts) / var * 3600.0) if var else 0.0
    return {"first_mb": pts[0][1], "last_mb": pts[-1][1], "max_mb": max(r for _, r in pts),
            "slope_mb_per_hour": round(slope, 2), "points": n}


def summarize(data: Dict[str, Any], log_path: Optional[Path] = None) -> Dict[str, Any]:
    """Compute summary metrics without altering any field of the source soak JSON."""
    samples = list(data.get("samples") or [])
    commit = str(data.get("commit") or "unknown")
    commit7 = commit[:7]
    planned_hours = float(data.get("hours") or 0.0)
    planned_s = float(data["planned_s"]) if data.get("planned_s") is not None else planned_hours * 3600.0
    elapsed_s = float(data.get("elapsed_s") or 0.0)
    achieved_hours = elapsed_s / 3600.0
    errors = sum(int(s.get("errors") or 0) for s in samples)
    invariant_failures = sum(1 for s in samples if s.get("invariants_ok") is False)
    invariant_unknown = sum(1 for s in samples if "invariants_ok" not in s or s.get("invariants_ok") is None)
    oracle_disagreements = sum(int(s.get("oracle_disagreements") or 0) for s in samples)
    sample_failed_reads = sum(int(s.get("failed_state_reads") or 0) for s in samples)
    failed_state_reads = max(int(data.get("failed_state_reads") or 0), sample_failed_reads)
    comparisons = max(int(data.get("comparisons") or 0), sum(int(s.get("comparisons") or 0) for s in samples))
    db_vals = [float(s["db_mb"]) for s in samples if isinstance(s.get("db_mb"), (int, float))]
    db_mb = {"start": round(db_vals[0], 3), "end": round(db_vals[-1], 3)} if db_vals else None
    doors_seen = set(data.get("doors_seen") or [])
    for s in samples:
        doors_seen.update(s.get("doors_polled") or [])
    summary: Dict[str, Any] = {
        "commit": commit,
        "commit7": commit7,
        "planned_hours": round(planned_hours, 4),
        "achieved_hours": round(achieved_hours, 4),
        "elapsed_s": round(elapsed_s, 2),
        "planned_s": round(planned_s, 2),
        "short_run": planned_s > 0 and elapsed_s < planned_s,
        "complete": data.get("complete"),
        "doors": int(data.get("doors") or 0),
        "doors_seen_count": len(doors_seen),
        "changes": int(data.get("publications") or 0),
        "volunteer_events": int(data.get("volunteer_events") or 0),
        "restarts": len(data.get("restarts") or []),
        "expected_restarts": int(data.get("expected_restarts") or 0),
        "total_samples": len(samples),
        "total_polls": sum(int(s.get("polls") or 0) for s in samples),
        "errors": errors,
        "invariant_failures": invariant_failures,
        "invariant_unknown": invariant_unknown,
        "oracle_disagreements": oracle_disagreements,
        "failed_state_reads": failed_state_reads,
        "failed_writes": int(data.get("failed_writes") or 0),
        "lost_publications": int(data.get("lost_publications") or 0),
        "missed_samples": int(data.get("missed_samples") or 0),
        "comparisons": comparisons,
        "p50_ms": _metric_stats(samples, "p50_ms"),
        "p95_ms": _metric_stats(samples, "p95_ms"),
        "memory": memory_trend(samples),
        "boundary_agreements": data.get("boundary_agreements"),
        "db_mb": db_mb,
    }
    if log_path is not None:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        summary["log_file"] = log_path.name
        summary["log_lines"] = len(lines)
    issues = _collect_issues(data, summary)
    summary["issues"] = issues
    summary["passed"] = (summary["complete"] is True) and (data.get("passed") is not False) and (not issues)
    return summary


def _fmt_memory(mem: Optional[Dict[str, float]]) -> str:
    if not mem:
        return "- Server memory: not measured in this run"
    return (f"- Server memory: {mem['first_mb']} MB at the start, {mem['last_mb']} MB at the end, "
            f"peak {mem['max_mb']} MB; trend {mem['slope_mb_per_hour']:+} MB per hour over {mem['points']} "
            "samples (a trend, not a leak verdict)")


def format_markdown(data: Dict[str, Any], summary: Dict[str, Any], out_name: str) -> str:
    """Format a factual markdown block for docs/EVIDENCE.md, warning first in bold if anything slipped."""
    warnings = list(summary.get("issues") or _collect_issues(data, summary))

    def _fmt_ms(stats: Optional[Dict[str, float]]) -> str:
        if stats is None:
            return "n/a"
        return f"median {stats['median']:.2f} ms, worst {stats['worst']:.2f} ms"

    db_txt = (
        "n/a"
        if summary["db_mb"] is None
        else f"{summary['db_mb']['start']:.3f} MB -> {summary['db_mb']['end']:.3f} MB"
    )
    inv_unknown = summary["invariant_unknown"]
    inv_txt = (f"{summary['invariant_failures']} invariant failures"
               + (f" ({inv_unknown} unknown)" if inv_unknown else ""))
    lines: List[str] = []
    if warnings:
        lines.append(f"**Soak issue: {'; '.join(warnings)}.**")
        lines.append("")
    c7 = summary["commit7"]
    lines.append(f"### Soak run (`{out_name}`, commit `{c7}`)")
    lines.append("")
    lines.append(f"run at commit {c7} (complete={summary['complete']}, passed={summary['passed']}).")
    lines.append("All actors are scripted or simulated on one machine with serial polling.")
    lines.append("")
    lines.append(
        f"- Duration: achieved {summary['achieved_hours']:.2f} h ({summary['elapsed_s']:.2f} s) "
        f"vs planned {summary['planned_hours']:.2f} h ({summary['planned_s']:.0f} s)"
    )
    lines.append(f"- Shape: {summary['doors']} doors, {summary['changes']} changes, {summary['restarts']} restarts")
    lines.append(
        f"- Polls and errors: {summary['total_polls']:,} total polls, {summary['errors']} errors, "
        f"{inv_txt}, {summary['oracle_disagreements']} oracle disagreements, "
        f"{summary['failed_state_reads']} failed state reads"
    )
    lines.append(
        f"- Per-sample percentiles (not global): p50 {_fmt_ms(summary['p50_ms'])}; p95 {_fmt_ms(summary['p95_ms'])}"
        + "\n" + _fmt_memory(summary.get("memory"))
        + ("" if summary.get("boundary_agreements") is None else
           f"\n- Screen states that matched the oracle only at the start of the 0.2 s state read (an age crossed "
           f"8 s or 30 s during it): {summary['boundary_agreements']}")
    )
    lines.append(f"- Database size: {db_txt}")
    if "log_lines" in summary:
        lines.append(f"- Log: `{summary['log_file']}` ({summary['log_lines']} lines)")
    return "\n".join(lines) + "\n"


def convert(src_path: Path, out_dir: Path, log_path: Optional[Path] = None) -> tuple[Path, str]:
    """Read soak JSON, write evidence/soak_<commit7>.json, and return (out_path, markdown)."""
    data = json.loads(src_path.read_text(encoding="utf-8"))
    summary = summarize(data, log_path=log_path)
    out = dict(data)
    out["summary"] = summary
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"soak_{summary['commit7']}.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out_path, format_markdown(data, summary, f"evidence/{out_path.name}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("result_json", help="Path to the JSON written by tools/soak.py")
    ap.add_argument("--log", default=None, help="Optional path to the soak log file")
    ap.add_argument("--out-dir", default=str(ROOT / "evidence"), help="Output directory (default: evidence/)")
    args = ap.parse_args()
    _, markdown = convert(Path(args.result_json), Path(args.out_dir), Path(args.log) if args.log else None)
    print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
