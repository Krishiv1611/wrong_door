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

        report = run_verify(["load"], quick=True, load_seconds=5.0)
        sec = report.sections[0]
        d = sec.details
        for key in ("get_ms", "cycle_ms", "publish_to_counted_ms", "missed_polls", "counted_receipts"):
            self.assertIn(key, d, d)
        self.assertGreater(d["counted_receipts"], 0)
        self.assertIsNotNone(d["publish_to_counted_ms"]["p50"])

    def _make_stub_runner(self, tmp: Path):
        from datetime import datetime, timedelta, timezone
        from unittest.mock import patch
        from tools.soak import SoakRunner

        class _FakeSrv:
            def __init__(self, data_dir, port=0):
                self.port = 12345
                self.proc = type("P", (), {"pid": 1})()

            def call(self, method, path, body=None):
                if path.endswith("/volunteer-link"):
                    return 200, {"url": "/volunteer#token=vtok"}
                if path.endswith("/invariants"):
                    return 200, {"errors": []}
                if path.endswith("/state"):
                    return 200, {"head": 1, "event_time": "2025-02-01T10:20:00+01:00",
                                 "doors": [{"door": "S00", "update": 1, "required_rev": 1, "reported_rev": 1,
                                            "screen": {"kind": "behind"}}]}
                return 200, {}

            def kill(self):
                pass

        data_dir = tmp / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / "wrongdoor.db").write_bytes(b"x" * 1024)
        day = datetime(2025, 2, 1, 9, 0, tzinfo=timezone(timedelta(hours=1)))
        with patch("tools.soak.Server", _FakeSrv):
            r = SoakRunner(data_dir, "ev1", {"S00": ("b0", "tok0")}, day, 1, 1, 60, "long", 1)
        r.started = datetime.now(timezone.utc)
        return r, _FakeSrv

    def test_checkpoint_written_after_first_sample_and_survives_kill(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out" / "soak.json"
            r, _ = self._make_stub_runner(Path(tmp))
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
            r, _ = self._make_stub_runner(Path(tmp))
            with patch.object(r.doors["S00"], "_call", side_effect=RuntimeError("card 503 token=SECRET123")), \
                 patch.object(r, "compare_state"):
                r.poll_round()
            # Trigger an oracle disagreement with recorded card metadata.
            r.seen_epoch = "ep-9"
            r.last_card_meta["S00"] = ("ep-9", 7, 1)
            with patch.object(r.oracle, "state", return_value="current"):
                r.compare_state()
            r.take_sample()
            sample = r.samples[-1]
            self.assertEqual(sample["errors"], 1)
            self.assertTrue(any("card 503 token=<redacted>" in m for m in sample["error_messages"]), sample)
            self.assertFalse(any("SECRET123" in m for m in sample["error_messages"]), sample)
            self.assertEqual(sample["oracle_disagreements"], 1)
            d = sample["disagreements"][0]
            self.assertEqual((d["door"], d["desk"], d["oracle"]), ("S00", "behind", "current"))
            self.assertEqual((d["epoch"], d["serve_seq"], d["door_rev"]), ("ep-9", 7, 1))

    def test_restart_logs_line(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            r, fake_srv = self._make_stub_runner(Path(tmp))
            buf = io.StringIO()
            with patch("tools.soak.Server", fake_srv), redirect_stdout(buf):
                r.do_restart()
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
            r, _ = self._make_stub_runner(Path(tmp))
            card = {"card": {}, "epoch": "e1", "serve_seq": 1, "door_rev": 1, "fingerprint": "fp",
                    "event_time": "2025-02-01T10:20:00+01:00"}
            late_reply = {"verdict": "late", "epoch": "e1", "door_rev": 1}
            with patch.object(r.doors["S00"], "_call", side_effect=[(200, card), (200, late_reply)]), \
                 patch.object(r, "compare_state"):
                r.poll_round()
            self.assertEqual(r.latencies, [], "rejected receipt must not contribute a latency sample")
            self.assertNotIn("S00", r.doors_seen)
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
            r, _ = self._make_stub_runner(Path(tmp))
            seen = []

            def fake_call(method, path, body=None):
                if path.endswith("/preview"):
                    c = body["closures"][0]
                    seen.append((c["room"], c["start"]))
                    return 200, {"id": f"pv{len(seen)}", "outcome": {"kind": "plan_minimal"}}
                if path.endswith("/publish"):
                    return 200, {"kind": "ok", "revision": len(seen) + 1}
                if path.endswith("/sheets"):
                    return 200, {"sheet_id": f"S-{len(seen)}", "url": "/print/ev1/s"}
                if path.startswith("/print/"):
                    return 200, b'<span class="sheet-code">ABCD</span>'
                return 200, {}

            with patch.object(r.server, "call", side_effect=fake_call):
                # 1 door x 7 slots (2..8): calling do_publish 8 times must never duplicate a slot.
                for _ in range(8):
                    r.do_publish(deterministic=False)
            self.assertEqual(len(seen), 7, seen)
            self.assertEqual(len(set(seen)), 7, seen)
            self.assertEqual(r.failed_writes, 0)
            # And a real HTTP 422 from /preview must keep its response body in error_messages.
            r.closed_slots.clear()
            with patch.object(r.server, "call", return_value=(422, {"error": "Bad closure test"})):
                r.do_publish(deterministic=True)
            self.assertEqual(r.failed_writes, 1)
            self.assertTrue(any("Bad closure test" in m for m in r.errors), r.errors)


if __name__ == "__main__":
    unittest.main()
