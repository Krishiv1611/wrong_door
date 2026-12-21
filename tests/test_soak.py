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
    def test_rss_is_measured_here(self):
        """Q8: server memory is measured on this OS (Linux, Windows or macOS), not left null."""
        import os
        from tools.soak import rss_mb
        value = rss_mb(os.getpid())
        self.assertIsNotNone(value)
        self.assertGreater(value, 1.0)

    def test_memory_trend_is_a_number_not_a_verdict(self):
        from tools.soak_evidence import memory_trend
        samples = [{"t": 60.0 * i, "rss_mb": 30.0 + i * 0.5} for i in range(10)]
        trend = memory_trend(samples)
        self.assertEqual((trend["first_mb"], trend["last_mb"], trend["max_mb"]), (30.0, 34.5, 34.5))
        self.assertAlmostEqual(trend["slope_mb_per_hour"], 30.0, places=1)
        self.assertIsNone(memory_trend([{"t": 1, "rss_mb": None}]))

    def test_soak_output_inside_the_checkout_is_not_dirt(self):
        """A run with --out inside the clone must not mark the soaked code as changed."""
        import shutil
        from tools.soak import ROOT as SOAK_ROOT, tree_dirty_except
        base = tree_dirty_except(None, None)
        out = Path(tempfile.mkdtemp(prefix="soak-test-out-", dir=SOAK_ROOT))
        try:
            (out / "soak-x.json").write_text("{}", encoding="utf-8")
            self.assertTrue(tree_dirty_except(None, None))      # git does see the new folder
            self.assertEqual(tree_dirty_except(out, None), base)  # but not as a change to the code
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_threshold_crossed_during_the_state_read_is_not_a_disagreement(self):
        """The two 6-hour-soak disagreements: a paused door aged past 8 s (or 30 s) inside the 0.2 s state read."""
        from tools.soak import judge_screen

        class Ages:  # the real oracle's rule for a door whose last counted card was issued at t=0
            def state(self, door, mono):
                return "no_contact" if mono > 30 else "quiet" if mono > 8 else "current"

        oracle = Ages()
        self.assertEqual(judge_screen("current", oracle, "S18", 8.0, 8.174), "boundary")   # desk read at 8.0 s
        self.assertEqual(judge_screen("quiet", oracle, "S01", 29.9, 30.07), "boundary")    # desk read at 29.9 s
        self.assertEqual(judge_screen("quiet", oracle, "S01", 12.0, 12.2), "agree")
        self.assertEqual(judge_screen("current", oracle, "S01", 12.0, 12.2), "disagree")   # a real mismatch stays one
        self.assertEqual(judge_screen("behind", oracle, "S01", 8.0, 8.174), "disagree")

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

    def test_restart_schedule_half_open_boundaries(self):
        from tools.soak import restart_schedule

        for dur, want in ((11, 0), (12, 0), (13, 1), (24, 1), (25, 2)):
            with self.subTest(duration=dur):
                self.assertEqual(len(restart_schedule(dur, 12)), want)
        self.assertEqual(len(restart_schedule(21600, 3600)), 5)
        self.assertEqual(restart_schedule(24, 0), ())
        for bad in (0, -5, float("inf"), float("nan")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    restart_schedule(bad, 12)
        done = subprocess.run([sys.executable, "tools/soak.py", "--minutes", "0"],
                              cwd=ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(done.returncode, 2)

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

        # 8 s gives 50 concurrent doors on slower Windows CI enough room after the mid-run publish commit.
        report = run_verify(["load"], quick=True, load_seconds=8.0)
        sec = report.sections[0]
        d = sec.details
        self.assertEqual(sec.failed, 0, sec.first_failure)
        for key in ("get_ms", "cycle_ms", "publish_to_counted_ms", "missed_polls", "counted_receipts"):
            self.assertIn(key, d, d)
        self.assertGreater(d["counted_receipts"], 0)
        self.assertIsNotNone(d["publish_to_counted_ms"]["p50"])

    def _make_real_runner(self, tmp: Path):
        """A SoakRunner on a real server process and a real event (B2: no fake server)."""
        from datetime import datetime, timezone
        from tools.soak import SoakRunner, build_event

        own = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # removed only after the server is killed
        self.addCleanup(own.cleanup)
        data_dir = Path(own.name) / "data"
        ev, bindings, day = build_event(data_dir, 1)
        r = SoakRunner(data_dir, ev, bindings, day, 1, 1, 60, "long", 1)
        r.started = datetime.now(timezone.utc)
        self.addCleanup(lambda: r.server.kill())  # resolve the current server after restarts, then remove the folder
        return r

    def test_checkpoint_written_after_first_sample_and_survives_kill(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out" / "soak.json"
            r = self._make_real_runner(Path(tmp))
            r.set_checkpoint(out, 3600.0)
            r.take_sample()
            self.assertTrue(out.is_file(), "checkpoint missing after first sample")
            self.assertFalse(out.with_suffix(".json.tmp").exists(), "temp file left behind")
            cp = json.loads(out.read_text(encoding="utf-8"))
            self.assertIs(cp["complete"], False)
            self.assertTrue(cp["stopped_at"])
            self.assertEqual(len(cp["samples"]), 1)
            # Simulate kill before final write: existing checkpoint remains valid and incomplete.
            r.take_sample()
            cp2 = json.loads(out.read_text(encoding="utf-8"))
            self.assertIs(cp2["complete"], False)
            self.assertEqual(len(cp2["samples"]), 2)

    def test_error_messages_and_disagreements_recorded(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            r = self._make_real_runner(Path(tmp))
            door = sorted(r.doors)[0]
            # Fault injection: the door's own request fails once (the server stays real).
            with patch.object(r.doors[door], "_call", side_effect=RuntimeError("card 503 token=SECRET123")), \
                 patch.object(r, "compare_state"):
                r.poll_round()
            # Fault injection: the oracle is forced to disagree with the real desk state.
            r.seen_epoch = "ep-9"
            r.last_card_meta[door] = ("ep-9", 7, 1)
            real_kind = next(d["screen"]["kind"] for d in r.server.call("GET", f"/api/events/{r.ev}/state")[1]["doors"]
                             if d["door"] == door)
            forced = "current" if real_kind != "current" else "behind"
            with patch.object(r.oracle, "state", return_value=forced):
                r.compare_state()
            r.take_sample()
            sample = r.samples[-1]
            self.assertEqual(sample["errors"], 1)
            self.assertTrue(any("card 503 token=<redacted>" in m for m in sample["error_messages"]), sample)
            self.assertFalse(any("SECRET123" in m for m in sample["error_messages"]), sample)
            self.assertEqual(sample["oracle_disagreements"], 1)
            d = sample["disagreements"][0]
            self.assertEqual((d["door"], d["desk"], d["oracle"]), (door, real_kind, forced))
            self.assertEqual((d["epoch"], d["serve_seq"], d["door_rev"]), ("ep-9", 7, 1))

    def test_restart_logs_line(self):
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            r = self._make_real_runner(Path(tmp))
            pid_before = r.server.proc.pid
            buf = io.StringIO()
            with redirect_stdout(buf):
                r.do_restart()
            self.assertNotEqual(r.server.proc.pid, pid_before)  # a real process was killed and restarted
            out = buf.getvalue()
            self.assertIn("[soak] restart t=", out)
            self.assertIn("down_s=", out)
            self.assertIn("epoch=", out)

    def test_late_receipt_is_not_delivery(self):
        from unittest.mock import patch
        from wrongdoor.loadgen import HeadlessDoor

        d = HeadlessDoor("http://127.0.0.1:1", "exercise", "B", "t", "b")
        card = dict(epoch="e", serve_seq=1, door_rev=3, fingerprint="example")
        with patch.object(d, "_call", side_effect=[(200, card), (200, {"verdict": "late"})]):
            with self.assertRaises(RuntimeError):
                d.poll_cycle()
        self.assertIsNone(d.last_door_rev)

    def test_receipt_verdict_matrix(self):
        from unittest.mock import patch
        from wrongdoor.loadgen import HeadlessDoor, receipt_verdict

        card = dict(epoch="e1", serve_seq=2, door_rev=3, fingerprint="fp")
        # Accepted only when HTTP 200, matching epoch/door_rev, and verdict == "counted".
        self.assertEqual(receipt_verdict(200, {"verdict": "counted", "epoch": "e1", "door_rev": 3}, card), "counted")
        self.assertEqual(
            receipt_verdict(200, {"verdict": "duplicate", "epoch": "e1", "door_rev": 3}, card), "duplicate"
        )
        for status, body in (
            (204, None),
            (500, {"verdict": "counted", "epoch": "e1", "door_rev": 3}),
            (200, "not-a-dict"),
            (200, {"verdict": "", "epoch": "e1", "door_rev": 3}),
            (200, {"verdict": "counted", "epoch": "other", "door_rev": 3}),
            (200, {"verdict": "counted", "epoch": "e1", "door_rev": 2}),
        ):
            with self.subTest(status=status, body=body):
                with self.assertRaises(RuntimeError):
                    receipt_verdict(status, body, card)
        # Non-counted valid verdicts must NOT advance last_door_rev on HeadlessDoor.
        for bad_verdict in ("duplicate", "late", "rejected:epoch"):
            with self.subTest(verdict=bad_verdict):
                d = HeadlessDoor("http://127.0.0.1:1", "ex", "B", "t", "b")
                reply = {"verdict": bad_verdict, "epoch": "e1", "door_rev": 3}
                with patch.object(d, "_call", side_effect=[(200, card), (200, reply)]):
                    with self.assertRaises(RuntimeError):
                        d.poll_cycle()
                self.assertIsNone(d.last_door_rev)

    def test_soak_records_verdict_prediction_mismatch_without_latency_sample(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            r = self._make_real_runner(Path(tmp))
            door = sorted(r.doors)[0]
            card = {"card": {}, "epoch": "e1", "serve_seq": 1, "door_rev": 1, "fingerprint": "fp",
                    "event_time": "2025-02-01T10:20:00+01:00"}
            late_reply = {"verdict": "late", "epoch": "e1", "door_rev": 1}
            with patch.object(r.doors[door], "_call", side_effect=[(200, card), (200, late_reply)]), \
                 patch.object(r, "compare_state"):
                r.poll_round()
            self.assertEqual(r.latencies, [], "rejected receipt must not contribute a latency sample")
            self.assertNotIn(door, r.doors_seen)
            self.assertEqual(r.disagreements_sample, 1)
            d = r.disagreements_list[0]
            self.assertEqual((d["kind"], d["predicted"], d["observed"], d["verdict"]),
                             ("verdict_mismatch", True, False, "late"))
            self.assertTrue(any("late" in m for m in r.errors), r.errors)

    def test_sign_js_checks_receipt_verdict_contract(self):
        js = (ROOT / "wrongdoor" / "static" / "sign.js").read_text(encoding="utf-8")
        self.assertNotIn('ackState = "counted";\n      } else if', js)
        self.assertIn("unconfirmed:204", js)
        self.assertIn("ackBody.epoch !== body.epoch", js)

    def test_do_publish_never_recloses_same_slot_and_logs_422_body(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            r = self._make_real_runner(Path(tmp))
            with patch.object(r.server, "call", wraps=r.server.call) as spy:
                # 1 door x 7 slots (2..8): calling do_publish 8 times must never preview a slot twice.
                for _ in range(8):
                    r.do_publish(deterministic=False)
            seen = [(c.args[2]["closures"][0]["room"], c.args[2]["closures"][0]["start"])
                    for c in spy.call_args_list if c.args[1].endswith("/preview")]
            self.assertEqual(len(seen), len(set(seen)), seen)
            self.assertEqual(r.failed_writes, 0, r.errors)
            # The real server refuses a second closure of a slot it already closed (HTTP 422), and the
            # runner keeps the server's own words in error_messages.
            r.closed_slots.clear()
            r.do_publish(deterministic=True)
            r.do_publish(deterministic=True)
            self.assertGreaterEqual(r.failed_writes, 1, r.errors)
            self.assertTrue(any("422" in m and "losure" in m for m in r.errors), r.errors)


if __name__ == "__main__":
    unittest.main()
