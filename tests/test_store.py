import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from wrongdoor.fixtures import load_sample
from wrongdoor.schedule import canonical_json, schedule_to_dict
from wrongdoor.store import Store, check_invariants

ZERO = "0" * 64


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "data" / "wrongdoor.db")
        self.sample, self.now = load_sample()
        self.event = self.store.create_event("simulated-incident", self.sample, self.now)

    def tearDown(self):
        self.tmp.cleanup()

    def _append(self, snapshot, key):
        with self.store.transaction() as conn:
            head = self.store.head(self.event, conn)
            return self.store.append_revision(
                conn, self.event, snapshot, (), parent=head.number, source="test",
                reason="r", actor="tester", idem_key=key, request_digest="d" + key)

    def test_create_event_writes_rev1(self):
        head = self.store.head(self.event)
        self.assertEqual(head.number, 1)
        self.assertEqual(head.snapshot, self.sample)
        self.assertEqual(head.closures, ())

    def test_append_is_immutable(self):
        raw = lambda: self.store.raw_snapshot(self.event, 1)  # noqa: E731
        before = raw()
        go = next(iter(self.sample.sessions))
        moved = replace(self.sample, sessions={
            **self.sample.sessions, go: replace(self.sample.sessions[go], room="UA2.220")})
        self.assertEqual(self._append(moved, "k2").number, 2)
        self.assertEqual(raw(), before)
        self.assertEqual(before, canonical_json(schedule_to_dict(self.sample)))

    def test_transaction_rollback(self):
        with self.assertRaises(RuntimeError):
            with self.store.transaction() as conn:
                self.store.append_revision(conn, self.event, self.sample, (), 1, "t", "r", "a", "k", "d")
                raise RuntimeError("boom")
        self.assertEqual(self.store.head(self.event).number, 1)

    def test_invariants_clean(self):
        self.assertEqual(check_invariants(self.store, self.event), [])

    def test_invariant_detects_double_booking(self):
        guids = sorted(self.sample.sessions)
        a, b = self.sample.sessions[guids[0]], self.sample.sessions[guids[1]]
        bad = replace(self.sample, sessions={**self.sample.sessions, b.guid: replace(b, room=a.room)})
        self._append(bad, "k2")
        problems = check_invariants(self.store, self.event)
        self.assertEqual(len([p for p in problems if "double_booked" in p]), 1)

    def test_chain_links_rows(self):
        self._append(self.sample, "k2")
        self._append(self.sample, "k3")
        rows = self.store.chain_rows(self.event, "revisions")
        self.assertEqual([r["number"] for r in rows], [1, 2, 3])
        self.assertEqual(rows[0]["prev_hash"], ZERO)
        self.assertEqual(rows[1]["prev_hash"], rows[0]["row_hash"])
        self.assertEqual(rows[2]["prev_hash"], rows[1]["row_hash"])
        self.assertEqual(len(rows[2]["row_hash"]), 64)

    def test_chain_rolls_back_with_row(self):
        with self.assertRaises(RuntimeError):
            with self.store.transaction() as conn:
                self.store.append_revision(conn, self.event, self.sample, (), 1, "t", "r", "a", "kx", "d")
                raise RuntimeError("boom")
        self._append(self.sample, "k2")
        rows = self.store.chain_rows(self.event, "revisions")
        self.assertEqual([r["number"] for r in rows], [1, 2])
        self.assertEqual(rows[1]["prev_hash"], rows[0]["row_hash"])

    def test_find_by_idem_key(self):
        self._append(self.sample, "k2")
        self.assertEqual(self.store.find_by_idem_key(self.event, "k2").number, 2)
        self.assertIsNone(self.store.find_by_idem_key(self.event, "nope"))

    def test_wal_and_synchronous(self):
        with self.store.transaction() as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
            self.assertEqual(conn.execute("PRAGMA synchronous").fetchone()[0], 2)
        self.assertIsInstance(self.store.path, Path)
        self.assertTrue(self.store.path.exists())


if __name__ == "__main__":
    unittest.main()
