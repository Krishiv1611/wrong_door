"""E5: release ZIP contents and git-free unpacked verification."""
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ReleaseTests(unittest.TestCase):
    def test_release_zip_contents(self):
        from tools.build_release import build_release

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            zpath = build_release(out_dir=out_dir, allow_dirty=True)
            self.assertTrue(zpath.exists())
            with zipfile.ZipFile(zpath) as zf:
                names = set(zf.namelist())
            self.assertIn("VERSION", names)
            self.assertIn("README.md", names)
            if (ROOT / "LICENSE").exists():
                self.assertIn("LICENSE", names)
            self.assertIn("run.bat", names)
            self.assertIn("run.sh", names)
            self.assertTrue(any(n.startswith("wrongdoor/static/") for n in names))
            self.assertTrue(any(n.startswith("wrongdoor/templates/") for n in names))
            self.assertTrue(any(n.startswith("tests/") for n in names))
            self.assertTrue(any(n.startswith("docs/") for n in names))
            self.assertTrue(any(n.startswith("evidence/") for n in names))
            self.assertTrue(any(n.startswith("tools/") for n in names))
            for n in names:
                self.assertFalse(n.startswith(".git/"), n)
                self.assertFalse(n.startswith(".superpowers/"), n)
                self.assertFalse(n.startswith("Wrong Door Plan/"), n)
                self.assertFalse(n.startswith("wrongdoor-data/"), n)
                self.assertFalse("__pycache__" in n, n)
                self.assertFalse(n.endswith(".db"), n)
                self.assertFalse(n.endswith(".pyc"), n)

    def test_unpacked_release_runs_without_git(self):
        from tools.build_release import build_release

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            zpath = build_release(out_dir=tmp_p / "dist", allow_dirty=True)
            unpacked = tmp_p / "app"
            with zipfile.ZipFile(zpath) as zf:
                zf.extractall(unpacked)
            env = dict(os.environ)
            # Strip git from PATH so verify cannot find git.
            env["PATH"] = str(Path(sys.executable).parent)
            done = subprocess.run(
                [sys.executable, "-m", "wrongdoor", "verify", "--sections", "wording,api_doc"],
                cwd=unpacked, env=env, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("RESULT: ok", done.stdout)
            self.assertIn("commit unknown", done.stdout)


if __name__ == "__main__":
    unittest.main()
