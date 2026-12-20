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
            self.assertIn("DESIGN.md", names)
            self.assertIn("heldout/README.md", names)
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

    def test_release_zip_excludes_internal_planning(self):
        from tools.build_release import build_release

        prefix = "docs/" + "superpowers"
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "repo"
            (fake / "docs" / "superpowers" / "specs").mkdir(parents=True)
            (fake / "docs" / "superpowers" / "specs" / "plan.md").write_text("private", encoding="utf-8")
            (fake / "docs" / "CONTRACTS.md").write_text("public", encoding="utf-8")
            zpath = build_release(out_dir=Path(tmp) / "out", repo=fake, allow_dirty=True)
            with zipfile.ZipFile(zpath) as zf:
                names = set(zf.namelist())
            self.assertIn("docs/CONTRACTS.md", names)
            self.assertEqual([n for n in names if n.startswith(prefix + "/")], [])

    def test_unpacked_release_runs_without_git(self):
        from tools.build_release import build_release

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            zpath = build_release(out_dir=tmp_p / "dist", allow_dirty=True)
            unpacked = tmp_p / "app"
            with zipfile.ZipFile(zpath) as zf:
                zf.extractall(unpacked)
            import re
            readme = (unpacked / "README.md").read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", readme):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                self.assertTrue((unpacked / target).exists(), f"broken README link in release ZIP: {target}")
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

    def test_clean_clone_in_hostile_path(self):
        """A4 (Review Focus 4): extracting into a path with spaces and '#' runs the drill cleanly."""
        from tools.build_release import build_release

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_p = Path(tmp)
            zpath = build_release(out_dir=tmp_p / "dist", allow_dirty=True)
            unpacked = tmp_p / "judge dir #1"
            with zipfile.ZipFile(zpath) as zf:
                zf.extractall(unpacked)
            done = subprocess.run(
                [sys.executable, "-m", "wrongdoor", "drill"],
                cwd=unpacked, capture_output=True, text=True, timeout=180,
            )
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class PyzTests(unittest.TestCase):
    """Q4: one file to download and run; no repository, no install."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tools"))
        from build_release import build_pyz
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.pyz = build_pyz(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_pyz_runs_the_whole_drill(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as elsewhere:  # far from the repository
            proc = subprocess.run([sys.executable, str(self.pyz), "drill"], capture_output=True, text=True,
                                  cwd=elsewhere, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("step 8", proc.stdout)

    def test_pyz_serves_the_desk_and_its_files(self):
        import re
        import urllib.request
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as elsewhere:
            server = subprocess.Popen([sys.executable, str(self.pyz), "--port", "0", "--data-dir", elsewhere],
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=elsewhere)
            try:
                port = None
                for _ in range(200):
                    line = server.stdout.readline()
                    m = re.search(r"127\.0\.0\.1:(\d+)/desk", line)
                    if m:
                        port = m.group(1)
                        break
                self.assertIsNotNone(port, "the desk link was never printed")
                for path in ("/desk", "/static/styles.css", "/static/desk.js"):
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as r:
                        self.assertEqual(r.status, 200, path)
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
