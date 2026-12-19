"""SOAK01 smoke: a 2-minute soak with restarts (opt-in: WRONGDOOR_FULL=1, it is too slow for the default suite)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(os.environ.get("WRONGDOOR_FULL") == "1", "optional: the soak smoke runs with WRONGDOOR_FULL=1")
class SoakSmoke(unittest.TestCase):
    def test_soak_smoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "evidence"
            done = subprocess.run(
                [sys.executable, "tools/soak.py", "--minutes", "2", "--doors", "3", "--change-every", "20",
                 "--restart-every", "45", "--out", str(out)], cwd=ROOT, capture_output=True, text=True, timeout=400)
            self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
            files = list(out.glob("soak-*.json"))
            self.assertEqual(len(files), 1, files)
            data = json.loads(files[0].read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(data["samples"]), 2)
            self.assertGreaterEqual(len(data["restarts"]), 2)
            self.assertEqual(data["lost_publications"], 0)
            self.assertTrue(all(s["invariants_ok"] for s in data["samples"]), data["samples"])
            self.assertEqual(sum(s["oracle_disagreements"] for s in data["samples"]), 0, data["samples"])
            self.assertTrue(data["actors"])
            self.assertTrue(all(a.startswith(("script:", "simulated-door:")) for a in data["actors"]), data["actors"])
            for key in ("commit", "dirty", "started_utc", "hours", "publications"):
                self.assertIn(key, data)


def _passing_report(**overrides):
    base = {
        "lost_publications": 0,
        "publications": 1,
        "volunteer_events": 2,
        "doors": 2,
        "doors_seen": ["S00", "S01"],
        "expected_restarts": 1,
        "restarts": [{"t": 5.0, "down_s": 0.4}],
        "state_reads": 4,
        "failed_state_reads": 0,
        "comparisons": 8,
        "failed_writes": 0,
        "planner_refusals": 0,
        "samples": [{
            "t": 10.0, "polls": 4, "errors": 0, "invariants_ok": True,
            "oracle_disagreements": 0, "state_reads": 2, "failed_state_reads": 0,
            "comparisons": 4, "doors_polled": ["S00", "S01"],
        }],
    }
    base.update(overrides)
    return base


class SoakValidationTests(unittest.TestCase):
    def test_server_exposes_healthy_and_kill(self):
        from tools.soak import Server

        self.assertTrue(callable(getattr(Server, "healthy", None)), "Server.healthy missing")
        self.assertTrue(callable(getattr(Server, "kill", None)), "Server.kill missing")

    def test_soak_passing_baseline_passes(self):
        from tools.soak import evaluate_soak

        self.assertEqual(evaluate_soak(_passing_report()), [])

    def test_soak_fails_on_one_error(self):
        from tools.soak import evaluate_soak

        report = _passing_report(samples=[{
            "t": 10.0, "polls": 4, "errors": 1, "invariants_ok": True,
            "oracle_disagreements": 0, "state_reads": 2, "failed_state_reads": 0,
            "comparisons": 4, "doors_polled": ["S00", "S01"],
        }])
        failures = evaluate_soak(report)
        self.assertTrue(any("error" in f.lower() for f in failures), failures)

    def test_soak_fails_on_zero_volunteer_activity(self):
        from tools.soak import evaluate_soak

        failures = evaluate_soak(_passing_report(volunteer_events=0))
        self.assertTrue(any("volunteer" in f.lower() for f in failures), failures)

    def test_soak_fails_on_empty_samples(self):
        from tools.soak import evaluate_soak

        failures = evaluate_soak(_passing_report(samples=[]))
        self.assertTrue(any("sample" in f.lower() for f in failures), failures)

    def test_soak_fails_on_zero_polls(self):
        from tools.soak import evaluate_soak

        report = _passing_report(samples=[{
            "t": 10.0, "polls": 0, "errors": 0, "invariants_ok": True,
            "oracle_disagreements": 0, "state_reads": 2, "failed_state_reads": 0,
            "comparisons": 4, "doors_polled": [],
        }])
        failures = evaluate_soak(report)
        self.assertTrue(any("poll" in f.lower() for f in failures), failures)

    def test_soak_fails_on_missing_door(self):
        from tools.soak import evaluate_soak

        failures = evaluate_soak(_passing_report(doors=2, doors_seen=["S00"]))
        self.assertTrue(any("door" in f.lower() for f in failures), failures)

    def test_soak_fails_on_skipped_restart(self):
        from tools.soak import evaluate_soak

        failures = evaluate_soak(_passing_report(expected_restarts=1, restarts=[]))
        self.assertTrue(any("restart" in f.lower() for f in failures), failures)

    def test_soak_fails_on_zero_comparisons(self):
        from tools.soak import evaluate_soak

        failures = evaluate_soak(_passing_report(comparisons=0))
        self.assertTrue(any("comparison" in f.lower() for f in failures), failures)

    def test_soak_fails_on_state_read_failure(self):
        from tools.soak import evaluate_soak

        failures = evaluate_soak(_passing_report(failed_state_reads=1))
        self.assertTrue(any("state" in f.lower() for f in failures), failures)

    def test_soak_fails_on_missing_invariants_flag(self):
        from tools.soak import evaluate_soak

        report = _passing_report(samples=[{
            "t": 10.0, "polls": 4, "errors": 0, "oracle_disagreements": 0,
            "state_reads": 2, "failed_state_reads": 0, "comparisons": 4, "doors_polled": ["S00", "S01"],
        }])
        failures = evaluate_soak(report)
        self.assertTrue(any("invariant" in f.lower() for f in failures), failures)

    def test_soak_server_cleanup_on_exception(self):
        from tools.soak import Server

        with tempfile.TemporaryDirectory() as tmp:
            srv = Server(Path(tmp) / "data")
            pid = srv.proc.pid
            try:
                with self.assertRaises(RuntimeError):
                    try:
                        self.assertTrue(srv.healthy())
                        raise RuntimeError("boom")
                    finally:
                        srv.kill()
            finally:
                if srv.proc.poll() is None:
                    srv.proc.kill()
                    srv.proc.wait(timeout=10)
            self.assertIsNotNone(srv.proc.poll(), f"child process {pid} still alive after exception")

    def test_deterministic_smoke_schedule_real_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "smoke"
            done = subprocess.run(
                [sys.executable, "tools/soak.py", "--smoke", "--doors", "3", "--out", str(out)],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
            self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
            files = list(out.glob("soak-smoke-*.json"))
            self.assertEqual(len(files), 1, list(out.iterdir()))
            data = json.loads(files[0].read_text(encoding="utf-8"))
            self.assertEqual(data["mode"], "smoke")
            self.assertGreaterEqual(data["publications"], 1)
            self.assertGreaterEqual(data["volunteer_events"], 2)
            self.assertGreaterEqual(len(data["restarts"]), 1)
            self.assertGreaterEqual(data["elapsed_s"], 0.1)
            self.assertGreater(data["comparisons"], 0)
            self.assertEqual(data["failed_state_reads"], 0)
            self.assertEqual(data["failed_writes"], 0)
            self.assertEqual(len(data["doors_seen"]), 3)
            self.assertEqual(data["lost_publications"], 0)
            self.assertTrue(all(s["invariants_ok"] for s in data["samples"]))

    def test_loadgen_reports_publish_to_counted(self):
        from wrongdoor.verify import run_verify

        report = run_verify(["load"], quick=True, load_seconds=5.0)
        sec = report.sections[0]
        d = sec.details
        for key in ("get_ms", "cycle_ms", "publish_to_counted_ms", "missed_polls", "counted_receipts"):
            self.assertIn(key, d, d)
        self.assertGreater(d["counted_receipts"], 0)
        self.assertIsNotNone(d["publish_to_counted_ms"]["p50"])


if __name__ == "__main__":
    unittest.main()
