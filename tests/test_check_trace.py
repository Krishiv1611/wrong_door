"""V3 S5A: tools/check_trace.py checks sanitized replay traces without importing wrongdoor/."""
import ast
import copy
import io
import time
import unittest
from pathlib import Path
from unittest import mock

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
        rf = self.trace["branches"]["reconnect_first"]["steps"][:6]
        rm = self.trace["branches"]["remove_first"]["steps"][:6]
        self.assertEqual([(s["closed"], s["naive_closed"]) for s in rf],
                         [(s["closed"], s["naive_closed"]) for s in rm])
        a = copy.deepcopy(rf[5])
        b = copy.deepcopy(rf[5])
        b["naive_closed"] = not b["naive_closed"]
        self.assertNotEqual(drillscript._fork_signature(a), drillscript._fork_signature(b))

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

    def test_every_demonstrated_corruption_is_rejected(self):
        for change in ("branch", "step", "open", "comparison", "post"):
            with self.subTest(change=change):
                doc = copy.deepcopy(self.trace)
                b = doc["branches"]["reconnect_first"]
                if change == "branch":
                    del doc["branches"]["remove_first"]
                elif change == "step":
                    b["steps"].pop(5)
                elif change == "open":
                    b["steps"][7]["closed"] = False
                elif change == "comparison":
                    doc["comparison"]["full_history"]["redirects"] = []
                else:
                    b["observations"] = [o for o in b["observations"]
                                         if o.get("action") != "posted"]
                code, errors = check_trace(doc)
                self.assertNotEqual(code, 0, errors)

    def test_v1_rejected_unless_legacy_requested_and_bad_types_no_traceback(self):
        old = copy.deepcopy(self.trace)
        old["data_version"] = 1
        code, lines = check_trace(old)
        self.assertEqual(code, 1)
        self.assertIn("--legacy", "\n".join(lines))
        lcode, llines = check_trace(old, allow_legacy=True)
        self.assertEqual(lcode, 0, llines)
        self.assertIn("LEGACY LIMITED CHECK", "\n".join(llines))

        for mut in ("bool_count", "naive_flip", "dup_door", "bad_redirect_guid", "extra_tail"):
            with self.subTest(mut=mut):
                doc = copy.deepcopy(self.trace)
                b = doc["branches"]["reconnect_first"]
                if mut == "bool_count":
                    b["steps"][0]["observation_count"] = True
                elif mut == "naive_flip":
                    b["steps"][6]["naive_closed"] = False
                elif mut == "dup_door":
                    b["observations"][1]["door"] = b["observations"][0]["door"]
                elif mut == "bad_redirect_guid":
                    doc["comparison"]["endpoints_only"]["redirects"][0]["guid"] = "wrong"
                elif mut == "extra_tail":
                    b["observations"].append({"kind": "restart"})
                code, lines = check_trace(doc)
                self.assertEqual(code, 1, lines)

    def test_g2_delivered_card_and_operator_fields_checked(self):
        cases = (
            ("missing_step", "expected 10 steps"),
            ("wrong_dest", "last_counted_card"),
            ("wrong_head", "published_rev"),
            ("paper_posted", "paper_posted"),
            ("wrong_kind", "screen_kind"),
            ("phantom_covered", "covered"),
            ("bad_ticket", "tickets"),
            ("restart_carryover", "reported_rev"),
        )
        for name, token in cases:
            with self.subTest(case=name):
                doc = copy.deepcopy(self.trace)
                stages = doc["branches"]["reconnect_first"]["steps"]

                def door(step):
                    return stages[step - 1]["doors"]["UD2.218A"]

                if name == "missing_step":
                    stages.pop(5)
                elif name == "wrong_dest":
                    card = door(7)["last_counted_card"]["card"]
                    next(r for r in card["redirects"] if r["title"] == "The state of Go")["to_room"] = "WRONG"
                elif name == "wrong_head":
                    stages[7]["published_rev"] = 99
                elif name == "paper_posted":
                    door(8)["paper_posted"] = ["S-UD2.218A-2-01"]
                elif name == "wrong_kind":
                    door(4)["screen_kind"] = "current"
                elif name == "phantom_covered":
                    door(8)["covered"] = False
                elif name == "bad_ticket":
                    doc["comparison"]["tickets"][0]["expected_room"] = "WRONG"
                elif name == "restart_carryover":
                    door(9)["reported_rev"] = 3
                code, lines = check_trace(doc)
                self.assertNotEqual(code, 0, lines)
                self.assertIn(token, "\n".join(lines))

    def test_wrong_field_types_are_rejected_not_crashed(self):
        import json

        cases = (
            ("to_room", ["UD2.120"]),
            ("title", {"x": 1}),
            ("guid", None),
            ("to_start", 5),
        )
        for field, bad_val in cases:
            with self.subTest(field=field):
                doc = json.loads(json.dumps(self.trace))
                card = doc["branches"]["reconnect_first"]["steps"][6]["doors"]["UD2.218A"]["last_counted_card"]["card"]
                card["redirects"][0][field] = bad_val
                code, lines = check_trace(doc)
                self.assertNotEqual(code, 0, lines)
                errs = [line for line in lines if line != "RESULT: FAILED"]
                self.assertEqual(len(errs), 1, lines)
                for token in ("reconnect_first", "step 7", "UD2.218A", "redirect[0]", field):
                    self.assertIn(token, errs[0])

    def test_step1_is_preview_only(self):
        import tempfile

        out = io.StringIO()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            assert drillscript.run(Path(tmp) / "drill", out)
        step1 = next(line for line in out.getvalue().splitlines() if line.startswith("step 1 |"))
        self.assertIn("Preview only · no published change", step1)
        self.assertNotIn("| open", step1)

    def test_report_all_polls_doors_concurrently_in_sorted_order(self):
        doors = {d: {"binding": d, "token": "t"} for d in ("D4", "D2", "D3", "D1")}
        obs = []
        last_cards = {}

        def fake_one(srv, ev, door, pair, lc=None, ob=None):
            time.sleep(0.25)
            return {"card": {}, "event_time": "", "door_rev": 3}

        with mock.patch.object(drillscript, "_report_one", side_effect=fake_one):
            t0 = time.monotonic()
            drillscript._report_all(None, "ev", doors, last_cards, obs)
            elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 0.7, f"_report_all polled sequentially ({elapsed:.2f}s)")
        self.assertEqual([e["door"] for e in obs], ["D1", "D2", "D3", "D4"])
        self.assertEqual(sorted(last_cards), ["D1", "D2", "D3", "D4"])

    def test_report_one_rejects_204_and_duplicate(self):
        card = {"card": {}, "event_time": "2025-02-01T10:20:00+01:00",
                "epoch": "e1", "serve_seq": 1, "door_rev": 2, "fingerprint": "fp"}

        class _FakeSrv:
            def __init__(self, reply):
                self.reply = reply

            def call(self, method, path, body=None, headers=None, operator=False):
                return (200, card) if method == "GET" else self.reply

        pair = {"binding": "b1", "token": "t1"}
        for bad in ((204, b""), (200, {"verdict": "duplicate", "epoch": "e1", "door_rev": 2}),
                    (200, {"verdict": "late", "epoch": "e1", "door_rev": 2}),
                    (200, {"verdict": "counted", "epoch": "old", "door_rev": 2})):
            with self.subTest(reply=bad):
                obs = []
                with self.assertRaises(RuntimeError):
                    drillscript._report_one(_FakeSrv(bad), "ev1", "UD2.218A", pair, {}, obs)
                self.assertEqual(obs, [])


if __name__ == "__main__":
    unittest.main()


class HeroFromTraceTests(unittest.TestCase):
    """S1/R2: the README hero is exactly what tools/make_hero.py draws from a fresh replay trace."""

    @classmethod
    def setUpClass(cls):
        cls.trace = drillscript.run_trace_pair(io.StringIO(), commit="test")

    def test_hero_shows_both_boards(self):
        from tools import make_hero
        step, door = make_hero.moment(self.trace)
        self.assertTrue(step["naive_closed"])
        self.assertFalse(step["closed"])
        self.assertEqual(door["paper_stale"], ["S-UD2.218A-2-01"])
        svg = make_hero.render(self.trace)
        for text in ("Incident closed", "Still open:", "Remove old sheet S-UD2.218A-2-01 at UD2.218A",
                     "The state of Go", "go to UD2.120 at 10:30", "go to UB5.132 at 10:30"):
            self.assertIn(text, svg)

    def test_committed_hero_matches_the_trace(self):
        from tools import make_hero
        committed = (ROOT / "docs" / "img" / "hero.svg").read_text(encoding="utf-8")
        self.assertEqual(committed, make_hero.render(self.trace),
                         "docs/img/hero.svg is stale: run python tools/make_hero.py")
