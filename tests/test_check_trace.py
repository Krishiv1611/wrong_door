"""V3 S5A: tools/check_trace.py checks sanitized replay traces without importing wrongdoor/."""
import ast
import copy
import io
import unittest
from pathlib import Path

from tools.check_trace import check_trace
from wrongdoor import drillscript

ROOT = Path(__file__).resolve().parents[1]


class CheckTraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = drillscript.run_trace_pair(io.StringIO(), commit="test")

    def test_checker_imports_nothing_from_wrongdoor(self):
        tree = ast.parse((ROOT / "tools" / "check_trace.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("wrongdoor"), alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertFalse((node.module or "").startswith("wrongdoor"), node.module)

    def test_both_orders_recorded_and_pass_checker(self):
        self.assertEqual(set(self.trace["branches"]), {"reconnect_first", "remove_first"})
        code, lines = check_trace(self.trace)
        self.assertEqual(code, 0, lines)
        cmp = self.trace["comparison"]
        end_guids = {r["guid"] for r in cmp["endpoints_only"]["redirects"]}
        full_guids = {r["guid"] for r in cmp["full_history"]["redirects"]}
        self.assertNotIn(drillscript.GO, end_guids)
        self.assertIn(drillscript.GO, full_guids)
        self.assertIn(drillscript.SPEGEL, end_guids)
        self.assertIn(drillscript.SPEGEL, full_guids)

    def test_deleted_removal_fails(self):
        bad = copy.deepcopy(self.trace)
        obs = bad["branches"]["reconnect_first"]["observations"]
        bad["branches"]["reconnect_first"]["observations"] = [
            e for e in obs if not (e["kind"] == "sheet" and e["action"] == "removed")
        ]
        code, lines = check_trace(bad)
        self.assertEqual(code, 1, lines)

    def test_tampered_closed_flag_fails(self):
        bad = copy.deepcopy(self.trace)
        bad["branches"]["remove_first"]["steps"][6]["closed"] = True
        code, lines = check_trace(bad)
        self.assertEqual(code, 1, lines)

    def test_wrong_door_sheet_fails(self):
        bad = copy.deepcopy(self.trace)
        for ev in bad["branches"]["reconnect_first"]["observations"]:
            if ev["kind"] == "sheet":
                ev["door"] = drillscript.A
                break
        code, lines = check_trace(bad)
        self.assertEqual(code, 1, lines)

    def test_replayed_pre_restart_report_fails(self):
        bad = copy.deepcopy(self.trace)
        obs = bad["branches"]["reconnect_first"]["observations"]
        idx = next(i for i, e in enumerate(obs) if e["kind"] == "restart")
        bad["branches"]["reconnect_first"]["observations"] = obs[: idx + 1]
        code, lines = check_trace(bad)
        self.assertEqual(code, 1, lines)

    def test_missing_second_sheet_fails(self):
        bad = copy.deepcopy(self.trace)
        bad["branches"]["reconnect_first"]["observations"].append(
            {"kind": "issue_sheet", "sheet_id": "S-UD2.218A-2-02", "door": drillscript.B, "door_rev": 2}
        )
        bad["branches"]["reconnect_first"]["observations"].append(
            {"kind": "sheet", "sheet_id": "S-UD2.218A-2-02", "door": drillscript.B, "door_rev": 2, "action": "posted"}
        )
        code, lines = check_trace(bad)
        self.assertEqual(code, 1, lines)


if __name__ == "__main__":
    unittest.main()
