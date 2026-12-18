import unittest
from datetime import datetime, timedelta, timezone

from wrongdoor.fixtures import load_sample
from wrongdoor.schedule import validate

GO = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
SPEGEL = "d7a77218-472c-5728-9fb6-a94cfa31c603"
ICEBERG = "d1bd257c-0076-58ea-9e50-3037060c32f8"


class SampleFixtureTests(unittest.TestCase):
    def test_sample_loads_and_is_valid(self):
        sample, _ = load_sample()
        self.assertEqual(validate(sample), [])

    def test_sample_values(self):
        sample, now = load_sample()
        self.assertEqual(
            {r.id: (r.label, r.seats, r.has_screen) for r in sample.rooms.values()},
            {
                "UD2.120": ("Chavanne", 446, True),
                "UD2.218A": ("UD2.218A", 363, True),
                "UB5.132": ("UB5.132", 306, True),
                "UA2.220": ("Guillissen", 292, True),
            },
        )
        self.assertEqual(now, datetime(2025, 2, 1, 10, 20, tzinfo=timezone(timedelta(hours=1))))
        self.assertEqual(now.utcoffset(), timedelta(hours=1))
        placed = {g: (s.room, s.demand, s.demand_kind) for g, s in sample.sessions.items()}
        self.assertEqual(placed, {
            GO: ("UD2.120", 340, "given"),
            SPEGEL: ("UD2.218A", 300, "given"),
            ICEBERG: ("UB5.132", 280, "given"),
        })
        go = sample.sessions[GO]
        self.assertEqual(go.title, "The state of Go")
        self.assertEqual((go.start.strftime("%H:%M"), go.end.strftime("%H:%M")), ("10:30", "11:00"))


if __name__ == "__main__":
    unittest.main()
