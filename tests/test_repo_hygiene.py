"""A8: what a public clone contains. Nothing private, no secrets, no build output, no rival material."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_PREFIXES = ("Wrong Door Plan/", ".superpowers/", ".ruff_cache/", "dist/", "_pages/", "wrongdoor-data/",
                    "docs/superpowers/")
SECRET = re.compile(r"(ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
RIVALS = ("false-friends", "False Friends", "RosterDelta", "dagproof", "competetiors")
TEAM_SIZE = re.compile(r"team of (four|4|three|3|two|2)|four-person|[0-9]-person team", re.I)
TEAM_WORDS = re.compile(r"\bteam(s|mate|mates|'s)?\b", re.I)  # a solo project: no team wording anywhere


def tracked():
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.splitlines() if out.returncode == 0 else None


@unittest.skipIf(tracked() is None, "optional: needs a git checkout")
class RepoHygieneTests(unittest.TestCase):
    def test_no_private_or_built_paths_tracked(self):
        bad = [f for f in tracked() if f.startswith(PRIVATE_PREFIXES) or f.endswith((".db", ".db-wal", ".db-shm"))
               or "__pycache__/" in f]
        self.assertEqual(bad, [])

    def test_no_large_files(self):
        big = [f for f in tracked() if (ROOT / f).is_file() and (ROOT / f).stat().st_size > 5 * 2**20]
        self.assertEqual(big, [])

    def test_no_secrets_or_rival_material(self):
        hits = []
        for f in tracked():
            path = ROOT / f
            if not path.is_file() or path.suffix in (".png", ".gz", ".zip", ".pyz"):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if SECRET.search(text):
                hits.append(f"secret-like string in {f}")
            if f != "tests/test_repo_hygiene.py" and any(r in text for r in RIVALS):
                hits.append(f"rival material in {f}")
        self.assertEqual(hits, [])

    def test_gitignore_covers_local_folders(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in ("/.superpowers/", "/.ruff_cache/", "/Wrong Door Plan/", "/docs/superpowers/",
                      "__pycache__/", "/dist/", "/_pages/"):
            self.assertIn(entry, ignore)

    def test_no_links_to_private_planning(self):
        needle = "docs/" + "superpowers"
        hits = []
        for f in tracked():
            if f in ("tests/test_repo_hygiene.py", ".gitignore"):
                continue
            path = ROOT / f
            if not path.is_file() or path.suffix in (".png", ".gz", ".zip", ".pyz"):
                continue
            if needle in path.read_text(encoding="utf-8", errors="replace"):
                hits.append(f)
        self.assertEqual(hits, [])

    def test_no_team_size_claim(self):
        hits = []
        for f in tracked():
            if f == "tests/test_repo_hygiene.py":
                continue
            path = ROOT / f
            if not path.is_file() or path.suffix in (".png", ".gz", ".zip", ".pyz"):
                continue
            if TEAM_SIZE.search(path.read_text(encoding="utf-8", errors="replace")):
                hits.append(f)
        self.assertEqual(hits, [])

    def test_solo_project_has_no_team_wording(self):
        files = tracked()
        if files is None:
            self.skipTest("not a git checkout")
        hits = []
        for f in files:
            path = ROOT / f
            if path.suffix in {".md", ".html", ".py", ".js", ".txt"} and path.is_file() \
                    and path.name != "test_repo_hygiene.py":
                text = path.read_text(encoding="utf-8", errors="replace")
                hits += [f"{f}: {m.group(0)}" for m in TEAM_WORDS.finditer(text)]
        self.assertEqual(hits, [])

    def test_no_html_injection_sinks_in_static_js(self):
        sinks = [f.name for f in (ROOT / "wrongdoor" / "static").glob("*.js")
                 if re.search(r"\.(innerHTML|outerHTML)\s*=|document\.write\(", f.read_text(encoding="utf-8"))]
        self.assertEqual(sinks, [])


if __name__ == "__main__":
    unittest.main()
