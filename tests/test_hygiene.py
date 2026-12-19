"""HY01: the product imports only the standard library (spec K1)."""
import ast
import sys
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent / "wrongdoor"


def top_level_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


class HygieneTests(unittest.TestCase):
    def test_stdlib_only_imports(self):
        files = sorted(PKG.rglob("*.py"))
        self.assertTrue(files, "no product modules found")
        allowed = set(sys.stdlib_module_names) | {"wrongdoor"}
        bad = {
            f"{f.relative_to(PKG.parent)}: {name}"
            for f in files
            for name in top_level_imports(f)
            if name not in allowed
        }
        self.assertEqual(bad, set())

    def test_every_test_module_has_a_home(self):
        from wrongdoor import verify

        tests_dir = PKG.parent / "tests"
        on_disk = {f"tests.{p.stem}" for p in tests_dir.glob("test_*.py")}
        in_sections = {m.rsplit(".", 1)[0] if m.count(".") > 1 else m
                       for mods in verify.SECTION_TESTS.values() for m in mods}
        # Also include helper modules invoked inside verify sections (e.g. tests.oracle, tests.sequences).
        separate = set(verify.SEPARATE)
        missing = sorted(on_disk - in_sections - separate)
        self.assertEqual(missing, [], f"test modules not in SECTION_TESTS or SEPARATE: {missing}")


if __name__ == "__main__":
    unittest.main()
