"""Tests for tools/soak_evidence.py using a local copy of the soak smoke JSON (never D:\\wd-soak)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "soak_smoke_bf066b4.json"


class SoakEvidenceTests(unittest.TestCase):
    def _run_tool(self, src: Path, out_dir: Path, log_path: Path = None):
        cmd = [sys.executable, str(ROOT / "tools" / "soak_evidence.py"), str(src), "--out-dir", str(out_dir)]
        if log_path is not None:
            cmd += ["--log", str(log_path)]
        return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=15)

    def test_happy_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "ev"
            log_path = Path(tmp) / "soak.log"
            log_path.write_text("line 1\nline 2\n", encoding="utf-8")
            src = json.loads(FIXTURE.read_text(encoding="utf-8"))
            src["complete"] = True
            src_path = Path(tmp) / "soak-complete.json"
            src_path.write_text(json.dumps(src), encoding="utf-8")
            done = self._run_tool(src_path, out_dir, log_path)
            self.assertEqual(done.returncode, 0, done.stderr)
            out_file = out_dir / "soak_bf066b4.json"
            self.assertTrue(out_file.is_file(), out_file)
            got = json.loads(out_file.read_text(encoding="utf-8"))
            for key, val in src.items():
                self.assertEqual(got[key], val, f"source key altered: {key}")
            s = got["summary"]
            self.assertEqual(s["commit"], src["commit"])
            self.assertEqual(s["doors"], 3)
            self.assertEqual(s["changes"], 1)
            self.assertEqual(s["restarts"], 1)
            self.assertEqual(s["total_polls"], 9)
            self.assertEqual(s["errors"], 0)
            self.assertEqual(s["invariant_failures"], 0)
            self.assertEqual(s["oracle_disagreements"], 0)
            self.assertEqual(s["failed_state_reads"], 0)
            self.assertEqual(s["db_mb"], {"start": 0.152, "end": 0.152})
            self.assertEqual(s["p50_ms"]["worst"], 82.17)
            self.assertEqual(s["p95_ms"]["worst"], 93.86)
            self.assertEqual(s["log_lines"], 2)
            self.assertIs(s["passed"], True)
            md = done.stdout.strip()
            self.assertFalse(md.startswith("**"), md)
            self.assertIn("run at commit bf066b4", md)
            self.assertNotIn("later commits are covered by the test suite", md)
            self.assertIn("0.152", md)
            self.assertIn("1.68 s", md)

    def test_short_run_warns_first_in_bold(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = json.loads(FIXTURE.read_text(encoding="utf-8"))
            data["hours"] = 9.0
            data["elapsed_s"] = 3600.0
            src = Path(tmp) / "short.json"
            src.write_text(json.dumps(data), encoding="utf-8")
            out_dir = Path(tmp) / "ev"
            done = self._run_tool(src, out_dir)
            self.assertEqual(done.returncode, 0, done.stderr)
            got = json.loads((out_dir / "soak_bf066b4.json").read_text(encoding="utf-8"))
            self.assertEqual(got["summary"]["planned_hours"], 9.0)
            self.assertEqual(got["summary"]["achieved_hours"], 1.0)
            first_line = done.stdout.strip().splitlines()[0]
            self.assertTrue(first_line.startswith("**") and first_line.endswith("**"), first_line)
            self.assertIn("1.00", first_line)
            self.assertIn("9.00", first_line)

    def test_error_run_warns_first_in_bold(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = json.loads(FIXTURE.read_text(encoding="utf-8"))
            data["samples"][0]["errors"] = 1
            src = Path(tmp) / "err.json"
            src.write_text(json.dumps(data), encoding="utf-8")
            out_dir = Path(tmp) / "ev"
            done = self._run_tool(src, out_dir)
            self.assertEqual(done.returncode, 0, done.stderr)
            got = json.loads((out_dir / "soak_bf066b4.json").read_text(encoding="utf-8"))
            self.assertEqual(got["summary"]["errors"], 1)
            first_line = done.stdout.strip().splitlines()[0]
            self.assertTrue(first_line.startswith("**") and first_line.endswith("**"), first_line)
            self.assertIn("1 error", first_line)

    def test_incomplete_run_leads_with_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = json.loads(FIXTURE.read_text(encoding="utf-8"))
            data["complete"] = False
            data["hours"] = 9.0
            data["elapsed_s"] = 18000.0
            src = Path(tmp) / "incomplete.json"
            src.write_text(json.dumps(data), encoding="utf-8")
            out_dir = Path(tmp) / "ev"
            done = self._run_tool(src, out_dir)
            self.assertEqual(done.returncode, 0, done.stderr)
            first_line = done.stdout.strip().splitlines()[0]
            self.assertTrue(first_line.startswith("**") and first_line.endswith("**"), first_line)
            self.assertIn("incomplete: ran 5.00 h of 9.00 h", first_line)

    def test_legacy_and_negative_controls_fail_closed(self):
        from tools.soak_evidence import summarize

        legacy = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertIs(summarize(legacy)["passed"], False)
        sample = {"polls": 1, "comparisons": 1, "invariants_ok": True}
        base = {"samples": [sample], "doors": 1, "doors_seen": ["A"]}
        for label, data in (
            ("missing_complete_and_commit", base),
            ("explicit_false", dict(base, commit="abc1234", complete=True, passed=False,
                                    publications=1, volunteer_events=1)),
            ("zero_ops", dict(base, commit="abc1234", complete=True, publications=0, volunteer_events=0)),
        ):
            with self.subTest(case=label):
                res = summarize(data)
                self.assertIs(res["passed"], False, res)
                self.assertTrue(res["issues"], res)

    def test_incomplete_or_lost_work_warns_before_heading(self):
        from tools.soak_evidence import format_markdown, summarize

        for data in (
            {"complete": False, "samples": []},
            {"samples": [{"polls": 1}], "failed_writes": 1, "lost_publications": 1},
            {"dirty": True, "samples": [{"polls": 1, "invariants_ok": True}]},
            {"missed_samples": 2, "expected_restarts": 2, "restarts": [{"t": 1, "down_s": 0.2}],
             "samples": [{"polls": 1, "invariants_ok": True}]},
        ):
            with self.subTest(data=data):
                text = format_markdown(data, summarize(data), "isolated.json")
                self.assertTrue(text.startswith("**Soak issue"), text)

    def test_missing_invariant_is_unknown_and_fails(self):
        from tools.soak_evidence import format_markdown, summarize

        data = {"samples": [{"polls": 1}]}
        s = summarize(data)
        self.assertEqual(s["invariant_unknown"], 1)
        self.assertIs(s["passed"], False)
        text = format_markdown(data, s, "isolated.json")
        self.assertTrue(text.startswith("**Soak issue"), text)
        self.assertIn("unknown", text.lower())

    def test_complete_but_failed_keeps_flags_separate(self):
        from tools.soak_evidence import summarize

        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        data["complete"] = True
        data["failed_writes"] = 1
        s = summarize(data)
        self.assertIs(s["complete"], True)
        self.assertIs(s["passed"], False)


if __name__ == "__main__":
    unittest.main()
