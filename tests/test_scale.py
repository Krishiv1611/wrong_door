"""P1: load the full archived schedule and validate a closure in its busiest room."""
import tempfile
import unittest
from pathlib import Path


class ScaleTests(unittest.TestCase):
    def test_full_schedule_loads_and_repairs(self):
        from tools.scale import seed_scale_case
        from wrongdoor.store import Store

        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "wrongdoor.db"
            event, result = seed_scale_case(database)
            self.assertEqual((result["rooms"], result["talks"]), (35, 1089))
            self.assertEqual((result["closed_room"], result["room_talks"]), ("H.2213", 30))
            self.assertIn(result["outcome"], ("plan_minimal", "plan_unproven"))
            self.assertEqual(result["problems"], [])
            self.assertGreater(result["repair_s"], 0)
            store = Store.open(database)
            try:
                snapshot = store.head(event).snapshot
                self.assertEqual((len(snapshot.rooms), len(snapshot.sessions)), (35, 1089))
            finally:
                store.close()
