"""Phase A hardening (plan: Wrong Door Plan/ULTIMATE_PLAN.md, tasks A1-A5). Each test failed first."""
import socket
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from tests.test_views import moved, revs_of
from tests.webtest import LiveServer
from wrongdoor import delivery, views
from wrongdoor.fixtures import load_sample
from wrongdoor.model import Room, Schedule, Session
from wrongdoor.store import Store

TZ = timezone(timedelta(hours=1))


def at(h, m=0):
    return datetime(2025, 2, 1, h, m, tzinfo=TZ)


class A1GroupingTests(unittest.TestCase):
    """A1: grouping a track's moved talks never hides a held or removed talk of the same track."""

    def test_grouped_never_hides_on_hold_or_removed_in_same_track(self):
        rooms = {r: Room(r, r, 100) for r in ("OLD", "NEW", "X")}
        talks = {f"g{i}": Session(f"g{i}", f"Go talk {i}", "OLD", at(10 + i), at(10 + i, 30), track="Go")
                 for i in range(3)}
        talks["h"] = Session("h", "Held talk", "OLD", at(13), at(13, 30), track="Go")
        talks["r"] = Session("r", "Removed talk", "OLD", at(14), at(14, 30), track="Go")
        base = Schedule(rooms, talks)
        after = moved(base, g0="NEW", g1="NEW", g2="NEW", h="X")
        sess = dict(after.sessions)
        from dataclasses import replace
        sess["h"] = replace(sess["h"], status="held")
        sess["r"] = replace(sess["r"], status="removed")
        revs = revs_of((base, []), (replace(after, sessions=sess), []))
        card = views.door_card(revs, "OLD", 1, date(2025, 2, 1))
        self.assertEqual([(g.track, g.to_room, g.count) for g in card.grouped], [("Go", "NEW", 3)])
        states = {r.guid: r.state for r in card.redirects}
        self.assertEqual(states, {"h": "on_hold", "r": "not_listed"})


def counted_receipt(store, ev, door, mono):
    binding, _ = delivery.bind_door(store, ev, door)
    revs = store.revisions(ev)
    card = views.door_card(revs, door, 1, store.event_time(ev).date())
    issued = delivery.issue_card(store, ev, door, binding, card, views.card_fingerprint(card), mono)
    body = {"binding": binding, "epoch": issued.epoch, "serve_seq": issued.serve_seq,
            "door_rev": issued.door_rev, "fingerprint": issued.fingerprint}
    return body, delivery.accept_receipt(store, ev, door, body, mono + 0.1)


class A2DuplicateReceiptTests(unittest.TestCase):
    """A2: the same receipt sent again is a duplicate; it never counts twice or undoes a screen-off."""

    def test_duplicate_serve_seq_never_recounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            door = "UD2.218A"
            body, first = counted_receipt(store, ev, door, 100.0)
            self.assertEqual(first, "counted")
            delivery.confirm_screen_off(store, ev, door, "desk")
            self.assertEqual(delivery.accept_receipt(store, ev, door, body, 101.0), "duplicate")
            self.assertTrue(delivery.incident_state(store, ev, 101.5).doors[door].screen_off_confirmed)


class A3DrainTests(unittest.TestCase):
    """A3: an oversized request is refused at once; the server never reads megabytes from a stranger."""

    def test_huge_content_length_refused_fast(self):
        live = LiveServer()
        try:
            with socket.create_connection(("127.0.0.1", live.port), timeout=5) as s:
                began = time.perf_counter()
                s.sendall(b"POST /api/pair HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n"
                          b"Content-Length: 50000000\r\n\r\n0123456789" % live.port)
                reply = s.recv(4096)
                self.assertLess(time.perf_counter() - began, 2.5)
            self.assertIn(b" 413 ", reply.split(b"\r\n", 1)[0])
        finally:
            live.close()

    def test_drain_reads_at_most_64_kib(self):
        from wrongdoor import web
        self.assertLessEqual(web.DRAIN_LIMIT, 64 * 1024)


class A4PairingTests(unittest.TestCase):
    """A4: pairing codes die with the server that made them, and a code collision is retried."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(Path(self.tmp.name) / "wd.db", durable=False)
        sample, now = load_sample()
        self.ev = self.store.create_event("simulated-incident", sample, now)

    def tearDown(self):
        self.tmp.cleanup()

    def test_pairing_code_dies_with_its_server(self):
        code = delivery.create_pairing_code(self.store, self.ev, "door", "UD2.218A", 1000.0)
        delivery.reset_epoch()  # restart
        self.assertIsNone(delivery.redeem_pairing_code(self.store, code, "10.0.0.1", 1001.0))

    def test_pairing_code_collision_retries(self):
        values = iter([123456, 123456, 654321])
        with mock.patch("wrongdoor.delivery.secrets.randbelow", side_effect=lambda n: next(values)):
            a = delivery.create_pairing_code(self.store, self.ev, "door", "UD2.218A", 1000.0)
            b = delivery.create_pairing_code(self.store, self.ev, "door", "UD2.120", 1000.0)
        self.assertEqual((a, b), ("123456", "654321"))

    def test_web_uses_the_wall_clock(self):
        import inspect

        from wrongdoor import web
        self.assertNotIn("time.monotonic()", inspect.getsource(web._pair))


class A5DoctypeTests(unittest.TestCase):
    """A5: a DOCTYPE anywhere in a schedule.xml is refused, not only in the first 4 KB."""

    def test_doctype_after_4kb_comment_rejected(self):
        from wrongdoor.formats import parse_frab
        data = b'<?xml version="1.0"?>\n<!--' + b"x" * 5000 + b"-->\n<!DOCTYPE x>\n<schedule/>"
        res = parse_frab(data)
        self.assertIsNone(res.schedule)
        self.assertIn("DOCTYPE", " ".join(e.message for e in res.errors))


class A7HonestLabelTests(unittest.TestCase):
    """A7: the sweep's boundary cases are counted and claimed next to the 455-closure result."""

    def test_variable_count_in_sweep_evidence(self):
        import inspect

        from wrongdoor import verify
        self.assertTrue('"variable_count"' in inspect.getsource(verify), "verify must record variable_count")

    def test_variable_count_claimed_in_readme(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
        self.assertIn("<!-- claim:sweep#details.variable_cases.len -->", readme)


if __name__ == "__main__":
    unittest.main()
