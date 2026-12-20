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
            done = self._run_tool(FIXTURE, out_dir, log_path)
            self.assertEqual(done.returncode, 0, done.stderr)
            out_file = out_dir / "soak_bf066b4.json"
            self.assertTrue(out_file.is_file(), out_file)
            src = json.loads(FIXTURE.read_text(encoding="utf-8"))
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
            md = done.stdout.strip()
            self.assertFalse(md.startswith("**"), md)
            self.assertIn("run at commit bf066b4; later commits are covered by the test suite, not by this soak", md)
            self.assertIn("0.152", md)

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


if __name__ == "__main__":
    unittest.main()
