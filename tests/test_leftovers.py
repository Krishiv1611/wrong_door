"""Regressions for defects found in the audit of Antigravity's work (f75bfc4). Each failed first."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from tests.scenarios import A, B, close
from tests.webtest import LiveServer
from wrongdoor.fixtures import load_sample
from wrongdoor.schedule import closures_to_list
from wrongdoor.store import Store


def sample_with_unknown_seats(room=B):
    sample, now = load_sample()
    rooms = {k: (replace(v, seats=None) if k == room else v) for k, v in sample.rooms.items()}
    return replace(sample, rooms=rooms), now


class UnknownSeatsPreviewTests(unittest.TestCase):
    """A room with unknown seats asks for seats at the desk instead of failing the preview."""

    def test_preview_asks_for_seats(self):
        from wrongdoor.publish import preview_closure
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = sample_with_unknown_seats()
            ev = store.create_event("simulated-incident", sample, now)
            p = preview_closure(store, ev, [close(A)], {}, now)
            self.assertEqual(p.outcome.kind, "needs_seats")
            self.assertIn(B, p.outcome.needs_seats_rooms)
            self.assertNotIn(B, p.outcome.needs_decision)  # needs_decision holds talk IDs only
            self.assertTrue(all(g in sample.sessions for g, _, _ in p.affected))

    def test_preview_route_returns_the_rooms(self):
        live = LiveServer()
        try:
            sample, now = sample_with_unknown_seats()
            ev = live.store.create_event("simulated-incident", sample, now)
            status, body = live.json("POST", f"/api/events/{ev}/preview",
                                     {"closures": closures_to_list([close(A)])}, headers=live.operator_headers())
            self.assertEqual(status, 200, body)
            self.assertEqual(body["outcome"]["kind"], "needs_seats")
            self.assertEqual(body["outcome"]["needs_seats_rooms"], [B])
            self.assertEqual(body["outcome"]["needs_decision"], [])
        finally:
            live.close()


class StaticSiteCaseTests(unittest.TestCase):
    """B01: generated file names are lower case, so tests and links must use them on case-sensitive systems."""

    def test_room_page_name_is_the_slug(self):
        from wrongdoor.views import _slug, render_static_site
        with tempfile.TemporaryDirectory() as tmp:
            store = Store.open(Path(tmp) / "wd.db", durable=False)
            sample, now = load_sample()
            ev = store.create_event("simulated-incident", sample, now)
            files = render_static_site(store.revisions(ev), 1, Path(tmp) / "site", None)
            names = {f.relative_to(Path(tmp) / "site").as_posix() for f in files}
            self.assertIn(f"rooms/{_slug(B)}.html", names)
            for name in names:  # exact-case match: a Linux judge sees the same files
                self.assertEqual(name, name.lower(), name)


if __name__ == "__main__":
    unittest.main()
