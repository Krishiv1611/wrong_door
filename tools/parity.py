"""Compare four E17 checkpoints on the local desk, live demo, replay and printed sheet."""
import argparse
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wrongdoor.verify import git_state  # noqa: E402
from tools.release_check import release_site  # noqa: E402


def compare(site):
    os.environ.update(WRONGDOOR_E2E="1", WRONGDOOR_BROWSER="chromium", WRONGDOOR_LIVE_SITE=str(site))
    from tests.e2e.incident_assertions import EXPECTED, SHEET, first_difference, replay_checkpoints
    from tests.e2e.test_e17 import BrowserE17
    from tests.e2e.test_live import LiveDemo

    desk, live = BrowserE17("test_e17"), LiveDemo("test_live_demo_full_incident")
    results = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite((desk, live)))
    trace = json.loads((site / "wrong_door" / "replay" / "trace.json").read_text(encoding="utf-8"))
    records = {name: getattr(test, "parity", None) for name, test in (("desk", desk), ("live", live))}
    surfaces = {name: record.checkpoints if record else [] for name, record in records.items()}
    surfaces["replay"] = replay_checkpoints(trace)
    printed = {name: record.sheet if record else None for name, record in records.items()}
    stale_preview = {name: record.refusal if record else None for name, record in records.items()}
    difference = first_difference(surfaces)
    if difference is None and any(sheet != (SHEET, EXPECTED[0][0]) for sheet in printed.values()):
        difference = "Printed sheet ID or update did not match the sheet that later became stale."
    if difference is None and any(refusal != (409, "conflict") for refusal in stale_preview.values()):
        difference = "A stale preview did not receive the expected conflict on both surfaces."
    if difference is None and (not results.wasSuccessful() or results.skipped):
        difference = "A required browser incident test failed or was skipped."
    return {
        "checkpoints": surfaces, "print": printed, "stale_preview": stale_preview,
        "replay_source": trace["source_revision"], "first_difference": difference,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True, help="Directory containing the built wrong_door site.")
    parser.add_argument("--out", type=Path, help="Write JSON here after a run on a clean checkout.")
    args = parser.parse_args()
    before = git_state(ROOT)
    if args.out and (before.commit is None or before.dirty is not False):
        parser.error("recording parity requires a clean committed checkout")
    site = str(args.site.resolve())
    manifest = release_site(site, before.commit) if args.out else None
    report = compare(args.site.resolve())
    after = git_state(ROOT)
    if args.out and (before != after or report["replay_source"] != before.commit[:10]
                     or release_site(site, before.commit) != manifest):
        parser.error("recording parity requires an unchanged checkout and its Pages build")
    report.update(commit=after.commit, dirty=after.dirty, ok=report["first_difference"] is None)
    output = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.write_text(output, encoding="utf-8")
    print(output, end="")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
