"""E8: static GitHub Pages snapshot build verification."""
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class PagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / "_pages"
        try:
            from tools.build_pages import build_pages
        except ImportError:
            cls.built = None
            return
        cls.built = build_pages(out_dir=cls.out, allow_dirty=True, allow_missing_evidence=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _require_built(self):
        if self.built is None:
            self.fail("tools.build_pages is missing")

    def test_pages_build_is_complete(self):
        self._require_built()
        for rel in ("index.html", "demo/site/index.html", "demo/report.html", "history/index.html",
                    "replay.html", "replay/e17.json", "replay/trace.json", "static/sign-render.js",
                    "evidence/index.html", "build.json", ".nojekyll"):
            self.assertTrue((self.out / rel).exists(), f"missing {rel}")

    def test_every_href_resolves(self):
        self._require_built()
        for html in self.out.rglob("*.html"):
            text = html.read_text(encoding="utf-8")
            for m in re.finditer(r'(?:href|src)="([^"]+)"', text):
                target = m.group(1)
                if target.startswith(("http://", "https://", "mailto:", "#", "data:")):
                    continue
                target_path = target.split("#", 1)[0].split("?", 1)[0]
                if not target_path:
                    continue
                resolved = (html.parent / target_path).resolve()
                self.assertTrue(resolved.exists(), f"{html.relative_to(self.out)} -> {target}")

    def test_no_external_or_loopback_urls(self):
        self._require_built()
        allowed_prefixes = (
            "https://github.com/Krishiv1611/wrong_door",
            "https://krishiv1611.github.io/wrong_door",
        )
        for path in self.out.rglob("*"):
            if not path.is_file() or path.suffix not in (".html", ".css", ".js", ".json"):
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("http://127.", text, str(path))
            self.assertNotIn("localhost", text.lower(), str(path))
            for m in re.finditer(r"https?://[^\s\"'<>)]+", text):
                url = m.group(0)
                if not url.startswith(allowed_prefixes):
                    self.fail(f"disallowed external URL in {path.relative_to(self.out)}: {url}")

    def test_no_secrets_in_pages(self):
        self._require_built()
        secrets = self.built.get("secrets", [])
        self.assertTrue(secrets, "build_pages must return drill secrets for scanning")
        for path in self.out.rglob("*"):
            if not path.is_file() or path.suffix not in (".html", ".css", ".js", ".json"):
                continue
            text = path.read_text(encoding="utf-8")
            for sec in secrets:
                if sec and len(sec) >= 6:
                    self.assertNotIn(sec, text, f"secret leaked in {path.relative_to(self.out)}")

    def test_numbers_match_evidence(self):
        self._require_built()
        from tools.fill_claims import MARK, lookup, shown

        index_html = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn("Endurance", index_html)
        matches = list(MARK.finditer(index_html))
        self.assertGreater(len(matches), 0, "index.html must carry claim markers from evidence/*.json")
        for m in matches:
            self.assertEqual(m.group(4), shown(lookup(m.group(2), m.group(3))), m.group(0))

    def test_history_has_64_rows(self):
        self._require_built()
        text = (self.out / "history/index.html").read_text(encoding="utf-8")
        self.assertEqual(text.count('class="hist-row"'), 64)
        ids = re.findall(r'<tr class="hist-row" id="(t-[0-9a-f-]+)">', text)
        self.assertEqual(len(ids), 64)
        self.assertEqual(len(set(ids)), 64)
        self.assertEqual(len(re.findall(r"<td>[^<]*2025-02-0[12] \d{2}:\d{2}</td>", text)), 64)
        self.assertIn("shared track notice (Free Java)", text)
        self.assertIn("t-18cf17f5-b91d-5513-8ccd-58d9974bcbd0", ids)
        index_html = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="history/index.html#t-18cf17f5-b91d-5513-8ccd-58d9974bcbd0"', index_html)

    def test_replay_frames_match_drill(self):
        self._require_built()
        frames = json.loads((self.out / "replay/e17.json").read_text(encoding="utf-8"))
        self.assertEqual(len(frames), 8 * 4)
        b_step3 = next(f for f in frames if f["step"] == 3 and f["door"] == "UD2.218A")
        self.assertEqual(b_step3["published_rev"], 2)
        self.assertEqual(b_step3["reported_rev"], 1)
        self.assertEqual(b_step3["screen_kind"], "behind")
        # Both recovery orders and the [1, 3] vs [1, 2, 3] comparison pass the zero-import trace checker.
        from tools.check_trace import check_trace
        trace = json.loads((self.out / "replay/trace.json").read_text(encoding="utf-8"))
        code, lines = check_trace(trace)
        self.assertEqual(code, 0, lines)
        self.assertEqual(set(trace["branches"]), {"reconnect_first", "remove_first"})


if __name__ == "__main__":
    unittest.main()
