"""E5: release ZIP contents and git-free unpacked verification."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from wrongdoor.verify import GitState

ROOT = Path(__file__).resolve().parent.parent


class ReleaseCheckTests(unittest.TestCase):
    def test_recording_uses_a_clean_full_sha_pages_manifest(self):
        from tools.release_check import release_site

        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "wrong_door"
            site.mkdir()
            manifest = site / "build.json"
            commit = "f" * 40
            for revision, dirty, live in ((commit[:10], False, True), (commit, True, True), (commit, False, False)):
                with self.subTest(revision=revision, dirty=dirty, live=live):
                    data = {"commit": revision, "dirty": dirty, "live": live}
                    manifest.write_text(json.dumps(data), encoding="utf-8")
                    with self.assertRaisesRegex(SystemExit, "clean live build"):
                        release_site(str(site.parent), commit)
            manifest.write_text(json.dumps({"commit": commit, "dirty": False, "live": True}), encoding="utf-8")
            self.assertEqual(release_site(str(site.parent), commit)["commit"], commit)

    def test_frozen_parent_accepts_generated_changes_only(self):
        from tests.test_verify import git
        from tools.release_check import frozen_parent, git_state

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "-q")
            git(root, "config", "user.name", "Test")
            git(root, "config", "user.email", "test@example.invalid")
            readme = root / "README.md"
            code = root / "app.py"
            readme.write_text("Unit checks: <!-- claim:unit#counts.passed -->3<!-- /claim -->\n", encoding="utf-8")
            code.write_text("VERSION = 1\n", encoding="utf-8")
            git(root, "add", ".")
            git(root, "commit", "-qm", "freeze")
            parent = git_state(root).commit
            readme.write_text("Unit checks: <!-- claim:unit#counts.passed -->4<!-- /claim -->\n", encoding="utf-8")
            git(root, "add", "README.md")
            git(root, "commit", "-qm", "evidence")
            self.assertEqual(frozen_parent(root, git_state(root).commit), parent)
            code.write_text("VERSION = 2\n", encoding="utf-8")
            git(root, "add", "app.py")
            git(root, "commit", "-qm", "changed code")
            self.assertEqual(frozen_parent(root, git_state(root).commit), "")

    def test_release_check_fails_on_each_condition(self):
        from tools import release_check

        commit = "1" * 40
        old = "2" * 40
        states = [GitState(commit, False)]
        failing = set()

        def run_check(root, command):
            return int(tuple(command) in failing), ""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "evidence").mkdir()
            (root / "docs").mkdir()
            (root / "docs" / "LIMITS.md").write_text(
                "\n".join(f"- **{name}:** described" for name in release_check.LIMITS), encoding="utf-8",
            )
            record = root / "docs" / "AI.md"
            record.write_text("Human checks recorded.\n", encoding="utf-8")
            evidence_doc = root / "docs" / "EVIDENCE.md"
            evidence_doc.write_text("# Evidence\n", encoding="utf-8")
            report = root / "evidence" / "unit.json"

            def write_report(name, sha, **changes):
                stamped = {"commit": sha, "dirty": False}
                entry = {**stamped, "ok": True, "git_before": stamped, "git_after": stamped,
                         "tree_changed_during_run": False}
                entry.update(changes)
                (root / "evidence" / name).write_text(json.dumps(entry), encoding="utf-8")

            def write_evidence(sha, **changes):
                write_report("unit.json", sha, **changes)

            for name in release_check.MANDATORY_EVIDENCE:
                write_report(name, commit)
            out = root / "runs.json"
            suites = {name: {"command": list(command), "exit": 0, "output": "Ran 3 tests in 1s\n\nOK\n"}
                      for name, command in release_check.SUITES.items()}

            def write_runs():
                out.write_text(json.dumps({"commit": commit, "suites": suites}), encoding="utf-8")

            write_runs()
            with patch.object(release_check, "git_state", side_effect=lambda root: states[0]), \
                    patch.object(release_check, "run_check", side_effect=run_check):
                self.assertEqual(release_check.failures(root, out), [])
                for name, command in release_check.COMMANDS.items():
                    with self.subTest(condition=name):
                        failing.add(command)
                        self.assertEqual(release_check.failures(root, out), [name])
                        failing.clear()
                for name, suite in suites.items():
                    with self.subTest(condition=name):
                        suite["output"] = "Ran 3 tests in 1s\n\nOK (skipped=3)\n"
                        write_runs()
                        self.assertEqual(release_check.failures(root, out), [name])
                        suite["output"] = "Ran 3 tests in 1s\n\nOK\n"
                        write_runs()
                with self.subTest(condition="clean checkout"):
                    states[0] = GitState(commit, True)
                    self.assertEqual(release_check.failures(root, out), ["clean checkout"])
                    states[0] = GitState(commit, False)
                with self.subTest(condition="evidence commit"):
                    write_evidence(old)
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    evidence_doc.write_text(
                        f"## Historical machine evidence\n\n| `evidence/unit.json` | `{old}` |\n",
                        encoding="utf-8",
                    )
                    self.assertEqual(release_check.failures(root, out), [])
                with self.subTest(condition="evidence changed during run"):
                    write_evidence(commit, tree_changed_during_run=True)
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    write_evidence(commit, git_after={"commit": old, "dirty": False})
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    write_evidence(commit)
                with self.subTest(condition="AI-use record"):
                    record.write_text("Human review pending.\n", encoding="utf-8")
                    self.assertEqual(release_check.failures(root, out), ["AI-use record"])
                    record.write_text("Human checks recorded.\n", encoding="utf-8")
                with self.subTest(condition="Phase F limits"):
                    (root / "docs" / "LIMITS.md").write_text("# Limits\n", encoding="utf-8")
                    self.assertEqual(release_check.failures(root, out), ["Phase F limits"])
                    (root / "docs" / "LIMITS.md").write_text(
                        "\n".join(f"- **{name}:** described" for name in release_check.LIMITS), encoding="utf-8",
                    )
                with self.subTest(condition="missing mandatory report"):
                    backup = report.read_text(encoding="utf-8")
                    report.unlink()
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    report.write_text(backup, encoding="utf-8")
                with self.subTest(condition="failed current report"):
                    write_evidence(commit, ok=False)
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    write_evidence(commit)
                with self.subTest(condition="dirty current report"):
                    write_evidence(commit, dirty=True)
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    write_evidence(commit)
                with self.subTest(condition="history archive"):
                    import hashlib

                    hist = root / "evidence" / "history"
                    hist.mkdir()
                    raw = json.dumps({"commit": old, "dirty": True, "passed": False}).encode("utf-8")
                    archived = hist / "soak_old.json"
                    archived.write_bytes(raw)
                    digest = hashlib.sha256(raw).hexdigest()
                    index = hist / "INDEX.json"
                    index.write_text(json.dumps({
                        "schema": 1,
                        "entries": [{"file": "soak_old.json", "commit": old, "sha256": digest, "status": "failed"}],
                    }), encoding="utf-8")
                    # Real failed historical archive beside clean complete candidate passes.
                    self.assertEqual(release_check.failures(root, out), [])
                    # Altered archive file fails.
                    archived.write_bytes(raw + b" ")
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    archived.write_bytes(raw)
                    # Unindexed file in archive fails.
                    extra = hist / "extra.json"
                    extra.write_text("{}", encoding="utf-8")
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    extra.unlink()
                    # Archive entry cannot satisfy a missing mandatory report.
                    saved_unit = report.read_bytes()
                    report.unlink()
                    self.assertEqual(release_check.failures(root, out), ["evidence provenance"])
                    report.write_bytes(saved_unit)


class ReleaseTests(unittest.TestCase):
    def test_release_final_refuses_pending_signoffs(self):
        from tools.build_release import build_release

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            out = Path(tmp) / "dist"
            (repo / "docs").mkdir(parents=True)
            ai = repo / "docs" / "AI.md"
            ai.write_text("Owner check pending.\n", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "AI-use record"):
                build_release(out_dir=out, repo=repo, allow_dirty=True, final=True)
            self.assertFalse(out.exists())
            ai.write_text("No human review recorded.\n", encoding="utf-8")
            self.assertTrue(build_release(out_dir=out, repo=repo, allow_dirty=True, final=True).is_file())

    def test_release_zip_contents(self):
        from tools.build_release import build_release

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            zpath = build_release(out_dir=out_dir, allow_dirty=True)
            self.assertTrue(zpath.exists())
            with zipfile.ZipFile(zpath) as zf:
                names = set(zf.namelist())
                self.assertIn("LICENSE", names)
                self.assertTrue(zf.read("LICENSE").startswith(b"MIT License\n"))
            self.assertIn("VERSION", names)
            self.assertIn("README.md", names)
            self.assertIn("DESIGN.md", names)
            self.assertIn("heldout/README.md", names)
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

    def test_every_markdown_link_in_release_resolves(self):
        """A6: every relative markdown link and #heading fragment in the release ZIP resolves."""
        import re
        from urllib.parse import unquote
        from tools.build_release import build_release

        def strip_fences(text: str) -> str:
            out, in_fence = [], False
            for line in text.splitlines():
                if line.lstrip().startswith(("```", "~~~")):
                    in_fence = not in_fence
                    continue
                if not in_fence:
                    out.append(line)
            return "\n".join(out)

        def headings(md_path: Path) -> set[str]:
            slugs: set[str] = set()
            seen: dict[str, int] = {}
            for line in strip_fences(md_path.read_text(encoding="utf-8")).splitlines():
                m = re.match(r"^#{1,6}\s+(.*?)\s*#*$", line)
                if not m:
                    continue
                raw = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m.group(1))
                raw = re.sub(r"`([^`]+)`", r"\1", raw).strip().lower()
                slug = "".join(ch for ch in raw if ch.isalnum() or ch in (" ", "-", "_"))
                slug = slug.replace(" ", "-")
                n = seen.get(slug, 0)
                seen[slug] = n + 1
                slugs.add(slug if n == 0 else f"{slug}-{n}")
            return slugs

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_p = Path(tmp)
            zpath = build_release(out_dir=tmp_p / "dist", allow_dirty=True)
            unpacked = tmp_p / "app"
            with zipfile.ZipFile(zpath) as zf:
                zf.extractall(unpacked)
            broken = []
            for md in sorted(unpacked.rglob("*.md")):
                text = strip_fences(md.read_text(encoding="utf-8"))
                for target in re.findall(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text):
                    if target.startswith(("http://", "https://", "mailto:")):
                        continue
                    rel_part, _, frag = target.partition("#")
                    dest = (md.parent / unquote(rel_part)).resolve() if rel_part else md.resolve()
                    try:
                        dest.relative_to(unpacked.resolve())
                    except ValueError:
                        broken.append(f"{md.relative_to(unpacked)} -> {target} (escapes release)")
                        continue
                    if not dest.exists():
                        broken.append(f"{md.relative_to(unpacked)} -> {target} (missing)")
                        continue
                    if frag and dest.is_file() and dest.suffix.lower() == ".md":
                        frag_l = unquote(frag).lower()
                        if frag_l not in headings(dest):
                            broken.append(f"{md.relative_to(unpacked)} -> {target} (missing heading #{frag})")
            self.assertEqual(broken, [], "\n".join(broken))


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

    def test_pyz_includes_the_mit_licence(self):
        with zipfile.ZipFile(self.pyz) as archive:
            self.assertEqual(archive.read("LICENSE"), (ROOT / "LICENSE").read_bytes())

    def test_pyz_runs_the_whole_drill(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as elsewhere:  # far from the repository
            proc = subprocess.run([sys.executable, str(self.pyz), "drill"], capture_output=True, text=True,
                                  cwd=elsewhere, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("step 8", proc.stdout)

    def test_pyz_explains_missing_full_checks(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as elsewhere:
            for args in (("judge",), ("chaos", "--seed", "7", "--duration", "5")):
                with self.subTest(args=args):
                    proc = subprocess.run([sys.executable, str(self.pyz), *args], capture_output=True, text=True,
                                          cwd=elsewhere, timeout=30)
                    self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                    self.assertIn("release ZIP", proc.stderr)
                    self.assertIn("checkout", proc.stderr)

    def test_pyz_runs_benchmark_verify(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as elsewhere:
            proc = subprocess.run([sys.executable, str(self.pyz), "verify", "--sections", "benchmark"],
                                  capture_output=True, text=True, cwd=elsewhere, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("64", proc.stdout)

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
