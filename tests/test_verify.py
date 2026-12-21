import io
import json
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from wrongdoor import verify
from wrongdoor.verify import SectionResult, VerifyReport

LAST_LINE = ("Not covered here: browser rendering (see the Playwright CI job), printing, "
             "human comprehension (no study was run; see docs/LIMITS.md), video access.")


def fake_report(**overrides):
    sec = dict(name="unit", automated=3, passed=3, failed=0, skipped=0, unsupported=0, seconds=0.1,
               first_failure=None, required_skips=0, details={})
    sec.update(overrides)
    s = SectionResult(**sec)
    return VerifyReport((s,), verify.section_ok(s))


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class VerifyTests(unittest.TestCase):
    def test_zero_collected_fails(self):
        self.assertFalse(fake_report(automated=0, passed=0).ok)

    def test_required_skip_fails(self):
        self.assertFalse(fake_report(skipped=1, required_skips=1, passed=2).ok)
        self.assertTrue(fake_report(skipped=1, required_skips=0, passed=2).ok)

    def test_ascii_output(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            verify.print_report(fake_report(), verify.git_state())
        out = buf.getvalue()
        out.encode("ascii")
        self.assertEqual(out.strip().splitlines()[-1], LAST_LINE)

    def test_header_line(self):
        line = verify.header_line(verify.GitState("abc1234", False))
        self.assertRegex(line, r"^wrongdoor \d+\.\d+\.\d+ \| commit abc1234 \| tree clean \| Python \d+\.\d+\.\d+ \| "
                               r"SQLite \d+\.\d+\.\d+$")
        self.assertIn("commit unknown", verify.header_line(verify.GitState(None, None)))
        self.assertIn("tree dirty", verify.header_line(verify.GitState("abc", True)))

    def test_load_section_reports_latency(self):
        report = verify.run_verify(["load"], quick=True, load_seconds=2.5, load_doors=10)
        sec = report.sections[0]
        self.assertEqual((sec.name, sec.failed, sec.first_failure), ("load", 0, None))
        self.assertGreater(sec.passed, 0)
        buf = io.StringIO()
        with redirect_stdout(buf):
            verify.print_report(report, verify.git_state())
        self.assertIn("p50", buf.getvalue())
        self.assertIn("p95", buf.getvalue())

    def test_record_refuses_dirty_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q")
            git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty",
                "-m", "x")
            (repo / "uncommitted.txt").write_text("x")
            out = repo / "evidence"
            with self.assertRaises(SystemExit) as ctx:
                verify.record_evidence(fake_report(), out, repo=repo)
            self.assertEqual(ctx.exception.code, 4)
            self.assertFalse(out.exists())

    def test_record_stamps_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q")
            git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty",
                "-m", "x")
            head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True,
                                  text=True).stdout.strip()
            paths = verify.record_evidence(fake_report(), repo / "evidence", repo=repo)
            self.assertEqual([p.name for p in paths], ["unit.json"])
            data = json.loads(paths[0].read_text(encoding="utf-8"))
            self.assertEqual((data["commit"], data["dirty"]), (head, False))
            self.assertEqual(data["argv"][:3], ["python", "-m", "wrongdoor"])
            for key in ("section", "python", "sqlite", "os", "date_utc", "command", "counts", "details"):
                self.assertIn(key, data)
            self.assertTrue(re.match(r"\d{4}-\d\d-\d\dT", data["date_utc"]))

    def test_evidence_records_argv_and_tree_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q")
            git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty",
                "-m", "x")
            before = verify.GitState("0" * 40, False)
            after = verify.git_state(repo)
            paths = verify.record_evidence(
                fake_report(name="load"), repo / "evidence", repo=repo,
                argv=["python", "-m", "wrongdoor", "verify", "--record"],
                before=before, after=after,
            )
            data = json.loads(paths[0].read_text(encoding="utf-8"))
            self.assertEqual(data["argv"], ["python", "-m", "wrongdoor", "verify", "--record"])
            self.assertTrue(data["tree_changed_during_run"])
            self.assertTrue(data["simulated"])
            self.assertIn("seconds", data["counts"])

    def test_load_failures_catch_silent_broken_workers(self):
        from datetime import datetime, timezone

        now = datetime(2026, 12, 21, tzinfo=timezone.utc)
        run = verify._LoadRun(None, "ev", now, now, 5.0)
        # Worker that fails on its first poll and exits before recording any poll.
        class _QuietBrokenDoor:
            door = "L00"

            def poll_cycle(self):
                run.stop_at = 0.0
                raise RuntimeError("stopped before first result")

        run.poll(_QuietBrokenDoor(), 0.0, "L00")
        errs = verify._load_failures(run, ["L00"], [], [])
        self.assertTrue(any("stopped before first result" in e for e in errs), errs)
        self.assertTrue(any("L00: zero successful polls" in e for e in errs), errs)
        self.assertTrue(any("publish_at" in e for e in errs), errs)

        # Even with zero exceptions, missing publish_at or empty post-publish sample must fail.
        silent = verify._LoadRun(None, "ev", now, now, 0.0)
        silent.poll_counts["L00"] = 2
        self.assertIn("mid-run publish did not record publish_at", verify._load_failures(silent, ["L00"], [1.0], []))
        silent.publish_at = 10.0
        self.assertIn("no post-publish receipts recorded", verify._load_failures(silent, ["L00"], [], []))
        self.assertEqual(verify._load_failures(silent, ["L00"], [1.5], []), [])

    def test_publish_worker_exception_is_recorded(self):
        from datetime import datetime, timezone

        now = datetime(2026, 12, 21, tzinfo=timezone.utc)
        run = verify._LoadRun(None, "ev", now, now, 0.0)
        run.publish_mid_run()  # store=None raises inside worker thread helper
        self.assertTrue(any("publish worker failed:" in e for e in run.errors), run.errors)


if __name__ == "__main__":
    unittest.main()
