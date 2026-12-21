import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from dataclasses import replace
from pathlib import Path
from threading import Event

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

    def test_concurrent_writer_waits_past_sqlite_timeout(self):
        ready = Event()

        def append():
            ready.set()
            return self._append(self.sample, "next")

        with ThreadPoolExecutor(max_workers=1) as executor:
            with self.store.transaction():
                pending = executor.submit(append)
                self.assertTrue(ready.wait(5))
                with self.assertRaises(TimeoutError):
                    pending.result(timeout=3)
            self.assertEqual(pending.result(timeout=5).number, 2)

    def test_reader_does_not_block_or_run_sync_pragma_during_write(self):
        with self.store.transaction():
            with self.store.read() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)
            with self.store.snapshot() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)
        with self.store.transaction() as conn:
            self.assertEqual(conn.execute("PRAGMA synchronous").fetchone()[0], 2)  # FULL = 2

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

    def test_receipt_queries_use_an_index(self):
        with self.store.read() as conn:
            latest = " | ".join(r["detail"] for r in conn.execute(
                "EXPLAIN QUERY PLAN SELECT r.door_rev, i.issued_mono FROM receipts r JOIN issued_cards i "
                "ON i.binding_id=r.binding_id AND i.epoch=r.epoch AND i.serve_seq=r.serve_seq "
                "WHERE r.binding_id='b1' AND r.epoch='e1' AND r.verdict='counted' AND i.day='2025-02-01' "
                "ORDER BY r.serve_seq DESC LIMIT 1"))
            counted = " | ".join(r["detail"] for r in conn.execute(
                "EXPLAIN QUERY PLAN SELECT MAX(r.chain_seq) FROM receipts r "
                "WHERE r.event_id='ev' AND r.door='A' AND r.verdict='counted' AND r.chain_seq>0"))
        self.assertIn("INDEX receipts_binding", latest)
        self.assertIn("INDEX receipts_door", counted)


class TamperTests(unittest.TestCase):
    """T01: the history chain detects edits and deletions made behind the store's back."""

    def setUp(self):
        from wrongdoor import delivery
        from wrongdoor.views import card_fingerprint, door_card
        from datetime import date
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "wd.db"
        self.store = Store.open(self.path)
        sample, now = load_sample()
        self.event = self.store.create_event("simulated-incident", sample, now)
        b, _ = delivery.bind_door(self.store, self.event, "UD2.218A")
        for i in range(3):
            card = door_card(self.store.revisions(self.event), "UD2.218A", 1, date(2025, 2, 1))
            issued = delivery.issue_card(self.store, self.event, "UD2.218A", b, card, card_fingerprint(card), 10.0 + i)
            delivery.accept_receipt(self.store, self.event, "UD2.218A", {
                "binding": b, "epoch": issued.epoch, "serve_seq": issued.serve_seq, "door_rev": issued.door_rev,
                "fingerprint": issued.fingerprint}, 10.1 + i)
        t = delivery.create_sheet(self.store, self.event, "UD2.218A", 1, 0.0)
        delivery.record_sheet_event(self.store, self.event, t.sheet_id, "posted", "vol", "p", t.check_code,
                                    expected_version=0)
        delivery.record_sheet_event(self.store, self.event, t.sheet_id, "removed", "vol", "r", t.check_code,
                                    expected_version=1)
        delivery.confirm_screen_off(self.store, self.event, "UD2.218A", "vol")

    def tearDown(self):
        self.tmp.cleanup()

    def raw(self, sql, args=()):
        conn = sqlite3.connect(str(self.path))
        conn.execute(sql, args)
        conn.commit()
        conn.close()

    def test_chain_clean(self):
        from wrongdoor.store import verify_chain
        self.assertIsNone(verify_chain(self.store, self.event))

    def test_T01_edit_detected(self):
        from wrongdoor.store import ChainBreak, verify_chain
        self.raw("UPDATE receipts SET door_rev=7 WHERE id=2")
        self.assertEqual(verify_chain(self.store, self.event), ChainBreak("receipts", 2, "hash_mismatch"))

    def test_T01_delete_detected(self):
        from wrongdoor.store import verify_chain
        self.raw("DELETE FROM sheet_events WHERE id=1")
        brk = verify_chain(self.store, self.event)
        self.assertEqual((brk.table, brk.row_id, brk.reason), ("sheet_events", 2, "broken_link"))

    def test_T01_last_row_deleted(self):
        from wrongdoor.store import verify_chain
        self.raw("DELETE FROM screen_states")
        brk = verify_chain(self.store, self.event)
        self.assertEqual((brk.table, brk.reason), ("chain_heads", "broken_link"))


if __name__ == "__main__":
    unittest.main()
