"""C2/C3: python -m wrongdoor chaos kills the real server while clients work, and its checklist has teeth."""
import io
import subprocess
import sys
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import Mock

from wrongdoor import chaos

ROOT = Path(__file__).resolve().parents[1]


def _cli(*args):
    return subprocess.run([sys.executable, "-m", "wrongdoor", "chaos", *args], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", timeout=900)


class ChaosTests(unittest.TestCase):
    def test_chaos_retries_a_truncated_http_reply(self):
        run = object.__new__(chaos._Run)
        run.restart_if_dead = Mock(return_value=True)
        action = Mock(side_effect=[IncompleteRead(b'{"', 20), (200, {"ok": True})])

        self.assertEqual(run.safely(action), (200, {"ok": True}))
        run.restart_if_dead.assert_called_once_with()
        self.assertEqual(action.call_count, 2)

    def test_chaos_short_run_passes(self):
        out = io.StringIO()
        self.assertEqual(chaos.run(7, 12, out), 0, out.getvalue())
        text = out.getvalue()
        kills = int(text.split("kills: ")[1].split(";")[0])
        self.assertGreaterEqual(kills, 2, text)
        self.assertNotIn("FAIL", text)
        for line in ("saved exactly once", "closed only when the rule held", "never counted",
                     "a restart forgets every screen report", "closed at the end", "independent auditor passes"):
            self.assertIn(line, text)

    def test_chaos_rejects_bad_args(self):
        self.assertEqual(chaos.run(7, 0, io.StringIO()), 2)
        self.assertEqual(_cli("--duration", "-5").returncode, 2)

    def test_chaos_catches_a_planted_bug(self):
        done = _cli("--seed", "7", "--duration", "12", "--unsafe", "double-receipt")
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("FAIL  bad input from signs and volunteers is never counted", done.stdout)
        self.assertIn("CAUGHT", done.stdout)


if __name__ == "__main__":
    unittest.main()
