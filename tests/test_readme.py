"""E4: every README command parses, every relative link resolves, and every result row names a real test and file."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ReadmeTests(unittest.TestCase):
    def test_readme_commands_and_links(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        # Every relative markdown link and image resolves inside the repo.
        for match in re.finditer(r"!?\[[^\]]*\]\(([^)#]+)(?:#[^)]*)?\)", text):
            target = match.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            self.assertTrue((ROOT / target).exists(), f"broken README link: {target}")
        # Every python -m wrongdoor subcommand shown in fenced blocks responds to --help.
        blocks = re.findall(r"```(?:[a-z]*)\n(.*?)```", text, re.S)
        checked = set()
        for block in blocks:
            for line in block.splitlines():
                line = line.split("#", 1)[0].strip()
                if not line.startswith("python -m wrongdoor"):
                    continue
                parts = line.split()
                sub = parts[3] if len(parts) > 3 and not parts[3].startswith("-") else None
                cmd = [sys.executable, "-m", "wrongdoor"] + ([sub] if sub else []) + ["--help"]
                key = tuple(cmd)
                if key in checked:
                    continue
                checked.add(key)
                done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=15)
                self.assertEqual(done.returncode, 0, f"{cmd} failed: {done.stderr}")
        self.assertIn((sys.executable, "-m", "wrongdoor", "drill", "--help"), checked)
        # Every results table row referencing evidence/*.json exists and names a test module/identifier.
        for line in text.splitlines():
            if "`evidence/" in line and line.startswith("|"):
                ev_m = re.search(r"`(evidence/[a-z0-9_]+\.json)`", line)
                self.assertIsNotNone(ev_m, line)
                self.assertTrue((ROOT / ev_m.group(1)).exists(), ev_m.group(1))
                self.assertRegex(line, r"tests\.test_[a-z0-9_]+|verify --full --record", line)


class DesignDocTests(unittest.TestCase):
    def test_design_links_resolve(self):
        import re
        root = Path(__file__).resolve().parents[1]
        text = (root / "DESIGN.md").read_text(encoding="utf-8")
        missing = [link for link in re.findall(r"\]\(([^)#]+)\)", text) if not (root / link).exists()]
        self.assertEqual(missing, [])
        for module in re.findall(r"`(\w+)\.py`", text):
            if module not in ("audit_db", "check_plan"):
                self.assertTrue(list((root / "wrongdoor").rglob(f"{module}.py")), module)


if __name__ == "__main__":
    unittest.main()
