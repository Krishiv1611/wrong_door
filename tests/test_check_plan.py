"""P2.2: tools/check_plan.py re-checks published plans with its own code: validity, and minimality up to 3 moves."""
import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.scenarios import A, B, C, D, GO, ICEBERG, SPEGEL, close, scenario
from tests.helpers import t
from wrongdoor.repair import Move
from wrongdoor.sweep import plans_document

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "check_plan.py"
R01 = [Move(GO, A, B), Move(SPEGEL, B, C), Move(ICEBERG, C, D)]


def run_checker(doc):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / "plans.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), str(path)],
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
    return proc.returncode, proc.stdout + proc.stderr


def one_case(go, moves, kind="plan_minimal"):
    return plans_document({"sample": scenario({GO: go})}, [
        {"schedule": "sample", "closure": close(A), "now": t("10:20"), "kind": kind, "moves": moves}])


class CheckPlanTests(unittest.TestCase):
    def test_the_proven_plan_is_reproved(self):
        code, out = run_checker(one_case(340, R01))
        self.assertEqual(code, 0, out)
        self.assertIn("valid 1/1", out)
        self.assertIn("minimality re-proved 1/1", out)

    def test_checker_rejects_seeded_invalid_plan(self):
        code, out = run_checker(one_case(340, [Move(GO, A, C)]))
        self.assertEqual(code, 1, out)
        self.assertIn("INVALID", out)

    def test_checker_finds_a_smaller_plan_when_one_exists(self):
        code, out = run_checker(one_case(293, R01))  # at 293 seats two moves suffice
        self.assertEqual(code, 1, out)
        self.assertIn("a plan with 2 moves exists", out)

    def test_overlap_with_a_non_adjacent_talk_is_caught(self):
        from dataclasses import replace

        from wrongdoor.model import Session
        base = scenario({GO: 340})
        long_talk = Session("long", "Long workshop", C, t("09:00"), t("12:00"), demand=10, demand_kind="given")
        short = Session("short", "Short talk", C, t("09:00"), t("09:20"), demand=10, demand_kind="given")
        sessions = dict(base.sessions)
        sessions.pop(ICEBERG)
        sessions.update({"long": long_talk, "short": short})
        s = replace(base, sessions=sessions)
        doc = plans_document({"x": s}, [{"closure": close(A), "now": t("08:00"), "kind": "plan_unproven",
                                         "moves": [Move(GO, A, C)]}])
        code, out = run_checker(doc)
        self.assertEqual(code, 1, out)
        self.assertIn("overlap in UB5.132", out)

    def test_sweep_plans_all_reproved(self):
        from wrongdoor.fixtures import load_sample
        from wrongdoor.sweep import run_sweep
        sample, _ = load_sample()
        res = run_sweep(sample, sample.sessions[GO].start.date(), reps=1, collect_plans=True)
        code, out = run_checker(plans_document({"sample": sample}, res.plans))
        self.assertEqual(code, 0, out)

    def test_checker_imports_nothing_from_wrongdoor(self):
        tree = ast.parse(TOOL.read_text(encoding="utf-8"))
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertTrue(names <= set(sys.stdlib_module_names) | {"__future__"}, names)


if __name__ == "__main__":
    unittest.main()
