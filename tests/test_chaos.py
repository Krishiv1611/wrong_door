"""C2/C3: python -m wrongdoor chaos kills the real server while clients work, and its checklist has teeth."""
import io
import subprocess
import sys
import tempfile
import unittest
from http.client import BadStatusLine, IncompleteRead
from pathlib import Path
from unittest.mock import Mock

from wrongdoor import chaos

ROOT = Path(__file__).resolve().parents[1]


def _cli(*args):
    return subprocess.run([sys.executable, "-m", "wrongdoor", "chaos", *args], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", timeout=900)


class ChaosTests(unittest.TestCase):
    def test_chaos_oracle_agrees(self):
        out = io.StringIO()
        self.assertEqual(chaos.run_many(7, 20, 1, out), 0, out.getvalue())
        self.assertRegex(out.getvalue(), r"Independent oracle: [1-9]\d* comparisons, 0 disagreements")
        self.assertRegex(out.getvalue(), r"1 runs, [1-9]\d* kills, 0 disagreements, 0 failed checks")

    def test_shrink_old_sheet_current(self):
        actions = [
            {"do": "report doors"}, {"do": "print sheet"}, {"do": "post old sheet"}, {"do": "kill"},
            {"do": "advance day"}, {"do": "report doors"}, {"do": "check stale paper"},
        ]
        reduced = chaos.shrink(7, "old-sheet-current", actions)
        self.assertLess(len(reduced), len(actions))
        self.assertIn({"do": "post old sheet"}, reduced)
        self.assertEqual(chaos.shrink(7, "old-sheet-current", reduced), reduced)

    def test_chaos_retries_a_truncated_http_reply(self):
        run = object.__new__(chaos._Run)
        run.restart_if_dead = Mock(return_value=True)
        action = Mock(side_effect=[IncompleteRead(b'{"', 20), (200, {"ok": True})])

        self.assertEqual(run.safely(action), (200, {"ok": True}))
        run.restart_if_dead.assert_called_once_with()
        self.assertEqual(action.call_count, 2)

    def test_chaos_retries_a_bad_status_line_http_reply(self):
        run = object.__new__(chaos._Run)
        run.restart_if_dead = Mock(return_value=True)
        action = Mock(side_effect=[BadStatusLine(""), (200, {"ok": True})])

        self.assertEqual(run.safely(action), (200, {"ok": True}))
        run.restart_if_dead.assert_called_once_with()
        self.assertEqual(action.call_count, 2)

    def test_chaos_reuses_preview_after_lost_publish_reply(self):
        import random

        run = object.__new__(chaos._Run)
        run.rng = random.Random(1)
        run.ev = "ev1"
        run.doors = {"UD2.120": {}}
        run.accepted = {}
        run.closed_slots = set()
        run.refusals = 0
        run.restart_if_dead = Mock(return_value=True)
        calls = []

        def fake_call(method, path, body=None, operator=False, headers=None):
            calls.append((method, path, body))
            if path.endswith("/preview"):
                return 200, {"id": "p-first", "outcome": {"kind": "plan_minimal"}}
            if len([c for c in calls if c[1].endswith("/publish")]) == 1:
                raise IncompleteRead(b'{"kind":"ok"', 10)  # committed on server, reply lost before kill
            return 200, {"kind": "duplicate", "revision": 29}

        run.call = fake_call
        run.publish_change()
        previews = [c for c in calls if c[1].endswith("/preview")]
        publishes = [c for c in calls if c[1].endswith("/publish")]
        self.assertEqual(len(previews), 1)
        self.assertEqual(len(publishes), 2)
        self.assertEqual(publishes[0][2]["preview_id"], "p-first")
        self.assertEqual(publishes[1][2]["preview_id"], "p-first")
        self.assertEqual(publishes[0][2]["idem_key"], publishes[1][2]["idem_key"])
        self.assertEqual(list(run.accepted.values()), [29])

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

    def test_chaos_reports_recovery_times(self):
        out = io.StringIO()
        self.assertEqual(chaos.run(7, 12, out), 0, out.getvalue())
        for interval in ("kill to healthy again", "kill to all doors reported", "kill to matching verdict"):
            self.assertRegex(out.getvalue(), rf"{interval}: min \d+\.\d\d s, median .*max")

    def test_restart_command_changes_pid_keeps_head(self):
        from tests.test_drills import Server, event_id, preview_r01

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            data = Path(tmp)
            server = Server(data, supervised=True)
            try:
                event = event_id(server)
                path = f"/api/events/{event}"
                preview = preview_r01(server, event)
                _, publish = server.call("POST", path + "/publish",
                                         {"preview_id": preview, "idem_key": "restart-cli"}, operator=True)
                self.assertEqual(publish["revision"], 2)
                done = subprocess.run(
                    [sys.executable, "-m", "wrongdoor", "restart", "--data-dir", str(data)],
                    cwd=ROOT, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertRegex(done.stdout, r"PID (\d+) -> (?!\1\b)\d+")
                self.assertEqual(server.call("GET", path + "/state", operator=True)[1]["head"], 2)
            finally:
                server.stop()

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
