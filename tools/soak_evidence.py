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


def summarize(data: Dict[str, Any], log_path: Optional[Path] = None) -> Dict[str, Any]:
    """Compute summary metrics without altering any field of the source soak JSON."""
    samples = list(data.get("samples") or [])
    commit = str(data.get("commit") or "unknown")
    commit7 = commit[:7]
    planned_hours = float(data.get("hours") or 0.0)
    elapsed_s = float(data.get("elapsed_s") or 0.0)
    achieved_hours = elapsed_s / 3600.0
    errors = sum(int(s.get("errors") or 0) for s in samples)
    invariant_failures = sum(0 if s.get("invariants_ok", True) else 1 for s in samples)
    oracle_disagreements = sum(int(s.get("oracle_disagreements") or 0) for s in samples)
    sample_failed_reads = sum(int(s.get("failed_state_reads") or 0) for s in samples)
    failed_state_reads = max(int(data.get("failed_state_reads") or 0), sample_failed_reads)
    db_vals = [float(s["db_mb"]) for s in samples if isinstance(s.get("db_mb"), (int, float))]
    db_mb = {"start": round(db_vals[0], 3), "end": round(db_vals[-1], 3)} if db_vals else None
    summary: Dict[str, Any] = {
        "commit": commit,
        "commit7": commit7,
        "planned_hours": round(planned_hours, 4),
        "achieved_hours": round(achieved_hours, 4),
        "short_run": planned_hours > 0 and achieved_hours < planned_hours,
        "complete": data.get("complete"),
        "doors": int(data.get("doors") or 0),
        "changes": int(data.get("publications") or 0),
        "restarts": len(data.get("restarts") or []),
        "total_polls": sum(int(s.get("polls") or 0) for s in samples),
        "errors": errors,
        "invariant_failures": invariant_failures,
        "oracle_disagreements": oracle_disagreements,
        "failed_state_reads": failed_state_reads,
        "p50_ms": _metric_stats(samples, "p50_ms"),
        "p95_ms": _metric_stats(samples, "p95_ms"),
        "db_mb": db_mb,
    }
    if log_path is not None:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        summary["log_file"] = log_path.name
        summary["log_lines"] = len(lines)
    return summary


def format_markdown(data: Dict[str, Any], summary: Dict[str, Any], out_name: str) -> str:
    """Format a factual markdown block for docs/EVIDENCE.md, warning first in bold if anything slipped."""
    warnings: List[str] = []
    if summary.get("complete") is False:
        if summary["planned_hours"] > 0:
            warnings.append(f"incomplete: ran {summary['achieved_hours']:.2f} h of {summary['planned_hours']:.2f} h")
        else:
            warnings.append(f"incomplete: ran {summary['achieved_hours']:.2f} h")
    elif summary["short_run"]:
        warnings.append(
            f"achieved {summary['achieved_hours']:.2f} h < planned {summary['planned_hours']:.2f} h"
        )
    if summary["errors"] > 0:
        n = summary["errors"]
        warnings.append(f"{n} error{'s' if n != 1 else ''}")
    if summary["invariant_failures"] > 0:
        n = summary["invariant_failures"]
        warnings.append(f"{n} invariant failure{'s' if n != 1 else ''}")
    if summary["oracle_disagreements"] > 0:
        n = summary["oracle_disagreements"]
        warnings.append(f"{n} oracle disagreement{'s' if n != 1 else ''}")
    if data.get("runner_error"):
        warnings.append(f"runner error: {data['runner_error']}")
    if data.get("first_failure"):
        warnings.append(f"first failure: {data['first_failure']}")

    def _fmt_ms(stats: Optional[Dict[str, float]]) -> str:
        if stats is None:
            return "n/a"
        return f"median {stats['median']:.2f} ms, worst {stats['worst']:.2f} ms"

    db_txt = (
        "n/a"
        if summary["db_mb"] is None
        else f"{summary['db_mb']['start']:.3f} MB -> {summary['db_mb']['end']:.3f} MB"
    )
    lines: List[str] = []
    if warnings:
        lines.append(f"**Soak issue: {'; '.join(warnings)}.**")
        lines.append("")
    c7 = summary["commit7"]
    lines.append(f"### Soak run (`{out_name}`, commit `{c7}`)")
    lines.append("")
    lines.append(f"run at commit {c7}; later commits are covered by the test suite, not by this soak.")
    lines.append("All actors are scripted or simulated on one machine.")
    lines.append("")
    lines.append(f"- Duration: achieved {summary['achieved_hours']:.2f} h vs planned {summary['planned_hours']:.2f} h")
    lines.append(f"- Shape: {summary['doors']} doors, {summary['changes']} changes, {summary['restarts']} restarts")
    lines.append(
        f"- Polls and errors: {summary['total_polls']:,} total polls, {summary['errors']} errors, "
        f"{summary['invariant_failures']} invariant failures, {summary['oracle_disagreements']} oracle disagreements, "
        f"{summary['failed_state_reads']} failed state reads"
    )
    lines.append(f"- Latency across samples: p50 {_fmt_ms(summary['p50_ms'])}; p95 {_fmt_ms(summary['p95_ms'])}")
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
