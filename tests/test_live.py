"""L2/L3: the live demo bundle (real wrongdoor package on Pyodide, packed by tools/build_pages.py)."""
import hashlib
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tools import build_pages

ROOT = Path(__file__).resolve().parents[1]


def fake_cache(folder: Path) -> dict:
    hashes = {}
    for name in build_pages.provenance_hashes(ROOT):
        data = f"fake {name}".encode()
        (folder / name).write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    return hashes


class LiveBundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "cache"
        self.cache.mkdir()
        self.out = Path(self.tmp.name) / "out"
        self.out.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_provenance_lists_the_runtime_files(self):
        self.assertEqual(set(build_pages.provenance_hashes(ROOT)),
                         {"pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip",
                          "pyodide-lock.json"})

    def test_live_bundle_complete(self):
        hashes = fake_cache(self.cache)
        with mock.patch.object(build_pages, "provenance_hashes", return_value=hashes):
            self.assertTrue(build_pages.build_live(self.out, ROOT, self.cache))
        live = self.out / "live"
        for name in ("index.html", "sw.js", "boot.js", "live.css", "server.py", "wrongdoor.zip",
                     "pyodide/pyodide.mjs", "pyodide/pyodide.asm.wasm", "pyodide/python_stdlib.zip"):
            self.assertTrue((live / name).is_file(), name)
        sw = (live / "sw.js").read_text(encoding="utf-8")
        self.assertNotIn("$build", sw)
        self.assertRegex(sw, r'const CACHE = "wrongdoor-live-[0-9a-f]{16}"')

    def test_live_bundle_matches_provenance(self):
        hashes = fake_cache(self.cache)
        (self.cache / "pyodide.asm.wasm").write_bytes(b"tampered")
        with mock.patch.object(build_pages, "provenance_hashes", return_value=hashes):
            with self.assertRaises(SystemExit) as caught:
                build_pages.build_live(self.out, ROOT, self.cache)
        self.assertIn("pyodide.asm.wasm", str(caught.exception))

    def test_wrongdoor_zip_equals_package(self):
        hashes = fake_cache(self.cache)
        with mock.patch.object(build_pages, "provenance_hashes", return_value=hashes):
            build_pages.build_live(self.out, ROOT, self.cache)
        with zipfile.ZipFile(self.out / "live" / "wrongdoor.zip") as z:
            names = set(z.namelist())
            for path in (ROOT / "wrongdoor").rglob("*"):
                if path.is_file() and "__pycache__" not in path.parts:
                    arc = path.relative_to(ROOT).as_posix()
                    self.assertIn(arc, names)
                    self.assertEqual(z.read(arc), path.read_bytes(), arc)
            self.assertIn("tools/audit_db.py", names)
            self.assertFalse(any("__pycache__" in n for n in names))

    def test_no_live_files_without_cache(self):
        self.assertFalse(build_pages.build_live(self.out, ROOT, None))
        self.assertFalse((self.out / "live").exists())

    def test_sw_sends_app_paths_to_python_and_keeps_its_own_files(self):
        sw = (ROOT / "pages_src" / "live" / "sw.js").read_text(encoding="utf-8")
        for name in build_pages.LIVE_FILES:
            self.assertIn(f'"{name}"', sw)
        self.assertIn('import createPyodideModule from "./pyodide/pyodide.asm.mjs"', sw)  # no import() in a SW
        self.assertIn("Live demo · your browser runs the real Wrong Door code · data stays in this browser", sw)

    def test_moments_prebuilt_and_cached(self):
        hashes = fake_cache(self.cache)
        with mock.patch.object(build_pages, "provenance_hashes", return_value=hashes):
            build_pages.build_live(self.out, ROOT, self.cache)
        live = self.out / "live"
        from wrongdoor import delivery, drill
        from wrongdoor.store import Store

        expected = ("start", "after-publish", "old-sheet-up", "closed")
        self.assertEqual(build_pages.MOMENTS, expected)
        sw = (live / "sw.js").read_text(encoding="utf-8")
        for name in expected:
            db = live / "moments" / f"{name}.db"
            self.assertTrue(db.is_file(), f"missing moment {name}.db")
            self.assertIn(f'"{name}"', sw)
            self.assertIn("moments/", sw)
            store = Store.open(db)
            try:
                ev = next(e["id"] for e in store.list_events() if e["kind"] == "simulated-incident")
                head = store.head(ev).number
                inc = delivery.incident_state(store, ev, 0.0)
                if name == "start":
                    self.assertEqual(head, 1)
                elif name == "after-publish":
                    self.assertEqual(head, 2)
                    self.assertEqual(inc.doors["UD2.218A"].paper.kind, "none")
                elif name == "old-sheet-up":
                    self.assertEqual(head, 3)
                    self.assertIn("S-UD2.218A-2-01", inc.doors["UD2.218A"].paper.stale_sheets)
                    self.assertTrue(any("S-UD2.218A-2-01" in a for a in inc.actions), inc.actions)
                    self.assertFalse(inc.closed)
                    self.assertEqual(drill.progress(store, ev).next_step, "resume")
                    self.assertTrue(drill.is_paused(store, ev, drill.DRILL_B))
                elif name == "closed":
                    self.assertEqual(head, 3)
                    self.assertEqual(inc.doors["UD2.218A"].paper.stale_sheets, ())
                    self.assertEqual(inc.doors["UD2.218A"].paper.posted_sheets, ())
                    self.assertFalse(any("S-UD2.218A-2-01" in a for a in inc.actions), inc.actions)
                    self.assertTrue(drill.progress(store, ev).done)
                    self.assertFalse(drill.is_paused(store, ev, drill.DRILL_B))
                self.assertTrue(store.get_setting("operator_key"))
            finally:
                store.close()
        self.assertIn("MOMENT_FILES", sw)
        self.assertIn("__live/moment", sw)
        boot = (live / "boot.js").read_text(encoding="utf-8")
        self.assertIn("moment", boot)
        self.assertIn("__live/moment", boot)

    def test_instant_answers_equal_python(self):
        import json
        from dataclasses import asdict
        from datetime import date
        from wrongdoor import history

        answers = json.loads(build_pages.instant_ticket_json())
        revisions = history.load_history()
        self.assertGreaterEqual(len(answers), len(revisions[0].snapshot.sessions))
        for raw, recorded in answers.items():
            room, day, clock, title, guid = json.loads(raw)
            answer, choices = history.resolve_ticket(revisions, room, date.fromisoformat(day), clock, title, guid)
            expected = asdict(answer) if answer else {
                "choices": [{"guid": item.guid, "title": item.title} for item in choices],
            }
            self.assertEqual(recorded, expected, raw)

    def test_sw_guards_stale_writes_across_reset_and_moment(self):
        """T4: an in-flight non-GET or boot must not overwrite IndexedDB after reset/moment starts."""
        sw = (ROOT / "pages_src" / "live" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("let gen = 0;", sw)
        self.assertIn("const myGen = ++gen;", sw)
        self.assertIn("myGen === gen", sw)
        moment_blk = sw.split('if (rel === "__live/moment")', 1)[1]
        self.assertLess(moment_blk.index("if (!MOMENTS.includes(name))"), moment_blk.index("commitPreset(buf)"))

    def test_sw_splits_mandatory_and_optional_install_and_blocks_after_failed_save(self):
        """G5: missing runtime rejects install; missing moment settles softly; failed IDB save blocks writes."""
        sw = (ROOT / "pages_src" / "live" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("await c.addAll(required);", sw)
        self.assertIn("await Promise.allSettled(optional.map(", sw)
        self.assertIn("storageBlocked = true;", sw)
        self.assertIn("if (isWrite && storageBlocked)", sw)

    def test_cache_hash_includes_pyodide_provenance(self):
        """E4: a dependency-only Pyodide provenance change must rotate the service worker cache name."""
        hashes_a = fake_cache(self.cache)
        with mock.patch.object(build_pages, "provenance_hashes", return_value=hashes_a):
            build_pages.build_live(self.out, ROOT, self.cache)
        sw_a = (self.out / "live" / "sw.js").read_text(encoding="utf-8")
        m_a = re.search(r'const CACHE = "(wrongdoor-live-[0-9a-f]{16})"', sw_a).group(1)

        out2 = Path(self.tmp.name) / "out2"
        out2.mkdir()
        (self.cache / "pyodide.asm.wasm").write_bytes(b"different wasm bytes")
        hashes_b = dict(hashes_a, **{"pyodide.asm.wasm": hashlib.sha256(b"different wasm bytes").hexdigest()})
        with mock.patch.object(build_pages, "provenance_hashes", return_value=hashes_b):
            build_pages.build_live(out2, ROOT, self.cache)
        sw_b = (out2 / "live" / "sw.js").read_text(encoding="utf-8")
        m_b = re.search(r'const CACHE = "(wrongdoor-live-[0-9a-f]{16})"', sw_b).group(1)
        self.assertNotEqual(m_a, m_b)


class LivePagesBuildTests(unittest.TestCase):
    def test_workflow_fetches_the_recorded_pyodide(self):
        """The Pages workflow checks the archive against PROVENANCE.md before building with it."""
        flow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        prov = (ROOT / "pages_src" / "live" / "PROVENANCE.md").read_text(encoding="utf-8")
        archive = re.search(r"\*\*Archive SHA-256:\*\* `([0-9a-f]{64})`", prov).group(1)
        source = re.search(r"\*\*Source:\*\* (\S+)", prov).group(1)
        self.assertIn(source, flow)
        self.assertIn(f'echo "{archive}  ', flow)
        self.assertIn("sha256sum -c -", flow)
        self.assertIn("--pyodide-cache", flow)
        self.assertLess(flow.index("sha256sum -c -"), flow.index("tar -xjf"))

    def test_not_found_page_routes_demo_links_through_boot(self):
        """F5 2b: Pages' 404.html sends a path under live/ to live/?go=<path>, and nothing else."""
        page = build_pages.NOT_FOUND_HTML
        self.assertIn('"?go=" + encodeURIComponent(m[2] + location.search)', page)
        self.assertIn("/^(.*\\/live\\/)(.+)$/", page)
        self.assertIn("This page does not exist.", page)

    def test_landing_says_whether_the_live_demo_is_in(self):
        tpl = (ROOT / "pages_src" / "index.html").read_text(encoding="utf-8")
        self.assertIn("$live", tpl)
        self.assertIn('href="live/"', build_pages.LIVE_LINK)
        self.assertIn("Try it in your browser", build_pages.LIVE_LINK)
        self.assertIn('href="live/?moment=old-sheet-up"', build_pages.LIVE_MORE)
        self.assertIn('href="live/#rule-demo"', build_pages.LIVE_MORE)
        self.assertIn("Break a rule", build_pages.LIVE_MORE)
        self.assertIn("$live_more", tpl)
        self.assertIn("history/ticket", build_pages.TICKET_LINK)
        self.assertIn(build_pages.TICKET_LINK, build_pages.LIVE_LINK)
        self.assertIn("Take the old sheet down", build_pages.LIVE_MORE)
        self.assertIn("not in this build", build_pages.NO_LIVE)
        self.assertNotIn("live/?moment=", build_pages.NO_LIVE)
        self.assertNotIn("live/#rule-demo", build_pages.NO_LIVE)


class LiveGlueTests(unittest.TestCase):
    """server.py runs in Pyodide, but it is plain Python: check it here against the real App."""

    def test_snapshots_without_sqlite_serialize(self):
        import importlib.util
        import sqlite3
        from functools import partial
        from types import SimpleNamespace

        class ConnectionWithoutSerialize(sqlite3.Connection):
            @property
            def serialize(self):
                raise AttributeError("serialize is unavailable on Python 3.10")

        spec = importlib.util.spec_from_file_location("wd_snapshot_server", ROOT / "pages_src" / "live" / "server.py")
        glue = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(glue)
        glue.sqlite3 = SimpleNamespace(connect=partial(sqlite3.connect, factory=ConnectionWithoutSerialize))
        with tempfile.TemporaryDirectory() as tmp:
            glue.DB = Path(tmp) / "wrongdoor.db"
            key = glue.stage_start(None, "/wrong_door/live")
            try:
                staged = glue.staged_snapshot()
            finally:
                glue.discard_staged()
            self.assertEqual(glue.start(staged, "/wrong_door/live"), key)
            try:
                self.assertEqual(glue.restore(glue.snapshot()), key)
            finally:
                glue._app.store.close()

    def test_rule_comparison_keeps_the_store_and_restores_the_rule(self):
        import importlib.util
        import json
        from wrongdoor import delivery

        spec = importlib.util.spec_from_file_location("wd_rule_demo_server", ROOT / "pages_src" / "live" / "server.py")
        glue = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(glue)
        with tempfile.TemporaryDirectory() as tmp:
            glue.DB = Path(tmp) / "wrongdoor.db"
            glue.start(None, "/wrong_door/live")
            try:
                before = glue.snapshot()
                receipt_rule, paper_rule = delivery._verdict, delivery._paper
                epoch, started_at = delivery.current_epoch(), delivery.started_at()
                first = json.loads(glue.compare_rule("old-sheet-current"))
                second = json.loads(glue.compare_rule("double-receipt"))
                third = json.loads(glue.compare_rule("restart-ignored"))
                fourth = json.loads(glue.compare_rule("sheet-code"))
                self.assertEqual((first["normal"], first["broken"]), ("Open", "Closed"))
                self.assertEqual((second["normal"], second["broken"]), ("duplicate", "counted"))
                self.assertEqual((third["normal"], third["broken"]), ("rejected:epoch", "counted"))
                self.assertIn("test_epoch_change_unknown", third["caught_by"])
                self.assertEqual((fourth["normal"], fourth["broken"]), ("rejected:code", "recorded"))
                self.assertIn("test_E21_wrong_code_rejected", fourth["caught_by"])
                self.assertEqual(glue.snapshot(), before)
                self.assertIs(delivery._verdict, receipt_rule)
                self.assertIs(delivery._paper, paper_rule)
                self.assertEqual(delivery.current_epoch(), epoch)
                self.assertEqual(delivery.started_at(), started_at)
            finally:
                glue._app.store.close()

    def test_glue_answers_like_the_app(self):
        import importlib.util
        import json

        spec = importlib.util.spec_from_file_location("wd_live_server", ROOT / "pages_src" / "live" / "server.py")
        glue = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(glue)
        with tempfile.TemporaryDirectory() as tmp:
            glue.DB = Path(tmp) / "live" / "wrongdoor.db"
            key = glue.start(None, "/wrong_door/live")
            status, headers, body = glue.handle("GET", "/wrong_door/live/api/health", "{}", b"")
            self.assertEqual((status, json.loads(body)["ok"]), (200, True))
            self.assertTrue(json.loads(headers)["Content-Type"].startswith("application/json"))
            status, _, body = glue.handle("GET", "/wrong_door/live/api/events",
                                          json.dumps({"X-Operator-Key": key, "Origin": glue.SAME_ORIGIN}), b"")
            self.assertEqual(status, 200)
            events = json.loads(body)["events"]
            status, _, _ = glue.handle("GET", "/wrong_door/live/api/events",
                                       json.dumps({"X-Operator-Key": key, "Origin": "https://evil.example"}), b"")
            self.assertEqual(status, 403)
            saved = glue.snapshot()
            glue._app.store.close()
            self.assertEqual(glue.start(saved, "/wrong_door/live"), key)  # same database, same desk key
            status, _, body = glue.handle("GET", "/wrong_door/live/api/events",
                                          json.dumps({"X-Operator-Key": key}), b"")
            self.assertEqual(json.loads(body)["events"], events)
            self.assertEqual(glue.restore(saved), key)
            # Corrupt staged preset must fail without disturbing the live DB or key.
            with self.assertRaises(Exception):
                glue.stage_start(b"not a sqlite database", "/wrong_door/live")
            status, _, body = glue.handle("GET", "/wrong_door/live/api/events",
                                          json.dumps({"X-Operator-Key": key}), b"")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["events"], events)
            glue._app.store.close()


if __name__ == "__main__":
    unittest.main()
