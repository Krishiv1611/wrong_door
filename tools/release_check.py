"""Gate a candidate using test results from its clean checkout and the release checks.

Run --record-tests from the candidate with WRONGDOOR_LIVE_SITE pointing to its built Pages site.
The test output and the check result live in evidence/scratch/ and are local to this checkout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.fill_claims import MARK  # noqa: E402
from wrongdoor.verify import DEFAULT_SECTIONS, git_state  # noqa: E402

SUITES = {
    "unit suite": ("-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"),
    "desk browser suite": ("-m", "unittest", "-v", "tests.e2e.test_e17"),
    "live browser suite": ("-m", "unittest", "-v", "tests.e2e.test_live", "tests.e2e.test_rule_demo",
                           "tests.e2e.test_a11y", "tests.e2e.test_mobile", "tests.e2e.test_print"),
}
COMMANDS = {
    "ruff": ("-m", "ruff", "check", "."),
    "claim values": ("tools/fill_claims.py", "--check"),
    "README claim checks": ("-m", "unittest", "tests.test_claims", "tests.test_readme"),
    "release ZIP and links": (
        "-m", "unittest", "tests.test_release.ReleaseTests.test_release_zip_contents",
        "tests.test_release.ReleaseTests.test_every_markdown_link_in_release_resolves",
    ),
}
LIMITS = ("Paper", "Phones", "LAN pairing", "Human study", "Soak")
EVIDENCE_DOCS = {"README.md", "docs/CLAIMS.md", "docs/EVIDENCE.md"}
MANDATORY_EVIDENCE = frozenset(f"{name}.json" for name in DEFAULT_SECTIONS) | {"sweep_plans.json"}


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def read_text(path):
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def run_check(root, command, env=None):
    result = subprocess.run([sys.executable, *command], cwd=root, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", check=False)
    return result.returncode, result.stdout


def test_passed(result, command, allow_skips):
    if not isinstance(result, dict) or result.get("exit") != 0 or result.get("command") != list(command):
        return False
    output = result.get("output")
    match = isinstance(output, str) and re.search(
        r"^Ran (\d+) tests? in [\d.]+s\n\nOK(?: \(skipped=(\d+)\))?$", output, re.M,
    )
    if not match:
        return False
    count, skipped = int(match[1]), int(match[2] or 0)
    return count > skipped and (allow_skips or skipped == 0)


def git_output(root, *args):
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", check=False)
    return result.stdout if result.returncode == 0 else ""


def frozen_parent(root, commit):
    """A final evidence-only commit cannot contain its own Git SHA."""
    parent = git_output(root, "rev-parse", f"{commit}^").strip()
    if not parent:
        return ""
    changed = git_output(root, "diff", "--name-only", parent, commit).splitlines()
    if not changed or any(path not in EVIDENCE_DOCS and not re.fullmatch(r"evidence/[^/]+\.json", path)
                          for path in changed):
        return ""
    for doc in ("README.md", "docs/CLAIMS.md"):
        if doc in changed:
            before = git_output(root, "show", f"{parent}:{doc}")
            after = git_output(root, "show", f"{commit}:{doc}")
            if not before or MARK.sub(r"\1\5", before) != MARK.sub(r"\1\5", after):
                return ""
    return parent


def history_archive_ok(root):
    """Verify evidence/history/INDEX.json matches every archived file's bytes; archives never satisfy current gates."""
    hist_dir = root / "evidence" / "history"
    if not hist_dir.exists():
        return True
    if not hist_dir.is_dir():
        return False
    index_path = hist_dir / "INDEX.json"
    index = read_json(index_path)
    entries = index.get("entries")
    if index.get("schema") != 1 or not isinstance(entries, list):
        return False
    indexed = set()
    hist_resolved = hist_dir.resolve()
    for entry in entries:
        if not isinstance(entry, dict):
            return False
        name = entry.get("file")
        sha = entry.get("commit")
        digest = entry.get("sha256")
        if (not isinstance(name, str) or not name or "/" in name or "\\" in name or name in ("INDEX.json", ".", "..")
                or not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha)
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            return False
        if name in indexed:
            return False
        path = (hist_dir / name).resolve()
        try:
            path.relative_to(hist_resolved)
        except ValueError:
            return False
        if not path.is_file():
            return False
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != digest:
            return False
        indexed.add(name)
    actual_files = {p.name for p in hist_dir.iterdir() if p.is_file() and p.name != "INDEX.json"}
    return actual_files == indexed


def evidence_current(root, commit, require_all=True):
    if not history_archive_ok(root):
        return False
    evidence_doc = read_text(root / "docs" / "EVIDENCE.md")
    history = re.search(r"^## Historical machine evidence\s*\n(.*?)(?=^## |\Z)", evidence_doc, re.M | re.S)
    historical = set(re.findall(r"^\| `(evidence/[^/|`]+\.json)` \| `([a-f0-9]{40})` \|",
                                history[1] if history else "", re.M))
    parent = frozen_parent(root, commit)
    reports = sorted((root / "evidence").glob("*.json"))
    present = {p.name for p in reports}
    if require_all and not MANDATORY_EVIDENCE.issubset(present):
        return False
    for report in reports:
        record = read_json(report)
        sha = record.get("commit")
        clean_stamp = {"commit": sha, "dirty": False}
        if (not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha)
                or record.get("dirty") is not False or record.get("tree_changed_during_run") is True):
            return False
        if report.name != "sweep_plans.json" and record.get("ok", record.get("passed")) is not True:
            return False
        if report.stem in DEFAULT_SECTIONS and (record.get("git_before") != clean_stamp
                                                or record.get("git_after") != clean_stamp
                                                or record.get("tree_changed_during_run") is not False):
            return False
        if sha not in (commit, parent) and (report.relative_to(root).as_posix(), sha) not in historical:
            return False
    return bool(reports)


def failures(root, run_log):
    state = git_state(root)
    if state.commit is None or state.dirty is not False:
        return ["clean checkout"]
    failed = []
    for name, command in COMMANDS.items():
        code, output = run_check(root, command)
        if code != 0:
            print(output.strip())
            failed.append(name)
    recorded = read_json(run_log)
    tested = recorded.get("commit")
    suites = recorded.get("suites") if tested and tested in (state.commit, frozen_parent(root, state.commit)) else None
    for name, command in SUITES.items():
        suite = suites.get(name) if isinstance(suites, dict) else None
        if not test_passed(suite, command, allow_skips=name == "unit suite"):
            failed.append(name)
    if not evidence_current(root, state.commit):
        failed.append("evidence provenance")
    ai = read_text(root / "docs" / "AI.md")
    if not ai or re.search(r"\bpending\b", ai, re.I):
        failed.append("AI-use record")
    limits = read_text(root / "docs" / "LIMITS.md")
    if any(not re.search(rf"^- \*\*{name}:\*\* \S", limits, re.M) for name in LIMITS):
        failed.append("Phase F limits")
    return failed


def record_tests(run_log):
    before = git_state(ROOT)
    if before.commit is None or before.dirty is not False:
        raise SystemExit("Test recording needs a clean checkout.")
    env = dict(os.environ, WRONGDOOR_BROWSER="chromium")
    site = env.get("WRONGDOOR_LIVE_SITE")
    manifest = release_site(site, before.commit)
    suites = {}
    for name, command in SUITES.items():
        print(f"Running {name}", flush=True)
        env["WRONGDOOR_E2E"] = "0" if name == "unit suite" else "1"
        status, output = run_check(ROOT, command, env)
        suites[name] = {"command": list(command), "exit": status, "output": output}
    if git_state(ROOT) != before:
        raise SystemExit("Checkout changed while the test suites ran.")
    if release_site(site, before.commit) != manifest:
        raise SystemExit("Pages build changed while the test suites ran.")
    run_log.parent.mkdir(parents=True, exist_ok=True)
    run_log.write_text(json.dumps({"commit": before.commit, "suites": suites}, indent=2) + "\n", encoding="utf-8")


def release_site(site, commit):
    manifest = read_json(Path(site) / "wrong_door" / "build.json") if site else {}
    if (manifest.get("commit") != commit or manifest.get("dirty") is not False
            or manifest.get("live") is not True):
        raise SystemExit("Set WRONGDOOR_LIVE_SITE to a clean live build from this candidate.")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record-tests", action="store_true", help="Run the unit and browser suites and save output.")
    args = parser.parse_args()
    scratch = ROOT / "evidence" / "scratch"
    run_log = scratch / "release-tests.json"
    if args.record_tests:
        record_tests(run_log)
    failed = failures(ROOT, run_log)
    output = ("Release check failed\n" + "\n".join(f"- {name}" for name in failed)
              if failed else "Release check passed")
    scratch.mkdir(parents=True, exist_ok=True)
    (scratch / "release-check.txt").write_text(output + "\n", encoding="utf-8")
    print(output)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
