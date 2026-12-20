"""C1: python -m wrongdoor judge runs eleven fresh checks, fast, and fails loudly when a rule is broken."""
import io
import subprocess
import sys
import time
import unittest
from pathlib import Path

from wrongdoor import judge

ROOT = Path(__file__).resolve().parents[1]


def _cli(*args):
    return subprocess.run([sys.executable, "-m", "wrongdoor", "judge", *args], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", timeout=600)


class JudgeTests(unittest.TestCase):
    def test_judge_passes_and_is_fast(self):
        started = time.monotonic()
        done = _cli()
        took = time.monotonic() - started
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = [ln for ln in done.stdout.splitlines() if ln.startswith(("PASS", "FAIL", "SKIP"))]
        self.assertEqual(len(lines), len(judge.CHECKS))
        self.assertTrue(all(ln.startswith("PASS") for ln in lines), done.stdout)
        self.assertIn("RESULT: ok", done.stdout)
        self.assertLess(took, 120, f"judge took {took:.0f} s")

    def test_judge_catches_a_planted_bug(self):
        done = _cli("--unsafe", "newest-only")
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("FAIL  old tickets", done.stdout)
        self.assertIn("CAUGHT", done.stdout)

    def test_judge_rejects_an_unknown_bug(self):
        self.assertEqual(_cli("--unsafe", "no-such-bug").returncode, 2)

    def test_a_failing_check_fails_the_run_and_a_skip_does_not(self):
        out = io.StringIO()
        rc = judge.run(out, [("always fails", lambda: (False, "forced")), ("skipped", lambda: (None, "why"))])
        self.assertEqual(rc, 1)
        self.assertIn("FAIL  always fails", out.getvalue())
        self.assertIn("SKIP  skipped", out.getvalue())
        out = io.StringIO()
        self.assertEqual(judge.run(out, [("skipped", lambda: (None, "why"))]), 0)
        self.assertIn("(0/0, 1 skipped)", out.getvalue())

    def test_a_crashing_check_is_a_failure_with_its_error(self):
        out = io.StringIO()

        def boom():
            raise ValueError("broken input")

        self.assertEqual(judge.run(out, [("crashes", boom)]), 1)
        self.assertIn("ValueError: broken input", out.getvalue())


if __name__ == "__main__":
    unittest.main()
