"""E4: every README command parses, every relative link resolves, and every result row names a real test and file."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class AIRecordTests(unittest.TestCase):
    def test_ai_md_has_no_pending_lines_and_names_reviewers_truthfully(self):
        record = (ROOT / "docs" / "AI.md").read_text(encoding="utf-8")
        self.assertNotRegex(record.lower(), r"\bpending\b")
        self.assertIn("| AI author | Human verification |", record)
        rows = [line.split(" | ") for line in record.splitlines() if line.startswith("| 20")]
        self.assertGreaterEqual(len(rows), 4)
        for row in rows:
            self.assertTrue(row[-2].strip(), row)
            self.assertRegex(row[-1], r"owner|No human review recorded")
        self.assertTrue((ROOT / "docs" / "WALKTHROUGH.md").is_file())
        self.assertIn("docs/WALKTHROUGH.md", (ROOT / "README.md").read_text(encoding="utf-8"))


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
        hero = text.index('src="docs/img/hero.svg"')
        self.assertLess(hero, text.index("\n## "))
        self.assertLess(hero, text.index("Code Olympics Winter 2026"))
        self.assertTrue((ROOT / "docs" / "img" / "hero.svg").is_file())

    def test_hero_has_dark_variant(self):
        """H8/T4: README and Pages offer light and dark heroes drawn from the same trace."""
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("<picture>", readme)
        self.assertIn('media="(prefers-color-scheme: dark)"', readme)
        self.assertIn('srcset="docs/img/hero-dark.svg"', readme)
        self.assertIn('src="docs/img/hero.svg"', readme)
        light = (ROOT / "docs" / "img" / "hero.svg").read_text(encoding="utf-8")
        dark = (ROOT / "docs" / "img" / "hero-dark.svg").read_text(encoding="utf-8")
        self.assertNotEqual(light, dark)
        for token in ("UD2.218A", "S-UD2.218A-2-01", "A naive status board", "Wrong Door"):
            self.assertIn(token, light)
            self.assertIn(token, dark)
        landing = (ROOT / "pages_src" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<picture>", landing)
        self.assertIn('srcset="img/hero-dark.svg"', landing)


class FirstScreenTests(unittest.TestCase):
    def test_readme_commands_are_extractable(self):
        """P2: CI runs exactly these commands from a fresh checkout on three OSes."""
        from tools.readme_commands import commands
        cmds = commands()
        for want in ("python -m wrongdoor", "python -m wrongdoor judge", "python -m wrongdoor drill"):
            self.assertIn(want, cmds)
        self.assertFalse(any(c.startswith(("git clone", "cd ")) for c in cmds), cmds)

    def test_cli_exit_codes_documented(self):
        """D5: the exit-code table's rows match what the commands really return for a missing input."""
        import subprocess
        import sys
        import tempfile
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for cmd in ("python -m wrongdoor judge", "python -m wrongdoor chaos", "python -m wrongdoor drill",
                    "python tools/audit_db.py", "python tools/check_trace.py", "python tools/check_plan.py"):
            self.assertIn(f"| `{cmd}", text)
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "nope.json")
            for tool in ("audit_db.py", "check_trace.py", "check_plan.py"):
                done = subprocess.run([sys.executable, str(ROOT / "tools" / tool), missing], capture_output=True)
                self.assertEqual(done.returncode, 2, tool)
        bad = subprocess.run([sys.executable, "-m", "wrongdoor", "chaos", "--duration", "0"], cwd=ROOT,
                             capture_output=True)
        self.assertEqual(bad.returncode, 2)

    def test_first_line_after_title_is_a_question(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
        first = next(ln for ln in text[1:] if ln.strip())
        self.assertTrue(first.startswith("> **") and first.rstrip().endswith("?**"), first)

    def test_first_screen_has_judge_and_chaos(self):
        head = "\n".join((ROOT / "README.md").read_text(encoding="utf-8").splitlines()[:15])
        self.assertIn("python -m wrongdoor judge", head)
        self.assertIn("python -m wrongdoor chaos", head)

    def test_swift_example_matches_history(self):
        """The README's real example equals the archived FOSDEM 2025 schedules (30 Jan and final)."""
        from datetime import date
        from wrongdoor import history
        jan, final = history.load_history()
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        found = history.ticket_candidates([jan, final], "K.4.401", date(2025, 2, 1), "15:10", "Swift")
        self.assertEqual(len(found), 2)
        for s in found:
            before = jan.snapshot.sessions[s.guid].start.strftime("%H:%M")
            after = final.snapshot.sessions[s.guid].start.strftime("%H:%M")
            self.assertIn(s.title, text)
            if before != after:
                self.assertIn(f"*{s.title}* moved from {before} to {after}", text)
            else:
                self.fail(f"{s.title} did not move")

    def test_first_screen_links(self):
        """R1: lines 1-15 lead with Try it in your browser, the moment link, and python -m wrongdoor."""
        lines = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()[:15]
        head = "\n".join(lines)
        self.assertIn("Try it in your browser", head)
        self.assertIn("https://krishiv1611.github.io/wrong_door/live/", head)
        self.assertIn("Take the old sheet down", head)
        self.assertIn("https://krishiv1611.github.io/wrong_door/live/?moment=old-sheet-up", head)
        self.assertIn("python -m wrongdoor", head)

    @unittest.skip("optional: no video yet")
    def test_first_screen_video_link(self):
        """R1/H1: add the video URL to README lines 1-15 once H1 exists."""
        head = "\n".join((ROOT / "README.md").read_text(encoding="utf-8").splitlines()[:15])
        self.assertRegex(head, r"https?://\S*(youtube|youtu\.be|vimeo|loom)")

    def test_live_link_points_at_live(self):
        """R1: the 'Try it in your browser' link points at /wrong_door/live/."""
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        m = re.search(r"\[Try it in your browser\]\(([^)]+)\)", text)
        self.assertIsNotNone(m, "missing 'Try it in your browser' link")
        self.assertTrue(m.group(1).endswith("/wrong_door/live/"), m.group(1))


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
