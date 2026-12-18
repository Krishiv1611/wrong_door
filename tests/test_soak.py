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


if __name__ == "__main__":
    unittest.main()
