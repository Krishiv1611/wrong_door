"""Static attendee site (J3), spec §6 A01–A03, plus U06's static-site check."""
import html
import re
import tempfile
import unicodedata
import unittest
from dataclasses import replace
from pathlib import Path

from tests.helpers import t
from tests.scenarios import A, B, GO, close
from tests.test_formats import TITLES
from wrongdoor.fixtures import load_sample
from wrongdoor.publish import preview_closure, publish
from wrongdoor.store import Store
from wrongdoor.views import _slug, render_static_site


class StaticSiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = Store.open(self.root / "wd.db", durable=False)
        sample, self.now = load_sample()
        self.event = self.store.create_event("simulated-incident", sample, self.now)
        p = preview_closure(self.store, self.event, [close(A)], {}, self.now)
        publish(self.store, self.event, p.id, "r2", "d", "desk", self.now)
        q = preview_closure(self.store, self.event, [close(B)], {}, self.now, reopen=[A])
        publish(self.store, self.event, q.id, "r3", "d", "desk", self.now)

    def tearDown(self):
        self.tmp.cleanup()

    def render(self):
        out = self.root / "site"
        files = render_static_site(self.store.revisions(self.event), 1, out, None)
        return out, files

    def test_A01(self):
        out, files = self.render()
        self.assertTrue((out / "index.html").exists())
        room_b = (out / "rooms" / f"{_slug('UD2.218A')}.html").read_text(encoding="utf-8")  # exact case (Linux)
        self.assertIn("Looking for The state of Go? Go to UD2.120 · 10:30", html.unescape(room_b))
        self.assertIn("Spegel? Go to UB5.132 · 10:30", html.unescape(room_b))
        for f in files:
            text = f.read_text(encoding="utf-8")
            self.assertIn("Update 3", text, f.name)
            self.assertIn("Generated", text, f.name)
            for link in re.findall(r'href="([^"]+)"', text):
                self.assertFalse(link.startswith(("/", "http:", "https:")), f"{f.name}: {link}")
                target = (f.parent / link.split("#")[0]).resolve()
                self.assertTrue(target.exists(), f"{f.name} links to missing {link}")

    def test_A02(self):
        head = self.store.head(self.event)
        evil = "<script>alert(1)</script> 🎉 مرحبا"
        renamed = replace(head.snapshot, sessions={**head.snapshot.sessions,
                                                   GO: replace(head.snapshot.sessions[GO], title=evil)})
        with self.store.transaction() as conn:
            self.store.append_revision(conn, self.event, renamed, head.closures, 3, "t", "rename", "t", "x", "x")
        out, files = self.render()
        everything = "".join(f.read_text(encoding="utf-8") for f in files)
        self.assertNotIn("<script>alert(1)</script>", everything)
        self.assertIn(html.escape(evil, quote=True), everything)
        self.assertNotIn(str(self.root), everything)
        self.assertNotIn(str(self.root).replace("\\", "/"), everything)
        self.assertNotIn("<script", everything.lower())

    def test_U06_titles_in_static_site(self):
        head = self.store.head(self.event)
        sessions = dict(head.snapshot.sessions)
        for i, title in enumerate(TITLES):
            sessions[f"o{i}"] = replace(sessions[GO], guid=f"o{i}", title=title, room=A,
                                        start=t(f"{13 + i // 4:02d}:{(i % 4) * 15:02d}"),
                                        end=t(f"{13 + i // 4:02d}:{(i % 4) * 15 + 14:02d}"))
        with self.store.transaction() as conn:
            self.store.append_revision(conn, self.event, replace(head.snapshot, sessions=sessions), head.closures, 3,
                                       "t", "add", "t", "y", "y")
        out, files = self.render()
        for i, title in enumerate(TITLES):
            page = unicodedata.normalize("NFC", (out / "talks" / f"o{i}.html").read_text(encoding="utf-8"))
            self.assertIn(unicodedata.normalize("NFC", html.escape(title, quote=True)), page)

    def test_slugs_unique_case_insensitively(self):
        from wrongdoor.views import _slug

        names = ["A B", "A_B", "a b", "Salle é", "Sälle e"]
        taken = set()
        slugs = [_slug(n, taken) for n in names]
        self.assertEqual(len({s.lower() for s in slugs}), len(names), slugs)
        # Stable across runs
        taken2 = set()
        self.assertEqual([_slug(n, taken2) for n in names], slugs)

    def test_every_href_resolves(self):
        from wrongdoor.model import Room, Schedule, Session

        names = ["A B", "A_B", "a b", "Salle é", "Sälle e"]
        rooms = {n: Room(n, n, 50) for n in names}
        base = self.store.head(self.event).snapshot
        sample_s = next(iter(base.sessions.values()))
        sessions = {n: Session(n, f"Talk {n}", n, sample_s.start, sample_s.end) for n in names}
        ev = self.store.create_event("rehearsal", Schedule(rooms, sessions), self.now, name="Unicode")
        out = self.root / "uni_site"
        files = render_static_site(self.store.revisions(ev), 1, out, None)
        self.assertEqual(len(list((out / "rooms").glob("*.html"))), len(names))
        for f in files:
            for link in re.findall(r'href="([^"]+)"', f.read_text(encoding="utf-8")):
                self.assertTrue((f.parent / link.split("#")[0]).resolve().exists(), (f.name, link))

    def test_failed_export_keeps_last_good(self):
        from unittest import mock

        out, _ = self.render()
        good_index = (out / "index.html").read_text(encoding="utf-8")
        real_write = Path.write_text
        calls = [0]

        def fail_midway(self_path, *args, **kwargs):
            calls[0] += 1
            if calls[0] >= 3:
                raise OSError("disk full mid-export")
            return real_write(self_path, *args, **kwargs)

        with mock.patch.object(Path, "write_text", fail_midway):
            with self.assertRaises(OSError):
                render_static_site(self.store.revisions(self.event), 1, out, None)
        self.assertTrue((out / "index.html").exists())
        self.assertEqual((out / "index.html").read_text(encoding="utf-8"), good_index)
        self.assertFalse(out.with_name(out.name + ".new").exists())

    def test_index_lists_days_and_removed(self):
        from tests.scenarios import SPEGEL
        from wrongdoor.publish import ManualChange, preview_manual

        p = preview_manual(self.store, self.event, [ManualChange("cancel", SPEGEL, None, None, None, None, None)],
                           self.now)
        self.assertEqual(publish(self.store, self.event, p.id, "rm-sp", "d", "desk", self.now).kind, "ok")
        out, _ = self.render()
        idx = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn("Saturday 01 February", idx)
        self.assertIn("Removed talks", idx)
        self.assertIn("Spegel", idx)


class StaticSiteHttpTests(unittest.TestCase):
    def test_A03(self):
        from tests.webtest import LiveServer

        live = LiveServer()
        try:
            sample, now = load_sample()
            ev = live.store.create_event("simulated-incident", sample, now)
            hdr = live.operator_headers()
            body = {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}]}
            _, prev = live.json("POST", f"/api/events/{ev}/preview", body, headers=hdr)
            live.json("POST", f"/api/events/{ev}/publish", {"preview_id": prev["id"], "idem_key": "1"}, headers=hdr)
            status, site = live.json("POST", f"/api/events/{ev}/static-site", {}, headers=hdr)
            self.assertEqual((status, site["update"]), (200, 2))
            self.assertGreater(site["files"], 3)
            _, state = live.json("GET", f"/api/events/{ev}/state", headers=hdr)
            self.assertEqual(state["static_site"], {"last_generated": 2, "out_of_date": False})
            live.json("POST", f"/api/events/{ev}/hold", {"guid": GO, "idem_key": "h"}, headers=hdr)
            _, state = live.json("GET", f"/api/events/{ev}/state", headers=hdr)
            self.assertEqual(state["static_site"], {"last_generated": 2, "out_of_date": True})
        finally:
            live.close()


if __name__ == "__main__":
    unittest.main()
