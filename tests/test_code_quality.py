"""Q2: code a reader can hold in their head. Module purpose stated, files and functions short, stdlib only."""
import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "wrongdoor"
MAX_FILE_LINES = 600
MAX_FUNCTION_LINES = 70


def modules():
    return sorted(PACKAGE.rglob("*.py"))


class CodeQualityTests(unittest.TestCase):
    def test_desk_modules_have_one_job(self):
        static = PACKAGE / "static"
        modules = {"desk.js": 150, "desk-api.js": 400, "desk-incident.js": 400,
                   "desk-sheets.js": 400, "desk-tools.js": 400, "desk-plan.js": 400}
        for name, limit in modules.items():
            with self.subTest(module=name):
                lines = (static / name).read_text("utf-8").splitlines()
                self.assertTrue(lines[0].startswith("// "))
                self.assertLessEqual(len(lines), limit)

    def test_new_files_stay_under_550_lines(self):
        # Grandfather the modules already over the cap at ff178c9, without growing them.
        legacy = {
            "wrongdoor/delivery.py": 571,
            "wrongdoor/publish.py": 585,
            "wrongdoor/static/desk.js": 1490,
            "tools/soak.py": 713,
        }
        long = []
        for folder in (PACKAGE, ROOT / "tools", ROOT / "pages_src"):
            for path in folder.rglob("*"):
                if path.suffix not in (".py", ".js") or "pyodide" in path.parts:
                    continue
                name = path.relative_to(ROOT).as_posix()
                length = len(path.read_text("utf-8").splitlines())
                if length > legacy.get(name, 550):
                    long.append((name, length))
        self.assertEqual(long, [])

    def test_no_unused_functions(self):
        roots = (PACKAGE, ROOT / "tools", ROOT / "tests", ROOT / "pages_src")
        trees = {path: ast.parse(path.read_text("utf-8")) for folder in roots for path in folder.rglob("*.py")
                 if "pyodide" not in path.parts}
        names = set()
        for tree in trees.values():
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    names.add(node.id)
                elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                    names.add(node.attr)
        unused = [
            f"{path.relative_to(ROOT)}:{node.name}"
            for path, tree in trees.items() if path.is_relative_to(PACKAGE) or path.is_relative_to(ROOT / "tools")
            for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name not in names and node.name != "__getattr__"
        ]
        self.assertEqual(unused, [])

    def test_test_doubles_are_inventoried(self):
        """B4: every patch/MagicMock in tests/ is counted in docs/TESTING.md with its reason."""
        import re
        pat = re.compile(r"(?<![\w.])(?:mock\.)?patch(?:\.object)?\(|\bMagicMock\(")
        doc = (ROOT / "docs" / "TESTING.md").read_text(encoding="utf-8")
        listed = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\| `(tests/[^`]+)` \| (\d+) \|", doc, re.M)}
        found = {}
        for path in sorted((ROOT / "tests").rglob("*.py")):
            if path.name == "test_code_quality.py":  # this file only names the pattern
                continue
            n = len(pat.findall(path.read_text(encoding="utf-8")))
            if n:
                found[path.relative_to(ROOT).as_posix()] = n
        self.assertEqual(found, listed, "update docs/TESTING.md's test-double table")

    def test_every_module_says_what_it_is_for(self):
        missing = [str(f.relative_to(ROOT)) for f in modules()
                   if not ast.get_docstring(ast.parse(f.read_text("utf-8")))]
        self.assertEqual(missing, [])

    def test_files_stay_readable(self):
        big = [(str(f.relative_to(ROOT)), n) for f in modules()
               if (n := len(f.read_text("utf-8").splitlines())) > MAX_FILE_LINES]
        self.assertEqual(big, [], f"files over {MAX_FILE_LINES} lines")

    def test_functions_stay_short(self):
        long = []
        for f in modules():
            for node in ast.walk(ast.parse(f.read_text("utf-8"))):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    size = node.end_lineno - node.lineno + 1
                    if size > MAX_FUNCTION_LINES:
                        long.append(f"{f.relative_to(ROOT)}:{node.name} ({size} lines)")
        self.assertEqual(long, [], f"functions over {MAX_FUNCTION_LINES} lines")

    def test_runtime_uses_only_the_standard_library(self):
        outside = set()
        for f in modules():
            for node in ast.walk(ast.parse(f.read_text("utf-8"))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                    [node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else [])
                for name in names:
                    top = name.split(".")[0]
                    if top not in sys.stdlib_module_names and top not in ("wrongdoor", "__future__"):
                        outside.add(f"{f.relative_to(ROOT)}: {name}")
        self.assertEqual(sorted(outside), [])

    def test_browser_code_never_writes_html_from_strings(self):
        bad = [f.name for f in (PACKAGE / "static").glob("*.js")
               if re.search(r"\.(innerHTML|outerHTML)\s*=|document\.write\(", f.read_text("utf-8"))]
        self.assertEqual(bad, [])

    def test_every_script_opens_with_its_purpose(self):
        bad = [f.name for f in (PACKAGE / "static").glob("*.js")
               if not f.read_text("utf-8").lstrip().startswith(("//", "/*"))]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
