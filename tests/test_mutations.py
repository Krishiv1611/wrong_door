"""P2.3: break one safety rule at a time on purpose; the named guard tests must notice every time.

Each sabotage (tools/sabotage_catalogue.py) rewrites one line of the real function (or one setting), runs the
guard tests in-process, and passes only if at least one guard fails. A sabotage that no test notices would mean
the rule is not really tested. Every guard set also passes on the unbroken code (checked first).
"""
import unittest

from tools.sabotage_catalogue import CATALOGUE, SABOTAGES, apply
from wrongdoor import views


def run_guards(names):
    views._MEMO.clear()  # door-update memo must not carry results across a sabotage
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = unittest.TestResult()
    suite.run(result)
    views._MEMO.clear()
    return result


class SabotageTests(unittest.TestCase):
    def test_every_sabotage_is_caught(self):
        for slug, name, _make, guards in SABOTAGES:
            with self.subTest(sabotage=name):
                clean = run_guards(guards)
                self.assertTrue(clean.wasSuccessful() and clean.testsRun > 0,
                                f"guards for {name!r} must pass on the real code: {clean.failures + clean.errors}")
                with apply(slug):
                    broken = run_guards(guards)
                self.assertFalse(broken.wasSuccessful(), f"no guard noticed the sabotage {name!r}")

    def test_sabotage_list_covers_the_safety_rules(self):
        self.assertGreaterEqual(len(SABOTAGES), 12)
        self.assertEqual(len(CATALOGUE), len(SABOTAGES))  # every slug is unique

    def test_wrongdoor_package_has_no_unsafe_switch(self):
        """Only tools/sabotage_catalogue.py can plant a bug; nothing shipped in wrongdoor/ names one."""
        from pathlib import Path
        pkg = Path(__file__).resolve().parents[1] / "wrongdoor"
        import ast
        for path in pkg.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [f"{node.module or ''}.{a.name}" for a in node.names]
                else:
                    continue
                banned = ("unittest.mock", "tools.sabotage_catalogue", "sabotage_catalogue")
                for name in names:  # verify.py may run unittest suites; nothing may use mock or the catalogue
                    self.assertFalse(name.startswith(banned), f"{path.name} imports {name}")


if __name__ == "__main__":
    unittest.main()
