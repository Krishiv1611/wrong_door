import re
import unittest
from pathlib import Path

from wrongdoor import rules

PKG = Path(__file__).resolve().parent.parent / "wrongdoor"
LITERALS = [r"(?<![\d.])8765(?!\d)", r"(?<![\d.])65536(?!\d)", r"(?<![\d.])0\.8(?![\d])"]


class RulesTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual((rules.NOTICE_MIN, rules.ASSUMED_DEMAND_PCT, rules.MAX_MOVES), (5, 80, 6))
        self.assertEqual(rules.PER_EVENT, ("notice_min", "assumed_demand_pct"))
        self.assertEqual(rules.EventSettings(name="x").notice_min, 5)

    def test_no_duplicated_tunables(self):
        hits = []
        for path in PKG.rglob("*.py"):
            if path.name == "rules.py":
                continue
            text = path.read_text(encoding="utf-8")
            hits += [f"{path.name}: {p}" for p in LITERALS if re.search(p, text)]
        self.assertEqual(hits, [])

    def test_policy_route_matches_rules(self):
        from tests.webtest import LiveServer

        live = LiveServer()
        try:
            status, body = live.json("GET", "/api/policy")
            self.assertEqual(status, 200)
            self.assertEqual(body, {
                "poll_s": rules.POLL_S,
                "hide_after_s": rules.HIDE_AFTER_S,
                "receipt_window_s": rules.RECEIPT_WINDOW_S,
                "no_contact_s": rules.NO_CONTACT_S,
            })
        finally:
            live.close()


if __name__ == "__main__":
    unittest.main()
