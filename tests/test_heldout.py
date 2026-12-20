"""P2.4: the runner for held-out incident cases that a non-author writes from CONTRACTS.md and seals by hash."""
import shutil
import tempfile
import unittest
from pathlib import Path

from wrongdoor import heldout

EXAMPLE = Path(__file__).resolve().parent / "data" / "heldout_example"


def sealed_folder(tmp):
    folder = Path(tmp) / "heldout"
    shutil.copytree(EXAMPLE, folder / "cases")
    lines = []
    for f in sorted((folder / "cases").glob("*.json")):
        digest = heldout.seal_hash(f)
        lines.append(f"{digest}  cases/{f.name}  example  2026-12-19")
    (folder / "SEALED.md").write_text("# Sealed\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return folder


class HeldoutTests(unittest.TestCase):
    def test_example_case_passes(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            report = heldout.run_folder(sealed_folder(tmp))
        self.assertEqual([(r.name, r.passed) for r in report.results], [("r01-paper-matters.json", True)],
                         [r.failures for r in report.results])

    def test_line_endings_do_not_break_a_seal(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folder = sealed_folder(tmp)
            case = folder / "cases" / "r01-paper-matters.json"
            data = case.read_bytes().replace(b"\r\n", b"\n")
            case.write_bytes(data.replace(b"\n", b"\r\n"))  # as checked out on Windows
            self.assertTrue(heldout.run_folder(folder).results[0].passed)

    def test_hash_mismatch_refused(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folder = sealed_folder(tmp)
            case = folder / "cases" / "r01-paper-matters.json"
            case.write_text(case.read_text(encoding="utf-8").replace("10:20", "10:21"), encoding="utf-8")
            report = heldout.run_folder(folder)
        self.assertFalse(report.results[0].passed)
        self.assertIn("does not match its sealed hash", report.results[0].failures[0])

    def test_unsealed_case_refused(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folder = sealed_folder(tmp)
            shutil.copy(folder / "cases" / "r01-paper-matters.json", folder / "cases" / "late-addition.json")
            report = heldout.run_folder(folder)
        late = next(r for r in report.results if r.name == "late-addition.json")
        self.assertIn("not in SEALED.md", late.failures[0])

    def test_case_format_errors_named(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folder = sealed_folder(tmp)
            bad = folder / "cases" / "bad.json"
            bad.write_text('{"title": "x", "author": "y", "schedule": "sample", "now": "2025-02-01T10:20:00+01:00",'
                           ' "steps": [{"do": "teleport"}]}', encoding="utf-8")
            digest = heldout.seal_hash(bad)
            with open(folder / "SEALED.md", "a", encoding="utf-8") as f:
                f.write(f"{digest}  cases/bad.json  example  2026-12-19\n")
            report = heldout.run_folder(folder)
        bad_result = next(r for r in report.results if r.name == "bad.json")
        self.assertIn("step 1: unknown action 'teleport'", bad_result.failures[0])

    def test_a_wrong_expectation_fails_with_the_step_named(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folder = sealed_folder(tmp)
            case = folder / "cases" / "r01-paper-matters.json"
            case.write_text(case.read_text(encoding="utf-8").replace('"moves": 3', '"moves": 2'), encoding="utf-8")
            digest = heldout.seal_hash(case)
            (folder / "SEALED.md").write_text(f"{digest}  cases/r01-paper-matters.json  example  2026-12-19\n",
                                              encoding="utf-8")
            report = heldout.run_folder(folder)
        self.assertFalse(report.results[0].passed)
        self.assertIn("step 2", report.results[0].failures[0])
        self.assertIn("moves", report.results[0].failures[0])


if __name__ == "__main__":
    unittest.main()
