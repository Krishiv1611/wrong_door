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
                # The file exists, or verify --record will write it (a section it runs by default).
                from wrongdoor.verify import DEFAULT_SECTIONS
                stem = Path(ev_m.group(1)).stem
                self.assertTrue((ROOT / ev_m.group(1)).exists() or stem in DEFAULT_SECTIONS, ev_m.group(1))
                self.assertRegex(line, r"tests\.test_[a-z0-9_]+|verify --full --record", line)


class CitedTestsExistTests(unittest.TestCase):
    def test_every_cited_test_exists(self):
        """A README row that names a test must name one that exists (module, class and method)."""
        import importlib
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        cited = sorted(set(re.findall(r"`(tests\.[A-Za-z0-9_.]+)`", text)))
        self.assertGreater(len(cited), 10)
        for name in cited:
            parts = name.split(".")
            for cut in range(len(parts), 1, -1):
                try:
                    obj = importlib.import_module(".".join(parts[:cut]))
                except ImportError:
                    continue
                for attr in parts[cut:]:
                    self.assertTrue(hasattr(obj, attr), f"README cites {name}, which does not exist")
                    obj = getattr(obj, attr)
                break
            else:
                self.fail(f"README cites {name}, which cannot be imported")


class MediaTests(unittest.TestCase):
    def test_readme_images_come_from_the_media_tool(self):
        """Every screenshot the README shows is one tools/make_media.py regenerates from the real app."""
        import ast
        tool = ast.parse((ROOT / "tools" / "make_media.py").read_text(encoding="utf-8"))
        outputs = next(ast.literal_eval(n.value) for n in tool.body
                       if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "OUTPUTS")
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for image in re.findall(r"!\[[^\]]*\]\((docs/img/[^)]+)\)", text):
            if image == "docs/img/hero.svg":  # drawn from the replay trace by tools/make_hero.py
                continue
            self.assertIn(image, outputs)
            self.assertTrue((ROOT / image).exists(), image)


class HeroTests(unittest.TestCase):
    def test_readme_first_screen_is_the_moment(self):
        """The hero image comes right after the title, before any other text or heading."""
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        hero = text.index("](docs/img/hero.svg)")
        self.assertLess(hero, text.index("\n## "))
        self.assertLess(hero, text.index("Code Olympics Winter 2026"))
        self.assertTrue((ROOT / "docs" / "img" / "hero.svg").is_file())


class DesignDocTests(unittest.TestCase):
    def test_design_core_counts_are_current(self):
        """R3: the reading table's line counts stay within 10% of the files, and its tests exist."""
        text = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| \[`([^`]+)`\]\([^)]+\) \| (\d+) \| [^|]+ \| `([^`]+)::(\w+)` \|$", text, re.M)
        self.assertEqual(len(rows), 7, rows)
        for path, stated, test_file, test_name in rows:
            actual = len((ROOT / path).read_text(encoding="utf-8").splitlines())
            self.assertLessEqual(abs(actual - int(stated)), max(5, actual // 10), f"{path}: {stated} vs {actual}")
            self.assertIn(f"def {test_name}(", (ROOT / test_file).read_text(encoding="utf-8"), test_name)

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
