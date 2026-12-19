"""J7: docs/API.md is generated from web.ROUTES and must never drift from it."""
import importlib.util
import unittest
from pathlib import Path

from wrongdoor.web import ROUTES

ROOT = Path(__file__).resolve().parent.parent


def generator():
    spec = importlib.util.spec_from_file_location("gen_api_doc", ROOT / "tools" / "gen_api_doc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ApiDocTests(unittest.TestCase):
    def test_api_doc_in_sync(self):
        doc = (ROOT / "docs" / "API.md").read_text(encoding="utf-8")
        self.assertEqual(doc, generator().render(),
                         "docs/API.md is out of date: run python tools/gen_api_doc.py")
        for r in ROUTES:
            self.assertIn(f"| `{r.method}` | `{r.pattern}` | {r.auth} |", doc)


if __name__ == "__main__":
    unittest.main()
